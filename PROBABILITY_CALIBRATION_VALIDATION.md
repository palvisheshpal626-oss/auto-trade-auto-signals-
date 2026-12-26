# Probability Calibration Validation Report

**Project:** `E:\AI tool for tr`
**Branch:** `fix/cf-signal-clarity-and-performance` | **Baseline:** `d612fff`
**Protocol:** Strict 3-way **purged chronological split** (`ETHUSDT H1`, `24h` net return at `20 bps` RT, `12` causal features, `embargo=24` bars between every partition): `train_n=7,403` / `calib_n=3,690` / `eval_n=3,714`.

## 1. Out-of-Sample Evaluation Results (`eval_n=3,714`)

| Target | Train Base Rate | Eval Base Rate | ROC-AUC | Baseline Brier | Method | Brier | BSS vs Train Base | Log Loss | ECE (10-bin) | Status |
| :--- | ---: | ---: | ---: | ---: | :--- | ---: | ---: | ---: | ---: | :--- |
| `y_long` | `0.4774` | `0.4505` | `0.5074` | `0.24827` | `RAW_LOGREG_12FEAT` | `0.25024` | **`-0.00793`** | `0.69376` | `0.04609` | `UNAVAILABLE` |
| `y_long` | `0.4774` | `0.4505` | `0.5074` | `0.24827` | `PLATT_SCALED` | `0.25073` | **`-0.00991`** | `0.69504` | `0.04656` | `UNAVAILABLE` |
| `y_long` | `0.4774` | `0.4505` | `0.5074` | `0.24827` | `ISOTONIC` | `0.25613` | **`-0.03167`** | `0.79361` | `0.04541` | `UNAVAILABLE` |
| `y_short` | `0.4544` | `0.4532` | `0.5283` | `0.24781` | `RAW_LOGREG_12FEAT` | `0.24977` | **`-0.00793`** | `0.69277` | `0.03935` | `UNAVAILABLE` |
| `y_short` | `0.4544` | `0.4532` | `0.5283` | `0.24781` | `PLATT_SCALED` | `0.25253` | **`-0.01904`** | `0.69911` | `0.06631` | `UNAVAILABLE` |
| `y_short` | `0.4544` | `0.4532` | `0.5283` | `0.24781` | `ISOTONIC` | `0.25835` | **`-0.04254`** | `0.81861` | `0.06564` | `UNAVAILABLE` |

## 2. Key Finding & Gate Decision

- Moving from a 2-way split to a strict **3-way purged Train / Calibration-Fit / Untouched Evaluation split** caused `ROC-AUC` to drop from earlier `0.5659` (`LONG`) / `0.5767` (`SHORT`) to **`0.5074`** / **`0.5283`**, with **negative Brier Skill Score on every method (`-0.00793` to `-0.04254`)**.
- **Decision:** **`CALIBRATED_PROBABILITY_UNAVAILABLE`**. Raw model scores are **never** displayed as verified economic win probabilities.
