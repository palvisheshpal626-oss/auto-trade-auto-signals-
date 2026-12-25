"""Generate AI_Trading_Software_Complete_Build_Installation_User_Guide.pdf."""

from __future__ import annotations

from pathlib import Path
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    Image,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

DOCS_DIR = Path(r"E:\AI tool for tr\docs")
DIAGRAMS_DIR = DOCS_DIR / "diagrams"
OUT_PDF = DOCS_DIR / "AI_Trading_Software_Complete_Build_Installation_User_Guide.pdf"


def _header_footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(colors.HexColor("#64748b"))
    canvas.drawString(0.6 * inch, 0.45 * inch, "AI Autonomous Multi-Market Trading System — Build & User Guide (MT5 DEMO Safe)")
    canvas.drawRightString(A4[0] - 0.6 * inch, 0.45 * inch, f"Page {doc.page}")
    canvas.restoreState()


def build_pdf() -> Path:
    doc = SimpleDocTemplate(
        str(OUT_PDF),
        pagesize=A4,
        leftMargin=0.6 * inch,
        rightMargin=0.6 * inch,
        topMargin=0.65 * inch,
        bottomMargin=0.65 * inch,
        title="AI Autonomous Trading System — Complete Build, Installation & User Guide",
        author="AI Autonomous Trading Engineering",
    )
    styles = getSampleStyleSheet()
    h1 = ParagraphStyle("H1", parent=styles["Heading1"], fontSize=16, textColor=colors.HexColor("#0f172a"), spaceBefore=10, spaceAfter=6)
    h2 = ParagraphStyle("H2", parent=styles["Heading2"], fontSize=12, textColor=colors.HexColor("#0369a1"), spaceBefore=8, spaceAfter=4)
    body = ParagraphStyle("Body", parent=styles["BodyText"], fontSize=9.5, leading=13, textColor=colors.HexColor("#1e293b"), spaceAfter=4)
    code_st = ParagraphStyle("Code", parent=styles["Code"], fontSize=8.5, leading=11, backColor=colors.HexColor("#f1f5f9"), textColor=colors.HexColor("#0f172a"), leftIndent=8, rightIndent=8, spaceBefore=4, spaceAfter=6)

    story = []

    # COVER PAGE
    story.append(Spacer(1, 1.2 * inch))
    story.append(Paragraph("AI AUTONOMOUS MULTI-MARKET TRADING SYSTEM", ParagraphStyle("CovTitle", parent=styles["Title"], fontSize=22, textColor=colors.HexColor("#0f172a"), spaceAfter=12)))
    story.append(Paragraph("Complete Build, Installation, Architecture & User Guide", ParagraphStyle("CovSub", parent=styles["Heading2"], fontSize=14, textColor=colors.HexColor("#0284c7"), spaceAfter=18)))
    story.append(Paragraph("Version 1.0.0 • Windows x64 Desktop Application • FastAPI + Next.js 15 + MetaTrader 5", body))
    story.append(Paragraph("Project Path: E:\\AI tool for tr | Execution Mode: MT5_DEMO (Live Execution Disabled by Default)", body))
    story.append(Spacer(1, 0.3 * inch))
    story.append(Paragraph(
        "<b>IMPORTANT RISK &amp; SAFETY NOTICE:</b> This software is a personal quantitative research and MT5 DEMO execution platform. "
        "Backtest, Paper, Shadow, and DEMO results do not guarantee future profitability. Automated LIVE trading is disabled by default "
        "and gated behind explicit multi-factor operator authorization and M18 Risk Firewall rules.",
        body,
    ))
    story.append(PageBreak())

    # TABLE OF CONTENTS
    story.append(Paragraph("Table of Contents", h1))
    toc_rows = [
        ["Part", "Section Title", "Coverage"],
        ["Part A", "Introduction & System Overview", "Objectives, markets, requirements, DEMO vs LIVE safety"],
        ["Part B", "Complete System Architecture", "Desktop wrapper, Next.js, FastAPI, MT5, MQL5, SQLite/DuckDB/Redis/Supabase"],
        ["Part C", "Complete Module Guide (M01-M24+)", "Inputs, outputs, dependencies, UI, verification & troubleshooting"],
        ["Part D", "Full User Interface Guide", "All 25 workstation routes, controls, charts, sound & animation settings"],
        ["Part E", "Windows Installation Guide", "x64 NSIS installer, desktop icon, Start Menu, launch, shutdown & uninstall"],
        ["Part F", "Build & Developer Guide", "Python .venv, Next.js build, Electron packaging, commands & debugging"],
        ["Part G", "How to Start DEMO Trading", "Step-by-step operational workflow from launch to closed-trade review"],
        ["Part H", "Strategy & Profitability Guide", "Backtest vs Paper vs Shadow vs DEMO, Purged CV, Risk-of-Ruin & Wilson CI"],
        ["Part I", "Troubleshooting Reference", "MT5 10030, 10027, stale quotes, invalid stops, backend/DB recovery"],
        ["Part J", "Architecture & Workflow Diagrams", "14 verified system and lifecycle diagrams"],
    ]
    t_toc = Table(toc_rows, colWidths=[0.8 * inch, 2.4 * inch, 3.8 * inch])
    t_toc.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
    ]))
    story.append(t_toc)
    story.append(PageBreak())

    # PART A
    story.append(Paragraph("Part A — Introduction", h1))
    story.append(Paragraph(
        "The AI Autonomous Trading System is a locally operated quantitative trading workstation for Windows x64 integrating "
        "MetaTrader 5 (MT5) Forex, Metals, Indices, and broker-supported Crypto instruments with a Python FastAPI backend (port 8000), "
        "a Next.js 15 / React 19 dashboard (port 3000), and an Electron desktop wrapper.",
        body,
    ))
    story.append(Paragraph("System Requirements: Windows 10/11 x64, Python 3.13 (.venv), Node.js 20+, MetaTrader 5 Desktop Terminal logged into a DEMO account (e.g. MetaQuotes-Demo), and local disk storage for SQLite WAL + DuckDB/Parquet.", body))
    story.append(Paragraph("Operating Modes: BACKTEST (historical replay), PAPER (M17 virtual broker), MT5_DEMO (broker demo IPC execution), and MT5_LIVE (disabled by default via allow_live_execution=False and 5-point readiness gate).", body))

    # PART B
    story.append(Paragraph("Part B — Complete System Architecture", h1))
    story.append(Paragraph(
        "The platform uses a 4-tier persistence model: Redis (optional hot cache, graceful fallback), DuckDB + Parquet (research OHLCV), "
        "SQLite WAL (27+ operational tables in data/sqlite/trading_system.db), and Supabase (optional cloud outbox sync when configured). "
        "Two MQL5 Expert Advisors (AITradingCompanion.mq5 and ExecutionHelper.mq5) integrate directly with native MT5 charts.",
        body,
    ))

    # PART C
    story.append(Paragraph("Part C — Complete Module Guide (M01–M24 & Extensions)", h1))
    modules = [
        ("M01 Market Data Engine", "MT5 IPC ticks, OHLC bars (21 timeframes), DOM adapter, Polars normalization, gap/stale validation. UI: /market, /trading."),
        ("M02 Multi-Market Scanner", "Discovers 13,134+ broker symbols, filters tradable/spread/freshness, ranks top universe. UI: /scanner."),
        ("M03-M04 Chart & TA Engine", "42 deterministic indicators, 21 candlestick patterns, 14 chart formations, 12 chart types, Lightweight Charts v5. UI: /charts, /trading."),
        ("M05-M06 Price Action & SMC", "Fractal swings, BOS, CHoCH, MSS, Order Blocks, FVG, IFVG, Liquidity Sweeps, Premium/Discount. UI: /charts, /trading."),
        ("M07-M08 Order Flow", "Tick-aggressor delta, CVD, Volume Profile (POC/VAH/VAL), honest BROKER_DOM vs ESTIMATED_TICK_FLOW provenance. UI: /order-flow."),
        ("M09-M10 News & Macro", "10 RSS/GDELT feeds + economic calendar lockout engine (requires live calendar ingest or provider key). UI: /news."),
        ("M11 AI/ML & 15 Specialists", "Chronological LeakageGuard, Regime/Trend/GARCH/PyOD models, SHAP/LIME XAI, 15 LangGraph agents, Local RAG. UI: /ai."),
        ("M12-M14 Strategy Platform", "240 strategies across 14 categories, M13 Regime Selector, M14 Correlation-Aware Weighted Voting. UI: /strategies."),
        ("M15 Backtesting Lab", "Causal vectorized backtester, chronological Walk-Forward, Monte Carlo, realistic spread/slippage/commission. UI: /backtesting."),
        ("M16 Optuna Optimizer", "55% Train / 20% Val / 25% Untouched OOS optimization studies with zero-trial pruning protection. UI: /optimizer."),
        ("M17 Paper Trading", "Isolated virtual broker simulating fills, SL/TP, trailing, partial closes, and SQLite recovery. UI: /paper."),
        ("M18 Risk Management Firewall", "Unbypassable 25-rule sequential validator (R01-R25), HMAC-SHA256 single-use approval tokens, kill switch, money SL/TP. UI: /risk."),
        ("M19 MT5 Execution & Bulk", "Symbol-specific filling mode probing + 10030/10027 handling, 5s reconciliation with history_deals_get, Bulk Console. UI: /execution, /trading."),
        ("M20 Portfolio Analytics", "Strictly separates PAPER, MT5_DEMO, and MT5_LIVE attribution, Sharpe, Sortino, drawdown. UI: /portfolio."),
        ("M21 Self-Learning", "Post-trade evaluations, Champion/Challenger governance, drift monitoring (manual promotion required). UI: /portfolio."),
        ("M22 Local Dashboard", "Next.js 15 App Router workstation with Web Audio 19-event sound system, animations, and In-App Event Center."),
        ("M23 Logging & Audit", "Loguru + Structlog JSONL + secret redaction + m23_system_logs SQLite table. UI: /logs."),
        ("M24 Storage & Sync", "SQLite WAL + DuckDB + Parquet + Supabase outbox resilience. UI: /logs, /status."),
        ("Global Opportunities", "Auto Find engine scanning all markets across M5..D1, scoring setups, rejecting 0-risk trades, deep-linking to /trading. UI: /opportunities."),
        ("AI Fund Manager", "19-state full-day DEMO coordinator, strategy allocator, 28-metric Performance Intelligence (Wilson CI), Projections & Live Gate. UI: /fund-manager."),
        ("Quant Research Lab", "Edge Discovery, Purged CV with embargo, Portfolio Optimizer, Risk-of-Ruin, Drift Suspension, Shadow Tournament, Adaptive Sizing. UI: /quant-research."),
    ]
    mod_rows = [["Module", "Architecture, Inputs/Outputs, UI & Verification"]]
    for m_name, m_desc in modules:
        mod_rows.append([Paragraph(f"<b>{m_name}</b>", body), Paragraph(m_desc, body)])
    t_mod = Table(mod_rows, colWidths=[1.8 * inch, 5.2 * inch])
    t_mod.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
    ]))
    story.append(t_mod)
    story.append(PageBreak())

    # PART D
    story.append(Paragraph("Part D — Full User Interface Guide", h1))
    story.append(Paragraph(
        "All 25 routes are accessible from the persistent left sidebar in TerminalShell: Overview (/), AI Fund Manager (/fund-manager), "
        "Trading Workspace (/trading), Best Trade Opportunity (/opportunities), Market Scanner (/scanner), Market Data (/market), "
        "Data Intelligence (/data-intelligence), System Status (/status), Advanced Charts (/charts), Order Flow (/order-flow), "
        "News & Macro (/news), AI Research (/ai), Quant Research Lab (/quant-research), Strategy Lab (/strategies), Backtesting (/backtesting), "
        "Optimizer (/optimizer), Paper Trading (/paper), Risk Firewall (/risk), Execution (/execution), Portfolio (/portfolio), Activity & Logs (/logs), and Settings (/settings).",
        body,
    ))
    story.append(Paragraph(
        "Header Controls: Live Backend & MT5 status badges, Balance/Equity ticker, Account Mode badge, Enable/Mute Sound button (Web Audio 19-event synthesizer), "
        "In-App Event Center Bell (filtered event history), and Emergency Global Kill Switch.",
        body,
    ))

    # PART E & F
    story.append(Paragraph("Part E — Windows Installation Guide", h1))
    story.append(Paragraph(
        "1. Locate the Windows x64 installer: E:\\AI tool for tr\\desktop\\dist\\AI Autonomous Trading Terminal Setup 1.0.0.exe.<br/>"
        "2. Double-click the installer, choose the installation directory, and confirm Desktop and Start Menu shortcut creation.<br/>"
        "3. Open MetaTrader 5 Desktop and log into your DEMO account (enable Algo Trading with Ctrl+E when testing execution).<br/>"
        "4. Double-click 'AI Autonomous Trading Terminal' on your Desktop. The app automatically starts FastAPI (8000) and Next.js (3000) in the background without opening PowerShell or a browser.<br/>"
        "5. On exit, the desktop app checks for open MT5 positions (warning you that broker SL/TP stays active) and cleans up app-owned child processes.",
        body,
    ))

    story.append(Paragraph("Part F — Build & Developer Guide", h1))
    story.append(Paragraph("Actual project build commands:", body))
    story.append(Paragraph(
        "Backend Tests & Lint:<br/>"
        "cd \"E:\\AI tool for tr\\backend\"<br/>"
        ".\\.venv\\Scripts\\python.exe -m ruff check app<br/>"
        ".\\.venv\\Scripts\\python.exe -m pytest tests\\test_fund_manager.py tests\\test_quant_research.py -v<br/><br/>"
        "Frontend Production Build:<br/>"
        "cd \"E:\\AI tool for tr\\frontend\"<br/>"
        "npm run typecheck<br/>"
        "npm run build<br/><br/>"
        "Windows Desktop Installer:<br/>"
        "cd \"E:\\AI tool for tr\\desktop\"<br/>"
        "npm run build:win",
        code_st,
    ))

    # PART G, H, I
    story.append(Paragraph("Part G — How to Start DEMO Trading", h1))
    story.append(Paragraph(
        "1. Launch the Desktop App and verify /status shows HEALTHY and MT5 CONNECTED (MetaQuotes-Demo).<br/>"
        "2. Review M18 Risk Firewall settings (/risk) and confirm MT5_DEMO mode (/execution).<br/>"
        "3. Scan markets in /opportunities or run Purged CV / Shadow Tournament in /quant-research.<br/>"
        "4. Use 'View Chart' to inspect Entry, SL, TP1-TP3, and Invalidation on /trading, or start the AI Fund Manager (/fund-manager) in BALANCED DEMO mode.<br/>"
        "5. Monitor open positions and review reconciled closed trades & net P&L in /execution (Trades -> Inspect) and /fund-manager (Performance Intelligence).",
        body,
    ))

    story.append(Paragraph("Part H — Strategy & Profitability Guide", h1))
    story.append(Paragraph(
        "Backtest, Shadow, Paper, and MT5 DEMO metrics are strictly separated. Never promote a strategy on win rate alone: evaluate net expectancy after costs, "
        "Profit Factor, Max Drawdown, 95% Wilson Confidence Intervals, Purged Walk-Forward OOS performance, and Risk-of-Ruin Monte Carlo stress tests.",
        body,
    ))

    story.append(Paragraph("Part I — Troubleshooting Reference", h1))
    story.append(Paragraph(
        "• retcode=10030 (Unsupported filling mode): Handled automatically via symbol-specific order_check probing + IOC/FOK/RETURN fallback in M19.<br/>"
        "• retcode=10027 (AutoTrading disabled by client): Press Ctrl+E in MT5 Desktop to enable Algo Trading.<br/>"
        "• R02 Target Disabled: Check /risk Kill Switch status if FOREX/CRYPTO or a symbol was previously halted.<br/>"
        "• Stale Quote / Market Closed: Execution is blocked automatically when quotes are missing or >90s stale.",
        body,
    ))
    story.append(PageBreak())

    # PART J — DIAGRAMS
    story.append(Paragraph("Part J — Architecture & Workflow Diagrams", h1))
    for img_path in sorted(DIAGRAMS_DIR.glob("*.png")):
        story.append(Image(str(img_path), width=6.8 * inch, height=2.85 * inch))
        story.append(Spacer(1, 0.15 * inch))

    doc.build(story, onFirstPage=_header_footer, onLaterPages=_header_footer)
    return OUT_PDF


if __name__ == "__main__":
    p = build_pdf()
    print(f"PDF generated: {p} ({p.stat().st_size} bytes)")
