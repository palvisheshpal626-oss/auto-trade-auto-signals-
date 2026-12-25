"""M02 Multi-Provider Autonomous Market Intelligence Runner.

Integrates existing M01, Binance Spot/Futures, biquote.io, MT5, IndicatorEngine,
MTF analysis, PatternScanner (ChartFormationEngine + CandlestickPatternEngine + SMC),
UnifiedSignalLifecycleEngine, and M02 SQLite persistence into one pipeline.

Guarantees:
- Spot and Futures symbols are strictly keyed by (provider_id, symbol). Never merged.
- Crypto scanning continues independently when MT5 is disconnected.
- Closed Forex/Metals markets still run historical analysis and report MARKET_CLOSED
  (never LIVE execution quotes).
- VOL_EXPANSION_BREAKOUT stays restricted to XAUUSD H1.
- Zero fabricated ticks, indicators, probabilities, or signals.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
from loguru import logger

from app.data_intelligence.connectors import USER_AGENT
from app.data_intelligence.multi_market import (
    TF_TO_BINANCE,
    analyze_ohlcv_bars,
    detect_fx_session,
)
from app.intelligence.chart_ta.indicators import IndicatorEngine
from app.intelligence.chart_ta.pattern_scanner import (
    PatternDetectionRecord,
    detect_patterns_for_candles,
)
from app.market_data.models import (
    DataValidityStatus,
    InstrumentCategory,
    NormalizedCandle,
)
from app.scanner.models import (
    InstrumentSubCategory,
    ScannerSnapshot,
    ScannerStatus,
)
from app.scanner.persistence import M02PersistenceStore

PROVIDER_SPOT = "binance_spot_public"
PROVIDER_FUTURES = "binance_futures_public"
PROVIDER_BIQUOTE = "biquote_market_data"
PROVIDER_MT5 = "mt5_broker_terminal"

ALL_SUPPORTED_TFS = ("M1", "M5", "M15", "M30", "H1", "H4", "D1", "W1")
DEFAULT_ANALYSIS_TFS = ("M15", "H1", "H4", "D1")
CRYPTO_STALE_SEC = 45.0
FX_STALE_SEC = 180.0

M02_INDICATORS = (
    ("RSI", {"period": 14}),
    ("MACD", {}),
    ("EMA", {"period": 20}),
    ("SMA", {"period": 20}),
    ("ATR", {"period": 14}),
    ("ADX", {"period": 14}),
    ("BOLLINGER_BANDS", {"period": 20}),
    ("VWAP", {}),
    ("STOCHASTIC", {}),
    ("MOMENTUM", {"period": 10}),
    ("NATR", {"period": 14}),
)

_PRIORITY_CRYPTO_LIQUID = (
    "BTCUSDT",
    "ETHUSDT",
    "BNBUSDT",
    "SOLUSDT",
    "XRPUSDT",
    "DOGEUSDT",
    "ADAUSDT",
    "AVAXUSDT",
    "LINKUSDT",
    "1INCHUSDT",
)
_PRIORITY_FOREX = ("EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD", "USDCHF")
_PRIORITY_MT5 = ("XAUUSD", "XAGUSD", "EURUSD", "GBPUSD", "USDJPY")


def _category_for(market: str, symbol: str) -> InstrumentCategory:
    m = market.upper()
    su = symbol.upper()
    if "CRYPTO" in m or su.endswith(("USDT", "USDC", "FDUSD")):
        return InstrumentCategory.CRYPTO
    if "METAL" in m or su.startswith(("XAU", "XAG", "GOLD", "SILVER")):
        return InstrumentCategory.METALS
    if "IND" in m:
        return InstrumentCategory.INDICES
    if "FOREX" in m or (len(su) == 6 and su.isalpha()):
        return InstrumentCategory.FOREX
    return InstrumentCategory.OTHER


def _sub_category_for(cat: InstrumentCategory, symbol: str) -> InstrumentSubCategory:
    su = symbol.upper()
    if cat == InstrumentCategory.CRYPTO:
        if su.startswith("BTC"):
            return InstrumentSubCategory.BTC
        if su.startswith("ETH"):
            return InstrumentSubCategory.ETH
        return InstrumentSubCategory.ALT
    if cat == InstrumentCategory.FOREX:
        majors = {"EURUSD", "GBPUSD", "USDJPY", "USDCHF", "USDCAD", "AUDUSD", "NZDUSD"}
        return InstrumentSubCategory.MAJOR if su in majors else InstrumentSubCategory.MINOR
    return InstrumentSubCategory.OTHER


def _records_to_candles(
    recs: list[Any],
    symbol: str,
    tf: str,
    provider: str,
    volume_type: str,
) -> list[NormalizedCandle]:
    bars: list[NormalizedCandle] = []
    for r in recs:
        p = r.payload if hasattr(r, "payload") else r
        raw_v = float(p.get("volume") or 0.0)
        is_exch = volume_type.startswith("EXCHANGE_")
        try:
            ts = r.event_timestamp_utc if hasattr(r, "event_timestamp_utc") else datetime.fromisoformat(str(p["timestamp_utc"]).replace("Z", "+00:00"))
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=UTC)
            bars.append(
                NormalizedCandle(
                    broker_symbol=symbol,
                    internal_symbol=symbol,
                    timeframe=tf,
                    timestamp_utc=ts.astimezone(UTC),
                    open=float(p["open"]),
                    high=float(p["high"]),
                    low=float(p["low"]),
                    close=float(p["close"]),
                    tick_volume=0 if is_exch else int(p.get("tick_volume") or raw_v),
                    real_volume=int(round(raw_v)) if is_exch else None,
                    data_source=provider,
                    validity_status=DataValidityStatus.VALID,
                )
            )
        except Exception:
            continue
    dedup = {b.timestamp_utc: b for b in bars}
    return [dedup[k] for k in sorted(dedup.keys())]


async def _retry_async(coro_factory: Any, attempts: int = 2, delay_sec: float = 0.6) -> Any:
    last_exc: Exception | None = None
    for idx in range(attempts):
        try:
            return await coro_factory()
        except Exception as exc:
            last_exc = exc
            if idx + 1 < attempts:
                await asyncio.sleep(delay_sec * (idx + 1))
    assert last_exc is not None
    raise last_exc


class MultiProviderM02Runner:
    """Runs real discovery -> data -> TA -> MTF -> patterns -> signals -> ranking for M02."""

    def __init__(self, scanner_engine: Any, store: M02PersistenceStore) -> None:
        self.scanner = scanner_engine
        self.store = store
        self.indicator_engine = IndicatorEngine()
        self._provider_cursors: dict[str, int] = {}
        self._net_sem = asyncio.Semaphore(2)

    def _get_mm(self) -> Any:
        di = getattr(self.scanner, "data_intelligence", None)
        return getattr(di, "multi_market", None) if di is not None else None

    def _persist_patterns_non_destructive(self, rows: list[PatternDetectionRecord]) -> None:
        if not rows:
            return
        sq = self.scanner.sqlite
        try:
            conn = sq._connect()
            try:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS mm_detected_patterns (
                        pattern_id TEXT PRIMARY KEY,
                        instrument TEXT NOT NULL,
                        market TEXT NOT NULL,
                        provider TEXT NOT NULL,
                        timeframe TEXT NOT NULL,
                        pattern_name TEXT NOT NULL,
                        pattern_category TEXT NOT NULL,
                        direction TEXT NOT NULL,
                        confirmation_status TEXT NOT NULL,
                        strength REAL NOT NULL,
                        stale_data INTEGER NOT NULL DEFAULT 0,
                        payload_json TEXT NOT NULL,
                        detected_at_utc TEXT NOT NULL
                    );
                    CREATE INDEX IF NOT EXISTS idx_mm_pat_sym ON mm_detected_patterns(instrument, timeframe);
                    """
                )
            finally:
                conn.close()
            with sq.transaction() as conn:
                conn.executemany(
                    """
                    INSERT INTO mm_detected_patterns (
                        pattern_id, instrument, market, provider, timeframe,
                        pattern_name, pattern_category, direction, confirmation_status,
                        strength, stale_data, payload_json, detected_at_utc
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(pattern_id) DO UPDATE SET
                        confirmation_status=excluded.confirmation_status,
                        strength=excluded.strength,
                        stale_data=excluded.stale_data,
                        payload_json=excluded.payload_json,
                        detected_at_utc=excluded.detected_at_utc;
                    """,
                    [
                        (
                            r.pattern_id,
                            r.instrument,
                            r.market,
                            r.provider,
                            r.timeframe,
                            r.pattern_name,
                            r.pattern_category,
                            r.direction,
                            r.confirmation_status,
                            r.strength,
                            1 if r.stale_data else 0,
                            json.dumps(r.model_dump(mode="json"), default=str),
                            r.detection_timestamp_utc,
                        )
                        for r in rows
                    ],
                )
        except Exception as exc:
            logger.debug("M02 non-destructive pattern persist warning: {}", exc)

    def _upsert_opportunities(self, opps: list[dict[str, Any]]) -> None:
        if not opps:
            return
        mm = self._get_mm()
        if mm is not None and hasattr(mm, "_persist_opportunities"):
            mm._persist_opportunities(opps)
            merged: dict[str, dict[str, Any]] = {
                str(o.get("opp_id")): o for o in (mm.ranked_opportunities or []) if o.get("opp_id")
            }
            for o in opps:
                merged[str(o.get("opp_id"))] = o
            mm.ranked_opportunities = sorted(
                merged.values(), key=lambda x: float(x.get("rank_score") or 0.0), reverse=True
            )
            return
        sq = self.scanner.sqlite
        now = datetime.now(UTC).isoformat()
        try:
            with sq.transaction() as conn:
                conn.executemany(
                    """
                    INSERT INTO mm_opportunities (
                        opp_id, market, symbol, provider_id, direction,
                        rank_score, execution_eligible, payload_json, updated_at_utc
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(opp_id) DO UPDATE SET
                        market=excluded.market,
                        symbol=excluded.symbol,
                        provider_id=excluded.provider_id,
                        direction=excluded.direction,
                        rank_score=excluded.rank_score,
                        execution_eligible=excluded.execution_eligible,
                        payload_json=excluded.payload_json,
                        updated_at_utc=excluded.updated_at_utc;
                    """,
                    [
                        (
                            str(o["opp_id"]),
                            str(o["market"]),
                            str(o["symbol"]),
                            str(o["provider"]),
                            str(o["direction"]),
                            float(o["rank_score"]),
                            1 if o.get("execution_eligible") else 0,
                            json.dumps(o, default=str),
                            now,
                        )
                        for o in opps
                    ],
                )
        except Exception as exc:
            logger.debug("M02 opportunity upsert warning: {}", exc)

    def _compute_all_indicators(
        self, bars: list[NormalizedCandle], volume_type: str
    ) -> tuple[str, dict[str, Any], str | None]:
        if len(bars) < 30:
            return (
                "INSUFFICIENT_DATA",
                {"bars_available": len(bars), "minimum_required": 30},
                f"Need >=30 closed candles for full indicators; got {len(bars)}.",
            )
        summary: dict[str, Any] = {}
        ok_cnt = 0
        for name, params in M02_INDICATORS:
            if name == "VWAP" and not volume_type.startswith("EXCHANGE_"):
                summary[name] = None
                continue
            try:
                res = self.indicator_engine.calculate(bars, name, params)
                if res.valid and res.latest_value is not None:
                    summary[name] = round(float(res.latest_value), 8)
                    ok_cnt += 1
                elif res.valid and res.series:
                    # Capture compact latest multi-series value
                    last_map = {}
                    for sk, sv in res.series.items():
                        vals = [x for x in sv if x is not None]
                        if vals:
                            last_map[sk] = round(float(vals[-1]), 8)
                    summary[name] = last_map or None
                    if last_map:
                        ok_cnt += 1
                else:
                    summary[name] = None
            except Exception:
                summary[name] = None

        # Real volume spike ratio (exchange volume only; never invent OTC FX volume)
        if volume_type.startswith("EXCHANGE_") and len(bars) >= 21:
            vols = [float(b.real_volume or 0.0) for b in bars]
            avg20 = sum(vols[-21:-1]) / 20.0
            summary["volume_type"] = volume_type
            summary["volume_last"] = vols[-1]
            summary["volume_avg20"] = round(avg20, 4)
            summary["volume_spike_ratio"] = round(vols[-1] / avg20, 3) if avg20 > 0 else None
        else:
            summary["volume_type"] = volume_type
            summary["volume_spike_ratio"] = None

        summary["indicators_computed_count"] = ok_cnt
        summary["candle_timestamp_utc"] = bars[-1].timestamp_utc.isoformat()
        summary["analysis_timestamp_utc"] = datetime.now(UTC).isoformat()
        if ok_cnt == 0:
            return "FAILED", summary, "No indicators produced valid numeric values."
        return "COMPLETED", summary, None

    async def _discover_pool(
        self,
        provider_id: str,
        client: httpx.AsyncClient,
    ) -> tuple[list[dict[str, Any]], str | None]:
        mm = self._get_mm()
        if provider_id == PROVIDER_SPOT:
            if mm is None:
                return [], "DataIntelligence MultiMarket engine unavailable."
            items = list(mm.instruments.get("CRYPTO_SPOT") or [])
            if not items:
                try:
                    items = await _retry_async(lambda: mm.binance_spot.discover_symbols(client), attempts=2)
                    if items:
                        mm.instruments["CRYPTO_SPOT"] = items
                        mm._persist_instruments(items)
                except Exception as exc:
                    return [], f"Binance Spot discovery failed: {type(exc).__name__}: {exc}"
            return items, None

        if provider_id == PROVIDER_FUTURES:
            if mm is None:
                return [], "DataIntelligence MultiMarket engine unavailable."
            items = list(mm.instruments.get("CRYPTO_FUTURES") or [])
            if not items:
                try:
                    items = await _retry_async(lambda: mm.binance_futures.discover_symbols(client), attempts=2)
                    if items:
                        mm.instruments["CRYPTO_FUTURES"] = items
                        mm._persist_instruments(items)
                except Exception as exc:
                    return [], f"Binance Futures discovery failed: {type(exc).__name__}: {exc}"
            return items, None

        if provider_id == PROVIDER_BIQUOTE:
            if mm is None:
                return [], "DataIntelligence MultiMarket engine unavailable."
            items = list(mm.instruments.get("FOREX_BIQUOTE") or [])
            if not items:
                try:
                    items = await _retry_async(lambda: mm.biquote.discover_symbols(client, quoted_within_days=7), attempts=2)
                    if items:
                        mm.instruments["FOREX_BIQUOTE"] = items
                        mm._persist_instruments(items)
                except Exception as exc:
                    return [], f"biquote discovery failed: {type(exc).__name__}: {exc}"
            return [r for r in items if r.get("market") in ("FOREX", "METALS", "INDICES")], None

        if provider_id == PROVIDER_MT5:
            md = getattr(self.scanner, "market_data", None)
            mt5 = getattr(md, "mt5", None) if md is not None else None
            if mt5 is None or mt5.health_check().get("status") != "connected":
                return [], "MT5 terminal disconnected (Crypto scanning unaffected)."
            all_mt5 = self.scanner.registry.all_symbols()
            if not all_mt5:
                try:
                    all_mt5 = await asyncio.to_thread(self.scanner.registry.sync, True)
                except Exception as exc:
                    return [], f"MT5 discovery failed: {type(exc).__name__}: {exc}"
            return [
                {
                    "original_symbol": s.broker_symbol,
                    "normalized_symbol": s.internal_symbol,
                    "market": s.category.value,
                    "provider": PROVIDER_MT5,
                }
                for s in all_mt5
            ], None

        return [], f"Unknown provider '{provider_id}'."

    def _select_batch(
        self,
        provider_id: str,
        pool: list[dict[str, Any]],
        max_count: int,
        symbols_override: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        if not pool:
            return []
        by_sym = {str(r.get("original_symbol") or "").upper(): r for r in pool if r.get("original_symbol")}
        if symbols_override:
            picked = []
            for s in symbols_override:
                su = s.strip().upper()
                if su in by_sym:
                    picked.append(by_sym[su])
                elif provider_id == PROVIDER_MT5:
                    # Allow broker suffix match like XAUUSD -> XAUUSD.a
                    for k, v in by_sym.items():
                        if k.startswith(su) or str(v.get("normalized_symbol") or "").upper() == su:
                            picked.append(v)
                            break
            return picked[: max_count] if max_count > 0 else picked

        if provider_id == PROVIDER_SPOT:
            pri = [s for s in _PRIORITY_CRYPTO_LIQUID if s in by_sym]
            rest = [str(r["original_symbol"]).upper() for r in pool if r.get("quote_asset") == "USDT" and str(r["original_symbol"]).upper() not in pri]
        elif provider_id == PROVIDER_FUTURES:
            pri = [s for s in _PRIORITY_CRYPTO_LIQUID if s in by_sym]
            rest = [str(r["original_symbol"]).upper() for r in pool if r.get("quote_asset") == "USDT" and r.get("contract_type") == "PERPETUAL" and str(r["original_symbol"]).upper() not in pri]
        elif provider_id == PROVIDER_BIQUOTE:
            pri = [s for s in _PRIORITY_FOREX if s in by_sym]
            rest = [str(r["original_symbol"]).upper() for r in pool if str(r["original_symbol"]).upper() not in pri]
        else:
            # MT5: prioritize Metals + major Forex, then rotate catalog
            pri = []
            for target in _PRIORITY_MT5:
                for k, v in by_sym.items():
                    if (k == target or str(v.get("normalized_symbol") or "").upper() == target) and k not in pri:
                        pri.append(k)
                        break
            rest = [k for k in by_sym.keys() if k not in pri]

        cur = self._provider_cursors.get(provider_id, 0)
        slots = max(0, max_count - len(pri))
        rot: list[str] = []
        if rest and slots > 0:
            start = cur % len(rest)
            doubled = rest + rest
            rot = doubled[start : start + slots]
            self._provider_cursors[provider_id] = (start + len(rot)) % len(rest)

        chosen: list[dict[str, Any]] = []
        seen: set[str] = set()
        for sym in pri + rot:
            if sym in by_sym and sym not in seen:
                chosen.append(by_sym[sym])
                seen.add(sym)
            if len(chosen) >= max_count:
                break
        return chosen

    async def run_providers_cycle(
        self,
        *,
        providers: list[str] | None = None,
        category_filter: str | None = None,
        timeframes: tuple[str, ...] = DEFAULT_ANALYSIS_TFS,
        max_per_provider: int = 10,
        symbols_override: list[str] | None = None,
    ) -> dict[str, Any]:
        """Run complete multi-provider discovery -> data -> TA -> MTF -> pattern -> signal -> rank."""
        tfs = tuple(tf.upper() for tf in timeframes if tf.upper() in ALL_SUPPORTED_TFS) or DEFAULT_ANALYSIS_TFS
        target_providers = list(providers or [])
        if not target_providers:
            cf = (category_filter or "").upper()
            if cf == "CRYPTO_SPOT":
                target_providers = [PROVIDER_SPOT]
            elif cf in ("CRYPTO_FUTURES", "CRYPTO_PERPETUAL"):
                target_providers = [PROVIDER_FUTURES]
            elif cf == "CRYPTO":
                target_providers = [PROVIDER_SPOT, PROVIDER_FUTURES]
            elif cf == "FOREX":
                target_providers = [PROVIDER_BIQUOTE, PROVIDER_MT5]
            elif cf == "METALS":
                target_providers = [PROVIDER_MT5]
            else:
                target_providers = [PROVIDER_SPOT, PROVIDER_FUTURES, PROVIDER_BIQUOTE, PROVIDER_MT5]

        # Run independent providers sequentially per rate-limit discipline; Crypto never depends on MT5
        cycles_out: list[dict[str, Any]] = []
        all_opps: list[dict[str, Any]] = []
        all_snaps: list[ScannerSnapshot] = []
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(10.0, connect=5.0),
            headers={"User-Agent": USER_AGENT},
            follow_redirects=True,
        ) as client:
            for prov in target_providers:
                cyc, snaps, opps = await self._run_single_provider(
                    provider_id=prov,
                    client=client,
                    timeframes=tfs,
                    max_count=max_per_provider,
                    symbols_override=symbols_override,
                    category_filter=category_filter,
                )
                cycles_out.append(cyc)
                all_snaps.extend(snaps)
                all_opps.extend(opps)

        if all_opps:
            all_opps.sort(key=lambda x: float(x.get("rank_score") or 0.0), reverse=True)
            self._upsert_opportunities(all_opps)

        return {
            "cycles": cycles_out,
            "snapshots_count": len(all_snaps),
            "opportunities_ranked": len(all_opps),
            "top_opportunities": all_opps[:10],
        }

    async def _run_single_provider(
        self,
        *,
        provider_id: str,
        client: httpx.AsyncClient,
        timeframes: tuple[str, ...],
        max_count: int,
        symbols_override: list[str] | None,
        category_filter: str | None,
    ) -> tuple[dict[str, Any], list[ScannerSnapshot], list[dict[str, Any]]]:
        mm = self._get_mm()
        se = getattr(self.scanner, "signal_engine", None)
        nm = getattr(self.scanner, "news_macro", None)

        scan_id = f"m02-{provider_id.split('_')[0][:4]}-{uuid.uuid4().hex[:8]}"
        t0 = time.perf_counter()
        started_utc = datetime.now(UTC).isoformat()
        mkt_cat = (
            "CRYPTO_SPOT"
            if provider_id == PROVIDER_SPOT
            else "CRYPTO_FUTURES"
            if provider_id == PROVIDER_FUTURES
            else "FOREX"
            if provider_id == PROVIDER_BIQUOTE
            else "MT5_BROKER"
        )
        vol_type = (
            "EXCHANGE_BASE"
            if provider_id == PROVIDER_SPOT
            else "EXCHANGE_FUTURES_CONTRACTS"
            if provider_id == PROVIDER_FUTURES
            else "TICK_VOLUME"
        )
        fx_closed = detect_fx_session()["market_closed_weekend"]
        failure_reasons: dict[str, int] = {}

        def _fail(reason: str) -> None:
            k = str(reason)[:160]
            failure_reasons[k] = failure_reasons.get(k, 0) + 1

        pool, disc_err = await self._discover_pool(provider_id, client)
        if disc_err or not pool:
            if disc_err:
                _fail(disc_err)
            cyc = {
                "scan_id": scan_id,
                "provider_id": provider_id,
                "market_category": mkt_cat,
                "started_at_utc": started_utc,
                "completed_at_utc": datetime.now(UTC).isoformat(),
                "duration_ms": round((time.perf_counter() - t0) * 1000, 1),
                "discovered_count": 0,
                "selected_count": 0,
                "scanned_count": 0,
                "tick_ok_count": 0,
                "tick_failed_count": 0,
                "historical_ok_count": 0,
                "ta_analyzed_count": 0,
                "mtf_analyzed_count": 0,
                "patterns_detected_count": 0,
                "signals_generated_count": 0,
                "signals_rejected_count": 0,
                "ranked_opportunities_count": 0,
                "stale_count": 0,
                "market_closed_count": 0,
                "timeframes": list(timeframes),
                "failure_reasons": failure_reasons,
                "error": disc_err or f"No instruments discovered for {provider_id}.",
            }
            self.store.record_cycle(cyc)
            return cyc, [], []

        if provider_id == PROVIDER_MT5 and category_filter and category_filter.upper() in ("METALS", "FOREX"):
            cf = category_filter.upper()
            pool_filtered = [r for r in pool if str(r.get("market") or "").upper() == cf]
            if pool_filtered:
                pool = pool_filtered

        selected = self._select_batch(provider_id, pool, max_count, symbols_override=symbols_override)
        snaps: list[ScannerSnapshot] = []
        db_records: list[dict[str, Any]] = []
        opps: list[dict[str, Any]] = []
        patterns_all: list[PatternDetectionRecord] = []

        tick_ok = 0
        tick_fail = 0
        hist_ok = 0
        ta_ok = 0
        mtf_ok = 0
        sig_gen = 0
        sig_rej = 0
        stale_cnt = 0
        closed_cnt = 0
        scanned_cnt = 0

        for item in selected:
            sym = str(item["original_symbol"])
            mkt = str(item.get("market") or mkt_cat).upper()
            if provider_id == PROVIDER_SPOT:
                mkt = "CRYPTO_SPOT"
            elif provider_id == PROVIDER_FUTURES:
                mkt = "CRYPTO_FUTURES"
            cat = _category_for(mkt, sym)
            sub_cat = _sub_category_for(cat, sym)
            scanned_cnt += 1
            now = datetime.now(UTC)
            sym_is_closed = fx_closed and cat in (InstrumentCategory.FOREX, InstrumentCategory.METALS, InstrumentCategory.INDICES)

            bid: float | None = None
            ask: float | None = None
            mid: float | None = None
            spread: float | None = None
            last_tick_dt: datetime | None = None
            freshness: float | None = None
            data_state = "PROVIDER_DISCONNECTED"
            status = ScannerStatus.DATA_UNAVAILABLE
            rej_reasons: list[str] = []

            # 1) Live tick retrieval (strictly provider-scoped)
            try:
                async with self._net_sem:
                    if provider_id == PROVIDER_SPOT and mm is not None:
                        q = await _retry_async(lambda: mm.binance_spot.fetch_quote(client, sym), attempts=2)
                        pl = q.payload
                        bid = float(pl.get("bid") or 0.0) or None
                        ask = float(pl.get("ask") or 0.0) or None
                        spread = round(ask - bid, 8) if (bid and ask) else None
                        mid = ((bid + ask) / 2.0) if (bid and ask) else None
                        last_tick_dt = q.event_timestamp_utc
                        # Prefer WS event age when streaming healthy
                        ws_it = (mm._ws_prices or {}).get(sym.upper())
                        if ws_it and ws_it.get("event_time_ms"):
                            ws_dt = datetime.fromtimestamp(int(ws_it["event_time_ms"]) / 1000.0, tz=UTC)
                            if ws_dt > last_tick_dt:
                                last_tick_dt = ws_dt
                        freshness = round(max(0.0, (now - last_tick_dt).total_seconds()), 2)
                    elif provider_id == PROVIDER_FUTURES and mm is not None:
                        q = await _retry_async(lambda: mm.binance_futures.fetch_quote(client, sym), attempts=2)
                        pl = q.payload
                        bid = float(pl.get("bid") or 0.0) or None
                        ask = float(pl.get("ask") or 0.0) or None
                        spread = round(ask - bid, 8) if (bid and ask) else None
                        mid = ((bid + ask) / 2.0) if (bid and ask) else None
                        last_tick_dt = q.event_timestamp_utc
                        freshness = round(max(0.0, (now - last_tick_dt).total_seconds()), 2)
                    elif provider_id == PROVIDER_BIQUOTE and mm is not None:
                        q = await _retry_async(lambda: mm.biquote.fetch_quote(client, sym), attempts=2)
                        pl = q.payload
                        bid = float(pl.get("bid") or 0.0) or None
                        ask = float(pl.get("ask") or 0.0) or None
                        mid = float(pl.get("mid") or 0.0) or (((bid + ask) / 2.0) if (bid and ask) else None)
                        spread = round(ask - bid, 8) if (bid and ask) else None
                        last_tick_dt = q.event_timestamp_utc
                        freshness = round(float(pl.get("freshness_seconds") if pl.get("freshness_seconds") is not None else max(0.0, (now - last_tick_dt).total_seconds())), 2)
                    elif provider_id == PROVIDER_MT5:
                        tk = self.scanner.market_data.ticks.get_latest_tick(sym, auto_select=True)
                        if tk is not None:
                            bid = float(tk.bid or 0.0) or None
                            ask = float(tk.ask or 0.0) or None
                            mid = float(tk.mid_price or 0.0) or (((bid + ask) / 2.0) if (bid and ask) else None)
                            spread = float(tk.spread) if tk.spread is not None else (round(ask - bid, 8) if (bid and ask) else None)
                            last_tick_dt = tk.broker_timestamp_utc
                            freshness = round(max(0.0, (now - last_tick_dt).total_seconds()), 2) if last_tick_dt else None
                if bid or mid:
                    tick_ok += 1
                    stale_limit = CRYPTO_STALE_SEC if cat == InstrumentCategory.CRYPTO else FX_STALE_SEC
                    if sym_is_closed:
                        data_state = "MARKET_CLOSED"
                        status = ScannerStatus.MARKET_CLOSED
                        closed_cnt += 1
                        rej_reasons.append("Market closed (weekend); historical analysis only, not a live execution quote.")
                    elif freshness is not None and freshness > stale_limit:
                        data_state = "STALE"
                        status = ScannerStatus.STALE
                        stale_cnt += 1
                        rej_reasons.append(f"Stale quote: age {freshness}s > {stale_limit}s.")
                    else:
                        data_state = "LIVE"
                        status = ScannerStatus.ACTIVE
                else:
                    tick_fail += 1
                    data_state = "MARKET_CLOSED" if sym_is_closed else "PROVIDER_DISCONNECTED"
                    status = ScannerStatus.MARKET_CLOSED if sym_is_closed else ScannerStatus.DATA_UNAVAILABLE
                    if sym_is_closed:
                        closed_cnt += 1
                    _fail(f"{provider_id}:EMPTY_TICK")
                    rej_reasons.append(f"No live tick returned from {provider_id}.")
            except Exception as exc:
                tick_fail += 1
                data_state = "MARKET_CLOSED" if sym_is_closed else "PROVIDER_DISCONNECTED"
                status = ScannerStatus.MARKET_CLOSED if sym_is_closed else ScannerStatus.DATA_UNAVAILABLE
                if sym_is_closed:
                    closed_cnt += 1
                _fail(f"{provider_id}:TICK_{type(exc).__name__}")
                rej_reasons.append(f"Tick fetch error ({provider_id}): {type(exc).__name__}: {str(exc)[:100]}")

            # 2) Historical OHLCV retrieval across requested timeframes (continues even when FX/Metals closed!)
            bars_by_tf: dict[str, list[NormalizedCandle]] = {}
            mtf_tf_results: dict[str, dict[str, Any]] = {}
            for tf in timeframes:
                try:
                    bars: list[NormalizedCandle] = []
                    async with self._net_sem:
                        if provider_id == PROVIDER_SPOT and mm is not None:
                            recs = await _retry_async(
                                lambda _tf=tf: mm.binance_spot.fetch_candles(
                                    client, sym, timeframe=TF_TO_BINANCE.get(_tf, "1h"), limit=150, raise_on_error=True
                                ),
                                attempts=2,
                            )
                            bars = _records_to_candles(recs, sym, tf, provider_id, vol_type)
                        elif provider_id == PROVIDER_FUTURES and mm is not None:
                            recs = await _retry_async(
                                lambda _tf=tf: mm.binance_futures.fetch_candles(
                                    client, sym, timeframe=TF_TO_BINANCE.get(_tf, "1h"), limit=150, raise_on_error=True
                                ),
                                attempts=2,
                            )
                            bars = _records_to_candles(recs, sym, tf, provider_id, vol_type)
                        elif provider_id == PROVIDER_BIQUOTE and mm is not None:
                            recs = await _retry_async(
                                lambda _tf=tf: mm.biquote.fetch_candles(
                                    client, sym, timeframe=_tf, limit=150, raise_on_error=True
                                ),
                                attempts=2,
                            )
                            bars = _records_to_candles(recs, sym, tf, provider_id, vol_type)
                        elif provider_id == PROVIDER_MT5:
                            res = await asyncio.to_thread(self.scanner.market_data.fetch_candles, sym, tf, 150)
                            bars = list(res.get("valid_candles") or [])
                    if bars:
                        bars_by_tf[tf] = bars
                        mtf_bars = [
                            {
                                "open": b.open,
                                "high": b.high,
                                "low": b.low,
                                "close": b.close,
                                "volume": float(b.real_volume if (vol_type.startswith("EXCHANGE_") and b.real_volume is not None) else b.tick_volume),
                            }
                            for b in bars
                        ]
                        mtf_tf_results[tf] = analyze_ohlcv_bars(mtf_bars, timeframe=tf, volume_type=vol_type)
                    if provider_id in (PROVIDER_SPOT, PROVIDER_FUTURES):
                        await asyncio.sleep(0.05)
                except Exception as exc:
                    _fail(f"{provider_id}:CANDLE_{tf}_{type(exc).__name__}")

            primary_tf = "H1" if "H1" in bars_by_tf else (next(iter(bars_by_tf.keys()), "H1"))
            primary_bars = bars_by_tf.get(primary_tf) or []
            total_candle_count = sum(len(v) for v in bars_by_tf.values())
            latest_candle_dt = primary_bars[-1].timestamp_utc if primary_bars else None
            if primary_bars:
                hist_ok += 1
                if data_state == "PROVIDER_DISCONNECTED" and sym_is_closed:
                    data_state = "MARKET_CLOSED"
                elif data_state == "PROVIDER_DISCONNECTED":
                    data_state = "HISTORICAL"
            else:
                if data_state != "MARKET_CLOSED":
                    data_state = "INSUFFICIENT_DATA"
                rej_reasons.append(f"No historical candles available from {provider_id}.")

            # 3) Technical indicators (existing IndicatorEngine, offloaded from event loop)
            ind_status, ind_summary, ind_err = await asyncio.to_thread(
                self._compute_all_indicators, primary_bars, vol_type
            )
            if ind_status == "COMPLETED":
                ta_ok += 1

            # 4) Multi-timeframe analysis & regime (never forces direction if inconclusive)
            avail_mtf = [v for v in mtf_tf_results.values() if v.get("available")]
            bulls = sum(1 for v in avail_mtf if v.get("direction") == "BULLISH")
            bears = sum(1 for v in avail_mtf if v.get("direction") == "BEARISH")
            neutrals = sum(1 for v in avail_mtf if v.get("direction") == "NEUTRAL")
            mtf_conflicting = bool(bulls > 0 and bears > 0)
            if not avail_mtf:
                mtf_agreement = "INSUFFICIENT_DATA"
                decision = "INSUFFICIENT_DATA"
                explanation = f"No analyzable timeframes from {provider_id} for {sym}."
            else:
                mtf_ok += 1
                if bulls >= max(2, len(avail_mtf) - 1) and bears == 0:
                    mtf_agreement = "BULLISH_ALIGNED"
                    decision = "BUY"
                    explanation = f"{bulls}/{len(avail_mtf)} timeframes bullish ({provider_id})."
                elif bears >= max(2, len(avail_mtf) - 1) and bulls == 0:
                    mtf_agreement = "BEARISH_ALIGNED"
                    decision = "SELL"
                    explanation = f"{bears}/{len(avail_mtf)} timeframes bearish ({provider_id})."
                else:
                    mtf_agreement = "CONFLICTING_OR_NEUTRAL"
                    decision = "WAIT"
                    explanation = f"Timeframes inconclusive ({bulls} bull, {bears} bear, {neutrals} neutral)."
            primary_mtf = mtf_tf_results.get(primary_tf) or {}
            regime = str(primary_mtf.get("regime") or "UNCERTAIN")

            # 5) Pattern recognition (existing ChartFormationEngine + CandlestickPatternEngine + SMC, offloaded)
            sym_pats: list[PatternDetectionRecord] = []
            stale_flag = data_state in ("STALE", "MARKET_CLOSED", "HISTORICAL")
            for tf, bars in bars_by_tf.items():
                if len(bars) >= 20:
                    found_tf = await asyncio.to_thread(
                        detect_patterns_for_candles,
                        bars,
                        instrument=sym,
                        market=mkt,
                        provider=provider_id,
                        timeframe=tf,
                        volume_type=vol_type,
                        stale_data=stale_flag,
                    )
                    sym_pats.extend(found_tf)
            if sym_pats:
                patterns_all.extend(sym_pats)

            # 6) Strategy evaluation & Signal lifecycle (XAUUSD H1 strictly scoped!)
            is_xau_h1 = (
                provider_id == PROVIDER_MT5
                and sym.upper().startswith("XAUUSD")
                and "H1" in bars_by_tf
            )
            strategy_id = (
                "VOL_EXPANSION_BREAKOUT" if is_xau_h1 else "MULTI_TIMEFRAME_CONFLUENCE_ANALYTICAL"
            )
            entry_ref = primary_bars[-1].close if primary_bars else mid
            atr_ref = ind_summary.get("ATR")
            sl_ref = tp_ref = rr_ref = None
            if decision in ("BUY", "SELL") and entry_ref and isinstance(atr_ref, (int, float)) and atr_ref > 0:
                if decision == "BUY":
                    sl_ref = round(entry_ref - 1.5 * atr_ref, 6)
                    tp_ref = round(entry_ref + 2.5 * atr_ref, 6)
                else:
                    sl_ref = round(entry_ref + 1.5 * atr_ref, 6)
                    tp_ref = round(entry_ref - 2.5 * atr_ref, 6)
                rr_ref = round(abs(tp_ref - entry_ref) / max(abs(entry_ref - sl_ref), 1e-9), 2)

            if decision == "WAIT":
                rej_reasons.append(explanation)
            if not is_xau_h1:
                rej_reasons.append("Research-only analytical strategy (VOL_EXPANSION_BREAKOUT restricted to XAUUSD H1).")
            if provider_id != PROVIDER_MT5:
                rej_reasons.append(f"Provider '{provider_id}' is DATA_ONLY (no authorized live auto-execution).")
            rej_reasons.append("Calibrated probability unavailable (INSUFFICIENT_DATA); M18 gate blocks auto-execution.")

            if nm is not None and cat in (InstrumentCategory.FOREX, InstrumentCategory.METALS):
                try:
                    for fl in nm.calendar.compute_lockout_flags(symbol=sym, now_utc=now):
                        if fl.active:
                            rej_reasons.append(f"M10 news lockout: {fl.event_name}")
                except Exception:
                    pass

            # Transparent 0-100 ranking score (not calibrated probability!)
            score = 0.0
            score += (len(avail_mtf) / max(len(timeframes), 1)) * 25.0
            if mtf_agreement in ("BULLISH_ALIGNED", "BEARISH_ALIGNED"):
                score += 30.0
            adx_val = ind_summary.get("ADX")
            if isinstance(adx_val, (int, float)):
                score += min(20.0, adx_val * 0.6)
            if any(p.confirmation_status == "CONFIRMED" for p in sym_pats):
                score += 10.0
            vsr = ind_summary.get("volume_spike_ratio")
            if isinstance(vsr, (int, float)) and vsr >= 1.3:
                score += 10.0
            if rr_ref and rr_ref >= 1.5:
                score += 5.0
            if data_state == "MARKET_CLOSED":
                score *= 0.85
            score = round(max(0.0, min(100.0, score)), 2)

            sig_id = None
            sig_lifecycle = None
            if se is not None and primary_bars:
                try:
                    sig, created = se.record_m02_signal(
                        instrument=sym,
                        market=mkt,
                        provider=provider_id,
                        timeframe=primary_tf,
                        strategy=strategy_id,
                        candle_timestamp_utc=latest_candle_dt.isoformat() if latest_candle_dt else now.isoformat(),
                        direction=decision,
                        raw_score=score,
                        market_regime=regime,
                        mtf_agreement=mtf_agreement,
                        indicator_confirmation=ind_summary,
                        detected_patterns=[f"{p.pattern_name} ({p.timeframe}, {p.confirmation_status})" for p in sym_pats[:10]],
                        entry_ref=entry_ref,
                        sl_ref=sl_ref,
                        tp_ref=tp_ref,
                        risk_reward=rr_ref,
                        explanation=explanation,
                        rejection_reasons=rej_reasons,
                        overlay_lines=[ln for p in sym_pats[:4] for ln in p.overlay_lines][:16],
                    )
                    sig_id = sig.signal_id
                    sig_lifecycle = sig.lifecycle_state.value
                    if created:
                        sig_gen += 1
                    if sig.lifecycle_state.value == "REJECTED" or decision == "WAIT":
                        sig_rej += 1
                except Exception as exc:
                    logger.debug("M02 signal record warning for {} {}: {}", provider_id, sym, exc)

            # Build normalized ScannerSnapshot (strictly separate Spot vs Futures!)
            snap = ScannerSnapshot(
                broker_symbol=sym,
                internal_symbol=str(item.get("normalized_symbol") or sym),
                category=cat,
                sub_category=sub_cat,
                bid=bid,
                ask=ask,
                mid_price=mid,
                spread=spread,
                spread_points=round(spread / 0.0001, 2) if (spread is not None and cat == InstrumentCategory.FOREX) else spread,
                spread_condition="CLOSED" if data_state == "MARKET_CLOSED" else ("STALE" if data_state == "STALE" else ("NORMAL" if spread is not None else "UNKNOWN")),
                price_movement_pct=0.0,
                volatility_pct=round(float(ind_summary["NATR"]), 4) if isinstance(ind_summary.get("NATR"), (int, float)) else 0.0,
                tick_updates_count=1 if (bid or mid) else 0,
                last_tick_utc=last_tick_dt,
                local_receipt_utc=now,
                freshness_seconds=freshness,
                market_session="WEEKEND_CLOSED" if sym_is_closed else "OPEN_24_7" if cat == InstrumentCategory.CRYPTO else "ACTIVE",
                broker_trade_allowed=(provider_id == PROVIDER_MT5 and not sym_is_closed),
                data_quality_status=DataValidityStatus.VALID if data_state == "LIVE" else (DataValidityStatus.STALE if data_state in ("STALE", "MARKET_CLOSED") else DataValidityStatus.UNAVAILABLE),
                latest_candle_utc=latest_candle_dt,
                available_timeframes=len(bars_by_tf),
                scanner_status=status,
                is_tradable=False,  # DATA_ONLY external / closed FX / uncalibrated stay non-executable
                rejection_reasons=rej_reasons,
                ranking_score=score,
                pinned=(sym in self.scanner.watchlists.all_pinned_symbols()),
                provider=provider_id,
                market=mkt,
                data_state=data_state,
                volume_type=vol_type,
                candle_count=total_candle_count,
                timeframes_analyzed=sorted(bars_by_tf.keys()),
                indicator_status=ind_status,
                indicators_summary=ind_summary,
                mtf_agreement=mtf_agreement,
                mtf_conflicting=mtf_conflicting,
                market_regime=regime,
                patterns_count=len(sym_pats),
                pattern_names=[p.pattern_name for p in sym_pats[:8]],
                signal_id=sig_id,
                signal_direction=decision,
                signal_lifecycle=sig_lifecycle,
                signal_rejection_reasons=rej_reasons,
                execution_eligible=False,
                last_analysis_utc=datetime.now(UTC).isoformat(),
                analysis_error=ind_err,
            )
            snaps.append(snap)
            self.scanner._register_multi_snapshot(snap)

            db_records.append(
                {
                    "provider_id": provider_id,
                    "symbol": sym,
                    "market": mkt,
                    "category": cat.value,
                    "data_state": data_state,
                    "scanner_status": status.value,
                    "bid": bid,
                    "ask": ask,
                    "mid_price": mid,
                    "spread": spread,
                    "volume_type": vol_type,
                    "last_tick_utc": last_tick_dt.isoformat() if last_tick_dt else None,
                    "freshness_seconds": freshness,
                    "candle_count": total_candle_count,
                    "latest_candle_utc": latest_candle_dt.isoformat() if latest_candle_dt else None,
                    "timeframes_analyzed": sorted(bars_by_tf.keys()),
                    "indicator_status": ind_status,
                    "indicators_summary": ind_summary,
                    "mtf_agreement": mtf_agreement,
                    "mtf_conflicting": mtf_conflicting,
                    "market_regime": regime,
                    "patterns_count": len(sym_pats),
                    "patterns": [
                        {
                            "pattern_id": p.pattern_id,
                            "timeframe": p.timeframe,
                            "pattern_name": p.pattern_name,
                            "pattern_category": p.pattern_category,
                            "direction": p.direction,
                            "confirmation_status": p.confirmation_status,
                            "strength": p.strength,
                            "start_candle_utc": p.start_candle_utc,
                            "end_candle_utc": p.end_candle_utc,
                        }
                        for p in sym_pats[:25]
                    ],
                    "signal_id": sig_id,
                    "signal_direction": decision,
                    "signal_lifecycle": sig_lifecycle,
                    "rejection_reasons": rej_reasons,
                    "ranking_score": score,
                    "execution_eligible": False,
                    "analysis_error": ind_err,
                    "analyzed_at_utc": snap.last_analysis_utc,
                    "snapshot": snap.model_dump(mode="json"),
                }
            )

            opps.append(
                {
                    "opp_id": f"m02-{provider_id}-{sym.lower()}",
                    "symbol": sym,
                    "market": mkt,
                    "provider": provider_id,
                    "direction": decision,
                    "regime": regime,
                    "mtf_alignment": mtf_agreement,
                    "strategy": strategy_id,
                    "timeframe": f"{primary_tf} (MTF {','.join(sorted(bars_by_tf.keys()))})",
                    "rank_score": score,
                    "entry_ref": entry_ref,
                    "sl_ref": sl_ref,
                    "tp_ref": tp_ref,
                    "rr_ref": rr_ref,
                    "reference_levels_type": "NON_EXECUTABLE_ANALYTICAL_REFERENCE",
                    "calibrated_probability": None,
                    "calibration_status": "UNAVAILABLE",
                    "expected_net_value": None,
                    "explanation": explanation,
                    "rejection_reasons": rej_reasons,
                    "execution_eligible": False,
                    "data_state": data_state,
                    "patterns_count": len(sym_pats),
                    "analyzed_at_utc": snap.last_analysis_utc,
                }
            )

        # Persist patterns non-destructively, symbol analyses, and full cycle record
        self._persist_patterns_non_destructive(patterns_all)
        self.store.upsert_symbol_analyses(db_records)
        if opps and mm is not None and hasattr(mm, "snapshots"):
            # Mirror fresh Crypto/FX snapshots into mm.snapshots strictly per provider group
            grp_key = (
                "CRYPTO_SPOT"
                if provider_id == PROVIDER_SPOT
                else "CRYPTO_FUTURES"
                if provider_id == PROVIDER_FUTURES
                else "FOREX_BIQUOTE"
                if provider_id == PROVIDER_BIQUOTE
                else None
            )
            if grp_key and grp_key in mm.group_states:
                gst = mm.group_states[grp_key]
                gst.scan_id = scan_id
                gst.total_available = len(pool)
                gst.total_scanned = scanned_cnt
                gst.succeeded = tick_ok
                gst.failed = tick_fail
                gst.stale = stale_cnt
                gst.skipped = max(0, len(pool) - scanned_cnt)
                gst.last_scan_start_utc = started_utc
                gst.last_scan_end_utc = datetime.now(UTC).isoformat()
                gst.duration_ms = round((time.perf_counter() - t0) * 1000, 1)
                gst.opportunity_count = sum(1 for o in opps if o["direction"] in ("BUY", "SELL"))
                gst.last_error = next(iter(failure_reasons.keys()), None) if tick_fail == scanned_cnt and scanned_cnt > 0 else None

        cyc = {
            "scan_id": scan_id,
            "provider_id": provider_id,
            "market_category": mkt_cat,
            "started_at_utc": started_utc,
            "completed_at_utc": datetime.now(UTC).isoformat(),
            "duration_ms": round((time.perf_counter() - t0) * 1000, 1),
            "discovered_count": len(pool),
            "selected_count": len(selected),
            "scanned_count": scanned_cnt,
            "tick_ok_count": tick_ok,
            "tick_failed_count": tick_fail,
            "historical_ok_count": hist_ok,
            "ta_analyzed_count": ta_ok,
            "mtf_analyzed_count": mtf_ok,
            "patterns_detected_count": len(patterns_all),
            "signals_generated_count": sig_gen,
            "signals_rejected_count": sig_rej,
            "ranked_opportunities_count": len(opps),
            "stale_count": stale_cnt,
            "market_closed_count": closed_cnt,
            "timeframes": list(timeframes),
            "failure_reasons": failure_reasons,
            "error": "; ".join(list(failure_reasons.keys())[:2]) if (tick_ok == 0 and hist_ok == 0 and failure_reasons) else None,
        }
        self.store.record_cycle(cyc)
        return cyc, snaps, opps
