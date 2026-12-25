"""Cycle 11: Multi-Pair Forex Autonomous Discovery, MTF Data Validation & Readiness Scanner."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field

from app.market_data.normalizer import normalize_internal_symbol

DEFAULT_FOREX_WATCHLIST: tuple[str, ...] = (
    "EURUSD",
    "GBPUSD",
    "USDJPY",
    "USDCHF",
    "USDCAD",
    "AUDUSD",
    "NZDUSD",
    "EURGBP",
    "EURJPY",
    "GBPJPY",
    "AUDJPY",
    "EURCHF",
    "GBPCHF",
    "EURAUD",
    "GBPAUD",
)

ALL_TIMEFRAMES: tuple[str, ...] = ("M1", "M5", "M15", "M30", "H1", "H4", "D1")


class ForexPairStatus(BaseModel):
    internal_symbol: str
    broker_symbol: str | None = None
    available: bool = False
    tradable: bool = False
    bid: float | None = None
    ask: float | None = None
    spread_points: float | None = None
    tick_age_seconds: float | None = None
    market_open: bool = False
    contract_size: float | None = None
    tick_size: float | None = None
    tick_value: float | None = None
    timeframe_bars: dict[str, int] = Field(default_factory=dict)
    signal_decision: str = "WAIT"
    blocking_reasons: list[str] = Field(default_factory=list)


class MultiPairForexScanner:
    """Discovers broker-supported Forex pairs (handling suffixes), validates MTF data, never forces trades."""

    def __init__(self, watchlist: list[str] | None = None) -> None:
        self.watchlist: list[str] = list(watchlist or DEFAULT_FOREX_WATCHLIST)

    def set_watchlist(self, symbols: list[str]) -> list[str]:
        cleaned = []
        for s in symbols:
            norm = normalize_internal_symbol(s)
            if norm and norm not in cleaned:
                cleaned.append(norm)
        self.watchlist = cleaned
        return self.watchlist

    def resolve_broker_symbols(self, broker_symbols: list[str]) -> dict[str, str]:
        """Map canonical Forex pair names (e.g. EURUSD) to broker symbols (e.g. EURUSD.m, EURUSDpro)."""
        mapping: dict[str, str] = {}
        exact = {s.upper(): s for s in broker_symbols}
        norm_map: dict[str, str] = {}
        for bs in broker_symbols:
            norm = normalize_internal_symbol(bs)
            if norm not in norm_map:
                norm_map[norm] = bs
        for target in self.watchlist:
            tu = target.upper()
            if tu in exact:
                mapping[tu] = exact[tu]
            elif tu in norm_map:
                mapping[tu] = norm_map[tu]
        return mapping

    def scan_live_pairs(
        self,
        mt5_svc: Any,
        *,
        max_tick_age_seconds: float = 5.0,
        max_spread_points: float = 35.0,
        min_bars_per_tf: int = 50,
    ) -> dict[str, Any]:
        """Scan configured Forex pairs against live MT5 broker specs & M1-D1 completeness."""
        if mt5_svc is None or not getattr(mt5_svc, "is_connected", False):
            return {
                "mt5_connected": False,
                "watchlist_count": len(self.watchlist),
                "supported_count": 0,
                "market_open_count": 0,
                "pairs": [],
                "blocking_reason": "MT5_DISCONNECTED",
            }

        raw_syms = mt5_svc.symbols_get() if hasattr(mt5_svc, "symbols_get") else []
        broker_names = [getattr(s, "name", str(s)) for s in raw_syms] if raw_syms else list(self.watchlist)
        resolved = self.resolve_broker_symbols(broker_names)

        now = datetime.now(UTC)
        tf_consts = {}
        if hasattr(mt5_svc, "get_timeframe_constant"):
            for tf in ALL_TIMEFRAMES:
                c = mt5_svc.get_timeframe_constant(f"TIMEFRAME_{tf}")
                if c is not None:
                    tf_consts[tf] = c

        pair_results: list[dict[str, Any]] = []
        supported_cnt = 0
        open_cnt = 0

        for canon in self.watchlist:
            bsym = resolved.get(canon)
            if not bsym:
                pair_results.append(
                    ForexPairStatus(
                        internal_symbol=canon,
                        available=False,
                        tradable=False,
                        blocking_reasons=[f"{canon} not offered by broker"],
                    ).model_dump()
                )
                continue

            si = mt5_svc.symbol_info(bsym) if hasattr(mt5_svc, "symbol_info") else None
            tk = mt5_svc.symbol_info_tick(bsym) if hasattr(mt5_svc, "symbol_info_tick") else None
            blockers: list[str] = []

            trade_mode = getattr(si, "trade_mode", None) if si else None
            spread_pts = float(getattr(si, "spread", 0.0) or 0.0) if si else None
            cs = float(getattr(si, "trade_contract_size", 0.0) or 0.0) if si else None
            ts = float(getattr(si, "trade_tick_size", 0.0) or 0.0) if si else None
            tv = float(
                (getattr(si, "trade_tick_value_loss", 0.0) or getattr(si, "trade_tick_value", 0.0) or 0.0)
                if si
                else 0.0
            )
            tradable = si is not None and trade_mode == 4 and bool(cs and cs > 0 and ts and ts > 0 and tv and tv > 0)
            if si is None:
                blockers.append("symbol_info unavailable")
            elif trade_mode != 4:
                blockers.append(f"trade_mode={trade_mode} != 4")
            elif not (cs and cs > 0 and ts and ts > 0 and tv and tv > 0):
                blockers.append("invalid contract/tick specs")

            bid = ask = tick_age_s = None
            is_open = False
            if tk is not None:
                bid = float(getattr(tk, "bid", 0.0) or 0.0)
                ask = float(getattr(tk, "ask", 0.0) or 0.0)
                t_ts = getattr(tk, "time", None)
                if t_ts:
                    tick_age_s = round((now - datetime.fromtimestamp(float(t_ts), tz=UTC)).total_seconds(), 1)
                    is_open = tick_age_s <= max_tick_age_seconds
            if not is_open:
                blockers.append(f"stale/closed tick (age={tick_age_s}s)")
            if spread_pts is not None and spread_pts > max_spread_points:
                blockers.append(f"spread {spread_pts} > {max_spread_points} pts")

            tf_bars: dict[str, int] = {}
            if hasattr(mt5_svc, "copy_rates_from_pos"):
                for tf, tc in tf_consts.items():
                    rates = mt5_svc.copy_rates_from_pos(bsym, tc, 0, min_bars_per_tf)
                    cnt = len(rates) if rates is not None else 0
                    tf_bars[tf] = cnt
                    if cnt < min_bars_per_tf:
                        blockers.append(f"{tf} bars={cnt}<{min_bars_per_tf}")

            if tradable:
                supported_cnt += 1
            if is_open:
                open_cnt += 1

            pair_results.append(
                ForexPairStatus(
                    internal_symbol=canon,
                    broker_symbol=bsym,
                    available=si is not None,
                    tradable=tradable,
                    bid=bid,
                    ask=ask,
                    spread_points=spread_pts,
                    tick_age_seconds=tick_age_s,
                    market_open=is_open,
                    contract_size=cs,
                    tick_size=ts,
                    tick_value=tv,
                    timeframe_bars=tf_bars,
                    signal_decision="WAIT",
                    blocking_reasons=blockers,
                ).model_dump()
            )

        return {
            "mt5_connected": True,
            "watchlist_count": len(self.watchlist),
            "supported_count": supported_cnt,
            "market_open_count": open_cnt,
            "scanned_at_utc": now.isoformat(),
            "pairs": pair_results,
        }
