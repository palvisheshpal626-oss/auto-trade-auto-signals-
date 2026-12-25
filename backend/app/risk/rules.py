"""M18 25-Rule Catalog, Dynamic Position Sizer & Correlated Exposure Aggregator."""

from __future__ import annotations

import math
from typing import Any

from app.risk.models import (
    ExposureSummary,
    PositionSizingResult,
    RiskAccountSnapshot,
    RiskSettings,
)

RISK_RULE_CATALOG: list[dict[str, str]] = [
    {
        "rule_id": "R01",
        "rule_name": "Global Kill Switch & Emergency Stop",
        "purpose": (
            "Halt all new approvals immediately when emergency stop or global disable is active."
        ),
    },
    {
        "rule_id": "R02",
        "rule_name": "Asset-Class / Strategy / Symbol Disable Gate",
        "purpose": "Block disabled Forex, Crypto, Paper, Strategy, or Symbol targets.",
    },
    {
        "rule_id": "R03",
        "rule_name": "Account Equity & Balance Validity",
        "purpose": "Fail closed if account equity or balance is missing, zero, or non-finite.",
    },
    {
        "rule_id": "R04",
        "rule_name": "Duplicate Order & Idempotency Guard",
        "purpose": "Prevent duplicate approvals or concurrent replay of the same TradeIntent.",
    },
    {
        "rule_id": "R05",
        "rule_name": "Data Freshness & Stale Quote Guard",
        "purpose": "Reject missing, invalid, or stale market quotes beyond max_quote_age_seconds.",
    },
    {
        "rule_id": "R06",
        "rule_name": "Spread Protection Guard",
        "purpose": "Reject instruments whose current spread exceeds Forex/Crypto spread limits.",
    },
    {
        "rule_id": "R07",
        "rule_name": "Slippage & Execution Cost Guard",
        "purpose": "Reject orders when expected slippage exceeds max_slippage_points.",
    },
    {
        "rule_id": "R08",
        "rule_name": "Liquidity & Symbol Specification Guard",
        "purpose": "Verify valid contract size, point size, and lot step metadata.",
    },
    {
        "rule_id": "R09",
        "rule_name": "News Blackout & Macro Event Lockout",
        "purpose": "Enforce M10 high-impact economic event blackout windows per affected currency.",
    },
    {
        "rule_id": "R10",
        "rule_name": "Daily Maximum Loss Limit",
        "purpose": "Block new trades when daily drawdown reaches max_daily_loss_pct.",
    },
    {
        "rule_id": "R11",
        "rule_name": "Weekly Maximum Loss Limit",
        "purpose": "Block new trades when weekly drawdown reaches max_weekly_loss_pct.",
    },
    {
        "rule_id": "R12",
        "rule_name": "Total Maximum Account Drawdown",
        "purpose": (
            "Trigger automatic shutdown when peak-to-trough drawdown hits max_total_drawdown_pct."
        ),
    },
    {
        "rule_id": "R13",
        "rule_name": "Consecutive Loss Protection",
        "purpose": "Pause new entries after max_consecutive_losses losing trades.",
    },
    {
        "rule_id": "R14",
        "rule_name": "Daily Trade Count Limit",
        "purpose": "Cap daily executed trades at max_daily_trades.",
    },
    {
        "rule_id": "R15",
        "rule_name": "Maximum Open Positions Limit",
        "purpose": "Cap total open positions across portfolio at max_open_positions.",
    },
    {
        "rule_id": "R16",
        "rule_name": "Maximum Simultaneous Trades per Symbol",
        "purpose": (
            "Cap concurrent open positions on the same symbol at max_simultaneous_per_symbol."
        ),
    },
    {
        "rule_id": "R17",
        "rule_name": "Stop Loss Presence & Orientation",
        "purpose": "Reject unprotected orders without SL or inverted SL side.",
    },
    {
        "rule_id": "R18",
        "rule_name": "Take Profit Orientation Validation",
        "purpose": "Validate TP side relative to direction and entry price.",
    },
    {
        "rule_id": "R19",
        "rule_name": "Minimum Stop Distance & Risk/Reward",
        "purpose": "Enforce min_stop_pips and min_risk_reward ratio.",
    },
    {
        "rule_id": "R20",
        "rule_name": "Dynamic Position Sizing & Risk Cap",
        "purpose": (
            "Calculate exact lot size and reject if min lot breaches max_risk_per_trade_pct."
        ),
    },
    {
        "rule_id": "R21",
        "rule_name": "Margin Availability & Utilization Cap",
        "purpose": "Verify free margin and cap utilization at max_margin_utilization_pct.",
    },
    {
        "rule_id": "R22",
        "rule_name": "Maximum Total Portfolio Exposure",
        "purpose": "Cap aggregate portfolio margin exposure at max_total_exposure_pct.",
    },
    {
        "rule_id": "R23",
        "rule_name": "Correlated Currency Exposure Limit",
        "purpose": (
            "Aggregate net/gross Forex currency legs and cap at max_currency_exposure_pct."
        ),
    },
    {
        "rule_id": "R24",
        "rule_name": "Crypto Asset Concentration Limit",
        "purpose": "Aggregate Crypto asset exposure and cap at max_crypto_exposure_pct.",
    },
    {
        "rule_id": "R25",
        "rule_name": "API / Data / System Integrity Check",
        "purpose": (
            "Verify TradeIntent validity, data quality, non-expiry, and atomic risk reservation."
        ),
    },
]


def _extract_legs(symbol: str) -> tuple[str, str, bool]:
    clean = "".join(c for c in symbol.upper() if c.isalpha())
    crypto_bases = ("BTC", "ETH", "SOL", "XRP", "BNB", "ADA", "DOGE", "LTC", "AVAX")
    for cb in crypto_bases:
        if clean.startswith(cb):
            quote = clean[len(cb) :] or "USD"
            return cb, quote[:4], True
    if len(clean) >= 6:
        return clean[:3], clean[3:6], False
    return clean[:3] or "UNK", "USD", False


class DynamicPositionSizer:
    """Calculates exact lot size from equity, risk %, SL distance, and symbol specs."""

    def calculate(
        self,
        symbol: str,
        equity: float,
        entry_price: float,
        stop_loss: float,
        spec: dict[str, Any],
        settings: RiskSettings,
        account_currency: str = "USD",
        conversion_rate: float = 1.0,
        leverage: int = 100,
        min_lot: float = 0.01,
        max_lot: float = 50.0,
        lot_step: float = 0.01,
    ) -> PositionSizingResult:
        contract_size = float(spec.get("contract_size", 0.0) or 0.0)
        pip_size = float(spec.get("pip_size", 0.0001) or 0.0001)
        point_size = float(spec.get("point_size", 0.00001) or 0.00001)
        tick_size = float(spec.get("tick_size", point_size) or point_size)
        tick_value = float(spec.get("tick_value", 0.0) or 0.0)
        spec_min_lot = float(spec.get("volume_min", min_lot) or min_lot)
        spec_max_lot = float(spec.get("volume_max", max_lot) or max_lot)
        spec_lot_step = float(spec.get("volume_step", lot_step) or lot_step)
        eff_min_lot = max(min_lot, spec_min_lot)
        eff_max_lot = min(max_lot, spec_max_lot)
        eff_lot_step = max(0.001, spec_lot_step)

        risk_amt = (
            float(settings.fixed_monetary_risk)
            if settings.fixed_monetary_risk is not None
            else equity * (settings.max_risk_per_trade_pct / 100.0)
        )
        sl_dist = abs(entry_price - stop_loss)
        sl_pips = sl_dist / max(pip_size, 1e-12)

        def _invalid(msg: str) -> PositionSizingResult:
            return PositionSizingResult(
                symbol=symbol,
                account_currency=account_currency,
                equity=round(equity, 2),
                risk_pct=settings.max_risk_per_trade_pct,
                risk_amount=round(max(0.0, risk_amt), 2),
                entry_price=round(entry_price, 6),
                stop_loss=round(stop_loss, 6),
                stop_distance_pips=round(sl_pips, 2),
                tick_size=tick_size,
                tick_value=tick_value,
                contract_size=contract_size,
                conversion_rate=conversion_rate,
                calculated_lots=0.0,
                estimated_loss_at_sl=0.0,
                estimated_margin=0.0,
                notes=[msg],
            )

        if equity <= 0.0 or entry_price <= 0.0 or stop_loss <= 0.0 or sl_dist <= 0.0:
            return _invalid("Invalid equity, entry price, or zero/negative stop-loss distance.")
        if contract_size <= 0.0 or tick_size <= 0.0 or conversion_rate <= 0.0:
            return _invalid("Invalid symbol specification or conversion_rate (<= 0).")

        cost_source = str(spec.get("cost_source", ""))
        if cost_source.startswith("BROKER_SPEC"):
            if tick_value <= 0.0:
                return _invalid("Invalid broker tick_value (<= 0); cannot size position safely.")
            loss_per_lot = (sl_dist / tick_size) * tick_value
            pip_value_per_lot = loss_per_lot / max(sl_pips, 1e-9)
        else:
            if tick_value < 0.0:
                return _invalid("Invalid negative tick_value.")
            pip_value_per_lot = pip_size * contract_size * conversion_rate
            loss_per_lot = sl_pips * pip_value_per_lot

        if loss_per_lot <= 0.0 or not math.isfinite(loss_per_lot):
            return _invalid("Invalid risk-per-lot calculation (<= 0 or non-finite).")

        raw_lots = risk_amt / loss_per_lot

        # Normalize DOWN to lot_step so we never silently exceed configured risk limit
        norm_lots = math.floor(raw_lots / eff_lot_step) * eff_lot_step
        norm_lots = round(min(eff_max_lot, norm_lots), 4)

        notes: list[str] = []
        if norm_lots < eff_min_lot:
            # Do NOT silently bump up if minimum lot would breach risk cap; caller R20 rejects
            est_min_loss = eff_min_lot * loss_per_lot
            notes.append(
                f"Calculated lots ({raw_lots:.4f}) below minimum lot {eff_min_lot} "
                f"(min-lot loss ${est_min_loss:.2f} > risk budget ${risk_amt:.2f})."
            )

        est_loss = norm_lots * loss_per_lot
        est_margin = (norm_lots * contract_size * entry_price) / max(1, leverage)

        return PositionSizingResult(
            symbol=symbol,
            account_currency=account_currency,
            equity=round(equity, 2),
            risk_pct=settings.max_risk_per_trade_pct,
            risk_amount=round(risk_amt, 2),
            entry_price=round(entry_price, 6),
            stop_loss=round(stop_loss, 6),
            stop_distance_pips=round(sl_pips, 2),
            tick_size=tick_size,
            tick_value=tick_value,
            contract_size=contract_size,
            conversion_rate=conversion_rate,
            calculated_lots=norm_lots,
            estimated_loss_at_sl=round(est_loss, 2),
            estimated_margin=round(est_margin, 2),
            notes=notes,
        )


class CurrencyCryptoExposureAggregator:
    """Aggregates net/gross Forex currency and Crypto asset exposure across open + proposed."""

    def compute(
        self,
        account: RiskAccountSnapshot,
        proposed_symbol: str | None = None,
        proposed_direction: str | None = None,
        proposed_margin: float = 0.0,
    ) -> ExposureSummary:
        eq = max(account.equity, 1e-6)
        curr_net: dict[str, float] = {}
        curr_gross: dict[str, float] = {}
        crypto_exp: dict[str, float] = {}
        forex_margin = 0.0
        crypto_margin = 0.0

        items: list[tuple[str, str, float]] = []
        for pos in account.open_positions:
            sym = str(pos.get("symbol", ""))
            d = str(pos.get("direction", "BUY")).upper()
            vol = float(pos.get("volume", 0.0) or 0.0)
            entry = float(pos.get("entry_price", pos.get("current_price", 1.0)) or 1.0)
            cs = float(pos.get("contract_size", 100_000.0) or 100_000.0)
            m = (vol * cs * entry) / max(1, account.leverage)
            items.append((sym, d, m))

        if proposed_symbol and proposed_direction and proposed_margin > 0:
            items.append((proposed_symbol, proposed_direction.upper(), proposed_margin))

        for sym, d, margin in items:
            pct = (margin / eq) * 100.0
            base, quote, is_crypto = _extract_legs(sym)
            sign = 1.0 if d == "BUY" else -1.0
            if is_crypto:
                crypto_margin += margin
                crypto_exp[base] = round(crypto_exp.get(base, 0.0) + pct, 2)
            else:
                forex_margin += margin
            curr_net[base] = round(curr_net.get(base, 0.0) + sign * pct, 2)
            curr_net[quote] = round(curr_net.get(quote, 0.0) - sign * pct, 2)
            curr_gross[base] = round(curr_gross.get(base, 0.0) + pct, 2)
            curr_gross[quote] = round(curr_gross.get(quote, 0.0) + pct, 2)

        total_pct = ((forex_margin + crypto_margin) / eq) * 100.0
        return ExposureSummary(
            account_context=account.account_context,
            total_exposure_pct=round(total_pct, 2),
            forex_exposure_pct=round((forex_margin / eq) * 100.0, 2),
            crypto_exposure_pct=round((crypto_margin / eq) * 100.0, 2),
            currency_net_exposure=curr_net,
            currency_gross_exposure=curr_gross,
            crypto_asset_exposure=crypto_exp,
            correlation_status="UNAVAILABLE_INSUFFICIENT_HISTORY",
        )
