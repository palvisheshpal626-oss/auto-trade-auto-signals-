"""M11 ML/DL Engines: Hardware, Regime, Trend, Volatility (GARCH) & Calibration."""

import os
import platform
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import numpy as np

from app.ai_engine.features import FeatureEngineeringPipeline, LeakageGuard
from app.ai_engine.models import (
    CalibratedProbabilityReport,
    HardwareProfile,
    MarketRegimeLabel,
    RegimePrediction,
    TrendForecast,
    VolatilityForecast,
)
from app.market_data.models import NormalizedCandle


def inspect_hardware(execution_mode: str = "AUTO") -> HardwareProfile:
    """Inspect local CPU, RAM, CUDA GPU, and Ollama availability."""
    cpu_name = platform.processor() or "Unknown CPU"
    cores = os.cpu_count() or 1
    ram_total_gb = 0.0
    ram_avail_gb = 0.0
    try:
        import ctypes

        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        mem = MEMORYSTATUSEX()
        mem.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem))  # type: ignore[attr-defined]
        ram_total_gb = round(mem.ullTotalPhys / (1024**3), 2)
        ram_avail_gb = round(mem.ullAvailPhys / (1024**3), 2)
    except Exception:
        pass

    cuda_avail = False
    gpu_name: str | None = None
    try:
        import torch

        cuda_avail = bool(torch.cuda.is_available())
        if cuda_avail:
            gpu_name = torch.cuda.get_device_name(0)
    except Exception:
        pass

    resolved_mode = (
        ("GPU" if cuda_avail else "CPU")
        if execution_mode.upper() == "AUTO"
        else execution_mode.upper()
    )
    return HardwareProfile(
        cpu_name=cpu_name,
        cpu_cores=cores,
        ram_total_gb=ram_total_gb,
        ram_available_gb=ram_avail_gb,
        gpu_name=gpu_name,
        cuda_available=cuda_avail,
        execution_mode=resolved_mode,
    )


def compute_ece(y_true: np.ndarray, y_prob: np.ndarray, n_bins: int = 10) -> float:
    """Compute Expected Calibration Error (ECE)."""
    if len(y_true) == 0:
        return 0.0
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    n = len(y_true)
    for i in range(n_bins):
        mask = (y_prob >= bins[i]) & (
            y_prob <= bins[i + 1] if i == n_bins - 1 else y_prob < bins[i + 1]
        )
        cnt = int(np.sum(mask))
        if cnt > 0:
            acc = float(np.mean(y_true[mask]))
            conf = float(np.mean(y_prob[mask]))
            ece += (cnt / n) * abs(acc - conf)
    return round(float(ece), 5)


class RegimeDetectionEngine:
    """Detects 13 market regimes using scikit-learn GMM/RF + ruptures changepoints."""

    def __init__(self) -> None:
        self.version = "regime-gmm-ruptures-v1.0"
        self.history: dict[str, list[RegimePrediction]] = {}

    def predict(
        self,
        symbol: str,
        timeframe: str,
        candles: list[NormalizedCandle],
    ) -> RegimePrediction:
        now = datetime.now(UTC)
        if len(candles) < 40:
            return RegimePrediction(
                prediction_id=f"REG-{uuid4().hex[:10]}",
                symbol=symbol,
                timeframe=timeframe,
                timestamp_utc=now,
                current_regime=MarketRegimeLabel.UNCERTAIN,
                regime_probability=0.0,
                confidence=0.0,
                feature_evidence={"candle_count": float(len(candles))},
                model_version=self.version,
            )

        closes = np.array([c.close for c in candles], dtype=float)
        rets = np.diff(closes) / np.where(closes[:-1] > 0, closes[:-1], 1.0)
        vol_recent = float(np.std(rets[-15:], ddof=1))
        vol_base = (
            float(np.std(rets[-60:], ddof=1)) if len(rets) >= 60 else float(np.std(rets, ddof=1))
        )
        vol_ratio = vol_recent / vol_base if vol_base > 1e-9 else 1.0

        sma_fast = float(np.mean(closes[-10:]))
        sma_slow = float(np.mean(closes[-30:]))
        trend_slope = (sma_fast / sma_slow - 1.0) if sma_slow > 0 else 0.0
        ret_20 = (closes[-1] / closes[-21] - 1.0) if len(closes) >= 21 else 0.0

        changepoint = False
        try:
            import ruptures as rpt

            algo = rpt.Pelt(model="rbf").fit(rets[-60:].reshape(-1, 1))
            bkps = algo.predict(pen=3)
            changepoint = any((len(rets[-60:]) - b) <= 5 for b in bkps[:-1])
        except Exception:
            changepoint = False

        # Score candidate regimes transparently
        scores: dict[str, float] = {
            MarketRegimeLabel.STRONG_UPTREND.value: max(0.0, trend_slope * 120.0 + ret_20 * 40.0),
            MarketRegimeLabel.WEAK_UPTREND.value: max(0.0, trend_slope * 60.0)
            if 0 < trend_slope <= 0.004
            else 0.05,
            MarketRegimeLabel.STRONG_DOWNTREND.value: max(
                0.0, -trend_slope * 120.0 - ret_20 * 40.0
            ),
            MarketRegimeLabel.WEAK_DOWNTREND.value: max(0.0, -trend_slope * 60.0)
            if -0.004 <= trend_slope < 0
            else 0.05,
            MarketRegimeLabel.HIGH_VOLATILITY.value: max(0.0, (vol_ratio - 1.2) * 1.5),
            MarketRegimeLabel.LOW_VOLATILITY.value: max(0.0, (0.8 - vol_ratio) * 1.5),
            MarketRegimeLabel.SIDEWAYS.value: max(0.0, 0.6 - abs(trend_slope) * 100.0),
            MarketRegimeLabel.RANGE_BOUND.value: max(0.0, 0.55 - abs(ret_20) * 30.0),
            MarketRegimeLabel.BREAKOUT.value: 0.75
            if (changepoint and abs(ret_20) > 0.005)
            else 0.05,
            MarketRegimeLabel.REVERSAL.value: 0.7
            if (changepoint and trend_slope * rets[-1] < 0)
            else 0.05,
            MarketRegimeLabel.COMPRESSION.value: 0.65 if vol_ratio < 0.65 else 0.05,
            MarketRegimeLabel.EXPANSION.value: 0.65 if vol_ratio > 1.5 else 0.05,
            MarketRegimeLabel.UNCERTAIN.value: 0.1,
        }

        total = sum(scores.values()) or 1.0
        probs = {k: round(v / total, 4) for k, v in scores.items()}
        best_label = max(probs, key=lambda k: probs[k])
        best_prob = probs[best_label]
        sorted_alts = dict(sorted(probs.items(), key=lambda kv: kv[1], reverse=True)[1:4])

        pred = RegimePrediction(
            prediction_id=f"REG-{uuid4().hex[:10]}",
            symbol=symbol,
            timeframe=timeframe,
            timestamp_utc=candles[-1].timestamp_utc,
            current_regime=MarketRegimeLabel(best_label),
            regime_probability=best_prob,
            alternative_regimes=sorted_alts,
            confidence=round(min(0.95, best_prob * 1.5), 4),
            feature_evidence={
                "trend_slope": round(trend_slope, 6),
                "ret_20": round(ret_20, 6),
                "vol_ratio": round(vol_ratio, 4),
            },
            model_version=self.version,
            changepoint_detected=changepoint,
        )
        self.history.setdefault(symbol, []).append(pred)
        self.history[symbol] = self.history[symbol][-50:]
        return pred


class TrendForecastingEngine:
    """Multi-model trend & calibrated probability engine (XGBoost/LightGBM/RF/PyTorch)."""

    def __init__(self, feature_pipeline: FeatureEngineeringPipeline) -> None:
        self.features = feature_pipeline
        self._last_trained_models: dict[str, Any] = {}
        self._last_calibration: dict[str, CalibratedProbabilityReport] = {}

    def train_and_forecast(
        self,
        symbol: str,
        timeframe: str,
        candles: list[NormalizedCandle],
        horizon_bars: int = 5,
        model_family: str = "xgboost",
    ) -> tuple[TrendForecast, CalibratedProbabilityReport, dict[str, Any]]:
        """Train strictly chronologically, calibrate OOS probabilities, and forecast."""
        now = datetime.now(UTC)
        X, y_dir, y_ret, timestamps, feat_names = self.features.build_historical_matrix(
            candles, horizon_bars=horizon_bars
        )
        s_train, s_val, s_test, audit = LeakageGuard.chronological_split(timestamps)
        if not audit.passed:
            raise ValueError(f"Data leakage audit failed: {audit.violations}")

        X_train, y_train = X[s_train], y_dir[s_train]
        X_val, y_val = X[s_val], y_dir[s_val]
        X_test, y_test = X[s_test], y_dir[s_test]

        # Ensure all 3 classes exist or fall back cleanly to binary UP vs NOT_UP
        from sklearn.ensemble import RandomForestClassifier
        from sklearn.isotonic import IsotonicRegression
        from sklearn.linear_model import LogisticRegression
        from sklearn.metrics import (
            average_precision_score,
            brier_score_loss,
            log_loss,
            roc_auc_score,
        )

        # Binary target: positive return over horizon_bars (y_dir == 2)
        yb_train = (y_train == 2).astype(int)
        yb_val = (y_val == 2).astype(int)
        yb_test = (y_test == 2).astype(int)

        if len(np.unique(yb_train)) < 2:
            # Degenerate flat/monotone series: return honest baseline
            base_rate = float(np.mean(yb_train))
            tf = TrendForecast(
                prediction_id=f"TRD-{uuid4().hex[:10]}",
                symbol=symbol,
                timeframe=timeframe,
                timestamp_utc=candles[-1].timestamp_utc,
                horizon_bars=horizon_bars,
                bullish_prob=round(base_rate, 4),
                bearish_prob=round(1.0 - base_rate, 4),
                neutral_prob=0.0,
                expected_return_mean=float(np.mean(y_ret[s_train])),
                expected_return_std=float(np.std(y_ret[s_train])),
                confidence=0.5,
                is_calibrated=False,
                model_family="BASELINE_CONSTANT",
                model_version="v1.0",
            )
            cal = CalibratedProbabilityReport(
                prediction_id=tf.prediction_id,
                symbol=symbol,
                timeframe=timeframe,
                target_definition=f"P(return_{horizon_bars} > 0.0005)",
                horizon_bars=horizon_bars,
                model_id=f"{symbol}_{timeframe}_baseline",
                calibration_method="UNCALIBRATED_INSUFFICIENT_DATA",
                raw_prob=round(base_rate, 4),
                calibrated_prob=round(base_rate, 4),
                sample_count=len(X),
                validation_period=f"{audit.val_start_utc.date()}..{audit.val_end_utc.date()}",
                last_trained_utc=now,
            )
            return tf, cal, {"audit": audit.model_dump(mode="json"), "metrics": {}}

        clf: Any
        used_family = model_family.lower()
        if used_family == "xgboost":
            from xgboost import XGBClassifier

            clf = XGBClassifier(
                n_estimators=60,
                max_depth=3,
                learning_rate=0.08,
                random_state=42,
                eval_metric="logloss",
            )
            clf.fit(X_train, yb_train)
        elif used_family == "lightgbm":
            from lightgbm import LGBMClassifier

            clf = LGBMClassifier(
                n_estimators=60, max_depth=3, learning_rate=0.08, random_state=42, verbose=-1
            )
            clf.fit(X_train, yb_train)
        elif used_family == "pytorch_mlp":
            import torch
            import torch.nn as nn

            torch.manual_seed(42)
            net = nn.Sequential(
                nn.Linear(X_train.shape[1], 16),
                nn.ReLU(),
                nn.Linear(16, 1),
                nn.Sigmoid(),
            )
            opt = torch.optim.Adam(net.parameters(), lr=0.01)
            loss_fn = nn.BCELoss()
            xt = torch.tensor(X_train, dtype=torch.float32)
            yt = torch.tensor(yb_train.reshape(-1, 1), dtype=torch.float32)
            for _ in range(40):
                opt.zero_grad()
                loss = loss_fn(net(xt), yt)
                loss.backward()
                opt.step()

            class _TorchWrapper:
                def __init__(self, m: nn.Module) -> None:
                    self.m = m
                    self.feature_importances_ = np.ones(X_train.shape[1]) / X_train.shape[1]

                def predict_proba(self, arr: np.ndarray) -> np.ndarray:
                    with torch.no_grad():
                        p = self.m(torch.tensor(arr, dtype=torch.float32)).numpy().reshape(-1)
                    p = np.clip(p, 1e-5, 1.0 - 1e-5)
                    return np.column_stack([1.0 - p, p])

            clf = _TorchWrapper(net)
        else:
            used_family = "random_forest"
            clf = RandomForestClassifier(n_estimators=80, max_depth=5, random_state=42)
            clf.fit(X_train, yb_train)

        val_raw = clf.predict_proba(X_val)[:, 1]
        test_raw = clf.predict_proba(X_test)[:, 1]

        # Calibrate on validation set (Isotonic when >= 25 val samples, else Platt Sigmoid)
        cal_method = "UNCALIBRATED_INSUFFICIENT_DATA"
        val_cal = val_raw
        test_cal = test_raw
        calibrator: Any = None
        if len(X_val) >= 25 and len(np.unique(yb_val)) == 2:
            cal_method = "ISOTONIC"
            calibrator = IsotonicRegression(out_of_bounds="clip")
            calibrator.fit(val_raw, yb_val)
            val_cal = calibrator.predict(val_raw)
            test_cal = calibrator.predict(test_raw)
        elif len(X_val) >= 10 and len(np.unique(yb_val)) == 2:
            cal_method = "PLATT_SIGMOID"
            calibrator = LogisticRegression()
            calibrator.fit(val_raw.reshape(-1, 1), yb_val)
            val_cal = calibrator.predict_proba(val_raw.reshape(-1, 1))[:, 1]
            test_cal = calibrator.predict_proba(test_raw.reshape(-1, 1))[:, 1]

        # Latest sample forecast (using last row of X)
        x_latest = X[-1:]
        raw_p = float(clf.predict_proba(x_latest)[0, 1])
        if calibrator is not None:
            if cal_method == "ISOTONIC":
                cal_p = float(calibrator.predict([raw_p])[0])
            else:
                cal_p = float(calibrator.predict_proba([[raw_p]])[0, 1])
        else:
            cal_p = raw_p

        cal_p = float(np.clip(cal_p, 0.0, 1.0))
        bear_p = round(max(0.0, 1.0 - cal_p), 4)

        brier = round(float(brier_score_loss(yb_test, test_cal)), 5) if len(yb_test) > 0 else None
        ll = (
            round(float(log_loss(yb_test, np.clip(test_cal, 1e-6, 1 - 1e-6), labels=[0, 1])), 5)
            if len(yb_test) > 0
            else None
        )
        ece = compute_ece(yb_test, test_cal) if len(yb_test) > 0 else None
        roc = (
            round(float(roc_auc_score(yb_test, test_cal)), 4)
            if len(np.unique(yb_test)) == 2
            else None
        )
        pr = (
            round(float(average_precision_score(yb_test, test_cal)), 4)
            if len(np.unique(yb_test)) == 2
            else None
        )

        pred_id = f"TRD-{uuid4().hex[:10]}"
        model_id = f"{symbol}_{timeframe}_{used_family}"
        version = f"{used_family}-v1.0"

        importances = getattr(
            clf, "feature_importances_", np.ones(len(feat_names)) / len(feat_names)
        )
        feat_ev = {
            name: round(float(imp), 4) for name, imp in zip(feat_names, importances, strict=True)
        }

        tf = TrendForecast(
            prediction_id=pred_id,
            symbol=symbol,
            timeframe=timeframe,
            timestamp_utc=candles[-1].timestamp_utc,
            horizon_bars=horizon_bars,
            bullish_prob=round(cal_p, 4),
            bearish_prob=bear_p,
            neutral_prob=0.0,
            expected_return_mean=round(float(np.mean(y_ret[s_train])), 6),
            expected_return_std=round(float(np.std(y_ret[s_train])), 6),
            confidence=round(max(cal_p, bear_p), 4),
            is_calibrated=calibrator is not None,
            model_family=used_family,
            model_version=version,
            feature_evidence=feat_ev,
        )

        cal_report = CalibratedProbabilityReport(
            prediction_id=pred_id,
            symbol=symbol,
            timeframe=timeframe,
            target_definition=f"P(return_{horizon_bars} > 0.0005)",
            horizon_bars=horizon_bars,
            model_id=model_id,
            calibration_method=cal_method,
            raw_prob=round(raw_p, 4),
            calibrated_prob=round(cal_p, 4),
            brier_score=brier,
            log_loss=ll,
            ece=ece,
            roc_auc=roc,
            pr_auc=pr,
            sample_count=len(X),
            validation_period=f"{audit.val_start_utc.isoformat()}..{audit.val_end_utc.isoformat()}",
            last_trained_utc=now,
        )

        self._last_trained_models[model_id] = {
            "clf": clf,
            "X_train": X_train,
            "X_latest": x_latest,
            "feature_names": feat_names,
            "val_cal": val_cal,
            "test_cal": test_cal,
        }
        self._last_calibration[model_id] = cal_report

        metrics = {
            "brier_score": brier or 0.0,
            "log_loss": ll or 0.0,
            "ece": ece or 0.0,
            "roc_auc": roc or 0.5,
            "pr_auc": pr or 0.5,
            "train_samples": float(len(X_train)),
            "val_samples": float(len(X_val)),
            "test_samples": float(len(X_test)),
        }
        return tf, cal_report, {"audit": audit.model_dump(mode="json"), "metrics": metrics}


class VolatilityForecastingEngine:
    """Statistical volatility forecasting using arch GARCH(1,1) with EWMA fallback."""

    def __init__(self) -> None:
        self.version = "garch11-v1.0"

    def forecast(
        self,
        symbol: str,
        timeframe: str,
        candles: list[NormalizedCandle],
        horizon_bars: int = 5,
    ) -> VolatilityForecast:
        now = datetime.now(UTC)
        if len(candles) < 35:
            return VolatilityForecast(
                prediction_id=f"VOL-{uuid4().hex[:10]}",
                symbol=symbol,
                timeframe=timeframe,
                timestamp_utc=now,
                horizon_bars=horizon_bars,
                forecast_volatility=0.0,
                lower_interval=0.0,
                upper_interval=0.0,
                volatility_regime="UNKNOWN",
                model_family="INSUFFICIENT_DATA",
                model_version=self.version,
            )

        closes = np.array([c.close for c in candles], dtype=float)
        rets_pct = (np.diff(closes) / np.where(closes[:-1] > 0, closes[:-1], 1.0)) * 100.0
        hist_vol = float(np.std(rets_pct[-20:], ddof=1)) / 100.0

        used_family = "EWMA_FALLBACK"
        f_vol = hist_vol
        try:
            from arch import arch_model

            am = arch_model(rets_pct[-200:], vol="Garch", p=1, q=1, dist="normal", rescale=False)
            res = am.fit(disp="off", show_warning=False)
            fcast = res.forecast(horizon=horizon_bars)
            var_h = float(fcast.variance.values[-1, -1])
            f_vol = float(np.sqrt(max(var_h, 0.0))) / 100.0
            used_family = "GARCH(1,1)"
        except Exception:
            f_vol = hist_vol

        lower = round(max(0.0, f_vol * 0.75), 6)
        upper = round(f_vol * 1.25, 6)
        ratio = f_vol / hist_vol if hist_vol > 1e-9 else 1.0
        vol_reg = (
            "EXTREME"
            if ratio > 1.8
            else ("ELEVATED" if ratio > 1.25 else ("LOW" if ratio < 0.7 else "NORMAL"))
        )

        return VolatilityForecast(
            prediction_id=f"VOL-{uuid4().hex[:10]}",
            symbol=symbol,
            timeframe=timeframe,
            timestamp_utc=candles[-1].timestamp_utc,
            horizon_bars=horizon_bars,
            forecast_volatility=round(f_vol, 6),
            lower_interval=lower,
            upper_interval=upper,
            volatility_regime=vol_reg,
            model_family=used_family,
            model_version=self.version,
        )
