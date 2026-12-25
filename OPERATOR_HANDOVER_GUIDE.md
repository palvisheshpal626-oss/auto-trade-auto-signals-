# Operator Handover Guide — AI Autonomous Trading Terminal

**Audit ID:** `cert-p40-dc51cacfb732` | **Commit:** `2ceb5e0` | **Level:** **`LEVEL 2: SHADOW_RESEARCH_SIGNALS`**
**Safety Lock:** `shadow_mode=true` | `live_trading_enabled=false` | `real_trading_authorized=false` | `adapter_capability=DATA_ONLY`

## Quick Start
1. Ensure MetaTrader 5 is open locally (read-only) if inspecting MT5 history.
2. Backend runs on `http://127.0.0.1:8000` (health endpoints under `/api/v1/capital/*`).
3. To ask MOTI a grounded question: `POST /api/v1/capital/moti/ask` with `{"text": "What is happening in crypto?"}`. Every answer starts with `"Hi Vishesh!"` and uses only verified evidence.
4. Personal capital planning works without API keys via `/capital` and `/api/v1/capital/size-preview`.
5. Manual real-account trades can be recorded safely without API keys via `POST /api/v1/capital/journal/accounts` and `POST /api/v1/capital/journal/trades`.

## Key Status Interpretation
- **BUY / SELL / WAIT:** Currently returns `WAIT` / `SHADOW_VALIDATION` because `0/8` frozen strategies passed independent `2.0x` cost stress.
- **Probability:** `null` means no model has validated positive Brier Skill Score — never treat raw scores as win probabilities.
- **Small Accounts:** At `0.25%` conservative pilot risk and `1.5%` stop distance, accounts below **`600 USDT`** are insufficient for a `~100 USDT` BTCUSDT minimum notional.
- **Emergency & Disk:** Free disk on `E:` is **`4.54 GB`** (`CRITICAL_LOW_DISK`). Free space before running large downloads or soak campaigns.
- **GitHub Repository:** Verify repository visibility is switched from `PUBLIC` to `PRIVATE` in GitHub Settings before pushing further commits.
