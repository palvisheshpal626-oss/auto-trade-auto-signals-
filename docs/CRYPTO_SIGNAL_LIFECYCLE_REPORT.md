# Crypto Signal Lifecycle Report

**Generated UTC:** `2026-12-22T20:35:00Z`  
**Evidence Snapshot:** `cf_final_evidence.json` (`cf_signals = 59`, `cf_signal_transitions = 183`, `mm_unified_signals = 197`), browser Tab 3 & Tab 4 verification (`0` console errors, `0` HTTP `>= 400`).  
**Module:** `backend/app/crypto_futures/signal_store.py` (`FuturesSignalStore`, `compute_transparent_rank`)

## 1. Signal Schema & Lifecycle State Machine

Every generated signal persists in SQLite (`cf_signals` + append-only `cf_signal_transitions`) with a unique `dedup_key` constraint (preventing duplicate signals on the same contract/strategy/timeframe/closed bar) and mirrors non-destructively into existing `mm_unified_signals` (`CRYPTO_FUTURES_SHADOW_ONLY`).

**Enforced `ALLOWED_SIGNAL_TRANSITIONS`:**
- `DETECTED` → `ANALYSING` | `CANCELLED`
- `ANALYSING` → `WAITING_FOR_CONFIRMATION` | `VALIDATED` | `REJECTED` | `INVALIDATED` | `EXPIRED`
- `WAITING_FOR_CONFIRMATION` → `VALIDATED` | `REJECTED` | `EXPIRED` | `INVALIDATED` | `CANCELLED`
- `VALIDATED` → `ACTIVE` | `REJECTED` | `EXPIRED` | `INVALIDATED` | `CANCELLED`
- `ACTIVE` → `TP1_HIT` | `TP2_HIT` | `SL_HIT` | `EXPIRED` | `INVALIDATED` | `CANCELLED`
- `TP1_HIT` → `TP2_HIT` | `SL_HIT` | `EXPIRED` | `CANCELLED`
- Terminal states: `TP2_HIT`, `SL_HIT`, `EXPIRED`, `CANCELLED`, `INVALIDATED`, `REJECTED` (zero outgoing transitions).

Unit test `test_signal_lifecycle_transitions_dedup_and_sl_tie_rule` verified deduplication, illegal-transition rejection, and conservative intrabar fill ordering (**SL wins on same-bar TP+SL tie**).

## 2. Transparent 0–100 Ranking Formula (13 Documented Components)

No black-box AI confidence score is used. `compute_transparent_rank()` sums 13 explicit components (`total = 100.0` max):

| Component | Max Pts | Basis |
|---|---|---|
| `data_quality` | `10.0` | `meta.data_quality_score` |
| `liquidity` | `10.0` | `meta.liquidity_score / 100` |
| `spread` | `8.0` | Linear decay from `0 bps` to `20 bps` |
| `volatility` | `6.0` | `NATR14` sweet spot `0.35%–2.2%` |
| `trend_alignment` | `8.0` | Signal direction matches closed-bar trend |
| `mtf_confluence` | `10.0` | Aligned TF ratio × directional agreement |
| `pattern_confirmation` | `7.0` | Confirmed patterns (`min(1, n/4)`) |
| `derivatives_confirmation` | `10.0` | Direction-aligned `derivatives_score` |
| `strategy_validation` | `10.0` | `VALIDATED_OOS=1.0`, `FRAGILE_STRESS=0.45`, `INSUFFICIENT_SAMPLE=0.25`, `NOT_TESTED=0.2`, `NEGATIVE_EXPECTANCY=0.0` |
| `expected_net_value` | `8.0` | Strictly `0.0` when `expected_net_value_r` is `None` (unvalidated) |
| `cost_efficiency` | `5.0` | Linear decay `0 bps` → `40 bps` |
| `risk_reward` | `4.0` | `(rr_tp1 - 0.8) / 1.7` clamped `[0, 1]` |
| `regime_fit` | `4.0` | Full `4.0` only if strategy in `regime.eligible_strategy_families` |

**Calibration Honesty:** `calibration_status = "UNAVAILABLE"` and `calibrated_probability = None` while `resolved_trades < 30`.

## 3. Live Persisted Signal Inventory (`59` Total, `183` Transitions)

- **Directions:** `LONG = 4`, `SHORT = 0`, `WAIT = 55`
- **Lifecycle States:** `WAITING_FOR_CONFIRMATION = 55`, `ACTIVE = 3`, `TP2_HIT = 1`, `EXPIRED = 0`, `REJECTED = 0`
- **Outcomes:** `UNRESOLVED = 58`, `WIN_TP2 = 1`
- **Performance (Unresolved Excluded):** `resolved_trades = 1`, `wins = 1`, `losses = 0`, `win_rate_pct = 100.0%` (`n=1` — **statistically meaningless**), `profit_factor = 99.0` (division-by-zero sentinel with `0` losses), `expectancy_net_r = +2.3421R`, `max_drawdown_r = 0.0R`, `estimated_costs_bps_sum = 49.0 bps`.

**All 4 Actionable `LONG` Signals (All `SHADOW_ONLY`, `execution_eligible = false`, `calibration_status = UNAVAILABLE`):**

| Signal ID | Symbol / TF | Strategy | Entry / SL / TP1 / TP2 | R:R | Rank | Est. Cost (fee/slip/fund) | State / Outcome | Net R |
|---|---|---|---|---|---|---|---|---|
| `cfs-7ea5bb60ab` | `ZECUSDT M15` | `CF_VOL_EXPANSION` | `658.1 / 643.89 / 683.68 / 700.73` | `1.8` | `68.75` | `12.5 bps` (`10/2/0.5`) | `TP2_HIT` / `WIN_TP2` | **`+2.3421R`** |
| `cfs-7255c0d721` | `ZECUSDT M15` | `CF_VOL_EXPANSION` | `700.99 / 682.55 / 734.17 / 756.30` | `1.8` | `68.68` | `12.5 bps` (`10/2/0.5`) | `ACTIVE` / `UNRESOLVED` | `null` |
| `cfs-71b3938d8e` | `DOGEUSDT M15` | `CF_MOMENTUM` | `0.04839 / 0.04795 / 0.04901 / 0.04946` | `1.4` | `67.76` | `10.701 bps` (`10/2/-1.299`) | `ACTIVE` / `UNRESOLVED` | `null` |
| `cfs-9dc3f49ec4` | `DOGEUSDT M15` | `CF_MOMENTUM` | `0.04838 / 0.04794 / 0.048998 / 0.04944` | `1.4` | `66.54` | `10.721 bps` (`10/2/-1.279`) | `ACTIVE` / `UNRESOLVED` | `null` |

**Verified Transition Audit for `cfs-7ea5bb60ab` (`ZECUSDT M15 LONG`):**
1. `None → DETECTED` (`2026-12-22T20:11:24.973486Z`) — closed M15 bar `2026-12-22T19:45:00Z`
2. `DETECTED → ANALYSING` (`20:11:24.974895Z`) — `Regime=BREAKOUT, MTF=MIXED, deriv=BULLISH`
3. `ANALYSING → VALIDATED` (`20:11:24.974908Z`) — `SHADOW_ONLY`
4. `VALIDATED → ACTIVE` (`20:11:24.974913Z`) — causal forward tracking (zero orders)
5. `ACTIVE → TP1_HIT` (`20:18:34.221377Z`) — closed bar `2026-12-22T20:00:00Z`
6. `TP1_HIT → TP2_HIT` (`20:18:34.221398Z`) — closed bar `2026-12-22T20:00:00Z` (`gross=2.4R`, `cost=0.0579R`, `net=+2.3421R`)

## 4. Minor UI Observation

- Tab 3 (`Signal Center & Lifecycle`) displays `Calibration: UNAVAILABLE (<30 live resolved forward trades)` and the full 13-component breakdown + transitions.
- Tab 4 (`Performance Analytics`) displays the unresolved-exclusion disclaimer, though it does not repeat a separate `calibration_status: UNAVAILABLE` banner (recommended minor UI polish).
- `holding_minutes = 0.0` for `cfs-7ea5bb60ab` because both TP1 and TP2 resolved on the immediately following 15m closed bar (`20:00:00Z` vs `19:45:00Z` signal bar — timestamp difference measured bar-open to bar-open / close evaluation).

## 5. Final Verdict

- **IMPLEMENTED:** Full 12-state signal machine, SQLite persistence + dedup, 13-component transparent ranking, VIP0 fee/slippage/funding cost model, causal outcome tracker, `UNAVAILABLE` calibration guard, and `mm_unified_signals` mirror.
- **VERIFIED:** `59` signals, `183` transitions, 1 genuine causal forward resolution (`ZECUSDT cfs-7ea5bb60ab`, `+2.3421R` net), `test_signal_lifecycle_transitions_dedup_and_sl_tie_rule` passed (`22 passed`), Tab 3 & Tab 4 verified in browser with 0 errors.
- **PARTIALLY VERIFIED:** Statistical performance metrics (`resolved_trades = 1` vs `>= 30` minimum); `SHORT`, `EXPIRED`, `SL_HIT`, `INVALIDATED`, and `REJECTED` runtime counts are currently `0` in live shadow history (unit-tested only).
- **FAILED:** None in lifecycle state integrity.
- **NOT TESTED:** Live forward performance over `>= 30` resolved trades across multiple market regimes.
- **NOT READY FOR LIVE:** `n=1` forward win is anecdotal, not statistical evidence.
