# Prospective Economic Performance Report

**Project:** `E:\AI tool for tr`
**Branch:** `fix/cf-signal-clarity-and-performance` | **Baseline:** `d612fff`
**Snapshot Time:** `2026-12-26T15:06:47Z` (UTC)

## 1. Live Runtime & Heartbeat Continuity

- **Scheduled Task:** `AITradingTerminal_ShadowSupervisor` (`State: Running`, no duplicate created).
- **Restart Gap Recorded:** `2026-12-26T13:53:42Z` (`cycle=35`, `hb=32`) → `2026-12-26T14:56:40Z` (`cycle=36`, `hb=33`) = ~`62m 58s`. Zero fabricated fills during downtime.
- **Latest Completed Cycles:** `cycle=36` (`hb=33`, `new_preds=4`), `cycle=37` (`hb=34`, `new_preds=4`), `cycle=38` (`hb=35`, `new_preds=0`).
- **WebSocket (`shadow_ws.log`):** `357,161 / 357,161` persisted (**100%**), `trade_events=31,764`, `reconnect_count=9` (`1011 keepalive ping timeout` auto-retried in `2 s`), `max_gap_sec=13.522 s`.

## 2. Preserved Campaigns & `virt-100usdt` Position State

- Frozen campaigns preserved: `C01–C06` (`6` rows in `shadow_challenger_campaigns`).
- Historical `p43_settlement_ledger` preserved (`190` rows: `70` executable, `120` `NOT_TRIGGERED` separated by regression guard).
- Active paper position (`lvb-C01-ETHUSDT-H1-1798261200000`): **`POSITION_OPEN`** @ `1558.97`, SL `1528.8784`, TP `1622.4832`, `planned_net_rr=1.9574`.
- `virt-100usdt` account (`2026-12-26T14:58:04Z`): `equity=100.505316`, `floating_pnl=+0.505316`, `fees_paid=0.024164`, `reserved_risk=0.999753 <= 1.00`, `open=1`, `pending=9`, `closed=0`, `broker_pnl_delta=0.0`.

## 3. Prospective Sample Checkpoints

| Checkpoint | Finalized Independent Trades Required | Current Count | Status |
| :--- | ---: | ---: | :--- |
| Early Diagnostic | `30` | `0` closed live virtual | `PENDING_REAL_ELAPSED_TIME` |
| Intermediate | `60 / 100 / 250 / 500` | `0` closed live virtual | `PENDING_REAL_ELAPSED_TIME` |

*No artificial trades forced and zero elapsed time fabricated.*
