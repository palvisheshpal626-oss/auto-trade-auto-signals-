"""River online ML, statistical drift monitoring, and local MLflow experiment tracking for M21."""

from __future__ import annotations

import json
import math
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
from loguru import logger
from scipy.stats import ks_2samp, wasserstein_distance


class RiverOnlineLearner:
    """Incremental online learner using river (learns strictly after trade close)."""

    def __init__(self) -> None:
        from river import compose, linear_model, metrics, preprocessing

        self.pipeline = compose.Pipeline(
            preprocessing.StandardScaler(),
            linear_model.LogisticRegression(),
        )
        self.accuracy = metrics.Accuracy()
        self.logloss = metrics.LogLoss()
        self.samples_learned: int = 0
        self.skipped_breakeven: int = 0
        self.duplicate_blocked: int = 0
        self.invalid_samples: int = 0
        self.wins_learned: int = 0
        self.losses_learned: int = 0
        self.eval_correct: int = 0
        self.eval_total: int = 0
        self.learned_trade_ids: set[str] = set()
        self.last_updated_utc: str | None = None

    @staticmethod
    def _extract_features(record: dict[str, Any]) -> dict[str, float]:
        strat = str(record.get("strategy_id") or "UNKNOWN")
        sym = str(record.get("symbol") or "UNKNOWN")
        return {
            "direction_buy": 1.0 if str(record.get("direction", "")).upper() == "BUY" else 0.0,
            "holding_minutes": float(record.get("holding_seconds") or 0.0) / 60.0,
            "is_reconciled": 1.0 if str(record.get("reconciliation_status")) == "RECONCILED" else 0.0,
            "strategy_idx": float(sum(ord(c) for c in strat) % 97) / 97.0,
            "symbol_idx": float(sum(ord(c) for c in sym) % 97) / 97.0,
            "entry_volatility": float(record.get("entry_volatility") or 0.0),
            "entry_spread": float(record.get("entry_spread") or 0.0),
            "predicted_probability": float(record.get("predicted_probability") or 0.5),
            "r_planned": float(record.get("r_multiple") or 0.0),
        }

    def predict_proba_win(self, features: dict[str, float]) -> float:
        if self.samples_learned < 5:
            return 0.5
        proba = self.pipeline.predict_proba_one(features)
        return round(float(proba.get(True, 0.5)), 4)

    def learn_from_closed_trade(self, record: dict[str, Any]) -> bool:
        tid = str(record.get("trade_id") or "")
        if not tid:
            self.invalid_samples += 1
            return False
        if tid in self.learned_trade_ids:
            self.duplicate_blocked += 1
            return False
        outcome = str(record.get("outcome") or "")
        if outcome == "BREAKEVEN":
            self.skipped_breakeven += 1
            self.learned_trade_ids.add(tid)
            return False
        if outcome not in ("WIN", "LOSS"):
            self.invalid_samples += 1
            return False

        feats = self._extract_features(record)
        y = outcome == "WIN"
        if self.samples_learned >= 1:
            y_pred_prob = self.pipeline.predict_proba_one(feats)
            y_pred = bool(y_pred_prob.get(True, 0.5) >= 0.5)
            self.accuracy.update(y, y_pred)
            self.logloss.update(y, y_pred_prob)
            self.eval_total += 1
            if y_pred == y:
                self.eval_correct += 1

        self.pipeline.learn_one(feats, y)
        self.learned_trade_ids.add(tid)
        self.samples_learned += 1
        if y:
            self.wins_learned += 1
        else:
            self.losses_learned += 1
        self.last_updated_utc = datetime.now(UTC).isoformat()
        return True

    def get_metrics(self) -> dict[str, Any]:
        acc = round(float(self.accuracy.get()), 4) if self.samples_learned >= 2 else None
        ll = round(float(self.logloss.get()), 4) if self.samples_learned >= 2 else None
        maj_acc = (
            round(max(self.wins_learned, self.losses_learned) / self.samples_learned, 4)
            if self.samples_learned >= 1
            else None
        )
        const_ll = None
        if self.samples_learned >= 2 and 0 < self.wins_learned < self.samples_learned:
            p = self.wins_learned / self.samples_learned
            const_ll = round(-(p * math.log(p) + (1.0 - p) * math.log(1.0 - p)), 4)
        return {
            "library": "river",
            "samples_learned": self.samples_learned,
            "wins_learned": self.wins_learned,
            "losses_learned": self.losses_learned,
            "skipped_breakeven": self.skipped_breakeven,
            "duplicate_blocked": self.duplicate_blocked,
            "invalid_samples": self.invalid_samples,
            "accuracy": acc,
            "log_loss": ll,
            "majority_baseline_accuracy": maj_acc,
            "constant_baseline_log_loss": const_ll,
            "beats_majority_baseline": bool(acc is not None and maj_acc is not None and acc > maj_acc),
            "beats_logloss_baseline": bool(ll is not None and const_ll is not None and ll < const_ll),
            "last_updated_utc": self.last_updated_utc,
        }


def compute_psi(expected: list[float], actual: list[float], bins: int = 8) -> float:
    """Population Stability Index (PSI) between baseline and recent distributions."""
    if len(expected) < 5 or len(actual) < 5:
        return 0.0
    e_arr = np.asarray(expected, dtype=float)
    a_arr = np.asarray(actual, dtype=float)
    quantiles = np.linspace(0, 100, bins + 1)
    edges = np.unique(np.percentile(e_arr, quantiles))
    if len(edges) < 2:
        return 0.0
    e_cnt, _ = np.histogram(e_arr, bins=edges)
    a_cnt, _ = np.histogram(a_arr, bins=edges)
    e_pct = np.clip(e_cnt / max(len(e_arr), 1), 1e-4, 1.0)
    a_pct = np.clip(a_cnt / max(len(a_arr), 1), 1e-4, 1.0)
    psi = float(np.sum((a_pct - e_pct) * np.log(a_pct / e_pct)))
    return round(max(0.0, psi), 4) if math.isfinite(psi) else 0.0


def evaluate_distribution_drift(
    baseline_values: list[float],
    recent_values: list[float],
    *,
    feature_name: str = "net_pnl",
) -> dict[str, Any]:
    """Statistical drift check (KS + Wasserstein + PSI) compatible with Python 3.13 / pandas 3.x."""
    if len(baseline_values) < 5 or len(recent_values) < 5:
        return {
            "feature": feature_name,
            "drift_detected": False,
            "ks_statistic": 0.0,
            "p_value": 1.0,
            "wasserstein": 0.0,
            "psi": 0.0,
            "status": "INSUFFICIENT_DATA",
        }
    ks_stat, p_val = ks_2samp(baseline_values, recent_values)
    w_dist = wasserstein_distance(baseline_values, recent_values)
    psi = compute_psi(baseline_values, recent_values)
    drifted = bool(p_val < 0.05 or psi >= 0.25)
    return {
        "feature": feature_name,
        "drift_detected": drifted,
        "ks_statistic": round(float(ks_stat), 4),
        "p_value": round(float(p_val), 4),
        "wasserstein": round(float(w_dist), 4),
        "psi": psi,
        "status": "DRIFT_DETECTED" if drifted else "STABLE",
    }


def evaluate_evidently_drift(
    reference_rows: list[dict[str, Any]],
    current_rows: list[dict[str, Any]],
    *,
    timeout_sec: float = 20.0,
) -> dict[str, Any]:
    """Run Evidently 0.7.23 via isolated .venv_evidently sidecar, falling back to SciPy/PSI."""
    if len(reference_rows) < 5 or len(current_rows) < 5:
        return {
            "library": "evidently_or_scipy",
            "status": "INSUFFICIENT_DATA",
            "drift_detected": False,
            "drifted_columns": 0,
            "total_columns": 0,
            "share_drifted": 0.0,
            "data_quality": {
                "reference_rows": len(reference_rows),
                "current_rows": len(current_rows),
            },
        }

    backend_root = Path(__file__).resolve().parents[2]
    ev_python = backend_root / ".venv_evidently" / "Scripts" / "python.exe"
    worker_py = Path(__file__).resolve().parent / "evidently_worker.py"

    if ev_python.exists() and worker_py.exists():
        try:
            proc = subprocess.run(
                [str(ev_python), str(worker_py)],
                input=json.dumps({"reference": reference_rows, "current": current_rows}),
                capture_output=True,
                text=True,
                timeout=timeout_sec,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                return json.loads(proc.stdout)
        except Exception as exc:
            logger.warning("Evidently sidecar fallback triggered: {}", exc)

    # Fallback: SciPy KS + Wasserstein + PSI on numeric columns
    cols = [k for k in reference_rows[0].keys() if isinstance(reference_rows[0].get(k), (int, float))]
    col_details: dict[str, Any] = {}
    drifted_cols = 0
    for c in cols:
        b_vals = [float(r[c]) for r in reference_rows if r.get(c) is not None]
        c_vals = [float(r[c]) for r in current_rows if r.get(c) is not None]
        res = evaluate_distribution_drift(b_vals, c_vals, feature_name=c)
        col_details[c] = res
        if res.get("drift_detected"):
            drifted_cols += 1
    return {
        "library": "scipy_psi_fallback",
        "status": "DRIFT_DETECTED" if drifted_cols > 0 else "STABLE",
        "drift_detected": drifted_cols > 0,
        "drifted_columns": drifted_cols,
        "total_columns": len(cols),
        "share_drifted": round(drifted_cols / max(len(cols), 1), 4),
        "columns": col_details,
        "data_quality": {
            "reference_rows": len(reference_rows),
            "current_rows": len(current_rows),
        },
    }


class LocalMLflowTracker:
    """Local file/SQLite-backed MLflow experiment & model version tracker (no cloud required)."""

    def __init__(self, tracking_dir: Path | None = None) -> None:
        base_dir = tracking_dir or Path("E:/AI tool for tr/data/mlflow")
        base_dir.mkdir(parents=True, exist_ok=True)
        self.tracking_uri = f"sqlite:///{(base_dir / 'mlflow.db').as_posix()}"
        self.experiment_name = "AITS_M21_Strategy_Evolution"
        self._initialized = False

    def _ensure(self) -> Any:
        import mlflow

        if not self._initialized:
            mlflow.set_tracking_uri(self.tracking_uri)
            mlflow.set_experiment(self.experiment_name)
            self._initialized = True
        return mlflow

    def log_experiment_run(
        self,
        *,
        run_name: str,
        params: dict[str, Any],
        metrics: dict[str, float],
        tags: dict[str, str] | None = None,
    ) -> str | None:
        try:
            mlflow = self._ensure()
            with mlflow.start_run(run_name=run_name) as run:
                clean_params = {str(k): str(v)[:250] for k, v in params.items()}
                clean_metrics = {
                    str(k): float(v)
                    for k, v in metrics.items()
                    if v is not None and math.isfinite(float(v))
                }
                if clean_params:
                    mlflow.log_params(clean_params)
                if clean_metrics:
                    mlflow.log_metrics(clean_metrics)
                if tags:
                    mlflow.set_tags({str(k): str(v) for k, v in tags.items()})
                return str(run.info.run_id)
        except Exception as exc:
            logger.warning("MLflow local logging warning: {}", exc)
            return None
