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
def post_size_preview(payload: SizingPreviewRequest):
    """Non-executing capital-aware position sizing preview."""
    return calculate_personalized_sizing(payload)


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
