"""Tests for Multi-Exchange Crypto Discovery deduplication (venue instruments vs unique base assets)."""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from app.crypto_futures.multi_exchange_crypto_discovery import discover_multi_exchange_crypto


def test_deduplicates_venue_keys_and_separates_unique_bases(tmp_path: Path):
    fake_adapters = [
        ("EX_A", lambda: [
            {"exchange": "EX_A", "market_type": "PERPETUAL", "symbol": "BTCUSDT", "base_asset": "BTC", "quote_asset": "USDT"},
            {"exchange": "EX_A", "market_type": "PERPETUAL", "symbol": "BTCUSDT", "base_asset": "BTC", "quote_asset": "USDT"},  # dup
            {"exchange": "EX_A", "market_type": "PERPETUAL", "symbol": "ETHUSDT", "base_asset": "ETH", "quote_asset": "USDT"},
        ]),
        ("EX_B", lambda: [
            {"exchange": "EX_B", "market_type": "PERPETUAL", "symbol": "BTCUSDT", "base_asset": "BTC", "quote_asset": "USDT"},
        ]),
        ("EX_DOWN", lambda: (_ for _ in ()).throw(RuntimeError("timeout"))),
    ]
    with patch("app.crypto_futures.multi_exchange_crypto_discovery._ADAPTERS", fake_adapters):
        res = discover_multi_exchange_crypto(persist=True, db_path=tmp_path / "mxi.db")
    assert res["adapters_connected"] == 2
    assert res["total_venue_instruments"] == 3  # EX_A BTC, EX_A ETH, EX_B BTC
    assert res["unique_cryptocurrencies"] == 2  # BTC, ETH
    assert res["persisted"] is True
    assert "Hi Vishesh!" in res["moti_summary"]
    assert res["safety_lock"]["execution_allowed"] is False
