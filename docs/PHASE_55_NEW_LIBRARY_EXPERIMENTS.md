# Phase 55 — New Library Functional Experiments & Benchmarks

## Initial Phase 55 Batch (`BTCUSDT` H1)

| Library | Status | Metrics |
| --- | --- | --- |
| `hmmlearn` | `FUNCTIONALLY_TESTED` | `{"states": 2, "eval_bars": 200, "ms": 1684.0}` |
| `ruptures` | `FUNCTIONALLY_TESTED` | `{"changepoints_found": 2, "ms": 288.2}` |
| `arch` | `FUNCTIONALLY_TESTED` | `{"next_1h_vol_pct": 0.275, "ms": 1034.8}` |
| `ta` | `FUNCTIONALLY_TESTED` | `{"last_rsi14": 58.39, "ms": 9.6}` |
| `prometheus_client` | `FUNCTIONALLY_TESTED` | `{"version": "installed"}` |
| `quantstats` | `FUNCTIONALLY_TESTED` | `{"sample_sharpe_500h": 0.1641}` |
| `backtesting` | `FUNCTIONALLY_TESTED` | `{"version": "0.6.6"}` |

## Additional Recovered Libraries (Refreshed Benchmark)

| Library | Status | Measured Output |
| --- | --- | --- |
| `orjson` | `FUNCTIONALLY_TESTED` | `{"bytes": 8823, "roundtrip_ok": true, "ms": 10.76}` |
| `deap` | `FUNCTIONALLY_TESTED` | `{"genome_len": 4, "ms": 203.15}` |
| `ccxt` | `FUNCTIONALLY_TESTED` | `{"exchange_id": "binanceusdm", "has_fetch_order_book": true, "has_fetch_trades": true, "ms": 610.76}` |
| `mapie` | `IMPORT_AND_API_VERIFIED` | `{"version": "1.6.0", "ms": 1866.24}` |
| `pybit` | `IMPORT_AND_API_VERIFIED` | `{"version": "installed", "ms": 2.06}` |
| `python-okx` | `IMPORT_AND_API_VERIFIED` | `{"version": "0.4.5", "ms": 1.63}` |
| `binance-connector` | `IMPORT_AND_API_VERIFIED` | `{"version": "installed", "ms": 2.02}` |
