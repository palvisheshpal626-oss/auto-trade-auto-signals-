# Phase 06 — Causal HMM & Markov Models
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `is_win_probability = false` | `execution_allowed = false`
> **Engine Version:** `cf-causal-regime-v6.0.0` | **Generated:** `2026-12-25T04:23:04.601374+00:00` | **Final Verdict:** `NOT_READY_FOR_LIVE`


- Uses `hmmlearn.hmm.GaussianHMM(n_components=3, covariance_type='diag')` fit ONLY on the causal prefix `features[:fit_end]`.
- Computes strictly **forward-filtered posteriors** `P(s_t | x_{1..t})` via custom log-space forward recursion — **never** `predict_proba` smoothing or Viterbi decoding.
- States ordered deterministically by volatility mean: `LOW_VOL_STATE`, `MID_VOL_STATE`, `HIGH_VOL_STATE`.
- **Prefix-invariance test:** `hmm_prefix_invariant = True` (extreme 5x future shock after decision index caused zero change in posterior).
- BTCUSDT H1 sample: status `OK`, mode `CAUSAL_FORWARD_FILTERED_ONLY`, fit_end `120`, dominant `MID_VOL_STATE`, posterior `{'LOW_VOL_STATE': 0.0, 'MID_VOL_STATE': 1.0, 'HIGH_VOL_STATE': 0.0}`.
