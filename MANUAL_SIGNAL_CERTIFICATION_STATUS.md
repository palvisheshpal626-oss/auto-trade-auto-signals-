# Manual Signal Certification Status & Personal Capital Matrix

**Project:** `E:\AI tool for tr`
**Branch:** `fix/cf-signal-clarity-and-performance` | **Baseline:** `d612fff`
**Certification Gate:** **`LEVEL 2 — SHADOW_RESEARCH_SIGNALS`** | **`MANUAL_SIGNAL_NOT_READY`** | **Live Manual Signal: `WAIT`**

## 1. Exact `Decimal` Personal Capital Sizing Matrix (`SL=2%`, `20 bps` RT)

*Eligibility below reflects exchange minimum quantity/notional & strict risk budget ONLY (`ELIGIBLE_FOR_SIZE_ONLY_NOT_EDGE`), never economic profitability approval.*

| Capital (USDT) | `0.25%` Risk (`$`) | `0.50%` Risk (`$`) | `1.00%` Risk (`$`) |
| ---: | :--- | :--- | :--- |
| `10` | `0` (`$0.025`) — `WAIT` | `0` (`$0.05`) — `WAIT` | `0` (`$0.10`) — `WAIT` |
| `25` | `0` (`$0.0625`) — `WAIT` | `2` (`SOL, XRP`) | `3` (`SOL, XRP, BNB`) |
| `50` | `2` (`SOL, XRP`) | `3` (`SOL, XRP, BNB`) | `4` (`ETH, SOL, XRP, BNB`) |
| `100` | `3` (`SOL, XRP, BNB`) | `4` (`ETH, SOL, XRP, BNB`) | `4` (`ETH, SOL, XRP, BNB`) |
| `250` | `4` (`ETH, SOL, XRP, BNB`) | `4` (`ETH, SOL, XRP, BNB`) | `4` (`ETH, SOL, XRP, BNB`) |
| `500` | `4` (`ETH, SOL, XRP, BNB`) | `4` (`ETH, SOL, XRP, BNB`) | `5` (`BTC, ETH, SOL, XRP, BNB`) |
| `1,000` | `4` (`ETH, SOL, XRP, BNB`) | `5` (`BTC, ETH, SOL, XRP, BNB`) | `5` (`BTC, ETH, SOL, XRP, BNB`) |

## 2. Why Live Signal Remains `WAIT` / `MANUAL_SIGNAL_NOT_READY`

1. **Zero independently validated profitable strategies** (`XRPUSDT H1 SHORT_ONLY` filtered = `PF 1.458`, `45.83%` WR full sample; `PF 1.121` last 40% OOS).
2. **`CALIBRATED_PROBABILITY_UNAVAILABLE`** (`BSS < 0` for all 6 strict 3-way purged models).
3. **`0` finalized live virtual trades** (`1` open, `9` pending) — prospective evidence pending real elapsed time.
4. **Immutable safety locks preserved:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`, `execution_allowed=false`.
