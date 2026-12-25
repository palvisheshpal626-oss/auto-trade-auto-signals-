"""Tests for FastAPI foundation endpoints, settings masking, and error handling."""

from pathlib import Path

from fastapi import APIRouter
from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st
from pydantic import SecretStr

from app.config import Settings
from app.core.exceptions import TradingSystemError
from app.main import create_app


def _test_settings(tmp_path: Path) -> Settings:
    return Settings(
        ENVIRONMENT="test",
        LOG_DIR=tmp_path / "logs",
        SQLITE_PATH=tmp_path / "sqlite" / "test.db",
        DUCKDB_PATH=tmp_path / "duckdb" / "test.duckdb",
        PARQUET_DIR=tmp_path / "parquet",
        REDIS_ENABLED=False,
        MT5_TERMINAL_PATH=str(tmp_path / "missing_terminal64.exe"),
        MT5_PASSWORD=SecretStr("super-secret-mt5-password"),
        SUPABASE_URL="",
        SUPABASE_SERVICE_ROLE_KEY=SecretStr("super-secret-supabase-key"),
    )


def test_health_endpoint_returns_genuine_status(tmp_path: Path) -> None:
    app = create_app(_test_settings(tmp_path))
    with TestClient(app) as client:
        resp = client.get("/health")
        assert resp.status_code == 200
        data = resp.json()

        assert data["status"] == "healthy"
        assert data["version"] == "0.1.0"
        assert data["trading_mode"] == "PAPER"
        assert "python_version" in data["runtime"]

        services = data["services"]
        assert services["sqlite"]["status"] == "connected"
        assert services["sqlite"]["journal_mode"].lower() == "wal"
        assert services["sqlite"]["integrity_check"].lower() == "ok"
        assert services["duckdb"]["status"] == "connected"
        assert services["redis"]["status"] == "disabled"
        assert services["supabase"]["status"] == "not_configured"
        assert services["mt5"]["status"] == "not_installed"


def test_system_status_and_modules(tmp_path: Path) -> None:
    app = create_app(_test_settings(tmp_path))
    with TestClient(app) as client:
        status_resp = client.get("/api/v1/system/status")
        assert status_resp.status_code == 200
        body = status_resp.json()
        assert body["phase"]["live_trading_enabled"] is False
        assert len(body["modules"]) >= 15

        modules_resp = client.get("/api/v1/system/modules")
        assert modules_resp.status_code == 200
        assert len(modules_resp.json()["modules"]) == len(body["modules"])


def test_settings_endpoint_never_exposes_secrets(tmp_path: Path) -> None:
    app = create_app(_test_settings(tmp_path))
    with TestClient(app) as client:
        resp = client.get("/api/v1/system/settings")
        assert resp.status_code == 200
        raw_text = resp.text
        assert "super-secret-mt5-password" not in raw_text
        assert "super-secret-supabase-key" not in raw_text
        data = resp.json()["settings"]
        assert data["mt5"]["password_configured"] is True
        assert data["supabase"]["service_role_key_configured"] is True


def test_centralized_exception_handler(tmp_path: Path) -> None:
    app = create_app(_test_settings(tmp_path))
    test_router = APIRouter()

    @test_router.get("/__test_error")
    async def trigger_error() -> None:
        raise TradingSystemError("Simulated domain error", code="TEST_ERR", status_code=418)

    app.include_router(test_router)

    with TestClient(app) as client:
        resp = client.get("/__test_error")
        assert resp.status_code == 418
        err = resp.json()["error"]
        assert err["code"] == "TEST_ERR"
        assert err["message"] == "Simulated domain error"
        assert "trace_id" in err
        assert "timestamp_utc" in err


@given(
    mt5_pw=st.from_regex(r"mt5sec_[A-Za-z0-9]{12,24}", fullmatch=True),
    supa_key=st.from_regex(r"supasec_[A-Za-z0-9]{12,24}", fullmatch=True),
)
def test_property_safe_summary_never_leaks_secrets(mt5_pw: str, supa_key: str) -> None:
    cfg = Settings(
        MT5_PASSWORD=SecretStr(mt5_pw),
        SUPABASE_SERVICE_ROLE_KEY=SecretStr(supa_key),
    )
    serialized = str(cfg.safe_summary())
    assert mt5_pw not in serialized
    assert supa_key not in serialized
