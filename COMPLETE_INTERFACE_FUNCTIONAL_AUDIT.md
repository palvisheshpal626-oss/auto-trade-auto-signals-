# Complete Interface Functional Audit

**Project:** `E:\AI tool for tr`
**Branch:** `fix/cf-signal-clarity-and-performance` | **Baseline:** `a156d84`

## 1. Route Build Verification (`next build` — `28/28` Static Pages, `BUILD_RC=0`)

Every route compiled cleanly with zero TypeScript errors (`TSC_RC=0`): `/`, `/_not-found`, `/ai`, `/autonomous`, `/backtesting`, `/capital`, `/charts`, `/crypto-futures`, `/data-intelligence`, `/execution`, `/fund-manager`, `/logs`, `/market`, `/news`, `/opportunities`, `/optimizer`, `/order-flow`, `/paper`, `/portfolio`, `/quant-research`, `/risk`, `/scanner` (`392 kB`), `/settings`, `/status`, `/strategies`, `/trading`.

## 2. Live API Endpoints Verified This Session

- `GET /shadow-live/l2-depth` → `files_count=3`, `total_rows=576`, `is_synchronized_l2=true`, `5` symbols (`BNBUSDT`, `BTCUSDT`, `ETHUSDT`, `SOLUSDT`, `XRPUSDT`), `total_gaps=0`.
- `GET /shadow-live/research-envs` → `router_version="1.0.0"`, `5/5` isolated CPython `3.11.17` envs `exists=true`, `9` allowlisted ops.
- Backend regression suite (prior verified `a156d84`): **`534 passed, 20 warnings in 306.64s`**.

## 3. Items Requiring Operator Verification

- Interactive click-through, resolution overflow visual inspection, physical microphone wake-word ("Hey Moti"), and audible speaker playback inside Electron: **`OPERATOR_VERIFICATION_REQUIRED`**.
