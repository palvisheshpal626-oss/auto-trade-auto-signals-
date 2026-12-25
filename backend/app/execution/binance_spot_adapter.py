"""Dedicated Binance Spot Execution Adapter (Official Spot REST API v3).

Never mixes Spot data/orders with Futures or MT5. Supports Testnet and Live URLs,
server time sync, symbol filter caching, /order/test validation, FIFO realized P&L,
and strict withdrawal-permission rejection.
"""

from __future__ import annotations

import uuid
from collections import deque
from datetime import UTC, datetime
from typing import Any

import httpx

from app.execution.binance_signing import build_signed_query, round_step_size, validate_binance_filters
from app.execution.exchange_credentials import ExchangeCredentialVault, LoadedCredentials
from app.execution.exchange_models import (
    ExchangeAccountSummary,
    ExchangeBalance,
    ExchangeEnvironment,
    ExchangeOrderRecord,
    ExchangeOrderRequest,
    ExchangePermissionStatus,
    ExchangeSymbolRules,
    ExchangeTradeRecord,
    ExchangeVenue,
    ExecutionCapability,
)

SPOT_BASE_URLS: dict[ExchangeEnvironment, str] = {
    ExchangeEnvironment.TESTNET: "https://testnet.binance.vision/api/v3",
    ExchangeEnvironment.LIVE: "https://api.binance.com/api/v3",
    ExchangeEnvironment.DISABLED: "",
}
SPOT_SAPI_LIVE = "https://api.binance.com/sapi/v1"
_USER_AGENT = "AI-Autonomous-Trading-System/1.0"


def _compute_fifo_realized_pnl(trades: list[ExchangeTradeRecord]) -> float:
    """Compute honest FIFO realized P&L strictly from executed Spot trades (quote terms)."""
    queues: dict[str, deque[list[float]]] = {}
    realized = 0.0
    for tr in sorted(trades, key=lambda t: t.executed_at_utc):
        q = queues.setdefault(tr.symbol, deque())
        qty = tr.quantity
        px = tr.price
        if tr.side.upper() == "BUY":
            q.append([qty, px])
        else:
            rem = qty
            while rem > 1e-12 and q:
                lot_q, lot_px = q[0]
                matched = min(rem, lot_q)
                realized += matched * (px - lot_px)
                rem -= matched
                lot_q -= matched
                if lot_q <= 1e-12:
                    q.popleft()
                else:
                    q[0][0] = lot_q
    return round(realized, 8)


def _parse_spot_symbol_rules(raw: dict[str, Any]) -> ExchangeSymbolRules:
    filters = {f.get("filterType"): f for f in (raw.get("filters") or []) if isinstance(f, dict)}
    pf = filters.get("PRICE_FILTER") or {}
    ls = filters.get("LOT_SIZE") or {}
    mls = filters.get("MARKET_LOT_SIZE") or {}
    nt = filters.get("NOTIONAL") or filters.get("MIN_NOTIONAL") or {}
    return ExchangeSymbolRules(
        venue=ExchangeVenue.BINANCE_SPOT,
        symbol=str(raw.get("symbol") or "").upper(),
        status=str(raw.get("status") or "UNKNOWN").upper(),
        base_asset=str(raw.get("baseAsset") or ""),
        quote_asset=str(raw.get("quoteAsset") or ""),
        contract_type="SPOT",
        tick_size=float(pf.get("tickSize") or 0.0),
        step_size=float(ls.get("stepSize") or 0.0),
        min_qty=float(ls.get("minQty") or 0.0),
        max_qty=float(ls.get("maxQty") or 0.0),
        min_notional=float(nt.get("minNotional") or 0.0),
        market_min_qty=float(mls.get("minQty") or 0.0) or None,
        market_step_size=float(mls.get("stepSize") or 0.0) or None,
        base_precision=int(raw.get("baseAssetPrecision") or 8),
        quote_precision=int(raw.get("quoteAssetPrecision") or 8),
        order_types=[str(x) for x in (raw.get("orderTypes") or [])],
    )


class BinanceSpotExecutionAdapter:
    venue = ExchangeVenue.BINANCE_SPOT
    provider_id = "binance_spot_public"

    def __init__(self, vault: ExchangeCredentialVault, client: httpx.AsyncClient | None = None) -> None:
        self.vault = vault
        self._injected_client = client
        self._rules_cache: dict[str, ExchangeSymbolRules] = {}
        self.permissions = ExchangePermissionStatus()
        self.order_validation_passed = False
        self.real_trading_authorized = False
        self.last_sync_utc: str | None = None
        self.last_error: str | None = None

    def credentials(self) -> LoadedCredentials:
        return self.vault.load(self.venue)

    def base_url(self, env: ExchangeEnvironment | None = None) -> str:
        eff = env if env is not None else self.credentials().environment
        return SPOT_BASE_URLS.get(eff, "")

    def capability(self) -> ExecutionCapability:
        creds = self.credentials()
        if creds.environment == ExchangeEnvironment.DISABLED or not creds.configured:
            return ExecutionCapability.DATA_ONLY
        if self.permissions.withdrawals_enabled is True:
            return ExecutionCapability.DISABLED
        if creds.environment == ExchangeEnvironment.TESTNET:
            if self.permissions.connected and self.permissions.can_trade and self.order_validation_passed:
                return ExecutionCapability.DEMO_EXECUTABLE
            return ExecutionCapability.DATA_ONLY
        if creds.environment == ExchangeEnvironment.LIVE:
            if (
                self.real_trading_authorized
                and self.permissions.connected
                and self.permissions.can_trade
                and self.permissions.withdrawals_enabled is False
                and self.order_validation_passed
            ):
                return ExecutionCapability.LIVE_EXECUTABLE
            return ExecutionCapability.DATA_ONLY
        return ExecutionCapability.DATA_ONLY

    async def _http(self) -> tuple[httpx.AsyncClient, bool]:
        if self._injected_client is not None:
            return self._injected_client, False
        return httpx.AsyncClient(timeout=12.0, headers={"User-Agent": _USER_AGENT}), True

    async def _signed_request(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        *,
        sapi: bool = False,
    ) -> dict[str, Any] | list[Any]:
        creds = self.credentials()
        if not creds.configured:
            raise RuntimeError("Binance Spot credentials are not configured.")
        root = SPOT_SAPI_LIVE if sapi else self.base_url(creds.environment)
        if not root:
            raise RuntimeError("Binance Spot execution environment is DISABLED.")
        qs = build_signed_query(params or {}, creds.api_secret)
        headers = {"X-MBX-APIKEY": creds.api_key}
        url = f"{root}{path}?{qs}"
        client, owns = await self._http()
        try:
            resp = await client.request(method, url, headers=headers)
            if resp.status_code != 200:
                raise RuntimeError(f"Binance Spot HTTP {resp.status_code}: {resp.text[:220]}")
            return resp.json()
        finally:
            if owns:
                await client.aclose()

    async def fetch_symbol_rules(self, symbol: str, *, force: bool = False) -> ExchangeSymbolRules:
        sym = symbol.strip().upper()
        if not force and sym in self._rules_cache:
            return self._rules_cache[sym]
        creds = self.credentials()
        root = self.base_url(creds.environment) or "https://data-api.binance.vision/api/v3"
        client, owns = await self._http()
        try:
            r = await client.get(f"{root}/exchangeInfo", params={"symbol": sym})
            if r.status_code != 200:
                raise RuntimeError(f"Binance Spot exchangeInfo HTTP {r.status_code}: {r.text[:180]}")
            syms = r.json().get("symbols") or []
            if not syms:
                raise RuntimeError(f"Symbol '{sym}' not found on Binance Spot.")
            rules = _parse_spot_symbol_rules(syms[0])
            self._rules_cache[sym] = rules
            return rules
        finally:
            if owns:
                await client.aclose()

    async def fetch_reference_price(self, symbol: str) -> tuple[float, float] | None:
        sym = symbol.strip().upper()
        creds = self.credentials()
        root = self.base_url(creds.environment) or "https://data-api.binance.vision/api/v3"
        client, owns = await self._http()
        try:
            r = await client.get(f"{root}/ticker/bookTicker", params={"symbol": sym})
            if r.status_code != 200:
                return None
            d = r.json()
            bid = float(d.get("bidPrice") or 0.0)
            ask = float(d.get("askPrice") or 0.0)
            return (bid, ask) if (bid > 0 and ask > 0) else None
        finally:
            if owns:
                await client.aclose()

    async def verify_connection_and_permissions(self, test_symbol: str = "BTCUSDT") -> ExchangePermissionStatus:
        creds = self.credentials()
        now_iso = datetime.now(UTC).isoformat()
        if not creds.configured:
            self.permissions = ExchangePermissionStatus(
                configured=False,
                connected=False,
                verified=False,
                verification_error="Binance Spot credentials not configured.",
                verified_at_utc=now_iso,
            )
            self.order_validation_passed = False
            return self.permissions

        try:
            acct = await self._signed_request("GET", "/account")
            if not isinstance(acct, dict):
                raise RuntimeError("Unexpected Spot /account payload.")
            perms = [str(p) for p in (acct.get("permissions") or [])]
            can_trade = bool(acct.get("canTrade", False))
            withdrawals_enabled: bool | None = False if creds.environment == ExchangeEnvironment.TESTNET else None

            if creds.environment == ExchangeEnvironment.LIVE:
                try:
                    restr = await self._signed_request("GET", "/account/apiRestrictions", sapi=True)
                    if isinstance(restr, dict):
                        withdrawals_enabled = bool(restr.get("enableWithdrawals", False))
                        can_trade = bool(can_trade and restr.get("enableSpotAndMarginTrading", can_trade))
                except Exception:
                    # Unknown withdrawal permission on live must fail safe (do not mark LIVE_EXECUTABLE)
                    withdrawals_enabled = None

            self.permissions = ExchangePermissionStatus(
                configured=True,
                connected=True,
                verified=True,
                can_read=True,
                can_trade=can_trade,
                spot_enabled=("SPOT" in perms or can_trade),
                futures_enabled=False,
                withdrawals_enabled=withdrawals_enabled,
                account_type=str(acct.get("accountType") or "SPOT"),
                permissions=perms,
                verification_error=(
                    "SECURITY BLOCK: Withdrawal permission is enabled on this API key!"
                    if withdrawals_enabled is True
                    else None
                ),
                verified_at_utc=now_iso,
            )
            self.last_error = self.permissions.verification_error

            # Verify symbol rules + /order/test (zero fill) if trading permission exists
            self.order_validation_passed = False
            if can_trade and withdrawals_enabled is not True:
                rules = await self.fetch_symbol_rules(test_symbol, force=True)
                book = await self.fetch_reference_price(test_symbol)
                if book and rules.min_notional > 0:
                    step = rules.step_size or 1e-8
                    qty = round_step_size(
                        max(rules.min_qty, (rules.min_notional * 1.2) / book[1]) + step, step
                    )
                    test_px = round_step_size(book[0] * 0.95, rules.tick_size or 1e-8)
                    try:
                        await self._signed_request(
                            "POST",
                            "/order/test",
                            {
                                "symbol": test_symbol.upper(),
                                "side": "BUY",
                                "type": "LIMIT",
                                "timeInForce": "GTC",
                                "quantity": f"{qty:.{rules.base_precision}f}".rstrip("0").rstrip("."),
                                "price": f"{test_px:.{rules.quote_precision}f}".rstrip("0").rstrip("."),
                            },
                        )
                        self.order_validation_passed = True
                    except Exception as exc:
                        self.last_error = f"Spot /order/test failed: {exc}"
            return self.permissions
        except Exception as exc:
            self.permissions = ExchangePermissionStatus(
                configured=True,
                connected=False,
                verified=False,
                verification_error=str(exc),
                verified_at_utc=now_iso,
            )
            self.order_validation_passed = False
            self.last_error = str(exc)
            return self.permissions

    async def fetch_account(self) -> ExchangeAccountSummary:
        creds = self.credentials()
        if not creds.configured:
            return ExchangeAccountSummary(
                venue=self.venue,
                environment=creds.environment,
                configured=False,
                connected=False,
                account_label="Binance Spot (Not Configured)",
                error="Configure Binance Spot Testnet/Live API keys to load balances.",
            )
        try:
            acct = await self._signed_request("GET", "/account")
            if not isinstance(acct, dict):
                raise RuntimeError("Invalid Spot /account response.")
            balances: list[ExchangeBalance] = []
            usdt_free = 0.0
            usdt_total = 0.0
            for b in acct.get("balances") or []:
                free = float(b.get("free") or 0.0)
                locked = float(b.get("locked") or 0.0)
                tot = free + locked
                asset = str(b.get("asset") or "")
                if tot > 0 or asset in ("USDT", "USDC", "BTC", "ETH"):
                    balances.append(ExchangeBalance(asset=asset, free=free, locked=locked, total=tot))
                if asset == "USDT":
                    usdt_free = free
                    usdt_total = tot
            now_iso = datetime.now(UTC).isoformat()
            self.last_sync_utc = now_iso
            self.last_error = None
            return ExchangeAccountSummary(
                venue=self.venue,
                environment=creds.environment,
                configured=True,
                connected=True,
                account_label=f"Binance Spot ({creds.environment.value})",
                currency="USDT",
                total_balance=usdt_total,
                available_balance=usdt_free,
                balances=balances,
                synced_at_utc=now_iso,
            )
        except Exception as exc:
            self.last_error = str(exc)
            return ExchangeAccountSummary(
                venue=self.venue,
                environment=creds.environment,
                configured=True,
                connected=False,
                account_label=f"Binance Spot ({creds.environment.value})",
                error=str(exc),
            )

    async def fetch_open_orders(self, symbol: str | None = None) -> list[ExchangeOrderRecord]:
        creds = self.credentials()
        if not creds.configured:
            return []
        params = {"symbol": symbol.upper()} if symbol else {}
        data = await self._signed_request("GET", "/openOrders", params)
        rows = data if isinstance(data, list) else []
        out: list[ExchangeOrderRecord] = []
        for r in rows:
            ts_iso = datetime.fromtimestamp(int(r.get("time") or 0) / 1000.0, tz=UTC).isoformat() if r.get("time") else datetime.now(UTC).isoformat()
            out.append(
                ExchangeOrderRecord(
                    internal_order_id=f"spot-{r.get('orderId')}",
                    venue=self.venue,
                    environment=creds.environment,
                    exchange_order_id=str(r.get("orderId")),
                    client_order_id=str(r.get("clientOrderId") or ""),
                    symbol=str(r.get("symbol") or ""),
                    side=str(r.get("side") or ""),
                    order_type=str(r.get("type") or ""),
                    quantity=float(r.get("origQty") or 0.0),
                    executed_qty=float(r.get("executedQty") or 0.0),
                    price=float(r.get("price") or 0.0) or None,
                    stop_price=float(r.get("stopPrice") or 0.0) or None,
                    status=str(r.get("status") or "NEW"),
                    test_only=False,
                    created_at_utc=ts_iso,
                    updated_at_utc=ts_iso,
                )
            )
        return out

    async def fetch_order_status(self, symbol: str, order_id: str | int) -> dict[str, Any]:
        res = await self._signed_request("GET", "/order", {"symbol": symbol.upper(), "orderId": order_id})
        return res if isinstance(res, dict) else {}

    async def fetch_trades(self, symbol: str, limit: int = 50) -> list[ExchangeTradeRecord]:
        creds = self.credentials()
        if not creds.configured:
            return []
        data = await self._signed_request(
            "GET", "/myTrades", {"symbol": symbol.upper(), "limit": min(max(limit, 1), 1000)}
        )
        rows = data if isinstance(data, list) else []
        out: list[ExchangeTradeRecord] = []
        for r in rows:
            ts_iso = datetime.fromtimestamp(int(r.get("time") or 0) / 1000.0, tz=UTC).isoformat()
            out.append(
                ExchangeTradeRecord(
                    venue=self.venue,
                    environment=creds.environment,
                    trade_id=str(r.get("id")),
                    order_id=str(r.get("orderId")),
                    symbol=str(r.get("symbol") or symbol.upper()),
                    side="BUY" if r.get("isBuyer") else "SELL",
                    price=float(r.get("price") or 0.0),
                    quantity=float(r.get("qty") or 0.0),
                    quote_qty=float(r.get("quoteQty") or 0.0),
                    commission=float(r.get("commission") or 0.0),
                    commission_asset=str(r.get("commissionAsset") or ""),
                    is_maker=bool(r.get("isMaker", False)),
                    executed_at_utc=ts_iso,
                )
            )
        return out

    def calculate_realized_pnl(self, trades: list[ExchangeTradeRecord]) -> float:
        return _compute_fifo_realized_pnl(trades)

    async def place_order(
        self,
        req: ExchangeOrderRequest,
        *,
        approval_id: str,
        rules: ExchangeSymbolRules | None = None,
        reference_price: float | None = None,
    ) -> ExchangeOrderRecord:
        creds = self.credentials()
        internal_oid = f"sord_{uuid.uuid4().hex[:12]}"
        client_oid = req.client_order_id or internal_oid
        sym = req.symbol.strip().upper()

        rec = ExchangeOrderRecord(
            internal_order_id=internal_oid,
            venue=self.venue,
            environment=creds.environment,
            approval_id=approval_id,
            client_order_id=client_oid,
            symbol=sym,
            side=req.side.upper(),
            order_type=req.order_type.upper(),
            quantity=req.quantity,
            price=req.price,
            stop_price=req.stop_price,
            stop_loss=req.stop_loss,
            take_profit=req.take_profit,
            test_only=req.test_only,
            strategy_id=req.strategy_id,
        )

        if not creds.configured:
            rec.status = "REJECTED"
            rec.error_message = "Binance Spot credentials not configured."
            return rec
        if creds.environment == ExchangeEnvironment.LIVE and not req.test_only:
            if not (self.real_trading_authorized and req.allow_live and req.confirm):
                rec.status = "REJECTED"
                rec.error_message = "Binance Spot LIVE orders are blocked unless explicitly authorized and confirmed."
                return rec
        if self.permissions.withdrawals_enabled is True:
            rec.status = "REJECTED"
            rec.error_message = "API key has withdrawal permission enabled (blocked by security policy)."
            return rec

        eff_rules = rules or await self.fetch_symbol_rules(sym)
        filter_errs = validate_binance_filters(
            eff_rules,
            order_type=req.order_type,
            quantity=req.quantity,
            price=req.price,
            reference_price=reference_price,
        )
        if filter_errs:
            rec.status = "REJECTED"
            rec.error_message = "; ".join(filter_errs)
            return rec

        params: dict[str, Any] = {
            "symbol": sym,
            "side": req.side.upper(),
            "type": req.order_type.upper(),
            "quantity": f"{req.quantity:.{eff_rules.base_precision}f}".rstrip("0").rstrip("."),
            "newClientOrderId": client_oid,
        }
        if req.order_type.upper() == "LIMIT":
            params["timeInForce"] = req.time_in_force.upper()
            params["price"] = f"{float(req.price or 0.0):.{eff_rules.quote_precision}f}".rstrip("0").rstrip(".")

        path = "/order/test" if req.test_only else "/order"
        try:
            res = await self._signed_request("POST", path, params)
            if req.test_only:
                rec.status = "VALIDATED_TEST_ONLY"
            elif isinstance(res, dict):
                rec.exchange_order_id = str(res.get("orderId") or "")
                rec.status = str(res.get("status") or "NEW")
                rec.executed_qty = float(res.get("executedQty") or 0.0)
                fills = res.get("fills") or []
                if fills:
                    tot_q = sum(float(f.get("qty") or 0.0) for f in fills)
                    if tot_q > 0:
                        rec.avg_fill_price = sum(float(f.get("price") or 0.0) * float(f.get("qty") or 0.0) for f in fills) / tot_q
                    rec.commission = sum(float(f.get("commission") or 0.0) for f in fills)
                    rec.commission_asset = str(fills[0].get("commissionAsset") or "")
            rec.updated_at_utc = datetime.now(UTC).isoformat()
            return rec
        except Exception as exc:
            rec.status = "REJECTED"
            rec.error_message = str(exc)
            rec.updated_at_utc = datetime.now(UTC).isoformat()
            return rec

    async def cancel_order(self, symbol: str, order_id: str | int) -> tuple[bool, str, dict[str, Any]]:
        try:
            res = await self._signed_request("DELETE", "/order", {"symbol": symbol.upper(), "orderId": order_id})
            return True, "CANCELLED", res if isinstance(res, dict) else {}
        except Exception as exc:
            return False, str(exc), {}
