"""Cycle 13: Fresh DEMO Trading Phase Manager, Baseline Snapshot & Strategy/Instrument Analytics."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from app.autonomous.forward_monitor import FROZEN_PARAMS, FROZEN_SHA256, FROZEN_STRATEGY_ID

CYCLE_13_PHASE_ID = "CYCLE_13_FRESH_DEMO"
HISTORICAL_PHASE_ID = "PRE_CYCLE_13_ARCHIVE"


def _parse_dt(val: Any) -> datetime | None:
    if not val:
        return None
    try:
        dt = datetime.fromisoformat(str(val).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    except Exception:
        return None


def _ensure_phase_tables(sqlite: Any) -> None:
    if sqlite is None:
        return
    with sqlite.transaction() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS trading_phases (
                phase_id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                started_at_utc TEXT NOT NULL,
                archived_at_utc TEXT,
                baseline_json TEXT NOT NULL,
                archive_summary_json TEXT,
                updated_at_utc TEXT NOT NULL
            );
            """
        )


def _compute_trade_metrics(trades: list[dict[str, Any]], *, floating_pnl: float = 0.0) -> dict[str, Any]:
    total = len(trades)
    buys = sum(1 for t in trades if str(t.get("direction", "")).upper() == "BUY")
    sells = sum(1 for t in trades if str(t.get("direction", "")).upper() == "SELL")
    pnls = [float(t.get("realized_pnl", 0.0) or 0.0) for t in trades]
    wins_list = [p for p in pnls if p > 0]
    losses_list = [p for p in pnls if p < 0]
    breakeven = sum(1 for p in pnls if p == 0)

    gross_profit = sum(wins_list)
    gross_loss_abs = abs(sum(losses_list))
    realized_pnl = round(sum(pnls), 2)
    win_rate_pct = round((len(wins_list) / total) * 100.0, 2) if total > 0 else 0.0
    profit_factor = round(gross_profit / gross_loss_abs, 3) if gross_loss_abs > 0 else (None if gross_profit == 0 else 999.0)
    avg_win = round(sum(wins_list) / len(wins_list), 2) if wins_list else 0.0
    avg_loss = round(sum(losses_list) / len(losses_list), 2) if losses_list else 0.0
    net_expectancy = round(realized_pnl / total, 2) if total > 0 else 0.0

    # Peak-to-trough realized drawdown %
    peak = 0.0
    cum = 0.0
    max_dd = 0.0
    for p in pnls:
        cum += p
        if cum > peak:
            peak = cum
        dd = peak - cum
        if dd > max_dd:
            max_dd = dd

    # Strategy-wise & Instrument-wise breakdowns
    by_strat: dict[str, list[dict[str, Any]]] = {}
    by_sym: dict[str, list[dict[str, Any]]] = {}
    for t in trades:
        sid = str(t.get("strategy_id") or "UNSPECIFIED")
        sym = str(t.get("symbol") or "UNKNOWN")
        by_strat.setdefault(sid, []).append(t)
        by_sym.setdefault(sym, []).append(t)

    def _agg(group: dict[str, list[dict[str, Any]]], key_name: str) -> list[dict[str, Any]]:
        rows = []
        for k, grp in sorted(group.items()):
            gp = [float(x.get("realized_pnl", 0.0) or 0.0) for x in grp]
            gw = [x for x in gp if x > 0]
            gl = [x for x in gp if x < 0]
            pf_val = round(sum(gw) / abs(sum(gl)), 3) if gl else (None if not gw else 999.0)
            rows.append(
                {
                    key_name: k,
                    "trades": len(grp),
                    "wins": len(gw),
                    "losses": len(gl),
                    "win_rate_pct": round((len(gw) / len(grp)) * 100.0, 2) if grp else 0.0,
                    "realized_pnl": round(sum(gp), 2),
                    "profit_factor": pf_val,
                }
            )
        return rows

    return {
        "executed_trades": total,
        "buy_trades": buys,
        "sell_trades": sells,
        "wins": len(wins_list),
        "losses": len(losses_list),
        "breakeven": breakeven,
        "win_rate_pct": win_rate_pct,
        "profit_factor": profit_factor,
        "net_expectancy": net_expectancy,
        "realized_pnl": realized_pnl,
        "floating_pnl": round(floating_pnl, 2),
        "max_drawdown_abs": round(max_dd, 2),
        "avg_win": avg_win,
        "avg_loss": avg_loss,
        "strategy_breakdown": _agg(by_strat, "strategy_id"),
        "instrument_breakdown": _agg(by_sym, "symbol"),
    }


class TradingPhaseManager:
    """Manages Cycle 13 phase isolation, baseline capture, and historical archive separation."""

    def __init__(self, sqlite_store: Any) -> None:
        self.sqlite = sqlite_store
        _ensure_phase_tables(self.sqlite)

    def _load_all_m19_trades(self) -> list[dict[str, Any]]:
        if self.sqlite is None:
            return []
        conn = self.sqlite._connect()
        try:
            rows = conn.execute("SELECT payload_json FROM m19_trades ORDER BY closed_at_utc ASC;").fetchall()
            return [json.loads(r[0]) for r in rows]
        except Exception:
            return []
        finally:
            conn.close()

    def _load_all_m19_orders(self) -> list[dict[str, Any]]:
        if self.sqlite is None:
            return []
        conn = self.sqlite._connect()
        try:
            rows = conn.execute("SELECT payload_json FROM m19_orders;").fetchall()
            return [json.loads(r[0]) for r in rows]
        except Exception:
            return []
        finally:
            conn.close()

    def _load_risk_rejections(self, since_utc: str | None) -> int:
        if self.sqlite is None or not since_utc:
            return 0
        conn = self.sqlite._connect()
        try:
            row = conn.execute(
                "SELECT COUNT(*) FROM m18_rejections WHERE rejected_at_utc >= ?;",
                (since_utc,),
            ).fetchone()
            return int(row[0]) if row else 0
        except Exception:
            return 0
        finally:
            conn.close()

    def _load_broker_reconciled_summary(self) -> dict[str, Any]:
        if self.sqlite is None:
            return {"available": False}
        conn = self.sqlite._connect()
        try:
            rows = conn.execute(
                "SELECT position_id, deal_type, profit, commission, swap, fee FROM mt5_synced_deals;"
            ).fetchall()
            bal_ops = 0.0
            bal_ops_count = 0
            trading_net = 0.0
            trading_pos_ids: set[int] = set()
            for r in rows:
                net = float(r[2] or 0.0) + float(r[3] or 0.0) + float(r[4] or 0.0) + float(r[5] or 0.0)
                if int(r[1] or 0) == 2 or int(r[0] or 0) == 0:
                    bal_ops += net
                    bal_ops_count += 1
                else:
                    trading_net += net
                    trading_pos_ids.add(int(r[0]))
            return {
                "available": True,
                "total_deals": len(rows),
                "balance_operations_count": bal_ops_count,
                "balance_operations_net": round(bal_ops, 2),
                "unique_trading_positions": len(trading_pos_ids),
                "broker_trading_realized_pnl": round(trading_net, 2),
                "expected_balance": round(bal_ops + trading_net, 2),
            }
        except Exception:
            return {"available": False}
        finally:
            conn.close()

    def get_phase_row(self, phase_id: str = CYCLE_13_PHASE_ID) -> dict[str, Any] | None:
        if self.sqlite is None:
            return None
        _ensure_phase_tables(self.sqlite)
        conn = self.sqlite._connect()
        try:
            row = conn.execute("SELECT * FROM trading_phases WHERE phase_id = ?;", (phase_id,)).fetchone()
            if row is None:
                return None
            return {
                "phase_id": row["phase_id"],
                "status": row["status"],
                "started_at_utc": row["started_at_utc"],
                "archived_at_utc": row["archived_at_utc"],
                "baseline": json.loads(row["baseline_json"]),
                "archive_summary": json.loads(row["archive_summary_json"]) if row["archive_summary_json"] else None,
            }
        finally:
            conn.close()

    def initialize_cycle_13(self, services: Any = None, *, force_rebaseline: bool = False) -> dict[str, Any]:
        """Archive pre-Cycle-13 history (without modifying m19_trades) and capture Cycle 13 baseline."""
        _ensure_phase_tables(self.sqlite)
        existing = self.get_phase_row(CYCLE_13_PHASE_ID)
        if existing is not None and not force_rebaseline:
            return existing

        now_iso = datetime.now(UTC).isoformat()

        # 1. Archive pre-Cycle-13 trades without deleting/modifying m19_trades
        all_trades = self._load_all_m19_trades()
        hist_trades = [t for t in all_trades if t.get("phase_id") != CYCLE_13_PHASE_ID]
        hist_summary = _compute_trade_metrics(hist_trades)
        hist_summary["phase_id"] = HISTORICAL_PHASE_ID
        hist_summary["archived_at_utc"] = now_iso

        # 2. Capture live MT5 DEMO account & system baseline
        mt5_svc = getattr(services, "mt5", None) if services is not None else None
        risk_eng = (getattr(services, "risk_engine", None) or getattr(services, "risk", None)) if services is not None else None
        exe_eng = getattr(services, "execution", None) if services is not None else None
        md_eng = getattr(services, "market_data", None) if services is not None else None

        acct = (mt5_svc.get_account_info() if mt5_svc is not None else None) or {}
        health = (mt5_svc.health_check() if mt5_svc is not None else None) or {}
        if mt5_svc is not None and hasattr(mt5_svc, "positions_get"):
            open_pos = mt5_svc.positions_get() or []
        elif mt5_svc is not None and hasattr(mt5_svc, "get_open_positions"):
            open_pos = mt5_svc.get_open_positions() or []
        else:
            open_pos = []
        if mt5_svc is not None and hasattr(mt5_svc, "orders_get"):
            pending_ord = mt5_svc.orders_get() or []
        elif mt5_svc is not None and hasattr(mt5_svc, "get_open_orders"):
            pending_ord = mt5_svc.get_open_orders() or []
        else:
            pending_ord = []

        risk_cfg = risk_eng.settings.model_dump() if (risk_eng is not None and hasattr(risk_eng, "settings")) else {}
        exe_mode = exe_eng.settings.execution_mode.value if (exe_eng is not None and hasattr(exe_eng, "settings")) else "MT5_DEMO"
        allow_live = bool(exe_eng.settings.allow_live_execution) if (exe_eng is not None and hasattr(exe_eng, "settings")) else False

        discovered_count = 0
        if md_eng is not None:
            sym_reg = getattr(md_eng, "symbols", None) or getattr(md_eng, "registry", None)
            if sym_reg is not None and hasattr(sym_reg, "list_symbols"):
                try:
                    discovered_count = len(sym_reg.list_symbols())
                except Exception:
                    discovered_count = 0

        baseline = {
            "phase_id": CYCLE_13_PHASE_ID,
            "started_at_utc": now_iso,
            "execution_mode": exe_mode,
            "allow_live_execution": allow_live,
            "broker_connection": {
                "connected": bool(health.get("connected") or health.get("status") == "connected"),
                "status": health.get("status", "unknown"),
                "server": acct.get("server") or health.get("server"),
                "login": acct.get("login") or health.get("login"),
                "trade_mode": acct.get("trade_mode", 0),
            },
            "account_snapshot": {
                "currency": acct.get("currency", "USD"),
                "balance": acct.get("balance"),
                "equity": acct.get("equity"),
                "margin": acct.get("margin", 0.0),
                "margin_free": acct.get("margin_free"),
                "leverage": acct.get("leverage"),
                "open_positions_count": len(open_pos or []),
                "pending_orders_count": len(pending_ord or []),
            },
            "discovered_instruments_count": discovered_count,
            "risk_configuration": risk_cfg,
            "strategy_versions": {
                FROZEN_STRATEGY_ID: {
                    "symbol": "XAUUSD",
                    "timeframe": "H1",
                    "sha256": FROZEN_SHA256,
                    "params": FROZEN_PARAMS,
                    "status": "FROZEN_FORWARD_TEST",
                },
                "suspended_research_only": ["TF_01", "BR_01", "MR_01", "SC_01", "RV_01"],
            },
        }

        with self.sqlite.transaction() as conn:
            conn.execute(
                """
                INSERT INTO trading_phases (phase_id, status, started_at_utc, archived_at_utc, baseline_json, archive_summary_json, updated_at_utc)
                VALUES (?, ?, ?, NULL, ?, ?, ?)
                ON CONFLICT(phase_id) DO UPDATE SET
                    status = excluded.status,
                    baseline_json = excluded.baseline_json,
                    archive_summary_json = excluded.archive_summary_json,
                    updated_at_utc = excluded.updated_at_utc;
                """,
                (
                    CYCLE_13_PHASE_ID,
                    "ACTIVE",
                    now_iso,
                    json.dumps(baseline),
                    json.dumps(hist_summary),
                    now_iso,
                ),
            )
            conn.execute(
                """
                INSERT INTO trading_phases (phase_id, status, started_at_utc, archived_at_utc, baseline_json, archive_summary_json, updated_at_utc)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(phase_id) DO NOTHING;
                """,
                (
                    HISTORICAL_PHASE_ID,
                    "ARCHIVED",
                    "2026-01-01T00:00:00+00:00",
                    now_iso,
                    json.dumps({"phase_id": HISTORICAL_PHASE_ID}),
                    json.dumps(hist_summary),
                    now_iso,
                ),
            )

        return self.get_phase_row(CYCLE_13_PHASE_ID) or {}

    def get_phase_dashboard(self, services: Any = None) -> dict[str, Any]:
        """Return strictly separated Historical vs Cycle 13 performance + baseline."""
        phase_row = self.get_phase_row(CYCLE_13_PHASE_ID)
        if phase_row is None:
            phase_row = self.initialize_cycle_13(services)

        started_at = phase_row["started_at_utc"]
        started_dt = _parse_dt(started_at)

        all_trades = self._load_all_m19_trades()
        c13_trades: list[dict[str, Any]] = []
        hist_trades: list[dict[str, Any]] = []

        for t in all_trades:
            t_phase = t.get("phase_id")
            t_dt = _parse_dt(t.get("closed_at_utc") or t.get("opened_at_utc"))
            is_c13 = t_phase == CYCLE_13_PHASE_ID and (started_dt is None or t_dt is None or t_dt >= started_dt)
            if is_c13:
                c13_trades.append(t)
            else:
                hist_trades.append(t)

        # Floating P&L from live open positions tagged CYCLE_13_FRESH_DEMO
        exe_eng = getattr(services, "execution", None) if services is not None else None
        floating_c13 = 0.0
        if exe_eng is not None and hasattr(exe_eng, "positions"):
            for p in exe_eng.positions.values():
                if getattr(p, "phase_id", None) == CYCLE_13_PHASE_ID:
                    floating_c13 += float(getattr(p, "floating_pnl", 0.0) or 0.0)

        c13_perf = _compute_trade_metrics(c13_trades, floating_pnl=floating_c13)

        # Execution rejection rate & risk violations in Cycle 13 only (never count rejected as executed trades)
        all_orders = self._load_all_m19_orders()
        c13_orders = [o for o in all_orders if o.get("phase_id") == CYCLE_13_PHASE_ID]
        rej_orders = sum(1 for o in c13_orders if str(o.get("status", "")).upper() in ("REJECTED", "FAILED"))
        c13_perf["total_order_attempts"] = len(c13_orders)
        c13_perf["rejected_orders"] = rej_orders
        c13_perf["execution_rejection_rate_pct"] = (
            round((rej_orders / len(c13_orders)) * 100.0, 2) if c13_orders else 0.0
        )
        c13_perf["risk_limit_violations"] = self._load_risk_rejections(started_at)

        hist_perf = _compute_trade_metrics(hist_trades)
        broker_summary = self._load_broker_reconciled_summary()

        return {
            "active_phase_id": CYCLE_13_PHASE_ID,
            "baseline": phase_row["baseline"],
            "cycle_13_performance": c13_perf,
            "broker_reconciled_summary": broker_summary,
            "historical_phase": {
                "phase_id": HISTORICAL_PHASE_ID,
                "status": "ARCHIVED",
                "archived_at_utc": phase_row["baseline"].get("started_at_utc"),
                "performance": hist_perf,
            },
        }
