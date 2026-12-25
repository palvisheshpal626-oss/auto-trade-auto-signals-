# MT5 Complete Account History Reconciliation Report

**Date:** 2026-12-20  
**Account:** `5060453829` (`MetaQuotes-Demo`, `DEMO`, `USD`, leverage `1:100`)  
**Verification Method:** Live read-only `MetaTrader5` IPC query compared directly against SQLite `trading_system.db` and FastAPI `/api/v1/execution/account-sync/snapshot` & `/api/v1/execution/phases/cycle-13`.

---

## 1. Broker-to-Database Exact Reconciliation

| Metric | Live MT5 Broker | SQLite `mt5_synced_*` | Match |
|---|---|---|---|
| Balance | `$96,033.43` | `$96,033.43` (`$100,000.00 - $3,966.57`) | EXACT |
| Equity | `$96,033.43` | `$96,033.43` | EXACT |
| Open Positions | `0` | `0` | EXACT |
| Pending Orders | `0` | `0` | EXACT |
| Historical Deals | `27` | `27` (Missing: `[]`, Extra: `[]`) | EXACT |
| Historical Orders | `26` | `26` | EXACT |
| Balance Operations | `1` (`deal=59424511571`, `+$100,000.00`) | `1` (`+$100,000.00`) | EXACT |
| Trading Deals Net P&L | `-$3,966.57` | `-$3,966.57` | EXACT |

---

## 2. All 12 Unique Broker Positions (`mt5_synced_deals`)

| Position ID | Symbol | Deals | Entry/Exit Flags | Broker Net P&L (USD) |
|---|---|---|---|---|
| `59842647802` | `EURUSD` | 2 | `[0, 1]` | `+$3.56` |
| `59848330104` | `EURUSD` | 2 | `[0, 1]` | `+$0.05` |
| `59848332166` | `EURUSD` | 2 | `[0, 1]` | `+$0.05` |
| `59848347254` | `GBPUSD` | 3 (partial close) | `[0, 1, 1]` | `-$17.50` |
| `59848349625` | `GBPUSD` | 2 | `[0, 1]` | `-$24.95` |
| `59861740623` | `EURUSD` | 3 (partial close) | `[0, 1, 1]` | `-$9.84` |
| `59863107670` | `EURCAD` | 2 | `[0, 1]` | `-$646.05` |
| `59863380526` | `NZDJPY` | 2 | `[0, 1]` | `-$6.15` |
| `59863610262` | `GBPCHF` | 2 | `[0, 1]` | `-$1,009.25` |
| `59864190175` | `GBPCHF` | 2 | `[0, 1]` | `-$1,246.00` |
| `59864412470` | `AUDUSD` | 2 | `[0, 1]` | `-$1,022.58` |
| `59864429186` | `CADSEK` | 2 | `[0, 1]` | `+$12.09` |
| **Total** | — | **26 trading deals** | — | **`-$3,966.57`** |

---

## 3. Discrepancy Root Cause: M19 `m19_trades` vs. MT5 Broker Truth

- **`PRE_CYCLE_13_ARCHIVE` reported `-$2,716.29` across `16` `m19_trades` rows vs. MT5 broker `-$3,966.57` (difference: `-$1,250.28`).**
- **Exact causes found:**
  1. `m19_trades` contains **2 non-broker rows** referencing synthetic ticket `pos=50001` (`mtrd_679f6e8778`, `mtrd_4c09da3319`). Neither was deleted; `trade-ledger` flags `unreconciled_count: 1`.
  2. M19 internal trade records stored estimated close-price P&L rather than actual broker deal `profit + commission + swap + fee` (missing `-$1,128.63` on `GBPCHF`, `-$78.66` on `AUDUSD`, `-$26.92` on `EURCAD`, and `-$17.50` on `GBPUSD`).
  3. **Fix applied:** `phase_manager.py` (`get_phase_dashboard()`) and `intelligence.py` (`_answer_signal_pipeline()`) now surface `broker_reconciled_summary` directly from `mt5_synced_deals` (`-$3,966.57`, `27` deals, `12` unique positions, `$100,000.00` deposit) alongside the preserved M19 archive without altering historical rows.
- **`CYCLE_13_FRESH_DEMO` (`>= 2026-12-19T11:22:37.139520+00:00`):** `0` orders, `0` deals, `0` closed trades, `0` open positions, `$0.00` realized P&L.
