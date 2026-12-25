# Autonomous Trading Pipeline Audit Report

**Date:** 2026-12-20  
**Project:** `E:\AI tool for tr`

---

## 1. End-to-End Pipeline Flow

```mermaid
flowchart LR
    MD["M01 Market Data (MT5)"] --> SC["M02 Scanner (350/batch, 13,087 univ.)"]
    SC --> INTEL["M03-M11 TA/SMC/OF/News/AI"]
    INTEL --> STRAT["M12-M14 Strategies (241)"]
    STRAT --> HNT["Opportunity Hunter (Strict Gate)"]
    HNT --> CAL["MetaLabeling Calibration + EV"]
    CAL --> M18["M18 Risk Firewall (25 Rules)"]
    M18 --> M19["M19 MT5 DEMO Execution"]
    M19 --> MT5["MetaQuotes-Demo (5060453829)"]
    MT5 --> SYNC["MT5AccountSync (5s)"]
    SYNC --> DB[("SQLite WAL")]
```

---

## 2. Live Pipeline Funnel Counts (Executed 2026-12-20)

| Stage | Persisted DB Table | Count | Notes |
|---|---|---|---|
| Discovered Broker Symbols | M02 / MT5 | `13,087` | Active Sunday scan cursor `8,762/13,087`; `0` tradable (market closed) |
| FundManager Signals | `fund_manager_signals` | `1,276` | Historical DB rows |
| FundManager Decisions | `fund_manager_decisions` | `1,800` | Historical DB rows |
| Hunter Gate Evaluations | `hunter_candidate_evaluations` | `4,319` | `0` passed, `3,512` `ABSTAIN` (`null` calibrated prob), `807` `REJECT` |
| Strategy Validation Gate | `strategy_validation_gate` | `240` | All `240` `INSUFFICIENT DATA` (`demo_eligible: false`) |
| M18 Approvals | `m18_approvals` | `52` | All pre-Cycle-13 |
| M18 Rejections | `m18_rejections` | `166` | Top rule: `R17` (`24`), `R01` (`14`), `R05` (`13`) |
| M19 Orders | `m19_orders` | `28` | `20 FILLED`, `8 CANCELLED`, `0` in Cycle 13 |
| M19 Positions | `m19_positions` | `13` | `13 CLOSED`, `0 OPEN` (`1` synthetic ticket `50001` not in MT5) |
| MT5 Synced Deals | `mt5_synced_deals` | `27` | `1` deposit (`$100,000.00`) + `26` trading deals across `12` unique positions |

---

## 3. Why Zero Cycle-13 Trades Have Executed

- `executed` (`hunter_candidate_evaluations`): Out of `4,319` evaluations, `3,437` failed because `Probability is UNCALIBRATED (calibrated_probability=null)`, `2,890` failed `Regime mismatch: UNCERTAIN`, and `297` failed `Calibrated probability 31.25% < 80.0% required` (plus negative EV rejections).
- `executed` (`opportunity_hunter_config`): Current configured threshold in SQLite is `0.70` (`70%`), lowered previously from `0.80` (`auto_execute_demo: true`, `live_execution_enabled: false`).
- `executed` (`forward_test_counters`): Frozen `VOL_EXPANSION_BREAKOUT:XAUUSD:H1` worker is running (`sha256_match: true`, `WAITING_FOR_MARKET`), blocked on Sunday market closure (`tick_age_seconds: 125074.3 > 5.0s`).
