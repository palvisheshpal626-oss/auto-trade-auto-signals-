"""Phase 21: operator-entered capital profiles for planning, never order authority."""

from datetime import UTC, datetime
from decimal import Decimal, ROUND_DOWN
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Venue = Literal["BINANCE_FUTURES", "MT5"]


class CapitalProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_strip_whitespace=True)

    currency: str = Field(pattern=r"^[A-Z][A-Z0-9]{2,7}$")
    balance: Decimal = Field(gt=0, max_digits=20, decimal_places=8)
    equity: Decimal = Field(ge=0, max_digits=20, decimal_places=8)
    available_margin: Decimal = Field(ge=0, max_digits=20, decimal_places=8)
    risk_per_trade_pct: Decimal = Field(gt=0, le=10)
    daily_loss_pct: Decimal = Field(gt=0, le=50)
    weekly_loss_pct: Decimal = Field(gt=0, le=50)
    portfolio_risk_pct: Decimal = Field(gt=0, le=100)
    max_open_positions: int = Field(ge=1, le=100)
    max_leverage: int = Field(ge=1, le=1000)
    daily_profit_target_pct: Decimal | None = Field(default=None, gt=0, le=100)

    @model_validator(mode="after")
    def validate_limits(self):
        if self.available_margin > self.equity:
            raise ValueError("Available margin cannot exceed equity in a manual profile.")
        if self.risk_per_trade_pct > min(self.daily_loss_pct, self.portfolio_risk_pct):
            raise ValueError("Per-trade risk cannot exceed daily or portfolio risk.")
        if self.daily_loss_pct > self.weekly_loss_pct:
            raise ValueError("Daily loss limit cannot exceed weekly loss limit.")
        return self


def save_profile(store, venue: Venue, profile: CapitalProfile) -> None:
    store.save_capital_profile(venue, {
        "profile": profile.model_dump(mode="json"),
        "updated_at_utc": datetime.now(UTC).isoformat(),
    })


def profile_view(store, venue: Venue, risk_settings, authority_config) -> dict:
    record = store.load_capital_profile(venue)
    result = {
        "venue": venue, "source": "MANUAL_UNVERIFIED", "profile": None,
        "execution_allowed": False, "status": "PROFILE_REQUIRED",
        "updated_at_utc": None, "effective_limits": None, "risk_budget": None,
    }
    if record is None:
        return result
    profile = CapitalProfile.model_validate(record["profile"])
    result.update(profile=profile.model_dump(mode="json"), updated_at_utc=record["updated_at_utc"])
    if risk_settings is None or authority_config is None:
        result["status"] = "RISK_LIMITS_UNAVAILABLE"
        return result
    d = lambda value: Decimal(str(value))
    limits = {
        "risk_per_trade_pct": min(profile.risk_per_trade_pct, d(risk_settings.max_risk_per_trade_pct),
                                  d(authority_config.max_risk_per_trade_pct)),
        "daily_loss_pct": min(profile.daily_loss_pct, d(risk_settings.max_daily_loss_pct),
                              d(authority_config.max_daily_loss_pct)),
        "daily_risk_budget_pct": d(authority_config.max_daily_risk_budget_pct),
        "weekly_loss_pct": min(profile.weekly_loss_pct, d(risk_settings.max_weekly_loss_pct)),
        "portfolio_risk_pct": min(profile.portfolio_risk_pct, d(authority_config.max_open_risk_pct)),
        "max_open_positions": min(profile.max_open_positions, risk_settings.max_open_positions,
                                  authority_config.max_open_positions),
        "max_leverage": profile.max_leverage,
    }
    capital = min(profile.balance, profile.equity)
    budget = capital * min(limits["risk_per_trade_pct"], limits["daily_loss_pct"],
                           limits["portfolio_risk_pct"], limits["daily_risk_budget_pct"]) / 100
    if risk_settings.fixed_monetary_risk is not None:
        # Fixed monetary risk may be denominated in a different account's currency.
        # Do not silently convert it or present an unbounded budget.
        result["status"] = "FIXED_RISK_CURRENCY_REVIEW_REQUIRED"
        return result
    if profile.available_margin <= 0:
        budget = Decimal(0)
    result["effective_limits"] = {key: str(value) for key, value in limits.items()}
    result["risk_budget"] = format(budget.quantize(Decimal("0.00000001"), rounding=ROUND_DOWN), "f")
    result["status"] = "PLANNING_ONLY" if capital > 0 and profile.available_margin > 0 else "NO_AVAILABLE_CAPITAL"
    return result
