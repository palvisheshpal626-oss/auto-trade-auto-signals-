"""M11 Unified Feature Engineering Pipeline (M03-M10) & Data Leakage Guard."""

from datetime import UTC, datetime
from uuid import uuid4

import numpy as np

from app.ai_engine.models import DataLeakageAudit, FeatureSnapshot
from app.intelligence.chart_ta.engine import ChartAnalysisEngine
from app.intelligence.news_macro.engine import NewsMacroEngine
from app.intelligence.order_flow.engine import OrderFlowEngine
from app.intelligence.smc_pa.engine import SMCEngine
from app.market_data.models import NormalizedCandle


class LeakageGuard:
    """Enforces strict temporal ordering and zero lookahead bias for ML splits."""

    @staticmethod
    def chronological_split(
        timestamps: list[datetime],
        train_ratio: float = 0.6,
        val_ratio: float = 0.2,
    ) -> tuple[slice, slice, slice, DataLeakageAudit]:
        n = len(timestamps)
        if n < 10:
            raise ValueError(f"Insufficient samples for chronological split: {n} < 10")

        violations: list[str] = []
        for i in range(1, n):
            if timestamps[i] <= timestamps[i - 1]:
                violations.append(
                    f"Non-increasing timestamp at index {i}: {timestamps[i - 1]} -> {timestamps[i]}"
                )
                break

        train_end = max(1, int(n * train_ratio))
        val_end = max(train_end + 1, int(n * (train_ratio + val_ratio)))
        if val_end >= n:
            val_end = n - 1

        s_train = slice(0, train_end)
        s_val = slice(train_end, val_end)
        s_test = slice(val_end, n)

        if timestamps[train_end - 1] >= timestamps[train_end]:
            violations.append("Train/Validation boundary overlap detected.")
        if timestamps[val_end - 1] >= timestamps[val_end]:
            violations.append("Validation/Test boundary overlap detected.")

        audit = DataLeakageAudit(
            passed=len(violations) == 0,
            train_start_utc=timestamps[0],
            train_end_utc=timestamps[train_end - 1],
            val_start_utc=timestamps[train_end],
            val_end_utc=timestamps[val_end - 1],
            test_start_utc=timestamps[val_end],
            test_end_utc=timestamps[-1],
            sample_count=n,
            violations=violations,
        )
        return s_train, s_val, s_test, audit

    @staticmethod
    def validate_feature_label_alignment(
        feature_timestamps: list[datetime],
        label_timestamps: list[datetime],
    ) -> list[str]:
        """Verify no feature timestamp is strictly after its target decision timestamp."""
        if len(feature_timestamps) != len(label_timestamps):
            return ["Feature and label timestamp arrays differ in length."]
        violations: list[str] = []
        for idx, (f_ts, l_ts) in enumerate(zip(feature_timestamps, label_timestamps, strict=True)):
            if f_ts > l_ts:
                violations.append(f"Lookahead leakage at row {idx}: feature {f_ts} > label {l_ts}")
                break
        return violations


class FeatureEngineeringPipeline:
    """Consolidates M03-M10 analytical outputs into versioned ML feature vectors."""

    def __init__(
        self,
        chart_ta: ChartAnalysisEngine,
        smc: SMCEngine,
        order_flow: OrderFlowEngine,
        news_macro: NewsMacroEngine,
    ) -> None:
        self.chart_ta = chart_ta
        self.smc = smc
        self.order_flow = order_flow
        self.news_macro = news_macro

    async def build_live_snapshot(
        self,
        symbol: str,
        timeframe: str = "M15",
        candles: list[NormalizedCandle] | None = None,
    ) -> FeatureSnapshot:
        """Build a unified M03-M10 feature snapshot without fabricating missing values."""
        now = datetime.now(UTC)
        candle_list = candles or self.chart_ta.get_candles(symbol, timeframe=timeframe, count=250)
        features: dict[str, float | None] = {}
        missing: list[str] = []
        provenance: dict[str, str] = {}

        if not candle_list or len(candle_list) < 30:
            return FeatureSnapshot(
                snapshot_id=f"FEAT-{uuid4().hex[:10]}",
                symbol=symbol,
                timeframe=timeframe,
                timestamp_utc=now,
                features={},
                missing_features=["OHLCV_INSUFFICIENT"],
                data_quality_score=0.0,
                provenance={"ohlcv": "UNAVAILABLE"},
            )

        last_ts = candle_list[-1].timestamp_utc
        closes = np.array([c.close for c in candle_list], dtype=float)
        highs = np.array([c.high for c in candle_list], dtype=float)
        lows = np.array([c.low for c in candle_list], dtype=float)
        rets = np.diff(closes) / np.where(closes[:-1] > 0, closes[:-1], 1.0)

        # Core return & volatility features
        features["ret_1"] = float(rets[-1]) if len(rets) >= 1 else None
        features["ret_5"] = float((closes[-1] / closes[-6]) - 1.0) if len(closes) >= 6 else None
        features["ret_20"] = float((closes[-1] / closes[-21]) - 1.0) if len(closes) >= 21 else None
        features["realized_vol_20"] = float(np.std(rets[-20:], ddof=1)) if len(rets) >= 20 else None
        features["range_pct"] = (
            float((highs[-1] - lows[-1]) / closes[-1]) if closes[-1] > 0 else None
        )
        provenance["ohlcv"] = "M01_NORMALIZED"

        # M03/M04 Technical Analysis features
        try:
            ta_dict = self.chart_ta.build_feature_dictionary(
                symbol=symbol, timeframe=timeframe, candles=candle_list
            )
            ind_vals = getattr(ta_dict, "indicator_values", None) or {}
            for key in ("rsi_14", "macd_hist", "adx_14", "atr_14", "bb_width", "cci_20", "mfi_14"):
                val = ind_vals.get(key)
                features[f"ta_{key}"] = float(val) if val is not None else None
                if val is None:
                    missing.append(f"ta_{key}")
            trend_cls = str(getattr(ta_dict, "trend_classification", "NEUTRAL"))
            mom_cls = str(getattr(ta_dict, "momentum_classification", "NEUTRAL"))
            confluence_val = 0.0
            if "BULLISH" in trend_cls:
                confluence_val += 0.5
            elif "BEARISH" in trend_cls:
                confluence_val -= 0.5
            if "BULLISH" in mom_cls:
                confluence_val += 0.5
            elif "BEARISH" in mom_cls:
                confluence_val -= 0.5
            features["ta_confluence_score"] = float(
                getattr(ta_dict, "confluence_score", confluence_val)
            )
            patterns = getattr(ta_dict, "candlestick_patterns", []) or []
            formations = getattr(ta_dict, "chart_formations", []) or []
            features["ta_pattern_count"] = float(len(patterns) + len(formations))
            provenance["m03_m04"] = "COMPUTED"
        except Exception:
            missing.append("m03_m04")
            provenance["m03_m04"] = "UNAVAILABLE"

        # M05/M06 SMC & Price Action features
        try:
            smc_ctx = await self.smc.analyze(symbol, timeframe=timeframe, candles=candle_list)
            bos_list = (
                smc_ctx.get("bos", [])
                if isinstance(smc_ctx, dict)
                else getattr(smc_ctx, "bos_events", [])
            )
            choch_list = (
                smc_ctx.get("choch", [])
                if isinstance(smc_ctx, dict)
                else getattr(smc_ctx, "choch_events", [])
            )
            ob_list = (
                smc_ctx.get("order_blocks", [])
                if isinstance(smc_ctx, dict)
                else getattr(smc_ctx, "order_blocks", [])
            )
            fvg_list = (
                smc_ctx.get("fvg", [])
                if isinstance(smc_ctx, dict)
                else getattr(smc_ctx, "fvg_zones", [])
            )
            sweep_list = (
                smc_ctx.get("sweeps", [])
                if isinstance(smc_ctx, dict)
                else getattr(smc_ctx, "liquidity_sweeps", [])
            )
            ext_bias = (
                smc_ctx.get("external_trend", "NEUTRAL")
                if isinstance(smc_ctx, dict)
                else getattr(smc_ctx, "external_bias", "NEUTRAL")
            )
            features["smc_bos_count"] = float(len(bos_list))
            features["smc_choch_count"] = float(len(choch_list))
            features["smc_active_ob_count"] = float(len(ob_list))
            features["smc_active_fvg_count"] = float(len(fvg_list))
            features["smc_liquidity_sweeps"] = float(len(sweep_list))
            features["smc_bias_num"] = (
                1.0 if "BULLISH" in str(ext_bias) else (-1.0 if "BEARISH" in str(ext_bias) else 0.0)
            )
            provenance["m05_m06"] = "COMPUTED"
        except Exception:
            missing.append("m05_m06")
            provenance["m05_m06"] = "UNAVAILABLE"

        # M07/M08 Order Flow features (preserving provenance & missing DOM)
        try:
            of_raw = await self.order_flow.analyze(symbol, timeframe=timeframe, candles=candle_list)
            of_sum = of_raw.get("summary", {}) if isinstance(of_raw, dict) else {}
            if of_sum:
                vol_delta = of_sum.get("volume_delta") or {}
                cvd = of_sum.get("cvd") or {}
                aggr = of_sum.get("aggressor_flow") or {}
                dom_a = of_raw.get("dom_imbalance") or of_sum.get("dom_analysis") or {}
                features["of_net_delta"] = float(vol_delta.get("net_delta", 0.0))
                features["of_delta_pct"] = float(vol_delta.get("delta_pct", 0.0))
                features["of_cvd_slope"] = float(cvd.get("cvd_slope", 0.0))
                bs_ratio = aggr.get("buy_sell_ratio")
                features["of_buy_sell_ratio"] = float(bs_ratio) if bs_ratio is not None else None
                if bs_ratio is None:
                    missing.append("of_buy_sell_ratio")
                if dom_a and dom_a.get("dom_available"):
                    features["of_dom_imbalance"] = float(dom_a.get("imbalance_ratio", 0.0))
                else:
                    features["of_dom_imbalance"] = None
                    missing.append("of_dom_imbalance")
                provenance["m07_m08"] = str(of_sum.get("data_provenance", "ESTIMATED_TICK_FLOW"))
            else:
                features["of_net_delta"] = float(of_raw.volume_delta.net_delta)
                features["of_delta_pct"] = float(of_raw.volume_delta.delta_pct)
                features["of_cvd_slope"] = float(of_raw.cvd.cvd_slope)
                features["of_buy_sell_ratio"] = (
                    float(of_raw.aggressor_flow.buy_sell_ratio)
                    if of_raw.aggressor_flow.buy_sell_ratio is not None
                    else None
                )
                if of_raw.aggressor_flow.buy_sell_ratio is None:
                    missing.append("of_buy_sell_ratio")
                if of_raw.dom_analysis and of_raw.dom_analysis.dom_available:
                    features["of_dom_imbalance"] = float(of_raw.dom_analysis.imbalance_ratio)
                else:
                    features["of_dom_imbalance"] = None
                    missing.append("of_dom_imbalance")
                provenance["m07_m08"] = str(of_raw.data_provenance)
        except Exception:
            missing.append("m07_m08")
            provenance["m07_m08"] = "UNAVAILABLE"

        # M09/M10 News & Macro features (no future news leakage: <= last_ts)
        matched_news = [
            a
            for a in self.news_macro.articles
            if symbol in a.symbols_mapped
            and (a.published_at_utc is None or a.published_at_utc <= last_ts)
        ]
        if matched_news:
            scores = []
            for a in matched_news[-10:]:
                if a.sentiment:
                    scores.append(a.sentiment.positive_prob - a.sentiment.negative_prob)
            features["news_sentiment_mean"] = float(np.mean(scores)) if scores else None
            features["news_article_count"] = float(len(matched_news))
            provenance["m09_news"] = "AVAILABLE"
        else:
            features["news_sentiment_mean"] = None
            features["news_article_count"] = 0.0
            missing.append("news_sentiment_mean")
            provenance["m09_news"] = "NO_RELEVANT_ARTICLES"

        lockouts = self.news_macro.calendar.compute_lockout_flags(now_utc=last_ts, symbol=symbol)
        features["macro_lockout_active"] = 1.0 if any(f.active for f in lockouts) else 0.0
        provenance["m10_macro"] = "COMPUTED"

        total_keys = len(features)
        present_keys = sum(1 for v in features.values() if v is not None)
        quality = round(present_keys / total_keys, 4) if total_keys > 0 else 0.0

        return FeatureSnapshot(
            snapshot_id=f"FEAT-{uuid4().hex[:10]}",
            symbol=symbol,
            timeframe=timeframe,
            timestamp_utc=last_ts,
            features=features,
            missing_features=sorted(set(missing)),
            data_quality_score=quality,
            provenance=provenance,
        )

    def build_historical_matrix(
        self,
        candles: list[NormalizedCandle],
        horizon_bars: int = 5,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[datetime], list[str]]:
        """Build strictly causal tabular X, y_dir (0=DOWN,1=FLAT,2=UP), y_ret, timestamps."""
        if len(candles) < 60:
            raise ValueError("Need at least 60 candles for historical feature matrix.")

        closes = np.array([c.close for c in candles], dtype=float)
        highs = np.array([c.high for c in candles], dtype=float)
        lows = np.array([c.low for c in candles], dtype=float)
        vols = np.array([float(c.tick_volume) for c in candles], dtype=float)

        feature_names = [
            "ret_1",
            "ret_3",
            "ret_5",
            "ret_10",
            "vol_10",
            "vol_20",
            "sma_ratio_10_30",
            "rsi_14_norm",
            "hl_range_pct",
            "vol_z_20",
        ]

        X_rows: list[list[float]] = []
        y_dir: list[int] = []
        y_ret: list[float] = []
        ts_list: list[datetime] = []

        start_idx = 30
        end_idx = len(candles) - horizon_bars
        for i in range(start_idx, end_idx):
            c_win = closes[: i + 1]
            r1 = (c_win[-1] / c_win[-2]) - 1.0
            r3 = (c_win[-1] / c_win[-4]) - 1.0
            r5 = (c_win[-1] / c_win[-6]) - 1.0
            r10 = (c_win[-1] / c_win[-11]) - 1.0
            rets_20 = np.diff(c_win[-21:]) / c_win[-21:-1]
            v10 = float(np.std(rets_20[-10:], ddof=1))
            v20 = float(np.std(rets_20, ddof=1))
            sma10 = float(np.mean(c_win[-10:]))
            sma30 = float(np.mean(c_win[-30:]))
            sma_ratio = (sma10 / sma30) - 1.0 if sma30 > 0 else 0.0

            diffs = np.diff(c_win[-15:])
            gains = np.where(diffs > 0, diffs, 0.0)
            losses = np.where(diffs < 0, -diffs, 0.0)
            avg_g = float(np.mean(gains))
            avg_l = float(np.mean(losses))
            rs = avg_g / avg_l if avg_l > 1e-12 else 100.0
            rsi_norm = (100.0 - (100.0 / (1.0 + rs))) / 100.0

            hl_pct = (highs[i] - lows[i]) / closes[i] if closes[i] > 0 else 0.0
            v_win = vols[i - 19 : i + 1]
            v_std = float(np.std(v_win, ddof=1))
            v_z = (vols[i] - float(np.mean(v_win))) / v_std if v_std > 1e-9 else 0.0

            fut_ret = (closes[i + horizon_bars] / closes[i]) - 1.0
            label = 2 if fut_ret > 0.0005 else (0 if fut_ret < -0.0005 else 1)

            X_rows.append([r1, r3, r5, r10, v10, v20, sma_ratio, rsi_norm, hl_pct, v_z])
            y_dir.append(label)
            y_ret.append(float(fut_ret))
            ts_list.append(candles[i].timestamp_utc)

        return (
            np.array(X_rows, dtype=float),
            np.array(y_dir, dtype=int),
            np.array(y_ret, dtype=float),
            ts_list,
            feature_names,
        )
