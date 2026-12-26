# Runtime Reliability Acceptance

- **Status:** **`PARTIAL_PASS`** (active runtime healthy; long-duration checkpoints pending real elapsed time).
- `AITradingTerminal_ShadowSupervisor` = `Running` (`PID=15712` / `17108` / `17144`), `heartbeat_id=20` (`cycle=21`, `12:42:35.846Z`).
- `49` WS snapshots: `sum_raw = 251,675`, `sum_parsed = 245,534`, `sum_persisted = 245,534` (`0` dropped, `0` duplicate, `0` gaps), `207` Zstd Parquet files (`3.72 MB`).
- SQLite `PRAGMA quick_check = ok` (`177.66 MB`); `39` regression suites (`197 passed`).
- Resource constraint found: **0 MB Windows pagefile** (`2.24 GB` free commit headroom).
