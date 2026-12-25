"""Generate 14 crisp architecture & workflow diagrams for the PDF Build & User Guide."""

from __future__ import annotations

from pathlib import Path
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches

OUT_DIR = Path(r"E:\AI tool for tr\docs\diagrams")
OUT_DIR.mkdir(parents=True, exist_ok=True)


def _draw_flow(filename: str, title: str, steps: list[tuple[str, str]], color: str = "#0ea5e9") -> str:
    fig, ax = plt.subplots(figsize=(10, 4.2), dpi=180)
    fig.patch.set_facecolor("#0b101b")
    ax.set_facecolor("#0b101b")
    ax.axis("off")
    ax.text(0.5, 0.94, title, color="#e2e8f0", fontsize=13, fontweight="bold", ha="center", va="top")

    n = len(steps)
    cols = min(n, 4)
    rows = (n + cols - 1) // cols
    w = 0.21
    h = 0.24 if rows > 1 else 0.34
    x_gap = 0.035
    total_w = cols * w + (cols - 1) * x_gap
    x0 = (1.0 - total_w) / 2.0

    coords = []
    for idx, (head, sub) in enumerate(steps):
        r = idx // cols
        c = idx % cols
        x = x0 + c * (w + x_gap)
        y = 0.56 - r * 0.38 if rows > 1 else 0.36
        rect = mpatches.FancyBboxPatch(
            (x, y), w, h,
            boxstyle="round,pad=0.015,rounding_size=0.02",
            linewidth=1.5, edgecolor=color, facecolor="#111827"
        )
        ax.add_patch(rect)
        ax.text(x + w / 2, y + h * 0.65, head, color="#38bdf8", fontsize=8.5, fontweight="bold", ha="center", va="center")
        ax.text(x + w / 2, y + h * 0.28, sub, color="#cbd5e1", fontsize=7.0, ha="center", va="center")
        coords.append((x, y, w, h))

    for i in range(len(coords) - 1):
        x1, y1, w1, h1 = coords[i]
        x2, y2, w2, h2 = coords[i + 1]
        if abs(y1 - y2) < 0.05:
            ax.annotate("", xy=(x2 - 0.005, y2 + h2 / 2), xytext=(x1 + w1 + 0.005, y1 + h1 / 2),
                        arrowprops=dict(arrowstyle="->", color="#94a3b8", lw=1.4))
        else:
            ax.annotate("", xy=(x2 + w2 / 2, y2 + h2 + 0.01), xytext=(x1 + w1 / 2, y1 - 0.01),
                        arrowprops=dict(arrowstyle="->", color="#94a3b8", lw=1.4))

    out = OUT_DIR / filename
    plt.tight_layout()
    plt.savefig(out, facecolor=fig.get_facecolor())
    plt.close(fig)
    return str(out)


def generate_all() -> list[str]:
    specs = [
        ("01_system_architecture.png", "1. Complete System Architecture (Desktop + Next.js + FastAPI + MT5)", [
            ("Electron Desktop", "App Window & Lifecycle"),
            ("Next.js 15 UI", "25 Workstation Pages"),
            ("FastAPI Backend", "REST + WebSocket APIs"),
            ("M01-M24 Core", "Quant, AI, Risk & Exec"),
            ("MT5 Terminal", "MetaQuotes-Demo IPC"),
            ("SQLite / DuckDB", "WAL & Parquet Research"),
            ("Redis / Supabase", "Cache & Cloud Sync"),
            ("MQL5 Companion", "Native Chart EAs"),
        ], "#38bdf8"),
        ("02_module_relationships.png", "2. M01-M24 Module Dependency & Coordinator Map", [
            ("M01-M02 Data", "MT5 Ticks + Scanner"),
            ("M03-M08 Intel", "TA, SMC & Order Flow"),
            ("M09-M11 AI", "News, Macro & 15 Agents"),
            ("M12-M14 Strat", "240 Strats & Voting"),
            ("M15-M16 Lab", "Backtest & Optuna"),
            ("M18 Risk Gate", "25 Rules + Kill Switch"),
            ("M17 / M19 Exec", "Paper / MT5 DEMO"),
            ("M20-M24 Ops", "Portfolio, Learn, Audit"),
        ], "#10b981"),
        ("03_market_data_pipeline.png", "3. Market Data Processing & Validation Pipeline (M01)", [
            ("MT5 IPC", "Ticks, OHLC & DOM"),
            ("Validator", "Gap, Stale & Spread Check"),
            ("Polars Engine", "21 Timeframe Bars"),
            ("Redis / SQLite", "Hot Cache & Buffer"),
            ("WebSocket Hub", "/ws/market-data Live"),
        ], "#22d3ee"),
        ("04_scanner_signal_flow.png", "4. Global Scanner & Best Opportunity Ranking Workflow", [
            ("Universe", "13,134 Broker Symbols"),
            ("M02 Filter", "Tradable & Spread Gate"),
            ("MTF Check", "M5..D1 Alignment"),
            ("M12-M14 Vote", "Correlation-Aware Score"),
            ("Quant Gates", "Drift & Cost-vs-Edge"),
            ("Best Card", "Ranked Setup or NO TRADE"),
        ], "#a855f7"),
        ("05_ai_analysis_flow.png", "5. M11 AI Research & 15 Specialist Agents Pipeline", [
            ("Feature Pipe", "M03-M10 Snapshot"),
            ("Leakage Guard", "Chronological Split"),
            ("ML Models", "Regime, Trend & GARCH"),
            ("15 Specialists", "LangGraph Orchestrator"),
            ("XAI & Drift", "SHAP/LIME + KS Monitor"),
        ], "#f59e0b"),
        ("06_strategy_selection.png", "6. M13 Regime-Aware Strategy Selection & Capital Allocation", [
            ("Regime Detect", "Trend/Sideways/Vol"),
            ("M13 Selector", "Regime & TF Filter"),
            ("Allocator", "Correlation Cluster Cap"),
            ("Adaptive Size", "0.25x Fractional Kelly"),
            ("Internal Signal", "Provider -> Consumer"),
        ], "#10b981"),
        ("07_risk_validation.png", "7. M18 Independent Risk Firewall (25 Sequential Rules)", [
            ("TradeIntent", "Entry, SL, TP & Volume"),
            ("R01-R05 Gate", "Kill Switch & Fresh Quote"),
            ("R06-R15 Limits", "Exposure, DD & Margin"),
            ("R16-R25 Rules", "News Lockout & Sizing"),
            ("HMAC Token", "Single-Use Approval"),
        ], "#ef4444"),
        ("08_mt5_order_sequence.png", "8. M19 MT5 Order Execution & Filling-Mode Sequence", [
            ("Verify HMAC", "Valid Approval Token"),
            ("Filling Mode", "order_check IOC/FOK/RET"),
            ("order_send", "10030 & 10027 Handling"),
            ("Verify Deal", "history_deals_get"),
            ("Reconcile", "5s Position Sync"),
        ], "#38bdf8"),
        ("09_trade_management.png", "9. Automatic Trade Management Lifecycle (Module 6 & MQL5)", [
            ("Open Position", "Verified SL & TP"),
            ("Break-Even", "Trigger Pips + Offset"),
            ("Trailing Stop", "Fixed / ATR Step"),
            ("Partial Close", "TP1 / TP2 / TP3 Scale"),
            ("Max Hold Exit", "Time & Risk Guard"),
        ], "#22d3ee"),
        ("10_trade_closing_pnl.png", "10. Trade Closing, Reconciliation & Realized P&L Calculation", [
            ("Close Order", "Opposite Deal + Confirm"),
            ("Broker Deals", "history_deals_get Sync"),
            ("Net Realized", "Profit + Comm + Swap"),
            ("M20 / FM Perf", "Sharpe, PF & Wilson CI"),
            ("M21 Learning", "Post-Trade Attribution"),
        ], "#10b981"),
        ("11_strategy_testing.png", "11. Systematic Strategy Testing & Tournament Workflow", [
            ("Purged CV", "Embargo + 1x/1.5x/2x Cost"),
            ("M16 Optuna", "Train/Val/Untouched OOS"),
            ("Shadow Arena", "Parallel Identical-Cost"),
            ("Monte Carlo", "Seeded Risk-of-Ruin"),
            ("DEMO Promotion", "Min Sample & PF Gate"),
        ], "#a855f7"),
        ("12_desktop_launch.png", "12. Windows Desktop Application Launch & Safe Shutdown", [
            ("Desktop Icon", "Single-Instance Lock"),
            ("Spawn Backend", "Hidden Uvicorn :8000"),
            ("Spawn Frontend", "Hidden Next.js :3000"),
            ("Splash -> App", "Poll /health -> Terminal"),
            ("Safe Quit", "Warn Open Pos -> Cleanup"),
        ], "#38bdf8"),
        ("13_build_install.png", "13. Build & Windows x64 NSIS Installer Pipeline", [
            ("Backend Venv", "Python 3.13 + FastAPI"),
            ("Next.js Build", "25 Static/App Routes"),
            ("Icon & Assets", "256x256 Multi-Size ICO"),
            ("electron-builder", "NSIS x64 Setup .exe"),
            ("Shortcuts", "Desktop + Start Menu"),
        ], "#f59e0b"),
        ("14_error_repair.png", "14. Central Error Detection & Safe Repair Workflow", [
            ("Capture Error", "Trace ID, Retcode & Logs"),
            ("Classify", "10030/10027/Data/Code"),
            ("Targeted Fix", "No Silent Limit Bypass"),
            ("Regression", "Pytest + TSC + Build"),
            ("Live Verify", "MT5 DEMO & Browser E2E"),
        ], "#ef4444"),
    ]
    return [_draw_flow(*s) for s in specs]


if __name__ == "__main__":
    paths = generate_all()
    print(f"Generated {len(paths)} diagrams in {OUT_DIR}")
