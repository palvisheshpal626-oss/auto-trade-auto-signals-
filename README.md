# AI Autonomous Trading System

Personal AI-Powered Quantitative and Autonomous Trading Platform for **Forex** and **Broker-Supported Cryptocurrency Instruments** via **MetaTrader 5** on Windows (Localhost) + **Supabase** Cloud Persistence.

> **Master Reference:** [`AI Autonomous Trading System — Complete Tool Development Blueprint.pdf`](../AI%20Autonomous%20Trading%20System%20%E2%80%94%20Complete%20Tool%20Development%20Blueprint.pdf)

---

## Current Phase

**Phase 1: Project Foundation, Environment Setup & Architecture Initialization**

- **Live Trading:** Disabled (`TRADING_MODE=PAPER`, Execution M19 is read-only in Phase 1).
- **Excluded Scope:** No user authentication, login/signup, multi-user management, notifications (Telegram/Email), cloud hosting, or billing.

---

## Project Architecture & Folder Structure

```text
e:\AI tool for tr\
├── AI Autonomous Trading System — Complete Tool Development Blueprint.pdf
├── .env.example                 # Environment variable template (copy to .env)
├── .gitignore                   # Excludes .env, venv, node_modules, data/, logs/
├── docker-compose.yml           # Optional local Redis container
├── README.md
├── docs/
│   ├── ARCHITECTURE.md          # Detailed Phase 1 architecture & setup reference
│   ├── DEPENDENCIES.md          # Phase 1 installed & future-phase library inventory
│   └── PHASE1_PROGRESS.md       # Living progress & verification ledger
├── scripts/
│   ├── start_backend.ps1        # Start FastAPI on http://127.0.0.1:8000
│   ├── start_frontend.ps1       # Start Next.js on http://127.0.0.1:3000
│   └── start_all.ps1            # Launch both backend & frontend
├── shared/                      # Shared cross-language contracts
├── mql5/Experts/                # Reserved for optional MQL5 Companion EA (Phase 5)
├── backend/
│   ├── pyproject.toml           # Python 3.11+ dependencies & pytest/ruff config
│   ├── alembic.ini              # Reserved for Phase 2 schema migrations
│   ├── migrations/
│   ├── app/
│   │   ├── main.py              # FastAPI entrypoint & lifespan management
│   │   ├── config.py            # Pydantic-Settings loader with SecretStr masking
│   │   ├── api/                 # /health, /api/v1/system/{status,settings,modules}
│   │   ├── core/                # Logging (Loguru + Structlog), exceptions, container
│   │   ├── market_data/         # M01 + read-only MT5Service bridge
│   │   ├── scanner/             # M02 (Phase 2)
│   │   ├── intelligence/        # M03-M10 (Phase 3)
│   │   ├── ai_engine/           # M11 (Phase 4)
│   │   ├── strategies/          # M12-M14 (Phase 4)
│   │   ├── research/            # M15-M17 & M21 (Phase 4-5)
│   │   ├── risk/                # M18 (Phase 5)
│   │   ├── execution/           # M19 (Phase 5)
│   │   └── persistence/         # M24 SQLite WAL, Redis, DuckDB, Supabase
│   └── tests/                   # Pytest unit, async, and Hypothesis property tests
└── frontend/
    ├── package.json             # Next.js, React, TypeScript, Tailwind CSS
    ├── .env.example             # Public-only NEXT_PUBLIC_API_BASE_URL
    └── src/
        ├── app/                 # Overview (/), System Status (/status), Settings (/settings)
        ├── components/          # TerminalShell, StatusBadge
        └── lib/                 # Shared API client & TypeScript types
```

---

## Quick Start (Local Windows)

1. **Configure `.env`** (already initialized from `.env.example` for local dev):
   - Add `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` when ready for Tier 4 cloud sync.
   - Optionally set `MT5_LOGIN`, `MT5_PASSWORD`, `MT5_SERVER` (or leave blank to attach to an already logged-in MT5 desktop terminal).
2. **Start Backend:**
   ```powershell
   .\scripts\start_backend.ps1
   ```
   Or directly:
   ```powershell
   cd backend
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
   ```
3. **Start Frontend:**
   ```powershell
   .\scripts\start_frontend.ps1
   ```
   Or directly:
   ```powershell
   cd frontend
   npm run dev
   ```
4. **Optional Redis:**
   ```powershell
   docker compose up -d redis
   ```
   If Redis is not running, the backend still starts and accurately reports Redis as `unavailable` in `GET /health`.
