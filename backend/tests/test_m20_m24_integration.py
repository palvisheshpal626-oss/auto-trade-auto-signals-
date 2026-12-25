"""Automated integration tests for Phase 15: M20-M24 Complete System Integration."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from app.main import create_app


def test_m20_m21_m23_m24_end_to_end_integration() -> None:
    app = create_app()
    with TestClient(app) as client:
        services = client.app.state.services

        # 1. Verify all M01-M24 modules active in system/status
        sys_res = client.get("/api/v1/system/status")
        assert sys_res.status_code == 200
        mods = {m["id"]: m["status"] for m in sys_res.json()["modules"]}
        assert mods["M20-M21"] == "phase15_m20_m21_active"
        assert mods["M22"] == "phase15_m22_active"
        assert mods["M23"] == "phase15_m23_active"
        assert mods["M24"] == "phase15_m24_active"

        # 2. M20 Portfolio Analytics: Paper vs MT5_DEMO strictly separated
        rep_paper = client.get("/api/v1/portfolio/report?execution_mode=PAPER")
        rep_demo = client.get("/api/v1/portfolio/report?execution_mode=MT5_DEMO")
        assert rep_paper.status_code == 200
        assert rep_demo.status_code == 200
        assert rep_paper.json()["execution_mode"] == "PAPER"
        assert rep_demo.json()["execution_mode"] == "MT5_DEMO"
        assert client.get("/api/v1/portfolio/attribution/strategies").status_code == 200
        assert client.get("/api/v1/portfolio/attribution/symbols").status_code == 200
        assert client.get("/api/v1/portfolio/charts").status_code == 200

        # 3. M21 Self-Learning: post-trade eval, drift check, human-gated promotion & rollback
        assert client.post("/api/v1/learning/evaluate-trades").status_code == 200
        drift_res = client.post("/api/v1/learning/drift-check")
        assert drift_res.status_code == 200

        # Drift check with synthetic degrading sequence detects drift
        degrading = [20.0] * 12 + [-25.0] * 12
        d_rep = services.learning.check_drift(pnls_override=degrading)
        assert d_rep.drift_detected is True

        cand_res = client.post(
            "/api/v1/learning/candidates",
            json={
                "model_name": "Challenger_XGB_v2",
                "version": "2.0.0",
                "oos_expectancy": 12.5,
                "oos_sharpe": 1.6,
                "max_drawdown_pct": 6.5,
                "profit_factor": 1.45,
                "sample_trades": 45,
            },
        )
        assert cand_res.status_code == 200
        mid = cand_res.json()["model_id"]

        # Promotion without confirm=True must fail (human gate)
        assert (
            client.post(
                "/api/v1/learning/promote",
                json={"model_id": mid, "confirm": False},
            ).status_code
            == 400
        )

        # Confirmed promotion succeeds, then rollback restores previous Champion
        prom_res = client.post(
            "/api/v1/learning/promote",
            json={"model_id": mid, "confirm": True, "reason": "Test promotion"},
        )
        assert prom_res.status_code == 200
        assert prom_res.json()["role"] == "CHAMPION"

        rb_res = client.post(
            "/api/v1/learning/rollback",
            json={"model_id": mid, "confirm": True, "reason": "Test rollback"},
        )
        assert rb_res.status_code == 200
        assert client.get("/api/v1/learning/overview").status_code == 200

        # 4. M23 Structured Audit Logs & Secret Redaction
        log_res = client.post(
            "/api/v1/logs/record",
            json={
                "category": "SECURITY_AUDIT",
                "event_type": "CREDENTIAL_CHECK",
                "message": "Audit secret redaction test",
                "details": {"api_key": "super_secret_123", "symbol": "EURUSD"},
            },
        )
        assert log_res.status_code == 200
        assert log_res.json()["details"]["api_key"] == "***REDACTED***"
        logs_list = client.get("/api/v1/logs?category=SECURITY_AUDIT&limit=10")
        assert logs_list.status_code == 200
        assert len(logs_list.json()) >= 1

        # 5. M24 Supabase Sync Engine: blocks high-freq ticks, buffers persistent records locally
        assert services.sync_worker.enqueue_event("TICK_STREAM", "tk_1", {"bid": 1.08}) is False
        assert (
            services.sync_worker.enqueue_event(
                "AUDIT_LOG",
                f"aud_{uuid.uuid4().hex[:8]}",
                {"event": "test_outbox_record"},
            )
            is True
        )
        assert client.get("/api/v1/sync/status").status_code == 200
        assert client.get("/api/v1/sync/outbox").status_code == 200
        trig = client.post("/api/v1/sync/trigger")
        assert trig.status_code == 200
        assert trig.json()["status"] in ("OFFLINE_BUFFERED_LOCAL", "SYNCED", "IDLE")
