"""Dedicated Binance USD-M Futures Execution Adapter (Official Futures REST API).

Strictly separated from Spot and MT5 (separate credentials, URLs, margin, positions,
position mode, leverage, funding fees, commission, and protective SL/TP orders).
"""

from __future__ import annotations

import uuid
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
    ExchangePositionRecord,
    ExchangeSymbolRules,
    ExchangeTradeRecord,
    ExchangeVenue,
    ExecutionCapability,
)

FUTURES_BASE_URLS: dict[ExchangeEnvironment, str] = {
    ExchangeEnvironment.DEMO: "https://demo-fapi.binance.com",
    ExchangeEnvironment.TESTNET: "https://testnet.binancefuture.com",
    ExchangeEnvironment.LIVE: "https://fapi.binance.com",
    ExchangeEnvironment.DISABLED: "",
}
_USER_AGENT = "AI-Autonomous-Trading-System/1.0"


def _parse_futures_symbol_rules(raw: dict[str, Any]) -> ExchangeSymbolRules:
    filters = {f.get("filterType"): f for f in (raw.get("filters") or []) if isinstance(f, dict)}
    pf = filters.get("PRICE_FILTER") or {}
    ls = filters.get("LOT_SIZE") or {}
    mls = filters.get("MARKET_LOT_SIZE") or {}
    nt = filters.get("MIN_NOTIONAL") or {}
    return ExchangeSymbolRules(
        venue=ExchangeVenue.BINANCE_FUTURES,
        symbol=str(raw.get("symbol") or "").upper(),
        status=str(raw.get("status") or "UNKNOWN").upper(),
        base_asset=str(raw.get("baseAsset") or ""),
        quote_asset=str(raw.get("quoteAsset") or ""),
        margin_asset=str(raw.get("marginAsset") or ""),
        contract_type=str(raw.get("contractType") or "PERPETUAL"),
        tick_size=float(pf.get("tickSize") or 0.0),
        step_size=float(ls.get("stepSize") or 0.0),
        min_qty=float(ls.get("minQty") or 0.0),
        max_qty=float(ls.get("maxQty") or 0.0),
        min_notional=float(nt.get("notional") or 0.0),
        market_min_qty=float(mls.get("minQty") or 0.0) or None,
        market_step_size=float(mls.get("stepSize") or 0.0) or None,
        base_precision=int(raw.get("quantityPrecision") or 3),
        quote_precision=int(raw.get("pricePrecision") or 2),
        order_types=[str(x) for x in (raw.get("orderTypes") or [])],
    )


class BinanceFuturesExecutionAdapter:
    venue = ExchangeVenue.BINANCE_FUTURES
    provider_id = "binance_futures_public"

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
        return FUTURES_BASE_URLS.get(eff, "")

    def capability(self) -> ExecutionCapability:
        creds = self.credentials()
        if creds.environment == ExchangeEnvironment.DISABLED or not creds.configured:
            return ExecutionCapability.DATA_ONLY
        if self.permissions.withdrawals_enabled is True:
            return ExecutionCapability.DISABLED
        if creds.environment in (ExchangeEnvironment.DEMO, ExchangeEnvironment.TESTNET):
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
        self, method: str, path: str, params: dict[str, Any] | None = None
    ) -> dict[str, Any] | list[Any]:
        creds = self.credentials()
        if not creds.configured:
            raise RuntimeError("Binance Futures credentials are not configured.")
        root = self.base_url(creds.environment)
        if not root:
            raise RuntimeError("Binance Futures execution environment is DISABLED.")
        qs = build_signed_query(params or {}, creds.api_secret)
        url = f"{root}{path}?{qs}"
        headers = {"X-MBX-APIKEY": creds.api_key}
        client, owns = await self._http()
        try:
            resp = await client.request(method, url, headers=headers)
            if resp.status_code != 200:
                raise RuntimeError(f"Binance Futures HTTP {resp.status_code}: {resp.text[:220]}")
            return resp.json()
        finally:
            if owns:
                await client.aclose()

    async def fetch_symbol_rules(self, symbol: str, *, force: bool = False) -> ExchangeSymbolRules:
        sym = symbol.strip().upper()
        if not force and sym in self._rules_cache:
            return self._rules_cache[sym]
        creds = self.credentials()
        root = self.base_url(creds.environment) or "https://fapi.binance.com"
        client, owns = await self._http()
        try:
            r = await client.get(f"{root}/fapi/v1/exchangeInfo")
            if r.status_code != 200:
                raise RuntimeError(f"Binance Futures exchangeInfo HTTP {r.status_code}: {r.text[:180]}")
            for s in r.json().get("symbols") or []:
                parsed = _parse_futures_symbol_rules(s)
                self._rules_cache[parsed.symbol] = parsed
            if sym not in self._rules_cache:
                raise RuntimeError(f"Symbol '{sym}' not found on Binance Futures.")
            return self._rules_cache[sym]
        finally:
            if owns:
                await client.aclose()

    async def fetch_reference_price(self, symbol: str) -> tuple[float, float] | None:
        sym = symbol.strip().upper()
        creds = self.credentials()
        root = self.base_url(creds.environment) or "https://fapi.binance.com"
        client, owns = await self._http()
        try:
            r = await client.get(f"{root}/fapi/v1/ticker/bookTicker", params={"symbol": sym})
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
                verification_error="Binance Futures credentials not configured.",
                verified_at_utc=now_iso,
            )
            self.order_validation_passed = False
            return self.permissions
        try:
            acct = await self._signed_request("GET", "/fapi/v2/account")
            if not isinstance(acct, dict):
                raise RuntimeError("Invalid Futures /fapi/v2/account payload.")
            can_trade = bool(acct.get("canTrade", False))
            withdrawals_enabled: bool | None = (
                False if creds.environment in (ExchangeEnvironment.DEMO, ExchangeEnvironment.TESTNET) else None
            )
            self.permissions = ExchangePermissionStatus(
                configured=True,
                connected=True,
                verified=True,
                can_read=True,
                can_trade=can_trade,
                spot_enabled=False,
                futures_enabled=can_trade,
                withdrawals_enabled=withdrawals_enabled,
                account_type="USD_M_FUTURES",
                permissions=["FUTURES"] if can_trade else ["READ_ONLY"],
                verification_error=None,
                verified_at_utc=now_iso,
            )
            self.last_error = None
            self.order_validation_passed = False
            if can_trade:
                rules = await self.fetch_symbol_rules(test_symbol, force=True)
                book = await self.fetch_reference_price(test_symbol)
                if book and rules.min_notional > 0:
                    step = rules.step_size or 0.001
                    qty = round_step_size(
                        max(rules.min_qty, (rules.min_notional * 1.2) / book[1]) + step, step
                    )
                    test_px = round_step_size(book[0] * 0.95, rules.tick_size or 0.1)
                    try:
                        await self._signed_request(
                            "POST",
                            "/fapi/v1/order/test",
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
                        self.last_error = f"Futures /fapi/v1/order/test failed: {exc}"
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

    async def fetch_position_mode(self) -> str:
        res = await self._signed_request("GET", "/fapi/v1/positionSide/dual")
        if isinstance(res, dict) and res.get("dualSidePosition") is True:
            return "HEDGE"
        return "ONE_WAY"

    async def fetch_income(self, income_type: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        creds = self.credentials()
        if not creds.configured:
            return []
        params: dict[str, Any] = {"limit": min(max(limit, 1), 1000)}
        if income_type:
            params["incomeType"] = income_type.upper()
        data = await self._signed_request("GET", "/fapi/v1/income", params)
        return list(data) if isinstance(data, list) else []

    async def fetch_account(self) -> ExchangeAccountSummary:
        creds = self.credentials()
        if not creds.configured:
            return ExchangeAccountSummary(
                venue=self.venue,
                environment=creds.environment,
                configured=False,
                connected=False,
                account_label="Binance Futures (Not Configured)",
                error="Configure Binance Futures Testnet/Live API keys to load margin & positions.",
            )
        try:
            acct = await self._signed_request("GET", "/fapi/v2/account")
            if not isinstance(acct, dict):
                raise RuntimeError("Invalid Futures /fapi/v2/account payload.")
            pos_mode = "ONE_WAY"
            try:
                pos_mode = await self.fetch_position_mode()
            except Exception:
                pass
            balances: list[ExchangeBalance] = []
            for a in acct.get("assets") or []:
                wb = float(a.get("walletBalance") or 0.0)
                upnl = float(a.get("unrealizedProfit") or 0.0)
                mb = float(a.get("marginBalance") or 0.0)
                ab = float(a.get("availableBalance") or 0.0)
                asset = str(a.get("asset") or "")
                if wb != 0 or mb != 0 or asset in ("USDT", "USDC"):
                    balances.append(
                        ExchangeBalance(
                            asset=asset,
                            free=ab,
                            locked=max(0.0, wb - ab),
                            total=wb,
                            wallet_balance=wb,
                            unrealized_pnl=upnl,
                            margin_balance=mb,
                            available_balance=ab,
                        )
                    )
            realized_total = 0.0
            commission_total = 0.0
            funding_total = 0.0
            try:
                inc = await self.fetch_income(limit=100)
                for row in inc:
                    itype = str(row.get("incomeType") or "").upper()
                    val = float(row.get("income") or 0.0)
                    if itype == "REALIZED_PNL":
                        realized_total += val
                    elif itype == "COMMISSION":
                        commission_total += val
                    elif itype == "FUNDING_FEE":
                        funding_total += val
            except Exception:
                pass
            total_wallet = float(acct.get("totalWalletBalance") or 0.0)
            total_margin = float(acct.get("totalMarginBalance") or 0.0)
            avail_bal = float(acct.get("availableBalance") or 0.0)
            total_upnl = float(acct.get("totalUnrealizedProfit") or 0.0)
            used_margin = float(acct.get("totalInitialMargin") or 0.0)
            now_iso = datetime.now(UTC).isoformat()
            self.last_sync_utc = now_iso
            self.last_error = None
            return ExchangeAccountSummary(
                venue=self.venue,
                environment=creds.environment,
                configured=True,
                connected=True,
                account_label=f"Binance USD-M Futures ({creds.environment.value})",
                currency="USDT",
                total_balance=total_wallet,
                available_balance=avail_bal,
                margin_balance=total_margin,
                used_margin=used_margin,
                unrealized_pnl=total_upnl,
                position_mode=pos_mode,
                realized_pnl_total=round(realized_total, 8),
                fees_total=round(commission_total, 8),
                funding_fees_total=round(funding_total, 8),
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
                account_label=f"Binance USD-M Futures ({creds.environment.value})",
                error=str(exc),
            )

    async def fetch_positions(self, symbol: str | None = None) -> list[ExchangePositionRecord]:
        creds = self.credentials()
        if not creds.configured:
            return []
        params = {"symbol": symbol.upper()} if symbol else {}
        data = await self._signed_request("GET", "/fapi/v2/positionRisk", params)
        rows = data if isinstance(data, list) else []
        out: list[ExchangePositionRecord] = []
        for r in rows:
            amt = float(r.get("positionAmt") or 0.0)
            if abs(amt) <= 1e-12:
                continue
            out.append(
                ExchangePositionRecord(
                    venue=self.venue,
                    environment=creds.environment,
                    symbol=str(r.get("symbol") or ""),
                    position_side=str(r.get("positionSide") or "BOTH"),
                    direction="BUY" if amt > 0 else "SELL",
                    quantity=abs(amt),
                    entry_price=float(r.get("entryPrice") or 0.0),
                    mark_price=float(r.get("markPrice") or 0.0),
                    liquidation_price=float(r.get("liquidationPrice") or 0.0) or None,
                    leverage=int(float(r.get("leverage") or 1)),
                    margin_type=str(r.get("marginType") or "cross"),
                    isolated_margin=float(r.get("isolatedMargin") or 0.0),
                    unrealized_pnl=float(r.get("unRealizedProfit") or 0.0),
                )
            )
        return out

    async def fetch_open_orders(self, symbol: str | None = None) -> list[ExchangeOrderRecord]:
        creds = self.credentials()
        if not creds.configured:
            return []
        params = {"symbol": symbol.upper()} if symbol else {}
        data = await self._signed_request("GET", "/fapi/v1/openOrders", params)
        rows = data if isinstance(data, list) else []
        out: list[ExchangeOrderRecord] = []
        for r in rows:
            ts_iso = datetime.fromtimestamp(int(r.get("time") or 0) / 1000.0, tz=UTC).isoformat() if r.get("time") else datetime.now(UTC).isoformat()
            out.append(
                ExchangeOrderRecord(
                    internal_order_id=f"fut-{r.get('orderId')}",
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
                    reduce_only=bool(r.get("reduceOnly", False)),
                    status=str(r.get("status") or "NEW"),
                    test_only=False,
                    created_at_utc=ts_iso,
                    updated_at_utc=ts_iso,
                )
            )
        return out

    async def fetch_order_status(self, symbol: str, order_id: str | int) -> dict[str, Any]:
        res = await self._signed_request("GET", "/fapi/v1/order", {"symbol": symbol.upper(), "orderId": order_id})
        return res if isinstance(res, dict) else {}

    async def fetch_trades(self, symbol: str, limit: int = 50) -> list[ExchangeTradeRecord]:
        creds = self.credentials()
        if not creds.configured:
            return []
        data = await self._signed_request(
            "GET", "/fapi/v1/userTrades", {"symbol": symbol.upper(), "limit": min(max(limit, 1), 1000)}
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
                    side=str(r.get("side") or ("BUY" if r.get("buyer") else "SELL")),
                    price=float(r.get("price") or 0.0),
                    quantity=float(r.get("qty") or 0.0),
                    quote_qty=float(r.get("quoteQty") or 0.0),
                    commission=float(r.get("commission") or 0.0),
                    commission_asset=str(r.get("commissionAsset") or ""),
                    realized_pnl=float(r.get("realizedPnl") or 0.0),
                    is_maker=bool(r.get("maker", False)),
                    executed_at_utc=ts_iso,
                )
            )
        return out

    async def place_order(
        self,
        req: ExchangeOrderRequest,
        *,
        approval_id: str,
        rules: ExchangeSymbolRules | None = None,
        reference_price: float | None = None,
    ) -> ExchangeOrderRecord:
        creds = self.credentials()
        internal_oid = f"ford_{uuid.uuid4().hex[:12]}"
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
            reduce_only=req.reduce_only,
            test_only=req.test_only,
            strategy_id=req.strategy_id,
        )

        if not creds.configured:
            rec.status = "REJECTED"
            rec.error_message = "Binance Futures credentials not configured."
            return rec
        if creds.environment == ExchangeEnvironment.LIVE and not req.test_only:
            if not (self.real_trading_authorized and req.allow_live and req.confirm):
                rec.status = "REJECTED"
                rec.error_message = "Binance Futures LIVE orders are blocked unless explicitly authorized and confirmed."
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
            reduce_only=(req.reduce_only or req.close_position),
        )
        if filter_errs:
            rec.status = "REJECTED"
            rec.error_message = "; ".join(filter_errs)
            return rec

        params: dict[str, Any] = {
            "symbol": sym,
            "side": req.side.upper(),
            "type": req.order_type.upper(),
            "newClientOrderId": client_oid,
        }
        if not req.close_position:
            params["quantity"] = f"{req.quantity:.{eff_rules.base_precision}f}".rstrip("0").rstrip(".")
        if req.reduce_only:
            params["reduceOnly"] = "true"
        if req.close_position:
            params["closePosition"] = "true"
        if req.order_type.upper() == "LIMIT":
            params["timeInForce"] = req.time_in_force.upper()
            params["price"] = f"{float(req.price or 0.0):.{eff_rules.quote_precision}f}".rstrip("0").rstrip(".")
        if req.order_type.upper() in ("STOP_MARKET", "TAKE_PROFIT_MARKET"):
            if req.stop_price is None or req.stop_price <= 0:
                rec.status = "REJECTED"
                rec.error_message = f"{req.order_type.upper()} requires stop_price."
                return rec
            params["stopPrice"] = f"{float(req.stop_price):.{eff_rules.quote_precision}f}".rstrip("0").rstrip(".")

        path = "/fapi/v1/order/test" if req.test_only else "/fapi/v1/order"
        try:
            res = await self._signed_request("POST", path, params)
            if req.test_only:
                rec.status = "VALIDATED_TEST_ONLY"
            elif isinstance(res, dict):
                rec.exchange_order_id = str(res.get("orderId") or "")
                rec.status = str(res.get("status") or "NEW")
                rec.executed_qty = float(res.get("executedQty") or 0.0)
                rec.avg_fill_price = float(res.get("avgPrice") or 0.0) or None
            rec.updated_at_utc = datetime.now(UTC).isoformat()
            return rec
        except Exception as exc:
            rec.status = "REJECTED"
            rec.error_message = str(exc)
            rec.updated_at_utc = datetime.now(UTC).isoformat()
            return rec

    async def place_protective_orders(
        self,
        *,
        symbol: str,
        entry_side: str,
        quantity: float,
        stop_loss: float | None,
        take_profit: float | None,
        approval_id: str,
        test_only: bool = True,
        allow_live: bool = False,
        confirm: bool = False,
    ) -> list[ExchangeOrderRecord]:
        """Attach separate STOP_MARKET and TAKE_PROFIT_MARKET reduceOnly protective orders."""
        exit_side = "SELL" if entry_side.upper() == "BUY" else "BUY"
        out: list[ExchangeOrderRecord] = []
        if stop_loss is not None and stop_loss > 0:
            out.append(
                await self.place_order(
                    ExchangeOrderRequest(
                        venue=self.venue,
                        symbol=symbol,
                        side=exit_side,
                        order_type="STOP_MARKET",
                        quantity=quantity,
                        stop_price=stop_loss,
                        reduce_only=True,
                        test_only=test_only,
                        allow_live=allow_live,
                        confirm=confirm,
                    ),
                    approval_id=approval_id,
                )
            )
        if take_profit is not None and take_profit > 0:
            out.append(
                await self.place_order(
                    ExchangeOrderRequest(
                        venue=self.venue,
                        symbol=symbol,
                        side=exit_side,
                        order_type="TAKE_PROFIT_MARKET",
                        quantity=quantity,
                        stop_price=take_profit,
                        reduce_only=True,
                        test_only=test_only,
                        allow_live=allow_live,
                        confirm=confirm,
                    ),
                    approval_id=approval_id,
                )
            )
        return out

    async def cancel_order(self, symbol: str, order_id: str | int) -> tuple[bool, str, dict[str, Any]]:
        try:
            res = await self._signed_request(
                "DELETE", "/fapi/v1/order", {"symbol": symbol.upper(), "orderId": order_id}
            )
            return True, "CANCELLED", res if isinstance(res, dict) else {}
        except Exception as exc:
            return False, str(exc), {}
