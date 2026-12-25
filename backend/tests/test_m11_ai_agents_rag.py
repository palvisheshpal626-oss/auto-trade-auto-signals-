"""Automated tests for Phase 8: M11 AI/ML Engine, 15 Specialist Agents & Local RAG."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

from app.ai_engine.agents import AGENT_SPECS
from app.ai_engine.features import LeakageGuard
from app.ai_engine.models import ApprovalStatus, ModelStage
from app.ai_engine.rag_store import LocalRAGStore
from app.config import Settings
from app.main import create_app
from app.market_data.models import NormalizedCandle


def _make_synthetic_candles(
    symbol: str = "EURUSD",
    count: int = 160,
    drift: float = 0.0004,
    spike_last: bool = False,
) -> list[NormalizedCandle]:
    rng = np.random.default_rng(42)
    t0 = datetime(2026, 1, 1, tzinfo=UTC)
    price = 1.1000
    candles: list[NormalizedCandle] = []
    for i in range(count):
        ret = drift + float(rng.normal(0, 0.0012))
        if spike_last and i == count - 1:
            ret = 0.06  # large price shock for PyOD test
        o = price
        c = max(0.01, o * (1.0 + ret))
        h = max(o, c) * (1.0 + abs(float(rng.normal(0, 0.0005))))
        low = min(o, c) * (1.0 - abs(float(rng.normal(0, 0.0005))))
        candles.append(
            NormalizedCandle(
                broker_symbol=symbol,
                internal_symbol=symbol,
                timeframe="M15",
                timestamp_utc=t0 + timedelta(minutes=15 * i),
                open=round(o, 5),
                high=round(h, 5),
                low=round(low, 5),
                close=round(c, 5),
                tick_volume=int(100 + rng.integers(0, 150)),
                data_source="TEST",
            )
        )
        price = c
    return candles


def test_leakage_guard_chronological_and_future_detection() -> None:
    t0 = datetime(2026, 1, 1, tzinfo=UTC)
    ts = [t0 + timedelta(minutes=15 * i) for i in range(50)]
    s_tr, s_val, s_te, audit = LeakageGuard.chronological_split(ts)
    assert audit.passed is True
    assert audit.train_end_utc < audit.val_start_utc
    assert audit.val_end_utc < audit.test_start_utc
    assert s_tr.stop == 30 and s_val.stop == 40 and s_te.stop == 50

    # Non-monotonic timestamps must fail audit
    bad_ts = list(ts)
    bad_ts[10] = bad_ts[9]
    _, _, _, bad_audit = LeakageGuard.chronological_split(bad_ts)
    assert bad_audit.passed is False
    assert bad_audit.violations

    # Feature after label timestamp must be flagged
    violations = LeakageGuard.validate_feature_label_alignment(
        [t0 + timedelta(minutes=30)], [t0 + timedelta(minutes=15)]
    )
    assert len(violations) == 1


def test_rag_store_ingest_search_dedup_and_delete(tmp_path: Path) -> None:
    rag = LocalRAGStore(storage_dir=tmp_path / "rag")
    rag.seed_builtin_trading_rules()
    assert len(rag.documents) == 3

    doc1 = rag.ingest_text(
        title="Custom SMC Guide",
        text="Order blocks with displacement and fair value gaps indicate institutional imbalance.",
        doc_type="MD",
    )
    # Duplicate content hash returns existing doc without duplicating chunks
    doc_dup = rag.ingest_text(
        title="Custom SMC Guide Copy",
        text="Order blocks with displacement and fair value gaps indicate institutional imbalance.",
        doc_type="MD",
    )
    assert doc_dup.document_id == doc1.document_id
    assert len(rag.documents) == 4

    cites = rag.search("institutional imbalance fair value gaps", top_k=2)
    assert len(cites) >= 1
    assert cites[0].document_name
    assert cites[0].score > 0

    assert rag.delete_document(doc1.document_id) is True
    assert len(rag.documents) == 3


def test_m11_ml_models_agents_and_api_endpoints(tmp_path: Path) -> None:
    cfg = Settings(
        SQLITE_PATH=str(tmp_path / "m11.db"),
        DUCKDB_PATH=str(tmp_path / "m11.duckdb"),
        PARQUET_DIR=str(tmp_path / "parquet"),
        LOG_DIR=str(tmp_path / "logs"),
        REDIS_ENABLED=False,
    )
    app = create_app(cfg)
    with TestClient(app) as client:
        candles = _make_synthetic_candles("EURUSD", count=160, drift=0.0005, spike_last=True)
        ai = client.app.state.services.ai_engine  # type: ignore[union-attr]

        # Inject synthetic candles into M01 fetch_candles mock
        ai.chart_ta.market_data.fetch_candles = (  # type: ignore[method-assign]
            lambda symbol, tf="M15", count=250: {"valid_candles": candles}
        )

        # 1. Overview & 15 Agent Registry
        ov = client.get("/api/v1/ai/overview")
        assert ov.status_code == 200
        assert ov.json()["agent_count"] == 15

        ag_list = client.get("/api/v1/agents")
        assert ag_list.status_code == 200
        assert ag_list.json()["count"] == len(AGENT_SPECS) == 15

        # 2. Regime, Volatility, Anomalies
        reg_resp = client.get("/api/v1/ai/regime/EURUSD?timeframe=M15")
        assert reg_resp.status_code == 200
        assert reg_resp.json()["regime"]["current_regime"]

        vol_resp = client.get("/api/v1/ai/volatility-forecast/EURUSD?timeframe=M15")
        assert vol_resp.status_code == 200
        assert vol_resp.json()["volatility_forecast"]["forecast_volatility"] >= 0.0

        anm_resp = client.get("/api/v1/ai/anomalies/EURUSD?timeframe=M15")
        assert anm_resp.status_code == 200
        assert anm_resp.json()["count"] >= 1

        # 3. Trend Forecast (XGBoost, LightGBM, PyTorch MLP) + Calibration + SHAP + MLflow
        for fam in ("xgboost", "lightgbm", "pytorch_mlp"):
            tf_resp = client.get(
                f"/api/v1/ai/trend-forecast/EURUSD?timeframe=M15&model_family={fam}"
            )
            assert tf_resp.status_code == 200
            body = tf_resp.json()
            assert 0.0 <= body["trend_forecast"]["bullish_prob"] <= 1.0
            assert body["calibration"]["calibration_method"] in {
                "ISOTONIC",
                "PLATT_SIGMOID",
                "UNCALIBRATED_INSUFFICIENT_DATA",
            }

        # Check Models, Approve Gate, Rollback, MLflow, XAI
        models_resp = client.get("/api/v1/ai/models").json()["models"]
        assert len(models_resp) >= 3
        m_id = models_resp[0]["model_id"]
        assert models_resp[0]["stage"] == ModelStage.CHALLENGER
        assert models_resp[0]["approved_by_human"] is False

        app_resp = client.post(f"/api/v1/ai/models/{m_id}/approve")
        assert app_resp.status_code == 200
        assert app_resp.json()["model"]["stage"] == ModelStage.PRODUCTION
        assert app_resp.json()["model"]["approval_status"] == ApprovalStatus.APPROVED

        rb_resp = client.post(f"/api/v1/ai/models/{m_id}/rollback")
        assert rb_resp.status_code == 200
        assert rb_resp.json()["model"]["stage"] == ModelStage.ARCHIVED

        assert client.get("/api/v1/mlflow/runs").status_code == 200
        assert client.get("/api/v1/mlflow/experiments").status_code == 200
        assert client.get(f"/api/v1/ai/drift/{m_id}").status_code == 200

        # 4. Run full 15-Agent LangGraph Intelligence Report
        run_resp = client.post(
            "/api/v1/agents/analyze",
            json={"symbol": "EURUSD", "timeframe": "M15", "timeout_seconds": 8.0},
        )
        assert run_resp.status_code == 200
        rep = run_resp.json()["report"]
        assert rep["executable_order"] is False
        assert len(rep["agent_reports"]) == 15
        run_id = rep["report_id"]
        pred_id = rep["trend_forecast"]["prediction_id"]

        assert client.get(f"/api/v1/ai/explainability/{pred_id}").status_code == 200
        assert client.get(f"/api/v1/agents/runs/{run_id}").status_code == 200
        assert client.get(f"/api/v1/agents/consensus/{run_id}").status_code == 200
        assert client.get("/api/v1/agents/AGENT_10").status_code == 200

        # 5. RAG API endpoints
        assert client.get("/api/v1/rag/status").status_code == 200
        assert client.get("/api/v1/rag/documents").status_code == 200
        add_doc = client.post(
            "/api/v1/rag/documents",
            json={
                "title": "API Test Rule",
                "text": "Always check M18 risk gate.",
                "doc_type": "TXT",
            },
        )
        assert add_doc.status_code == 200
        doc_id = add_doc.json()["document"]["document_id"]
        assert (
            client.post("/api/v1/rag/search", json={"query": "M18 risk gate"}).json()["count"] >= 1
        )
        assert client.post("/api/v1/rag/reindex").status_code == 200
        assert client.delete(f"/api/v1/rag/documents/{doc_id}").status_code == 200
