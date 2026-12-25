"""Phase 19.3 Final Acceptance & Safety Regression Tests."""

from __future__ import annotations

import tempfile
from pathlib import Path

from app.crypto_futures.research_19_1 import _readiness_tier
from app.crypto_futures.research_19_2 import compute_rolling_windows
from app.execution.binance_futures_adapter import FUTURES_BASE_URLS, BinanceFuturesExecutionAdapter
from app.execution.exchange_credentials import ExchangeCredentialVault
from app.execution.exchange_models import ExchangeEnvironment, ExchangeVenue


def test_binance_demo_url_isolation_and_dpapi_security() -> None:
    assert FUTURES_BASE_URLS[ExchangeEnvironment.DEMO] == "https://demo-fapi.binance.com"
    assert FUTURES_BASE_URLS[ExchangeEnvironment.TESTNET] == "https://testnet.binancefuture.com"
    assert FUTURES_BASE_URLS[ExchangeEnvironment.LIVE] == "https://fapi.binance.com"
    assert FUTURES_BASE_URLS[ExchangeEnvironment.DISABLED] == ""

    with tempfile.TemporaryDirectory() as td:
        vault = ExchangeCredentialVault(vault_dir=Path(td))
        meta = vault.save(
            ExchangeVenue.BINANCE_FUTURES,
            api_key="demo_acceptance_key_9876",
            api_secret="super_secret_should_never_leak",
            environment=ExchangeEnvironment.DEMO,
        )
        assert "super_secret_should_never_leak" not in str(meta)
        loaded = vault.load(ExchangeVenue.BINANCE_FUTURES)
        assert loaded.environment == ExchangeEnvironment.DEMO
        assert loaded.configured is True
        ad = BinanceFuturesExecutionAdapter(vault)
        assert ad.base_url() == "https://demo-fapi.binance.com"
        # Unverified credentials MUST remain DATA_ONLY (fail-closed!)
        assert ad.capability().value == "DATA_ONLY"
        assert ad.real_trading_authorized is False


def test_failed_holdout_cannot_promote_and_rolling_windows_honest() -> None:
    assert _readiness_tier(30, 0.25, 0.15, -0.05) == "HOLDOUT_FAILED"
    assert _readiness_tier(80, 0.10, 0.05, 0.00) == "HOLDOUT_FAILED"
    assert _readiness_tier(72, 0.3071, 0.2780, 0.2261) == "STRONGER_OOS_50PLUS"

    sample17 = [
        {"outcome": "WIN_TP2" if i < 7 else "LOSS_SL", "realized_net_r": 2.0 if i < 7 else -1.0}
        for i in range(17)
    ]
    rw = compute_rolling_windows(sample17)
    assert rw["last_10"]["actual_sample"] == 10
    assert rw["last_10"]["sufficient_for_window"] is True
    assert rw["last_25"]["actual_sample"] == 17
    assert rw["last_25"]["sufficient_for_window"] is False
    assert rw["last_100"]["actual_sample"] == 17
    assert rw["last_100"]["sufficient_for_window"] is False
