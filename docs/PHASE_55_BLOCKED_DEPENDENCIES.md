# Phase 55 — Blocked Dependencies

**Generated UTC:** `2026-12-26T05:13:11.747406+00:00`  
**SQLite `PRAGMA quick_check`:** `ok`  
**Python Runtime:** `3.13.17`  
**Safety Lock:** `shadow_mode=True`, `live_trading_enabled=False`, `real_trading_authorized=False`, `execution_allowed=False`  
**Acceptance Status:** `MANUAL_SIGNAL_NOT_READY` (`passed=9`, `failed=12`)

Blocked entries retain explicit technical, licensing, resource, or external-service reasons rather than downgrading production Python `3.13.17`.

| ID | Name | Status | Reason |
| --- | --- | --- | --- |
| `dep-ccxt` | CCXT | `BLOCKED_COMPATIBILITY` | Not installed in Python 3.13 production venv; requires isolated env or wheel verification. |
| `dep-catboost` | CatBoost | `BLOCKED_COMPATIBILITY` | Not installed in Python 3.13 production venv; requires isolated env or wheel verification. |
| `dep-mapie` | MAPIE | `BLOCKED_COMPATIBILITY` | Not installed in Python 3.13 production venv; requires isolated env or wheel verification. |
| `dep-lifelines` | lifelines | `BLOCKED_COMPATIBILITY` | Not installed in Python 3.13 production venv; requires isolated env or wheel verification. |
| `dep-pyportfolioopt` | PyPortfolioOpt | `BLOCKED_COMPATIBILITY` | Not installed in Python 3.13 production venv; requires isolated env or wheel verification. |
| `dep-riskfolio` | Riskfolio-Lib | `BLOCKED_COMPATIBILITY` | Not installed in Python 3.13 production venv; requires isolated env or wheel verification. |
| `dep-qlib` | Microsoft Qlib | `BLOCKED_COMPATIBILITY` | Requires isolated Python <=3.11 research env; production stays Python 3.13. |
| `dep-rdagent` | Microsoft RD-Agent | `BLOCKED_EXTERNAL_SERVICE` | Requires external LLM API credentials and isolated research runtime. |
| `dep-fincept` | Fincept Terminal | `BLOCKED_LICENSE` | Standalone terminal repository with license review required; do not overwrite existing app. |
| `dep-nautilus` | NautilusTrader | `BLOCKED_COMPATIBILITY` | Compiled Rust/Cython wheels; requires isolated compatible Python env. |
| `dep-hftbacktest` | HftBacktest | `BLOCKED_RESOURCE_LIMIT` | Historical L2 order-book archives unavailable (HISTORICAL_DEPTH_UNAVAILABLE). |
| `dep-tsfresh` | tsfresh | `BLOCKED_COMPATIBILITY` | Not installed in Python 3.13 production venv; requires isolated env or wheel verification. |
| `dep-deap` | DEAP | `BLOCKED_COMPATIBILITY` | Not installed in Python 3.13 production venv; requires isolated env or wheel verification. |
| `dep-pysr` | PySR | `BLOCKED_RESOURCE_LIMIT` | Requires Julia runtime installation; skipped to preserve disk & stability. |
| `dep-chronos` | Chronos | `BLOCKED_RESOURCE_LIMIT` | CPU-only host (cuda_available=False); large pretrained weights deferred. |
| `dep-timesfm` | TimesFM | `BLOCKED_RESOURCE_LIMIT` | CPU-only host (cuda_available=False); large pretrained weights deferred. |
