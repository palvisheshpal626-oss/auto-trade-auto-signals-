"""Pure Binance HMAC-SHA256 signing and symbol filter validation helpers."""

from __future__ import annotations

import hashlib
import hmac
import math
import time
from decimal import ROUND_DOWN, Decimal
from typing import Any
from urllib.parse import urlencode

from app.execution.exchange_models import ExchangeSymbolRules


def sign_hmac_sha256(query_string: str, api_secret: str) -> str:
    """Compute hex HMAC-SHA256 signature per official Binance REST specification."""
    return hmac.new(
        api_secret.encode("utf-8"),
        query_string.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def build_signed_query(
    params: dict[str, Any],
    api_secret: str,
    *,
    timestamp_ms: int | None = None,
    recv_window: int = 5000,
) -> str:
    """Serialize non-null params with timestamp/recvWindow and trailing HMAC signature."""
    clean: dict[str, Any] = {k: v for k, v in params.items() if v is not None}
    clean["recvWindow"] = recv_window
    clean["timestamp"] = timestamp_ms if timestamp_ms is not None else int(time.time() * 1000)
    qs = urlencode(clean, doseq=True)
    sig = sign_hmac_sha256(qs, api_secret)
    return f"{qs}&signature={sig}"


def round_step_size(value: float, step_size: float) -> float:
    """Round quantity/price DOWN cleanly to exchange stepSize/tickSize (Decimal exact)."""
    if step_size <= 0 or not math.isfinite(value):
        return value
    d_val = Decimal(str(value))
    d_step = Decimal(str(step_size))
    floored = (d_val / d_step).to_integral_value(rounding=ROUND_DOWN) * d_step
    return float(floored)


def is_multiple_of(value: float, step: float, tol: float = 1e-10) -> bool:
    if step <= 0:
        return True
    rem = abs(Decimal(str(value)) % Decimal(str(step)))
    return float(rem) <= tol or float(Decimal(str(step)) - rem) <= tol


def validate_binance_filters(
    rules: ExchangeSymbolRules,
    *,
    order_type: str,
    quantity: float,
    price: float | None = None,
    reference_price: float | None = None,
    reduce_only: bool = False,
) -> list[str]:
    """Validate order against official Binance LOT_SIZE, PRICE_FILTER, and NOTIONAL filters."""
    errors: list[str] = []
    if rules.status != "TRADING":
        errors.append(f"Symbol {rules.symbol} status is '{rules.status}' (must be TRADING).")

    ot = order_type.upper()
    if rules.order_types and ot not in {x.upper() for x in rules.order_types}:
        errors.append(f"Order type '{ot}' not permitted for {rules.symbol}. Allowed: {rules.order_types}")

    if quantity <= 0 or not math.isfinite(quantity):
        errors.append(f"Invalid quantity {quantity}.")
        return errors

    min_q = rules.market_min_qty if (ot == "MARKET" and rules.market_min_qty) else rules.min_qty
    step_q = rules.market_step_size if (ot == "MARKET" and rules.market_step_size) else rules.step_size

    if min_q > 0 and quantity < min_q - 1e-12:
        errors.append(f"Quantity {quantity} below minQty {min_q} for {rules.symbol}.")
    if rules.max_qty > 0 and quantity > rules.max_qty + 1e-12:
        errors.append(f"Quantity {quantity} exceeds maxQty {rules.max_qty} for {rules.symbol}.")
    if step_q > 0 and not is_multiple_of(quantity, step_q):
        errors.append(f"Quantity {quantity} violates stepSize {step_q} for {rules.symbol}.")

    eff_price = price if price is not None else reference_price
    if ot == "LIMIT":
        if price is None or price <= 0:
            errors.append("LIMIT order requires positive price.")
        elif rules.tick_size > 0 and not is_multiple_of(price, rules.tick_size):
            errors.append(f"Price {price} violates tickSize {rules.tick_size} for {rules.symbol}.")

    if not reduce_only and rules.min_notional > 0:
        if eff_price is None or eff_price <= 0:
            errors.append(f"Cannot validate minNotional ({rules.min_notional}) without price/quote.")
        else:
            notional = quantity * eff_price
            if notional < rules.min_notional - 1e-9:
                errors.append(
                    f"Order notional {notional:.4f} below minNotional {rules.min_notional:.4f} for {rules.symbol}."
                )
    return errors


def mask_api_key(key: str) -> str:
    s = (key or "").strip()
    if not s:
        return ""
    if len(s) <= 8:
        return "****"
    return f"{s[:4]}...{s[-4:]}"
