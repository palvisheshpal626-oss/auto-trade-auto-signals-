"""Phase 18.1 Automated Tests: Crypto Futures Signal Integration & Opportunity Qualification.

All records created here are synthetic `TEST_FIXTURE` records stored inside isolated
pytest `tmp_path` SQLite databases. Live databases are never modified.
Covers all 22 required verification cases in Phase 18.1 §15.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import HTTPException

from app.api.crypto_futures_routes import get_opportunity_view
from app.api.opportunity_routes import (
    DemoOrderPayload,
    get_crypto_futures_opportunities,
    get_latest_opportunities,
    prepare_best_demo_order,
)
from app.crypto_futures.models import (
    CONTRACT_TYPE_TARGET,
    PROVIDER_ID,
    FuturesContractMeta,
    FuturesRegime,
    FuturesSignalDirection,
    FuturesSignalLifecycle,
    FuturesSignalRecord,
    SignalTransitionRecord,
)
from app.crypto_futures.signal_store import FuturesSignalStore
from app.opportunities.crypto_futures_adapter import (
    CF_CONTRACT_LABEL,
    CF_EXCHANGE,
    CF_MARKET,
    CF_PROVIDER_ID,
    CF_PROVIDER_LABEL,
    QualificationStatus,
    build_crypto_futures_opportunity_view,
    classify_crypto_futures_qualification,
    classify_forex_qualification,
    normalize_market_filter,
)
from app.opportunities.engine import GlobalOpportunityEngine
from app.opportunities.hunter import OpportunityHunterConfig
from app.opportunities.models import GlobalScanResult, OpportunityCandidate, SignalClassification
from app.opportunities.signal_engine import UnifiedSignalLifecycleEngine
from app.persistence.sqlite_store import SQLiteStore


def _make_sqlite(tmp_path: Path, name: str = "test_fixture_p181.db") -> SQLiteStore:
    db = SQLiteStore(tmp_path / name)
    db.initialize()
    return db


def _make_cf_signal(
    *,
    signal_id: str,
    symbol: str = "BTCUSDT",
    direction: FuturesSignalDirection = FuturesSignalDirection.LONG,
    lifecycle: FuturesSignalLifecycle = FuturesSignalLifecycle.ACTIVE,
    outcome: str = "UNRESOLVED",
    strategy_id: str = "CF_TREND_FOLLOWING",
    entry: float = 90000.0,
    sl: float = 89000.0,
    tp1: float = 92000.0,
    tp2: float = 94000.0,
    val_status: str = "NOT_TESTED",
    cal_status: str = "UNAVAILABLE",
    cal_prob: float | None = None,
    ev_r: float | None = None,
    cost_r: float = 0.12,
    rank_score: float = 72.5,
    regime: str = "UPTREND",
    hours_from_now_expiry: float = 4.0,
    hours_ago_gen: float = 0.1,
    rej: list[str] | None = None,
) -> FuturesSignalRecord:
    now = datetime.now(UTC)
    gen = now - timedelta(hours=hours_ago_gen)
    exp = now + timedelta(hours=hours_from_now_expiry)
    return FuturesSignalRecord(
        signal_id=signal_id,
        dedup_key=f"TEST_FIXTURE_DEDUP_{signal_id}",
        instrument=symbol,
        provider=PROVIDER_ID,
        contract_type=CONTRACT_TYPE_TARGET,
        timeframe="M15",
        direction=direction,
        strategy_id=strategy_id,
        strategy_version="1.0.0",
        generation_timestamp_utc=gen.isoformat(),
        expiry_timestamp_utc=exp.isoformat(),
        candle_timestamp_utc=(gen - timedelta(minutes=15)).isoformat(),
        entry_low=entry * 0.999 if direction == FuturesSignalDirection.LONG else entry * 0.999,
        entry_high=entry * 1.001 if direction == FuturesSignalDirection.LONG else entry * 1.001,
        entry_ref=entry,
        stop_loss=sl,
        tp1=tp1,
        tp2=tp2,
        risk_reward_tp1=round(abs(tp1 - entry) / max(abs(entry - sl), 1e-9), 3),
        risk_reward_tp2=round(abs(tp2 - entry) / max(abs(entry - sl), 1e-9), 3),
        estimated_fee_bps=10.0,
        estimated_slippage_bps=3.0,
        estimated_funding_bps=1.0,
        estimated_total_cost_bps=14.0,
        estimated_total_cost_r=cost_r,
        expected_net_value_r=ev_r,
        market_regime=regime,
        mtf_confirmation="BULLISH_ALIGNED" if direction == FuturesSignalDirection.LONG else "BEARISH_ALIGNED",
        supporting_indicators={"rsi14": 54.0, "adx14": 28.0, "macd_hist": 12.5, "rvol": 1.3},
        supporting_patterns=["TEST_FIXTURE_FLAG (CONFIRMED)"],
        calibration_status=cal_status,
        calibrated_probability=cal_prob,
        strategy_validation_status=val_status,
        rejection_reasons=list(rej or []),
        execution_mode="SHADOW_ONLY",
        source_mode="SHADOW",
        execution_eligible=False,
        rank_score=rank_score,
        lifecycle_state=lifecycle,
        outcome=outcome,
        explanation=f"TEST_FIXTURE {direction.value} setup on {symbol}",
        transitions=[
            SignalTransitionRecord(
                from_state=None,
                to_state=lifecycle.value,
                timestamp_utc=gen.isoformat(),
                reason="TEST_FIXTURE seed",
            )
        ],
    )


def _make_analysis(
    symbol: str,
    *,
    data_state: str = "LIVE",
    spread_bps: float = 1.2,
    regime: str = "UPTREND",
    eligible_strats: list[str] | None = None,
    age_seconds: float = 10.0,
    bid: float = 89995.0,
    ask: float = 90005.0,
    mark_price: float = 90002.0,
) -> dict[str, Any]:
    ts = (datetime.now(UTC) - timedelta(seconds=age_seconds)).isoformat()
    return {
        "symbol": symbol,
        "provider": PROVIDER_ID,
        "contract_type": CONTRACT_TYPE_TARGET,
        "data_state": data_state,
        "transport": "WS_LIVE",
        "bid": bid,
        "ask": ask,
        "mid": (bid + ask) / 2.0,
        "mark_price": mark_price,
        "index_price": mark_price - 1.0,
        "spread_bps": spread_bps,
        "freshness_seconds": 0.5,
        "quote_volume_24h": 1e9,
        "market_regime": regime,
        "regime": {"regime": regime, "eligible_strategy_families": eligible_strats or ["CF_TREND_FOLLOWING", "CF_MOMENTUM"]},
        "mtf_alignment": "BULLISH_ALIGNED",
        "mtf": {"aligned_count": 3, "evaluated_count": 4, "conflicting": False, "timeframes": {"M15": {"trend": "BULLISH"}}},
        "top_direction": "LONG",
        "top_rank_score": 72.5,
        "analyzed_at_utc": ts,
    }


class _FakeWS:
    def __init__(self, quotes: dict[str, dict[str, Any]] | None = None) -> None:
        self._quotes = quotes or {}

    def fresh_book_ticker(self, sym: str) -> dict[str, Any] | None:
        return self._quotes.get(sym.upper())

    def fresh_mark_price(self, sym: str) -> dict[str, Any] | None:
        q = self._quotes.get(sym.upper())
        return {"mark_price": q["mark_price"]} if (q and "mark_price" in q) else None


def _build_fixture_services(tmp_path: Path, signals: list[FuturesSignalRecord], analyses: list[dict[str, Any]], *, ws_quotes: dict[str, dict[str, Any]] | None = None, fx_scan: GlobalScanResult | None = None) -> Any:
    db = _make_sqlite(tmp_path)
    store = FuturesSignalStore(db)
    store.ensure_schema()
    for s in signals:
        store.upsert_signal(s, s.transitions)
    for a in analyses:
        store.upsert_symbol_analysis(a)
    cycle = {
        "scan_id": "cf-test-fixture-01",
        "provider": PROVIDER_ID,
        "contract_type": CONTRACT_TYPE_TARGET,
        "started_at_utc": (datetime.now(UTC) - timedelta(seconds=20)).isoformat(),
        "completed_at_utc": datetime.now(UTC).isoformat(),
        "duration_ms": 1200.0,
        "universe_eligible": 2,
        "selected_count": len(analyses),
        "scanned_ok": len(analyses),
        "scanned_failed": 0,
        "ws_connected": True,
        "signals_created": len(signals),
        "signals_dedup": 0,
        "signals_resolved": 0,
        "error": None,
    }
    store.record_cycle(cycle)
    universe = {
        a["symbol"]: FuturesContractMeta(
            symbol=a["symbol"],
            bid=a["bid"],
            ask=a["ask"],
            last_price=a["mid"],
            mark_price=a["mark_price"],
            spread_bps=a["spread_bps"],
            data_state=a["data_state"],
            freshness_seconds=0.5,
            quote_timestamp_utc=a["analyzed_at_utc"],
        )
        for a in analyses
    }
    cf = SimpleNamespace(
        store=store,
        data=SimpleNamespace(
            universe=universe,
            ws=_FakeWS(ws_quotes),
            health=lambda: {"websocket": {"effective_state": "WS_LIVE", "connected": True}},
        ),
        last_cycle=cycle,
        _running=True,
        _scan_lock=SimpleNamespace(locked=lambda: False),
    )
    svc = SimpleNamespace(
        sqlite=db,
        crypto_futures=cf,
        exchange_execution=None,
        scanner=SimpleNamespace(get_overview=lambda: SimpleNamespace(total_discovered=50, total_scanned=50)),
        execution=SimpleNamespace(
            settings=SimpleNamespace(execution_mode=SimpleNamespace(value="MT5_DEMO")),
            mt5=SimpleNamespace(symbol_info_tick=lambda s: (_ for _ in ()).throw(AssertionError("MT5 MUST NOT BE CALLED FOR CRYPTO!"))),
        ),
    )
    opp_eng = GlobalOpportunityEngine(svc)
    opp_eng.latest_scan = fx_scan
    svc.opportunities = opp_eng
    svc.signal_engine = UnifiedSignalLifecycleEngine(svc)
    return svc


def _make_fx_candidate(
    *,
    symbol: str = "AUDNZD",
    direction: str = "SELL",
    score: float = 82.0,
    meta_decision: str = "REJECT",
    cal_prob: float | None = 0.20,
    cal_status: str = "CALIBRATED",
    ev_r: float | None = -0.49,
    regime: str = "UNCERTAIN",
    regime_compat: bool = False,
    rr: float = 2.0,
    risk_amt: float = 50.0,
    freshness: float = 5.0,
) -> OpportunityCandidate:
    return OpportunityCandidate(
        symbol=symbol,
        category="FOREX",
        market="FOREX",
        provider="mt5_broker_terminal",
        provider_label="MT5",
        exchange="MetaQuotes-Demo",
        source_mode="MT5_DEMO",
        adapter_capability="DEMO_EXECUTABLE",
        direction=direction,
        signal_class=SignalClassification.SELL if direction == "SELL" else SignalClassification.BUY,
        timeframe="M15",
        score=score,
        selected_strategy="QS_01",
        entry_price=1.0900,
        stop_loss=1.0930 if direction == "SELL" else 1.0870,
        take_profit_1=1.0840 if direction == "SELL" else 1.0960,
        risk_reward=rr,
        risk_amount_currency=risk_amt,
        spread_points=12.0,
        signal_freshness_sec=freshness,
        regime=regime,
        conflicts=["Opposing bias on H4, D1"] if meta_decision == "REJECT" else [],
        quant_intelligence={
            "availability_status": "AVAILABLE",
            "meta_decision": meta_decision,
            "calibrated_probability": cal_prob,
            "calibration_status": cal_status,
            "expected_net_value_r": ev_r,
            "regime": regime,
            "regime_compatible": regime_compat,
            "model_version": "meta_v1" if cal_status == "CALIBRATED" else None,
        },
        hunter_evaluation={
            "passed": meta_decision == "APPROVE" and (cal_prob or 0) >= 0.80 and (ev_r or 0) > 0 and regime_compat,
            "decision": "HIGH_CONFIDENCE_QUALIFIED" if meta_decision == "APPROVE" else ("REJECT" if meta_decision == "REJECT" else "ABSTAIN"),
            "gate_failures": [] if meta_decision == "APPROVE" else [f"Meta={meta_decision}, EV={ev_r}R, Regime={regime}"],
        },
    )


def test_01_02_03_07_08_09_10_crypto_retrieval_integration_identity_and_levels(tmp_path: Path) -> None:
    """Tests 1, 2, 3, 7, 8, 9, 10: retrieval, integration, provider identity, ID, LONG/SHORT, Entry/SL/TP."""
    s_long = _make_cf_signal(signal_id="cfs-fix-long-01", symbol="BTCUSDT", direction=FuturesSignalDirection.LONG, entry=90000.0, sl=89000.0, tp1=92000.0, tp2=94000.0, rank_score=74.0)
    s_short = _make_cf_signal(signal_id="cfs-fix-short-01", symbol="SOLUSDT", direction=FuturesSignalDirection.SHORT, entry=180.0, sl=185.0, tp1=170.0, tp2=160.0, regime="DOWNTREND", rank_score=71.0)
    analyses = [
        _make_analysis("BTCUSDT", regime="UPTREND", bid=89995.0, ask=90005.0, mark_price=90001.0),
        _make_analysis("SOLUSDT", regime="DOWNTREND", bid=179.95, ask=180.05, mark_price=180.01),
    ]
    svc = _build_fixture_services(tmp_path, [s_long, s_short], analyses)
    view = build_crypto_futures_opportunity_view(svc)

    assert view["provider"] == CF_PROVIDER_ID
    assert view["provider_label"] == CF_PROVIDER_LABEL
    assert view["exchange"] == CF_EXCHANGE
    assert view["contract_type"] == CF_CONTRACT_LABEL
    assert view["market_filter"] == CF_MARKET
    assert len(view["active_long"]) == 1
    assert len(view["active_short"]) == 1

    l_item = view["active_long"][0]
    assert l_item["signal_id"] == "cfs-fix-long-01"
    assert l_item["direction"] == "LONG"
    assert l_item["entry_price"] == 90000.0
    assert l_item["stop_loss"] == 89000.0
    assert l_item["take_profit_1"] == 92000.0
    assert l_item["take_profit_2"] == 94000.0
    assert l_item["source_mode"] == "SHADOW"
    assert l_item["adapter_capability"] == "DATA_ONLY"
    assert l_item["execution_eligible"] is False

    s_item = view["active_short"][0]
    assert s_item["signal_id"] == "cfs-fix-short-01"
    assert s_item["direction"] == "SHORT"
    assert s_item["entry_price"] == 180.0
    assert s_item["stop_loss"] == 185.0
    assert s_item["take_profit_1"] == 170.0
    assert s_item["take_profit_2"] == 160.0


@pytest.mark.asyncio
async def test_04_05_06_market_filtering_strict_no_cross_leak(tmp_path: Path) -> None:
    """Tests 4, 5, 6: CRYPTO_FUTURES, FOREX_MT5, ALL filtering without leaking or mixing units."""
    s_cf = _make_cf_signal(signal_id="cfs-fix-filt-01", symbol="ETHUSDT")
    fx_cand = _make_fx_candidate(symbol="EURUSD", direction="BUY", meta_decision="APPROVE", cal_prob=0.85, ev_r=0.35, regime="UPTREND", regime_compat=True)
    fx_scan = GlobalScanResult(
        scan_id="gscan-fix-01",
        total_discovered=10,
        total_scanned=10,
        eligible_count=1,
        qualified_count=1,
        rejected_count=0,
        best_opportunity=fx_cand,
        ranked_opportunities=[fx_cand],
    )
    svc = _build_fixture_services(tmp_path, [s_cf], [_make_analysis("ETHUSDT")], fx_scan=fx_scan)

    assert normalize_market_filter("CRYPTO FUTURES") == "CRYPTO_FUTURES"
    assert normalize_market_filter("FOREX / MT5") == "FOREX_MT5"
    assert normalize_market_filter("ALL MARKETS") == "ALL"

    cf_res = await get_latest_opportunities(svc, market="CRYPTO_FUTURES", include_history=False)
    assert cf_res["market_filter"] == "CRYPTO_FUTURES"
    for bucket in ("ranked_opportunities", "shadow_signals", "research_candidates", "rejected_candidates"):
        for r in cf_res.get(bucket, []):
            assert r["market"] == "CRYPTO_FUTURES"
            assert r["provider"] == CF_PROVIDER_ID
    assert cf_res["best_opportunity"] is None  # Uncalibrated CF stays shadow, never promoted or replaced by EURUSD!

    fx_res = await get_latest_opportunities(svc, market="FOREX_MT5", include_history=False)
    assert fx_res["market_filter"] == "FOREX_MT5"
    assert fx_res["best_opportunity"] is not None
    assert fx_res["best_opportunity"]["symbol"] == "EURUSD"
    assert fx_res["best_opportunity"]["provider"] == "mt5_broker_terminal"

    all_res = await get_latest_opportunities(svc, market="ALL", include_history=False)
    assert all_res["market_filter"] == "ALL"
    assert all_res["best_opportunity"]["symbol"] == "EURUSD"
    assert any(x["signal_id"] == "cfs-fix-filt-01" for x in all_res["shadow_signals"])
    assert all(x["spread_points"] is None for x in all_res["shadow_signals"])  # Units never mixed!


def test_11_12_13_rejected_forex_negative_ev_opposing_conflict_and_unavail_prob(tmp_path: Path) -> None:
    """Tests 11, 12, 13: rejected AUDNZD blocked, negative EV rejected, opposing conflict rejected, unavail prob honest."""
    # Exact observed AUDNZD scenario from §7
    audnzd = _make_fx_candidate(
        symbol="AUDNZD", direction="SELL", score=88.0,
        meta_decision="REJECT", cal_prob=0.20, ev_r=-0.49,
        regime="UNCERTAIN", regime_compat=False,
    )
    qs, reasons, hard_rej = classify_forex_qualification(audnzd)
    assert qs == QualificationStatus.REJECTED_CANDIDATE
    assert hard_rej is True
    assert any("REJECT" in r for r in reasons)
    assert any("-0.4900R" in r or "non-positive" in r.lower() for r in reasons)
    assert any("UNCERTAIN" in r for r in reasons)

    # Crypto negative EV + opposing LONG/SHORT conflict + unavailable probability
    s_neg = _make_cf_signal(signal_id="cfs-fix-neg", symbol="BNBUSDT", ev_r=-0.22, val_status="NEGATIVE_EXPECTANCY", rank_score=91.0)
    s_opp_l = _make_cf_signal(signal_id="cfs-fix-opp-l", symbol="BTWUSDT", direction=FuturesSignalDirection.LONG, entry=1.0, sl=0.9, tp1=1.2, tp2=1.4)
    s_opp_s = _make_cf_signal(signal_id="cfs-fix-opp-s", symbol="BTWUSDT", direction=FuturesSignalDirection.SHORT, entry=1.0, sl=1.1, tp1=0.8, tp2=0.6, regime="DOWNTREND")
    s_shadow = _make_cf_signal(signal_id="cfs-fix-shd", symbol="BTCUSDT", cal_status="UNAVAILABLE", cal_prob=None, ev_r=None)
    analyses = [
        _make_analysis("BNBUSDT", regime="UPTREND"),
        _make_analysis("BTWUSDT", regime="UPTREND"),
        _make_analysis("BTCUSDT", regime="UPTREND"),
    ]
    svc = _build_fixture_services(tmp_path, [s_neg, s_opp_l, s_opp_s, s_shadow], analyses)
    view = build_crypto_futures_opportunity_view(svc)

    assert view["best_opportunity"] is None
    assert view["qualified_count"] == 0
    rej_ids = {r["signal_id"] for r in view["rejected_candidates"]}
    assert {"cfs-fix-neg", "cfs-fix-opp-l", "cfs-fix-opp-s"}.issubset(rej_ids)
    btc_shd = next(x for x in view["shadow_signals"] if x["signal_id"] == "cfs-fix-shd")
    assert btc_shd["calibrated_probability"] is None
    assert btc_shd["calibration_status"] == "UNAVAILABLE"
    assert btc_shd["qualification_status"] == QualificationStatus.SHADOW_SIGNAL.value
    assert view["diagnostics"]["calibration_display"] == "WIN PROBABILITY: UNAVAILABLE"


def test_14_15_16_stale_expired_and_resolved_excluded(tmp_path: Path) -> None:
    """Tests 14, 15, 16: stale data rejected; expired & resolved excluded from active lists."""
    s_stale = _make_cf_signal(signal_id="cfs-fix-stale", symbol="LINKUSDT")
    s_exp = _make_cf_signal(signal_id="cfs-fix-exp", symbol="ETHUSDT", hours_ago_gen=6.0, hours_from_now_expiry=-1.0)
    s_res = _make_cf_signal(signal_id="cfs-fix-res", symbol="BTCUSDT", lifecycle=FuturesSignalLifecycle.TP2_HIT, outcome="WIN_TP2")
    analyses = [
        _make_analysis("LINKUSDT", data_state="STALE", age_seconds=900.0),
        _make_analysis("ETHUSDT"),
        _make_analysis("BTCUSDT"),
    ]
    svc = _build_fixture_services(tmp_path, [s_stale, s_exp, s_res], analyses)
    view = build_crypto_futures_opportunity_view(svc, include_history=True)

    active_ids = {x["signal_id"] for x in view["active_long"] + view["active_short"] + view["qualified_opportunities"]}
    assert "cfs-fix-stale" not in active_ids
    assert "cfs-fix-exp" not in active_ids
    assert "cfs-fix-res" not in active_ids
    assert any(r["signal_id"] == "cfs-fix-stale" for r in view["rejected_candidates"])
    assert any(e["signal_id"] == "cfs-fix-exp" for e in view["expired_signals"])
    assert any(r["signal_id"] == "cfs-fix-res" for r in view["resolved_signals"])


def test_17_19_20_dedup_db_consistency_and_restart_persistence(tmp_path: Path) -> None:
    """Tests 17, 19, 20: repeated API reads create zero duplicates, DB matches API, restart keeps IDs."""
    s1 = _make_cf_signal(signal_id="cfs-fix-persist-01", symbol="BTCUSDT")
    svc = _build_fixture_services(tmp_path, [s1], [_make_analysis("BTCUSDT")])

    v1 = build_crypto_futures_opportunity_view(svc)
    v2 = build_crypto_futures_opportunity_view(svc)
    assert len(svc.crypto_futures.store.list_signals(limit=100)) == 1
    assert v1["diagnostics"]["total_signals_persisted"] == 1
    assert v2["diagnostics"]["total_signals_persisted"] == 1
    assert v1["active_long"][0]["signal_id"] == "cfs-fix-persist-01"

    # Simulate restart by instantiating a brand new SQLiteStore + FuturesSignalStore against same DB file
    restarted_db = SQLiteStore(tmp_path / "test_fixture_p181.db")
    restarted_store = FuturesSignalStore(restarted_db)
    restarted_rows = restarted_store.list_signals(limit=100)
    assert len(restarted_rows) == 1
    assert restarted_rows[0]["signal_id"] == "cfs-fix-persist-01"


@pytest.mark.asyncio
async def test_18_api_error_handling_no_forex_fallback(tmp_path: Path) -> None:
    """Test 18: missing CryptoFuturesEngine yields PROVIDER_UNAVAILABLE, NEVER Forex fallback."""
    fx_cand = _make_fx_candidate(symbol="EURUSD", direction="BUY", meta_decision="APPROVE", cal_prob=0.88, ev_r=0.45, regime="UPTREND", regime_compat=True)
    fx_scan = GlobalScanResult(
        scan_id="gscan-fx-only",
        total_discovered=5,
        total_scanned=5,
        eligible_count=1,
        qualified_count=1,
        rejected_count=0,
        best_opportunity=fx_cand,
        ranked_opportunities=[fx_cand],
    )
    svc = _build_fixture_services(tmp_path, [], [], fx_scan=fx_scan)
    svc.crypto_futures = None

    cf_view = await get_latest_opportunities(svc, market="CRYPTO_FUTURES", include_history=True)
    assert cf_view["best_opportunity"] is None
    assert cf_view["ranked_opportunities"] == []
    assert cf_view["diagnostics"]["empty_state_code"] == "PROVIDER_UNAVAILABLE"

    # Route parity check on /crypto-futures/opportunity-view vs /opportunities/crypto-futures
    cf_route_view = await get_crypto_futures_opportunities(svc, include_history=True, limit_signals=100)
    assert cf_route_view["diagnostics"]["empty_state_code"] == "PROVIDER_UNAVAILABLE"


@pytest.mark.asyncio
async def test_21_crypto_to_mt5_execution_isolation(tmp_path: Path) -> None:
    """Test 21: Crypto Futures opportunity can NEVER be routed to MT5 execution or lot sizing."""
    cf_cand = OpportunityCandidate(
        symbol="BTCUSDT",
        category="CRYPTO_FUTURES",
        market="CRYPTO_FUTURES",
        provider="binance_futures_public",
        provider_label="BINANCE_FUTURES",
        exchange="Binance",
        contract_type=CF_CONTRACT_LABEL,
        source_mode="SHADOW",
        adapter_capability="DATA_ONLY",
        qualification_status="QUALIFIED_OPPORTUNITY",
        direction="LONG",
        signal_class=SignalClassification.STRONG_BUY,
        timeframe="M15",
        score=90.0,
        selected_strategy="CF_TREND_FOLLOWING",
        entry_price=90000.0,
        stop_loss=89000.0,
        take_profit_1=92000.0,
    )
    svc = _build_fixture_services(tmp_path, [], [])
    svc.opportunities.latest_scan = GlobalScanResult(
        scan_id="gscan-iso-test",
        total_discovered=1,
        total_scanned=1,
        eligible_count=1,
        qualified_count=1,
        rejected_count=0,
        best_opportunity=cf_cand,
        ranked_opportunities=[cf_cand],
    )
    with pytest.raises(HTTPException) as exc:
        await prepare_best_demo_order(DemoOrderPayload(confirm=True), svc)
    assert exc.value.status_code == 403
    assert "MT5" in str(exc.value.detail)


def test_22_defensive_cached_rejected_forex_stripped_from_view(tmp_path: Path) -> None:
    """Test 22: even if a legacy cached GlobalScanResult held rejected AUDNZD as best_opportunity, view blocks it."""
    audnzd = _make_fx_candidate(
        symbol="AUDNZD", direction="SELL", score=84.0,
        meta_decision="REJECT", cal_prob=0.20, ev_r=-0.49,
        regime="UNCERTAIN", regime_compat=False,
    )
    legacy_scan = GlobalScanResult(
        scan_id="gscan-legacy-bad",
        total_discovered=100,
        total_scanned=50,
        eligible_count=1,
        rejected_count=0,
        best_opportunity=audnzd,
        ranked_opportunities=[audnzd],
    )
    svc = _build_fixture_services(tmp_path, [], [], fx_scan=legacy_scan)
    fx_view = svc.opportunities.get_market_scan_view("FOREX_MT5")
    assert fx_view["best_opportunity"] is None
    assert fx_view["qualified_count"] == 0
    assert any(r["symbol"] == "AUDNZD" for r in fx_view["rejected_candidates"])


def test_cf_qualification_spread_and_cost_invalidation() -> None:
    """Additional boundary check: wide spread & transaction costs consuming TP1 block promotion."""
    sig = _make_cf_signal(signal_id="cfs-fix-spr", symbol="BTCUSDT", cost_r=2.5, entry=90000.0, sl=89000.0, tp1=91500.0, tp2=93000.0).model_dump(mode="json")
    analysis = _make_analysis("BTCUSDT", spread_bps=35.0, regime="UPTREND")
    qs, reasons, hard = classify_crypto_futures_qualification(
        sig,
        analysis=analysis,
        live_data_state="LIVE",
        live_freshness_sec=1.0,
        analysis_age_sec=5.0,
        live_spread_bps=35.0,
        opposing_signal_ids=[],
    )
    assert qs == QualificationStatus.REJECTED_CANDIDATE
    assert hard is True
    assert any("Spread" in r for r in reasons)
    assert any("Transaction costs" in r for r in reasons)


def test_cf_route_view_parity_uses_same_store(tmp_path: Path) -> None:
    """Verify /crypto-futures/opportunity-view wrapper works cleanly with identical DB records."""
    import asyncio
    s_l = _make_cf_signal(signal_id="cfs-fix-par-01", symbol="ETHUSDT")
    svc = _build_fixture_services(tmp_path, [s_l], [_make_analysis("ETHUSDT")])
    r1 = asyncio.run(get_opportunity_view(include_history=True, limit_signals=500, services=svc))
    r2 = asyncio.run(get_crypto_futures_opportunities(svc, include_history=True, limit_signals=500))
    assert r1["active_long"][0]["signal_id"] == r2["active_long"][0]["signal_id"] == "cfs-fix-par-01"
    assert r1["diagnostics"]["total_signals_persisted"] == r2["diagnostics"]["total_signals_persisted"] == 1
