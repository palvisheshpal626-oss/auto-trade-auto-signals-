"""Instant Ready-Opportunity Search Engine (max_foreground_wait_seconds=120).

Strict invariants:
- Qualification BEFORE ranking: never displays rejected/unvalidated symbols as the best actionable trade.
- Never fabricates 5 opportunities when fewer genuinely qualify.
- Never resets the 120s countdown for the same unchanged candidate.
- Never switches away from a manually pinned chart or confirmed active position.
- Never forces a trade when the 120s countdown expires (`execution_allowed=False`).
"""
from __future__ import annotations

from dataclasses import dataclass, field
import threading
import time
from typing import Any

from app.core.universal_intelligence_engine import (
    SAFETY_LOCK,
    discover_eligible_universe,
    resolve_single_authoritative_signal,
)

MAX_FOREGROUND_WAIT_SECONDS = 120
SEARCH_ENGINE_VERSION = "instant-search-v1.0.0"

DEFAULT_SEARCH_UNIVERSE = (
    "BTCUSDT", "ETHUSDT", "XRPUSDT", "SOLUSDT", "BNBUSDT",
    "EURUSD", "GBPUSD", "USDJPY", "XAUUSD",
)


def _normalize_search_state(raw_state: str, direction: str) -> str:
    s = raw_state.upper()
    if "POSITION" in s:
        return "POSITION ACTIVE"
    if "EXPIRED" in s:
        return "EXPIRED"
    if "INVALIDATED" in s:
        return "INVALIDATED"
    if s == "READY TO TRADE":
        return "READY TO TRADE — BUY" if direction.upper() in ("LONG", "BUY") else "READY TO TRADE — SELL"
    if s == "RESEARCH ENTRY READY":
        return "RESEARCH ENTRY READY"
    if "APPROACHING" in s:
        return "APPROACHING ENTRY"
    if "ENTRY NOT REACHED" in s:
        return "WAITING FOR ENTRY"
    if "CONFIRMATION" in s:
        return "WAITING FOR CONFIRMATION"
    return "SEARCHING"


@dataclass
class ForegroundSearchState:
    selected_symbol: str | None = None
    selected_at_mono: float = 0.0
    pinned: bool = False
    skipped_symbols: set[str] = field(default_factory=set)
    last_announced_key: str | None = None


class InstantOpportunitySearchEngine:
    """Thread-safe qualification-first opportunity search with 120s max foreground wait."""

    def __init__(self, max_wait_seconds: int = MAX_FOREGROUND_WAIT_SECONDS) -> None:
        self._lock = threading.Lock()
        self._max_wait = int(max_wait_seconds)
        self._state = ForegroundSearchState()

    def pin(self, symbol: str | None) -> dict[str, Any]:
        with self._lock:
            if symbol:
                self._state.selected_symbol = symbol.upper()
                self._state.pinned = True
                if self._state.selected_at_mono <= 0:
                    self._state.selected_at_mono = time.monotonic()
            else:
                self._state.pinned = False
            return {"pinned": self._state.pinned, "selected_symbol": self._state.selected_symbol}

    def skip_current(self) -> dict[str, Any]:
        with self._lock:
            skipped = self._state.selected_symbol
            if skipped:
                self._state.skipped_symbols.add(skipped)
            self._state.pinned = False
            self._state.selected_symbol = None
            self._state.selected_at_mono = 0.0
            return {"skipped": skipped, "skipped_count": len(self._state.skipped_symbols)}

    def reset_skips(self) -> None:
        with self._lock:
            self._state.skipped_symbols.clear()

    def evaluate(
        self,
        candidates: list[dict[str, Any]] | None = None,
        *,
        now_mono: float | None = None,
        active_position_symbol: str | None = None,
    ) -> dict[str, Any]:
        t_start = time.perf_counter()
        now = time.monotonic() if now_mono is None else float(now_mono)

        if candidates is None:
            dyn_syms = discover_eligible_universe()
            raw_list = [resolve_single_authoritative_signal(sym) for sym in dyn_syms[:120]]
        else:
            raw_list = list(candidates)

        # Qualification BEFORE ranking: strictly separate certified READY vs RESEARCH vs non-qualified
        certified_ready: list[dict[str, Any]] = []
        research_ready: list[dict[str, Any]] = []
        approaching: list[dict[str, Any]] = []
        for c in raw_list:
            norm_state = _normalize_search_state(str(c.get("readiness_state") or ""), str(c.get("directional_outlook") or c.get("direction") or ""))
            c_copy = dict(c)
            c_copy["search_state"] = norm_state
            if norm_state.startswith("READY TO TRADE"):
                certified_ready.append(c_copy)
            elif norm_state == "RESEARCH ENTRY READY":
                research_ready.append(c_copy)
            elif norm_state == "APPROACHING ENTRY":
                approaching.append(c_copy)

        # Sort by validated EV / net R:R (never ranking score alone)
        def _rank_key(item: dict[str, Any]) -> tuple[float, float]:
            tp = item.get("trade_probability") or {}
            ev = tp.get("expected_net_value_r")
            rr = item.get("net_rr")
            return (float(ev) if ev is not None else -999.0, float(rr) if rr is not None else 0.0)

        certified_ready.sort(key=_rank_key, reverse=True)
        research_ready.sort(key=_rank_key, reverse=True)
        qualified_top5 = certified_ready[:5]

        with self._lock:
            st = self._state
            switched_reason: str | None = None
            moti_announcement: str | None = None

            # Never interrupt a confirmed active personal position
            if active_position_symbol:
                st.selected_symbol = active_position_symbol.upper()
                overall_state = "POSITION ACTIVE"
                remaining_sec = self._max_wait
            else:
                pool = [x for x in certified_ready if x["symbol"] not in st.skipped_symbols]
                if not pool:
                    pool = [x for x in research_ready if x["symbol"] not in st.skipped_symbols]

                # Check if current foreground selection exceeded 120s without becoming certified ready
                cur_is_ready = bool(st.selected_symbol and any(x["symbol"] == st.selected_symbol for x in certified_ready))
                elapsed = (now - st.selected_at_mono) if st.selected_at_mono > 0 else 0.0
                expired_120s = bool(st.selected_symbol and not st.pinned and not cur_is_ready and elapsed >= self._max_wait)

                if expired_120s:
                    st.skipped_symbols.add(st.selected_symbol)  # type: ignore[arg-type]
                    switched_reason = "MAX_120S_WAIT_EXCEEDED"
                    moti_announcement = (
                        f"Hi Vishesh! {st.selected_symbol} has not met the required entry conditions within 120 seconds. "
                        "I am searching for a better opportunity."
                    )
                    st.selected_symbol = None
                    st.selected_at_mono = 0.0
                    pool = [x for x in certified_ready if x["symbol"] not in st.skipped_symbols]
                    if not pool:
                        pool = [x for x in research_ready if x["symbol"] not in st.skipped_symbols]

                if st.pinned and st.selected_symbol:
                    remaining_sec = 0
                elif cur_is_ready:
                    remaining_sec = self._max_wait
                elif st.selected_symbol is None:
                    if pool:
                        pick = pool[0]
                        st.selected_symbol = pick["symbol"]
                        st.selected_at_mono = now
                        remaining_sec = self._max_wait
                        if pick["search_state"].startswith("READY TO TRADE"):
                            moti_announcement = (
                                f"Hi Vishesh! I have found a qualified trading opportunity on {pick['symbol']}. "
                                "The market is ready to trade."
                            )
                        else:
                            moti_announcement = (
                                f"Hi Vishesh! {pick['symbol']} is showing research-only entry readiness. "
                                "It is not certified for real-money trading."
                            )
                    else:
                        remaining_sec = 0
                else:
                    # Same unchanged candidate: NEVER reset the 120s countdown!
                    remaining_sec = max(0, int(round(self._max_wait - elapsed)))

                if certified_ready:
                    overall_state = certified_ready[0]["search_state"]
                elif research_ready:
                    overall_state = "RESEARCH ENTRY READY"
                elif approaching:
                    overall_state = "APPROACHING ENTRY"
                else:
                    overall_state = "SEARCHING"
                    if moti_announcement is None and st.last_announced_key != "NO_QUALIFIED":
                        st.last_announced_key = "NO_QUALIFIED"
                        moti_announcement = (
                            "Hi Vishesh! No market currently meets all mandatory trading conditions. "
                            "I am continuing to search."
                        )

            selected_sym = st.selected_symbol
            pinned = st.pinned
            if overall_state == "READY TO TRADE — BUY":
                btn_label = "TRADE NOW — BUY"
            elif overall_state == "READY TO TRADE — SELL":
                btn_label = "TRADE NOW — SELL"
            elif overall_state == "APPROACHING ENTRY":
                btn_label = "ENTRY APPROACHING"
            elif overall_state == "RESEARCH ENTRY READY":
                btn_label = "REVIEW RESEARCH PLAN"
            else:
                btn_label = "SEARCHING FOR READY TRADE"

        eval_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
        return {
            "engine_version": SEARCH_ENGINE_VERSION,
            "mode": "FIND READY-TO-TRADE OPPORTUNITIES",
            "max_foreground_wait_seconds": self._max_wait,
            "remaining_wait_seconds": remaining_sec,
            "overall_state": overall_state,
            "button_label": btn_label,
            "selected_symbol": selected_sym,
            "pinned": pinned,
            "switched_reason": switched_reason,
            "markets_scanned": len(raw_list),
            "qualified_count": len(certified_ready),
            "research_ready_count": len(research_ready),
            "approaching_count": len(approaching),
            "qualified_opportunities": qualified_top5,  # max 5, NEVER fabricated
            "research_opportunities": research_ready[:5],
            "moti_announcement": moti_announcement,
            "eval_latency_ms": eval_ms,
            "safety_lock": dict(SAFETY_LOCK),
        }


GLOBAL_SEARCH_ENGINE = InstantOpportunitySearchEngine()
