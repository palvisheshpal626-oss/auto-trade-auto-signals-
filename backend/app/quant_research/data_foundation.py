"""Phase 1 & 2: Trustworthy Quantitative Data Foundation & Point-in-Time Feature Engine."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import numpy as np
import pandas as pd

TIMEFRAME_SECONDS: dict[str, int] = {
    "M1": 60,
    "M5": 300,
    "M15": 900,
    "M30": 1800,
    "H1": 3600,
    "H4": 14400,
    "D1": 86400,
}


@dataclass
class DataQualityReport:
    symbol: str
    timeframe: str
    total_bars: int
    is_valid: bool
    duplicate_timestamps: int = 0
    out_of_order_bars: int = 0
    invalid_ohlc_bars: int = 0
    missing_candle_gaps: int = 0
    weekend_gaps: int = 0
    spread_anomalies: int = 0
    stale_quotes: int = 0
    issues: list[str] = field(default_factory=list)
    checked_at_utc: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "timeframe": self.timeframe,
            "total_bars": self.total_bars,
            "is_valid": self.is_valid,
            "duplicate_timestamps": self.duplicate_timestamps,
            "out_of_order_bars": self.out_of_order_bars,
            "invalid_ohlc_bars": self.invalid_ohlc_bars,
            "missing_candle_gaps": self.missing_candle_gaps,
            "weekend_gaps": self.weekend_gaps,
            "spread_anomalies": self.spread_anomalies,
            "stale_quotes": self.stale_quotes,
            "issues": self.issues,
            "checked_at_utc": self.checked_at_utc,
        }


@dataclass(frozen=True)
class PointInTimeSnapshot:
    snapshot_id: str
    symbol: str
    timeframe: str
    timestamp_utc: str
    bid: float
    ask: float
    spread: float
    ohlc_last: dict[str, float]
    features: dict[str, float]
    regime: str
    strategy_id: str
    strategy_version: str
    volume_note: str = "broker_tick_volume_only"


class QuantDataFoundation:
    """Data Quality Engine & Point-in-Time Snapshot builder (Phase 1)."""

    def validate_bars(
        self,
        df: pd.DataFrame,
        symbol: str,
        timeframe: str = "M15",
        min_bars: int = 60,
    ) -> DataQualityReport:
        if df is None or df.empty:
            return DataQualityReport(
                symbol=symbol,
                timeframe=timeframe,
                total_bars=0,
                is_valid=False,
                issues=["Dataset is empty"],
            )

        required = {"open", "high", "low", "close"}
        if not required.issubset(set(df.columns)):
            return DataQualityReport(
                symbol=symbol,
                timeframe=timeframe,
                total_bars=len(df),
                is_valid=False,
                issues=[f"Missing OHLC columns: {sorted(required - set(df.columns))}"],
            )

        issues: list[str] = []
        total = len(df)
        if total < min_bars:
            issues.append(f"Insufficient bars ({total} < {min_bars})")

        ts_col = "timestamp_utc" if "timestamp_utc" in df.columns else ("time" if "time" in df.columns else None)
        dup_ts = 0
        out_of_order = 0
        missing_gaps = 0
        weekend_gaps = 0
        if ts_col is not None:
            ts = pd.to_datetime(df[ts_col], utc=True, errors="coerce")
            nat_count = int(ts.isna().sum())
            if nat_count > 0:
                issues.append(f"Unparseable timestamps: {nat_count}")
            dup_ts = int(ts.duplicated().sum())
            if dup_ts > 0:
                issues.append(f"Duplicate timestamps: {dup_ts}")
            diffs = ts.diff().dt.total_seconds().dropna()
            out_of_order = int((diffs <= 0).sum())
            if out_of_order > 0:
                issues.append(f"Out-of-order timestamps: {out_of_order}")
            tf_sec = TIMEFRAME_SECONDS.get(timeframe.upper(), 900)
            large_gaps = diffs[diffs > tf_sec * 3]
            for idx_val, gap_sec in large_gaps.items():
                prev_ts = ts.iloc[ts.index.get_loc(idx_val) - 1] if hasattr(ts.index, "get_loc") else None
                if prev_ts is not None and prev_ts.weekday() == 4 and gap_sec >= 144000:
                    weekend_gaps += 1
                else:
                    missing_gaps += 1
            if missing_gaps > max(5, int(total * 0.05)):
                issues.append(f"Excessive non-weekend candle gaps: {missing_gaps}")

        o = pd.to_numeric(df["open"], errors="coerce")
        h = pd.to_numeric(df["high"], errors="coerce")
        l = pd.to_numeric(df["low"], errors="coerce")
        c = pd.to_numeric(df["close"], errors="coerce")
        invalid_ohlc = int(
            (
                o.isna() | h.isna() | l.isna() | c.isna()
                | (o <= 0) | (h <= 0) | (l <= 0) | (c <= 0)
                | (h < l) | (h < o) | (h < c) | (l > o) | (l > c)
            ).sum()
        )
        if invalid_ohlc > 0:
            issues.append(f"Invalid OHLC bars: {invalid_ohlc}")

        spread_anomalies = 0
        if "spread" in df.columns:
            sp = pd.to_numeric(df["spread"], errors="coerce").dropna()
            if len(sp) > 5:
                med = float(sp.median())
                if med > 0:
                    spread_anomalies = int((sp > med * 6.0).sum())

        is_valid = (
            total >= min_bars
            and dup_ts == 0
            and out_of_order == 0
            and invalid_ohlc == 0
            and len(issues) == 0
        )
        return DataQualityReport(
            symbol=symbol,
            timeframe=timeframe,
            total_bars=total,
            is_valid=is_valid,
            duplicate_timestamps=dup_ts,
            out_of_order_bars=out_of_order,
            invalid_ohlc_bars=invalid_ohlc,
            missing_candle_gaps=missing_gaps,
            weekend_gaps=weekend_gaps,
            spread_anomalies=spread_anomalies,
            issues=issues,
        )

    def create_snapshot(
        self,
        symbol: str,
        timeframe: str,
        bid: float,
        ask: float,
        bar: dict[str, Any],
        features: dict[str, float],
        regime: str,
        strategy_id: str,
        strategy_version: str = "1.0",
    ) -> PointInTimeSnapshot:
        ts = str(bar.get("timestamp_utc") or datetime.now(UTC).isoformat())
        payload = json.dumps(
            {
                "symbol": symbol,
                "timeframe": timeframe,
                "ts": ts,
                "strategy_id": strategy_id,
                "bid": bid,
                "ask": ask,
            },
            sort_keys=True,
        )
        snap_id = f"pit_{hashlib.sha256(payload.encode()).hexdigest()[:16]}"
        return PointInTimeSnapshot(
            snapshot_id=snap_id,
            symbol=symbol,
            timeframe=timeframe,
            timestamp_utc=ts,
            bid=float(bid),
            ask=float(ask),
            spread=round(max(0.0, float(ask) - float(bid)), 8),
            ohlc_last={
                "open": float(bar.get("open", 0.0)),
                "high": float(bar.get("high", 0.0)),
                "low": float(bar.get("low", 0.0)),
                "close": float(bar.get("close", 0.0)),
            },
            features={k: float(v) for k, v in features.items() if np.isfinite(v)},
            regime=regime,
            strategy_id=strategy_id,
            strategy_version=strategy_version,
        )


class PointInTimeFeatureEngine:
    """Strictly causal (zero-leakage) quantitative feature engineering (Phase 2)."""

    FEATURE_COLUMNS: tuple[str, ...] = (
        "ema_9_21_diff",
        "ema_21_50_diff",
        "ema_slope_21",
        "adx_14",
        "trend_persistence_10",
        "trend_efficiency_10",
        "rsi_14",
        "macd_hist",
        "roc_5",
        "roc_14",
        "stoch_k_14",
        "momentum_accel",
        "atr_14",
        "atr_pct",
        "realized_vol_20",
        "vol_percentile_50",
        "bb_width_20",
        "vol_expansion_ratio",
        "body_ratio",
        "upper_wick_ratio",
        "lower_wick_ratio",
        "is_inside_bar",
        "is_bull_engulf",
        "is_bear_engulf",
        "breakout_dist_20",
        "tick_vol_ratio_20",
        "spread_to_atr",
        "hour_utc",
        "day_of_week",
        "is_london",
        "is_ny",
        "is_asian",
        "is_overlap",
    )

    def build_features(self, df: pd.DataFrame) -> pd.DataFrame:
        """Compute strictly causal features using only data at or before index t."""
        if df is None or df.empty:
            return pd.DataFrame(columns=list(self.FEATURE_COLUMNS))

        o = pd.to_numeric(df["open"], errors="coerce").astype(float)
        h = pd.to_numeric(df["high"], errors="coerce").astype(float)
        l = pd.to_numeric(df["low"], errors="coerce").astype(float)
        c = pd.to_numeric(df["close"], errors="coerce").astype(float)
        vol_col = "tick_volume" if "tick_volume" in df.columns else ("volume" if "volume" in df.columns else None)
        v = (
            pd.to_numeric(df[vol_col], errors="coerce").fillna(1.0).astype(float)
            if vol_col is not None
            else pd.Series(1.0, index=df.index)
        )

        # A. Trend Features (causal EMA / ADX / persistence / efficiency)
        ema9 = c.ewm(span=9, adjust=False).mean()
        ema21 = c.ewm(span=21, adjust=False).mean()
        ema50 = c.ewm(span=50, adjust=False).mean()
        ema_9_21_diff = (ema9 - ema21) / c.replace(0.0, np.nan)
        ema_21_50_diff = (ema21 - ema50) / c.replace(0.0, np.nan)
        ema_slope_21 = (ema21 - ema21.shift(3)) / ema21.shift(3).replace(0.0, np.nan)

        prev_c = c.shift(1)
        tr = pd.concat([(h - l), (h - prev_c).abs(), (l - prev_c).abs()], axis=1).max(axis=1)
        atr_14 = tr.ewm(alpha=1.0 / 14.0, adjust=False).mean()

        up_move = h - h.shift(1)
        dn_move = l.shift(1) - l
        plus_dm = np.where((up_move > dn_move) & (up_move > 0), up_move, 0.0)
        minus_dm = np.where((dn_move > up_move) & (dn_move > 0), dn_move, 0.0)
        atr_safe = atr_14.replace(0.0, np.nan)
        plus_di = 100.0 * pd.Series(plus_dm, index=df.index).ewm(alpha=1.0 / 14.0, adjust=False).mean() / atr_safe
        minus_di = 100.0 * pd.Series(minus_dm, index=df.index).ewm(alpha=1.0 / 14.0, adjust=False).mean() / atr_safe
        dx = 100.0 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0.0, np.nan)
        adx_14 = dx.ewm(alpha=1.0 / 14.0, adjust=False).mean()

        ret_1 = c.pct_change()
        pos_bars = (ret_1 > 0).astype(float) - (ret_1 < 0).astype(float)
        trend_persistence_10 = pos_bars.rolling(10, min_periods=1).mean()
        net_move_10 = (c - c.shift(10)).abs()
        sum_abs_10 = (c - c.shift(1)).abs().rolling(10, min_periods=1).sum().replace(0.0, np.nan)
        trend_efficiency_10 = net_move_10 / sum_abs_10

        # B. Momentum Features
        delta = c.diff()
        gain = delta.clip(lower=0.0).ewm(alpha=1.0 / 14.0, adjust=False).mean()
        loss = (-delta.clip(upper=0.0)).ewm(alpha=1.0 / 14.0, adjust=False).mean().replace(0.0, np.nan)
        rs = gain / loss
        rsi_14 = 100.0 - (100.0 / (1.0 + rs))
        rsi_14 = rsi_14.fillna(50.0)

        ema12 = c.ewm(span=12, adjust=False).mean()
        ema26 = c.ewm(span=26, adjust=False).mean()
        macd_line = ema12 - ema26
        macd_sig = macd_line.ewm(span=9, adjust=False).mean()
        macd_hist = (macd_line - macd_sig) / c.replace(0.0, np.nan)

        roc_5 = c.pct_change(5)
        roc_14 = c.pct_change(14)
        low14 = l.rolling(14, min_periods=1).min()
        high14 = h.rolling(14, min_periods=1).max()
        stoch_k_14 = 100.0 * (c - low14) / (high14 - low14).replace(0.0, np.nan)
        momentum_accel = roc_5 - roc_5.shift(3)

        # C. Volatility Features
        atr_pct = atr_14 / c.replace(0.0, np.nan)
        realized_vol_20 = ret_1.rolling(20, min_periods=2).std()
        vol_percentile_50 = atr_pct.rolling(50, min_periods=5).rank(pct=True)
        sma20 = c.rolling(20, min_periods=1).mean()
        std20 = c.rolling(20, min_periods=2).std()
        bb_width_20 = (4.0 * std20) / sma20.replace(0.0, np.nan)
        vol_expansion_ratio = atr_14 / atr_14.rolling(20, min_periods=1).mean().replace(0.0, np.nan)

        # D. Price Action Features
        rng = (h - l).replace(0.0, np.nan)
        body_ratio = (c - o).abs() / rng
        upper_wick_ratio = (h - pd.concat([o, c], axis=1).max(axis=1)) / rng
        lower_wick_ratio = (pd.concat([o, c], axis=1).min(axis=1) - l) / rng
        is_inside_bar = ((h <= h.shift(1)) & (l >= l.shift(1))).astype(float)
        is_bull_engulf = ((c > o) & (c.shift(1) < o.shift(1)) & (c >= o.shift(1)) & (o <= c.shift(1))).astype(float)
        is_bear_engulf = ((c < o) & (c.shift(1) > o.shift(1)) & (c <= o.shift(1)) & (o >= c.shift(1))).astype(float)
        prior_high_20 = h.shift(1).rolling(20, min_periods=1).max()
        breakout_dist_20 = (c - prior_high_20) / atr_safe

        # F. Microstructure Features (broker tick volume only)
        tick_vol_ratio_20 = v / v.rolling(20, min_periods=1).mean().replace(0.0, np.nan)
        if "spread" in df.columns:
            sp = pd.to_numeric(df["spread"], errors="coerce").fillna(0.0)
            spread_to_atr = sp / atr_safe
        else:
            spread_to_atr = pd.Series(0.0, index=df.index)

        # G. Time & Session Features
        ts_col = "timestamp_utc" if "timestamp_utc" in df.columns else ("time" if "time" in df.columns else None)
        if ts_col is not None:
            ts = pd.to_datetime(df[ts_col], utc=True, errors="coerce")
            hour_utc = ts.dt.hour.fillna(0).astype(float)
            day_of_week = ts.dt.dayofweek.fillna(0).astype(float)
        else:
            hour_utc = pd.Series(0.0, index=df.index)
            day_of_week = pd.Series(0.0, index=df.index)

        is_london = ((hour_utc >= 7) & (hour_utc < 16)).astype(float)
        is_ny = ((hour_utc >= 13) & (hour_utc < 21)).astype(float)
        is_asian = ((hour_utc >= 0) & (hour_utc < 7)).astype(float)
        is_overlap = ((hour_utc >= 12) & (hour_utc < 16)).astype(float)

        out = pd.DataFrame(
            {
                "ema_9_21_diff": ema_9_21_diff,
                "ema_21_50_diff": ema_21_50_diff,
                "ema_slope_21": ema_slope_21,
                "adx_14": adx_14,
                "trend_persistence_10": trend_persistence_10,
                "trend_efficiency_10": trend_efficiency_10,
                "rsi_14": rsi_14,
                "macd_hist": macd_hist,
                "roc_5": roc_5,
                "roc_14": roc_14,
                "stoch_k_14": stoch_k_14,
                "momentum_accel": momentum_accel,
                "atr_14": atr_14,
                "atr_pct": atr_pct,
                "realized_vol_20": realized_vol_20,
                "vol_percentile_50": vol_percentile_50,
                "bb_width_20": bb_width_20,
                "vol_expansion_ratio": vol_expansion_ratio,
                "body_ratio": body_ratio,
                "upper_wick_ratio": upper_wick_ratio,
                "lower_wick_ratio": lower_wick_ratio,
                "is_inside_bar": is_inside_bar,
                "is_bull_engulf": is_bull_engulf,
                "is_bear_engulf": is_bear_engulf,
                "breakout_dist_20": breakout_dist_20,
                "tick_vol_ratio_20": tick_vol_ratio_20,
                "spread_to_atr": spread_to_atr,
                "hour_utc": hour_utc,
                "day_of_week": day_of_week,
                "is_london": is_london,
                "is_ny": is_ny,
                "is_asian": is_asian,
                "is_overlap": is_overlap,
            },
            index=df.index,
        )
        return out.replace([np.inf, -np.inf], np.nan).fillna(0.0)

    def verify_no_feature_leakage(self, df: pd.DataFrame, t_index: int | None = None) -> bool:
        """Perturb future bars [t_index+1:] and assert features[t_index] is unchanged."""
        if len(df) < 40:
            return False
        t = t_index if t_index is not None else len(df) // 2
        if t <= 0 or t >= len(df) - 1:
            return False
        base_feats = self.build_features(df).iloc[t].to_numpy(dtype=float)
        mutated = df.copy()
        for col in ("open", "high", "low", "close"):
            if col in mutated.columns:
                mutated.iloc[t + 1 :, mutated.columns.get_loc(col)] = (
                    pd.to_numeric(mutated[col], errors="coerce").iloc[t + 1 :] * 1.45
                )
        mut_feats = self.build_features(mutated).iloc[t].to_numpy(dtype=float)
        return bool(np.allclose(base_feats, mut_feats, atol=1e-12, rtol=1e-12))
