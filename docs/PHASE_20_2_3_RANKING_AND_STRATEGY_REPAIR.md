# Phase 20.2.3 — Universal HistGB Percentile Curve & Orientation Audit
- `Spearman(prob, binary_label)` = **`+0.0469` (`p = 0.01653`)** — **correctly positively oriented!**
- Prior negative `rho` came from comparing `prob` against continuous `net_r` (`-0.0327`, `p = 0.0945`).

| Top % | n | WR% | Expectancy R | PF |
|---|---:|---:|---:|---:|
| `Top 1%` | `26` | **`38.46%`** | **`+0.2307R`** | **`1.345`** |
| `Top 5%` | `131` | `30.53%` | `-0.0403R` | `0.948` |
| `Top 10%` | `261` | `35.25%` | **`+0.1418R`** | **`1.204`** |
| `Top 20%` | `522` | `34.87%` | **`+0.1036R`** | **`1.145`** |
| `Top 50%` | `1,306` | `35.38%` | **`+0.0819R`** | **`1.114`** |
| `100%` | `2,611` | `31.71%` | `-0.0404R` | `0.946` |
