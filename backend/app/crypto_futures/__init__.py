"""Advanced AI Crypto Futures Market Analysis & Signal Intelligence Engine.

Targets Binance USD-M USDT Perpetual Futures strictly separated from Spot,
COIN-M, TradFi perpetuals, Forex, and MT5 Broker data. Reuses existing M01-M24
indicator, pattern, SMC, order-flow, risk (M18), execution (M19/exchange), and
persistence (SQLite/DuckDB/Redis) infrastructure.
"""

from app.crypto_futures.engine import CryptoFuturesEngine

__all__ = ["CryptoFuturesEngine"]
