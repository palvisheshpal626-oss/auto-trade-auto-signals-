# Advanced Strategy Research Results

Chronological 60/40 Train/Holdout split with `24`-bar purge embargo on real DuckDB `cf_candles` (`62` configs across `BTCUSDT`, `ETHUSDT`, `SOLUSDT`, `BNBUSDT`, `XRPUSDT` × `H1`, `H4`, `D1`).

## Top 10 OOS Candidates Ranked by Net Return @ `20 bps` (`2×` Cost)

| Symbol | TF | Strategy | Trades | WR | Mean (bps) | Cum Net `10 bps` | Cum Net `20 bps` | PF (`20 bps`) | Max DD (`20 bps`) | Cum Net `30 bps` | Classification |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `ETHUSDT` | `H1` | `DONCHIAN_BREAKOUT_20` | `170` | `37.65%` | `+37.69` | `+101.99%` | **`+70.50%`** | `1.434` | `26.78%` | `+43.90%` | `RESEARCH_ONLY` |
| `XRPUSDT` | `H4` | `TREND_SHORT_ONLY` | `24` | `45.83%` | `+243.10` | `+73.89%` | **`+69.85%`** | **`3.152`** | `9.86%` | `+65.90%` | `RESEARCH_ONLY` |
| `BTCUSDT` | `H4` | `TREND_SHORT_ONLY` | `23` | `39.13%` | `+222.97` | `+57.00%` | **`+53.48%`** | **`2.222`** | `19.43%` | `+50.05%` | `RESEARCH_ONLY` |
| `BTCUSDT` | `H4` | `SMA_TREND_LS` | `45` | `42.22%` | `+116.31` | `+57.19%` | **`+50.32%`** | **`1.662`** | `29.00%` | `+43.75%` | **`HISTORICALLY_PROMISING`** |
| `XRPUSDT` | `H1` | `DONCHIAN_BREAKOUT_20` | `190` | `35.79%` | `+28.20` | `+75.81%` | `+45.44%` | `1.294` | `16.71%` | `+20.29%` | `RESEARCH_ONLY` |
| `SOLUSDT` | `H1` | `SMA_TREND_LS` | `127` | `40.16%` | `+37.04` | `+62.63%` | `+43.28%` | `1.343` | `29.39%` | `+26.21%` | `RESEARCH_ONLY` |
| `BNBUSDT` | `D1` | `DONCHIAN_BREAKOUT_20` | `13` | `46.15%` | `+375.90` | `+44.06%` | `+42.24%` | `1.963` | `31.15%` | `+40.43%` | `RESEARCH_ONLY` |
| `SOLUSDT` | `H4` | `TREND_SHORT_ONLY` | `21` | `28.57%` | `+218.94` | `+42.25%` | `+39.33%` | `1.802` | `32.75%` | `+36.46%` | `RESEARCH_ONLY` |
| `XRPUSDT` | `H1` | `TREND_SHORT_ONLY` | `71` | `43.66%` | `+54.04` | `+48.27%` | **`+38.15%`** | **`1.570`** | `21.71%` | `+28.71%` | **`HISTORICALLY_PROMISING`** |
| `SOLUSDT` | `H1` | `TREND_SHORT_ONLY` | `64` | `40.62%` | `+55.60` | `+43.66%` | **`+34.79%`** | **`1.553`** | `29.15%` | `+26.46%` | **`HISTORICALLY_PROMISING`** |

Summary: **`30/62`** survive `20 bps`; **`3/62`** meet `HISTORICALLY_PROMISING`. None reaches the `60–70%` economic win-rate target or `<=10%` unscaled max DD gate.
