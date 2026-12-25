"""Phase 1-9 & 11: Advanced Strategy Discovery, Loss Root-Cause, Exit Research & Tournament."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import numpy as np
import pandas as pd

from app.fund_manager.performance import wilson_ci_95
from app.quant_research.ablation_tournament import StrategyLifecycleState, TournamentCandidate
from app.quant_research.data_foundation import PointInTimeFeatureEngine, QuantDataFoundation
from app.quant_research.regime_classifier import MarketRegimeEngine, MarketRegimeLabel


STRATEGY_DEFINITIONS: dict[str, dict[str, str]] = {
    "TF_01": {"family": "TREND_FOLLOWING", "name": "EMA 9/21 Crossover", "version": "1.0"},
    "TF_02": {"family": "TREND_FOLLOWING", "name": "EMA 20/50 Crossover", "version": "1.0"},
    "PB_01": {"family": "TREND_PULLBACK", "name": "EMA Trend Pullback (RSI 40-55)", "version": "1.0"},
    "MR_01": {"family": "MEAN_REVERSION", "name": "RSI + Bollinger Mean Reversion", "version": "1.0"},
    "BR_01": {"family": "BREAKOUT", "name": "20-Bar Donchian + Vol Expansion", "version": "1.0"},
    "BO_RETEST_01": {"family": "BREAKOUT_RETEST", "name": "Breakout Retest Continuation", "version": "1.0"},
    "MOM_01": {"family": "MOMENTUM", "name": "MACD + ROC + ADX Momentum", "version": "1.0"},
    "VOL_EXP_01": {"family": "VOLATILITY_EXPANSION", "name": "ATR Expansion + Strong Body", "version": "1.0"},
    "REV_PA_01": {"family": "PRICE_ACTION_REVERSAL", "name": "Engulfing Reversal at RSI Extreme", "version": "1.0"},
    "SESS_LDN_01": {"family": "SESSION_BASED", "name": "London/NY Overlap Momentum", "version": "1.0"},
}


def generate_strategy_signals(
    strategy_id: str,
    df: pd.DataFrame,
    feats: pd.DataFrame,
    min_spacing: int = 8,
) -> pd.Series:
    """Generate non-overlapping causal BUY/SELL/WAIT signals for a given strategy ID."""
    c = pd.to_numeric(df["close"], errors="coerce").astype(float)
    h = pd.to_numeric(df["high"], errors="coerce").astype(float)
    l = pd.to_numeric(df["low"], errors="coerce").astype(float)

    ema9 = c.ewm(span=9, adjust=False).mean()
    ema20 = c.ewm(span=20, adjust=False).mean()
    ema21 = c.ewm(span=21, adjust=False).mean()
    ema50 = c.ewm(span=50, adjust=False).mean()
    sma20 = c.rolling(20, min_periods=5).mean()
    std20 = c.rolling(20, min_periods=5).std().fillna(0.0)
    bb_up = sma20 + 2.0 * std20
    bb_dn = sma20 - 2.0 * std20

    rsi = feats["rsi_14"]
    adx = feats["adx_14"]
    macd_h = feats["macd_hist"]
    roc14 = feats["roc_14"]
    vol_exp = feats["vol_expansion_ratio"]
    body_r = feats["body_ratio"]
    bull_eng = feats["is_bull_engulf"]
    bear_eng = feats["is_bear_engulf"]
    overlap = feats["is_overlap"]

    raw = pd.Series("WAIT", index=df.index)
    sid = strategy_id.upper()

    if sid == "TF_01":
        raw[(ema9 > ema21) & (ema9.shift(1) <= ema21.shift(1))] = "BUY"
        raw[(ema9 < ema21) & (ema9.shift(1) >= ema21.shift(1))] = "SELL"
    elif sid == "TF_02":
        raw[(ema20 > ema50) & (ema20.shift(1) <= ema50.shift(1))] = "BUY"
        raw[(ema20 < ema50) & (ema20.shift(1) >= ema50.shift(1))] = "SELL"
    elif sid == "PB_01":
        raw[(ema21 > ema50) & (adx >= 20) & (rsi >= 40) & (rsi <= 55) & (c > ema21) & (c.shift(1) <= ema21.shift(1))] = "BUY"
        raw[(ema21 < ema50) & (adx >= 20) & (rsi >= 45) & (rsi <= 60) & (c < ema21) & (c.shift(1) >= ema21.shift(1))] = "SELL"
    elif sid == "MR_01":
        raw[(rsi < 32) & (c <= bb_dn)] = "BUY"
        raw[(rsi > 68) & (c >= bb_up)] = "SELL"
    elif sid == "BR_01":
        hi20 = h.shift(1).rolling(20, min_periods=10).max()
        lo20 = l.shift(1).rolling(20, min_periods=10).min()
        raw[(c > hi20) & (vol_exp >= 1.15)] = "BUY"
        raw[(c < lo20) & (vol_exp >= 1.15)] = "SELL"
    elif sid == "BO_RETEST_01":
        hi20 = h.shift(2).rolling(20, min_periods=10).max()
        lo20 = l.shift(2).rolling(20, min_periods=10).min()
        raw[(c.shift(1) > hi20.shift(1)) & (l <= hi20 * 1.0005) & (c > ema21)] = "BUY"
        raw[(c.shift(1) < lo20.shift(1)) & (h >= lo20 * 0.9995) & (c < ema21)] = "SELL"
    elif sid == "MOM_01":
        raw[(macd_h > 0) & (roc14 > 0.001) & (adx >= 22) & (rsi > 52) & (rsi < 72)] = "BUY"
        raw[(macd_h < 0) & (roc14 < -0.001) & (adx >= 22) & (rsi < 48) & (rsi > 28)] = "SELL"
    elif sid == "VOL_EXP_01":
        raw[(vol_exp >= 1.35) & (body_r >= 0.55) & (c > df["open"].astype(float)) & (ema9 > ema21)] = "BUY"
        raw[(vol_exp >= 1.35) & (body_r >= 0.55) & (c < df["open"].astype(float)) & (ema9 < ema21)] = "SELL"
    elif sid == "REV_PA_01":
        raw[(bull_eng > 0.5) & (rsi <= 38)] = "BUY"
        raw[(bear_eng > 0.5) & (rsi >= 62)] = "SELL"
    elif sid == "SESS_LDN_01":
        raw[(overlap > 0.5) & (adx >= 20) & (ema9 > ema21) & (macd_h > 0)] = "BUY"
        raw[(overlap > 0.5) & (adx >= 20) & (ema9 < ema21) & (macd_h < 0)] = "SELL"

    # Enforce independent non-overlapping signal spacing
    spaced = pd.Series("WAIT", index=df.index)
    last_idx = -min_spacing - 1
    for i in range(len(raw)):
        val = str(raw.iloc[i])
        if val in ("BUY", "SELL") and (i - last_idx) >= min_spacing:
            spaced.iloc[i] = val
            last_idx = i
    return spaced


def simulate_exit_policy(
    df: pd.DataFrame,
    signals: pd.Series,
    feats: pd.DataFrame,
    sl_atr_mult: float = 1.0,
    tp_atr_mult: float = 1.8,
    horizon_bars: int = 16,
    trailing_be_at_r: float | None = None,
    cost_pct: float = 0.0004,
) -> pd.DataFrame:
    """Simulate realistic trade outcomes with SL/TP/BE-trailing/horizon and costs in R-units."""
    c = pd.to_numeric(df["close"], errors="coerce").to_numpy(dtype=float)
    h = pd.to_numeric(df["high"], errors="coerce").to_numpy(dtype=float)
    l = pd.to_numeric(df["low"], errors="coerce").to_numpy(dtype=float)
    atr = pd.to_numeric(feats["atr_14"], errors="coerce").to_numpy(dtype=float)

    n = len(df)
    trades: list[dict[str, Any]] = []
    for i in range(30, n - horizon_bars):
        sig = str(signals.iloc[i]).upper()
        if sig not in ("BUY", "SELL"):
            continue
        entry = c[i]
        a = max(atr[i], entry * 0.0004)
        sl_dist = a * sl_atr_mult
        tp_dist = a * tp_atr_mult
        cost_r = (cost_pct * entry) / sl_dist

        sl_px = entry - sl_dist if sig == "BUY" else entry + sl_dist
        tp_px = entry + tp_dist if sig == "BUY" else entry - tp_dist
        exit_r = 0.0
        exit_reason = "TIME_EXIT"
        hold_bars = horizon_bars
        be_armed = False

        for j in range(i + 1, min(n, i + 1 + horizon_bars)):
            if sig == "BUY":
                if l[j] <= sl_px:
                    exit_r = (sl_px - entry) / sl_dist
                    exit_reason = "BE_STOP" if be_armed and abs(sl_px - entry) < 1e-9 else "SL_HIT"
                    hold_bars = j - i
                    break
                if h[j] >= tp_px:
                    exit_r = tp_dist / sl_dist
                    exit_reason = "TP_HIT"
                    hold_bars = j - i
                    break
                if trailing_be_at_r is not None and not be_armed and (h[j] - entry) >= sl_dist * trailing_be_at_r:
                    sl_px = entry
                    be_armed = True
            else:
                if h[j] >= sl_px:
                    exit_r = (entry - sl_px) / sl_dist
                    exit_reason = "BE_STOP" if be_armed and abs(sl_px - entry) < 1e-9 else "SL_HIT"
                    hold_bars = j - i
                    break
                if l[j] <= tp_px:
                    exit_r = tp_dist / sl_dist
                    exit_reason = "TP_HIT"
                    hold_bars = j - i
                    break
                if trailing_be_at_r is not None and not be_armed and (entry - l[j]) >= sl_dist * trailing_be_at_r:
                    sl_px = entry
                    be_armed = True
        else:
            last_px = c[min(n - 1, i + horizon_bars)]
            exit_r = ((last_px - entry) / sl_dist) if sig == "BUY" else ((entry - last_px) / sl_dist)

        net_r = float(exit_r - cost_r)
        trades.append(
            {
                "bar_index": i,
                "timestamp_utc": str(df["timestamp_utc"].iloc[i]) if "timestamp_utc" in df.columns else str(i),
                "direction": sig,
                "entry_price": round(entry, 5),
                "sl_price": round(entry - sl_dist if sig == "BUY" else entry + sl_dist, 5),
                "tp_price": round(tp_px, 5),
                "exit_reason": exit_reason,
                "hold_bars": hold_bars,
                "gross_r": round(exit_r, 4),
                "cost_r": round(cost_r, 4),
                "net_r": round(net_r, 4),
                "is_win": net_r > 0,
            }
        )
    return pd.DataFrame(trades)


class StrategyDiscoveryEngine:
    """Comprehensive OOS Strategy Research, Loss Root-Cause & Tournament Engine."""

    def audit_tf01_losses(
        self,
        symbol: str,
        timeframe: str,
        df: pd.DataFrame,
    ) -> dict[str, Any]:
        dq = QuantDataFoundation().validate_bars(df, symbol=symbol, timeframe=timeframe, min_bars=100)
        if not dq.is_valid:
            return {"symbol": symbol, "timeframe": timeframe, "status": "INVALID_DATA", "issues": dq.issues}

        feats = PointInTimeFeatureEngine().build_features(df)
        regimes = MarketRegimeEngine().classify_series(feats)
        sigs = generate_strategy_signals("TF_01", df, feats, min_spacing=12)
        sim = simulate_exit_policy(df, sigs, feats)
        if sim.empty:
            return {"symbol": symbol, "timeframe": timeframe, "status": "INSUFFICIENT_SIGNALS"}

        cause_counts: dict[str, int] = {}
        by_dir: dict[str, dict[str, Any]] = {"BUY": {"trades": 0, "wins": 0, "net_r": 0.0}, "SELL": {"trades": 0, "wins": 0, "net_r": 0.0}}
        losing_samples: list[dict[str, Any]] = []

        for _, row in sim.iterrows():
            idx = int(row["bar_index"])
            d = str(row["direction"])
            by_dir[d]["trades"] += 1
            by_dir[d]["net_r"] = round(by_dir[d]["net_r"] + float(row["net_r"]), 3)
            if bool(row["is_win"]):
                by_dir[d]["wins"] += 1
                continue

            reg = regimes[idx].value
            adx = float(feats.iloc[idx]["adx_14"])
            rsi = float(feats.iloc[idx]["rsi_14"])
            sp_atr = float(feats.iloc[idx]["spread_to_atr"])
            causes: list[str] = []
            if reg in ("SIDEWAYS", "LOW_VOLATILITY", "UNCERTAIN"):
                causes.append("Sideways/Uncertain market regime")
            if adx < 20.0:
                causes.append("Weak trend/momentum (ADX < 20)")
            if (d == "BUY" and rsi > 65) or (d == "SELL" and rsi < 35):
                causes.append("Late entry (stretched RSI)")
            if sp_atr > 0.25:
                causes.append("High trading costs relative to ATR")
            if row["exit_reason"] == "SL_HIT" and int(row["hold_bars"]) <= 3:
                causes.append("False breakout / immediate stop-out")
            if not causes:
                causes.append("Wrong direction / counter-swing reversal")

            for c_name in causes:
                cause_counts[c_name] = cause_counts.get(c_name, 0) + 1
            if len(losing_samples) < 10:
                losing_samples.append(
                    {
                        "timestamp_utc": row["timestamp_utc"],
                        "direction": d,
                        "regime": reg,
                        "adx": round(adx, 2),
                        "rsi": round(rsi, 2),
                        "exit_reason": row["exit_reason"],
                        "hold_bars": int(row["hold_bars"]),
                        "net_r": float(row["net_r"]),
                        "causes": causes,
                    }
                )

        return {
            "symbol": symbol,
            "timeframe": timeframe,
            "total_signals": len(sim),
            "by_direction": by_dir,
            "supported_loss_causes": dict(sorted(cause_counts.items(), key=lambda kv: kv[1], reverse=True)),
            "sample_losing_trades": losing_samples,
        }

    def evaluate_exit_policies(
        self,
        strategy_id: str,
        df: pd.DataFrame,
        feats: pd.DataFrame,
        signals: pd.Series,
    ) -> list[dict[str, Any]]:
        policies = [
            {"name": "Fixed 1:1.8 ATR", "sl": 1.0, "tp": 1.8, "be": None, "horizon": 16},
            {"name": "Fixed 1:2.5 ATR", "sl": 1.0, "tp": 2.5, "be": None, "horizon": 24},
            {"name": "Wide 1.5:2.25 ATR", "sl": 1.5, "tp": 2.25, "be": None, "horizon": 24},
            {"name": "BE@1R + 1:2.5 ATR", "sl": 1.0, "tp": 2.5, "be": 1.0, "horizon": 24},
        ]
        oos_start = len(df) // 2
        df_oos = df.iloc[oos_start:].reset_index(drop=True)
        feats_oos = feats.iloc[oos_start:].reset_index(drop=True)
        sigs_oos = signals.iloc[oos_start:].reset_index(drop=True)

        out: list[dict[str, Any]] = []
        for p in policies:
            sim = simulate_exit_policy(
                df_oos,
                sigs_oos,
                feats_oos,
                sl_atr_mult=p["sl"],
                tp_atr_mult=p["tp"],
                horizon_bars=p["horizon"],
                trailing_be_at_r=p["be"],
            )
            cnt = len(sim)
            if cnt == 0:
                out.append({"policy": p["name"], "oos_trades": 0, "net_expectancy_r": 0.0, "profit_factor": 0.0})
                continue
            wins = int(sim["is_win"].sum())
            rets = sim["net_r"].to_numpy(dtype=float)
            gp = float(rets[rets > 0].sum())
            gl = float(abs(rets[rets < 0].sum()))
            pf = gp / gl if gl > 0 else (gp if gp > 0 else 0.0)
            out.append(
                {
                    "strategy_id": strategy_id,
                    "policy": p["name"],
                    "oos_trades": cnt,
                    "win_rate_pct": round((wins / cnt) * 100.0, 2),
                    "net_expectancy_r": round(float(rets.mean()), 4),
                    "profit_factor": round(pf, 3),
                }
            )
        return out

    def run_research_matrix(
        self,
        datasets: dict[tuple[str, str], pd.DataFrame],
        strategy_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        """Run chronological OOS matrix across Strategy x Symbol x Timeframe x Direction."""
        sids = strategy_ids or list(STRATEGY_DEFINITIONS.keys())
        fe = PointInTimeFeatureEngine()
        dq = QuantDataFoundation()
        re_eng = MarketRegimeEngine()

        matrix_rows: list[dict[str, Any]] = []
        agg_by_strat: dict[str, list[float]] = {s: [] for s in sids}
        agg_wins_by_strat: dict[str, int] = {s: 0 for s in sids}
        trials_count = 0

        for (sym, tf), df in datasets.items():
            rep = dq.validate_bars(df, symbol=sym, timeframe=tf, min_bars=120)
            if not rep.is_valid:
                continue
            feats = fe.build_features(df)
            regimes = re_eng.classify_series(feats)
            oos_start = len(df) // 2
            df_oos = df.iloc[oos_start:].reset_index(drop=True)
            feats_oos = feats.iloc[oos_start:].reset_index(drop=True)
            reg_oos = regimes[oos_start:]

            for sid in sids:
                sigs_oos = generate_strategy_signals(sid, df_oos, feats_oos, min_spacing=10)
                sim = simulate_exit_policy(df_oos, sigs_oos, feats_oos)
                trials_count += 1
                if sim.empty:
                    continue
                for direction in ("ALL", "BUY", "SELL"):
                    sub = sim if direction == "ALL" else sim[sim["direction"] == direction]
                    cnt = len(sub)
                    if cnt < 4:
                        continue
                    wins = int(sub["is_win"].sum())
                    wr = (wins / cnt) * 100.0
                    ci_lo, ci_hi = wilson_ci_95(wins, cnt)
                    rets = sub["net_r"].to_numpy(dtype=float)
                    gp = float(rets[rets > 0].sum())
                    gl = float(abs(rets[rets < 0].sum()))
                    pf = gp / gl if gl > 0 else (gp if gp > 0 else 0.0)
                    exp_r = float(rets.mean())
                    cum = np.cumsum(rets)
                    peak = np.maximum.accumulate(np.insert(cum, 0, 0.0))[1:]
                    max_dd_r = float(np.max(peak - cum)) if len(cum) > 0 else 0.0
                    dom_reg = reg_oos[int(sub["bar_index"].iloc[-1])].value

                    if direction == "ALL":
                        agg_by_strat[sid].extend(rets.tolist())
                        agg_wins_by_strat[sid] += wins

                    matrix_rows.append(
                        {
                            "strategy_id": sid,
                            "family": STRATEGY_DEFINITIONS.get(sid, {}).get("family", "CUSTOM"),
                            "symbol": sym,
                            "timeframe": tf,
                            "direction": direction,
                            "dominant_regime": dom_reg,
                            "oos_trades": cnt,
                            "wins": wins,
                            "losses": cnt - wins,
                            "win_rate_pct": round(wr, 2),
                            "win_rate_ci_95": [ci_lo, ci_hi],
                            "net_expectancy_r": round(exp_r, 4),
                            "profit_factor": round(pf, 3),
                            "max_drawdown_r": round(max_dd_r, 2),
                            "avg_cost_r": round(float(sub["cost_r"].mean()), 4),
                            "status": "POSITIVE_OOS" if exp_r > 0 and pf > 1.0 and cnt >= 15 else ("INSUFFICIENT_SAMPLE" if cnt < 15 else "NEGATIVE_OOS"),
                        }
                    )

        # Build Strategy Tournament Ranking (Phase 9)
        tournament: list[dict[str, Any]] = []
        champion_assigned = False
        strat_summaries: list[tuple[str, float, int, int, float, float]] = []
        for sid, rets_list in agg_by_strat.items():
            cnt = len(rets_list)
            if cnt == 0:
                strat_summaries.append((sid, -999.0, 0, 0, 0.0, 0.0))
                continue
            arr = np.asarray(rets_list, dtype=float)
            wins = agg_wins_by_strat[sid]
            gp = float(arr[arr > 0].sum())
            gl = float(abs(arr[arr < 0].sum()))
            pf = gp / gl if gl > 0 else (gp if gp > 0 else 0.0)
            exp_r = float(arr.mean())
            cum = np.cumsum(arr)
            peak = np.maximum.accumulate(np.insert(cum, 0, 0.0))[1:]
            max_dd_pct = float(np.max(peak - cum)) if len(cum) > 0 else 0.0
            strat_summaries.append((sid, exp_r, cnt, wins, pf, max_dd_pct))

        strat_summaries.sort(key=lambda x: (x[1], x[4]), reverse=True)
        for sid, exp_r, cnt, wins, pf, max_dd in strat_summaries:
            ci_lo, ci_hi = wilson_ci_95(wins, cnt)
            wr = (wins / cnt) * 100.0 if cnt > 0 else 0.0
            if cnt < 20:
                state = StrategyLifecycleState.RESEARCH
                note = f"INSUFFICIENT DATA ({cnt} < 20 OOS trades)"
            elif exp_r > 0.05 and pf >= 1.15:
                state = StrategyLifecycleState.DEMO_CANDIDATE if not champion_assigned else StrategyLifecycleState.OOS_VALIDATED
                note = "Positive OOS expectancy after costs; requires human approval for DEMO"
                champion_assigned = True
            elif exp_r > 0:
                state = StrategyLifecycleState.SHADOW
                note = "Marginal positive OOS expectancy; keep in shadow"
            else:
                state = StrategyLifecycleState.QUARANTINED
                note = f"Negative OOS expectancy ({exp_r:.3f}R)"

            cand = TournamentCandidate(
                strategy_id=sid,
                state=state,
                oos_trades=cnt,
                oos_win_rate_pct=wr,
                win_rate_ci_95=[ci_lo, ci_hi],
                oos_expectancy=exp_r if exp_r > -900 else 0.0,
                oos_profit_factor=pf,
                oos_max_dd_pct=max_dd,
                is_champion=(state == StrategyLifecycleState.DEMO_CANDIDATE),
                requires_human_approval=True,
                approved_by_human=False,
                notes=note,
            )
            tournament.append(cand.to_dict())

        matrix_rows.sort(key=lambda r: (r["net_expectancy_r"], r["profit_factor"]), reverse=True)
        return {
            "generated_at_utc": datetime.now(UTC).isoformat(),
            "multiple_testing_trials": trials_count,
            "multiple_testing_warning": f"Evaluated {trials_count} combinations; require independent forward shadow confirmation before DEMO promotion.",
            "matrix_count": len(matrix_rows),
            "top_positive_setups": [r for r in matrix_rows if r["net_expectancy_r"] > 0][:20],
            "all_matrix_rows": matrix_rows[:60],
            "tournament": tournament,
        }
