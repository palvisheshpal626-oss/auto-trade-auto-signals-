"""Authoritative Crypto Futures Opportunity Adapter & Shared Qualification Gates (Phase 18.1).

Single read-through integration from `cf_signals` / `cf_symbol_analyses` / `cf_strategy_validations`
into `GlobalOpportunityEngine` without duplicating signal records, lowering validation thresholds,
fabricating probabilities, or routing Crypto Futures signals into MT5 execution.
"""

from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from app.crypto_futures.data_engine import REST_QUOTE_STALE_SECONDS
from app.crypto_futures.models import (
    CONTRACT_TYPE_TARGET,
    PROVIDER_ID,
    TERMINAL_STATES,
    FuturesSignalLifecycle,
)

CF_PROVIDER_ID = PROVIDER_ID  # "binance_futures_public"
CF_PROVIDER_LABEL = "BINANCE_FUTURES"
CF_MARKET = "CRYPTO_FUTURES"
CF_EXCHANGE = "Binance"
CF_CONTRACT_LABEL = "USDⓈ-M USDT PERPETUAL"
CF_DEFAULT_MAX_SPREAD_BPS = 20.0  # Matches compute_transparent_rank zero-point threshold
CF_DEFAULT_MAX_QUOTE_AGE_SEC = float(REST_QUOTE_STALE_SECONDS)  # 30.0s
CF_DEFAULT_MAX_ANALYSIS_AGE_SEC = 360.0  # 2x 180s background scan interval

_TERMINAL_STATE_VALUES = frozenset(s.value for s in TERMINAL_STATES)
_ACTIVE_STATE_VALUES = frozenset({
    FuturesSignalLifecycle.ACTIVE.value,
    FuturesSignalLifecycle.TP1_HIT.value,
    FuturesSignalLifecycle.VALIDATED.value,
})
_RESOLVED_OUTCOMES = frozenset({"WIN_TP1", "WIN_TP2", "LOSS_SL", "BREAKEVEN"})
_NON_EXECUTABLE_VALIDATION_STATES = frozenset({
    "NEGATIVE_EXPECTANCY",
    "FRAGILE_STRESS",
    "INSUFFICIENT_SAMPLE",
    "POSITIVE_BUT_INSUFFICIENT_SAMPLE",
    "NOT_TESTED",
    "NOT_TESTED_NEEDS_DERIVATIVES",
})


class QualificationStatus(StrEnum):
    RESEARCH_CANDIDATE = "RESEARCH_CANDIDATE"
    SHADOW_SIGNAL = "SHADOW_SIGNAL"
    QUALIFIED_OPPORTUNITY = "QUALIFIED_OPPORTUNITY"
    REJECTED_CANDIDATE = "REJECTED_CANDIDATE"
    EXPIRED_SIGNAL = "EXPIRED_SIGNAL"
    RESOLVED_SIGNAL = "RESOLVED_SIGNAL"


def normalize_market_filter(market: str | None) -> str:
    """Normalize API market selector values to CRYPTO_FUTURES | FOREX_MT5 | ALL."""
    import re

    raw = re.sub(r"[\s/_-]+", "_", (market or "ALL").strip().upper()).strip("_")
    if raw in ("CRYPTO_FUTURES", "CRYPTO", "BINANCE_FUTURES", "FUTURES"):
        return "CRYPTO_FUTURES"
    if raw in ("FOREX_MT5", "FOREX", "MT5"):
        return "FOREX_MT5"
    return "ALL"


def _parse_iso_utc(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC)
    except Exception:
        return None


def _is_crypto_futures_identity_valid(sig: dict[str, Any]) -> tuple[bool, str | None]:
    sym = str(sig.get("instrument") or "").strip().upper()
    prov = str(sig.get("provider") or "").strip()
    ctype = str(sig.get("contract_type") or "").strip().upper()
    if not sym or not sym.endswith("USDT"):
        return False, f"Invalid USD-M USDT perpetual symbol identification: '{sym or 'EMPTY'}'."
    if prov != CF_PROVIDER_ID:
        return False, f"Unexpected provider '{prov or 'EMPTY'}' (expected '{CF_PROVIDER_ID}')."
    if ctype != CONTRACT_TYPE_TARGET:
        return False, f"Unexpected contract type '{ctype or 'EMPTY'}' (expected '{CONTRACT_TYPE_TARGET}')."
    return True, None


def _is_valid_rr_and_levels(
    direction: str,
    entry: float | None,
    sl: float | None,
    tp1: float | None,
    rr_tp1: float | None,
    min_rr: float,
) -> list[str]:
    errs: list[str] = []
    if entry is None or sl is None or tp1 is None or entry <= 0 or sl <= 0 or tp1 <= 0:
        errs.append("Missing or invalid Entry / Stop Loss / TP1 price levels.")
        return errs
    if direction == "LONG" and not (sl < entry < tp1):
        errs.append(f"Invalid LONG level geometry (SL={sl}, Entry={entry}, TP1={tp1}).")
    elif direction == "SHORT" and not (tp1 < entry < sl):
        errs.append(f"Invalid SHORT level geometry (TP1={tp1}, Entry={entry}, SL={sl}).")
    computed_rr = rr_tp1
    if computed_rr is None:
        risk = abs(entry - sl)
        computed_rr = (abs(tp1 - entry) / risk) if risk > 0 else 0.0
    if float(computed_rr) < min_rr:
        errs.append(f"Risk/Reward {float(computed_rr):.2f} below minimum {min_rr:.2f}.")
    return errs


def classify_crypto_futures_qualification(
    sig: dict[str, Any],
    *,
    analysis: dict[str, Any] | None,
    live_data_state: str,
    live_freshness_sec: float | None,
    analysis_age_sec: float | None,
    live_spread_bps: float | None,
    opposing_signal_ids: list[str],
    min_rr: float = 1.3,
    min_calibrated_prob: float = 0.80,
    max_spread_bps: float = CF_DEFAULT_MAX_SPREAD_BPS,
    max_quote_age_sec: float = CF_DEFAULT_MAX_QUOTE_AGE_SEC,
    max_analysis_age_sec: float = CF_DEFAULT_MAX_ANALYSIS_AGE_SEC,
    calibration_info: dict[str, Any] | None = None,
    now_utc: datetime | None = None,
) -> tuple[QualificationStatus, list[str], bool]:
    """Classify a single Crypto Futures signal strictly under §7 qualification gates.

    Returns (qualification_status, reasons, is_hard_rejected).
    Never promotes a candidate that fails any applicable gate.
    """
    now = now_utc or datetime.now(UTC)
    lc = str(sig.get("lifecycle_state") or "").upper()
    outcome = str(sig.get("outcome") or "UNRESOLVED").upper()
    direction = str(sig.get("direction") or "WAIT").upper()
    reasons: list[str] = list(sig.get("rejection_reasons") or [])

    def _add(msg: str) -> None:
        if msg and msg not in reasons:
            reasons.append(msg)

    # 1. Resolved historical outcome
    if outcome in _RESOLVED_OUTCOMES or lc in (
        FuturesSignalLifecycle.TP2_HIT.value,
        FuturesSignalLifecycle.SL_HIT.value,
    ):
        _add(f"Signal already resolved ({outcome}).")
        return QualificationStatus.RESOLVED_SIGNAL, reasons, False

    # 2. Expired (lifecycle or wall-clock past expiry)
    exp_dt = _parse_iso_utc(sig.get("expiry_timestamp_utc"))
    if outcome == "EXPIRED" or lc == FuturesSignalLifecycle.EXPIRED.value or (exp_dt is not None and now >= exp_dt):
        _add("Signal expired before execution qualification.")
        return QualificationStatus.EXPIRED_SIGNAL, reasons, False

    # 3. Cancelled / Invalidated
    if lc in (FuturesSignalLifecycle.CANCELLED.value, FuturesSignalLifecycle.INVALIDATED.value):
        _add(f"Signal lifecycle is {lc}.")
        return QualificationStatus.REJECTED_CANDIDATE, reasons, True

    # 4. Non-actionable WAIT / awaiting confirmation
    if direction not in ("LONG", "SHORT"):
        if lc == FuturesSignalLifecycle.REJECTED.value:
            return QualificationStatus.REJECTED_CANDIDATE, reasons, True
        return QualificationStatus.RESEARCH_CANDIDATE, reasons, False

    # 5. Explicitly rejected in authoritative lifecycle
    hard_rejects: list[str] = []
    soft_blocks: list[str] = []

    if lc == FuturesSignalLifecycle.REJECTED.value:
        hard_rejects.append("Signal lifecycle is REJECTED in authoritative Crypto Futures store.")

    # 6. Symbol / provider / contract validation
    id_ok, id_err = _is_crypto_futures_identity_valid(sig)
    if not id_ok and id_err:
        hard_rejects.append(id_err)

    # 7. Market data freshness (quote & analysis)
    if live_data_state != "LIVE":
        hard_rejects.append(f"Market data state is {live_data_state} (not fresh LIVE).")
    elif live_freshness_sec is not None and live_freshness_sec > max_quote_age_sec:
        hard_rejects.append(
            f"Live quote stale ({live_freshness_sec:.1f}s > {max_quote_age_sec:.0f}s limit)."
        )
    if analysis_age_sec is not None and analysis_age_sec > max_analysis_age_sec:
        hard_rejects.append(
            f"Symbol analysis stale ({analysis_age_sec:.0f}s > {max_analysis_age_sec:.0f}s limit)."
        )

    # 8. Spread limit
    if live_spread_bps is not None and live_spread_bps > max_spread_bps:
        hard_rejects.append(
            f"Spread {live_spread_bps:.2f} bps exceeds limit ({max_spread_bps:.1f} bps)."
        )

    # 9. Entry / SL / TP & Risk/Reward validation
    rr_tp1 = sig.get("risk_reward_tp1")
    level_errs = _is_valid_rr_and_levels(
        direction,
        sig.get("entry_ref"),
        sig.get("stop_loss"),
        sig.get("tp1"),
        rr_tp1,
        min_rr,
    )
    hard_rejects.extend(level_errs)

    # 10. Transaction costs invalidating setup
    cost_r = sig.get("estimated_total_cost_r")
    if cost_r is not None and rr_tp1 is not None and float(rr_tp1) - float(cost_r) <= 0.0:
        hard_rejects.append(
            f"Transaction costs ({float(cost_r):.2f}R) consume or exceed TP1 reward ({float(rr_tp1):.2f}R)."
        )

    # 11. Expected Net Value gate
    ev_r = sig.get("expected_net_value_r")
    if ev_r is not None and float(ev_r) <= 0.0:
        hard_rejects.append(f"Expected net value is non-positive ({float(ev_r):.4f}R).")
    elif ev_r is None:
        soft_blocks.append("Expected net value unavailable (no validated OOS expectancy).")

    # 12. Strategy validation gate
    val_status = str(sig.get("strategy_validation_status") or "NOT_TESTED").upper()
    if val_status == "NEGATIVE_EXPECTANCY":
        hard_rejects.append(
            f"Strategy validation failed ({val_status}) for {sig.get('strategy_id')}."
        )
    elif val_status != "VALIDATED_OOS":
        soft_blocks.append(
            f"Strategy validation status is {val_status} (requires VALIDATED_OOS)."
        )

    # 13. Opposing unresolved signals on the same instrument (e.g., BTWUSDT LONG + SHORT)
    if opposing_signal_ids:
        hard_rejects.append(
            f"Opposing unresolved signal(s) active on {sig.get('instrument')}: {', '.join(opposing_signal_ids)}."
        )

    # 14. Market regime compatibility
    regime_name = str(
        (analysis or {}).get("market_regime") or sig.get("market_regime") or "UNCERTAIN"
    ).upper()
    eligible_strats = ((analysis or {}).get("regime") or {}).get("eligible_strategy_families")
    if regime_name == "UNCERTAIN":
        hard_rejects.append("Market regime is UNCERTAIN (incompatible with promotion).")
    elif isinstance(eligible_strats, list) and eligible_strats and sig.get("strategy_id") not in eligible_strats:
        hard_rejects.append(
            f"Strategy {sig.get('strategy_id')} incompatible with current regime {regime_name}."
        )

    # 15. Mandatory probability calibration gate (use latest store calibration info when available)
    cal_status = str(
        (calibration_info or {}).get("status")
        or sig.get("calibration_status")
        or "UNAVAILABLE"
    ).upper()
    cal_prob = sig.get("calibrated_probability")
    if cal_status != "CALIBRATED" or cal_prob is None:
        reason_tail = (calibration_info or {}).get("reason")
        msg = (
            f"Calibrated win probability UNAVAILABLE ({reason_tail})"
            if reason_tail
            else f"Calibrated win probability UNAVAILABLE (status={cal_status})."
        )
        soft_blocks.append(msg)
    elif float(cal_prob) < min_calibrated_prob:
        hard_rejects.append(
            f"Calibrated win probability {float(cal_prob)*100:.1f}% below required {min_calibrated_prob*100:.0f}%."
        )

    for m in hard_rejects:
        _add(m)
    for m in soft_blocks:
        _add(m)

    if hard_rejects:
        return QualificationStatus.REJECTED_CANDIDATE, reasons, True
    if soft_blocks:
        return QualificationStatus.SHADOW_SIGNAL, reasons, False
    return QualificationStatus.QUALIFIED_OPPORTUNITY, reasons, False


def classify_forex_qualification(
    cand: Any,
    *,
    min_rr: float = 1.3,
    min_calibrated_prob: float = 0.80,
    max_spread_points: float = 80.0,
    max_signal_age_sec: float = 180.0,
    hunter_enabled: bool = True,
    opposing_signal_ids: list[str] | None = None,
) -> tuple[QualificationStatus, list[str], bool]:
    """Classify an MT5 / Forex OpportunityCandidate strictly under §7 qualification gates."""
    reasons: list[str] = []
    hard_rejects: list[str] = []
    soft_blocks: list[str] = []

    if getattr(cand, "rejected", False):
        reasons.extend(list(getattr(cand, "rejection_reasons", None) or []))
        return QualificationStatus.REJECTED_CANDIDATE, reasons, True

    direction = str(getattr(cand, "direction", "WAIT")).upper()
    if direction not in ("BUY", "SELL"):
        return QualificationStatus.RESEARCH_CANDIDATE, ["Direction is WAIT (not actionable)."], False

    if not str(getattr(cand, "symbol", "") or "").strip():
        hard_rejects.append("Invalid empty symbol identification.")

    fresh_sec = float(getattr(cand, "signal_freshness_sec", 0.0) or 0.0)
    if fresh_sec > max_signal_age_sec:
        hard_rejects.append(f"Market quote stale ({fresh_sec:.1f}s > {max_signal_age_sec:.0f}s).")

    spread_pts = getattr(cand, "spread_points", None)
    if spread_pts is not None and float(spread_pts) > max_spread_points:
        hard_rejects.append(f"Spread {float(spread_pts):.1f} pts exceeds limit {max_spread_points:.1f} pts.")

    rr = getattr(cand, "risk_reward", None)
    entry = getattr(cand, "entry_price", None)
    sl = getattr(cand, "stop_loss", None)
    tp1 = getattr(cand, "take_profit_1", None)
    if entry is None or sl is None or tp1 is None or rr is None or float(rr) < min_rr:
        hard_rejects.append(f"Risk/Reward {rr} below minimum {min_rr} or missing SL/TP levels.")

    risk_amt = getattr(cand, "risk_amount_currency", None)
    if risk_amt is None or float(risk_amt) <= 0.0:
        hard_rejects.append("Mandatory monetary risk sizing failed or unavailable.")

    if str(getattr(cand, "m18_status", "PENDING")).upper() == "REJECTED":
        m18_r = "; ".join(getattr(cand, "m18_reasons", None) or [])
        hard_rejects.append(f"M18 risk validation failed{': ' + m18_r if m18_r else '.'}")

    if opposing_signal_ids:
        hard_rejects.append(f"Opposing unresolved signal(s): {', '.join(opposing_signal_ids)}.")

    qi = getattr(cand, "quant_intelligence", None) or {}
    he = getattr(cand, "hunter_evaluation", None) or {}

    if qi:
        meta_dec = str(qi.get("meta_decision") or "").upper()
        ev_r = qi.get("expected_net_value_r")
        q_reg = str(qi.get("regime") or "").upper()
        reg_compat = qi.get("regime_compatible")
        cal_status = str(qi.get("calibration_status") or "UNCALIBRATED").upper()
        cal_prob = qi.get("calibrated_probability")

        if meta_dec == "REJECT":
            hard_rejects.append(f"Meta-label decision is REJECT ({qi.get('meta_reason') or 'failed ML gate'}).")
        if ev_r is not None and float(ev_r) <= 0.0:
            hard_rejects.append(f"Expected net value is non-positive ({float(ev_r):.4f}R).")
        if q_reg == "UNCERTAIN" or reg_compat is False:
            hard_rejects.append(
                f"Market regime incompatible ({q_reg or 'UNCERTAIN'}; {qi.get('regime_note') or 'regime mismatch'})."
            )
        if cal_status != "CALIBRATED" or cal_prob is None:
            soft_blocks.append(f"Mandatory probability calibration unavailable (status={cal_status}).")
        elif float(cal_prob) < min_calibrated_prob:
            hard_rejects.append(
                f"Calibrated probability {float(cal_prob)*100:.1f}% < required {min_calibrated_prob*100:.0f}%."
            )
    elif hunter_enabled:
        soft_blocks.append("Quant intelligence & mandatory calibrated probability unavailable.")

    if he and he.get("passed") is False:
        h_dec = str(he.get("decision") or "ABSTAIN").upper()
        for f in he.get("gate_failures") or []:
            if f not in hard_rejects and f not in soft_blocks:
                if h_dec == "REJECT":
                    hard_rejects.append(str(f))
                else:
                    soft_blocks.append(str(f))

    reasons.extend(hard_rejects)
    reasons.extend(soft_blocks)
    if hard_rejects:
        return QualificationStatus.REJECTED_CANDIDATE, reasons, True
    if soft_blocks:
        return QualificationStatus.RESEARCH_CANDIDATE, reasons, False
    return QualificationStatus.QUALIFIED_OPPORTUNITY, reasons, False


def _rank_sort_key(item: dict[str, Any]) -> tuple[Any, ...]:
    val_pri = 1 if item.get("strategy_validation_status") == "VALIDATED_OOS" else 0
    ev = item.get("expected_net_value_r")
    ev_val = float(ev) if ev is not None else -999.0
    score = float(item.get("score") or 0.0)
    fresh = float(item.get("signal_freshness_sec") or 999999.0)
    return (val_pri, ev_val, score, -fresh)


def build_crypto_futures_opportunity_view(
    services: Any,
    *,
    limit_signals: int = 500,
    min_rr: float = 1.3,
    min_calibrated_prob: float = 0.80,
    max_spread_bps: float = CF_DEFAULT_MAX_SPREAD_BPS,
    max_quote_age_sec: float = CF_DEFAULT_MAX_QUOTE_AGE_SEC,
    max_analysis_age_sec: float = CF_DEFAULT_MAX_ANALYSIS_AGE_SEC,
    include_history: bool = True,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Build complete Crypto Futures opportunity view directly from authoritative `cf_*` tables."""
    now = now_utc or datetime.now(UTC)
    cf = getattr(services, "crypto_futures", None)
    if cf is None:
        return {
            "scan_id": "cf-unavailable",
            "market_filter": CF_MARKET,
            "provider": CF_PROVIDER_ID,
            "provider_label": CF_PROVIDER_LABEL,
            "exchange": CF_EXCHANGE,
            "contract_type": CF_CONTRACT_LABEL,
            "source_mode": "SHADOW",
            "adapter_capability": "DATA_ONLY",
            "shadow_mode": True,
            "live_trading_enabled": False,
            "real_trading_authorized": False,
            "timestamp_utc": now.isoformat(),
            "completed_at_utc": None,
            "total_discovered": 0,
            "total_scanned": 0,
            "eligible_count": 0,
            "qualified_count": 0,
            "rejected_count": 0,
            "failed_count": 0,
            "expired_signals_count": 0,
            "resolved_signals_count": 0,
            "best_opportunity": None,
            "second_best": None,
            "third_best": None,
            "no_trade_reason": "NO QUALIFIED CRYPTO FUTURES OPPORTUNITY — CryptoFuturesEngine is unavailable.",
            "ranked_opportunities": [],
            "qualified_opportunities": [],
            "active_long": [],
            "active_short": [],
            "waiting_for_confirmation": [],
            "shadow_signals": [],
            "research_candidates": [],
            "rejected_candidates": [],
            "expired_signals": [],
            "resolved_signals": [],
            "diagnostics": {
                "empty_state_code": "PROVIDER_UNAVAILABLE",
                "empty_state_title": "NO QUALIFIED CRYPTO FUTURES OPPORTUNITY",
                "empty_state_detail": "Binance Futures engine (CryptoFuturesEngine) is not initialized or unreachable.",
                "scanner_running": False,
                "scan_in_progress": False,
                "provider_status": "UNAVAILABLE",
                "ws_state": "DISCONNECTED",
                "eligible_contracts": 0,
                "analyzed_count": 0,
                "stale_count": 0,
                "long_count": 0,
                "short_count": 0,
                "wait_count": 0,
                "active_count": 0,
                "rejected_count": 0,
                "expired_count": 0,
                "resolved_count": 0,
                "qualified_count": 0,
                "top_rejection_reasons": [],
                "last_scan_id": None,
                "last_scan_utc": None,
                "last_update_utc": now.isoformat(),
                "calibration_status": "UNAVAILABLE",
                "calibration_display": "WIN PROBABILITY: UNAVAILABLE",
                "calibration_reason": "CryptoFuturesEngine unavailable.",
                "calibration_sample_size": 0,
                "calibration_min_floor": 30,
            },
        }

    # Resolve current adapter capability without ever enabling orders
    exch = getattr(services, "exchange_execution", None)
    fut_adapter = getattr(exch, "futures", None) if exch is not None else None
    adapter_cap = fut_adapter.capability().value if (fut_adapter is not None and hasattr(fut_adapter, "capability")) else "DATA_ONLY"

    raw_signals: list[dict[str, Any]] = cf.store.list_signals(limit=limit_signals)
    analyses_list: list[dict[str, Any]] = cf.store.list_symbol_analyses(limit=2000)
    analyses_map: dict[str, dict[str, Any]] = {str(a["symbol"]).upper(): a for a in analyses_list}
    last_cycle = getattr(cf, "last_cycle", None)
    if not last_cycle:
        cycles = cf.store.list_cycles(limit=1)
        last_cycle = cycles[0] if cycles else None

    health = cf.data.health() if hasattr(cf.data, "health") else {}
    ws_info = health.get("websocket") or {}
    ws_state = str(ws_info.get("effective_state") or "DISCONNECTED")
    universe_map = getattr(cf.data, "universe", {}) or {}
    scanner_running = bool(getattr(cf, "_running", False))
    scan_lock = getattr(cf, "_scan_lock", None)
    scan_in_progress = bool(scan_lock is not None and scan_lock.locked())

    cal_info: dict[str, Any] = {
        "status": "UNAVAILABLE",
        "display": "WIN PROBABILITY: UNAVAILABLE",
        "reason": "Calibration metadata unavailable.",
        "sample_size": 0,
        "min_floor_required": 30,
    }
    try:
        perf = cf.store.performance_summary()
        if isinstance(perf, dict) and isinstance(perf.get("calibration"), dict):
            cal_info = perf["calibration"]
    except Exception:
        pass

    # Detect opposing unresolved directional signals per instrument (e.g., BTWUSDT LONG + SHORT)
    active_dirs_by_sym: dict[str, dict[str, list[str]]] = {}
    for s in raw_signals:
        lc = str(s.get("lifecycle_state") or "").upper()
        d = str(s.get("direction") or "").upper()
        exp_dt = _parse_iso_utc(s.get("expiry_timestamp_utc"))
        if lc in _ACTIVE_STATE_VALUES and d in ("LONG", "SHORT") and (exp_dt is None or now < exp_dt):
            sym_k = str(s.get("instrument") or "").upper()
            active_dirs_by_sym.setdefault(sym_k, {"LONG": [], "SHORT": []})[d].append(str(s["signal_id"]))

    qualified: list[dict[str, Any]] = []
    shadow_signals: list[dict[str, Any]] = []
    research_candidates: list[dict[str, Any]] = []
    rejected_candidates: list[dict[str, Any]] = []
    expired_signals: list[dict[str, Any]] = []
    resolved_signals: list[dict[str, Any]] = []
    active_long: list[dict[str, Any]] = []
    active_short: list[dict[str, Any]] = []
    waiting_list: list[dict[str, Any]] = []

    rejection_counter: Counter[str] = Counter()
    stale_symbols: set[str] = set()

    for a in analyses_list:
        sym_a = str(a.get("symbol") or "").upper()
        a_dt = _parse_iso_utc(a.get("analyzed_at_utc"))
        a_age = (now - a_dt).total_seconds() if a_dt is not None else None
        if str(a.get("data_state") or "").upper() != "LIVE" or (a_age is not None and a_age > max_analysis_age_sec):
            stale_symbols.add(sym_a)

    for sig in raw_signals:
        sym = str(sig.get("instrument") or "").upper()
        analysis = analyses_map.get(sym)
        meta = universe_map.get(sym)

        # Resolve live quote honesty: WS fresh ticker -> universe quote -> cached analysis (marked stale honestly!)
        ws_bt = cf.data.ws.fresh_book_ticker(sym) if hasattr(getattr(cf.data, "ws", None), "fresh_book_ticker") else None
        ws_mk = cf.data.ws.fresh_mark_price(sym) if hasattr(getattr(cf.data, "ws", None), "fresh_mark_price") else None
        analysis_dt = _parse_iso_utc((analysis or {}).get("analyzed_at_utc"))
        analysis_age_sec = round(max(0.0, (now - analysis_dt).total_seconds()), 1) if analysis_dt else None

        bid = ask = mark_price = spread_bps = current_price = None
        quote_ts: str | None = None
        live_freshness: float | None = None
        live_data_state = "UNAVAILABLE"

        if ws_bt:
            bid = float(ws_bt["bid"])
            ask = float(ws_bt["ask"])
            current_price = round((bid + ask) / 2.0, 8)
            spread_bps = round(((ask - bid) / current_price) * 10000.0, 3) if current_price > 0 else None
            live_freshness = float(ws_bt.get("age_seconds") or 0.0)
            quote_ts = now.isoformat()
            live_data_state = "LIVE" if live_freshness <= max_quote_age_sec else "STALE"
        elif meta is not None and getattr(meta, "bid", None) and getattr(meta, "ask", None):
            bid = float(meta.bid)
            ask = float(meta.ask)
            current_price = float(getattr(meta, "last_price", None) or (bid + ask) / 2.0)
            spread_bps = float(meta.spread_bps) if getattr(meta, "spread_bps", None) is not None else (
                round(((ask - bid) / current_price) * 10000.0, 3) if current_price > 0 else None
            )
            q_dt = _parse_iso_utc(getattr(meta, "quote_timestamp_utc", None) or getattr(meta, "updated_at_utc", None))
            if q_dt is not None:
                live_freshness = round(max(0.0, (now - q_dt).total_seconds()), 1)
                quote_ts = q_dt.isoformat()
            else:
                live_freshness = getattr(meta, "freshness_seconds", None)
                quote_ts = getattr(meta, "quote_timestamp_utc", None)
            live_data_state = "LIVE" if (
                str(getattr(meta, "data_state", "")).upper() == "LIVE"
                and (live_freshness is None or live_freshness <= max_quote_age_sec)
            ) else "STALE"
        elif analysis is not None:
            bid = analysis.get("bid")
            ask = analysis.get("ask")
            current_price = analysis.get("mid") or (
                (float(bid) + float(ask)) / 2.0 if (bid is not None and ask is not None) else None
            )
            spread_bps = analysis.get("spread_bps")
            quote_ts = analysis.get("analyzed_at_utc")
            live_freshness = analysis_age_sec
            live_data_state = "LIVE" if (
                str(analysis.get("data_state") or "").upper() == "LIVE"
                and analysis_age_sec is not None
                and analysis_age_sec <= max_quote_age_sec
            ) else "STALE"

        if ws_mk and ws_mk.get("mark_price") is not None:
            mark_price = float(ws_mk["mark_price"])
        elif analysis is not None and analysis.get("mark_price") is not None:
            mark_price = float(analysis["mark_price"])
        elif meta is not None and getattr(meta, "mark_price", None) is not None:
            mark_price = float(meta.mark_price)

        direction = str(sig.get("direction") or "WAIT").upper()
        opposing_ids: list[str] = []
        if direction == "LONG":
            opposing_ids = list(active_dirs_by_sym.get(sym, {}).get("SHORT") or [])
        elif direction == "SHORT":
            opposing_ids = list(active_dirs_by_sym.get(sym, {}).get("LONG") or [])

        q_status, q_reasons, is_hard_rejected = classify_crypto_futures_qualification(
            sig,
            analysis=analysis,
            live_data_state=live_data_state,
            live_freshness_sec=live_freshness,
            analysis_age_sec=analysis_age_sec,
            live_spread_bps=spread_bps,
            opposing_signal_ids=opposing_ids,
            min_rr=min_rr,
            min_calibrated_prob=min_calibrated_prob,
            max_spread_bps=max_spread_bps,
            max_quote_age_sec=max_quote_age_sec,
            max_analysis_age_sec=max_analysis_age_sec,
            calibration_info=cal_info,
            now_utc=now,
        )

        # Honest calibration fields (never invent probability from rank_score!)
        eff_cal_status = str(cal_info.get("status") or sig.get("calibration_status") or "UNAVAILABLE").upper()
        eff_cal_prob = sig.get("calibrated_probability") if eff_cal_status == "CALIBRATED" else None
        eff_cal_reason = str(cal_info.get("reason") or "Insufficient resolved forward outcomes.") if eff_cal_status != "CALIBRATED" else None

        mtf_str = str(sig.get("mtf_confirmation") or (analysis or {}).get("mtf_alignment") or "NEUTRAL")
        mtf_detail = (analysis or {}).get("mtf") or {}
        aligned_tfs: list[str] = []
        if isinstance(mtf_detail.get("timeframes"), dict):
            want = "BULLISH" if direction == "LONG" else ("BEARISH" if direction == "SHORT" else "")
            for tf_k, tf_v in mtf_detail["timeframes"].items():
                if want and isinstance(tf_v, dict) and str(tf_v.get("trend") or "").upper() == want:
                    aligned_tfs.append(str(tf_k))

        ind = sig.get("supporting_indicators") or {}
        ta_parts: list[str] = []
        if ind.get("rsi14") is not None:
            ta_parts.append(f"RSI={float(ind['rsi14']):.1f}")
        if ind.get("adx14") is not None:
            ta_parts.append(f"ADX={float(ind['adx14']):.1f}")
        if ind.get("macd_hist") is not None:
            ta_parts.append(f"MACD_H={float(ind['macd_hist']):.4f}")
        if ind.get("rvol") is not None:
            ta_parts.append(f"RVOL={float(ind['rvol']):.2f}")

        sig_cls = direction if direction in ("LONG", "SHORT") else "WAIT"
        item: dict[str, Any] = {
            "rank": None,
            "signal_id": str(sig["signal_id"]),
            "symbol": sym,
            "category": CF_MARKET,
            "market": CF_MARKET,
            "provider": CF_PROVIDER_ID,
            "provider_label": CF_PROVIDER_LABEL,
            "exchange": CF_EXCHANGE,
            "contract_type": CF_CONTRACT_LABEL,
            "source_mode": str(sig.get("source_mode") or "SHADOW"),
            "adapter_capability": adapter_cap,
            "qualification_status": q_status.value,
            "qualification_reasons": q_reasons,
            "execution_eligible": False,
            "direction": direction,
            "signal_class": sig_cls,
            "timeframe": str(sig.get("timeframe") or "M15"),
            "score": float(sig.get("rank_score") or 0.0),
            "rank_breakdown": sig.get("rank_breakdown") or {},
            "mtf_alignment": aligned_tfs,
            "mtf_consensus": {
                "overall_alignment": mtf_str,
                "aligned_count": mtf_detail.get("aligned_count"),
                "evaluated_count": mtf_detail.get("evaluated_count"),
                "conflicting": mtf_detail.get("conflicting"),
            },
            "selected_strategy": str(sig.get("strategy_id") or "UNKNOWN"),
            "strategy_version": str(sig.get("strategy_version") or "1.0.0"),
            "strategy_validation_status": str(sig.get("strategy_validation_status") or "NOT_TESTED"),
            "entry_price": sig.get("entry_ref"),
            "entry_zone_low": sig.get("entry_low"),
            "entry_zone_high": sig.get("entry_high"),
            "stop_loss": sig.get("stop_loss"),
            "take_profit_1": sig.get("tp1"),
            "take_profit_2": sig.get("tp2"),
            "take_profit_3": None,
            "risk_reward": sig.get("risk_reward_tp1"),
            "risk_reward_tp2": sig.get("risk_reward_tp2"),
            "estimated_fee_bps": sig.get("estimated_fee_bps"),
            "estimated_slippage_bps": sig.get("estimated_slippage_bps"),
            "estimated_funding_bps": sig.get("estimated_funding_bps"),
            "estimated_total_cost_bps": sig.get("estimated_total_cost_bps"),
            "estimated_total_cost_r": sig.get("estimated_total_cost_r"),
            "expected_net_value": None,
            "expected_net_value_r": sig.get("expected_net_value_r"),
            "current_price": current_price,
            "mark_price": mark_price,
            "bid": bid,
            "ask": ask,
            "spread_bps": spread_bps,
            "spread_points": None,  # Keep bps separate from MT5 points!
            "market_data_timestamp_utc": quote_ts,
            "data_state": live_data_state,
            "signal_freshness_sec": live_freshness if live_freshness is not None else (analysis_age_sec or 9999.0),
            "analysis_age_sec": analysis_age_sec,
            "account_currency": "USDT",
            "market_session": "24/7 CRYPTO",
            "market_status": "OPEN",
            "regime": str((analysis or {}).get("market_regime") or sig.get("market_regime") or "UNCERTAIN"),
            "trend_direction": "BULLISH" if direction == "LONG" else ("BEARISH" if direction == "SHORT" else "NEUTRAL"),
            "ta_confirmation": ", ".join(ta_parts) or "UNAVAILABLE",
            "supporting_indicators": ind,
            "supporting_patterns": sig.get("supporting_patterns") or [],
            "derivatives_confirmation": sig.get("derivatives_confirmation") or {},
            "historical_observed_win_rate_pct": sig.get("historical_strategy_win_rate_pct"),
            "resolved_sample_size": int(sig.get("resolved_sample_size") or 0),
            "win_rate_ci_95_low": sig.get("win_rate_ci_95_low"),
            "win_rate_ci_95_high": sig.get("win_rate_ci_95_high"),
            "calibrated_probability": eff_cal_prob,
            "calibration_status": eff_cal_status,
            "calibration_reason": eff_cal_reason,
            "calibration_model_version": cal_info.get("model_version") or sig.get("probability_model_version"),
            "calibration_sample_size": int(cal_info.get("sample_size") or sig.get("calibration_sample_size") or 0),
            "quant_intelligence": {
                "availability_status": "AVAILABLE" if analysis else "LIMITED",
                "regime": str((analysis or {}).get("market_regime") or sig.get("market_regime") or "UNCERTAIN"),
                "calibration_status": eff_cal_status,
                "calibrated_probability": eff_cal_prob,
                "expected_net_value_r": sig.get("expected_net_value_r"),
                "model_version": cal_info.get("model_version") or sig.get("probability_model_version"),
                "meta_decision": "NOT_APPLICABLE",
                "meta_reason": "Meta-labeling model not yet trained for Crypto Futures (separate calibration pipeline).",
            },
            "lifecycle_state": str(sig.get("lifecycle_state") or "DETECTED"),
            "outcome": str(sig.get("outcome") or "UNRESOLVED"),
            "realized_r": sig.get("realized_r"),
            "realized_net_r": sig.get("realized_net_r"),
            "closed_at_utc": sig.get("closed_at_utc"),
            "holding_minutes": sig.get("holding_minutes"),
            "resolution_source": sig.get("resolution_source"),
            "expiry_timestamp_utc": sig.get("expiry_timestamp_utc"),
            "signal_timestamp_utc": str(sig.get("generation_timestamp_utc") or now.isoformat()),
            "candle_timestamp_utc": sig.get("candle_timestamp_utc"),
            "invalidation_price": sig.get("stop_loss"),
            "invalidation_reason": "; ".join(sig.get("invalidation_conditions") or []),
            "reasons": [str(sig.get("explanation") or "")] if sig.get("explanation") else [],
            "conflicts": [f"Opposing unresolved signal(s): {', '.join(opposing_ids)}"] if opposing_ids else [],
            "opposing_signal_ids": opposing_ids,
            "data_source": f"Binance Futures Public ({CF_PROVIDER_ID})",
            "rejected": q_status == QualificationStatus.REJECTED_CANDIDATE or is_hard_rejected,
            "rejection_reasons": q_reasons if (q_status in (QualificationStatus.REJECTED_CANDIDATE, QualificationStatus.SHADOW_SIGNAL) or is_hard_rejected) else [],
            "transitions": sig.get("transitions") or [],
            "hunter_status": "HUNTER_QUALIFIED" if q_status == QualificationStatus.QUALIFIED_OPPORTUNITY else ("HUNTER_REJECTED" if q_status == QualificationStatus.REJECTED_CANDIDATE else "HUNTER_ABSTAINED"),
        }

        if q_status == QualificationStatus.RESOLVED_SIGNAL:
            resolved_signals.append(item)
        elif q_status == QualificationStatus.EXPIRED_SIGNAL:
            expired_signals.append(item)
        elif q_status == QualificationStatus.REJECTED_CANDIDATE:
            rejected_candidates.append(item)
            for r in q_reasons[:3]:
                rejection_counter[r] += 1
        elif q_status == QualificationStatus.QUALIFIED_OPPORTUNITY:
            qualified.append(item)
            if direction == "LONG":
                active_long.append(item)
            elif direction == "SHORT":
                active_short.append(item)
        elif q_status == QualificationStatus.SHADOW_SIGNAL:
            shadow_signals.append(item)
            if direction == "LONG":
                active_long.append(item)
            elif direction == "SHORT":
                active_short.append(item)
            for r in q_reasons[:2]:
                rejection_counter[r] += 1
        else:
            research_candidates.append(item)
            if direction == "WAIT":
                waiting_list.append(item)

    qualified.sort(key=_rank_sort_key, reverse=True)
    for idx, q in enumerate(qualified, start=1):
        q["rank"] = idx
    shadow_signals.sort(key=_rank_sort_key, reverse=True)
    active_long.sort(key=_rank_sort_key, reverse=True)
    active_short.sort(key=_rank_sort_key, reverse=True)
    rejected_candidates.sort(key=_rank_sort_key, reverse=True)
    research_candidates.sort(key=lambda x: float(x.get("score") or 0.0), reverse=True)

    # Determine honest §10 empty-state classification
    best = qualified[0] if len(qualified) >= 1 else None
    second = qualified[1] if len(qualified) >= 2 else None
    third = qualified[2] if len(qualified) >= 3 else None

    if best is not None:
        empty_code = "QUALIFIED_FOUND"
        empty_title = "QUALIFIED CRYPTO FUTURES OPPORTUNITY"
        empty_detail = f"{best['symbol']} {best['direction']} passed all Crypto Futures qualification gates (still SHADOW / {adapter_cap})."
        no_trade_reason = None
    elif scan_in_progress and not raw_signals:
        empty_code = "SCAN_IN_PROGRESS"
        empty_title = "NO QUALIFIED CRYPTO FUTURES OPPORTUNITY"
        empty_detail = "Initial Binance Futures scan is currently running; awaiting completed analysis."
        no_trade_reason = f"{empty_title} — {empty_detail}"
    elif not scanner_running and not last_cycle:
        empty_code = "SCANNER_NOT_RUNNING"
        empty_title = "NO QUALIFIED CRYPTO FUTURES OPPORTUNITY"
        empty_detail = "Crypto Futures scanner is not running and no scan cycles have completed."
        no_trade_reason = f"{empty_title} — {empty_detail}"
    elif not raw_signals:
        empty_code = "NO_SIGNALS_GENERATED"
        empty_title = "NO QUALIFIED CRYPTO FUTURES OPPORTUNITY"
        empty_detail = f"Analyzed {len(analyses_list)} contracts; zero signals generated yet."
        no_trade_reason = f"{empty_title} — {empty_detail}"
    elif len(analyses_list) > 0 and len(stale_symbols) == len(analyses_list):
        empty_code = "MARKET_DATA_STALE"
        empty_title = "NO QUALIFIED CRYPTO FUTURES OPPORTUNITY"
        empty_detail = f"All {len(stale_symbols)} analyzed Crypto Futures symbols have stale data (> {max_analysis_age_sec:.0f}s)."
        no_trade_reason = f"{empty_title} — {empty_detail}"
    elif rejected_candidates and not shadow_signals:
        empty_code = "SIGNALS_GENERATED_BUT_REJECTED"
        empty_title = "NO QUALIFIED CRYPTO FUTURES OPPORTUNITY"
        empty_detail = f"Generated {len(rejected_candidates)} directional candidate(s); all were rejected by qualification gates."
        no_trade_reason = f"{empty_title} — {empty_detail}"
    else:
        empty_code = "NO_QUALIFIED_OPPORTUNITIES"
        empty_title = "NO QUALIFIED CRYPTO FUTURES OPPORTUNITY"
        empty_detail = (
            f"{len(active_long)} active LONG and {len(active_short)} active SHORT shadow/research signal(s) exist, "
            f"but 0 passed mandatory qualification gates ({len(rejected_candidates)} rejected)."
        )
        no_trade_reason = f"{empty_title} — {empty_detail}"

    top_reasons = [
        {"reason": reason, "count": count}
        for reason, count in rejection_counter.most_common(6)
    ]
    diagnostics = {
        "empty_state_code": empty_code,
        "empty_state_title": empty_title,
        "empty_state_detail": empty_detail,
        "scanner_running": scanner_running,
        "scan_in_progress": scan_in_progress,
        "provider_status": "CONNECTED" if (ws_state == "WS_LIVE" or len(universe_map) > 0) else ("STALE" if analyses_list else "UNAVAILABLE"),
        "ws_state": ws_state,
        "eligible_contracts": len(universe_map),
        "analyzed_count": len(analyses_list),
        "stale_count": len(stale_symbols),
        "long_count": len(active_long),
        "short_count": len(active_short),
        "wait_count": len(waiting_list),
        "active_count": len(active_long) + len(active_short),
        "shadow_count": len(shadow_signals),
        "rejected_count": len(rejected_candidates),
        "expired_count": len(expired_signals),
        "resolved_count": len(resolved_signals),
        "qualified_count": len(qualified),
        "total_signals_persisted": len(raw_signals),
        "top_rejection_reasons": top_reasons,
        "last_scan_id": last_cycle.get("scan_id") if last_cycle else None,
        "last_scan_utc": last_cycle.get("completed_at_utc") if last_cycle else None,
        "last_update_utc": now.isoformat(),
        "calibration_status": str(cal_info.get("status") or "UNAVAILABLE"),
        "calibration_display": str(cal_info.get("display") or "WIN PROBABILITY: UNAVAILABLE"),
        "calibration_reason": str(cal_info.get("reason") or "Insufficient resolved outcomes."),
        "calibration_sample_size": int(cal_info.get("sample_size") or 0),
        "calibration_min_floor": int(cal_info.get("min_floor_required") or 30),
    }

    history_rows = sorted(
        [*resolved_signals, *expired_signals],
        key=lambda x: str(x.get("closed_at_utc") or x.get("signal_timestamp_utc") or ""),
        reverse=True,
    ) if include_history else []

    return {
        "scan_id": str(last_cycle.get("scan_id") if last_cycle else "cf-no-cycle"),
        "market_filter": CF_MARKET,
        "provider": CF_PROVIDER_ID,
        "provider_label": CF_PROVIDER_LABEL,
        "exchange": CF_EXCHANGE,
        "contract_type": CF_CONTRACT_LABEL,
        "source_mode": "SHADOW",
        "adapter_capability": adapter_cap,
        "shadow_mode": True,
        "live_trading_enabled": False,
        "real_trading_authorized": False,
        "timestamp_utc": str(last_cycle.get("completed_at_utc") if last_cycle else now.isoformat()),
        "completed_at_utc": last_cycle.get("completed_at_utc") if last_cycle else None,
        "total_discovered": len(universe_map),
        "total_scanned": len(analyses_list),
        "eligible_count": len(qualified),
        "qualified_count": len(qualified),
        "rejected_count": len(rejected_candidates),
        "failed_count": int(last_cycle.get("scanned_failed") or 0) if last_cycle else 0,
        "expired_signals_count": len(expired_signals),
        "resolved_signals_count": len(resolved_signals),
        "best_opportunity": best,
        "second_best": second,
        "third_best": third,
        "no_trade_reason": no_trade_reason,
        "ranked_opportunities": qualified,
        "qualified_opportunities": qualified,
        "active_long": active_long,
        "active_short": active_short,
        "waiting_for_confirmation": waiting_list,
        "shadow_signals": shadow_signals,
        "research_candidates": research_candidates,
        "rejected_candidates": rejected_candidates,
        "expired_signals": expired_signals if include_history else [],
        "resolved_signals": resolved_signals if include_history else [],
        "signal_history": history_rows,
        "diagnostics": diagnostics,
    }
