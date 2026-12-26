# Phase 55 — New Library Functional Experiments

**Generated UTC:** `2026-12-26T05:13:11.747406+00:00`  
**SQLite `PRAGMA quick_check`:** `ok`  
**Python Runtime:** `3.13.17`  
**Safety Lock:** `shadow_mode=True`, `live_trading_enabled=False`, `real_trading_authorized=False`, `execution_allowed=False`  
**Acceptance Status:** `MANUAL_SIGNAL_NOT_READY` (`passed=9`, `failed=12`)

Each newly installed library was executed against real `BTCUSDT` H1 candles from `data/duckdb/research.duckdb` (limit 2,000 rows).

| Library | Status | Measured Output |
| --- | --- | --- |
| `hmmlearn` | `FUNCTIONALLY_TESTED` | `{"states": 2, "eval_bars": 200, "ms": 1684.0}` |
| `ruptures` | `FUNCTIONALLY_TESTED` | `{"changepoints_found": 2, "ms": 288.2}` |
| `arch` | `FUNCTIONALLY_TESTED` | `{"next_1h_vol_pct": 0.275, "ms": 1034.8}` |
| `ta` | `FUNCTIONALLY_TESTED` | `{"last_rsi14": 58.39, "ms": 9.6}` |
| `prometheus_client` | `FUNCTIONALLY_TESTED` | `{"version": "installed"}` |
| `quantstats` | `FUNCTIONALLY_TESTED` | `{"sample_sharpe_500h": 0.1641}` |
| `backtesting` | `FUNCTIONALLY_TESTED` | `{"version": "0.6.6"}` |
