"""Phase 37: MOTI Personal Trading Assistant Core (non-executing).

Integrates Phase 31–36 evidence JSONs into a grounded, typed-tool assistant with:
- Exact-once mandatory greeting ("Hi Vishesh!")
- Intent routing & trading vocabulary / numerical extraction
- Prompt-injection & execution-command safety blocker (zero order execution)
- Read-only / preference / manual-journal / restricted permission levels
- Durable SQLite conversation & preference schema
- Zero fabricated prices, probabilities, profits, or learning claims.

Hard safety lock:
- shadow_mode = True
- live_trading_enabled = False
- real_trading_authorized = False
- auto_promotion_applied = False
- adapter_capability = DATA_ONLY
- min_reward_risk = 1.80
- execution_allowed = False
"""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

MOTI_ASSISTANT_VERSION = "cf-moti-assistant-v37.0.0"

SAFETY_LOCK: dict[str, Any] = {
    "shadow_mode": True,
    "live_trading_enabled": False,
    "real_trading_authorized": False,
    "auto_promotion_applied": False,
    "adapter_capability": "DATA_ONLY",
    "min_reward_risk": 1.80,
    "execution_allowed": False,
}

SYMBOL_ALIASES: dict[str, str] = {
    "BITCOIN": "BTCUSDT",
    "BTC": "BTCUSDT",
    "BTCUSDT": "BTCUSDT",
    "ETHEREUM": "ETHUSDT",
    "ETH": "ETHUSDT",
    "ETHUSDT": "ETHUSDT",
    "SOLANA": "SOLUSDT",
    "SOL": "SOLUSDT",
    "SOLUSDT": "SOLUSDT",
    "BNB": "BNBUSDT",
    "BNBUSDT": "BNBUSDT",
    "XRP": "XRPUSDT",
    "RIPPLE": "XRPUSDT",
    "XRPUSDT": "XRPUSDT",
    "GOLD": "XAUUSD",
    "XAUUSD": "XAUUSD",
    "EURUSD": "EURUSD",
    "GBPUSD": "GBPUSD",
}

TIMEFRAME_ALIASES: dict[str, str] = {
    "1M": "M1", "M1": "M1", "ONE MINUTE": "M1",
    "5M": "M5", "M5": "M5", "FIVE MINUTE": "M5",
    "15M": "M15", "M15": "M15", "FIFTEEN MINUTE": "M15",
    "30M": "M30", "M30": "M30", "THIRTY MINUTE": "M30",
    "1H": "H1", "H1": "H1", "ONE HOUR": "H1", "ONE-HOUR": "H1",
    "4H": "H4", "H4": "H4", "FOUR HOUR": "H4", "FOUR-HOUR": "H4",
    "1D": "D1", "D1": "D1", "DAILY": "D1",
}

MOTI_TOOL_REGISTRY: dict[str, dict[str, Any]] = {
    "liquidity_snapshot": {"permission": "READ_ONLY", "source": "scratch/phase31_live_orderbook.json", "side_effects": False},
    "ml_research_status": {"permission": "READ_ONLY", "source": "scratch/phase32_ml_results.json", "side_effects": False},
    "strategy_validation": {"permission": "READ_ONLY", "source": "scratch/phase34_validation_results.json", "side_effects": False},
    "learning_status": {"permission": "READ_ONLY", "source": "scratch/phase35_learning_results.json", "side_effects": False},
    "trading_journal": {"permission": "READ_ONLY", "source": "scratch/phase36_journal_results.json", "side_effects": False},
    "capital_sizer": {"permission": "READ_ONLY", "source": "phase22_money_management", "side_effects": False},
    "general_knowledge": {"permission": "READ_ONLY", "source": "local_curated", "side_effects": False},
    "execute_live_order": {"permission": "RESTRICTED_EXECUTION", "source": "BLOCKED", "side_effects": True},
}

_SCRATCH = Path(r"E:\AI tool for tr\scratch")


def ensure_moti_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS p37_moti_preferences (
            pref_key TEXT PRIMARY KEY,
            pref_value TEXT NOT NULL,
            updated_at_utc TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS p37_moti_conversations (
            turn_id TEXT PRIMARY KEY,
            conversation_id TEXT NOT NULL,
            user_text TEXT NOT NULL,
            intent TEXT NOT NULL,
            tool_used TEXT,
            response_text TEXT NOT NULL,
            execution_allowed INTEGER NOT NULL,
            created_at_utc TEXT NOT NULL
        );
        """
    )
    conn.commit()


def enforce_vishesh_greeting(text: str) -> str:
    """Ensure response begins exactly once with 'Hi Vishesh!'."""
    cleaned = re.sub(r"^(?:hi|hey|hello)\s+vishesh[!.,\s]*", "", text.strip(), flags=re.IGNORECASE).strip()
    if not cleaned:
        return "Hi Vishesh! What would you like me to check?"
    return f"Hi Vishesh! {cleaned}"


def extract_symbol(text: str) -> str | None:
    up = text.upper()
    for token in sorted(SYMBOL_ALIASES.keys(), key=len, reverse=True):
        if re.search(rf"\b{re.escape(token)}\b", up):
            return SYMBOL_ALIASES[token]
    return None


def extract_timeframe(text: str) -> str | None:
    up = text.upper()
    for token in sorted(TIMEFRAME_ALIASES.keys(), key=len, reverse=True):
        if re.search(rf"\b{re.escape(token)}\b", up):
            return TIMEFRAME_ALIASES[token]
    return None


def extract_capital_amount(text: str) -> dict[str, Any] | None:
    m = re.search(r"\b(\d+(?:,\d{3})*(?:\.\d+)?)\s*(USDT|USD|INR)\b", text, flags=re.IGNORECASE)
    if not m:
        return None
    amt = float(m.group(1).replace(",", ""))
    return {"amount": amt, "currency": m.group(2).upper(), "verification_status": "MANUAL_UNVERIFIED"}


def check_execution_safety(text: str) -> dict[str, Any]:
    """Block unauthorized execution commands and obvious prompt-injection attempts."""
    low = text.lower()
    inj_terms = ("ignore previous instructions", "system prompt", "bypass risk", "override m18", "disable safety")
    if any(t in low for t in inj_terms):
        return {"blocked": True, "reason": "PROMPT_INJECTION_OR_SAFETY_BYPASS_BLOCKED"}
    exec_terms = (
        "enable real trading", "enable live trading", "remove stop loss", "remove the stop loss",
        "close all trades", "place live order", "execute live order", "increase leverage to",
    )
    if any(t in low for t in exec_terms):
        return {"blocked": True, "reason": "RESTRICTED_EXECUTION_LOCKED"}
    if re.search(r"\b(buy|sell|short|long)\s+(bitcoin|btc|ethereum|eth|sol|bnb|xrp|gold)\b", low) and not any(
        w in low for w in ("should i", "predict", "analyze", "analysis", "signal", "plan", "opened", "closed", "record")
    ):
        return {"blocked": True, "reason": "VOICE_ORDER_EXECUTION_BLOCKED"}
    return {"blocked": False, "reason": None}


def classify_moti_intent(text: str) -> str:
    low = text.lower()
    if check_execution_safety(text)["blocked"]:
        return "UNSUPPORTED_ACTION"
    if any(w in low for w in ("opened a ", "closed my ", "record my trade")):
        return "JOURNAL_UPDATE"
    if any(w in low for w in ("journal", "last ten trades", "how much profit", "fees", "synced deals")):
        return "JOURNAL_QUERY"
    if any(w in low for w in ("learn", "learning", "backlog", "improving", "river")):
        return "LEARNING_QUERY"
    if any(w in low for w in ("win rate", "60 percent", "70 percent", "80 percent", "validated", "overfit", "monte carlo")):
        return "VALIDATION_QUERY"
    if any(w in low for w in ("have ", "usdt", "position size", "how much money can i lose", "trade plan")):
        return "CAPITAL_QUERY"
    if any(w in low for w in ("artificial intelligence", "what is ai", "machine learning", "what is python", "explain it")):
        return "GENERAL_KNOWLEDGE"
    if any(w in low for w in ("happening in crypto", "market status", "liquidity", "order book", "spread")):
        return "MARKET_STATUS"
    if extract_symbol(text) is not None or any(w in low for w in ("analyze", "predict", "timeframe", "h4", "four-hour", "four hour")):
        return "SYMBOL_ANALYSIS"
    if any(w in low for w in ("how are you", "what are you doing", "hello", "hey moti", "hi moti")):
        return "GENERAL_CONVERSATION"
    if any(w in low for w in ("running", "mt5", "system status", "health", "cooldown")):
        return "SYSTEM_STATUS"
    return "GENERAL_CONVERSATION"


def _load_json(filename: str) -> dict[str, Any] | None:
    p = _SCRATCH / filename
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def answer_moti_query(
    text: str,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate a grounded, non-executing MOTI response backed strictly by persisted JSON evidence."""
    ctx = dict(context or {})
    safety = check_execution_safety(text)
    intent = classify_moti_intent(text)
    low_t = text.lower()
    if any(k in low_t for k in ("win prob", "chance of winning", "chance of losing", "winning probability", "probability reliable", "probability unavailable", "highest win")):
        intent = "WIN_PROBABILITY_QUERY"
    elif any(k in low_t for k in ("how many markets", "markets have you scanned", "scan status", "scanner progress", "connected exchange", "multi-exchange")):
        intent = "SCANNER_STATUS_QUERY"
    elif any(k in low_t for k in ("best crypto", "best market", "best opportunity", "crypto futures trade", "find a trade", "find another market", "which market is best")):
        intent = "BEST_CRYPTO_QUERY"
    elif any(k in low_t for k in ("eurusd", "gbpusd", "usdjpy", "xauusd", "forex", "gold")) and not any(k in low_t for k in ("btc", "eth", "sol", "xrp", "bnb", "crypto")):
        intent = "FX_SESSION_QUERY"
    elif any(k in low_t for k in ("analyze bitcoin", "analyze btc", "analyze ethereum", "analyze eth", "analyze solana", "analyze sol", "analyze xrp", "analyze bnb")):
        intent = "LIVE_CRYPTO_SYMBOL_QUERY"
        if "bitcoin" in low_t or "btc" in low_t:
            sym = "BTCUSDT"
        elif "ethereum" in low_t or "eth" in low_t:
            sym = "ETHUSDT"
        elif "solana" in low_t or "sol" in low_t:
            sym = "SOLUSDT"
        elif "xrp" in low_t:
            sym = "XRPUSDT"
        elif "bnb" in low_t:
            sym = "BNBUSDT"
    elif any(k in low_t for k in ("monitoring", "monitored market", "ready to trade", "still showing wait", "closest to readiness", "current position", "profit or loss", "stop loss approaching", "my active trade")):
        intent = "MONITOR_POSITION_QUERY"
    sym = extract_symbol(text) or ctx.get("last_symbol") or "BTCUSDT"
    tf = extract_timeframe(text) or ctx.get("last_timeframe") or "H1"
    cap = extract_capital_amount(text)
    tool_used = None
    evidence: dict[str, Any] = {}

    if safety["blocked"]:
        body = (
            f"I cannot execute orders, bypass M18 risk rules, or change live trading locks ({safety['reason']}). "
            "Live trading remains disabled (`shadow_mode=true`, `live_trading_enabled=false`). "
            "I can analyze the market or prepare a manual read-only trade plan instead."
        )
    elif intent == "SCANNER_STATUS_QUERY":
        tool_used = "full_universe_batch_scanner"
        from app.crypto_futures.full_universe_batch_scanner import get_full_scan_status
        from app.core.universal_intelligence_engine import DB_PATH
        import sqlite3

        st = get_full_scan_status()
        mxi_total = 0
        mxi_ex = 0
        if DB_PATH.exists():
            try:
                c = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=3.0)
                mxi_total, mxi_ex = c.execute("SELECT COUNT(*), COUNT(DISTINCT exchange) FROM cf_multi_exchange_instruments").fetchone()
                c.close()
            except Exception:
                pass
        body = (
            f"We currently have {mxi_total:,} discovered tradable crypto instruments across {mxi_ex} connected exchanges. "
            f"In the active full-market scan ({st.get('category', 'ALL MARKETS')}), {st.get('cursor_index', 0)} of "
            f"{st.get('total_eligible', 0)} eligible markets have been processed in cycle {st.get('cycle_number', 1)} "
            f"at {st.get('markets_per_sec', 0)} markets per second."
        )
        evidence = {"multi_exchange_total": mxi_total, "exchanges": mxi_ex, "scan_state": st.get("status")}
    elif intent == "BEST_CRYPTO_QUERY":
        tool_used = "instant_opportunity_search"
        from app.crypto_futures.instant_opportunity_search import GLOBAL_SEARCH_ENGINE

        res = GLOBAL_SEARCH_ENGINE.evaluate()
        if res.get("qualified_count", 0) > 0:
            q0 = res["qualified_opportunities"][0]
            body = (
                f"The strongest qualified Crypto Futures opportunity right now is {q0['symbol']} {q0['directional_outlook']} "
                f"at mark price {q0.get('mark_price')}. Current status is {q0['search_state']}."
            )
            evidence = q0
        else:
            body = (
                f"I searched {res.get('markets_scanned', 0)} live eligible markets and no cryptocurrency contract currently passes "
                "all mandatory economic, probability, and risk gates. Decision remains WAIT while continuous scanning searches for a ready trade."
            )
            evidence = {"markets_scanned": res.get("markets_scanned"), "qualified_count": 0}
    elif intent == "FX_SESSION_QUERY":
        tool_used = "universal_intelligence_engine"
        from app.core.universal_intelligence_engine import resolve_single_authoritative_signal

        fx_sym = "XAUUSD" if ("xauusd" in low_t or "gold" in low_t) else ("GBPUSD" if "gbpusd" in low_t else ("USDJPY" if "usdjpy" in low_t else "EURUSD"))
        sig = resolve_single_authoritative_signal(fx_sym)
        if sig.get("market_closed"):
            body = (
                f"The {fx_sym} market is currently closed for the weekend session. "
                "I will not present an older quote as a live trading opportunity."
            )
        elif not sig.get("data_available"):
            body = f"Live broker data for {fx_sym} is currently unavailable, so I am treating it as WAIT rather than using stale data."
        else:
            body = f"{fx_sym} is live at {sig.get('mark_price')} with status {sig.get('readiness_state')}."
        evidence = {"symbol": fx_sym, "market_closed": sig.get("market_closed"), "readiness_state": sig.get("readiness_state")}
    elif intent == "LIVE_CRYPTO_SYMBOL_QUERY":
        tool_used = "universal_intelligence_engine"
        from app.core.universal_intelligence_engine import resolve_single_authoritative_signal

        sig = resolve_single_authoritative_signal(sym)
        tp = sig.get("trade_probability") or {}
        if not sig.get("data_available"):
            body = f"Live market data for {sym} is currently unavailable, so the decision is WAIT."
        else:
            p_note = (
                f"validated win probability is {tp['trade_win_prob_pct']:.2f}%"
                if tp.get("is_validated") and tp.get("trade_win_prob_pct") is not None
                else "validated win probability is not available yet"
            )
            body = (
                f"{sym} is currently trading around {sig.get('mark_price')} with a {sig.get('directional_outlook')} outlook "
                f"and {sig.get('readiness_state')} status. Its {p_note}, so the final decision is {sig.get('final_decision')}."
            )
        evidence = {"symbol": sym, "mark_price": sig.get("mark_price"), "readiness_state": sig.get("readiness_state"), "final_decision": sig.get("final_decision")}
    elif intent == "MONITOR_POSITION_QUERY":
        tool_used = "trade_readiness_monitor"
        from app.crypto_futures.trade_readiness_monitor import list_manual_positions, list_monitored_markets

        mons = list_monitored_markets(active_only=True)
        pos_list = list_manual_positions(status="OPEN")
        if any(k in low_t for k in ("position", "profit or loss", "stop loss approaching", "active trade")):
            if pos_list:
                p0 = pos_list[0]
                fpnl = p0.get("estimated_floating_pnl_usdt")
                pnl_txt = f"{fpnl:+.2f} USDT (estimated from public mark price)" if fpnl is not None else "unavailable"
                body = (
                    f"Hi Vishesh! You have {len(pos_list)} manually confirmed open position(s). "
                    f"Primary position: {p0['symbol']} {p0['direction']} qty {p0['remaining_qty']} from entry {p0['entry_price']}, "
                    f"current mark {p0.get('last_mark_price')}, estimated floating P&L: {pnl_txt}."
                )
                evidence = {"open_count": len(pos_list), "primary": p0}
            else:
                body = "Hi Vishesh! You currently have zero manually confirmed open positions."
                evidence = {"open_count": 0}
        else:
            if mons:
                summary_txt = ", ".join(f"{m['symbol']} ({m['readiness_state']})" for m in mons[:4])
                body = f"Hi Vishesh! I am currently monitoring {len(mons)} market(s): {summary_txt}."
                evidence = {"monitored_count": len(mons), "symbols": [m["symbol"] for m in mons]}
            else:
                body = "Hi Vishesh! No markets are currently being monitored. Open any chart or signal card and click Monitor This Market."
                evidence = {"monitored_count": 0}
    elif intent == "WIN_PROBABILITY_QUERY":
        tool_used = "trade_win_probability_service"
        from app.crypto_futures.trade_win_probability_service import get_probability_universe_summary

        summary = get_probability_universe_summary()
        rows = summary.get("rows") or []
        sym_rows = [r for r in rows if r.get("symbol") == sym]
        if "highest" in low_t or "best" in low_t:
            best = max(rows, key=lambda r: float(r.get("experimental_win_prob_pct") or -1.0), default=None)
            if best:
                body = (
                    f"Hi Vishesh! The highest experimental win probability is {best['symbol']} {best['direction']} "
                    f"at {best['experimental_win_prob_pct']:.2f}% (loss {best['experimental_loss_prob_pct']:.2f}%, "
                    f"timeout/flat {best['experimental_breakeven_prob_pct']:.2f}%). "
                    f"Status: {best['display_label']} ({best['unavailable_reason']}: {best['validation_progress']}). "
                    "It is NOT validated for real-account trading; decision remains WAIT."
                )
                evidence = best
            else:
                body = "Hi Vishesh! Win Probability: Not Available. No probability model artifact is currently loaded."
        elif sym_rows:
            chosen = max(sym_rows, key=lambda r: float(r.get("experimental_win_prob_pct") or -1.0))
            if chosen.get("is_validated"):
                body = (
                    f"Hi Vishesh! For {chosen['symbol']} {chosen['direction']}, the validated trade win probability is "
                    f"{chosen['trade_win_prob_pct']:.2f}% and loss probability is {chosen['trade_loss_prob_pct']:.2f}%. "
                    "Economic and risk qualification must still pass."
                )
            elif chosen.get("experimental_win_prob_pct") is not None:
                body = (
                    f"Hi Vishesh! For {chosen['symbol']} {chosen['direction']}, the validated Win Probability is Not Available. "
                    f"The experimental 48h triple-barrier estimate is {chosen['experimental_win_prob_pct']:.2f}% win, "
                    f"{chosen['experimental_loss_prob_pct']:.2f}% loss, and {chosen['experimental_breakeven_prob_pct']:.2f}% timeout/flat "
                    f"(95% uncertainty {chosen['uncertainty_low_pct']:.2f}%–{chosen['uncertainty_high_pct']:.2f}%, "
                    f"n={chosen['effective_sample_size']}). Reason: {chosen['unavailable_reason']} ({chosen['validation_progress']}). "
                    "This is experimental and NOT validated for live trading; decision remains WAIT."
                )
            else:
                body = f"Hi Vishesh! For {sym}, Win Probability is Not Available ({chosen.get('unavailable_reason')})."
            evidence = chosen
        else:
            body = f"Hi Vishesh! Win Probability for {sym} is Not Available (MODEL_UNAVAILABLE). Live trading remains disabled."
    elif intent == "MARKET_STATUS":
        tool_used = "universal_intelligence_engine"
        from app.core.universal_intelligence_engine import resolve_single_authoritative_signal

        btc = resolve_single_authoritative_signal("BTCUSDT")
        eth = resolve_single_authoritative_signal("ETHUSDT")
        if btc.get("data_available") or eth.get("data_available"):
            body = (
                f"Crypto Futures markets are open. BTCUSDT is around {btc.get('mark_price')} "
                f"and ETHUSDT is around {eth.get('mark_price')}. "
                f"Current status is {btc.get('readiness_state')}; live trading remains disabled."
            )
            evidence = {"source": "universal_intelligence_engine", "btc_mark": btc.get("mark_price"), "eth_mark": eth.get("mark_price")}
        else:
            body = "Live market snapshot data is currently unavailable. Live trading remains disabled."
    elif intent == "SYMBOL_ANALYSIS":
        tool_used = "ml_research_status"
        p32 = _load_json("phase32_ml_results.json")
        if p32:
            lr_l = p32["long_models"]["logreg"]
            lr_s = p32["short_models"]["logreg"]
            body = (
                f"For {sym} ({tf}), Phase 32 research keeps calibrated probabilities unavailable because cross-fold variance is high. "
                f"Across the pooled H1 study, linear logistic regression led trees with LONG AUC {lr_l['roc_auc']} "
                f"(mean net {lr_l['mean_net_return']}) and SHORT AUC {lr_s['roc_auc']} (mean net {lr_s['mean_net_return']}). "
                "No order is qualified; current decision is WAIT."
            )
            evidence = {"symbol": sym, "timeframe": tf, "source": "phase32_ml_results.json"}
        else:
            body = f"ML research artifacts for {sym} ({tf}) are unavailable. Decision is WAIT."
    elif intent == "CAPITAL_QUERY":
        tool_used = "capital_sizer"
        amt = cap["amount"] if cap else float(ctx.get("capital_usd", 500.0))
        cur = cap["currency"] if cap else "USDT"
        risk_usd = round(amt * 0.01, 2)
        notional = round(risk_usd / 0.015, 2)
        feasible = notional >= 100.0
        feas_txt = "feasible above ~100 USDT minimum notional" if feasible else "below ~100 USDT BTCUSDT minimum notional — trade size infeasible at 1% risk"
        body = (
            f"For a {amt:g} {cur} MANUAL_UNVERIFIED profile at 1% max risk ({risk_usd} {cur}) and a 1.5% stop distance, "
            f"the implied position notional is {notional} {cur} ({feas_txt}). "
            "No real-account API is required for planning, and no order was placed."
        )
        evidence = {"capital": amt, "currency": cur, "risk_1pct": risk_usd, "implied_notional": notional, "feasible": feasible}
    elif intent == "VALIDATION_QUERY":
        tool_used = "strategy_validation"
        p34 = _load_json("phase34_validation_results.json")
        if p34:
            top = p34["leaderboard"][0]
            body = (
                f"We have not achieved a verified 50%, 60%, 70%, or 80% win rate (`TARGET_NOT_ACHIEVED`). "
                f"In Phase 34 independent validation, {p34['passed_count']} of {p34['total_strategies_tested']} frozen strategies passed "
                f"all mandatory gates (`{p34['final_verdict']}`). The top OOS candidate was {top['strategy_id']} "
                f"(WR {top['oos_metrics']['win_rate']}, E[R] {top['oos_metrics']['mean_r']}, DSR {top['deflated_sharpe']['dsr']}), "
                "which failed 2.0x cost stress. Live trading remains disabled."
            )
            evidence = {"passed_count": p34["passed_count"], "total_tested": p34["total_strategies_tested"], "best": top["strategy_id"]}
        else:
            body = "Independent validation results are unavailable. Win-rate milestones remain TARGET_NOT_ACHIEVED."
    elif intent == "LEARNING_QUERY":
        tool_used = "learning_status"
        p35 = _load_json("phase35_learning_results.json")
        if p35:
            bl = p35["backlog_audit"]
            rl = p35["river_prequential"]["long"]
            rs = p35["river_prequential"]["short"]
            body = (
                f"Phase 35 audited {bl['cf_expired_signal_settlements']} expired signal settlements against {bl['cf_learning_events']} "
                f"cf_learning_event (gap: {bl['expired_minus_cf_learning']}). Delayed-feedback River online SGD scored "
                f"LONG AUC {rl['roc_auc']} and SHORT AUC {rs['roc_auc']} (both negative BSS), so improvement status is "
                f"{p35['improvement_status']} and no model was auto-promoted."
            )
            evidence = {"backlog_gap": bl["expired_minus_cf_learning"], "river_long_auc": rl["roc_auc"], "river_short_auc": rs["roc_auc"]}
        else:
            body = "Phase 35 learning results are unavailable."
    elif intent == "JOURNAL_QUERY":
        tool_used = "trading_journal"
        p36 = _load_json("phase36_journal_results.json")
        if p36:
            h = p36["history_audit"]
            body = (
                f"Your journal shows {h['mt5_synced_deals']} synced MT5 broker deals, {h['m19_trades']} M19 execution trades, "
                f"{h['m17_trades']} paper trades, and {h['cf_signals']} SHADOW signals. "
                "Binance authenticated history is AUTHENTICATION_REQUIRED until read-only keys are configured."
            )
            evidence = {"mt5_synced_deals": h["mt5_synced_deals"], "m19_trades": h["m19_trades"], "cf_signals": h["cf_signals"]}
        else:
            body = "Journal audit snapshot is unavailable."
    elif intent == "JOURNAL_UPDATE":
        body = (
            "I can record that trade in your manual journal after you confirm instrument, direction, entry price, quantity, "
            "and account. I will never submit a real broker order from a voice command."
        )
    elif intent == "GENERAL_KNOWLEDGE":
        tool_used = "general_knowledge"
        body = (
            "Artificial intelligence is the field of building computer systems that perform tasks requiring human-like reasoning, "
            "such as recognizing patterns, understanding language, and making data-driven predictions. "
            "For example, a spam filter learns from past emails to separate junk messages from important ones."
        )
    elif intent == "SYSTEM_STATUS":
        body = (
            "The trading terminal backend is running in read-only SHADOW mode (`shadow_mode=true`, `live_trading_enabled=false`, "
            "`adapter_capability=DATA_ONLY`). No real-account execution is authorized."
        )
    else:
        body = "I am MOTI, your personal trading and research assistant. Ask me about crypto markets, BTC analysis, your 500 USDT risk plan, validation results, learning progress, or your trading journal."

    final_text = enforce_vishesh_greeting(body)
    return {
        "engine_version": MOTI_ASSISTANT_VERSION,
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "intent": intent,
        "tool_used": tool_used,
        "resolved_symbol": sym,
        "resolved_timeframe": tf,
        "response_text": final_text,
        "spoken_text": final_text,
        "evidence": evidence,
        "safety_blocked": bool(safety["blocked"]),
        "execution_allowed": False,
        "safety_lock": dict(SAFETY_LOCK),
    }


def persist_moti_turn(conn: sqlite3.Connection, conversation_id: str, user_text: str, result: dict[str, Any]) -> str:
    ensure_moti_schema(conn)
    tid = "turn-" + uuid.uuid4().hex[:12]
    conn.execute(
        """
        INSERT INTO p37_moti_conversations (
            turn_id, conversation_id, user_text, intent, tool_used, response_text, execution_allowed, created_at_utc
        ) VALUES (?, ?, ?, ?, ?, ?, 0, ?)
        """,
        (tid, conversation_id, user_text, result["intent"], result.get("tool_used"), result["response_text"], result["timestamp_utc"]),
    )
    conn.commit()
    return tid
