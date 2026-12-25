"""Mocked, security, and M18-integration tests for Binance Spot & Futures execution."""

from __future__ import annotations

import hashlib
import hmac
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

from app.config import Settings
from app.execution.binance_futures_adapter import BinanceFuturesExecutionAdapter
from app.execution.binance_signing import (
    build_signed_query,
    round_step_size,
    validate_binance_filters,
)
from app.execution.binance_spot_adapter import BinanceSpotExecutionAdapter
from app.execution.exchange_credentials import ExchangeCredentialVault
from app.execution.exchange_models import (
    ExchangeEnvironment,
    ExchangeOrderRequest,
    ExchangeSymbolRules,
    ExchangeTradeRecord,
    ExchangeVenue,
    ExecutionCapability,
)
from app.execution.exchange_orchestrator import ExchangeExecutionOrchestrator
from app.intelligence.news_macro.engine import NewsMacroEngine
from app.market_data.registry import MarketRegistryService, TradingStatus
from app.persistence.sqlite_store import SQLiteStore
from app.risk.engine import IndependentRiskEngine


def _mock_client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _spot_rules() -> ExchangeSymbolRules:
    return ExchangeSymbolRules(
        venue=ExchangeVenue.BINANCE_SPOT,
        symbol="BTCUSDT",
        status="TRADING",
        base_asset="BTC",
        quote_asset="USDT",
        tick_size=0.01,
        step_size=0.00001,
        min_qty=0.00001,
        max_qty=9000.0,
        min_notional=5.0,
        base_precision=5,
        quote_precision=2,
        order_types=["LIMIT", "MARKET"],
    )


def _make_risk_engine(tmp_path: Path) -> tuple[SQLiteStore, IndependentRiskEngine]:
    sq = SQLiteStore(tmp_path / "exec_test.db")
    sq.initialize()
    md = SimpleNamespace(mt5=SimpleNamespace(is_connected=False), ticks=SimpleNamespace(get_latest_tick=lambda s: None))
    nm = SimpleNamespace(calendar=SimpleNamespace(compute_lockout_flags=lambda symbol: {"blackout": False}))
    dm = SimpleNamespace(get_symbol_spec=lambda s: {"contract_size": 1.0, "pip_size": 0.01, "point_size": 0.01})
    redis = SimpleNamespace()
    supa = SimpleNamespace()
    re = IndependentRiskEngine(md, nm, dm, sq, redis, supa)
    re.settings.news_blackout_enabled = False
    re.settings.max_spread_points_crypto = 5000.0
    re.settings.max_risk_per_trade_pct = 2.0
    return sq, re


def test_credential_vault_encryption_isolation_and_secret_masking(tmp_path: Path) -> None:
    cfg = Settings(
        ENVIRONMENT="test",
        BINANCE_SPOT_API_KEY="SPOT_TEST_KEY_1234567890",
        BINANCE_SPOT_API_SECRET="SPOT_SUPER_SECRET_XYZ",
        BINANCE_SPOT_ENVIRONMENT="TESTNET",
    )
    safe = cfg.safe_summary()
    assert "SPOT_SUPER_SECRET_XYZ" not in str(safe)
    assert "SPOT_TEST_KEY_1234567890" not in str(safe)
    assert safe["exchange_execution"]["binance_spot_configured"] is True
    assert safe["exchange_execution"]["binance_futures_configured"] is False

    vault = ExchangeCredentialVault(tmp_path / "vault", settings=Settings(ENVIRONMENT="test"))
    saved = vault.save(
        ExchangeVenue.BINANCE_SPOT,
        api_key="SPOTKEY123456789",
        api_secret="SPOTSECRET_NEVER_LEAK",
        environment=ExchangeEnvironment.TESTNET,
    )
    assert saved["api_key_masked"] == "SPOT...6789"
    assert "SPOTSECRET_NEVER_LEAK" not in str(saved)
    # Vault file on disk must NOT contain plaintext secret!
    raw_disk = vault.vault_file.read_text(encoding="utf-8")
    assert "SPOTSECRET_NEVER_LEAK" not in raw_disk
    # Futures remains strictly empty/separate
    fut = vault.load(ExchangeVenue.BINANCE_FUTURES)
    assert fut.configured is False
    spot = vault.load(ExchangeVenue.BINANCE_SPOT)
    assert spot.configured is True
    assert spot.api_secret == "SPOTSECRET_NEVER_LEAK"
    assert vault.delete(ExchangeVenue.BINANCE_SPOT) is True
    assert vault.load(ExchangeVenue.BINANCE_SPOT).configured is False


def test_hmac_signing_and_binance_filter_validation() -> None:
    qs = build_signed_query({"symbol": "BTCUSDT", "side": "BUY"}, "mysecret", timestamp_ms=1700000000000, recv_window=5000)
    payload_part, sig_part = qs.rsplit("&signature=", 1)
    expected = hmac.new(b"mysecret", payload_part.encode("utf-8"), hashlib.sha256).hexdigest()
    assert sig_part == expected
    assert round_step_size(0.012349, 0.00001) == pytest.approx(0.01234)

    rules = _spot_rules()
    assert validate_binance_filters(rules, order_type="MARKET", quantity=0.001, reference_price=50000.0) == []
    errs = validate_binance_filters(rules, order_type="LIMIT", quantity=0.00001, price=50000.123)
    assert any("tickSize" in e for e in errs)
    assert any("minNotional" in e for e in errs)
    errs_bad_qty = validate_binance_filters(rules, order_type="MARKET", quantity=0.000001, reference_price=50000.0)
    assert any("minQty" in e for e in errs_bad_qty)


@pytest.mark.asyncio
async def test_spot_adapter_lifecycle_withdrawal_block_and_fifo_pnl(tmp_path: Path) -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        p = req.url.path
        if p.endswith("/account"):
            return httpx.Response(200, json={"accountType": "SPOT", "canTrade": True, "permissions": ["SPOT"], "balances": [{"asset": "USDT", "free": "5000.0", "locked": "100.0"}, {"asset": "BTC", "free": "0.1", "locked": "0.0"}]})
        if p.endswith("/apiRestrictions"):
            return httpx.Response(200, json={"enableWithdrawals": True, "enableSpotAndMarginTrading": True})
        if p.endswith("/exchangeInfo"):
            return httpx.Response(200, json={"symbols": [{"symbol": "BTCUSDT", "status": "TRADING", "baseAsset": "BTC", "quoteAsset": "USDT", "baseAssetPrecision": 5, "quoteAssetPrecision": 2, "orderTypes": ["LIMIT", "MARKET"], "filters": [{"filterType": "PRICE_FILTER", "tickSize": "0.01"}, {"filterType": "LOT_SIZE", "minQty": "0.00001", "maxQty": "9000", "stepSize": "0.00001"}, {"filterType": "NOTIONAL", "minNotional": "5.0"}]}]})
        if p.endswith("/ticker/bookTicker"):
            return httpx.Response(200, json={"bidPrice": "46000.00", "askPrice": "46001.00"})
        if p.endswith("/order/test"):
            return httpx.Response(200, json={})
        if p.endswith("/openOrders"):
            return httpx.Response(200, json=[{"orderId": 111, "clientOrderId": "c1", "symbol": "BTCUSDT", "side": "BUY", "type": "LIMIT", "origQty": "0.01", "executedQty": "0.0", "price": "44000.00", "status": "NEW", "time": 1700000000000}])
        if p.endswith("/order") and req.method == "DELETE":
            return httpx.Response(200, json={"orderId": 111, "status": "CANCELED"})
        if p.endswith("/myTrades"):
            return httpx.Response(200, json=[
                {"id": 1, "orderId": 10, "symbol": "BTCUSDT", "isBuyer": True, "price": "45000.0", "qty": "0.01", "quoteQty": "450.0", "commission": "0.45", "commissionAsset": "USDT", "isMaker": False, "time": 1700000000000},
                {"id": 2, "orderId": 11, "symbol": "BTCUSDT", "isBuyer": False, "price": "46000.0", "qty": "0.01", "quoteQty": "460.0", "commission": "0.46", "commissionAsset": "USDT", "isMaker": True, "time": 1700000060000},
            ])
        return httpx.Response(404, json={"msg": f"unhandled {p}"})

    vault = ExchangeCredentialVault(tmp_path / "v", settings=Settings(ENVIRONMENT="test"))
    vault.save(ExchangeVenue.BINANCE_SPOT, api_key="KEY12345678", api_secret="SEC12345678", environment=ExchangeEnvironment.TESTNET)
    ad = BinanceSpotExecutionAdapter(vault, client=_mock_client(handler))
    assert ad.capability() == ExecutionCapability.DATA_ONLY  # unverified!
    perm = await ad.verify_connection_and_permissions("BTCUSDT")
    assert perm.connected is True and perm.can_trade is True
    assert ad.order_validation_passed is True
    assert ad.capability() == ExecutionCapability.DEMO_EXECUTABLE

    acct = await ad.fetch_account()
    assert acct.total_balance == 5100.0
    assert acct.available_balance == 5000.0
    trades = await ad.fetch_trades("BTCUSDT")
    assert ad.calculate_realized_pnl(trades) == pytest.approx(10.0)  # (46000-45000)*0.01
    ok, msg, _ = await ad.cancel_order("BTCUSDT", 111)
    assert ok is True and msg == "CANCELLED"

    # Live key with withdrawal permission enabled -> DISABLED & blocked!
    vault.save(ExchangeVenue.BINANCE_SPOT, api_key="LIVEKEY1234", api_secret="LIVESEC1234", environment=ExchangeEnvironment.LIVE)
    perm_live = await ad.verify_connection_and_permissions("BTCUSDT")
    assert perm_live.withdrawals_enabled is True
    assert ad.capability() == ExecutionCapability.DISABLED


@pytest.mark.asyncio
async def test_futures_adapter_orchestrator_m18_gating_and_reconciliation(tmp_path: Path) -> None:
    def fhandler(req: httpx.Request) -> httpx.Response:
        p = req.url.path
        if p.endswith("/fapi/v2/account"):
            return httpx.Response(200, json={"canTrade": True, "totalWalletBalance": "10000.0", "totalMarginBalance": "10120.0", "availableBalance": "9500.0", "totalInitialMargin": "500.0", "totalUnrealizedProfit": "120.0", "assets": [{"asset": "USDT", "walletBalance": "10000.0", "unrealizedProfit": "120.0", "marginBalance": "10120.0", "availableBalance": "9500.0"}]})
        if p.endswith("/fapi/v1/positionSide/dual"):
            return httpx.Response(200, json={"dualSidePosition": False})
        if p.endswith("/fapi/v2/positionRisk"):
            return httpx.Response(200, json=[{"symbol": "BTCUSDT", "positionSide": "BOTH", "positionAmt": "0.02", "entryPrice": "45000.0", "markPrice": "46000.0", "liquidationPrice": "35000.0", "leverage": "5", "marginType": "cross", "isolatedMargin": "0.0", "unRealizedProfit": "20.0"}])
        if p.endswith("/fapi/v1/income"):
            return httpx.Response(200, json=[
                {"incomeType": "REALIZED_PNL", "income": "150.0"},
                {"incomeType": "COMMISSION", "income": "-4.5"},
                {"incomeType": "FUNDING_FEE", "income": "-1.2"},
            ])
        if p.endswith("/fapi/v1/exchangeInfo"):
            return httpx.Response(200, json={"symbols": [{"symbol": "BTCUSDT", "status": "TRADING", "baseAsset": "BTC", "quoteAsset": "USDT", "marginAsset": "USDT", "contractType": "PERPETUAL", "quantityPrecision": 3, "pricePrecision": 2, "orderTypes": ["LIMIT", "MARKET", "STOP_MARKET", "TAKE_PROFIT_MARKET"], "filters": [{"filterType": "PRICE_FILTER", "tickSize": "0.1"}, {"filterType": "LOT_SIZE", "minQty": "0.001", "maxQty": "1000", "stepSize": "0.001"}, {"filterType": "MIN_NOTIONAL", "notional": "5.0"}]}]})
        if p.endswith("/fapi/v1/ticker/bookTicker"):
            return httpx.Response(200, json={"bidPrice": "46000.0", "askPrice": "46001.0"})
        if p.endswith("/fapi/v1/order/test"):
            return httpx.Response(200, json={})
        if p.endswith("/fapi/v1/openOrders"):
            return httpx.Response(200, json=[{"orderId": 777, "clientOrderId": "f1", "symbol": "BTCUSDT", "side": "SELL", "type": "STOP_MARKET", "origQty": "0.02", "executedQty": "0.0", "stopPrice": "44000.0", "reduceOnly": True, "status": "NEW", "time": 1700000000000}])
        if p.endswith("/fapi/v1/userTrades"):
            return httpx.Response(200, json=[{"id": 99, "orderId": 50, "symbol": "BTCUSDT", "side": "BUY", "price": "45000.0", "qty": "0.02", "quoteQty": "900.0", "commission": "0.36", "commissionAsset": "USDT", "realizedPnl": "0.0", "maker": False, "time": 1700000000000}])
        return httpx.Response(404, json={"msg": f"unhandled {p}"})

    sq, re = _make_risk_engine(tmp_path)
    vault = ExchangeCredentialVault(tmp_path / "v", settings=Settings(ENVIRONMENT="test"))
    vault.save(ExchangeVenue.BINANCE_FUTURES, api_key="FUTKEY12345", api_secret="FUTSEC12345", environment=ExchangeEnvironment.TESTNET)
    fut_ad = BinanceFuturesExecutionAdapter(vault, client=_mock_client(fhandler))
    orch = ExchangeExecutionOrchestrator(
        vault_dir=tmp_path / "v",
        settings=Settings(ENVIRONMENT="test"),
        sqlite_store=sq,
        risk_engine=re,
        futures_adapter=fut_ad,
    )

    # Verify -> DEMO_EXECUTABLE for Futures, Spot still DATA_ONLY!
    st_f = await orch.verify_venue(ExchangeVenue.BINANCE_FUTURES, "BTCUSDT")
    assert st_f.capability == ExecutionCapability.DEMO_EXECUTABLE
    assert orch.get_venue_status(ExchangeVenue.BINANCE_SPOT).capability == ExecutionCapability.DATA_ONLY
    assert orch.get_registry_capability_for_provider("biquote_market_data") == (ExecutionCapability.DATA_ONLY, False)

    # Sync populates isolated Futures account, positions, open orders, trades, funding, commission
    synced = await orch.sync_venue(ExchangeVenue.BINANCE_FUTURES, ["BTCUSDT"])
    assert synced["account"]["position_mode"] == "ONE_WAY"
    assert synced["account"]["funding_fees_total"] == pytest.approx(-1.2)
    assert synced["account"]["fees_total"] == pytest.approx(-4.5)
    assert synced["account"]["realized_pnl_total"] == pytest.approx(150.0)
    assert synced["positions_count"] == 1

    # 1. Order WITHOUT stop_loss -> blocked by M18 R17
    res_no_sl = await orch.submit_order(
        ExchangeOrderRequest(venue=ExchangeVenue.BINANCE_FUTURES, symbol="BTCUSDT", side="BUY", order_type="MARKET", quantity=0.01, test_only=True)
    )
    assert res_no_sl["approved"] is False
    assert "R17_MISSING_STOP_LOSS" in res_no_sl["error"]

    # 2. Valid Testnet order with SL/TP -> M18 passes, /order/test + 2 protective test orders recorded in exch_orders
    res_ok = await orch.submit_order(
        ExchangeOrderRequest(
            venue=ExchangeVenue.BINANCE_FUTURES,
            symbol="BTCUSDT",
            side="BUY",
            order_type="MARKET",
            quantity=0.01,
            stop_loss=44500.0,
            take_profit=49000.0,
            client_order_id="uniq_fut_1",
            test_only=True,
        )
    )
    assert res_ok["approved"] is True
    assert res_ok["order"]["status"] == "VALIDATED_TEST_ONLY"
    assert len(res_ok["protective_orders"]) == 2
    all_orders = orch.store.list_orders(ExchangeVenue.BINANCE_FUTURES)
    assert len(all_orders) == 4  # 1 synced live-open order (fut-777) + 3 validated test orders
    assert sum(1 for o in all_orders if o.test_only) == 3

    # 3. Duplicate client_order_id -> blocked by M18 R04
    res_dup = await orch.submit_order(
        ExchangeOrderRequest(
            venue=ExchangeVenue.BINANCE_FUTURES,
            symbol="BTCUSDT",
            side="BUY",
            order_type="MARKET",
            quantity=0.01,
            stop_loss=44500.0,
            take_profit=49000.0,
            client_order_id="uniq_fut_1",
            test_only=True,
        )
    )
    assert res_dup["approved"] is False
    assert res_dup["blocking_rule_id"] == "R04"

    # 4. Kill switch active -> blocked by M18 R01
    re.kill_switch.global_emergency_stop = True
    res_ks = await orch.submit_order(
        ExchangeOrderRequest(
            venue=ExchangeVenue.BINANCE_FUTURES,
            symbol="BTCUSDT",
            side="BUY",
            order_type="MARKET",
            quantity=0.01,
            stop_loss=44500.0,
            take_profit=49000.0,
            client_order_id="uniq_fut_2",
            test_only=True,
        )
    )
    assert res_ks["approved"] is False
    assert res_ks["blocking_rule_id"] == "R01"

    # 5. Reconciliation: synced order 777 & position match cleanly (OK)
    rec_ok = await orch.reconcile_venue(ExchangeVenue.BINANCE_FUTURES)
    assert rec_ok.status == "OK"
    assert rec_ok.discrepancies == []

    # 6. Inject phantom local open order -> Reconciliation flags ORDER_MISSING_EXCHANGE
    from app.execution.exchange_models import ExchangeOrderRecord

    orch.store.upsert_order(
        ExchangeOrderRecord(
            internal_order_id="fut-phantom-999",
            venue=ExchangeVenue.BINANCE_FUTURES,
            environment=ExchangeEnvironment.TESTNET,
            exchange_order_id="999",
            symbol="BTCUSDT",
            side="BUY",
            order_type="LIMIT",
            quantity=0.01,
            status="NEW",
            test_only=False,
        )
    )
    rec_disc = await orch.reconcile_venue(ExchangeVenue.BINANCE_FUTURES)
    assert rec_disc.status == "DISCREPANCY"
    assert any(d["type"] == "ORDER_MISSING_EXCHANGE" and d["order_id"] == "999" for d in rec_disc.discrepancies)
