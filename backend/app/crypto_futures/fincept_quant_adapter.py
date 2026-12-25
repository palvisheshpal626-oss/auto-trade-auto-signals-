"""Clean-Room Fincept-Adapted Quantitative Intelligence & Macro Research Adapter.

LEGAL & COMPATIBILITY GUARANTEE:
- Fincept Terminal (v4.5.3) is licensed AGPL-3.0-or-later and pins Python 3.11 + NumPy 1.x / Pandas <3.0.
- ZERO Fincept source files are copied or imported into this project.
- Every module below is a clean-room implementation against official public upstream API specs or
  published academic algorithms (López de Prado triple-barrier, CVaR/VaR, Shinn et al. Reflexion FTS5)
  using ONLY packages already installed in Python 3.13 (`httpx`, `numpy`, `scipy`, stdlib `sqlite3`).
- Every output uses the standardized metadata envelope required by Phase 8 and is strictly
  `RESEARCH_ENRICHMENT_ONLY` — it never bypasses M18, M19, or strategy validation gates.
"""

from __future__ import annotations

import asyncio
import csv
import io
import math
import time
from datetime import UTC, datetime
from typing import Any

import httpx
import numpy as np
from loguru import logger

from app.crypto_futures.models import FuturesCandle
from app.persistence.sqlite_store import SQLiteStore

ADAPTER_VERSION = "cf-fincept-cleanroom-v1.1.0"
_UA = "AI-Autonomous-Trading-System/1.0"

_REFLEXION_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS cf_loss_reflexions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    signal_id TEXT UNIQUE NOT NULL,
    symbol TEXT NOT NULL,
    timeframe TEXT NOT NULL,
    strategy_id TEXT NOT NULL,
    market_regime TEXT NOT NULL,
    direction TEXT NOT NULL,
    outcome TEXT NOT NULL,
    net_r REAL,
    critique TEXT NOT NULL,
    replan_hint TEXT NOT NULL,
    created_at_utc TEXT NOT NULL
);
CREATE VIRTUAL TABLE IF NOT EXISTS cf_loss_reflexions_fts USING fts5(
    signal_id, symbol, strategy_id, market_regime, critique, replan_hint,
    content='cf_loss_reflexions', content_rowid='id'
);
CREATE TRIGGER IF NOT EXISTS cf_loss_reflexions_ai AFTER INSERT ON cf_loss_reflexions BEGIN
    INSERT INTO cf_loss_reflexions_fts(rowid, signal_id, symbol, strategy_id, market_regime, critique, replan_hint)
    VALUES (new.id, new.signal_id, new.symbol, new.strategy_id, new.market_regime, new.critique, new.replan_hint);
END;
"""


def _envelope(
    *,
    provider: str,
    module: str,
    symbol: str,
    timeframe: str,
    data_timestamp: str | None,
    data_provenance: str,
    output: dict[str, Any],
    availability_status: str,
    validation_status: str = "RESEARCH_ENRICHMENT_ONLY",
    processing_time_ms: float = 0.0,
    error_reason: str | None = None,
    strategy_version: str = "N/A",
) -> dict[str, Any]:
    return {
        "provider": provider,
        "module": module,
        "symbol": symbol,
        "timeframe": timeframe,
        "data_timestamp": data_timestamp,
        "data_provenance": data_provenance,
        "model_version": ADAPTER_VERSION,
        "strategy_version": strategy_version,
        "output": output,
        "availability_status": availability_status,
        "validation_status": validation_status,
        "processing_time_ms": round(processing_time_ms, 2),
        "error_reason": error_reason,
    }


def compute_triple_barrier_labels(
    candles: list[FuturesCandle],
    *,
    symbol: str = "BTCUSDT",
    timeframe: str = "H1",
    tp_atr_mult: float = 1.8,
    sl_atr_mult: float = 1.2,
    max_hold_bars: int = 24,
    atr_period: int = 14,
) -> dict[str, Any]:
    """Clean-room López de Prado causal Triple-Barrier Labeler (SL wins on same-bar tie)."""
    t0 = time.perf_counter()
    closed = [c for c in candles if c.is_closed]
    n = len(closed)
    if n < atr_period + max_hold_bars + 5:
        return _envelope(
            provider="local_cleanroom_quant",
            module="triple_barrier_labeler",
            symbol=symbol.upper(),
            timeframe=timeframe.upper(),
            data_timestamp=closed[-1].timestamp_utc if closed else None,
            data_provenance="DERIVED_FROM_BINANCE_FUTURES_CLOSED_OHLCV",
            output={},
            availability_status="INSUFFICIENT_DATA",
            processing_time_ms=(time.perf_counter() - t0) * 1000.0,
            error_reason=f"Only {n} closed bars (need >= {atr_period + max_hold_bars + 5}).",
        )

    closes = np.array([c.close for c in closed], dtype=np.float64)
    highs = np.array([c.high for c in closed], dtype=np.float64)
    lows = np.array([c.low for c in closed], dtype=np.float64)
    prev_c = np.roll(closes, 1)
    prev_c[0] = closes[0]
    tr = np.maximum(highs - lows, np.maximum(np.abs(highs - prev_c), np.abs(lows - prev_c)))
    atr = np.full(n, np.nan)
    atr[atr_period - 1] = float(np.mean(tr[:atr_period]))
    for i in range(atr_period, n):
        atr[i] = (atr[i - 1] * (atr_period - 1) + tr[i]) / atr_period

    counts = {"upper_tp_first": 0, "lower_sl_first": 0, "vertical_timeout": 0}
    sample_ret_r: list[float] = []
    for i in range(atr_period, n - max_hold_bars):
        a = float(atr[i])
        if not math.isfinite(a) or a <= 0:
            continue
        entry = float(closes[i])
        up = entry + tp_atr_mult * a
        dn = entry - sl_atr_mult * a
        risk = sl_atr_mult * a
        label = 0
        ret_r = (float(closes[i + max_hold_bars]) - entry) / risk
        for j in range(i + 1, i + max_hold_bars + 1):
            hit_dn = lows[j] <= dn
            hit_up = highs[j] >= up
            if hit_dn:  # conservative SL-first
                label = -1
                ret_r = -1.0
                break
            if hit_up:
                label = 1
                ret_r = tp_atr_mult / sl_atr_mult
                break
        if label == 1:
            counts["upper_tp_first"] += 1
        elif label == -1:
            counts["lower_sl_first"] += 1
        else:
            counts["vertical_timeout"] += 1
        sample_ret_r.append(ret_r)

    tot = sum(counts.values())
    return _envelope(
        provider="local_cleanroom_quant",
        module="triple_barrier_labeler",
        symbol=symbol.upper(),
        timeframe=timeframe.upper(),
        data_timestamp=closed[-1].timestamp_utc,
        data_provenance="DERIVED_FROM_BINANCE_FUTURES_CLOSED_OHLCV",
        output={
            "observations": tot,
            "tp_atr_mult": tp_atr_mult,
            "sl_atr_mult": sl_atr_mult,
            "max_hold_bars": max_hold_bars,
            "upper_tp_first_pct": round(counts["upper_tp_first"] / tot * 100.0, 2) if tot else None,
            "lower_sl_first_pct": round(counts["lower_sl_first"] / tot * 100.0, 2) if tot else None,
            "vertical_timeout_pct": round(counts["vertical_timeout"] / tot * 100.0, 2) if tot else None,
            "counts": counts,
            "long_naive_mean_r": round(float(np.mean(sample_ret_r)), 4) if sample_ret_r else None,
            "note": "Long-side symmetric diagnostic baseline (pre-cost); lower barrier wins on same-bar touch.",
        },
        availability_status="AVAILABLE",
        processing_time_ms=(time.perf_counter() - t0) * 1000.0,
    )


def compute_tail_risk_cvar(
    candles: list[FuturesCandle],
    *,
    symbol: str = "BTCUSDT",
    timeframe: str = "H1",
    decay_half_life: int = 48,
) -> dict[str, Any]:
    """Clean-room Mean-CVaR, VaR 95/99 & Exponential-Decay Tail Risk (NumPy/SciPy, no NumPy 1.x pins)."""
    t0 = time.perf_counter()
    closed = [c for c in candles if c.is_closed]
    if len(closed) < 40:
        return _envelope(
            provider="local_cleanroom_quant",
            module="tail_risk_cvar",
            symbol=symbol.upper(),
            timeframe=timeframe.upper(),
            data_timestamp=closed[-1].timestamp_utc if closed else None,
            data_provenance="DERIVED_FROM_BINANCE_FUTURES_CLOSED_OHLCV",
            output={},
            availability_status="INSUFFICIENT_DATA",
            processing_time_ms=(time.perf_counter() - t0) * 1000.0,
            error_reason=f"Only {len(closed)} closed bars (need >= 40).",
        )

    closes = np.array([c.close for c in closed], dtype=np.float64)
    rets = np.diff(np.log(np.maximum(closes, 1e-12)))
    m = len(rets)
    lam = math.log(2.0) / max(1.0, float(decay_half_life))
    weights = np.exp(-lam * np.arange(m - 1, -1, -1, dtype=np.float64))
    weights /= np.sum(weights)

    var_95 = float(np.percentile(rets, 5))
    var_99 = float(np.percentile(rets, 1))
    tail_95 = rets[rets <= var_95]
    tail_99 = rets[rets <= var_99]
    cvar_95 = float(np.mean(tail_95)) if len(tail_95) > 0 else var_95
    cvar_99 = float(np.mean(tail_99)) if len(tail_99) > 0 else var_99

    w_mean = float(np.sum(weights * rets))
    w_var = float(np.sum(weights * (rets - w_mean) ** 2))
    w_std = math.sqrt(max(0.0, w_var))

    # Weighted empirical CVaR 95% (exponentially decayed probabilities — fortitudo concept, clean-room math)
    order = np.argsort(rets)
    s_rets = rets[order]
    s_w = weights[order]
    cum_w = np.cumsum(s_w)
    mask_w = cum_w <= 0.05
    if not np.any(mask_w):
        w_cvar_95 = float(s_rets[0])
    else:
        w_cvar_95 = float(np.sum(s_rets[mask_w] * s_w[mask_w]) / max(1e-12, float(np.sum(s_w[mask_w]))))

    return _envelope(
        provider="local_cleanroom_quant",
        module="tail_risk_cvar",
        symbol=symbol.upper(),
        timeframe=timeframe.upper(),
        data_timestamp=closed[-1].timestamp_utc,
        data_provenance="DERIVED_FROM_BINANCE_FUTURES_CLOSED_OHLCV",
        output={
            "returns_count": m,
            "decay_half_life_bars": decay_half_life,
            "bar_var_95_pct": round(var_95 * 100.0, 4),
            "bar_cvar_95_pct": round(cvar_95 * 100.0, 4),
            "bar_var_99_pct": round(var_99 * 100.0, 4),
            "bar_cvar_99_pct": round(cvar_99 * 100.0, 4),
            "exp_decay_mean_pct": round(w_mean * 100.0, 5),
            "exp_decay_std_pct": round(w_std * 100.0, 4),
            "exp_decay_cvar_95_pct": round(w_cvar_95 * 100.0, 4),
            "downside_tail_ratio": round(abs(cvar_95) / max(1e-9, w_std), 3),
        },
        availability_status="AVAILABLE",
        processing_time_ms=(time.perf_counter() - t0) * 1000.0,
    )


def compute_distribution_moments(
    candles: list[FuturesCandle],
    *,
    symbol: str = "BTCUSDT",
    timeframe: str = "H1",
) -> dict[str, Any]:
    """Clean-room return distribution moments (skewness, excess kurtosis, Jarque-Bera, Cornish-Fisher VaR)."""
    t0 = time.perf_counter()
    closed = [c for c in candles if c.is_closed]
    if len(closed) < 40:
        return _envelope(
            provider="local_cleanroom_quant",
            module="distribution_moments_tail",
            symbol=symbol.upper(),
            timeframe=timeframe.upper(),
            data_timestamp=closed[-1].timestamp_utc if closed else None,
            data_provenance="DERIVED_FROM_BINANCE_FUTURES_CLOSED_OHLCV",
            output={},
            availability_status="INSUFFICIENT_DATA",
            processing_time_ms=(time.perf_counter() - t0) * 1000.0,
            error_reason=f"Only {len(closed)} closed bars (need >= 40).",
        )
    closes = np.array([c.close for c in closed], dtype=np.float64)
    rets = np.diff(np.log(np.maximum(closes, 1e-12)))
    n = len(rets)
    mu = float(np.mean(rets))
    sd = float(np.std(rets, ddof=1))
    if sd <= 1e-12:
        skew = 0.0
        ex_kurt = 0.0
        jb = 0.0
        cf_var95 = mu
    else:
        z = (rets - mu) / sd
        skew = float(np.mean(z ** 3))
        ex_kurt = float(np.mean(z ** 4) - 3.0)
        jb = float((n / 6.0) * (skew ** 2 + (ex_kurt ** 2) / 4.0))
        z0 = -1.6448536269514722
        z_cf = z0 + (z0 ** 2 - 1.0) * skew / 6.0 + (z0 ** 3 - 3.0 * z0) * ex_kurt / 24.0 - (2.0 * z0 ** 3 - 5.0 * z0) * (skew ** 2) / 36.0
        cf_var95 = mu + z_cf * sd
    return _envelope(
        provider="local_cleanroom_quant",
        module="distribution_moments_tail",
        symbol=symbol.upper(),
        timeframe=timeframe.upper(),
        data_timestamp=closed[-1].timestamp_utc,
        data_provenance="DERIVED_FROM_BINANCE_FUTURES_CLOSED_OHLCV",
        output={
            "returns_count": n,
            "mean_pct": round(mu * 100.0, 5),
            "std_pct": round(sd * 100.0, 4),
            "skewness": round(skew, 4),
            "excess_kurtosis": round(ex_kurt, 4),
            "jarque_bera_stat": round(jb, 2),
            "fat_tail_flag": bool(ex_kurt > 1.0),
            "cornish_fisher_var_95_pct": round(cf_var95 * 100.0, 4),
            "realized_vol_ann_pct": round(sd * math.sqrt(8760.0 if timeframe.upper() == "H1" else 35040.0 if timeframe.upper() == "M15" else 365.0) * 100.0, 2),
        },
        availability_status="AVAILABLE",
        processing_time_ms=(time.perf_counter() - t0) * 1000.0,
    )


def compute_cross_asset_factors(
    symbol_candles: dict[str, list[FuturesCandle]],
    *,
    timeframe: str = "H1",
) -> dict[str, Any]:
    """Clean-room cross-asset rolling correlation & momentum/volatility dispersion across archived symbols."""
    t0 = time.perf_counter()
    series: dict[str, np.ndarray] = {}
    latest_ts: str | None = None
    for sym, bars in sorted(symbol_candles.items()):
        closed = [b for b in bars if b.is_closed]
        if len(closed) < 60:
            continue
        closes = np.array([b.close for b in closed[-240:]], dtype=np.float64)
        series[sym.upper()] = np.diff(np.log(np.maximum(closes, 1e-12)))
        latest_ts = closed[-1].timestamp_utc
    if len(series) < 2:
        return _envelope(
            provider="local_cleanroom_quant",
            module="cross_asset_factor_research",
            symbol="MULTI_SYMBOL",
            timeframe=timeframe.upper(),
            data_timestamp=latest_ts,
            data_provenance="DERIVED_FROM_BINANCE_FUTURES_CLOSED_OHLCV",
            output={},
            availability_status="INSUFFICIENT_DATA",
            processing_time_ms=(time.perf_counter() - t0) * 1000.0,
            error_reason="Need >= 2 symbols with >= 60 closed bars.",
        )
    min_len = min(len(v) for v in series.values())
    syms = list(series.keys())
    mat = np.vstack([series[s][-min_len:] for s in syms])
    corr = np.corrcoef(mat)
    corr_map: dict[str, dict[str, float]] = {}
    off_diag: list[float] = []
    for i, si in enumerate(syms):
        corr_map[si] = {}
        for j, sj in enumerate(syms):
            val = float(corr[i, j]) if np.isfinite(corr[i, j]) else 0.0
            corr_map[si][sj] = round(val, 4)
            if i < j:
                off_diag.append(val)
    mom_24 = {s: round(float(np.sum(series[s][-24:]) * 100.0), 3) for s in syms}
    vol_24 = {s: round(float(np.std(series[s][-24:], ddof=1) * 100.0), 4) for s in syms}
    return _envelope(
        provider="local_cleanroom_quant",
        module="cross_asset_factor_research",
        symbol=",".join(syms),
        timeframe=timeframe.upper(),
        data_timestamp=latest_ts,
        data_provenance="DERIVED_FROM_BINANCE_FUTURES_CLOSED_OHLCV",
        output={
            "symbols": syms,
            "aligned_bars": min_len,
            "avg_pairwise_corr": round(float(np.mean(off_diag)), 4) if off_diag else None,
            "corr_matrix": corr_map,
            "momentum_24bar_pct": mom_24,
            "volatility_24bar_pct": vol_24,
        },
        availability_status="AVAILABLE",
        processing_time_ms=(time.perf_counter() - t0) * 1000.0,
    )


class ReflexionLossStore:
    """Clean-room SQLite FTS5 episodic critique store (Shinn et al. 2023 Reflexion pattern)."""

    def __init__(self, sqlite: SQLiteStore) -> None:
        self.sqlite = sqlite
        self._ready = False

    def ensure_schema(self) -> None:
        if self._ready:
            return
        try:
            conn = self.sqlite._connect()
            try:
                conn.executescript(_REFLEXION_SCHEMA_SQL)
            finally:
                conn.close()
            self._ready = True
        except Exception as exc:
            logger.debug("cf_loss_reflexions schema warning: {}", exc)

    def record_loss_critique(
        self,
        *,
        signal_id: str,
        symbol: str,
        timeframe: str,
        strategy_id: str,
        market_regime: str,
        direction: str,
        outcome: str,
        net_r: float | None,
        mtf_alignment: str,
        deriv_bias: str,
        rank_score: float,
    ) -> None:
        self.ensure_schema()
        critique = (
            f"{direction} {symbol} {timeframe} via {strategy_id} closed as {outcome} "
            f"(net={net_r}R) in regime={market_regime}, MTF={mtf_alignment}, deriv={deriv_bias}, rank={rank_score}."
        )
        hints: list[str] = []
        if mtf_alignment in ("MIXED", "NEUTRAL"):
            hints.append("require higher-TF directional alignment")
        if (direction == "LONG" and deriv_bias in ("BEARISH", "CONTRARIAN_CROWDED_LONG")) or (
            direction == "SHORT" and deriv_bias in ("BULLISH", "CONTRARIAN_CROWDED_SHORT")
        ):
            hints.append("derivatives bias opposed signal direction")
        if market_regime in ("RANGING", "LOW_VOLATILITY", "UNCERTAIN"):
            hints.append("avoid trend/breakout entries in low-conviction regime")
        replan_hint = "; ".join(hints) if hints else "review stop distance and OOS sample before enabling"

        now_iso = datetime.now(UTC).isoformat()
        try:
            with self.sqlite.transaction() as conn:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO cf_loss_reflexions
                    (signal_id, symbol, timeframe, strategy_id, market_regime, direction, outcome, net_r, critique, replan_hint, created_at_utc)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (signal_id, symbol.upper(), timeframe.upper(), strategy_id, market_regime, direction, outcome, net_r, critique, replan_hint, now_iso),
                )
        except Exception as exc:
            logger.debug("record_loss_critique warning: {}", exc)

    def query(self, q: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
        self.ensure_schema()
        conn = self.sqlite._connect()
        try:
            if q and q.strip():
                safe_q = " ".join(tok for tok in q.replace('"', "").split() if tok.isalnum())
                if safe_q:
                    rows = conn.execute(
                        """
                        SELECT r.* FROM cf_loss_reflexions r
                        JOIN cf_loss_reflexions_fts f ON r.id = f.rowid
                        WHERE cf_loss_reflexions_fts MATCH ?
                        ORDER BY r.id DESC LIMIT ?
                        """,
                        (safe_q, limit),
                    ).fetchall()
                    return [dict(r) for r in rows]
            rows = conn.execute("SELECT * FROM cf_loss_reflexions ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
            return [dict(r) for r in rows]
        except Exception:
            return []
        finally:
            conn.close()


class FinceptQuantAdapter:
    """Clean-room orchestrator for Fincept-cataloged public macro/sentiment feeds & quant tools."""

    def __init__(self, sqlite: SQLiteStore) -> None:
        self.reflexions = ReflexionLossStore(sqlite)
        self._cache: dict[str, Any] | None = None
        self._cache_mono: float = 0.0
        self.cache_ttl_sec: float = 1800.0  # 30m cache for daily/weekly macro feeds

    async def _fetch_cboe_vol_regime(self, client: httpx.AsyncClient) -> dict[str, Any]:
        t0 = time.perf_counter()
        try:
            rv, rv3 = await asyncio.gather(
                client.get("https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv"),
                client.get("https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX3M_History.csv"),
            )
            if rv.status_code != 200 or rv3.status_code != 200:
                raise RuntimeError(f"CBOE HTTP {rv.status_code}/{rv3.status_code}")
            vix_rows = list(csv.DictReader(io.StringIO(rv.text)))
            v3m_rows = list(csv.DictReader(io.StringIO(rv3.text)))
            vix_last = vix_rows[-1]
            v3m_last = v3m_rows[-1]
            vix_close = float(vix_last["CLOSE"])
            v3m_close = float(v3m_last["CLOSE"])
            ratio = round(vix_close / max(1e-9, v3m_close), 4)
            regime = "BACKWARDATION_PANIC" if ratio >= 1.0 else ("ELEVATED_STRESS" if vix_close >= 22.0 else "CONTANGO_CALM")
            return _envelope(
                provider="cboe_public_cdn",
                module="cboe_volatility_regime",
                symbol="VIX/VIX3M",
                timeframe="D1",
                data_timestamp=vix_last.get("DATE"),
                data_provenance="EXCHANGE_PUBLIC_CSV",
                output={
                    "vix_close": vix_close,
                    "vix3m_close": v3m_close,
                    "vix_vix3m_ratio": ratio,
                    "vol_term_regime": regime,
                    "vix_history_rows": len(vix_rows),
                },
                availability_status="AVAILABLE",
                processing_time_ms=(time.perf_counter() - t0) * 1000.0,
            )
        except Exception as exc:
            return _envelope(
                provider="cboe_public_cdn",
                module="cboe_volatility_regime",
                symbol="VIX/VIX3M",
                timeframe="D1",
                data_timestamp=None,
                data_provenance="UNAVAILABLE",
                output={},
                availability_status="ERROR",
                processing_time_ms=(time.perf_counter() - t0) * 1000.0,
                error_reason=str(exc)[:180],
            )

    async def _fetch_fear_and_greed(self, client: httpx.AsyncClient) -> dict[str, Any]:
        t0 = time.perf_counter()
        try:
            r = await client.get("https://api.alternative.me/fng/?limit=30")
            if r.status_code != 200:
                raise RuntimeError(f"Alternative.me HTTP {r.status_code}")
            data = r.json().get("data") or []
            if not data:
                raise RuntimeError("Empty FNG payload")
            cur = data[0]
            vals = [int(x["value"]) for x in data if x.get("value") is not None]
            ts_int = int(cur.get("timestamp") or 0)
            ts_iso = datetime.fromtimestamp(ts_int, tz=UTC).isoformat() if ts_int else None
            return _envelope(
                provider="alternative_me_public",
                module="crypto_fear_and_greed",
                symbol="CRYPTO_MARKET",
                timeframe="D1",
                data_timestamp=ts_iso,
                data_provenance="THIRD_PARTY_PUBLIC_INDEX",
                output={
                    "value": int(cur["value"]),
                    "classification": str(cur.get("value_classification") or "UNKNOWN"),
                    "avg_30d": round(float(np.mean(vals)), 2) if vals else None,
                    "min_30d": min(vals) if vals else None,
                    "max_30d": max(vals) if vals else None,
                },
                availability_status="AVAILABLE",
                processing_time_ms=(time.perf_counter() - t0) * 1000.0,
            )
        except Exception as exc:
            return _envelope(
                provider="alternative_me_public",
                module="crypto_fear_and_greed",
                symbol="CRYPTO_MARKET",
                timeframe="D1",
                data_timestamp=None,
                data_provenance="UNAVAILABLE",
                output={},
                availability_status="ERROR",
                processing_time_ms=(time.perf_counter() - t0) * 1000.0,
                error_reason=str(exc)[:180],
            )

    async def _fetch_defillama_stables(self, client: httpx.AsyncClient) -> dict[str, Any]:
        t0 = time.perf_counter()
        try:
            r = await client.get("https://stablecoins.llama.fi/stablecoins?includePrices=false")
            if r.status_code != 200:
                raise RuntimeError(f"DeFiLlama HTTP {r.status_code}")
            assets = r.json().get("peggedAssets") or []
            total = 0.0
            top: list[dict[str, Any]] = []
            for a in assets:
                circ = float((a.get("circulating") or {}).get("peggedUSD") or 0.0)
                total += circ
                if len(top) < 5:
                    top.append({"symbol": a.get("symbol"), "circulating_usd": round(circ, 2)})
            usdt = next((float((a.get("circulating") or {}).get("peggedUSD") or 0.0) for a in assets if a.get("symbol") == "USDT"), 0.0)
            return _envelope(
                provider="defillama_public",
                module="stablecoin_liquidity",
                symbol="USDT_TOTAL",
                timeframe="D1",
                data_timestamp=datetime.now(UTC).isoformat(),
                data_provenance="THIRD_PARTY_PUBLIC_API",
                output={
                    "assets_count": len(assets),
                    "total_stablecoin_usd": round(total, 2),
                    "usdt_dominance_pct": round(usdt / total * 100.0, 2) if total > 0 else None,
                    "top_5": top,
                },
                availability_status="AVAILABLE",
                processing_time_ms=(time.perf_counter() - t0) * 1000.0,
            )
        except Exception as exc:
            return _envelope(
                provider="defillama_public",
                module="stablecoin_liquidity",
                symbol="USDT_TOTAL",
                timeframe="D1",
                data_timestamp=None,
                data_provenance="UNAVAILABLE",
                output={},
                availability_status="ERROR",
                processing_time_ms=(time.perf_counter() - t0) * 1000.0,
                error_reason=str(exc)[:180],
            )

    async def _fetch_cftc_cot(self, client: httpx.AsyncClient, code: str = "133741", label: str = "CME_BTC", module_name: str = "cftc_cot_btc_positioning") -> dict[str, Any]:
        t0 = time.perf_counter()
        url = (
            "https://publicreporting.cftc.gov/resource/gpe5-46if.json"
            f"?$where=cftc_contract_market_code='{code}'&$order=report_date_as_yyyy_mm_dd%20DESC&$limit=2"
        )
        try:
            r = await client.get(url)
            if r.status_code != 200:
                raise RuntimeError(f"CFTC HTTP {r.status_code}")
            rows = r.json()
            if not rows:
                raise RuntimeError("No CFTC COT rows returned")
            cur = rows[0]
            lev_l = int(float(cur.get("lev_money_positions_long") or 0))
            lev_s = int(float(cur.get("lev_money_positions_short") or 0))
            am_l = int(float(cur.get("asset_mgr_positions_long") or 0))
            am_s = int(float(cur.get("asset_mgr_positions_short") or 0))
            oi = int(float(cur.get("open_interest_all") or 0))
            return _envelope(
                provider="cftc_public_socrata",
                module=module_name,
                symbol=label,
                timeframe="W1",
                data_timestamp=str(cur.get("report_date_as_yyyy_mm_dd") or ""),
                data_provenance="GOV_EXCHANGE_REPORTED_WEEKLY_TFF",
                output={
                    "report_week": cur.get("yyyy_report_week_ww"),
                    "open_interest_contracts": oi,
                    "lev_money_long": lev_l,
                    "lev_money_short": lev_s,
                    "lev_money_net": lev_l - lev_s,
                    "asset_mgr_long": am_l,
                    "asset_mgr_short": am_s,
                    "asset_mgr_net": am_l - am_s,
                    "caveat": "Weekly Tuesday CME snapshot published Friday; lags intraday perpetual flows.",
                },
                availability_status="AVAILABLE",
                processing_time_ms=(time.perf_counter() - t0) * 1000.0,
            )
        except Exception as exc:
            return _envelope(
                provider="cftc_public_socrata",
                module=module_name,
                symbol=label,
                timeframe="W1",
                data_timestamp=None,
                data_provenance="UNAVAILABLE",
                output={},
                availability_status="ERROR",
                processing_time_ms=(time.perf_counter() - t0) * 1000.0,
                error_reason=str(exc)[:180],
            )

    async def snapshot(
        self,
        *,
        refresh: bool = False,
        candles: list[FuturesCandle] | None = None,
        symbol: str = "BTCUSDT",
        timeframe: str = "H1",
        cross_asset_candles: dict[str, list[FuturesCandle]] | None = None,
    ) -> dict[str, Any]:
        """Return standardized clean-room Fincept-adapted macro + quant research bundle."""
        now_m = time.monotonic()
        if refresh or self._cache is None or (now_m - self._cache_mono) >= self.cache_ttl_sec:
            async with httpx.AsyncClient(timeout=12.0, follow_redirects=True, headers={"User-Agent": _UA}) as client:
                cboe, fng, stables, cot_btc, cot_eth = await asyncio.gather(
                    self._fetch_cboe_vol_regime(client),
                    self._fetch_fear_and_greed(client),
                    self._fetch_defillama_stables(client),
                    self._fetch_cftc_cot(client, "133741", "CME_BTC", "cftc_cot_btc_positioning"),
                    self._fetch_cftc_cot(client, "146021", "CME_ETH", "cftc_cot_eth_positioning"),
                )
            self._cache = {
                "cboe_volatility_regime": cboe,
                "crypto_fear_and_greed": fng,
                "stablecoin_liquidity": stables,
                "cftc_cot_btc": cot_btc,
                "cftc_cot_eth": cot_eth,
            }
            self._cache_mono = now_m

        modules = dict(self._cache)
        if candles:
            modules["triple_barrier_labeler"] = compute_triple_barrier_labels(candles, symbol=symbol, timeframe=timeframe)
            modules["tail_risk_cvar"] = compute_tail_risk_cvar(candles, symbol=symbol, timeframe=timeframe)
            modules["distribution_moments_tail"] = compute_distribution_moments(candles, symbol=symbol, timeframe=timeframe)
        if cross_asset_candles:
            modules["cross_asset_factor_research"] = compute_cross_asset_factors(cross_asset_candles, timeframe=timeframe)
        modules["reflexion_loss_store"] = _envelope(
            provider="local_sqlite_fts5",
            module="reflexion_loss_store",
            symbol="ALL_CRYPTO_FUTURES",
            timeframe="EVENT",
            data_timestamp=datetime.now(UTC).isoformat(),
            data_provenance="INTERNAL_SQLITE_FTS5_DERIVED",
            output={"stored_critiques": len(self.reflexions.query(limit=500)), "recent": self.reflexions.query(limit=5)},
            availability_status="AVAILABLE",
        )
        return {
            "adapter_version": ADAPTER_VERSION,
            "legal_mode": "CLEAN_ROOM_ONLY_NO_AGPL_SOURCE_COPIED",
            "fincept_reference_repo": "https://github.com/Fincept-Corporation/FinceptTerminal (v4.5.3, AGPL-3.0)",
            "validation_status": "RESEARCH_ENRICHMENT_ONLY",
            "modules_count": len(modules),
            "available_count": sum(1 for v in modules.values() if v.get("availability_status") == "AVAILABLE"),
            "modules": modules,
            "captured_at_utc": datetime.now(UTC).isoformat(),
        }
