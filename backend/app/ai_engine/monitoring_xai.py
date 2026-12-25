"""M11 Anomaly Detection (PyOD), Drift Monitoring, SHAP/LIME XAI & MLflow Registry."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import numpy as np
from scipy import stats

from app.ai_engine.models import (
    AnomalyEvent,
    ApprovalStatus,
    DriftReport,
    ExplainabilityReport,
    FeatureContribution,
    ModelRegistryEntry,
    ModelStage,
)
from app.market_data.models import NormalizedCandle
from app.persistence.supabase_store import SupabaseStore


class AnomalyDetectionEngine:
    """Detects market anomalies via PyOD IForest & distinguishes data corruption."""

    def __init__(self) -> None:
        self.version = "pyod-iforest-v1.0"
        self.recent_anomalies: dict[str, list[AnomalyEvent]] = {}

    def detect(
        self,
        symbol: str,
        timeframe: str,
        candles: list[NormalizedCandle],
    ) -> list[AnomalyEvent]:
        now = datetime.now(UTC)
        events: list[AnomalyEvent] = []
        if len(candles) < 25:
            return events

        # 1. Distinguish data corruption first
        last = candles[-1]
        if (
            last.close <= 0
            or last.high < last.low
            or any(np.isnan(x) or np.isinf(x) for x in (last.open, last.high, last.low, last.close))
        ):
            ev = AnomalyEvent(
                anomaly_id=f"ANM-{uuid4().hex[:10]}",
                symbol=symbol,
                timeframe=timeframe,
                category="DATA_CORRUPTION",
                severity="CRITICAL",
                anomaly_score=1.0,
                is_data_corruption=True,
                relevant_features={"close": float(last.close)},
                evidence="Invalid OHLC price or NaN/Inf detected in latest bar.",
                model_version=self.version,
                detected_at_utc=now,
            )
            events.append(ev)
            self.recent_anomalies[symbol] = events
            return events

        closes = np.array([c.close for c in candles], dtype=float)
        highs = np.array([c.high for c in candles], dtype=float)
        lows = np.array([c.low for c in candles], dtype=float)
        vols = np.array([float(c.tick_volume) for c in candles], dtype=float)
        rets = np.diff(closes) / np.where(closes[:-1] > 0, closes[:-1], 1.0)
        ranges = (highs[1:] - lows[1:]) / np.where(closes[1:] > 0, closes[1:], 1.0)
        X = np.column_stack([rets, ranges, vols[1:]])

        try:
            from pyod.models.iforest import IForest

            det = IForest(contamination=0.05, random_state=42, n_estimators=50)
            det.fit(X[:-1])
            score = float(det.decision_function(X[-1:])[0])
            is_outlier = int(det.predict(X[-1:])[0]) == 1
        except Exception:
            z = abs(float(rets[-1] - np.mean(rets[:-1]))) / max(float(np.std(rets[:-1])), 1e-9)
            score = round(z / 5.0, 4)
            is_outlier = z > 3.0

        if is_outlier or score > 0.15:
            ret_z = abs(float(rets[-1] - np.mean(rets[:-1]))) / max(float(np.std(rets[:-1])), 1e-9)
            vol_z = abs(float(vols[-1] - np.mean(vols[:-1]))) / max(float(np.std(vols[:-1])), 1e-9)
            cat = (
                "VOLUME_ANOMALY"
                if vol_z > ret_z and vol_z > 2.5
                else (
                    "VOLATILITY_SPIKE"
                    if ranges[-1] > 2.5 * float(np.mean(ranges[:-1]))
                    else "PRICE_SHOCK"
                )
            )
            sev = "HIGH" if score > 0.35 or ret_z > 4.0 else "MEDIUM"
            events.append(
                AnomalyEvent(
                    anomaly_id=f"ANM-{uuid4().hex[:10]}",
                    symbol=symbol,
                    timeframe=timeframe,
                    category=cat,
                    severity=sev,
                    anomaly_score=round(score, 4),
                    is_data_corruption=False,
                    relevant_features={
                        "latest_return": round(float(rets[-1]), 6),
                        "return_z": round(ret_z, 3),
                        "volume_z": round(vol_z, 3),
                    },
                    evidence=(
                        f"PyOD IForest score={score:.4f}, return_z={ret_z:.2f}, "
                        f"volume_z={vol_z:.2f}"
                    ),
                    model_version=self.version,
                    detected_at_utc=now,
                )
            )

        self.recent_anomalies[symbol] = events
        return events


class DriftDetectionEngine:
    """Monitors feature drift (KS-test), prediction drift & controlled Challenger flags."""

    def __init__(self) -> None:
        self.reports: dict[str, DriftReport] = {}

    def check_drift(
        self,
        model_id: str,
        X_ref: np.ndarray,
        X_curr: np.ndarray,
        feature_names: list[str],
        preds_ref: np.ndarray | None = None,
        preds_curr: np.ndarray | None = None,
    ) -> DriftReport:
        now = datetime.now(UTC)
        drifted_features: list[str] = []
        p_vals: list[float] = []

        if len(X_ref) >= 15 and len(X_curr) >= 15:
            for j, fname in enumerate(feature_names):
                _, pval = stats.ks_2samp(X_ref[:, j], X_curr[:, j])
                p_vals.append(float(pval))
                if pval < 0.01:
                    drifted_features.append(fname)

        pred_drift = False
        if (
            preds_ref is not None
            and preds_curr is not None
            and len(preds_ref) >= 10
            and len(preds_curr) >= 10
        ):
            _, p_pred = stats.ks_2samp(preds_ref, preds_curr)
            pred_drift = bool(p_pred < 0.01)

        data_drift = len(drifted_features) > 0
        drift_score = round(len(drifted_features) / max(1, len(feature_names)), 4)
        severity = (
            "HIGH"
            if drift_score >= 0.4
            else (
                "MEDIUM" if drift_score >= 0.2 or pred_drift else ("LOW" if data_drift else "NONE")
            )
        )
        rep = DriftReport(
            model_id=model_id,
            data_drift_detected=data_drift,
            concept_drift_detected=bool(data_drift and pred_drift),
            prediction_drift_detected=pred_drift,
            drift_score=drift_score,
            drifted_features=drifted_features,
            severity=severity,
            challenger_recommended=severity in {"MEDIUM", "HIGH"},
            details=(
                f"KS-test flagged {len(drifted_features)}/{len(feature_names)} features "
                f"(p < 0.01). Human approval required before any Challenger promotion."
            ),
            detected_at_utc=now,
        )
        self.reports[model_id] = rep
        return rep


class ExplainabilityEngine:
    """Computes local & global feature attributions using SHAP and LIME."""

    def __init__(self) -> None:
        self.cache: dict[str, ExplainabilityReport] = {}

    def explain(
        self,
        prediction_id: str,
        model_id: str,
        clf: Any,
        X_train: np.ndarray,
        X_sample: np.ndarray,
        feature_names: list[str],
        method: str = "SHAP",
    ) -> ExplainabilityReport:
        if prediction_id in self.cache and self.cache[prediction_id].method == method.upper():
            return self.cache[prediction_id]

        now = datetime.now(UTC)
        used_method = method.upper()
        base_val = 0.5
        out_val = float(clf.predict_proba(X_sample)[0, 1])
        contribs: list[float] = [0.0] * len(feature_names)

        if used_method == "SHAP":
            try:
                import shap

                explainer = shap.TreeExplainer(clf)
                sv = explainer.shap_values(X_sample)
                if isinstance(sv, list):
                    arr = np.array(sv[-1])[0]
                elif getattr(sv, "ndim", 1) == 3:
                    arr = sv[0, :, -1]
                else:
                    arr = np.array(sv)[0]
                contribs = [float(x) for x in arr[: len(feature_names)]]
                ev = explainer.expected_value
                base_val = float(ev[-1] if isinstance(ev, (list, np.ndarray)) else ev)
            except Exception:
                used_method = "LIME"

        if used_method == "LIME":
            try:
                from lime.lime_tabular import LimeTabularExplainer

                exp = LimeTabularExplainer(
                    X_train,
                    feature_names=feature_names,
                    class_names=["NOT_UP", "UP"],
                    mode="classification",
                    discretize_continuous=True,
                    random_state=42,
                )
                explanation = exp.explain_instance(
                    X_sample[0], clf.predict_proba, num_features=len(feature_names)
                )
                local_map = dict(explanation.local_exp.get(1, []))
                contribs = [float(local_map.get(i, 0.0)) for i in range(len(feature_names))]
            except Exception:
                used_method = "LINEAR_FALLBACK"

        if used_method == "LINEAR_FALLBACK":
            imps = getattr(
                clf, "feature_importances_", np.ones(len(feature_names)) / len(feature_names)
            )
            contribs = [float(imps[i]) * (out_val - 0.5) for i in range(len(feature_names))]

        paired = [
            FeatureContribution(
                feature=name,
                value=round(float(X_sample[0, i]), 6),
                contribution=round(float(contribs[i]), 6),
            )
            for i, name in enumerate(feature_names)
        ]
        pos = sorted(
            [p for p in paired if p.contribution >= 0], key=lambda x: x.contribution, reverse=True
        )
        neg = sorted([p for p in paired if p.contribution < 0], key=lambda x: x.contribution)
        global_imp = {
            name: round(float(abs(contribs[i])), 6) for i, name in enumerate(feature_names)
        }

        rep = ExplainabilityReport(
            prediction_id=prediction_id,
            model_id=model_id,
            method=used_method,
            base_value=round(base_val, 6),
            output_value=round(out_val, 6),
            top_positive=pos[:5],
            top_negative=neg[:5],
            global_importance=global_imp,
            generated_at_utc=now,
        )
        self.cache[prediction_id] = rep
        return rep


class MLflowTrackerAndRegistry:
    """Tracks local MLflow experiments and enforces human-approved model lifecycle."""

    def __init__(self, tracking_dir: Path, supabase: SupabaseStore) -> None:
        self.tracking_dir = tracking_dir
        self.tracking_dir.mkdir(parents=True, exist_ok=True)
        self.supabase = supabase
        self.models: dict[str, ModelRegistryEntry] = {}
        self.experiments: list[dict[str, Any]] = []

    def log_training_run(
        self,
        model_id: str,
        name: str,
        model_family: str,
        version: str,
        params: dict[str, Any],
        metrics: dict[str, float],
        calibration_metrics: dict[str, float],
    ) -> ModelRegistryEntry:
        now = datetime.now(UTC)
        run_id: str | None = None
        artifact_uri = str(self.tracking_dir / model_id)
        try:
            import mlflow

            mlflow.set_tracking_uri(self.tracking_dir.resolve().as_uri())
            mlflow.set_experiment("M11_Trading_Intelligence")
            with mlflow.start_run(run_name=f"{model_id}_{version}") as run:
                mlflow.log_params(params)
                mlflow.log_metrics({k: float(v) for k, v in metrics.items()})
                run_id = run.info.run_id
                artifact_uri = run.info.artifact_uri
        except Exception:
            run_id = f"local-run-{uuid4().hex[:8]}"

        entry = ModelRegistryEntry(
            model_id=model_id,
            name=name,
            model_family=model_family,
            version=version,
            stage=ModelStage.CHALLENGER,
            approval_status=ApprovalStatus.PENDING_HUMAN_APPROVAL,
            mlflow_run_id=run_id,
            artifact_path=artifact_uri,
            metrics=metrics,
            calibration_metrics=calibration_metrics,
            trained_at_utc=now,
            approved_by_human=False,
        )
        self.models[model_id] = entry
        self.experiments.append(
            {
                "run_id": run_id,
                "model_id": model_id,
                "model_family": model_family,
                "params": params,
                "metrics": metrics,
                "timestamp_utc": now.isoformat(),
            }
        )
        self._sync_supabase_ml_model(entry)
        return entry

    def approve_for_production(self, model_id: str) -> ModelRegistryEntry | None:
        entry = self.models.get(model_id)
        if not entry:
            return None
        entry.stage = ModelStage.PRODUCTION
        entry.approval_status = ApprovalStatus.APPROVED
        entry.approved_by_human = True
        self._sync_supabase_ml_model(entry)
        return entry

    def rollback_model(self, model_id: str) -> ModelRegistryEntry | None:
        entry = self.models.get(model_id)
        if not entry:
            return None
        entry.stage = ModelStage.ARCHIVED
        entry.approval_status = ApprovalStatus.REJECTED
        entry.approved_by_human = False
        self._sync_supabase_ml_model(entry)
        return entry

    def _sync_supabase_ml_model(self, entry: ModelRegistryEntry) -> None:
        if self.supabase.database_client is None:
            return
        try:
            self.supabase.database_client.table("ml_models").upsert(
                {
                    "model_id": entry.model_id,
                    "model_type": entry.model_family,
                    "version": entry.version,
                    "mlflow_run_id": entry.mlflow_run_id,
                    "artifact_uri": entry.artifact_path,
                    "status": entry.stage.value,
                    "approved_by_human": entry.approved_by_human,
                },
                on_conflict="model_id",
            ).execute()
        except Exception:
            pass
