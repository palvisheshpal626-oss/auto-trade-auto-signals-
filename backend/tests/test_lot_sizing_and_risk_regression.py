"""Regression tests for Priority 1: DynamicPositionSizer, Broker Spec Extraction & M18 Risk Firewall."""

from __future__ import annotations

import math
from types import SimpleNamespace

from app.market_data.models import InstrumentCategory, NormalizedSymbol
from app.research.data_manager import HistoricalDataManager
from app.risk.engine import IndependentRiskEngine
from app.risk.models import (
    KillSwitchState,
    RiskAccountSnapshot,
    RiskSettings,
    RiskValidationRequest,
)
from app.risk.rules import DynamicPositionSizer


def _make_settings(**overrides) -> RiskSettings:
    base = dict(
        max_risk_per_trade_pct=0.4,
        max_daily_loss_pct=2.0,
        max_weekly_loss_pct=7.0,
        max_total_drawdown_pct=5.0,
        min_stop_pips=5.0,
        min_risk_reward=1.8,
        news_blackout_enabled=False,
    )
    base.update(overrides)
    return RiskSettings(**base)


def test_get_symbol_spec_reads_instrument_metadata_and_mt5_fallback(tmp_path) -> None:
    """Verify InstrumentMetadata fields (tick_value, contract_size) are read accurately instead of 1.0 fallback."""
    meta = NormalizedSymbol(
        broker_symbol="GBPCHF",
        internal_symbol="GBPCHF",
        category=InstrumentCategory.FOREX,
        digits=5,
        point=0.00001,
        tick_size=0.00001,
        tick_value=1.15036,
        contract_size=100_000.0,
    )
    fake_md = SimpleNamespace(
        symbols=SimpleNamespace(get_symbol=lambda s: meta if s == "GBPCHF" else None),
        mt5=None,
    )
    dm = HistoricalDataManager(market_data=fake_md, duckdb_store=SimpleNamespace(parquet_dir=tmp_path))
    spec = dm.get_symbol_spec("GBPCHF")
    assert spec["cost_source"] == "BROKER_SPEC"
    assert math.isclose(spec["tick_value"], 1.15036, rel_tol=1e-6)
    assert math.isclose(spec["contract_size"], 100_000.0, rel_tol=1e-6)

    # Also test live MT5 symbol_info fallback when InstrumentMetadata has tick_value == 0.0
    meta_zero = meta.model_copy(update={"tick_value": 0.0, "broker_symbol": "EURCAD", "internal_symbol": "EURCAD"})
    fake_mt5 = SimpleNamespace(
        symbol_info=lambda s: SimpleNamespace(
            trade_tick_value_loss=0.69302,
            trade_tick_value=0.69301,
            trade_tick_size=0.00001,
            trade_contract_size=100_000.0,
        )
    )
    dm2 = HistoricalDataManager(
        market_data=SimpleNamespace(
            symbols=SimpleNamespace(get_symbol=lambda s: meta_zero),
            mt5=fake_mt5,
        ),
        duckdb_store=SimpleNamespace(parquet_dir=tmp_path),
    )
    spec2 = dm2.get_symbol_spec("EURCAD")
    assert spec2["cost_source"] == "BROKER_SPEC"
    assert math.isclose(spec2["tick_value"], 0.69302, rel_tol=1e-6)


def test_position_sizer_rejects_invalid_tick_value_contract_size_and_zero_sl() -> None:
    sizer = DynamicPositionSizer()
    s = _make_settings()
    valid_spec = {
        "contract_size": 100_000.0,
        "point_size": 0.00001,
        "tick_size": 0.00001,
        "pip_size": 0.0001,
        "tick_value": 1.15036,
        "cost_source": "BROKER_SPEC",
    }

    # 1. Incorrect / zero tick_value
    bad_tv = {**valid_spec, "tick_value": 0.0}
    res_tv = sizer.calculate("GBPCHF", 96_000.0, 1.1142, 1.1134, bad_tv, s)
    assert res_tv.calculated_lots == 0.0
    assert res_tv.notes

    # 2. Incorrect / zero contract_size
    bad_cs = {**valid_spec, "contract_size": 0.0}
    res_cs = sizer.calculate("GBPCHF", 96_000.0, 1.1142, 1.1134, bad_cs, s)
    assert res_cs.calculated_lots == 0.0

    # 3. Zero stop distance
    res_zero_sl = sizer.calculate("GBPCHF", 96_000.0, 1.1142, 1.1142, valid_spec, s)
    assert res_zero_sl.calculated_lots == 0.0

    # 4. Invalid equity / conversion_rate
    res_eq = sizer.calculate("GBPCHF", 0.0, 1.1142, 1.1134, valid_spec, s)
    assert res_eq.calculated_lots == 0.0
    res_conv = sizer.calculate("GBPCHF", 96_000.0, 1.1142, 1.1134, valid_spec, s, conversion_rate=0.0)
    assert res_conv.calculated_lots == 0.0


def test_position_sizer_different_currencies_and_symbol_specs() -> None:
    sizer = DynamicPositionSizer()
    s = _make_settings(max_risk_per_trade_pct=0.4)

    # GBPCHF with real tick_value=1.15036: $98,299.48 * 0.4% = $393.20; 6.7 pips (67 ticks) -> $77.07/lot -> ~5.10 lots (not 14.67!)
    gbpchf_spec = {
        "contract_size": 100_000.0,
        "point_size": 0.00001,
        "tick_size": 0.00001,
        "pip_size": 0.0001,
        "tick_value": 1.15036,
        "cost_source": "BROKER_SPEC",
    }
    res_gbp = sizer.calculate("GBPCHF", 98_299.48, 1.11414, 1.11347, gbpchf_spec, s)
    assert res_gbp.calculated_lots == 5.10
    assert res_gbp.estimated_loss_at_sl <= res_gbp.risk_amount

    # XAUUSD (contract_size=100, tick_size=0.01, pip_size=0.1, tick_value=1.0)
    xau_spec = {
        "contract_size": 100.0,
        "point_size": 0.01,
        "tick_size": 0.01,
        "pip_size": 0.1,
        "tick_value": 1.0,
        "cost_source": "BROKER_SPEC",
    }
    res_xau = sizer.calculate("XAUUSD", 50_000.0, 2650.00, 2640.00, xau_spec, s)
    # $200 risk / ($1000 per lot for $10 move) = 0.20 lots
    assert res_xau.calculated_lots == 0.20
    assert res_xau.estimated_loss_at_sl == 200.0

    # EUR account currency with conversion_rate
    est_spec = {
        "contract_size": 100_000.0,
        "point_size": 0.00001,
        "tick_size": 0.00001,
        "pip_size": 0.0001,
        "tick_value": 0.0,
        "cost_source": "ESTIMATED",
    }
    res_eur_acct = sizer.calculate(
        "EURUSD", 10_000.0, 1.0700, 1.0680, est_spec, s, account_currency="EUR", conversion_rate=0.93
    )
    assert res_eur_acct.account_currency == "EUR"
    assert res_eur_acct.calculated_lots == 0.21
    assert res_eur_acct.estimated_loss_at_sl <= res_eur_acct.risk_amount


def test_m18_firewall_rejects_missing_sl_zero_sl_and_oversized_lot_request(tmp_path) -> None:
    meta = NormalizedSymbol(
        broker_symbol="GBPCHF",
        internal_symbol="GBPCHF",
        category=InstrumentCategory.FOREX,
        digits=5,
        point=0.00001,
        tick_size=0.00001,
        tick_value=1.15036,
        contract_size=100_000.0,
    )
    fake_md = SimpleNamespace(
        symbols=SimpleNamespace(get_symbol=lambda s: meta),
        mt5=None,
    )
    dm = HistoricalDataManager(market_data=fake_md, duckdb_store=SimpleNamespace(parquet_dir=tmp_path))
    eng = IndependentRiskEngine(
        market_data=fake_md,
        news_macro=None,
        data_manager=dm,
        sqlite_store=None,
        redis_store=None,
        supabase_store=None,
    )
    eng.settings = _make_settings()
    eng.kill_switch = KillSwitchState(global_emergency_stop=False, global_trading_enabled=True)
    acct_snap = RiskAccountSnapshot(
        account_context="PAPER",
        account_id="isolated_test",
        currency="USD",
        balance=96_000.0,
        equity=96_000.0,
        free_margin=96_000.0,
        used_margin=0.0,
        peak_equity=96_000.0,
        daily_starting_equity=96_000.0,
        weekly_starting_equity=96_000.0,
    )

    from datetime import UTC, datetime
    now_iso = datetime.now(UTC).isoformat()

    # 1. Missing stop_loss
    r_no_sl = eng.validate_trade_intent(
        RiskValidationRequest(
            trade_intent_id="reg_no_sl",
            account_context="PAPER",
            symbol="GBPCHF",
            direction="BUY",
            entry_price=1.1142,
            stop_loss=None,
            take_profit=1.1200,
            bid=1.1141,
            ask=1.1142,
            quote_timestamp_utc=now_iso,
            account_override=acct_snap,
        )
    )
    assert r_no_sl.approved is False
    assert r_no_sl.rejection.blocking_rule_id in ("R17", "R18"), r_no_sl.rejection

    # 2. Negative / wrong-side stop_loss for BUY
    r_bad_side = eng.validate_trade_intent(
        RiskValidationRequest(
            trade_intent_id="reg_bad_side",
            account_context="PAPER",
            symbol="GBPCHF",
            direction="BUY",
            entry_price=1.1142,
            stop_loss=1.1160,
            take_profit=1.1200,
            bid=1.1141,
            ask=1.1142,
            quote_timestamp_utc=now_iso,
            account_override=acct_snap,
        )
    )
    assert r_bad_side.approved is False
    assert r_bad_side.rejection.blocking_rule_id in ("R17", "R18"), r_bad_side.rejection

    # 3. Extremely large lot request (50.0 lots)
    r_big_lot = eng.validate_trade_intent(
        RiskValidationRequest(
            trade_intent_id="reg_big_lot",
            account_context="PAPER",
            symbol="GBPCHF",
            direction="BUY",
            entry_price=1.11414,
            stop_loss=1.11314,
            take_profit=1.11714,
            suggested_volume=50.0,
            bid=1.11410,
            ask=1.11414,
            quote_timestamp_utc=now_iso,
            account_override=acct_snap,
        )
    )
    assert r_big_lot.approved is False, r_big_lot.rejection
    assert r_big_lot.rejection.blocking_rule_id == "R20", r_big_lot.rejection
    assert r_big_lot.rejection.audit_code == "R20_SUGGESTED_VOLUME_EXCEEDS_RISK", r_big_lot.rejection


def test_m18_rejects_mt5_order_calc_profit_risk_mismatch(tmp_path) -> None:
    """Verify M18 R20 rejects if MT5 order_calc_profit() SL loss exceeds intended risk by >10%."""
    from datetime import UTC, datetime

    meta = NormalizedSymbol(
        broker_symbol="XAUUSD",
        internal_symbol="XAUUSD",
        category=InstrumentCategory.METALS,
        digits=2,
        point=0.01,
        tick_size=0.01,
        tick_value=1.0,
        contract_size=100.0,
    )
    fake_mt5 = SimpleNamespace(
        is_connected=True,
        get_trade_constants=lambda: {"ORDER_TYPE_BUY": 0, "ORDER_TYPE_SELL": 1},
        # Simulated broker mismatch: order_calc_profit reports -$950 vs ~$384 budget
        order_calc_profit=lambda act, sym, vol, ent, sl: -950.0,
    )
    fake_md = SimpleNamespace(
        symbols=SimpleNamespace(get_symbol=lambda s: meta),
        mt5=fake_mt5,
    )
    dm = HistoricalDataManager(
        market_data=fake_md, duckdb_store=SimpleNamespace(parquet_dir=tmp_path)
    )
    eng = IndependentRiskEngine(
        market_data=fake_md,
        news_macro=None,
        data_manager=dm,
        sqlite_store=None,
        redis_store=None,
        supabase_store=None,
    )
    eng.settings = _make_settings()
    eng.kill_switch = KillSwitchState(global_emergency_stop=False, global_trading_enabled=True)
    acct_snap = RiskAccountSnapshot(
        account_context="PAPER",
        account_id="isolated_test",
        currency="USD",
        balance=96_000.0,
        equity=96_000.0,
        free_margin=96_000.0,
        used_margin=0.0,
        peak_equity=96_000.0,
        daily_starting_equity=96_000.0,
        weekly_starting_equity=96_000.0,
    )
    res = eng.validate_trade_intent(
        RiskValidationRequest(
            trade_intent_id="reg_mt5_mismatch",
            account_context="PAPER",
            symbol="XAUUSD",
            direction="BUY",
            entry_price=3647.33,
            stop_loss=3627.33,
            take_profit=3687.33,
            bid=3647.33,
            ask=3647.56,
            quote_timestamp_utc=datetime.now(UTC).isoformat(),
            account_override=acct_snap,
        )
    )
    assert res.approved is False
    assert res.rejection.blocking_rule_id == "R20"
    assert res.rejection.audit_code == "R20_BROKER_RISK_MISMATCH"


def test_m18_xauusd_buy_sell_boundaries_and_fail_closed(tmp_path) -> None:
    """Cycle 05: Test BUY/SELL, varied SL/entries, min/max volume bounds, stale quotes & calc errors."""
    from datetime import UTC, datetime, timedelta

    meta = NormalizedSymbol(
        broker_symbol="XAUUSD",
        internal_symbol="XAUUSD",
        category=InstrumentCategory.METALS,
        digits=2,
        point=0.01,
        tick_size=0.01,
        tick_value=1.0,
        contract_size=100.0,
        volume_min=0.01,
        volume_max=100.0,
        volume_step=0.01,
    )

    def _calc_profit(act, sym, vol, ent, sl):
        # BUY = 0, SELL = 1; exact $100/pt/lot on 100oz Gold
        d = 1.0 if act == 0 else -1.0
        return (sl - ent) * d * 100.0 * vol

    fake_mt5 = SimpleNamespace(
        is_connected=True,
        get_trade_constants=lambda: {"ORDER_TYPE_BUY": 0, "ORDER_TYPE_SELL": 1},
        order_calc_profit=_calc_profit,
    )
    fake_md = SimpleNamespace(symbols=SimpleNamespace(get_symbol=lambda s: meta), mt5=fake_mt5)
    dm = HistoricalDataManager(
        market_data=fake_md, duckdb_store=SimpleNamespace(parquet_dir=tmp_path)
    )
    eng = IndependentRiskEngine(
        market_data=fake_md,
        news_macro=None,
        data_manager=dm,
        sqlite_store=None,
        redis_store=None,
        supabase_store=None,
    )
    eng.settings = _make_settings(max_spread_points_forex=35.0, max_quote_age_seconds=5.0)
    eng.kill_switch = KillSwitchState(global_emergency_stop=False, global_trading_enabled=True)
    acct = RiskAccountSnapshot(
        account_context="PAPER",
        account_id="cycle05_xau",
        currency="USD",
        balance=96_033.43,
        equity=96_033.43,
        free_margin=96_033.43,
        used_margin=0.0,
        peak_equity=96_033.43,
        daily_starting_equity=96_033.43,
        weekly_starting_equity=96_033.43,
    )
    now_iso = datetime.now(UTC).isoformat()

    # 1. Valid BUY with $20 SL -> 0.19 lots ($380 <= $384.13)
    r_buy = eng.validate_trade_intent(
        RiskValidationRequest(
            trade_intent_id="c05_buy_20",
            account_context="PAPER",
            symbol="XAUUSD",
            direction="BUY",
            entry_price=3647.56,
            stop_loss=3627.56,
            take_profit=3687.56,
            bid=3647.33,
            ask=3647.56,
            quote_timestamp_utc=now_iso,
            account_override=acct,
        )
    )
    assert r_buy.approved is True, r_buy.rejection
    assert r_buy.approved_order.approved_volume == 0.19

    # 2. Valid SELL with $50 SL at different entry -> 0.07 lots ($350 <= $384.13)
    r_sell = eng.validate_trade_intent(
        RiskValidationRequest(
            trade_intent_id="c05_sell_50",
            account_context="PAPER",
            symbol="XAUUSD",
            direction="SELL",
            entry_price=2800.00,
            stop_loss=2850.00,
            take_profit=2700.00,
            bid=2800.00,
            ask=2800.25,
            quote_timestamp_utc=now_iso,
            account_override=acct,
        )
    )
    assert r_sell.approved is True, r_sell.rejection
    assert r_sell.approved_order.approved_volume == 0.07

    # 3. Minimum volume boundary breach: tiny $200 account -> 0.01 lot * $200 SL = $200 > $0.80 budget -> R20 block
    small_acct = acct.model_copy(update={"balance": 200.0, "equity": 200.0, "free_margin": 200.0, "peak_equity": 200.0, "daily_starting_equity": 200.0, "weekly_starting_equity": 200.0})
    r_min_fail = eng.validate_trade_intent(
        RiskValidationRequest(
            trade_intent_id="c05_min_fail",
            account_context="PAPER",
            symbol="XAUUSD",
            direction="BUY",
            entry_price=3647.56,
            stop_loss=3447.56,
            take_profit=4047.56,
            bid=3647.33,
            ask=3647.56,
            quote_timestamp_utc=now_iso,
            account_override=small_acct,
        )
    )
    assert r_min_fail.approved is False
    assert r_min_fail.rejection.blocking_rule_id in ("R10", "R20")

    # 4. Maximum broker volume boundary exceeded -> R20 block
    r_max_fail = eng.validate_trade_intent(
        RiskValidationRequest(
            trade_intent_id="c05_max_fail",
            account_context="PAPER",
            symbol="XAUUSD",
            direction="BUY",
            entry_price=3647.56,
            stop_loss=3627.56,
            take_profit=3687.56,
            suggested_volume=101.0,
            bid=3647.33,
            ask=3647.56,
            quote_timestamp_utc=now_iso,
            account_override=acct,
        )
    )
    assert r_max_fail.approved is False
    assert r_max_fail.rejection.blocking_rule_id == "R20"

    # 5. Stale quote (>5s) fails closed via R05
    stale_iso = (datetime.now(UTC) - timedelta(seconds=60)).isoformat()
    r_stale = eng.validate_trade_intent(
        RiskValidationRequest(
            trade_intent_id="c05_stale",
            account_context="PAPER",
            symbol="XAUUSD",
            direction="BUY",
            entry_price=3647.56,
            stop_loss=3627.56,
            take_profit=3687.56,
            bid=3647.33,
            ask=3647.56,
            quote_timestamp_utc=stale_iso,
            account_override=acct,
        )
    )
    assert r_stale.approved is False
    assert r_stale.rejection.blocking_rule_id == "R05"
