# PHASE 05 — PATTERN SMC MTF INTEGRATION

- Versioned `cf-orderflow-v5.0.0` snapshot integrates cleanly with Phase 02 (`cf-causal-patterns-v2.0.0`), Phase 03 (`cf-causal-smc-v3.0.0`), and Phase 04 (`cf-causal-mtf-v4.0.0`) without duplicating indicator/swing math.
- All outputs enforce `is_win_probability = False` and `execution_allowed = False`.
