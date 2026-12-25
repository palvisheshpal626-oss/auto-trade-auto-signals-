"""Phase 3: Market Regime Intelligence Engine (Deterministic Baseline + GMM Challenger)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

import numpy as np
import pandas as pd
from sklearn.mixture import GaussianMixture
from sklearn.preprocessing import StandardScaler


class MarketRegimeLabel(StrEnum):
    STRONG_UPTREND = "STRONG_UPTREND"
    STRONG_DOWNTREND = "STRONG_DOWNTREND"
    SIDEWAYS = "SIDEWAYS"
    BREAKOUT = "BREAKOUT"
    HIGH_VOLATILITY = "HIGH_VOLATILITY"
    LOW_VOLATILITY = "LOW_VOLATILITY"
    REVERSAL = "REVERSAL"
    NEWS_DRIVEN = "NEWS_DRIVEN"
    UNCERTAIN = "UNCERTAIN"


@dataclass
class RegimeClassification:
    symbol: str
    timeframe: str
    regime: MarketRegimeLabel
    confidence: float
    adx: float
    atr_percentile: float
    ema_slope: float
    trend_efficiency: float
    vol_expansion_ratio: float
    challenger_model: str = "deterministic_only"
    challenger_promoted: bool = False
    state_stability: float = 0.0
    notes: list[str] = field(default_factory=list)
    timestamp_utc: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "timeframe": self.timeframe,
            "regime": self.regime.value,
            "confidence": round(self.confidence, 4),
            "adx": round(self.adx, 2),
            "atr_percentile": round(self.atr_percentile, 4),
            "ema_slope": round(self.ema_slope, 6),
            "trend_efficiency": round(self.trend_efficiency, 4),
            "vol_expansion_ratio": round(self.vol_expansion_ratio, 4),
            "challenger_model": self.challenger_model,
            "challenger_promoted": self.challenger_promoted,
            "state_stability": round(self.state_stability, 4),
            "notes": self.notes,
            "timestamp_utc": self.timestamp_utc,
        }


class MarketRegimeEngine:
    """Deterministic regime classifier with OOS-validated GMM challenger."""

    CHALLENGER_COLS: tuple[str, ...] = (
        "adx_14",
        "ema_slope_21",
        "trend_efficiency_10",
        "vol_percentile_50",
        "vol_expansion_ratio",
        "roc_5",
    )

    def classify_series(self, features: pd.DataFrame) -> list[MarketRegimeLabel]:
        labels: list[MarketRegimeLabel] = []
        for idx in range(len(features)):
            row = features.iloc[idx]
            adx = float(row.get("adx_14", 0.0))
            atr_pct_rank = float(row.get("vol_percentile_50", 0.5))
            slope = float(row.get("ema_slope_21", 0.0))
            eff = float(row.get("trend_efficiency_10", 0.0))
            vol_exp = float(row.get("vol_expansion_ratio", 1.0))
            mom_acc = float(row.get("momentum_accel", 0.0))
            b_dist = float(row.get("breakout_dist_20", 0.0))

            if vol_exp >= 1.55 and atr_pct_rank >= 0.85:
                labels.append(MarketRegimeLabel.HIGH_VOLATILITY)
            elif abs(b_dist) >= 0.4 and vol_exp >= 1.15 and eff >= 0.35:
                labels.append(MarketRegimeLabel.BREAKOUT)
            elif adx >= 25.0 and slope > 0.0005 and eff >= 0.35:
                labels.append(MarketRegimeLabel.STRONG_UPTREND)
            elif adx >= 25.0 and slope < -0.0005 and eff >= 0.35:
                labels.append(MarketRegimeLabel.STRONG_DOWNTREND)
            elif atr_pct_rank <= 0.25 and adx < 18.0:
                labels.append(MarketRegimeLabel.LOW_VOLATILITY)
            elif adx < 20.0 and eff < 0.28:
                labels.append(MarketRegimeLabel.SIDEWAYS)
            elif (slope > 0.0005 and mom_acc < -0.003) or (slope < -0.0005 and mom_acc > 0.003):
                labels.append(MarketRegimeLabel.REVERSAL)
            else:
                labels.append(MarketRegimeLabel.UNCERTAIN)
        return labels

    def evaluate_with_challenger(
        self,
        symbol: str,
        timeframe: str,
        features: pd.DataFrame,
        news_active: bool = False,
    ) -> RegimeClassification:
        if features is None or features.empty:
            return RegimeClassification(
                symbol=symbol,
                timeframe=timeframe,
                regime=MarketRegimeLabel.UNCERTAIN,
                confidence=0.0,
                adx=0.0,
                atr_percentile=0.5,
                ema_slope=0.0,
                trend_efficiency=0.0,
                vol_expansion_ratio=1.0,
                notes=["Empty feature matrix"],
            )

        det_series = self.classify_series(features)
        latest = features.iloc[-1]
        det_label = MarketRegimeLabel.NEWS_DRIVEN if news_active else det_series[-1]

        # Compute deterministic persistence on OOS tail (last 30%)
        split = max(1, int(len(det_series) * 0.7))
        oos_det = det_series[split:]
        det_switches = sum(1 for i in range(1, len(oos_det)) if oos_det[i] != oos_det[i - 1])
        det_stability = 1.0 - (det_switches / max(1, len(oos_det) - 1))

        challenger_promoted = False
        challenger_model = "gmm_4state_unpromoted"
        notes: list[str] = []

        if len(features) >= 100:
            X = features[list(self.CHALLENGER_COLS)].to_numpy(dtype=float)
            X_train, X_oos = X[:split], X[split:]
            scaler = StandardScaler()
            X_tr_s = scaler.fit_transform(X_train)
            X_oos_s = scaler.transform(X_oos)
            gmm = GaussianMixture(n_components=4, covariance_type="diag", random_state=42, max_iter=100)
            gmm.fit(X_tr_s)
            oos_states = gmm.predict(X_oos_s)
            gmm_switches = sum(1 for i in range(1, len(oos_states)) if oos_states[i] != oos_states[i - 1])
            gmm_stability = 1.0 - (gmm_switches / max(1, len(oos_states) - 1))

            hmm_stability = -1.0
            try:
                from hmmlearn.hmm import GaussianHMM  # type: ignore

                hmm_model = GaussianHMM(n_components=4, covariance_type="diag", n_iter=100, random_state=42)
                hmm_model.fit(X_tr_s)
                hmm_oos = hmm_model.predict(X_oos_s)
                hmm_switches = sum(1 for i in range(1, len(hmm_oos)) if hmm_oos[i] != hmm_oos[i - 1])
                hmm_stability = 1.0 - (hmm_switches / max(1, len(hmm_oos) - 1))
            except Exception as exc:
                notes.append(f"hmmlearn challenger unavailable: {exc}")

            if hmm_stability >= gmm_stability and hmm_stability > det_stability + 0.08:
                challenger_promoted = True
                challenger_model = f"hmmlearn_4state_promoted(oos_stab={hmm_stability:.2f}>det={det_stability:.2f})"
                notes.append(challenger_model)
            elif gmm_stability > det_stability + 0.08:
                challenger_promoted = True
                challenger_model = f"gmm_4state_promoted(oos_stab={gmm_stability:.2f}>det={det_stability:.2f})"
                notes.append(challenger_model)
            else:
                notes.append(
                    f"Challengers kept in research mode (hmm={hmm_stability:.2f}, gmm={gmm_stability:.2f}, det={det_stability:.2f})"
                )
        else:
            notes.append("Insufficient bars (<100) for GMM challenger")

        conf = float(min(0.95, max(0.35, 0.45 + 0.35 * det_stability + 0.2 * float(latest.get("trend_efficiency_10", 0.0)))))
        return RegimeClassification(
            symbol=symbol,
            timeframe=timeframe,
            regime=det_label,
            confidence=conf,
            adx=float(latest.get("adx_14", 0.0)),
            atr_percentile=float(latest.get("vol_percentile_50", 0.5)),
            ema_slope=float(latest.get("ema_slope_21", 0.0)),
            trend_efficiency=float(latest.get("trend_efficiency_10", 0.0)),
            vol_expansion_ratio=float(latest.get("vol_expansion_ratio", 1.0)),
            challenger_model=challenger_model,
            challenger_promoted=challenger_promoted,
            state_stability=det_stability,
            notes=notes,
        )
