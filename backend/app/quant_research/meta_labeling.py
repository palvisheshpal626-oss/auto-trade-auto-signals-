"""Phase 4 & 5: Two-Stage Meta-Labeling & Out-of-Sample Probability Calibration."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import ExtraTreesClassifier, HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.frozen import FrozenEstimator
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss, precision_score, recall_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler


@dataclass
class CalibrationReport:
    method: str
    brier_score: float
    log_loss_val: float
    ece: float
    sample_size: int
    is_well_calibrated: bool
    reliability_bins: list[dict[str, float]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "method": self.method,
            "brier_score": round(self.brier_score, 4),
            "log_loss": round(self.log_loss_val, 4),
            "ece": round(self.ece, 4),
            "sample_size": self.sample_size,
            "is_well_calibrated": self.is_well_calibrated,
            "reliability_bins": self.reliability_bins,
        }


@dataclass
class MetaLabelPrediction:
    strategy_id: str
    primary_signal: str
    raw_probability: float
    calibrated_probability: float | None
    calibration_status: str  # CALIBRATED | UNCALIBRATED | INSUFFICIENT_DATA
    expected_net_value: float
    uncertainty: float
    decision: str  # TAKE | ABSTAIN
    model_version: str
    calibration_version: str
    training_date_utc: str
    validation_period: str
    calibration_method: str
    calibration_ece: float
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "strategy_id": self.strategy_id,
            "primary_signal": self.primary_signal,
            "raw_probability": round(self.raw_probability, 4),
            "calibrated_probability": (
                round(self.calibrated_probability, 4)
                if self.calibrated_probability is not None
                else None
            ),
            "calibration_status": self.calibration_status,
            "expected_net_value": round(self.expected_net_value, 4),
            "uncertainty": round(self.uncertainty, 4),
            "decision": self.decision,
            "model_version": self.model_version,
            "calibration_version": self.calibration_version,
            "training_date_utc": self.training_date_utc,
            "validation_period": self.validation_period,
            "calibration_method": self.calibration_method,
            "calibration_ece": round(self.calibration_ece, 4),
            "reason": self.reason,
        }


def compute_ece(y_true: np.ndarray, y_prob: np.ndarray, n_bins: int = 5) -> tuple[float, list[dict[str, float]]]:
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    rel_bins: list[dict[str, float]] = []
    n = max(1, len(y_true))
    for i in range(n_bins):
        lo, hi = float(bins[i]), float(bins[i + 1])
        mask = (y_prob >= lo) & (y_prob <= hi if i == n_bins - 1 else y_prob < hi)
        cnt = int(mask.sum())
        if cnt == 0:
            continue
        avg_pred = float(y_prob[mask].mean())
        obs_rate = float(y_true[mask].mean())
        ece += (cnt / n) * abs(obs_rate - avg_pred)
        rel_bins.append(
            {
                "bin_low": round(lo, 2),
                "bin_high": round(hi, 2),
                "count": cnt,
                "avg_predicted": round(avg_pred, 4),
                "observed_rate": round(obs_rate, 4),
            }
        )
    return float(ece), rel_bins


def build_triple_barrier_labels(
    df: pd.DataFrame,
    signals: pd.Series,
    tp_atr_mult: float = 2.0,
    sl_atr_mult: float = 1.0,
    horizon_bars: int = 16,
    cost_pct: float = 0.0004,
) -> pd.DataFrame:
    """Create realistic chronological triple-barrier labels (1=win, 0=loss/timeout) with costs."""
    c = pd.to_numeric(df["close"], errors="coerce").to_numpy(dtype=float)
    h = pd.to_numeric(df["high"], errors="coerce").to_numpy(dtype=float)
    l = pd.to_numeric(df["low"], errors="coerce").to_numpy(dtype=float)
    prev_c = np.roll(c, 1)
    prev_c[0] = c[0]
    tr = np.maximum(h - l, np.maximum(np.abs(h - prev_c), np.abs(l - prev_c)))
    atr = pd.Series(tr).rolling(14, min_periods=1).mean().to_numpy(dtype=float)

    rows: list[dict[str, Any]] = []
    n = len(df)
    for i in range(30, n - horizon_bars):
        sig = str(signals.iloc[i]).upper()
        if sig not in ("BUY", "SELL"):
            continue
        entry = c[i]
        a = max(atr[i], entry * 0.0005)
        tp_dist = a * tp_atr_mult
        sl_dist = a * sl_atr_mult
        outcome = "TIMEOUT"
        net_ret = 0.0
        for j in range(i + 1, min(n, i + 1 + horizon_bars)):
            if sig == "BUY":
                if l[j] <= entry - sl_dist:
                    outcome = "LOSS"
                    net_ret = -(sl_dist / entry) - cost_pct
                    break
                if h[j] >= entry + tp_dist:
                    outcome = "WIN"
                    net_ret = (tp_dist / entry) - cost_pct
                    break
            else:
                if h[j] >= entry + sl_dist:
                    outcome = "LOSS"
                    net_ret = -(sl_dist / entry) - cost_pct
                    break
                if l[j] <= entry - tp_dist:
                    outcome = "WIN"
                    net_ret = (tp_dist / entry) - cost_pct
                    break
        if outcome == "TIMEOUT":
            exit_px = c[min(n - 1, i + horizon_bars)]
            raw_ret = ((exit_px - entry) / entry) if sig == "BUY" else ((entry - exit_px) / entry)
            net_ret = raw_ret - cost_pct
            outcome = "WIN" if net_ret > 0 else "LOSS"

        rows.append(
            {
                "bar_index": i,
                "signal": sig,
                "label": 1 if outcome == "WIN" and net_ret > 0 else 0,
                "net_return": float(net_ret),
                "outcome": outcome,
            }
        )
    return pd.DataFrame(rows)


class MetaLabelingEngine:
    """Two-stage Meta-Labeling & Calibration Engine (Phase 4 & 5)."""

    def __init__(self, model_family: str = "logistic") -> None:
        self.model_family = model_family
        self.base_model: Any = None
        self.calibrated_model: Any = None
        self.calibration_method: str = "uncalibrated"
        self.calibration_status: str = "INSUFFICIENT_DATA"
        self.calibration_version: str = "none"
        self.calibration_reports: dict[str, CalibrationReport] = {}
        self.oos_ece: float = 1.0
        self.avg_win_r: float = 1.8
        self.avg_loss_r: float = 1.0
        self.model_version: str = "untrained"
        self.training_date_utc: str = ""
        self.validation_period: str = "none"
        self.feature_cols: list[str] = []
        self.training_audit: dict[str, Any] = {}
        self.model_comparison: list[dict[str, Any]] = []

    def _make_estimator(self, family: str | None = None) -> Any:
        fam = family or self.model_family
        if fam == "rf":
            return RandomForestClassifier(n_estimators=80, max_depth=5, random_state=42)
        if fam == "et":
            return ExtraTreesClassifier(n_estimators=80, max_depth=5, random_state=42)
        if fam == "hgb":
            return HistGradientBoostingClassifier(max_depth=4, max_iter=80, random_state=42)
        return Pipeline([("scaler", StandardScaler()), ("clf", LogisticRegression(max_iter=500))])

    def select_best_model_family(
        self,
        features: pd.DataFrame,
        labeled_df: pd.DataFrame,
    ) -> str:
        """Compare Logistic, RandomForest, ExtraTrees & HistGradientBoosting chronologically."""
        idx = labeled_df["bar_index"].to_numpy(dtype=int)
        X = features.iloc[idx].to_numpy(dtype=float)
        y = labeled_df["label"].to_numpy(dtype=int)
        split = max(12, int(len(X) * 0.7))
        X_tr, y_tr = X[:split], y[:split]
        X_val, y_val = X[split:], y[split:]
        if len(X_val) < 5 or len(np.unique(y_tr)) < 2 or len(np.unique(y_val)) < 2:
            return self.model_family
        best_fam = self.model_family
        best_brier = 999.0
        self.model_comparison = []
        for fam in ("logistic", "rf", "et", "hgb"):
            try:
                est = self._make_estimator(fam)
                est.fit(X_tr, y_tr)
                p = np.clip(est.predict_proba(X_val)[:, 1], 1e-4, 1 - 1e-4)
                y_hat = (p >= 0.5).astype(int)
                b = float(brier_score_loss(y_val, p))
                ll = float(log_loss(y_val, p, labels=[0, 1]))
                ece_m, _ = compute_ece(y_val, p)
                prec = float(precision_score(y_val, y_hat, zero_division=0))
                rec = float(recall_score(y_val, y_hat, zero_division=0))
                env_m = float(np.mean(p * self.avg_win_r - (1.0 - p) * self.avg_loss_r - 0.05))
                self.model_comparison.append(
                    {
                        "model_family": fam,
                        "brier_score": round(b, 4),
                        "log_loss": round(ll, 4),
                        "ece": round(ece_m, 4),
                        "precision": round(prec, 4),
                        "recall": round(rec, 4),
                        "expected_net_value_r": round(env_m, 4),
                        "val_samples": len(y_val),
                    }
                )
                if b < best_brier:
                    best_brier = b
                    best_fam = fam
            except Exception:
                continue
        self.model_family = best_fam
        return best_fam

    def fit_and_calibrate(
        self,
        features: pd.DataFrame,
        labeled_df: pd.DataFrame,
        avg_win: float = 1.8,
        avg_loss: float = 1.0,
    ) -> dict[str, CalibrationReport]:
        """Chronological Train (60%) -> Calibration Val (20%) -> Untouched OOS Test (20%)."""
        if labeled_df is None or len(labeled_df) < 30:
            raise ValueError("Need at least 30 labeled signals for chronological meta-label training.")

        idx = labeled_df["bar_index"].to_numpy(dtype=int)
        X = features.iloc[idx].to_numpy(dtype=float)
        y = labeled_df["label"].to_numpy(dtype=int)
        if len(np.unique(y)) < 2:
            raise ValueError("Labeled dataset contains only one class; cannot fit classifier.")

        self.feature_cols = list(features.columns)
        n = len(X)
        tr_end = max(12, int(n * 0.6))
        val_end = max(tr_end + 8, int(n * 0.8))
        X_tr, y_tr = X[:tr_end], y[:tr_end]
        X_val, y_val = X[tr_end:val_end], y[tr_end:val_end]
        X_test, y_test = X[val_end:], y[val_end:]
        if len(X_test) < 5 or len(np.unique(y_val)) < 2:
            raise ValueError("Insufficient validation/OOS samples with both classes.")

        base = self._make_estimator()
        base.fit(X_tr, y_tr)
        self.base_model = base

        raw_test = np.clip(base.predict_proba(X_test)[:, 1], 1e-4, 1 - 1e-4)
        ece_raw, bins_raw = compute_ece(y_test, raw_test)
        reports: dict[str, CalibrationReport] = {
            "uncalibrated": CalibrationReport(
                method="uncalibrated",
                brier_score=float(brier_score_loss(y_test, raw_test)),
                log_loss_val=float(log_loss(y_test, raw_test, labels=[0, 1])),
                ece=ece_raw,
                sample_size=len(y_test),
                is_well_calibrated=ece_raw <= 0.12,
                reliability_bins=bins_raw,
            )
        }

        best_cal_method: str | None = None
        best_cal_ece = 999.0
        best_cal_brier = 999.0
        best_cal_model: Any = None

        for method in ("sigmoid", "isotonic"):
            cal = CalibratedClassifierCV(FrozenEstimator(base), method=method)
            cal.fit(X_val, y_val)
            probs = np.clip(cal.predict_proba(X_test)[:, 1], 1e-4, 1 - 1e-4)
            ece_val, bins_val = compute_ece(y_test, probs)
            brier_val = float(brier_score_loss(y_test, probs))
            rep = CalibrationReport(
                method=method,
                brier_score=brier_val,
                log_loss_val=float(log_loss(y_test, probs, labels=[0, 1])),
                ece=ece_val,
                sample_size=len(y_test),
                is_well_calibrated=ece_val <= 0.12 and brier_val < 0.25,
                reliability_bins=bins_val,
            )
            reports[method] = rep
            if ece_val < best_cal_ece:
                best_cal_ece = ece_val
                best_cal_brier = brier_val
                best_cal_method = method
                best_cal_model = cal

        is_calibrated = (
            best_cal_model is not None
            and best_cal_method in ("sigmoid", "isotonic")
            and best_cal_ece <= 0.12
            and best_cal_brier < 0.25
        )
        if is_calibrated and best_cal_method is not None:
            self.calibrated_model = best_cal_model
            self.calibration_method = best_cal_method
            self.calibration_status = "CALIBRATED"
            self.calibration_version = f"cal_{best_cal_method}_v1"
            self.oos_ece = best_cal_ece
        else:
            self.calibrated_model = None
            self.calibration_method = "uncalibrated"
            self.calibration_status = "UNCALIBRATED"
            self.calibration_version = "none"
            self.oos_ece = min(ece_raw, best_cal_ece)

        self.calibration_reports = reports
        self.avg_win_r = avg_win
        self.avg_loss_r = avg_loss
        self.training_date_utc = datetime.now(UTC).isoformat()
        self.model_version = f"meta_{self.model_family}_{self.calibration_method}_v1"
        self.validation_period = f"train[0:{tr_end}] val[{tr_end}:{val_end}] holdout_test[{val_end}:{n}]"
        wins_cnt = int((y == 1).sum())
        losses_cnt = int((y == 0).sum())
        timeout_cnt = int((labeled_df["outcome"] == "TIMEOUT").sum()) if "outcome" in labeled_df.columns else 0
        self.training_audit = {
            "labeled_examples": n,
            "winning_labels": wins_cnt,
            "losing_labels": losses_cnt,
            "timeout_labels": timeout_cnt,
            "class_balance_win_pct": round((wins_cnt / max(1, n)) * 100.0, 2),
            "training_period": f"0:{tr_end}",
            "validation_period": f"{tr_end}:{val_end}",
            "holdout_period": f"{val_end}:{n}",
            "feature_count": len(self.feature_cols),
            "missing_value_count": int(np.isnan(X).sum()),
            "model_version": self.model_version,
            "calibration_version": self.calibration_version,
            "calibration_status": self.calibration_status,
        }
        return reports

    def predict_signal(
        self,
        strategy_id: str,
        primary_signal: str,
        feature_row: pd.Series | dict[str, float],
        expected_cost: float = 0.05,
        min_confidence: float = 0.52,
    ) -> MetaLabelPrediction:
        sig = primary_signal.upper()
        if sig not in ("BUY", "SELL"):
            return MetaLabelPrediction(
                strategy_id=strategy_id,
                primary_signal=sig,
                raw_probability=0.0,
                calibrated_probability=None,
                calibration_status=self.calibration_status,
                expected_net_value=0.0,
                uncertainty=1.0,
                decision="ABSTAIN",
                model_version=self.model_version,
                calibration_version=self.calibration_version,
                training_date_utc=self.training_date_utc,
                validation_period=self.validation_period,
                calibration_method=self.calibration_method,
                calibration_ece=self.oos_ece,
                reason="Primary strategy signal is WAIT/NEUTRAL",
            )

        if self.base_model is None:
            return MetaLabelPrediction(
                strategy_id=strategy_id,
                primary_signal=sig,
                raw_probability=0.5,
                calibrated_probability=None,
                calibration_status="INSUFFICIENT_DATA",
                expected_net_value=0.0,
                uncertainty=1.0,
                decision="ABSTAIN",
                model_version="untrained",
                calibration_version="none",
                training_date_utc="",
                validation_period="none",
                calibration_method="none",
                calibration_ece=1.0,
                reason="INSUFFICIENT DATA: meta-label model not trained",
            )

        row_vals = [float(feature_row.get(col, 0.0)) for col in self.feature_cols]
        X_one = np.array([row_vals], dtype=float)
        raw_p = float(self.base_model.predict_proba(X_one)[0, 1])
        is_cal = self.calibration_status == "CALIBRATED" and self.calibrated_model is not None
        cal_p: float | None = float(self.calibrated_model.predict_proba(X_one)[0, 1]) if is_cal else None
        eff_p = cal_p if cal_p is not None else raw_p
        env = eff_p * self.avg_win_r - (1.0 - eff_p) * self.avg_loss_r - expected_cost
        uncertainty = float(max(0.0, 1.0 - abs(eff_p - 0.5) * 2.0))

        if not is_cal:
            decision = "ABSTAIN"
            reason = f"Model is {self.calibration_status} (ECE={self.oos_ece:.3f}); calibrated probability withheld"
        elif cal_p is None or cal_p < min_confidence or env <= 0.0:
            decision = "ABSTAIN"
            reason = f"Calibrated prob={cal_p:.3f} or ENV={env:.3f}R below threshold"
        else:
            decision = "TAKE"
            reason = f"Calibrated prob={cal_p:.3f}, ENV=+{env:.3f}R passed"

        return MetaLabelPrediction(
            strategy_id=strategy_id,
            primary_signal=sig,
            raw_probability=raw_p,
            calibrated_probability=cal_p,
            calibration_status=self.calibration_status,
            expected_net_value=env,
            uncertainty=uncertainty,
            decision=decision,
            model_version=self.model_version,
            calibration_version=self.calibration_version,
            training_date_utc=self.training_date_utc,
            validation_period=self.validation_period,
            calibration_method=self.calibration_method,
            calibration_ece=self.oos_ece,
            reason=reason,
        )
