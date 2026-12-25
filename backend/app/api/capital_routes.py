"""Read-only planning profiles and account snapshots; no order endpoints."""

from datetime import UTC, datetime
import math

from fastapi import APIRouter, Request
from starlette.concurrency import run_in_threadpool

from app.core.capital_profiles import CapitalProfile, Venue, profile_view, save_profile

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
