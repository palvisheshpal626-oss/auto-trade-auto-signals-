# Historical Economic Outcome Reconciliation

Source: SQLite `p43_settlement_ledger` (`n=190`, read-only audit).

## Outcome Breakdown

| Economic Outcome | Count |
|---|---:|
| `NOT_TRIGGERED` | `120` |
| `LOSS` | `35` |
| `WIN` | `32` |
| `BREAK_EVEN` | `3` |
| **Total** | **`190`** |

## Net R-Multiple & Profit Factor (`net_r_1x`)

| Slice | `n` | Positive `net_r_1x` | Win Rate | Sum Net R | Mean Net R | Profit Factor |
|---|---:|---:|---:|---:|---:|---:|
| All rows | `190` | `76` | `40.00%` | `-29.5269` | `-0.1554` | `0.7079` |
| `LONG` | `123` | `48` | `39.02%` | `-20.4296` | `-0.1661` | `0.6714` |
| `SHORT` | `67` | `28` | `41.79%` | `-9.0973` | `-0.1358` | `0.7663` |

No historical losses deleted. Forecast accuracy remains strictly separated from executable economic outcomes.
