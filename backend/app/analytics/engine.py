"""M20 Portfolio Analytics Engine — strictly separates PAPER, MT5_DEMO, and MT5_LIVE."""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from typing import Any

import numpy as np

from app.analytics.models import (
    AccountPerformanceSummary,
    DrawdownAnalytics,
    PortfolioCharts,
    PortfolioReport,
    StrategyAttributionRow,
    SymbolAttributionRow,
    TradePerformanceSummary,
)
from app.execution.engine import MT5ExecutionEngine
from app.paper_trading.engine import PaperTradingEngine
from app.paper_trading.models import PaperTradingMode


class PortfolioAnalyticsEngine:
    """Computes real-time portfolio attribution and risk-adjusted metrics per mode."""

    def __init__(
        self,
        paper_engine: PaperTradingEngine,
        execution_engine: MT5ExecutionEngine,
    ) -> None:
        self.paper = paper_engine
        self.execution = execution_engine

    def build_report(self, execution_mode: str = "PAPER") -> PortfolioReport:
        mode = execution_mode.upper()
        if mode == "PAPER":
            return self._build_paper_report()
        return self._build_mt5_report(mode)

    def _build_paper_report(self) -> PortfolioReport:
        acc = self.paper.broker.recalculate_account()
        trades = [
            {
                "strategy_id": t.strategy_id,
                "symbol": t.symbol,
                "asset_class": t.asset_class,
                "direction": t.direction,
                "net_pnl": t.net_pnl,
                "holding_seconds": t.holding_seconds,
                "closed_at_utc": t.closed_at_utc,
            }
            for t in self.paper.broker.trades
            if t.mode != PaperTradingMode.HISTORICAL_REPLAY
        ]
        eq_pts = [
            {
                "timestamp_utc": p.timestamp_utc,
                "balance": p.balance,
                "equity": p.equity,
                "drawdown_pct": p.drawdown_pct,
            }
            for p in self.paper.equity_curve
        ]
        return self._assemble_report(
            mode="PAPER",
            currency=acc.currency,
            initial_balance=acc.initial_balance,
            balance=acc.balance,
            equity=acc.equity,
            used_margin=acc.used_margin,
            free_margin=acc.free_margin,
            floating_pnl=acc.floating_pnl,
            realized_pnl=acc.realized_pnl,
            peak_equity=acc.peak_equity,
            current_dd=acc.current_drawdown_pct,
            max_dd=acc.max_drawdown_pct,
            trades=trades,
            eq_pts=eq_pts,
        )

    def _build_mt5_report(self, mode: str) -> PortfolioReport:
        acct = self.execution.mt5.get_account_info() or {}
        bal = float(acct.get("balance", 0.0) or 0.0)
        eq = float(acct.get("equity", 0.0) or 0.0)
        free_m = float(acct.get("margin_free", 0.0) or 0.0)
        used_m = float(acct.get("margin", 0.0) or 0.0)
        fpnl = float(acct.get("profit", 0.0) or 0.0)
        cur = str(acct.get("currency", "USD") or "USD")

        trades = [
            {
                "strategy_id": t.strategy_id or "M19_MT5",
                "symbol": t.symbol,
                "asset_class": "FOREX",
                "direction": t.direction,
                "net_pnl": t.realized_pnl,
                "holding_seconds": 0.0,
                "closed_at_utc": t.closed_at_utc,
            }
            for t in self.execution.trades
            if t.execution_mode.value == mode
        ]
        realized = sum(t["net_pnl"] for t in trades)
        return self._assemble_report(
            mode=mode,
            currency=cur,
            initial_balance=bal - realized if bal > 0 else 0.0,
            balance=bal,
            equity=eq,
            used_margin=used_m,
            free_margin=free_m,
            floating_pnl=fpnl,
            realized_pnl=realized,
            peak_equity=max(bal, eq),
            current_dd=0.0,
            max_dd=0.0,
            trades=trades,
            eq_pts=[],
        )

    def _assemble_report(
        self,
        *,
        mode: str,
        currency: str,
        initial_balance: float,
        balance: float,
        equity: float,
        used_margin: float,
        free_margin: float,
        floating_pnl: float,
        realized_pnl: float,
        peak_equity: float,
        current_dd: float,
        max_dd: float,
        trades: list[dict[str, Any]],
        eq_pts: list[dict[str, Any]],
    ) -> PortfolioReport:
        now = datetime.now(UTC)
        today_s = now.date().isoformat()
        week_start = (now - timedelta(days=7)).isoformat()
        month_s = now.strftime("%Y-%m")

        daily_pnl = sum(t["net_pnl"] for t in trades if str(t["closed_at_utc"]).startswith(today_s))
        weekly_pnl = sum(t["net_pnl"] for t in trades if str(t["closed_at_utc"]) >= week_start)
        monthly_pnl = sum(
            t["net_pnl"] for t in trades if str(t["closed_at_utc"]).startswith(month_s)
        )
        total_pnl = realized_pnl + floating_pnl
        ret_pct = (total_pnl / initial_balance) * 100.0 if initial_balance > 0 else 0.0

        acct_summary = AccountPerformanceSummary(
            execution_mode=mode,
            currency=currency,
            initial_balance=round(initial_balance, 2),
            balance=round(balance, 2),
            equity=round(equity, 2),
            used_margin=round(used_margin, 2),
            free_margin=round(free_margin, 2),
            floating_pnl=round(floating_pnl, 2),
            realized_pnl=round(realized_pnl, 2),
            total_pnl=round(total_pnl, 2),
            daily_pnl=round(daily_pnl, 2),
            weekly_pnl=round(weekly_pnl, 2),
            monthly_pnl=round(monthly_pnl, 2),
            total_return_pct=round(ret_pct, 2),
        )

        # Trade stats
        n = len(trades)
        pnls = np.array([t["net_pnl"] for t in trades], dtype=np.float64) if n else np.array([])
        wins = pnls[pnls > 0] if n else np.array([])
        losses = pnls[pnls < 0] if n else np.array([])
        be = int(np.sum(pnls == 0)) if n else 0
        gp = float(np.sum(wins)) if len(wins) else 0.0
        gl = float(np.abs(np.sum(losses))) if len(losses) else 0.0
        pf = gp / gl if gl > 1e-9 else (99.0 if gp > 0 else 0.0)

        sharpe = 0.0
        sortino = 0.0
        if n >= 2 and initial_balance > 0:
            rets = pnls / initial_balance
            sd = float(np.std(rets, ddof=1))
            if sd > 1e-12:
                sharpe = (float(np.mean(rets)) / sd) * math.sqrt(252.0)
            down = rets[rets < 0]
            if len(down) >= 2:
                dsd = float(np.std(down, ddof=1))
                if dsd > 1e-12:
                    sortino = (float(np.mean(rets)) / dsd) * math.sqrt(252.0)

        calmar = (ret_pct / max_dd) if max_dd > 1e-9 else 0.0
        max_dd_dollars = (max_dd / 100.0) * peak_equity if peak_equity > 0 else 0.0
        rec = (realized_pnl / max_dd_dollars) if max_dd_dollars > 1e-9 else 0.0

        max_cw, max_cl, cw, cl = 0, 0, 0, 0
        for p in pnls:
            if p > 0:
                cw += 1
                cl = 0
                max_cw = max(max_cw, cw)
            elif p < 0:
                cl += 1
                cw = 0
                max_cl = max(max_cl, cl)

        ulcer = 0.0
        if eq_pts:
            dds = np.array([float(p["drawdown_pct"]) for p in eq_pts], dtype=np.float64)
            ulcer = float(np.sqrt(np.mean(dds**2)))

        trade_summary = TradePerformanceSummary(
            total_trades=n,
            winning_trades=int(len(wins)),
            losing_trades=int(len(losses)),
            breakeven_trades=be,
            win_rate=round((len(wins) / n) * 100.0, 2) if n else 0.0,
            loss_rate=round((len(losses) / n) * 100.0, 2) if n else 0.0,
            average_win=round(float(np.mean(wins)), 2) if len(wins) else 0.0,
            average_loss=round(float(np.abs(np.mean(losses))), 2) if len(losses) else 0.0,
            largest_win=round(float(np.max(wins)), 2) if len(wins) else 0.0,
            largest_loss=round(float(np.min(losses)), 2) if len(losses) else 0.0,
            profit_factor=round(min(pf, 99.0), 4),
            expectancy=round(float(np.mean(pnls)), 2) if n else 0.0,
            sharpe_ratio=round(sharpe, 4),
            sortino_ratio=round(sortino, 4),
            calmar_ratio=round(calmar, 4),
            recovery_factor=round(rec, 4),
            average_holding_seconds=round(float(np.mean([t["holding_seconds"] for t in trades])), 1)
            if n
            else 0.0,
            sample_warning=f"Insufficient sample ({n} < 20 trades)." if n < 20 else None,
        )

        # Strategy Attribution
        by_strat: dict[str, list[dict[str, Any]]] = {}
        by_sym: dict[str, list[dict[str, Any]]] = {}
        daily_map: dict[str, float] = {}
        monthly_map: dict[str, float] = {}
        long_pnl = 0.0
        short_pnl = 0.0

        for t in trades:
            by_strat.setdefault(t["strategy_id"], []).append(t)
            by_sym.setdefault(t["symbol"], []).append(t)
            d_key = str(t["closed_at_utc"])[:10]
            m_key = str(t["closed_at_utc"])[:7]
            daily_map[d_key] = round(daily_map.get(d_key, 0.0) + t["net_pnl"], 2)
            monthly_map[m_key] = round(monthly_map.get(m_key, 0.0) + t["net_pnl"], 2)
            if t["direction"] == "BUY":
                long_pnl += t["net_pnl"]
            else:
                short_pnl += t["net_pnl"]

        strat_rows: list[StrategyAttributionRow] = []
        for sid, s_trades in by_strat.items():
            s_pnls = [x["net_pnl"] for x in s_trades]
            s_w = [x for x in s_pnls if x > 0]
            s_l = [abs(x) for x in s_pnls if x < 0]
            s_gp, s_gl = sum(s_w), sum(s_l)
            s_pf = s_gp / s_gl if s_gl > 1e-9 else (99.0 if s_gp > 0 else 0.0)
            s_net = sum(s_pnls)
            suff = len(s_trades) >= 20
            lbl = (
                "PROFITABLE"
                if suff and s_net > 0 and s_pf >= 1.1
                else ("WEAK" if suff and s_net <= 0 else "INSUFFICIENT_SAMPLE")
            )
            strat_rows.append(
                StrategyAttributionRow(
                    strategy_id=sid,
                    total_trades=len(s_trades),
                    win_rate=round((len(s_w) / len(s_trades)) * 100.0, 2),
                    net_pnl=round(s_net, 2),
                    average_profit=round(sum(s_w) / len(s_w), 2) if s_w else 0.0,
                    average_loss=round(sum(s_l) / len(s_l), 2) if s_l else 0.0,
                    profit_factor=round(min(s_pf, 99.0), 4),
                    expectancy=round(s_net / len(s_trades), 2),
                    sample_sufficient=suff,
                    status_label=lbl,
                )
            )
        strat_rows.sort(key=lambda r: r.net_pnl, reverse=True)

        sym_rows: list[SymbolAttributionRow] = []
        for sym, sym_tr in by_sym.items():
            s_pnls = [x["net_pnl"] for x in sym_tr]
            s_w = [x for x in s_pnls if x > 0]
            sym_rows.append(
                SymbolAttributionRow(
                    symbol=sym,
                    asset_class=sym_tr[0].get("asset_class", "FOREX"),
                    total_trades=len(sym_tr),
                    win_rate=round((len(s_w) / len(sym_tr)) * 100.0, 2),
                    net_pnl=round(sum(s_pnls), 2),
                    long_pnl=round(sum(x["net_pnl"] for x in sym_tr if x["direction"] == "BUY"), 2),
                    short_pnl=round(
                        sum(x["net_pnl"] for x in sym_tr if x["direction"] == "SELL"), 2
                    ),
                )
            )

        return PortfolioReport(
            execution_mode=mode,
            account=acct_summary,
            drawdown=DrawdownAnalytics(
                current_drawdown_pct=current_dd,
                max_drawdown_pct=max_dd,
                peak_equity=round(peak_equity, 2),
                ulcer_index=round(ulcer, 4),
                consecutive_wins=max_cw,
                consecutive_losses=max_cl,
            ),
            trades=trade_summary,
            strategy_attribution=strat_rows,
            symbol_attribution=sym_rows,
            charts=PortfolioCharts(
                equity_curve=eq_pts[-200:],
                daily_pnl=[{"date": k, "pnl": v} for k, v in sorted(daily_map.items())],
                monthly_pnl=[{"month": k, "pnl": v} for k, v in sorted(monthly_map.items())],
                long_vs_short={"BUY": round(long_pnl, 2), "SELL": round(short_pnl, 2)},
            ),
        )
