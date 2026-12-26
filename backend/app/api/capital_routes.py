"""Read-only planning profiles and account snapshots; no order endpoints."""

from datetime import UTC, datetime
import math

from fastapi import APIRouter, Request
from starlette.concurrency import run_in_threadpool

from app.core.capital_profiles import CapitalProfile, Venue, profile_view, save_profile
from app.core.money_management_engine import (
    SizingPreviewRequest,
    calculate_personalized_sizing,
    evaluate_win_rate_milestones,
)
from app.core.capital_protection_engine import (
    PROTECTION_VERSION,
    count_consecutive_losses,
    evaluate_protection_state,
    get_kill_switch_state,
)
from app.core.trade_management_engine import evaluate_position_management
from app.core.cross_market_engine import CROSS_MARKET_VERSION, SECTOR_MAP_V1, classify_systemic_risk
from app.core.alpha_discovery_engine import ALPHA_ENGINE_VERSION, ensure_alpha_schema
from app.core.strategy_tournament_engine import TOURNAMENT_VERSION, ensure_tournament_schema
from app.core.smart_execution_engine import SMART_EXEC_VERSION, analyze_order_book, estimate_depth_walk_slippage
from app.core.directional_ml_engine import (
    DIRECTIONAL_ML_VERSION,
    SAFETY_LOCK as ML_SAFETY_LOCK,
    build_causal_features,
    build_prediction_contract,
    compute_prediction_uncertainty,
    format_moti_ml_summary,
    govern_calibrated_probability,
)
from app.core.independent_validation_engine import (
    INDEP_VALIDATION_VERSION,
    SAFETY_LOCK as VAL_SAFETY_LOCK,
)
from app.core.prospective_learning_engine import (
    PROSPECTIVE_LEARNING_VERSION,
    SAFETY_LOCK as LEARN_SAFETY_LOCK,
)
from app.core.trading_journal_engine import (
    TRADING_JOURNAL_VERSION,
    SAFETY_LOCK as JOURNAL_SAFETY_LOCK,
    create_manual_account,
    ensure_journal_schema,
    format_moti_journal_summary,
    record_manual_trade,
)
from app.core.moti_assistant_core import (
    MOTI_ASSISTANT_VERSION,
    MOTI_TOOL_REGISTRY,
    SAFETY_LOCK as MOTI_SAFETY_LOCK,
    answer_moti_query,
    persist_moti_turn,
)
from app.core.master_reliability_controller import (
    RELIABILITY_VERSION,
    SAFETY_LOCK as REL_SAFETY_LOCK,
)
from app.core.qualified_demo_campaign_engine import (
    DEMO_CAMPAIGN_VERSION,
    SAFETY_LOCK as DEMO_SAFETY_LOCK,
)
from app.core.final_acceptance_engine import (
    FINAL_ACCEPTANCE_VERSION,
    SAFETY_LOCK as ACC_SAFETY_LOCK,
)

router = APIRouter(prefix="/api/v1/capital", tags=["Personal Capital"])


def _view(services, venue):
    return profile_view(
        services.sqlite, venue,
        getattr(getattr(services, "risk_engine", None), "settings", None),
        getattr(getattr(services, "risk_authority", None), "config", None),
    )


@router.get("/{venue}/profile")
def get_profile(venue: Venue, request: Request):
    return _view(request.app.state.services, venue)


@router.put("/{venue}/profile")
def put_profile(venue: Venue, payload: CapitalProfile, request: Request):
    services = request.app.state.services
    save_profile(services.sqlite, venue, payload)
    return _view(services, venue)


@router.get("/{venue}/broker")
async def get_broker_snapshot(venue: Venue, request: Request):
    """Read the currently connected account without adopting it as a profile."""
    services = request.app.state.services
    result = {"venue": venue, "source": "BROKER_READ_ONLY", "execution_allowed": False,
              "status": "UNAVAILABLE", "observed_at_utc": None}
    try:
        if venue == "MT5":
            acct = await run_in_threadpool(services.mt5.get_account_info)
            if not acct:
                return result
            fields = {"balance": acct.get("balance"), "equity": acct.get("equity"),
                      "available_margin": acct.get("margin_free"), "used_margin": acct.get("margin")}
            currency, environment = acct.get("currency"), acct.get("trade_mode")
        else:
            orch = getattr(services, "exchange_execution", None)
            if orch is None:
                return result
            acct = await orch.adapter(orch.parse_venue(venue)).fetch_account()
            if not acct.connected:
                return result
            fields = {"balance": acct.total_balance, "equity": acct.margin_balance,
                      "available_margin": acct.available_balance, "used_margin": acct.used_margin}
            currency, environment = acct.currency, acct.environment
        if not currency or not environment or any(
            value is None or not math.isfinite(float(value)) for value in fields.values()
        ):
            return result
        result.update(fields, currency=currency, environment=environment,
                      observed_at_utc=datetime.now(UTC).isoformat(), status="CONNECTED")
    except Exception:
        # Never return broker exceptions which could include authenticated request details.
        return result
    return result


@router.post("/size-preview")
async def post_size_preview(payload: SizingPreviewRequest):
    """Non-executing capital-aware position sizing preview (pure Decimal math, ~0.05ms)."""
    return calculate_personalized_sizing(payload)


class UniverseCapitalRequest(CapitalProfile):
    max_rows: int = 25


def _infer_min_notional(symbol: str) -> str:
    if symbol == "BTCUSDT":
        return "100"
    if symbol == "ETHUSDT":
        return "20"
    return "5"


def _evaluate_universe_rows(
    rows: list[dict],
    qualified_signal_by_symbol: dict[str, dict],
    *,
    bal: "Decimal",
    risk_pct_display: str,
    risk_pct: "Decimal",
    max_lev: int,
    max_rows: int,
    now_ts: float,
    currency: str,
    open_exposures: list | None = None,
    corr_matrix: dict[tuple[str, str], float] | None = None,
) -> dict:
    """Pure deterministic universe evaluation with dynamic costs, net R:R >= 1.80 & correlation guard."""
    from decimal import Decimal, ROUND_DOWN
    from app.crypto_futures.correlation_guard import evaluate_correlated_exposure
    from app.crypto_futures.dynamic_cost_engine import TradeCostInput, evaluate_dynamic_trade_costs

    t0 = datetime.now(UTC)
    risk_budget = bal * risk_pct
    sl_pct = Decimal("0.02")
    tp_pct = Decimal("0.044")  # 1:2.20 nominal before costs
    open_exp = list(open_exposures or [])
    cmat = dict(corr_matrix or {})

    feasible_count = 0
    fresh_count = 0
    fresh_feasible_count = 0
    qualified_count = 0
    net_rr_rejected_count = 0
    corr_blocked_count = 0
    evaluated: list[dict] = []

    for r in rows:
        sym = str(r["symbol"])
        px = Decimal(str(r["mark_price"]))
        if px <= 0:
            continue
        ts_str = str(r.get("analyzed_at_utc") or "")
        age_sec = None
        is_fresh = False
        try:
            age_sec = max(0.0, now_ts - datetime.fromisoformat(ts_str.replace("Z", "+00:00")).timestamp())
            is_fresh = age_sec <= 360.0
        except Exception:
            pass
        if is_fresh:
            fresh_count += 1

        q_sig = qualified_signal_by_symbol.get(sym)
        raw_dir = str((q_sig or {}).get("direction") or r.get("top_direction") or "LONG").upper()
        eval_dir = raw_dir if raw_dir in ("LONG", "SHORT") else "LONG"
        sl_price = (px * (Decimal("1") - sl_pct)) if eval_dir == "LONG" else (px * (Decimal("1") + sl_pct))
        tp_price = (px * (Decimal("1") + tp_pct)) if eval_dir == "LONG" else (px * (Decimal("1") - tp_pct))
        spread_bps = Decimal(str(r["spread_bps"])) if r.get("spread_bps") is not None else Decimal("2.0")
        funding_bps = Decimal(str(r["funding_rate_bps"])) if r.get("funding_rate_bps") is not None else Decimal("1.0")
        if spread_bps < 0:
            spread_bps = Decimal("0")

        dyn_cost = evaluate_dynamic_trade_costs(
            TradeCostInput(
                direction=eval_dir,
                entry_price=px,
                stop_loss=sl_price,
                take_profit=tp_price,
                spread_bps=spread_bps,
                funding_bps_per_8h=funding_bps,
                expected_hold_hours=Decimal("24.0"),
                entry_is_limit=False,
                validated_win_prob=None,
            )
        )
        net_rr_ok = bool(dyn_cost["passes_min_net_rr_1_80"])
        sl_total_cost_pct = Decimal(str(dyn_cost["sl_total_cost_bps"])) / Decimal("10000")
        tp_total_cost_pct = Decimal(str(dyn_cost["tp_total_cost_bps"])) / Decimal("10000")

        min_notional = Decimal(_infer_min_notional(sym))
        loss_per_unit = px * (sl_pct + sl_total_cost_pct)
        raw_qty = risk_budget / loss_per_unit if loss_per_unit > 0 else Decimal("0")
        notional = raw_qty * px
        margin = notional / Decimal(str(max_lev))
        size_ok = notional >= min_notional and margin <= bal and raw_qty > 0
        if size_ok:
            feasible_count += 1
        if is_fresh and size_ok:
            fresh_feasible_count += 1

        corr_eval = evaluate_correlated_exposure(
            candidate_symbol=sym,
            candidate_direction=eval_dir,
            candidate_risk_pct=float(risk_pct * Decimal("100")),
            open_positions=open_exp,
            corr_matrix=cmat,
        )
        corr_ok = bool(corr_eval["allowed"])

        from app.crypto_futures.trade_win_probability_service import evaluate_trade_win_probability

        prob_contract = evaluate_trade_win_probability(
            symbol=sym,
            direction=eval_dir,
            is_fresh=is_fresh,
            strategy_validated=False,
            historical_strategy_win_rate_pct=None,
            historical_sample_size=None,
            breakeven_required_prob_pct=float(dyn_cost["breakeven_win_prob"]) * 100.0,
            net_rr=float(dyn_cost["net_rr"]),
        )

        is_qualified = bool(is_fresh and size_ok and q_sig is not None and net_rr_ok and corr_ok)
        if q_sig is not None and not net_rr_ok:
            net_rr_rejected_count += 1
        if q_sig is not None and not corr_ok:
            corr_blocked_count += 1

        if is_qualified:
            qualified_count += 1
            q_dir = str(q_sig.get("direction") or "").upper()
            final_dec = "BUY" if q_dir == "LONG" else "SELL" if q_dir == "SHORT" else "WAIT"
            reason = f"Passed dynamic qualification ({q_sig.get('strategy_id')}, net R:R={dyn_cost['net_rr']})."
        elif not is_fresh:
            final_dec = "WAIT"
            reason = f"Stale analysis ({round(age_sec, 0) if age_sec is not None else '?'}s old > 360s limit)."
        elif not size_ok:
            final_dec = "WAIT"
            reason = f"Below min notional ({min_notional} USDT) at {risk_pct_display}% risk."
        elif q_sig is not None and not net_rr_ok:
            final_dec = "WAIT"
            reason = f"Dynamic net R:R {dyn_cost['net_rr']} below 1.80 minimum after costs."
        elif q_sig is not None and not corr_ok:
            final_dec = "WAIT"
            reason = f"Blocked by portfolio correlation guard ({', '.join(corr_eval['rejection_reasons'])})."
        else:
            final_dec = "WAIT"
            reason = "Strategy validation & probability calibration pending (LEVEL 2 SHADOW)."

        if len(evaluated) < max(1, min(100, int(max_rows))):
            est_loss = (raw_qty * loss_per_unit).quantize(Decimal("0.0001"), rounding=ROUND_DOWN) if size_ok else Decimal("0")
            est_profit = (raw_qty * px * (tp_pct - tp_total_cost_pct)).quantize(Decimal("0.0001"), rounding=ROUND_DOWN) if size_ok else Decimal("0")
            evaluated.append({
                "symbol": sym,
                "mark_price": float(px),
                "liquidity_tier": r.get("liquidity_tier"),
                "liquidity_score": round(float(r.get("liquidity_score") or 0.0), 2),
                "spread_bps": round(float(r["spread_bps"]), 3) if r.get("spread_bps") is not None else None,
                "funding_rate_bps": round(float(funding_bps), 3),
                "market_regime": r.get("market_regime"),
                "mtf_alignment": r.get("mtf_alignment"),
                "top_direction": r.get("top_direction"),
                "top_rank_score": round(float(r.get("top_rank_score") or 0.0), 2),
                "analysis_age_sec": round(age_sec, 1) if age_sec is not None else None,
                "is_fresh": is_fresh,
                "size_status": "SIZE_FEASIBLE" if size_ok else "CAPITAL_INSUFFICIENT",
                "fresh_and_feasible": bool(is_fresh and size_ok),
                "est_qty": str(raw_qty.quantize(Decimal("0.0001"), rounding=ROUND_DOWN)) if size_ok else "0",
                "est_margin": str(margin.quantize(Decimal("0.0001"), rounding=ROUND_DOWN)) if size_ok else "0",
                "est_loss_at_sl": str(est_loss),
                "est_profit_at_tp": str(est_profit),
                "min_notional": str(min_notional),
                "net_rr": dyn_cost["net_rr"],
                "tp_total_cost_bps": dyn_cost["tp_total_cost_bps"],
                "sl_total_cost_bps": dyn_cost["sl_total_cost_bps"],
                "breakeven_win_prob": dyn_cost["breakeven_win_prob"],
                "expected_net_value_r": dyn_cost["expected_net_value_r"],
                "expected_value_status": dyn_cost["expected_value_status"],
                "trade_probability": prob_contract,
                "correlation_allowed": corr_ok,
                "correlation_reasons": corr_eval["rejection_reasons"],
                "final_decision": final_dec,
                "reason": reason,
            })

    top_dec = "WAIT"
    top_reason = "WAIT — No qualified opportunity for your available capital (independent validation & probability calibration pending)."
    if qualified_count > 0:
        first_q = next((x for x in evaluated if x["final_decision"] in ("BUY", "SELL")), None)
        if first_q is not None:
            top_dec = first_q["final_decision"]
            top_reason = f"{top_dec} candidate passed dynamic qualification: {first_q['symbol']}."

    elapsed_ms = round((datetime.now(UTC) - t0).total_seconds() * 1000.0, 2)
    return {
        "balance": str(bal),
        "currency": currency,
        "risk_per_trade_pct": str(risk_pct_display),
        "risk_budget_usdt": str(risk_budget.quantize(Decimal("0.0001"), rounding=ROUND_DOWN)),
        "max_leverage": max_lev,
        "cost_model": "DYNAMIC_TRADE_COST_ENGINE_V1",
        "correlation_guard": "SIGNED_EXPOSURE_GUARD_V2",
        "open_shadow_positions_checked": len(open_exp),
        "universe_analyzed": len(rows),
        "fresh_count": fresh_count,
        "stale_count": len(rows) - fresh_count,
        "capital_feasible_count": feasible_count,
        "fresh_capital_feasible_count": fresh_feasible_count,
        "economically_qualified_count": qualified_count,
        "net_rr_rejected_count": net_rr_rejected_count,
        "correlation_blocked_count": corr_blocked_count,
        "final_decision": top_dec,
        "reason": top_reason,
        "elapsed_ms": elapsed_ms,
        "execution_allowed": False,
        "account_source": "MANUAL_UNVERIFIED",
        "rows": evaluated,
    }


@router.post("/analyze-universe")
def post_analyze_universe(payload: UniverseCapitalRequest, request: Request):
    """Evaluate user's balance against ALL analyzed crypto futures symbols using dynamic costs & correlation guard."""
    import sqlite3
    from decimal import Decimal
    from pathlib import Path
    from app.crypto_futures.correlation_guard import OpenExposure

    now = datetime.now(UTC)
    db_path = Path(__file__).resolve().parents[3] / "data" / "sqlite" / "trading_system.db"
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5.0)
    conn.execute("PRAGMA busy_timeout=5000")
    conn.row_factory = sqlite3.Row
    open_exposures: list[OpenExposure] = []
    try:
        rows = [dict(r) for r in conn.execute(
            "SELECT a.symbol, a.mark_price, a.bid, a.ask, "
            "COALESCE(s.spread_bps, a.spread_bps) AS spread_bps, "
            "COALESCE(s.funding_rate_bps, a.funding_rate_bps) AS funding_rate_bps, "
            "a.liquidity_tier, a.liquidity_score, a.quote_volume_24h, "
            "a.market_regime, a.mtf_alignment, a.top_direction, a.top_rank_score, "
            "a.analyzed_at_utc, a.data_state "
            "FROM cf_symbol_analyses a "
            "LEFT JOIN cf_stage_a_quotes s ON s.symbol = a.symbol "
            "WHERE a.mark_price > 0 ORDER BY COALESCE(a.liquidity_score, 0) DESC"
        ).fetchall()]
        q_rows = conn.execute(
            "SELECT instrument, direction, strategy_id, signal_id FROM cf_signals "
            "WHERE execution_eligible = 1 AND lifecycle_state = 'ACTIVE' "
            "AND direction IN ('LONG', 'SHORT')"
        ).fetchall()
        try:
            pos_rows = conn.execute(
                "SELECT symbol, direction FROM shadow_paper_positions "
                "WHERE state IN ('POSITION_OPEN', 'OPEN')"
            ).fetchall()
            open_exposures = [
                OpenExposure(symbol=str(p["symbol"]), direction=str(p["direction"]), risk_pct=0.50)
                for p in pos_rows
            ]
        except Exception:
            open_exposures = []
    finally:
        conn.close()

    # Known empirical cross-pair correlations (updated from DuckDB research ledger)
    corr_matrix = {
        ("XRPUSDT", "SOLUSDT"): 0.8010,
    }
    qualified_by_sym = {str(q["instrument"]): dict(q) for q in q_rows}
    return _evaluate_universe_rows(
        rows,
        qualified_by_sym,
        bal=Decimal(str(payload.balance)),
        risk_pct_display=str(payload.risk_per_trade_pct),
        risk_pct=Decimal(str(payload.risk_per_trade_pct)) / Decimal("100"),
        max_lev=max(1, int(payload.max_leverage)),
        max_rows=int(payload.max_rows),
        now_ts=now.timestamp(),
        currency=payload.currency,
        open_exposures=open_exposures,
        corr_matrix=corr_matrix,
    )


@router.get("/probability-summary")
def get_capital_probability_summary():
    """Shared Trade Win Probability contract snapshot across tracked liquid pairs."""
    from app.crypto_futures.trade_win_probability_service import get_probability_universe_summary

    return get_probability_universe_summary()


@router.get("/milestones")
def get_win_rate_milestones(request: Request):
    """Honest persisted exploratory win-rate milestone status (50/60/70/80%)."""
    services = request.app.state.services
    resolved = wins = losses = 0
    exp_r = None
    try:
        conn = services.sqlite._connect()
        try:
            rows = conn.execute(
                "SELECT outcome, COUNT(*), AVG(realized_net_r) FROM cf_signals "
                "WHERE outcome IN ('WIN_TP2','WIN_TP1','LOSS_SL') GROUP BY outcome"
            ).fetchall()
            tot_r = 0.0
            for outcome, cnt, avg_r in rows:
                c = int(cnt)
                if outcome in ("WIN_TP2", "WIN_TP1"):
                    wins += c
                elif outcome == "LOSS_SL":
                    losses += c
                resolved += c
                if avg_r is not None:
                    tot_r += float(avg_r) * c
            if resolved > 0:
                exp_r = round(tot_r / resolved, 4)
        finally:
            conn.close()
    except Exception:
        pass
    return {
        "source": "EXPLORATORY_SHADOW_ONLY",
        "execution_allowed": False,
        "resolved_trades": resolved,
        "wins": wins,
        "losses": losses,
        "expectancy_r": exp_r,
        "milestones": evaluate_win_rate_milestones(
            resolved_trades=resolved,
            wins=wins,
            losses=losses,
            expectancy_r=exp_r,
            cost_2x_expectancy_r=None,
        ),
    }


@router.get("/protection/status")
def get_protection_status(request: Request):
    """Read-only capital protection state, kill switch, and consecutive loss count."""
    services = request.app.state.services
    ks = {"active": False, "reason": None}
    consec_losses = 0
    try:
        conn = services.sqlite._connect()
        try:
            ks = get_kill_switch_state(conn)
            outcomes = [
                str(r[0])
                for r in conn.execute(
                    "SELECT outcome FROM cf_signals WHERE outcome IN ('WIN_TP2','WIN_TP1','LOSS_SL','EXPIRED') ORDER BY rowid ASC"
                ).fetchall()
            ]
            consec_losses = count_consecutive_losses(outcomes)
        finally:
            conn.close()
    except Exception:
        pass
    state = evaluate_protection_state(
        active_states=[],
        kill_switch_active=bool(ks.get("active")),
    )
    return {
        "engine_version": PROTECTION_VERSION,
        "kill_switch": ks,
        "consecutive_losses": consec_losses,
        "protection": state,
        "execution_allowed": False,
    }


@router.post("/position/evaluate")
def post_position_evaluate(payload: dict):
    """Non-executing dynamic exit & trade management recommendation."""
    return evaluate_position_management(
        symbol=str(payload.get("symbol", "BTCUSDT")),
        direction=str(payload.get("direction", "LONG")),
        timeframe=str(payload.get("timeframe", "H1")),
        entry_price=float(payload.get("entry_price", 0.0)),
        initial_sl=float(payload.get("initial_sl", 0.0)),
        current_sl=float(payload.get("current_sl", 0.0)),
        current_price=float(payload.get("current_price", 0.0)),
        peak_favorable_price=float(payload.get("peak_favorable_price", payload.get("current_price", 0.0))),
        worst_adverse_price=float(payload.get("worst_adverse_price", payload.get("entry_price", 0.0))),
        holding_hours=float(payload.get("holding_hours", 0.0)),
        atr=float(payload.get("atr", 0.0)),
        remaining_qty=float(payload.get("remaining_qty", 1.0)),
        thesis_status=str(payload.get("thesis_status", "THESIS_VALID")),
        data_fresh=bool(payload.get("data_fresh", True)),
    )


@router.get("/cross-market/status")
def get_cross_market_status():
    """Read-only cross-market capability & systemic risk status."""
    return {
        "engine_version": CROSS_MARKET_VERSION,
        "sector_map_version": "v1",
        "sectors_covered": len(SECTOR_MAP_V1),
        "systemic_risk": classify_systemic_risk(data_available=False),
        "execution_allowed": False,
        "note": "Live cross-market breadth snapshot available in research reports; no execution authorized.",
    }


@router.get("/alpha/status")
def get_alpha_status(request: Request):
    """Read-only factor registry & automated alpha discovery status."""
    services = request.app.state.services
    factor_count = 0
    promising_count = 0
    try:
        conn = services.sqlite._connect()
        try:
            ensure_alpha_schema(conn)
            factor_count = int(conn.execute("SELECT COUNT(*) FROM cf_factor_registry").fetchone()[0])
            promising_count = int(conn.execute("SELECT COUNT(*) FROM cf_factor_registry WHERE research_status='HISTORICALLY_PROMISING'").fetchone()[0])
        finally:
            conn.close()
    except Exception:
        pass
    return {
        "engine_version": ALPHA_ENGINE_VERSION,
        "registered_factors": factor_count,
        "historically_promising": promising_count,
        "auto_promotion_applied": False,
        "execution_allowed": False,
    }


@router.get("/strategies/tournament")
def get_strategy_tournament(request: Request):
    """Read-only latest persisted strategy tournament summary."""
    services = request.app.state.services
    latest = None
    try:
        conn = services.sqlite._connect()
        try:
            ensure_tournament_schema(conn)
            row = conn.execute(
                "SELECT run_id, dataset_ref, total_candidates, eligible_count, best_candidate, created_at_utc "
                "FROM cf_strategy_tournament_runs ORDER BY created_at_utc DESC LIMIT 1"
            ).fetchone()
            if row:
                latest = {
                    "run_id": row[0], "dataset_ref": row[1], "total_candidates": int(row[2]),
                    "eligible_count": int(row[3]), "best_candidate": row[4], "created_at_utc": row[5],
                }
        finally:
            conn.close()
    except Exception:
        pass
    return {
        "engine_version": TOURNAMENT_VERSION,
        "latest_run": latest,
        "auto_promotion_applied": False,
        "execution_allowed": False,
    }


@router.get("/execution/liquidity/{symbol}")
async def get_symbol_liquidity(symbol: str):
    """Read-only live public Binance Futures order-book & slippage snapshot."""
    import urllib.request, json as _json
    sym = symbol.upper().strip()
    if not sym.isalnum() or len(sym) > 20:
        return {"status": "INVALID_SYMBOL", "execution_allowed": False}
    try:
        def _fetch():
            with urllib.request.urlopen(f"https://fapi.binance.com/fapi/v1/depth?symbol={sym}&limit=100", timeout=8) as r:
                return _json.loads(r.read().decode("utf-8"))
        raw = await run_in_threadpool(_fetch)
        bids = [(float(p), float(q)) for p, q in raw.get("bids", [])]
        asks = [(float(p), float(q)) for p, q in raw.get("asks", [])]
        analysis = analyze_order_book(bids, asks, top_n=20)
        slip_10k = estimate_depth_walk_slippage(side="BUY", target_notional_usd=10_000.0, bids=bids, asks=asks)
        return {
            "engine_version": SMART_EXEC_VERSION,
            "symbol": sym,
            "last_update_id": raw.get("lastUpdateId"),
            "analysis": analysis,
            "buy_10k_slippage": slip_10k,
            "execution_allowed": False,
        }
    except Exception:
        return {"engine_version": SMART_EXEC_VERSION, "symbol": sym, "status": "DATA_UNAVAILABLE", "execution_allowed": False}


@router.get("/ml/status")
def get_ml_status():
    """Read-only Phase 32 directional ML engine status & governance lock."""
    import json as _json
    from pathlib import Path
    summary = None
    p = Path(r"E:\AI tool for tr\scratch\phase32_ml_results.json")
    if p.exists():
        try:
            data = _json.loads(p.read_text(encoding="utf-8"))
            summary = {
                "generated_at_utc": data.get("generated_at_utc"),
                "dataset_hash": data.get("dataset_hash"),
                "pooled_rows": data.get("pooled_rows"),
                "symbols": data.get("symbols"),
                "win_rate_milestone_status": data.get("win_rate_milestone_status"),
            }
        except Exception:
            pass
    return {
        "engine_version": DIRECTIONAL_ML_VERSION,
        "safety_lock": dict(ML_SAFETY_LOCK),
        "latest_research": summary,
        "execution_allowed": False,
    }


@router.get("/ml/predict/{symbol}")
def get_ml_prediction(symbol: str, horizon: str = "24h"):
    """Read-only Phase 32 causal feature snapshot & governed prediction contract (non-executing)."""
    import duckdb as _duckdb
    import pandas as _pd
    sym = symbol.upper().strip()
    if not sym.isalnum() or len(sym) > 20:
        return {"status": "INVALID_SYMBOL", "execution_allowed": False}
    try:
        con = _duckdb.connect(r"E:\AI tool for tr\data\duckdb\research.duckdb", read_only=True)
        try:
            df = con.execute(
                "SELECT open_time_ms, timestamp_utc, open, high, low, close, volume, taker_buy_base_volume "
                "FROM cf_candles WHERE symbol = ? AND timeframe = 'H1' ORDER BY open_time_ms DESC LIMIT 120",
                [sym],
            ).df()
            btc_df = con.execute(
                "SELECT open_time_ms, close FROM cf_candles WHERE symbol = 'BTCUSDT' AND timeframe = 'H1' "
                "ORDER BY open_time_ms DESC LIMIT 120"
            ).df()
        finally:
            con.close()
        if df.empty or len(df) < 80:
            return {"engine_version": DIRECTIONAL_ML_VERSION, "symbol": sym, "status": "INSUFFICIENT_HISTORY", "execution_allowed": False}
        df = df.sort_values("open_time_ms").set_index("open_time_ms")
        btc_s = btc_df.sort_values("open_time_ms").set_index("open_time_ms")["close"] if not btc_df.empty else None
        feats = build_causal_features(df, btc_close=btc_s)
        latest_ts = str(df["timestamp_utc"].iloc[-1])
        missing_frac = float(feats.iloc[-1].isna().mean())
        fq = "OK" if missing_frac == 0.0 else f"PARTIAL_MISSING_{int(missing_frac * 100)}PCT"
        long_gov = govern_calibrated_probability(None, None, None, 0)
        short_gov = govern_calibrated_probability(None, None, None, 0)
        unc = compute_prediction_uncertainty([])
        pred = build_prediction_contract(
            instrument=sym,
            prediction_horizon=horizon,
            feature_timestamp=latest_ts,
            raw_long_score=None,
            raw_short_score=None,
            expected_gross_return=None,
            expected_net_return=None,
            return_quantiles=None,
            long_cal_gov=long_gov,
            short_cal_gov=short_gov,
            uncertainty=unc,
            feature_quality_status=fq,
        )
        pred["moti_summary"] = format_moti_ml_summary(sym, horizon, pred)
        return pred
    except Exception:
        return {"engine_version": DIRECTIONAL_ML_VERSION, "symbol": sym, "status": "DATA_UNAVAILABLE", "execution_allowed": False}


@router.get("/validation/status")
def get_validation_status():
    """Read-only Phase 34 independent strategy validation summary & safety lock."""
    import json as _json
    from pathlib import Path
    summary = None
    p = Path(r"E:\AI tool for tr\scratch\phase34_validation_results.json")
    if p.exists():
        try:
            data = _json.loads(p.read_text(encoding="utf-8"))
            summary = {
                "generated_at_utc": data.get("generated_at_utc"),
                "dataset_hash": data.get("dataset_hash"),
                "total_strategies_tested": data.get("total_strategies_tested"),
                "passed_count": data.get("passed_count"),
                "best_strategy_label": data.get("best_strategy_label"),
                "win_rate_milestone_status": data.get("win_rate_milestone_status"),
                "final_verdict": data.get("final_verdict"),
            }
        except Exception:
            pass
    return {
        "engine_version": INDEP_VALIDATION_VERSION,
        "safety_lock": dict(VAL_SAFETY_LOCK),
        "latest_campaign": summary,
        "execution_allowed": False,
    }


@router.get("/learning/status")
def get_learning_status():
    """Read-only Phase 35 continuous prospective learning status & safety lock."""
    import json as _json
    from pathlib import Path
    summary = None
    p = Path(r"E:\AI tool for tr\scratch\phase35_learning_results.json")
    if p.exists():
        try:
            data = _json.loads(p.read_text(encoding="utf-8"))
            summary = {
                "generated_at_utc": data.get("generated_at_utc"),
                "backlog_audit": data.get("backlog_audit"),
                "river_prequential": data.get("river_prequential"),
                "improvement_status": data.get("improvement_status"),
                "win_rate_milestone_status": data.get("win_rate_milestone_status"),
                "moti_summary": data.get("moti_summary"),
            }
        except Exception:
            pass
    return {
        "engine_version": PROSPECTIVE_LEARNING_VERSION,
        "safety_lock": dict(LEARN_SAFETY_LOCK),
        "latest_experiment": summary,
        "execution_allowed": False,
    }


@router.get("/journal/status")
def get_journal_status(request: Request):
    """Read-only Phase 36 trading journal status, environment counts & safety lock."""
    import json as _json
    from pathlib import Path
    services = request.app.state.services
    manual_accounts = 0
    manual_trades = 0
    try:
        conn = services.sqlite._connect()
        try:
            ensure_journal_schema(conn)
            manual_accounts = int(conn.execute("SELECT COUNT(*) FROM p36_journal_accounts").fetchone()[0])
            manual_trades = int(conn.execute("SELECT COUNT(*) FROM p36_journal_trades").fetchone()[0])
        finally:
            conn.close()
    except Exception:
        pass
    audit = None
    p = Path(r"E:\AI tool for tr\scratch\phase36_journal_results.json")
    if p.exists():
        try:
            audit = _json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {
        "engine_version": TRADING_JOURNAL_VERSION,
        "safety_lock": dict(JOURNAL_SAFETY_LOCK),
        "manual_accounts": manual_accounts,
        "manual_trades": manual_trades,
        "binance_history_status": "AUTHENTICATION_REQUIRED",
        "latest_audit": audit.get("history_audit") if audit else None,
        "moti_summary": audit.get("moti_summary") if audit else None,
        "execution_allowed": False,
    }


@router.post("/journal/accounts")
def post_manual_journal_account(payload: dict, request: Request):
    """Create a manual unverified journal account profile (no API keys, no orders)."""
    services = request.app.state.services
    conn = services.sqlite._connect()
    try:
        return create_manual_account(
            conn=conn,
            account_name=str(payload["account_name"]),
            environment=str(payload.get("environment", "MANUAL_REAL_ACCOUNT")),
            venue=str(payload.get("venue", "BINANCE_FUTURES")),
            currency=str(payload.get("currency", "USDT")),
            starting_balance=payload.get("starting_balance", "0"),
            max_risk_per_trade_pct=float(payload.get("max_risk_per_trade_pct", 1.0)),
        )
    finally:
        conn.close()


@router.post("/journal/trades")
def post_manual_journal_trade(payload: dict, request: Request):
    """Record a manual journal trade (never submits any broker order)."""
    services = request.app.state.services
    conn = services.sqlite._connect()
    try:
        return record_manual_trade(
            conn=conn,
            account_id=str(payload["account_id"]),
            environment=str(payload.get("environment", "MANUAL_REAL_ACCOUNT")),
            venue=str(payload.get("venue", "BINANCE_FUTURES")),
            instrument=str(payload["instrument"]),
            direction=str(payload["direction"]),
            entry_price=payload["entry_price"],
            entry_qty=payload["entry_qty"],
            initial_risk_amount=payload.get("initial_risk_amount"),
            has_causal_feature_snapshot=bool(payload.get("has_causal_feature_snapshot", False)),
            notes=str(payload.get("notes", "")),
        )
    finally:
        conn.close()


@router.get("/moti/status")
def get_moti_status():
    """Read-only Phase 37 MOTI assistant status, tool registry & physical acceptance flags."""
    return {
        "engine_version": MOTI_ASSISTANT_VERSION,
        "safety_lock": dict(MOTI_SAFETY_LOCK),
        "tools_registered": len(MOTI_TOOL_REGISTRY),
        "physical_wakeword_acceptance": "PENDING_OPERATOR_TEST",
        "physical_speaker_acceptance": "PENDING_OPERATOR_CONFIRMATION",
        "execution_allowed": False,
    }


@router.get("/monitoring/status")
def get_monitoring_status():
    """Read-only Phase 38 live reliability monitoring & resource telemetry."""
    import json as _json
    from pathlib import Path
    import shutil
    disk = shutil.disk_usage("E:/")
    latest = None
    p = Path(r"E:\AI tool for tr\scratch\phase38_reliability_results.json")
    if p.exists():
        try:
            data = _json.loads(p.read_text(encoding="utf-8"))
            latest = {
                "generated_at_utc": data.get("generated_at_utc"),
                "sqlite_quick_check": data.get("sqlite_quick_check"),
                "sqlite_journal_mode": data.get("sqlite_journal_mode"),
                "backup_verified": data.get("isolated_backup_test", {}).get("verified"),
                "soak_status": data.get("soak_status"),
                "phase38_status": data.get("phase38_status"),
                "moti_summary": data.get("moti_summary"),
            }
        except Exception:
            pass
    return {
        "engine_version": RELIABILITY_VERSION,
        "safety_lock": dict(REL_SAFETY_LOCK),
        "disk_free_gb_live": round(disk.free / (1024**3), 2),
        "latest_audit": latest,
        "execution_allowed": False,
    }


@router.get("/demo-campaign/status")
def get_demo_campaign_status():
    """Read-only Phase 39 qualified DEMO campaign preflight status & safety lock."""
    import json as _json
    from pathlib import Path
    latest = None
    p = Path(r"E:\AI tool for tr\scratch\phase39_demo_results.json")
    if p.exists():
        try:
            data = _json.loads(p.read_text(encoding="utf-8"))
            latest = {
                "generated_at_utc": data.get("generated_at_utc"),
                "campaign_status": data.get("campaign_status"),
                "preflight": data.get("preflight"),
                "next_phase_readiness": data.get("next_phase_readiness"),
                "moti_summary": data.get("moti_summary"),
            }
        except Exception:
            pass
    return {
        "engine_version": DEMO_CAMPAIGN_VERSION,
        "safety_lock": dict(DEMO_SAFETY_LOCK),
        "latest_audit": latest,
        "execution_allowed": False,
    }


@router.get("/acceptance/status")
def get_acceptance_status():
    """Read-only Phase 40 final acceptance certificate & safety lock."""
    import json as _json
    from pathlib import Path
    cert = None
    p = Path(r"E:\AI tool for tr\FINAL_SYSTEM_ACCEPTANCE.json")
    if p.exists():
        try:
            cert = _json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {
        "engine_version": FINAL_ACCEPTANCE_VERSION,
        "safety_lock": dict(ACC_SAFETY_LOCK),
        "certificate": cert,
        "execution_allowed": False,
    }


@router.post("/moti/ask")
def post_moti_ask(payload: dict, request: Request):
    """Grounded, non-executing MOTI conversational query backed by persisted Phase 31-36 evidence."""
    text = str(payload.get("text", "")).strip()
    if not text:
        return {"status": "EMPTY_QUERY", "execution_allowed": False}
    conv_id = str(payload.get("conversation_id", "default"))
    ctx = payload.get("context") if isinstance(payload.get("context"), dict) else {}
    res = answer_moti_query(text, context=ctx)
    try:
        conn = request.app.state.services.sqlite._connect()
        try:
            persist_moti_turn(conn, conv_id, text, res)
        finally:
            conn.close()
    except Exception:
        pass
    return res
