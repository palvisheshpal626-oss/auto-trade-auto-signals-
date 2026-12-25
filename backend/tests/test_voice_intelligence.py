"""Tests for Full-System AI Voice Intelligence, Context Follow-ups, P&L Separation, and Safety."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from app.persistence.sqlite_store import SQLiteStore
from app.voice.intelligence import VoiceIntelligenceService


def _make_voice_services(tmp_path, *, connected: bool = True, multi_btc: bool = True):
    sqlite = SQLiteStore(tmp_path / "voice_intel.db")
    sqlite.initialize()
    positions = {}
    if multi_btc:
        positions = {
            "p1": SimpleNamespace(
                position_ticket=1001,
                symbol="BTCUSD",
                direction="BUY",
                volume=0.05,
                entry_price=95000.0,
                current_price=95500.0,
                sl=94000.0,
                tp=97000.0,
                floating_pnl=25.0,
                status="OPEN",
            ),
            "p2": SimpleNamespace(
                position_ticket=1002,
                symbol="BTCUSD",
                direction="SELL",
                volume=0.02,
                entry_price=95600.0,
                current_price=95500.0,
                sl=96200.0,
                tp=94500.0,
                floating_pnl=2.0,
                status="OPEN",
            ),
        }

    mt5 = SimpleNamespace(
        health_check=lambda: {"status": "connected" if connected else "disconnected"},
        history_deals_get=lambda _d1, _d2: [
            {"ticket": 11, "position_id": 500, "symbol": "EURUSD", "type": 0, "entry": 0, "volume": 0.1, "price": 1.1, "profit": 0.0, "commission": -0.7, "swap": 0.0, "fee": 0.0, "time": int(datetime.now(UTC).timestamp()) - 300},
            {"ticket": 12, "position_id": 500, "symbol": "EURUSD", "type": 1, "entry": 1, "volume": 0.1, "price": 1.105, "profit": 50.0, "commission": -0.7, "swap": -0.1, "fee": 0.0, "time": int(datetime.now(UTC).timestamp()) - 60},
        ] if connected else None,
        get_account_info=lambda: {"balance": 100000.0, "equity": 100027.0, "margin_free": 99500.0} if connected else None,
    )
    exe = SimpleNamespace(
        mt5=mt5,
        positions=positions,
        trades=[],
        risk_engine=SimpleNamespace(get_overview=lambda: {"global_emergency_stop": False, "rules_count": 25}),
    )
    started_flag = {"started": False}

    async def _start_auto():
        started_flag["started"] = True
        return {"started": True, "state": "RUNNING"}

    services = SimpleNamespace(
        sqlite=sqlite,
        mt5=mt5,
        execution=exe,
        chart_ta=SimpleNamespace(
            get_candles=lambda sym, tf, count=120: [SimpleNamespace(open=1.0, high=1.1, low=0.9, close=1.05) for _ in range(40)],
            compute_indicators=lambda c, n: {"indicators": [{"name": "RSI_14"}]},
            understand_chart=lambda s, tf, c: SimpleNamespace(overall_bias="BULLISH"),
        ),
        learning=SimpleNamespace(
            overview=lambda: {
                "verified_training_trades": 45,
                "shadow_observations_count": 12,
                "river_online": {"samples_learned": 43, "skipped_breakeven": 2, "accuracy": 0.41, "majority_baseline_accuracy": 0.53},
                "last_feature_drift": {"status": "STABLE"},
            },
            get_strategy_profiles=lambda: [
                {"strategy_id": "TF_01", "actual_trades": 15, "win_rate_pct": 53.3, "net_expectancy": 12.5, "profit_factor": 1.45, "evidence_quality": "SMALL_SAMPLE"}
            ],
            get_loss_lessons_summary=lambda: {"total_losses_analyzed": 5, "avoidable_count": 2, "valid_strategy_losses_count": 3, "category_counts": {"POOR_STOP_PLACEMENT": 2, "STRATEGY_FAILURE": 3}},
        ),
        scanner=SimpleNamespace(get_overview=lambda: SimpleNamespace(batch_number=4, unique_scanned_count=1200, total_discovered=13133)),
        autonomous_controller=SimpleNamespace(state=SimpleNamespace(value="STOPPED"), start=_start_auto),
        ai_engine=SimpleNamespace(rag=SimpleNamespace(search=lambda q, top_k=2: [SimpleNamespace(content="M18 Risk Firewall validates every order before MT5.")])),
    )
    return services, started_flag


@pytest.mark.asyncio
async def test_voice_positions_pnl_separation_and_followup_context(tmp_path):
    svc, _ = _make_voice_services(tmp_path)
    vi = VoiceIntelligenceService()

    # 1. Contextual follow-up: analyze BTCUSD -> "Isme koi trade chal rahi hai?"
    r1 = await vi.handle_query(svc, query="BTCUSD analyze karo", session_id="s1", speak=False)
    assert r1["intent"] == "ANALYSIS"
    assert r1["data"]["symbol"] == "BTCUSD"

    r2 = await vi.handle_query(svc, query="Isme koi trade chal rahi hai?", session_id="s1", speak=False)
    assert r2["intent"] in ("POSITIONS", "POSITIONS_CLARIFY")
    assert r2["data"]["count"] == 2
    assert r2["data"]["total_floating_pnl"] == 27.0

    # 2. P&L separates floating vs realized
    r3 = await vi.handle_query(svc, query="Abhi kitna profit loss chal raha hai?", session_id="s1", speak=False)
    assert r3["intent"] == "PNL"
    assert r3["data"]["floating_pnl"] == 27.0
    assert r3["data"]["realized_net_pnl_24h"] == 48.5


@pytest.mark.asyncio
async def test_voice_commands_confirmation_learning_and_disconnected(tmp_path):
    svc, started_flag = _make_voice_services(tmp_path)
    vi = VoiceIntelligenceService()

    # Autonomous start requires explicit confirmation
    c1 = await vi.handle_query(svc, query="Autonomous Mode start karo", session_id="s2", speak=False)
    assert c1["needs_confirmation"] is True
    assert started_flag["started"] is False

    c2 = await vi.handle_query(svc, query="Haan confirm karo", session_id="s2", speak=False)
    assert c2["intent"] == "COMMAND_AUTONOMOUS"
    assert started_flag["started"] is True

    # Learning & Strategy & Open-ended
    lr = await vi.handle_query(svc, query="AI ne aaj kya seekha?", session_id="s2", speak=False)
    assert lr["intent"] == "LEARNING"
    assert lr["language"] == "ENGLISH"

    st = await vi.handle_query(svc, query="Which strategy is performing well?", session_id="s2", speak=False)
    assert st["intent"] == "STRATEGIES"
    assert st["language"] == "ENGLISH"

    oe = await vi.handle_query(svc, query="How does the risk firewall work?", session_id="s2", speak=False)
    assert oe["intent"] in ("RISK", "OPEN_ENDED")

    # Disconnected MT5 reports honestly
    svc_disc, _ = _make_voice_services(tmp_path, connected=False)
    disc = await vi.handle_query(svc_disc, query="Abhi kaun si trades chal rahi hain?", session_id="s3", speak=False)
    assert disc["intent"] == "POSITIONS_UNAVAILABLE"
