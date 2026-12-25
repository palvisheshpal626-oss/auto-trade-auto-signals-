"""Multi-Venue Exchange Execution Orchestrator integrated with M18 Risk Firewall & M19.

Strictly separates MT5 DEMO, Binance Spot, and Binance USD-M Futures accounts, balances,
positions, orders, fees, and history. Never routes Binance orders through MT5 and never
marks any instrument executable without verified connectivity, permissions, and order tests.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.execution.binance_futures_adapter import BinanceFuturesExecutionAdapter
from app.execution.binance_spot_adapter import BinanceSpotExecutionAdapter
from app.execution.exchange_credentials import ExchangeCredentialVault
from app.execution.exchange_models import (
    ExchangeAccountSummary,
    ExchangeEnvironment,
    ExchangeOrderRecord,
    ExchangeOrderRequest,
    ExchangePositionRecord,
    ExchangeReconciliationResult,
    ExchangeTradeRecord,
    ExchangeVenue,
    ExchangeVenueStatus,
    ExecutionCapability,
)
from app.execution.exchange_store import ExchangeExecutionStore
from app.risk.models import RiskAccountSnapshot, RiskValidationRequest


class ExchangeExecutionOrchestrator:
    """Centralized coordinator for exchange adapters gated by M18 IndependentRiskEngine."""

    def __init__(
        self,
        *,
        vault_dir: Path,
        settings: Any,
        sqlite_store: Any,
        risk_engine: Any,
        spot_adapter: BinanceSpotExecutionAdapter | None = None,
        futures_adapter: BinanceFuturesExecutionAdapter | None = None,
    ) -> None:
        self.vault = ExchangeCredentialVault(vault_dir=vault_dir, settings=settings)
        self.store = ExchangeExecutionStore(sqlite_store)
        self.risk_engine = risk_engine
        self.spot = spot_adapter or BinanceSpotExecutionAdapter(self.vault)
        self.futures = futures_adapter or BinanceFuturesExecutionAdapter(self.vault)

    def adapter(self, venue: ExchangeVenue) -> BinanceSpotExecutionAdapter | BinanceFuturesExecutionAdapter:
        if venue == ExchangeVenue.BINANCE_SPOT:
            return self.spot
        if venue == ExchangeVenue.BINANCE_FUTURES:
            return self.futures
        raise ValueError(f"Unsupported exchange venue: {venue}")

    def parse_venue(self, venue_str: str) -> ExchangeVenue:
        v = venue_str.strip().upper().replace("-", "_")
        if v in ("BINANCE_SPOT", "SPOT"):
            return ExchangeVenue.BINANCE_SPOT
        if v in ("BINANCE_FUTURES", "FUTURES", "BINANCE_USDM"):
            return ExchangeVenue.BINANCE_FUTURES
        raise ValueError(f"Unsupported execution venue '{venue_str}'. Valid: binance-spot, binance-futures.")

    def get_venue_status(self, venue: ExchangeVenue) -> ExchangeVenueStatus:
        ad = self.adapter(venue)
        creds = ad.credentials()
        return ExchangeVenueStatus(
            venue=venue,
            provider_id=ad.provider_id,
            environment=creds.environment,
            capability=ad.capability(),
            credential_source=creds.source,
            api_key_masked=creds.masked_key,
            base_url=ad.base_url(creds.environment),
            real_trading_authorized=bool(ad.real_trading_authorized),
            permissions=ad.permissions,
            order_validation_passed=bool(ad.order_validation_passed),
            supported_trading_symbols_count=len(ad._rules_cache),
            last_sync_utc=ad.last_sync_utc,
            last_error=ad.last_error,
        )

    def get_registry_capability_for_provider(self, provider_id: str) -> tuple[ExecutionCapability, bool]:
        """Authoritative capability status for MarketRegistryService."""
        if provider_id == "binance_spot_public":
            cap = self.spot.capability()
            return cap, cap in (ExecutionCapability.DEMO_EXECUTABLE, ExecutionCapability.LIVE_EXECUTABLE)
        if provider_id == "binance_futures_public":
            cap = self.futures.capability()
            return cap, cap in (ExecutionCapability.DEMO_EXECUTABLE, ExecutionCapability.LIVE_EXECUTABLE)
        if provider_id == "biquote_market_data":
            # biquote.io has zero execution endpoints (read-only market data & calendar feed)
            return ExecutionCapability.DATA_ONLY, False
        return ExecutionCapability.DATA_ONLY, False

    def get_provider_capability_matrix(self, mt5_svc: Any = None, exec_engine: Any = None) -> list[dict[str, Any]]:
        mt5_ok = bool(mt5_svc is not None and mt5_svc.health_check().get("status") == "connected")
        live_enabled = bool(getattr(getattr(exec_engine, "settings", None), "allow_live_execution", False))
        spot_st = self.get_venue_status(ExchangeVenue.BINANCE_SPOT)
        fut_st = self.get_venue_status(ExchangeVenue.BINANCE_FUTURES)
        return [
            {
                "provider_id": "mt5_broker_terminal",
                "name": "MetaTrader 5 (DEMO)",
                "market_data": mt5_ok,
                "historical_candles": mt5_ok,
                "live_ticks": mt5_ok,
                "execution_capability": ExecutionCapability.DEMO_EXECUTABLE.value if mt5_ok else ExecutionCapability.DISABLED.value,
                "execution_available": mt5_ok,
                "live_trading_enabled": False,
                "environment": "MT5_DEMO",
                "note": "MT5 LIVE permanently disabled (allow_live_execution=false)." if not live_enabled else "MT5 LIVE flag enabled.",
            },
            {
                "provider_id": "binance_spot_public",
                "name": "Binance Spot",
                "market_data": True,
                "historical_candles": True,
                "live_ticks": True,
                "execution_capability": spot_st.capability.value,
                "execution_available": spot_st.capability in (ExecutionCapability.DEMO_EXECUTABLE, ExecutionCapability.LIVE_EXECUTABLE),
                "live_trading_enabled": spot_st.capability == ExecutionCapability.LIVE_EXECUTABLE,
                "environment": spot_st.environment.value,
                "configured": spot_st.permissions.configured,
                "verified": spot_st.permissions.verified,
                "credential_source": spot_st.credential_source,
                "note": (
                    "Dedicated Spot REST adapter ready; configure Testnet or read-only Live API keys & verify to enable."
                    if not spot_st.permissions.configured
                    else (spot_st.last_error or "Spot execution adapter verified.")
                ),
            },
            {
                "provider_id": "binance_futures_public",
                "name": "Binance USD-M Futures",
                "market_data": True,
                "historical_candles": True,
                "live_ticks": True,
                "execution_capability": fut_st.capability.value,
                "execution_available": fut_st.capability in (ExecutionCapability.DEMO_EXECUTABLE, ExecutionCapability.LIVE_EXECUTABLE),
                "live_trading_enabled": fut_st.capability == ExecutionCapability.LIVE_EXECUTABLE,
                "environment": fut_st.environment.value,
                "configured": fut_st.permissions.configured,
                "verified": fut_st.permissions.verified,
                "credential_source": fut_st.credential_source,
                "note": (
                    "Dedicated USD-M Futures adapter ready (isolated margin/positions/funding); configure Testnet or Live keys & verify."
                    if not fut_st.permissions.configured
                    else (fut_st.last_error or "Futures execution adapter verified.")
                ),
            },
            {
                "provider_id": "biquote_market_data",
                "name": "biquote.io Market Data & Calendar",
                "market_data": True,
                "historical_candles": True,
                "live_ticks": True,
                "execution_capability": ExecutionCapability.DATA_ONLY.value,
                "execution_available": False,
                "live_trading_enabled": False,
                "environment": "READ_ONLY",
                "configured": True,
                "verified": True,
                "note": "Read-only public market data & economic calendar API (no order execution endpoints exist).",
            },
        ]

    async def save_credentials(
        self,
        venue: ExchangeVenue,
        *,
        api_key: str,
        api_secret: str,
        environment: ExchangeEnvironment,
    ) -> dict[str, Any]:
        # Reset verification state whenever credentials change
        ad = self.adapter(venue)
        ad.permissions = ad.permissions.model_copy(
            update={"configured": True, "connected": False, "verified": False, "can_trade": False, "withdrawals_enabled": None}
        )
        ad.order_validation_passed = False
        ad.real_trading_authorized = False
        return self.vault.save(venue, api_key=api_key, api_secret=api_secret, environment=environment)

    async def delete_credentials(self, venue: ExchangeVenue) -> bool:
        ad = self.adapter(venue)
        ad.permissions = ad.permissions.model_copy(
            update={"configured": False, "connected": False, "verified": False, "can_trade": False, "withdrawals_enabled": None}
        )
        ad.order_validation_passed = False
        ad.real_trading_authorized = False
        return self.vault.delete(venue)

    async def verify_venue(self, venue: ExchangeVenue, test_symbol: str = "BTCUSDT") -> ExchangeVenueStatus:
        ad = self.adapter(venue)
        await ad.verify_connection_and_permissions(test_symbol=test_symbol)
        return self.get_venue_status(venue)

    async def sync_venue(self, venue: ExchangeVenue, symbols: list[str] | None = None) -> dict[str, Any]:
        ad = self.adapter(venue)
        acct = await ad.fetch_account()
        open_orders: list[ExchangeOrderRecord] = []
        positions: list[ExchangePositionRecord] = []
        trades: list[ExchangeTradeRecord] = []
        if acct.connected:
            try:
                open_orders = await ad.fetch_open_orders()
                for o in open_orders:
                    self.store.upsert_order(o)
            except Exception as exc:
                acct.error = acct.error or f"Open orders sync failed: {exc}"
            if venue == ExchangeVenue.BINANCE_FUTURES and isinstance(ad, BinanceFuturesExecutionAdapter):
                try:
                    positions = await ad.fetch_positions()
                    self.store.replace_positions(venue, positions)
                    acct.open_positions_count = len(positions)
                except Exception as exc:
                    acct.error = acct.error or f"Positions sync failed: {exc}"
            for sym in (symbols or ["BTCUSDT", "ETHUSDT"]):
                try:
                    trades.extend(await ad.fetch_trades(sym, limit=50))
                except Exception:
                    pass
            if trades:
                self.store.upsert_trades(trades)
            if venue == ExchangeVenue.BINANCE_SPOT and isinstance(ad, BinanceSpotExecutionAdapter):
                acct.realized_pnl_total = ad.calculate_realized_pnl(trades)
                acct.fees_total = round(sum(t.commission for t in trades), 8)
            acct.open_orders_count = len(open_orders)
            acct.trades_count = len(trades)
            self.store.save_account_snapshot(acct)
        return {
            "venue": venue.value,
            "account": acct.model_dump(mode="json"),
            "open_orders_count": len(open_orders),
            "positions_count": len(positions),
            "trades_synced": len(trades),
        }

    async def submit_order(self, req: ExchangeOrderRequest) -> dict[str, Any]:
        """Execute an exchange order strictly through M18 25-rule Risk Firewall + exchange adapter."""
        ad = self.adapter(req.venue)
        creds = ad.credentials()
        sym = req.symbol.strip().upper()
        if not creds.configured:
            return {
                "approved": False,
                "stage": "CREDENTIALS",
                "error": f"{req.venue.value} credentials not configured.",
            }
        if req.venue == ExchangeVenue.BINANCE_SPOT and req.order_type.upper() in ("STOP_MARKET", "TAKE_PROFIT_MARKET"):
            # Spot single-order endpoint requires STOP_LOSS_LIMIT or OCO for protective stops
            pass

        # 1. Fetch live rules, reference bid/ask, and live isolated account snapshot
        try:
            rules = await ad.fetch_symbol_rules(sym)
        except Exception as exc:
            return {"approved": False, "stage": "SYMBOL_RULES", "error": str(exc)}
        book = await ad.fetch_reference_price(sym)
        if book is None:
            return {"approved": False, "stage": "QUOTE", "error": f"Unable to retrieve fresh {req.venue.value} quote for {sym}."}
        bid, ask = book
        ref_px = ask if req.side.upper() == "BUY" else bid
        acct = await ad.fetch_account()
        if not acct.connected or acct.total_balance is None or acct.available_balance is None:
            return {"approved": False, "stage": "ACCOUNT", "error": acct.error or f"{req.venue.value} account unavailable."}

        open_pos_list: list[dict[str, Any]] = []
        leverage = 1
        if req.venue == ExchangeVenue.BINANCE_FUTURES and isinstance(ad, BinanceFuturesExecutionAdapter):
            try:
                fpos = await ad.fetch_positions()
                for fp in fpos:
                    open_pos_list.append(
                        {
                            "symbol": fp.symbol,
                            "direction": fp.direction,
                            "volume": fp.quantity,
                            "entry_price": fp.entry_price,
                            "current_price": fp.mark_price,
                            "contract_size": 1.0,
                        }
                    )
                    if fp.symbol == sym:
                        leverage = max(1, fp.leverage)
            except Exception:
                pass

        acct_override = RiskAccountSnapshot(
            account_context="LIVE" if (creds.environment == ExchangeEnvironment.LIVE and not req.test_only) else "PAPER",
            account_id=f"{req.venue.value}_{creds.environment.value}",
            currency=acct.currency or "USDT",
            balance=float(acct.total_balance),
            equity=float(acct.margin_balance if acct.margin_balance is not None else acct.total_balance),
            free_margin=float(acct.available_balance),
            used_margin=float(acct.used_margin or 0.0),
            leverage=leverage,
            open_positions=open_pos_list,
        )

        # 2. Enforce M18 25-Rule Risk Firewall (NEVER bypassed!)
        intent_id = req.client_order_id or f"ex_{uuid.uuid4().hex[:12]}"
        stop_loss = req.stop_loss or req.stop_price
        if stop_loss is None and not req.reduce_only and not req.close_position:
            return {
                "approved": False,
                "stage": "M18_RISK_FIREWALL",
                "error": "R17_MISSING_STOP_LOSS: Non-reduceOnly orders require an explicit protective stop_loss.",
            }

        risk_req = RiskValidationRequest(
            trade_intent_id=intent_id,
            symbol=sym,
            asset_class="CRYPTO",
            timeframe=req.timeframe,
            direction=req.side.upper(),
            entry_price=req.price or ref_px,
            stop_loss=stop_loss,
            take_profit=req.take_profit,
            strategy_id=req.strategy_id,
            account_context="LIVE" if (creds.environment == ExchangeEnvironment.LIVE and not req.test_only) else "PAPER",
            bid=bid,
            ask=ask,
            quote_timestamp_utc=datetime.now(UTC).isoformat(),
            suggested_volume=req.quantity,
            account_override=acct_override,
            provider=ad.provider_id,
            symbol_spec_override={
                "contract_size": 1.0,
                "point_size": rules.tick_size or 0.01,
                "pip_size": rules.tick_size or 0.01,
                "tick_size": rules.tick_size or 0.01,
                "tick_value": rules.tick_size or 0.01,
                "volume_min": rules.min_qty,
                "volume_max": rules.max_qty or 1_000_000.0,
                "volume_step": rules.step_size,
                "min_notional": rules.min_notional,
            },
        )
        risk_res = self.risk_engine.validate_trade_intent(risk_req)
        if not risk_res.approved or risk_res.approved_order is None:
            rej = risk_res.rejection
            return {
                "approved": False,
                "stage": "M18_RISK_FIREWALL",
                "blocking_rule_id": rej.blocking_rule_id if rej else "UNKNOWN",
                "audit_code": rej.audit_code if rej else "REJECTED",
                "error": rej.reason if rej else "Rejected by M18 Risk Firewall.",
                "rule_evaluations": [e.model_dump(mode="json") for e in risk_res.rule_evaluations],
            }

        # 3. Dispatch through dedicated exchange adapter (never MT5!)
        order = await ad.place_order(
            req,
            approval_id=risk_res.approved_order.approval_id,
            rules=rules,
            reference_price=ref_px,
        )
        self.store.upsert_order(order)

        protective_orders: list[dict[str, Any]] = []
        if (
            req.venue == ExchangeVenue.BINANCE_FUTURES
            and isinstance(ad, BinanceFuturesExecutionAdapter)
            and order.status not in ("REJECTED",)
            and (req.stop_loss or req.take_profit)
            and not req.reduce_only
            and not req.close_position
        ):
            prot = await ad.place_protective_orders(
                symbol=sym,
                entry_side=req.side,
                quantity=req.quantity,
                stop_loss=req.stop_loss,
                take_profit=req.take_profit,
                approval_id=risk_res.approved_order.approval_id,
                test_only=req.test_only,
                allow_live=req.allow_live,
                confirm=req.confirm,
            )
            for po in prot:
                self.store.upsert_order(po)
                protective_orders.append(po.model_dump(mode="json"))

        return {
            "approved": order.status != "REJECTED",
            "stage": "EXCHANGE_ADAPTER",
            "approval_id": risk_res.approved_order.approval_id,
            "order": order.model_dump(mode="json"),
            "protective_orders": protective_orders,
            "error": order.error_message,
        }

    async def cancel_order(self, venue: ExchangeVenue, symbol: str, order_id: str) -> dict[str, Any]:
        ad = self.adapter(venue)
        ok, msg, raw = await ad.cancel_order(symbol, order_id)
        if ok:
            for existing in self.store.list_orders(venue, limit=200):
                if existing.exchange_order_id == str(order_id) and existing.symbol == symbol.upper():
                    existing.status = "CANCELLED"
                    existing.updated_at_utc = datetime.now(UTC).isoformat()
                    self.store.upsert_order(existing)
        return {"cancelled": ok, "message": msg, "exchange_response": raw}

    async def reconcile_venue(self, venue: ExchangeVenue) -> ExchangeReconciliationResult:
        ad = self.adapter(venue)
        creds = ad.credentials()
        if not creds.configured:
            rec = ExchangeReconciliationResult(
                venue=venue,
                environment=creds.environment,
                status="UNAVAILABLE",
                error=f"{venue.value} credentials not configured.",
            )
            self.store.append_reconciliation(rec)
            return rec
        try:
            ex_open = await ad.fetch_open_orders()
            loc_open = [
                o for o in self.store.list_orders(venue, limit=200) if o.status in ("NEW", "PARTIALLY_FILLED", "OPEN", "PENDING") and not o.test_only
            ]
            ex_ids = {str(o.exchange_order_id) for o in ex_open if o.exchange_order_id}
            loc_ids = {str(o.exchange_order_id) for o in loc_open if o.exchange_order_id}
            discs: list[dict[str, Any]] = []
            for oid in sorted(ex_ids - loc_ids):
                discs.append({"type": "ORDER_MISSING_LOCAL", "order_id": oid})
            for oid in sorted(loc_ids - ex_ids):
                discs.append({"type": "ORDER_MISSING_EXCHANGE", "order_id": oid})

            ex_pos_cnt = 0
            loc_pos_cnt = 0
            if venue == ExchangeVenue.BINANCE_FUTURES and isinstance(ad, BinanceFuturesExecutionAdapter):
                ex_pos = await ad.fetch_positions()
                loc_pos = self.store.list_positions(venue)
                ex_pos_cnt = len(ex_pos)
                loc_pos_cnt = len(loc_pos)
                ex_map = {(p.symbol, p.position_side): p.quantity for p in ex_pos}
                loc_map = {(p.symbol, p.position_side): p.quantity for p in loc_pos}
                for key in sorted(set(ex_map.keys()) | set(loc_map.keys())):
                    eq = ex_map.get(key, 0.0)
                    lq = loc_map.get(key, 0.0)
                    if abs(eq - lq) > 1e-8:
                        discs.append(
                            {"type": "POSITION_MISMATCH", "symbol": key[0], "side": key[1], "exchange_qty": eq, "local_qty": lq}
                        )
            rec = ExchangeReconciliationResult(
                venue=venue,
                environment=creds.environment,
                exchange_open_orders=len(ex_open),
                local_open_orders=len(loc_open),
                exchange_open_positions=ex_pos_cnt,
                local_open_positions=loc_pos_cnt,
                discrepancies=discs,
                status="DISCREPANCY" if discs else "OK",
            )
            self.store.append_reconciliation(rec)
            return rec
        except Exception as exc:
            rec = ExchangeReconciliationResult(
                venue=venue,
                environment=creds.environment,
                status="UNAVAILABLE",
                error=str(exc),
            )
            self.store.append_reconciliation(rec)
            return rec
