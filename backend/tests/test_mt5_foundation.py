"""Tests for MetaTrader 5 Foundation Service (Read-only Phase 1)."""

from pathlib import Path

from app.market_data.mt5_service import MT5_PACKAGE_AVAILABLE, MT5Service


def test_mt5_missing_terminal_reports_not_installed(tmp_path: Path) -> None:
    svc = MT5Service(terminal_path=str(tmp_path / "nonexistent_terminal64.exe"))
    ok = svc.initialize()
    assert ok is False

    health = svc.health_check()
    assert health["package_installed"] is MT5_PACKAGE_AVAILABLE
    assert health["terminal_installed"] is False
    if MT5_PACKAGE_AVAILABLE:
        assert health["status"] == "not_installed"
    assert svc.get_terminal_info() is None
    assert svc.get_account_info() is None
