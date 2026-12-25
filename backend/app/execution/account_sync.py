"""Complete Read-Only MT5 Live Account Synchronization Engine (Account, Positions, Orders, Deals & History)."""

from __future__ import annotations

import asyncio
import json
import time
from datetime import UTC, datetime, timedelta
from typing import Any

from loguru import logger

_OVERLAP_MINUTES = 15
_FULL_RECONCILE_INTERVAL_SEC = 120.0
_STALE_THRESHOLD_SEC = 20.0


def _ts_to_iso(ts: Any) -> str:
    if isinstance(ts, (int, float)) and ts > 0:
        return datetime.fromtimestamp(float(ts), tz=UTC).isoformat()
    if isinstance(ts, datetime):
        return (ts if ts.tzinfo else ts.replace(tzinfo=UTC)).isoformat()
    if isinstance(ts, str) and ts.strip():
        return ts
    return datetime.now(UTC).isoformat()


def _to_dict(obj: Any) -> dict[str, Any]:
    if isinstance(obj, dict):
        return dict(obj)
    if hasattr(obj, "_asdict"):
        return dict(obj._asdict())
    return {k: getattr(obj, k) for k in dir(obj) if not k.startswith("_") and not callable(getattr(obj, k))}


def _ensure_sync_tables(sqlite: Any) -> None:
    if sqlite is None:
        return
    with sqlite.transaction() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS mt5_sync_state (
                account_login INTEGER PRIMARY KEY,
                broker_server TEXT NOT NULL,
                last_sync_utc TEXT,
                last_full_reconcile_utc TEXT,
                last_deal_time_utc TEXT,
                last_deal_ticket INTEGER DEFAULT 0,
                last_order_time_utc TEXT,
                last_order_ticket INTEGER DEFAULT 0,
                sync_status TEXT NOT NULL DEFAULT 'DISCONNECTED',
                last_error TEXT,
                total_deals_synced INTEGER DEFAULT 0,
                total_orders_synced INTEGER DEFAULT 0,
                updated_at_utc TEXT NOT NULL
            );
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS mt5_account_snapshots (
                account_login INTEGER PRIMARY KEY,
                server TEXT NOT NULL,
                currency TEXT NOT NULL,
                balance REAL NOT NULL,
                equity REAL NOT NULL,
                margin REAL NOT NULL,
                margin_free REAL NOT NULL,
                margin_level REAL NOT NULL,
                floating_pnl REAL NOT NULL,
                realized_pnl REAL NOT NULL,
                leverage INTEGER NOT NULL,
                trade_mode TEXT NOT NULL,
                connected INTEGER NOT NULL,
                synced_at_utc TEXT NOT NULL,
                payload_json TEXT NOT NULL
            );
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS mt5_synced_positions (
                account_login INTEGER NOT NULL,
                position_ticket INTEGER NOT NULL,
                symbol TEXT NOT NULL,
                direction TEXT NOT NULL,
                volume REAL NOT NULL,
                entry_price REAL NOT NULL,
                current_price REAL NOT NULL,
                sl REAL,
                tp REAL,
                floating_pnl REAL NOT NULL,
                swap REAL NOT NULL,
                commission REAL NOT NULL DEFAULT 0.0,
                magic INTEGER DEFAULT 0,
                strategy_id TEXT,
                opened_at_utc TEXT NOT NULL,
                updated_at_utc TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                PRIMARY KEY (account_login, position_ticket)
            );
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS mt5_synced_pending_orders (
                account_login INTEGER NOT NULL,
                order_ticket INTEGER NOT NULL,
                symbol TEXT NOT NULL,
                order_type TEXT NOT NULL,
                volume REAL NOT NULL,
                price REAL NOT NULL,
                sl REAL,
                tp REAL,
                state TEXT NOT NULL,
                setup_time_utc TEXT NOT NULL,
                updated_at_utc TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                PRIMARY KEY (account_login, order_ticket)
            );
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS mt5_synced_deals (
                account_login INTEGER NOT NULL,
                deal_ticket INTEGER NOT NULL,
                order_ticket INTEGER DEFAULT 0,
                position_id INTEGER DEFAULT 0,
                symbol TEXT NOT NULL,
                deal_type INTEGER NOT NULL,
                entry_flag INTEGER NOT NULL,
                volume REAL NOT NULL,
                price REAL NOT NULL,
                profit REAL NOT NULL,
                commission REAL NOT NULL,
                swap REAL NOT NULL,
                fee REAL NOT NULL DEFAULT 0.0,
                magic INTEGER DEFAULT 0,
                comment TEXT,
                deal_time_utc TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                PRIMARY KEY (account_login, deal_ticket)
            );
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS mt5_synced_history_orders (
                account_login INTEGER NOT NULL,
                order_ticket INTEGER NOT NULL,
                position_id INTEGER DEFAULT 0,
                symbol TEXT NOT NULL,
                order_type INTEGER NOT NULL,
                volume_initial REAL NOT NULL,
                volume_current REAL NOT NULL,
                price_open REAL NOT NULL,
                sl REAL,
                tp REAL,
                state INTEGER NOT NULL,
                setup_time_utc TEXT NOT NULL,
                done_time_utc TEXT,
                magic INTEGER DEFAULT 0,
                comment TEXT,
                payload_json TEXT NOT NULL,
                PRIMARY KEY (account_login, order_ticket)
            );
            """
        )


def _group_deals_into_positions(
    deals: list[dict[str, Any]],
    history_orders: list[dict[str, Any]] | None = None,
    m19_by_ticket: dict[int, dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Group raw MT5 deals into position-level trade summaries (no duplicated P&L) + balance operations."""
    balance_ops: list[dict[str, Any]] = []
    by_pos: dict[int, list[dict[str, Any]]] = {}
    for d in deals:
        dtype = int(d.get("deal_type", d.get("type", 0)) or 0)
        pid = int(d.get("position_id", 0) or 0)
        if dtype == 2 or pid == 0:
            balance_ops.append(d)
            continue
        by_pos.setdefault(pid, []).append(d)

    # Index history orders by position_id and order_ticket for SL/TP & order metadata
    orders_by_pos: dict[int, list[dict[str, Any]]] = {}
    orders_by_tkt: dict[int, dict[str, Any]] = {}
    for ho in history_orders or []:
        otkt = int(ho.get("order_ticket", ho.get("ticket", 0)) or 0)
        pid = int(ho.get("position_id", 0) or 0)
        if otkt > 0:
            orders_by_tkt[otkt] = ho
        if pid > 0:
            orders_by_pos.setdefault(pid, []).append(ho)

    grouped: list[dict[str, Any]] = []
    for pid, pdeals in by_pos.items():
        pdeals.sort(key=lambda x: (x.get("deal_time_utc", ""), int(x.get("deal_ticket", 0))))
        in_deals = [x for x in pdeals if int(x.get("entry_flag", x.get("entry", 0))) in (0, 2)]
        out_deals = [x for x in pdeals if int(x.get("entry_flag", x.get("entry", 0))) in (1, 2, 3)]
        first = in_deals[0] if in_deals else pdeals[0]
        last = out_deals[-1] if out_deals else pdeals[-1]

        dtype = int(first.get("deal_type", 0))
        direction = "BUY" if dtype == 0 else ("SELL" if dtype == 1 else f"TYPE_{dtype}")
        entry_vol = round(sum(float(x.get("volume", 0.0) or 0.0) for x in in_deals), 4)
        exit_vol = round(sum(float(x.get("volume", 0.0) or 0.0) for x in out_deals), 4)
        gross_profit = round(sum(float(x.get("profit", 0.0) or 0.0) for x in pdeals), 2)
        commission = round(sum(float(x.get("commission", 0.0) or 0.0) for x in pdeals), 2)
        swap = round(sum(float(x.get("swap", 0.0) or 0.0) for x in pdeals), 2)
        fee = round(sum(float(x.get("fee", 0.0) or 0.0) for x in pdeals), 2)
        net_pnl = round(gross_profit + commission + swap + fee, 2)
        status = "CLOSED" if (out_deals and exit_vol >= max(entry_vol - 1e-6, 0.0)) else ("PARTIAL" if out_deals else "OPEN")

        # SL/TP from broker history orders if present (never fabricate as 0)
        pos_orders = orders_by_pos.get(pid, [])
        sl_val = next((float(o["sl"]) for o in pos_orders if o.get("sl") and float(o["sl"]) > 0), None)
        tp_val = next((float(o["tp"]) for o in pos_orders if o.get("tp") and float(o["tp"]) > 0), None)
        deal_tickets = [int(x.get("deal_ticket", 0) or 0) for x in pdeals if int(x.get("deal_ticket", 0) or 0) > 0]
        order_tickets = sorted({int(x.get("order_ticket", 0) or 0) for x in pdeals if int(x.get("order_ticket", 0) or 0) > 0})

        m19 = (m19_by_ticket or {}).get(pid)
        magic = int(first.get("magic", 0) or 0)
        strategy_id = (m19.get("strategy_id") if m19 else None) or None
        execution_source = "APP_M19" if m19 else ("MT5_EA" if magic > 0 else "MT5_MANUAL")

        grouped.append(
            {
                "position_id": pid,
                "deal_ticket": deal_tickets[0] if deal_tickets else None,
                "deal_tickets": deal_tickets,
                "order_ticket": order_tickets[0] if order_tickets else None,
                "order_tickets": order_tickets,
                "symbol": first.get("symbol", ""),
                "direction": direction,
                "entry_volume": entry_vol,
                "closed_volume": exit_vol,
                "entry_price": float(first.get("price", 0.0) or 0.0),
                "exit_price": float(last.get("price", 0.0) or 0.0) if out_deals else None,
                "stop_loss": sl_val,
                "take_profit": tp_val,
                "gross_profit": gross_profit,
                "commission": commission,
                "swap": swap,
                "fee": fee,
                "net_pnl": net_pnl,
                "deals_count": len(pdeals),
                "deals": pdeals,
                "magic": magic,
                "strategy_id": strategy_id,
                "execution_source": execution_source,
                "comment": first.get("comment") or last.get("comment") or "",
                "opened_at_utc": first.get("deal_time_utc"),
                "closed_at_utc": last.get("deal_time_utc") if out_deals else None,
                "status": status,
            }
        )

    grouped.sort(key=lambda x: str(x.get("closed_at_utc") or x.get("opened_at_utc") or ""), reverse=True)
    balance_ops.sort(key=lambda x: str(x.get("deal_time_utc") or ""), reverse=True)
    return grouped, balance_ops


def _build_sync_analytics(grouped: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute unified symbol, direction, strategy, and daily/weekly/monthly reports from synchronized MT5 positions."""
    def _agg(rows: list[dict[str, Any]], key_fn: Any, key_name: str) -> list[dict[str, Any]]:
        buckets: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            k = str(key_fn(r))
            buckets.setdefault(k, []).append(r)
        out = []
        for k, grp in sorted(buckets.items()):
            nets = [float(x.get("net_pnl", 0.0) or 0.0) for x in grp]
            wins = sum(1 for n in nets if n > 0)
            losses = sum(1 for n in nets if n < 0)
            out.append({
                key_name: k,
                "trades": len(grp),
                "wins": wins,
                "losses": losses,
                "win_rate_pct": round((wins / len(grp)) * 100.0, 2) if grp else 0.0,
                "gross_profit": round(sum(float(x.get("gross_profit", 0.0) or 0.0) for x in grp), 2),
                "commission": round(sum(float(x.get("commission", 0.0) or 0.0) for x in grp), 2),
                "swap": round(sum(float(x.get("swap", 0.0) or 0.0) for x in grp), 2),
                "net_pnl": round(sum(nets), 2),
            })
        return out

    def _day(r: dict[str, Any]) -> str:
        return str(r.get("closed_at_utc") or r.get("opened_at_utc") or "")[:10] or "UNKNOWN"

    def _week(r: dict[str, Any]) -> str:
        s = _day(r)
        try:
            iso = datetime.fromisoformat(s).isocalendar()
            return f"{iso.year}-W{iso.week:02d}"
        except Exception:
            return "UNKNOWN"

    def _month(r: dict[str, Any]) -> str:
        return str(r.get("closed_at_utc") or r.get("opened_at_utc") or "")[:7] or "UNKNOWN"

    return {
        "by_symbol": _agg(grouped, lambda r: r.get("symbol") or "UNKNOWN", "symbol"),
        "by_direction": _agg(grouped, lambda r: r.get("direction") or "UNKNOWN", "direction"),
        "by_strategy": _agg(grouped, lambda r: r.get("strategy_id") or r.get("execution_source") or "MT5_MANUAL", "strategy_id"),
        "daily_reports": _agg(grouped, _day, "period"),
        "weekly_reports": _agg(grouped, _week, "period"),
        "monthly_reports": _agg(grouped, _month, "period"),
    }


class MT5AccountSyncEngine:
    """Read-only incremental + full MT5 account synchronizer with SQLite persistence & real-time state."""

    def __init__(self, mt5_svc: Any, sqlite_store: Any) -> None:
        self.mt5 = mt5_svc
        self.sqlite = sqlite_store
        _ensure_sync_tables(self.sqlite)
        self._last_full_ts = 0.0
        self._last_latency_ms = 0.0
        self._sync_in_progress = False
        self._task: asyncio.Task[Any] | None = None

    async def start_background(self, interval_seconds: float = 5.0) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._loop(interval_seconds))

    async def stop_background(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()

    async def _loop(self, interval_seconds: float) -> None:
        while True:
            try:
                self.sync_once(force_full=False)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("MT5AccountSyncEngine loop error: {}", exc)
            await asyncio.sleep(max(2.0, interval_seconds))

    def sync_once(self, *, force_full: bool = False) -> dict[str, Any]:
        """Synchronize live account, positions, pending orders, and incremental/full MT5 history."""
        _ensure_sync_tables(self.sqlite)
        t0 = time.perf_counter()
        now_dt = datetime.now(UTC)
        now_iso = now_dt.isoformat()
        self._sync_in_progress = True

        try:
            health = (self.mt5.health_check() if self.mt5 is not None else None) or {}
            acct = (self.mt5.get_account_info() if self.mt5 is not None else None) or {}
            connected = bool(health.get("status") == "connected" and acct.get("login"))

            if not connected:
                login = int(acct.get("login") or health.get("login") or 0)
                server = str(acct.get("server") or health.get("server") or "MT5")
                with self.sqlite.transaction() as conn:
                    if login > 0:
                        conn.execute(
                            """
                            INSERT INTO mt5_sync_state (account_login, broker_server, sync_status, last_error, updated_at_utc)
                            VALUES (?, ?, 'DISCONNECTED', 'MT5 terminal disconnected', ?)
                            ON CONFLICT(account_login) DO UPDATE SET
                                sync_status = 'DISCONNECTED',
                                last_error = 'MT5 terminal disconnected',
                                updated_at_utc = excluded.updated_at_utc;
                            """,
                            (login, server, now_iso),
                        )
                    else:
                        conn.execute(
                            """
                            UPDATE mt5_sync_state
                            SET sync_status = 'DISCONNECTED',
                                last_error = 'MT5 terminal disconnected',
                                updated_at_utc = ?;
                            """,
                            (now_iso,),
                        )
                self._last_latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                return {"status": "DISCONNECTED", "connected": False, "latency_ms": self._last_latency_ms}

            login = int(acct["login"])
            server = str(acct.get("server") or "MetaQuotes-Demo")

            # Determine sync window (full vs incremental with 15-min overlap)
            conn = self.sqlite._connect()
            try:
                st_row = conn.execute("SELECT * FROM mt5_sync_state WHERE account_login = ?;", (login,)).fetchone()
            finally:
                conn.close()

            do_full = force_full or st_row is None or (time.monotonic() - self._last_full_ts) >= _FULL_RECONCILE_INTERVAL_SEC
            if do_full:
                dt_from = datetime(2020, 1, 1, tzinfo=UTC)
            else:
                last_dt_str = st_row["last_deal_time_utc"] if st_row else None
                try:
                    dt_from = datetime.fromisoformat(str(last_dt_str)) - timedelta(minutes=_OVERLAP_MINUTES) if last_dt_str else datetime(2020, 1, 1, tzinfo=UTC)
                except Exception:
                    dt_from = datetime(2020, 1, 1, tzinfo=UTC)
            dt_to = now_dt + timedelta(days=1)

            # 1. Fetch live MT5 positions & pending orders
            raw_positions = [_to_dict(p) for p in (self.mt5.positions_get() or [])]
            raw_orders = [_to_dict(o) for o in (self.mt5.orders_get() or [])]

            # 2. Fetch history deals & history orders (safe 180-day chunked pagination on full sync)
            raw_deals: list[dict[str, Any]] = []
            raw_horders: list[dict[str, Any]] = []
            if do_full:
                seen_dtkt: set[int] = set()
                seen_otkt: set[int] = set()
                cur_start = dt_from
                while cur_start < dt_to:
                    cur_end = min(dt_to, cur_start + timedelta(days=180))
                    for d in (self.mt5.history_deals_get(cur_start, cur_end) or []):
                        dd = _to_dict(d)
                        tkt = int(dd.get("ticket", 0) or 0)
                        if tkt > 0 and tkt not in seen_dtkt:
                            seen_dtkt.add(tkt)
                            raw_deals.append(dd)
                    if hasattr(self.mt5, "history_orders_get"):
                        for ho in (self.mt5.history_orders_get(cur_start, cur_end) or []):
                            hod = _to_dict(ho)
                            otkt = int(hod.get("ticket", 0) or 0)
                            if otkt > 0 and otkt not in seen_otkt:
                                seen_otkt.add(otkt)
                                raw_horders.append(hod)
                    cur_start = cur_end
            else:
                raw_deals = [_to_dict(d) for d in (self.mt5.history_deals_get(dt_from, dt_to) or [])]
                if hasattr(self.mt5, "history_orders_get"):
                    raw_horders = [_to_dict(ho) for ho in (self.mt5.history_orders_get(dt_from, dt_to) or [])]

            # 3. Persist atomically with deduplication
            with self.sqlite.transaction() as wconn:
                # Replace current live open positions & pending orders for this login cleanly
                wconn.execute("DELETE FROM mt5_synced_positions WHERE account_login = ?;", (login,))
                for p in raw_positions:
                    tkt = int(p.get("ticket", 0) or 0)
                    if tkt <= 0:
                        continue
                    ptype = int(p.get("type", 0) or 0)
                    wconn.execute(
                        """
                        INSERT INTO mt5_synced_positions
                        (account_login, position_ticket, symbol, direction, volume, entry_price, current_price, sl, tp, floating_pnl, swap, commission, magic, strategy_id, opened_at_utc, updated_at_utc, payload_json)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                        """,
                        (
                            login,
                            tkt,
                            str(p.get("symbol", "")),
                            "BUY" if ptype == 0 else "SELL",
                            float(p.get("volume", 0.0) or 0.0),
                            float(p.get("price_open", 0.0) or 0.0),
                            float(p.get("price_current", 0.0) or 0.0),
                            float(p["sl"]) if float(p.get("sl", 0.0) or 0.0) > 0 else None,
                            float(p["tp"]) if float(p.get("tp", 0.0) or 0.0) > 0 else None,
                            float(p.get("profit", 0.0) or 0.0),
                            float(p.get("swap", 0.0) or 0.0),
                            float(p.get("commission", 0.0) or 0.0),
                            int(p.get("magic", 0) or 0),
                            str(p.get("comment") or "") or None,
                            _ts_to_iso(p.get("time")),
                            now_iso,
                            json.dumps(p, default=str),
                        ),
                    )

                wconn.execute("DELETE FROM mt5_synced_pending_orders WHERE account_login = ?;", (login,))
                for o in raw_orders:
                    otkt = int(o.get("ticket", 0) or 0)
                    if otkt <= 0:
                        continue
                    wconn.execute(
                        """
                        INSERT INTO mt5_synced_pending_orders
                        (account_login, order_ticket, symbol, order_type, volume, price, sl, tp, state, setup_time_utc, updated_at_utc, payload_json)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                        """,
                        (
                            login,
                            otkt,
                            str(o.get("symbol", "")),
                            str(o.get("type", "")),
                            float(o.get("volume_current", o.get("volume_initial", 0.0)) or 0.0),
                            float(o.get("price_open", 0.0) or 0.0),
                            float(o["sl"]) if float(o.get("sl", 0.0) or 0.0) > 0 else None,
                            float(o["tp"]) if float(o.get("tp", 0.0) or 0.0) > 0 else None,
                            str(o.get("state", "")),
                            _ts_to_iso(o.get("time_setup")),
                            now_iso,
                            json.dumps(o, default=str),
                        ),
                    )

                # Upsert deals (never delete historical deals!)
                max_deal_iso = st_row["last_deal_time_utc"] if st_row else None
                max_deal_tkt = int(st_row["last_deal_ticket"] or 0) if st_row else 0
                for d in raw_deals:
                    dtkt = int(d.get("ticket", 0) or 0)
                    if dtkt <= 0:
                        continue
                    d_iso = _ts_to_iso(d.get("time"))
                    if max_deal_iso is None or d_iso > max_deal_iso:
                        max_deal_iso = d_iso
                    if dtkt > max_deal_tkt:
                        max_deal_tkt = dtkt
                    wconn.execute(
                        """
                        INSERT INTO mt5_synced_deals
                        (account_login, deal_ticket, order_ticket, position_id, symbol, deal_type, entry_flag, volume, price, profit, commission, swap, fee, magic, comment, deal_time_utc, payload_json)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(account_login, deal_ticket) DO UPDATE SET
                            profit = excluded.profit,
                            commission = excluded.commission,
                            swap = excluded.swap,
                            fee = excluded.fee,
                            comment = excluded.comment,
                            payload_json = excluded.payload_json;
                        """,
                        (
                            login,
                            dtkt,
                            int(d.get("order", 0) or 0),
                            int(d.get("position_id", 0) or 0),
                            str(d.get("symbol", "")),
                            int(d.get("type", 0) or 0),
                            int(d.get("entry", 0) or 0),
                            float(d.get("volume", 0.0) or 0.0),
                            float(d.get("price", 0.0) or 0.0),
                            float(d.get("profit", 0.0) or 0.0),
                            float(d.get("commission", 0.0) or 0.0),
                            float(d.get("swap", 0.0) or 0.0),
                            float(d.get("fee", 0.0) or 0.0),
                            int(d.get("magic", 0) or 0),
                            str(d.get("comment") or ""),
                            d_iso,
                            json.dumps(d, default=str),
                        ),
                    )

                # Upsert history orders
                max_ord_iso = st_row["last_order_time_utc"] if st_row else None
                max_ord_tkt = int(st_row["last_order_ticket"] or 0) if st_row else 0
                for ho in raw_horders:
                    htkt = int(ho.get("ticket", 0) or 0)
                    if htkt <= 0:
                        continue
                    s_iso = _ts_to_iso(ho.get("time_setup"))
                    done_iso = _ts_to_iso(ho.get("time_done")) if ho.get("time_done") else None
                    if max_ord_iso is None or s_iso > max_ord_iso:
                        max_ord_iso = s_iso
                    if htkt > max_ord_tkt:
                        max_ord_tkt = htkt
                    wconn.execute(
                        """
                        INSERT INTO mt5_synced_history_orders
                        (account_login, order_ticket, position_id, symbol, order_type, volume_initial, volume_current, price_open, sl, tp, state, setup_time_utc, done_time_utc, magic, comment, payload_json)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(account_login, order_ticket) DO UPDATE SET
                            state = excluded.state,
                            volume_current = excluded.volume_current,
                            done_time_utc = excluded.done_time_utc,
                            payload_json = excluded.payload_json;
                        """,
                        (
                            login,
                            htkt,
                            int(ho.get("position_id", 0) or 0),
                            str(ho.get("symbol", "")),
                            int(ho.get("type", 0) or 0),
                            float(ho.get("volume_initial", 0.0) or 0.0),
                            float(ho.get("volume_current", 0.0) or 0.0),
                            float(ho.get("price_open", 0.0) or 0.0),
                            float(ho["sl"]) if float(ho.get("sl", 0.0) or 0.0) > 0 else None,
                            float(ho["tp"]) if float(ho.get("tp", 0.0) or 0.0) > 0 else None,
                            int(ho.get("state", 0) or 0),
                            s_iso,
                            done_iso,
                            int(ho.get("magic", 0) or 0),
                            str(ho.get("comment") or ""),
                            json.dumps(ho, default=str),
                        ),
                    )

                total_deals = wconn.execute("SELECT COUNT(*) FROM mt5_synced_deals WHERE account_login = ?;", (login,)).fetchone()[0]
                total_hords = wconn.execute("SELECT COUNT(*) FROM mt5_synced_history_orders WHERE account_login = ?;", (login,)).fetchone()[0]
                realized_trading_pnl = round(
                    float(
                        wconn.execute(
                            "SELECT COALESCE(SUM(profit + commission + swap + fee), 0.0) FROM mt5_synced_deals WHERE account_login = ? AND deal_type != 2;",
                            (login,),
                        ).fetchone()[0]
                    ),
                    2,
                )

                wconn.execute(
                    """
                    INSERT INTO mt5_account_snapshots
                    (account_login, server, currency, balance, equity, margin, margin_free, margin_level, floating_pnl, realized_pnl, leverage, trade_mode, connected, synced_at_utc, payload_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                    ON CONFLICT(account_login) DO UPDATE SET
                        server = excluded.server,
                        balance = excluded.balance,
                        equity = excluded.equity,
                        margin = excluded.margin,
                        margin_free = excluded.margin_free,
                        margin_level = excluded.margin_level,
                        floating_pnl = excluded.floating_pnl,
                        realized_pnl = excluded.realized_pnl,
                        leverage = excluded.leverage,
                        trade_mode = excluded.trade_mode,
                        connected = 1,
                        synced_at_utc = excluded.synced_at_utc,
                        payload_json = excluded.payload_json;
                    """,
                    (
                        login,
                        server,
                        str(acct.get("currency", "USD")),
                        float(acct.get("balance", 0.0) or 0.0),
                        float(acct.get("equity", 0.0) or 0.0),
                        float(acct.get("margin", 0.0) or 0.0),
                        float(acct.get("margin_free", 0.0) or 0.0),
                        float(acct.get("margin_level", 0.0) or 0.0),
                        float(acct.get("profit", 0.0) or 0.0),
                        realized_trading_pnl,
                        int(acct.get("leverage", 100) or 100),
                        str(acct.get("trade_mode", "DEMO")),
                        now_iso,
                        json.dumps(acct, default=str),
                    ),
                )

                full_ts = now_iso if do_full else (st_row["last_full_reconcile_utc"] if st_row else now_iso)
                wconn.execute(
                    """
                    INSERT INTO mt5_sync_state
                    (account_login, broker_server, last_sync_utc, last_full_reconcile_utc, last_deal_time_utc, last_deal_ticket, last_order_time_utc, last_order_ticket, sync_status, last_error, total_deals_synced, total_orders_synced, updated_at_utc)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'SYNCED', NULL, ?, ?, ?)
                    ON CONFLICT(account_login) DO UPDATE SET
                        broker_server = excluded.broker_server,
                        last_sync_utc = excluded.last_sync_utc,
                        last_full_reconcile_utc = excluded.last_full_reconcile_utc,
                        last_deal_time_utc = excluded.last_deal_time_utc,
                        last_deal_ticket = excluded.last_deal_ticket,
                        last_order_time_utc = excluded.last_order_time_utc,
                        last_order_ticket = excluded.last_order_ticket,
                        sync_status = 'SYNCED',
                        last_error = NULL,
                        total_deals_synced = excluded.total_deals_synced,
                        total_orders_synced = excluded.total_orders_synced,
                        updated_at_utc = excluded.updated_at_utc;
                    """,
                    (
                        login,
                        server,
                        now_iso,
                        full_ts,
                        max_deal_iso,
                        max_deal_tkt,
                        max_ord_iso,
                        max_ord_tkt,
                        total_deals,
                        total_hords,
                        now_iso,
                    ),
                )

            if do_full:
                self._last_full_ts = time.monotonic()
            self._last_latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            return {
                "status": "SYNCED",
                "connected": True,
                "account_login": login,
                "full_sync": do_full,
                "deals_fetched": len(raw_deals),
                "history_orders_fetched": len(raw_horders),
                "open_positions": len(raw_positions),
                "pending_orders": len(raw_orders),
                "latency_ms": self._last_latency_ms,
            }
        except Exception as exc:
            self._last_latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            return {"status": "SYNC ERROR", "connected": False, "error": str(exc), "latency_ms": self._last_latency_ms}
        finally:
            self._sync_in_progress = False

    def get_snapshot(
        self,
        *,
        symbol: str | None = None,
        direction: str | None = None,
        status: str | None = None,
        pnl_filter: str | None = None,
        strategy_id: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        services: Any = None,
    ) -> dict[str, Any]:
        """Return all 4 separated views + live account + sync status indicators."""
        _ensure_sync_tables(self.sqlite)
        conn = self.sqlite._connect()
        try:
            st_row = conn.execute("SELECT * FROM mt5_sync_state ORDER BY updated_at_utc DESC LIMIT 1;").fetchone()
            acct_row = conn.execute("SELECT * FROM mt5_account_snapshots ORDER BY synced_at_utc DESC LIMIT 1;").fetchone()
            login = int(st_row["account_login"]) if st_row else (int(acct_row["account_login"]) if acct_row else 0)

            positions = [
                dict(r)
                for r in conn.execute(
                    "SELECT account_login, position_ticket, symbol, direction, volume, entry_price, current_price, sl, tp, floating_pnl, swap, commission, magic, strategy_id, opened_at_utc, updated_at_utc FROM mt5_synced_positions WHERE account_login = ? ORDER BY opened_at_utc DESC;",
                    (login,),
                ).fetchall()
            ]
            pending = [
                dict(r)
                for r in conn.execute(
                    "SELECT account_login, order_ticket, symbol, order_type, volume, price, sl, tp, state, setup_time_utc, updated_at_utc FROM mt5_synced_pending_orders WHERE account_login = ? ORDER BY setup_time_utc DESC;",
                    (login,),
                ).fetchall()
            ]
            raw_deals = [
                dict(r)
                for r in conn.execute(
                    "SELECT account_login, deal_ticket, order_ticket, position_id, symbol, deal_type, entry_flag, volume, price, profit, commission, swap, fee, magic, comment, deal_time_utc FROM mt5_synced_deals WHERE account_login = ? ORDER BY deal_time_utc DESC;",
                    (login,),
                ).fetchall()
            ]
            h_orders = [
                dict(r)
                for r in conn.execute(
                    "SELECT account_login, order_ticket, position_id, symbol, order_type, volume_initial, volume_current, price_open, sl, tp, state, setup_time_utc, done_time_utc, magic, comment FROM mt5_synced_history_orders WHERE account_login = ? ORDER BY setup_time_utc DESC;",
                    (login,),
                ).fetchall()
            ]
            m19_by_ticket: dict[int, dict[str, Any]] = {}
            try:
                for mr in conn.execute("SELECT payload_json FROM m19_trades;").fetchall():
                    md = json.loads(mr[0])
                    pt = int(md.get("position_ticket", 0) or 0)
                    if pt > 0:
                        m19_by_ticket[pt] = md
            except Exception:
                pass
        finally:
            conn.close()

        grouped_positions, balance_ops = _group_deals_into_positions(raw_deals, h_orders, m19_by_ticket)

        # Apply optional filters ONLY to Complete Account History view (never restrict underlying sync!)
        def _match(row: dict[str, Any], time_key: str) -> bool:
            if symbol and str(row.get("symbol", "")).upper() != symbol.strip().upper():
                return False
            if direction and str(row.get("direction", "")).upper() != direction.strip().upper():
                return False
            if status and status.upper() != "ALL" and str(row.get("status", "")).upper() != status.strip().upper():
                return False
            if strategy_id and str(row.get("strategy_id") or row.get("execution_source") or "").upper() != strategy_id.strip().upper():
                return False
            if pnl_filter and pnl_filter.upper() != "ALL":
                net = float(row.get("net_pnl", row.get("profit", 0.0)) or 0.0)
                pf = pnl_filter.upper()
                if pf == "PROFIT" and net <= 0:
                    return False
                if pf == "LOSS" and net >= 0:
                    return False
                if pf == "BREAKEVEN" and abs(net) > 1e-6:
                    return False
            tval = str(row.get(time_key) or "")
            if date_from and tval and tval < date_from:
                return False
            if date_to and tval and tval > date_to + "T23:59:59":
                return False
            return True

        filtered_grouped = [g for g in grouped_positions if _match(g, "closed_at_utc")]
        filtered_deals = [d for d in raw_deals if _match(d, "deal_time_utc")]
        analytics = _build_sync_analytics(grouped_positions)

        # Determine exact data-freshness / connection status indicator
        sync_status = str(st_row["sync_status"]) if st_row else "DISCONNECTED"
        last_sync_utc = str(st_row["last_sync_utc"]) if st_row and st_row["last_sync_utc"] else None
        if self._sync_in_progress:
            sync_status = "SYNCING"
        elif sync_status == "SYNCED" and last_sync_utc:
            try:
                age = (datetime.now(UTC) - datetime.fromisoformat(last_sync_utc)).total_seconds()
                if age > _STALE_THRESHOLD_SEC:
                    sync_status = "STALE DATA"
            except Exception:
                pass

        c13_dash = None
        if services is not None and getattr(services, "sqlite", None) is not None:
            try:
                from app.execution.phase_manager import TradingPhaseManager
                c13_dash = TradingPhaseManager(services.sqlite).get_phase_dashboard(services)
            except Exception:
                c13_dash = None

        return {
            "sync_state": {
                "status": sync_status,
                "connected": sync_status in ("SYNCED", "SYNCING", "CONNECTED"),
                "account_login": login,
                "broker_server": st_row["broker_server"] if st_row else None,
                "last_sync_utc": last_sync_utc,
                "last_full_reconcile_utc": st_row["last_full_reconcile_utc"] if st_row else None,
                "last_error": st_row["last_error"] if st_row else None,
                "latency_ms": self._last_latency_ms,
                "total_deals_synced": len(raw_deals),
                "total_history_orders_synced": len(h_orders),
                "total_grouped_positions": len(grouped_positions),
                "balance_operations_count": len(balance_ops),
            },
            "account": dict(acct_row) if acct_row else None,
            "views": {
                "complete_account_history": {
                    "grouped_positions": filtered_grouped,
                    "raw_deals": filtered_deals,
                    "history_orders": h_orders,
                    "balance_operations": balance_ops,
                    "analytics": analytics,
                },
                "cycle_13_strategy_history": c13_dash,
                "open_positions": positions,
                "pending_orders": pending,
            },
        }
