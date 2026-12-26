# Phase 49 — Stacking Research

**Generated (UTC):** `2026-12-26T04:26:36.055096+00:00`

Strict chronological `TimeSeriesSplit(n_splits=3)` OOF stacking meta-model (`LogisticRegression`):

| Side | Ensemble | AUC | BSS | WR (1x) | Net 1.0x | Net 2.0x | Loss Rec | Win Ret |
|---|---|---|---|---|---|---|---|---|
| `LONG` | `equal_weight` | 0.5189 | -0.00511 | 0.5157 | -8.68 bps | -18.68 bps | 0.818 | 0.221 |
| `LONG` | `perf_weighted` | 0.5244 | -0.00251 | 0.5172 | -4.99 bps | -14.99 bps | 0.819 | 0.222 |
| `LONG` | `oof_stacking` | 0.5315 | -0.0022 | 0.5083 | -17.63 bps | -27.63 bps | 0.814 | 0.217 |
| `SHORT` | `equal_weight` | 0.5346 | -0.00173 | 0.5154 | -2.68 bps | -12.68 bps | 0.812 | 0.212 |
| `SHORT` | `perf_weighted` | 0.5379 | 0.00013 | 0.5174 | -5.77 bps | -15.77 bps | 0.813 | 0.214 |
| `SHORT` | `oof_stacking` | 0.5393 | -0.00585 | 0.5179 | -5.19 bps | -15.19 bps | 0.813 | 0.214 |

## Safety Lock
- `shadow_mode`: `true`
- `live_trading_enabled`: `false`
- `real_trading_authorized`: `false`
- `auto_promotion_applied`: `false`
- `adapter_capability`: `DATA_ONLY`
- `min_reward_risk`: `1.80`
- `execution_allowed`: `false`
