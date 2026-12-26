# Market Regime Calibration Report

- Causal regime shift check (`research_envs/fincept` Python `3.11.17`, `ruptures v1.1.10`, `119` DuckDB `ETHUSDT H1` bars): `changepoints = []`, `recent_transition_detected = false`.
- Base-rate shift observed across chronological partitions: `train_base_rate = 0.4787` → `eval_base_rate = 0.4502` (`-2.85%` drift).
- Status: **`INSUFFICIENT_CALIBRATION_DATA`** for per-regime subgroup probabilities.
