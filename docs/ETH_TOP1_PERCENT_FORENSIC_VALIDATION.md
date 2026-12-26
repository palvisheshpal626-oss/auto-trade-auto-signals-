# ETHUSDT H1 LightGBM Top-1% & Top-5% Forensic Validation

**Generated UTC:** `2026-12-26T06:27:48.097419+00:00`  
**Worker PID:** `15056` (`shadow_live_worker_v1`)  
**Latest Heartbeat:** `[3, 'shadow_live_worker_v1', 15056, 3, 'ALIVE_READ_ONLY', '2026-12-26T06:27:53.241475+00:00']`  
**Safety Lock:** `shadow_mode=True`, `live_trading_enabled=False`, `real_trading_authorized=False`, `auto_promotion_applied=False`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`  
**Manual Signal Status:** **`MANUAL_SIGNAL_NOT_READY`** | Signal: **`WAIT`**

## Top-1% (`n=45`) Reconstruction
- **OOS Total N:** `4495` (`q99_threshold_oos = 0.800434`)
- **Mean Net (10 bps):** **`+415.3 bps`**
- **Median Net (10 bps):** **`+449.24 bps`**
- **10%-Trimmed Mean:** **`+423.71 bps`**
- **Min / Max / Std:** `-584.69 / 1188.14 / 388.26 bps`
- **Win Rate:** **`86.67%`**
- **Top 5 Trades Profit Share:** `27.83%`
- **CRITICAL CLUSTERING FINDING:** Those `45` hourly predictions span only **`12` unique calendar days** and **`9` unique calendar weeks**! Do **not** treat them as 45 independent trades.

## Why Top-5% Has `236` Instead of `225`
- Exact `5%` of `4,495` = `224.8`.
- Exact quantile ties at `q95` (`0.648513`): **`12` tied rows**!
- Explanation: Discrete shallow decision-tree leaf probabilities produce exact ties at the 95th percentile cutoff; using >= includes all tied observations at q95, yielding 236 instead of 225.

## Frozen DEV-Derived Thresholds (No OOS Peeking)
```json
{
  "top1_q99": 0.790544,
  "top5_q95": 0.599736,
  "top10_q90": 0.570502,
  "top20_q80": 0.542798,
  "top30_q70": 0.526942
}
```
