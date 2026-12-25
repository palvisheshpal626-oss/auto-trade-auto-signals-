"use client";

import { useCallback, useEffect, useState } from "react";
import { getApiBaseUrl } from "@/lib/api";
import { PnLValue, TradeDirectionBadge } from "@/components/SemanticValue";

interface AnalyticsPayload {
  by_symbol?: Array<Record<string, unknown>>;
  by_direction?: Array<Record<string, unknown>>;
  by_strategy?: Array<Record<string, unknown>>;
  daily_reports?: Array<Record<string, unknown>>;
  weekly_reports?: Array<Record<string, unknown>>;
  monthly_reports?: Array<Record<string, unknown>>;
}

interface SyncSnapshot {
  sync_state: {
    status: string;
    connected: boolean;
    account_login?: number;
    broker_server?: string | null;
    last_sync_utc?: string | null;
    last_full_reconcile_utc?: string | null;
    last_error?: string | null;
    latency_ms?: number;
    total_deals_synced: number;
    total_history_orders_synced: number;
    total_grouped_positions: number;
    balance_operations_count: number;
  };
  account?: {
    account_login: number;
    server: string;
    currency: string;
    balance: number;
    equity: number;
    margin: number;
    margin_free: number;
    margin_level: number;
    floating_pnl: number;
    realized_pnl: number;
    leverage: number;
    trade_mode: string;
    connected: number;
    synced_at_utc: string;
  } | null;
  views: {
    complete_account_history: {
      grouped_positions: Array<Record<string, unknown>>;
      raw_deals: Array<Record<string, unknown>>;
      history_orders: Array<Record<string, unknown>>;
      balance_operations: Array<Record<string, unknown>>;
      analytics?: AnalyticsPayload;
    };
    cycle_13_strategy_history?: Record<string, unknown> | null;
    open_positions: Array<Record<string, unknown>>;
    pending_orders: Array<Record<string, unknown>>;
  };
}

type SyncTab =
  | "COMPLETE_MT5_ACCOUNT_HISTORY"
  | "CYCLE_13_STRATEGY_HISTORY"
  | "CURRENT_OPEN_POSITIONS"
  | "CURRENT_PENDING_ORDERS";

type HistorySubView = "POSITIONS" | "SYMBOL" | "DIRECTION" | "PERIODS" | "STRATEGY" | "DEALS" | "ORDERS";

const STATUS_BADGE: Record<string, string> = {
  SYNCED: "border-emerald-500/40 bg-emerald-500/15 text-emerald-300",
  CONNECTED: "border-emerald-500/40 bg-emerald-500/15 text-emerald-300",
  SYNCING: "border-cyan-500/40 bg-cyan-500/15 text-cyan-300",
  "STALE DATA": "border-amber-500/40 bg-amber-500/15 text-amber-300",
  DISCONNECTED: "border-rose-500/40 bg-rose-500/15 text-rose-300",
  "SYNC ERROR": "border-rose-500/40 bg-rose-500/15 text-rose-300",
};

export function MT5LiveAccountSyncPanel() {
  const baseUrl = getApiBaseUrl();
  const [snap, setSnap] = useState<SyncSnapshot | null>(null);
  const [tab, setTab] = useState<SyncTab>("COMPLETE_MT5_ACCOUNT_HISTORY");
  const [subView, setSubView] = useState<HistorySubView>("POSITIONS");
  const [symFilter, setSymFilter] = useState("");
  const [dirFilter, setDirFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [pnlFilter, setPnlFilter] = useState("ALL");
  const [stratFilter, setStratFilter] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [syncingNow, setSyncingNow] = useState(false);
  const [selectedTrade, setSelectedTrade] = useState<Record<string, unknown> | null>(null);

  const fetchSnapshot = useCallback(async () => {
    try {
      const qs = new URLSearchParams();
      if (symFilter.trim()) qs.set("symbol", symFilter.trim().toUpperCase());
      if (dirFilter) qs.set("direction", dirFilter);
      if (statusFilter && statusFilter !== "ALL") qs.set("status", statusFilter);
      if (pnlFilter && pnlFilter !== "ALL") qs.set("pnl_filter", pnlFilter);
      if (stratFilter.trim()) qs.set("strategy_id", stratFilter.trim());
      if (dateFrom) qs.set("date_from", dateFrom);
      if (dateTo) qs.set("date_to", dateTo);
      const r = await fetch(`${baseUrl}/api/v1/execution/account-sync/snapshot?${qs.toString()}`);
      if (r.ok) {
        setSnap(await r.json());
      }
    } catch {
      /* handled by status indicator */
    }
  }, [baseUrl, symFilter, dirFilter, statusFilter, pnlFilter, stratFilter, dateFrom, dateTo]);

  useEffect(() => {
    void fetchSnapshot();
  }, [fetchSnapshot]);

  useEffect(() => {
    if (symFilter || dirFilter || statusFilter !== "ALL" || pnlFilter !== "ALL" || stratFilter || dateFrom || dateTo) {
      const id = setInterval(() => void fetchSnapshot(), 4000);
      return () => clearInterval(id);
    }
    let ws: WebSocket | null = null;
    let closedByUser = false;
    let retryTimer: ReturnType<typeof setTimeout> | null = null;

    const connect = () => {
      try {
        const wsUrl = baseUrl.replace(/^http/i, "ws") + "/api/v1/execution/account-sync/ws";
        ws = new WebSocket(wsUrl);
        ws.onmessage = (ev) => {
          try {
            const parsed = JSON.parse(ev.data) as SyncSnapshot;
            setSnap(parsed);
          } catch {
            /* ignore */
          }
        };
        ws.onclose = () => {
          if (!closedByUser) {
            retryTimer = setTimeout(connect, 3000);
          }
        };
        ws.onerror = () => {
          ws?.close();
        };
      } catch {
        retryTimer = setTimeout(connect, 3000);
      }
    };
    connect();
    return () => {
      closedByUser = true;
      if (retryTimer) clearTimeout(retryTimer);
      ws?.close();
    };
  }, [baseUrl, fetchSnapshot, symFilter, dirFilter, statusFilter, pnlFilter, stratFilter, dateFrom, dateTo]);

  const handleSyncNow = async () => {
    setSyncingNow(true);
    try {
      await fetch(`${baseUrl}/api/v1/execution/account-sync/now?full=true`, { method: "POST" });
      await fetchSnapshot();
    } finally {
      setSyncingNow(false);
    }
  };

  const st = snap?.sync_state;
  const acct = snap?.account;
  const statusText = st?.status ?? "DISCONNECTED";
  const badgeCls = STATUS_BADGE[statusText] ?? STATUS_BADGE.DISCONNECTED;
  const hist = snap?.views?.complete_account_history;
  const grouped = hist?.grouped_positions ?? [];
  const balOps = hist?.balance_operations ?? [];
  const rawDeals = hist?.raw_deals ?? [];
  const hOrders = hist?.history_orders ?? [];
  const analytics = hist?.analytics;
  const openPos = snap?.views?.open_positions ?? [];
  const pendingOrd = snap?.views?.pending_orders ?? [];

  return (
    <div className="mb-3 rounded border border-slate-800 bg-[#0b111c] p-3 font-mono text-xs">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-sm font-semibold text-slate-100">
            Live MT5 Account Sync ({st?.account_login ?? "--"} • {st?.broker_server ?? "MT5"})
          </span>
          <span className={`rounded border px-2 py-0.5 text-[10px] font-semibold ${badgeCls}`}>
            {statusText}
          </span>
          <span className="text-[10px] text-slate-400">
            Last Sync: {st?.last_sync_utc ? new Date(st.last_sync_utc).toLocaleTimeString() : "--"} •{" "}
            {st?.latency_ms ?? 0} ms
          </span>
        </div>
        <button
          type="button"
          onClick={() => void handleSyncNow()}
          disabled={syncingNow}
          className="rounded border border-cyan-500/40 bg-cyan-500/10 px-2.5 py-1 text-[10px] text-cyan-200 hover:bg-cyan-500/20 disabled:opacity-50"
        >
          {syncingNow ? "SYNCING..." : "FULL SYNC NOW"}
        </button>
      </div>

      {/* Live MT5 Account Metrics */}
      <div className="mb-2 grid grid-cols-2 gap-2 rounded border border-slate-800/80 bg-slate-900/50 p-2 text-[11px] md:grid-cols-6">
        <div>
          <div className="text-[10px] text-slate-400">Balance ({acct?.currency ?? "USD"})</div>
          <div className="font-semibold text-slate-100">${acct?.balance?.toFixed(2) ?? "--"}</div>
        </div>
        <div>
          <div className="text-[10px] text-slate-400">Equity</div>
          <div className="font-semibold text-slate-100">${acct?.equity?.toFixed(2) ?? "--"}</div>
        </div>
        <div>
          <div className="text-[10px] text-slate-400">Free / Used Margin</div>
          <div className="text-slate-200">
            ${acct?.margin_free?.toFixed(2) ?? "--"} / ${acct?.margin?.toFixed(2) ?? "--"}
          </div>
        </div>
        <div>
          <div className="text-[10px] text-slate-400">Floating P&amp;L</div>
          <PnLValue value={acct?.floating_pnl ?? 0} />
        </div>
        <div>
          <div className="text-[10px] text-slate-400">Broker Realized P&amp;L</div>
          <PnLValue value={acct?.realized_pnl ?? 0} />
        </div>
        <div>
          <div className="text-[10px] text-slate-400">Synced Records</div>
          <div className="text-cyan-300">
            {st?.total_grouped_positions ?? 0} pos • {st?.total_deals_synced ?? 0} deals •{" "}
            {st?.total_history_orders_synced ?? 0} ords
          </div>
        </div>
      </div>

      {/* 4 Separated Views */}
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-2">
        <div className="flex flex-wrap gap-1">
          {(
            [
              ["COMPLETE_MT5_ACCOUNT_HISTORY", `COMPLETE MT5 HISTORY (${grouped.length})`],
              ["CYCLE_13_STRATEGY_HISTORY", "CYCLE 13 STRATEGY HISTORY"],
              ["CURRENT_OPEN_POSITIONS", `OPEN POSITIONS (${openPos.length})`],
              ["CURRENT_PENDING_ORDERS", `PENDING ORDERS (${pendingOrd.length})`],
            ] as const
          ).map(([k, label]) => (
            <button
              key={k}
              type="button"
              onClick={() => setTab(k)}
              className={`rounded px-2 py-1 text-[10px] ${
                tab === k
                  ? "border border-cyan-500/50 bg-cyan-500/15 text-cyan-200"
                  : "border border-slate-800 bg-slate-900/60 text-slate-400 hover:text-slate-200"
              }`}
            >
              {label}
            </button>
          ))}
        </div>
        {tab === "COMPLETE_MT5_ACCOUNT_HISTORY" && (
          <div className="flex flex-wrap items-center gap-1 text-[10px]">
            <input
              type="date"
              value={dateFrom}
              onChange={(e) => setDateFrom(e.target.value)}
              className="rounded border border-slate-700 bg-slate-900 px-1.5 py-0.5 text-slate-200"
            />
            <input
              type="date"
              value={dateTo}
              onChange={(e) => setDateTo(e.target.value)}
              className="rounded border border-slate-700 bg-slate-900 px-1.5 py-0.5 text-slate-200"
            />
            <input
              type="text"
              placeholder="Symbol"
              value={symFilter}
              onChange={(e) => setSymFilter(e.target.value)}
              className="w-20 rounded border border-slate-700 bg-slate-900 px-1.5 py-0.5 text-slate-200"
            />
            <input
              type="text"
              placeholder="Strategy"
              value={stratFilter}
              onChange={(e) => setStratFilter(e.target.value)}
              className="w-20 rounded border border-slate-700 bg-slate-900 px-1.5 py-0.5 text-slate-200"
            />
            <select
              value={dirFilter}
              onChange={(e) => setDirFilter(e.target.value)}
              className="rounded border border-slate-700 bg-slate-900 px-1.5 py-0.5 text-slate-200"
            >
              <option value="">ALL DIR</option>
              <option value="BUY">BUY</option>
              <option value="SELL">SELL</option>
            </select>
            <select
              value={pnlFilter}
              onChange={(e) => setPnlFilter(e.target.value)}
              className="rounded border border-slate-700 bg-slate-900 px-1.5 py-0.5 text-slate-200"
            >
              <option value="ALL">ALL P&amp;L</option>
              <option value="PROFIT">PROFIT</option>
              <option value="LOSS">LOSS</option>
              <option value="BREAKEVEN">BREAKEVEN</option>
            </select>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="rounded border border-slate-700 bg-slate-900 px-1.5 py-0.5 text-slate-200"
            >
              <option value="ALL">ALL STATUS</option>
              <option value="CLOSED">CLOSED</option>
              <option value="PARTIAL">PARTIAL</option>
              <option value="OPEN">OPEN</option>
            </select>
          </div>
        )}
      </div>

      {tab === "COMPLETE_MT5_ACCOUNT_HISTORY" && (
        <div>
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-[10px]">
            <div className="flex flex-wrap gap-1">
              {(
                [
                  ["POSITIONS", "Positions"],
                  ["SYMBOL", "Symbol-wise"],
                  ["DIRECTION", "BUY / SELL"],
                  ["PERIODS", "Daily / Weekly / Monthly"],
                  ["STRATEGY", "Strategy-wise"],
                  ["DEALS", `Raw Deals (${rawDeals.length})`],
                  ["ORDERS", `History Orders (${hOrders.length})`],
                ] as const
              ).map(([sv, lbl]) => (
                <button
                  key={sv}
                  type="button"
                  onClick={() => setSubView(sv)}
                  className={`rounded px-2 py-0.5 ${
                    subView === sv
                      ? "bg-slate-700 text-cyan-200"
                      : "bg-slate-900 text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {lbl}
                </button>
              ))}
            </div>
            <div className="text-slate-400">
              Balance Ops: {balOps.length} (Deposits/Adj:{" "}
              {balOps.reduce((acc, b) => acc + Number(b.profit ?? 0), 0).toFixed(2)})
            </div>
          </div>

          {subView === "POSITIONS" && (
            <div className="max-h-60 overflow-y-auto">
              <table className="w-full text-left text-[11px]">
                <thead className="border-b border-slate-800 text-slate-400">
                  <tr>
                    <th className="py-1 pr-2">Pos / Deal</th>
                    <th className="py-1 pr-2">Symbol</th>
                    <th className="py-1 pr-2">Dir</th>
                    <th className="py-1 pr-2">Vol</th>
                    <th className="py-1 pr-2">Entry → Exit</th>
                    <th className="py-1 pr-2">SL / TP</th>
                    <th className="py-1 pr-2">Gross / Comm / Swap</th>
                    <th className="py-1 pr-2">Net P&amp;L</th>
                    <th className="py-1 pr-2">Source / Strat</th>
                    <th className="py-1">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {grouped.map((g) => (
                    <tr
                      key={String(g.position_id)}
                      onClick={() => setSelectedTrade(g)}
                      className="cursor-pointer border-b border-slate-900/70 hover:bg-slate-900/60"
                    >
                      <td className="py-1 pr-2 text-cyan-300">
                        #{String(g.position_id)} ({String(g.deals_count)}d)
                      </td>
                      <td className="py-1 pr-2 font-semibold text-slate-200">{String(g.symbol)}</td>
                      <td className="py-1 pr-2">
                        <TradeDirectionBadge direction={String(g.direction)} />
                      </td>
                      <td className="py-1 pr-2 text-slate-300">{String(g.entry_volume)}</td>
                      <td className="py-1 pr-2 text-slate-300">
                        {String(g.entry_price)} → {String(g.exit_price ?? "--")}
                      </td>
                      <td className="py-1 pr-2 text-slate-400">
                        {String(g.stop_loss ?? "--")} / {String(g.take_profit ?? "--")}
                      </td>
                      <td className="py-1 pr-2 text-slate-400">
                        {Number(g.gross_profit ?? 0).toFixed(2)} /{" "}
                        {Number(g.commission ?? 0).toFixed(2)} / {Number(g.swap ?? 0).toFixed(2)}
                      </td>
                      <td className="py-1 pr-2">
                        <PnLValue value={Number(g.net_pnl ?? 0)} />
                      </td>
                      <td className="py-1 pr-2 text-slate-300">
                        {String(g.strategy_id ?? g.execution_source ?? "--")}
                      </td>
                      <td className="py-1 text-slate-300">{String(g.status)}</td>
                    </tr>
                  ))}
                  {grouped.length === 0 && (
                    <tr>
                      <td colSpan={10} className="py-2 text-center text-slate-500">
                        No synchronized position history matching filters.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}

          {(subView === "SYMBOL" || subView === "DIRECTION" || subView === "STRATEGY") && (
            <div className="max-h-56 overflow-y-auto">
              <table className="w-full text-left text-[11px]">
                <thead className="border-b border-slate-800 text-slate-400">
                  <tr>
                    <th className="py-1 pr-2">{subView}</th>
                    <th className="py-1 pr-2">Trades</th>
                    <th className="py-1 pr-2">W / L</th>
                    <th className="py-1 pr-2">Win Rate</th>
                    <th className="py-1 pr-2">Gross / Comm / Swap</th>
                    <th className="py-1">Net P&amp;L</th>
                  </tr>
                </thead>
                <tbody>
                  {(subView === "SYMBOL"
                    ? analytics?.by_symbol ?? []
                    : subView === "DIRECTION"
                    ? analytics?.by_direction ?? []
                    : analytics?.by_strategy ?? []
                  ).map((r, i) => (
                    <tr key={i} className="border-b border-slate-900/70">
                      <td className="py-1 pr-2 font-semibold text-slate-200">
                        {String(r.symbol ?? r.direction ?? r.strategy_id ?? "--")}
                      </td>
                      <td className="py-1 pr-2">{String(r.trades)}</td>
                      <td className="py-1 pr-2">
                        {String(r.wins)} / {String(r.losses)}
                      </td>
                      <td className="py-1 pr-2">{String(r.win_rate_pct)}%</td>
                      <td className="py-1 pr-2 text-slate-400">
                        {Number(r.gross_profit ?? 0).toFixed(2)} /{" "}
                        {Number(r.commission ?? 0).toFixed(2)} / {Number(r.swap ?? 0).toFixed(2)}
                      </td>
                      <td className="py-1">
                        <PnLValue value={Number(r.net_pnl ?? 0)} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {subView === "PERIODS" && (
            <div className="grid max-h-56 grid-cols-1 gap-2 overflow-y-auto md:grid-cols-3">
              {(
                [
                  ["Daily", analytics?.daily_reports ?? []],
                  ["Weekly", analytics?.weekly_reports ?? []],
                  ["Monthly", analytics?.monthly_reports ?? []],
                ] as const
              ).map(([title, rows]) => (
                <div key={title} className="rounded border border-slate-800 p-2">
                  <div className="mb-1 font-semibold text-cyan-300">{title} Reports</div>
                  {rows.map((r) => (
                    <div key={String(r.period)} className="flex justify-between border-b border-slate-900 py-0.5 text-[10px]">
                      <span>
                        {String(r.period)} ({String(r.trades)}t)
                      </span>
                      <PnLValue value={Number(r.net_pnl ?? 0)} />
                    </div>
                  ))}
                </div>
              ))}
            </div>
          )}

          {subView === "DEALS" && (
            <div className="max-h-56 overflow-y-auto">
              <table className="w-full text-left text-[11px]">
                <thead className="border-b border-slate-800 text-slate-400">
                  <tr>
                    <th className="py-1 pr-2">Deal Ticket</th>
                    <th className="py-1 pr-2">Pos ID</th>
                    <th className="py-1 pr-2">Symbol</th>
                    <th className="py-1 pr-2">Vol / Price</th>
                    <th className="py-1 pr-2">Profit</th>
                    <th className="py-1">Time (UTC)</th>
                  </tr>
                </thead>
                <tbody>
                  {rawDeals.map((d) => (
                    <tr key={String(d.deal_ticket)} className="border-b border-slate-900/70">
                      <td className="py-1 pr-2 text-cyan-300">#{String(d.deal_ticket)}</td>
                      <td className="py-1 pr-2">#{String(d.position_id)}</td>
                      <td className="py-1 pr-2">{String(d.symbol || "BALANCE")}</td>
                      <td className="py-1 pr-2">
                        {String(d.volume)} @ {String(d.price)}
                      </td>
                      <td className="py-1 pr-2">
                        <PnLValue value={Number(d.profit ?? 0)} />
                      </td>
                      <td className="py-1 text-slate-400">{String(d.deal_time_utc)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {subView === "ORDERS" && (
            <div className="max-h-56 overflow-y-auto">
              <table className="w-full text-left text-[11px]">
                <thead className="border-b border-slate-800 text-slate-400">
                  <tr>
                    <th className="py-1 pr-2">Order Ticket</th>
                    <th className="py-1 pr-2">Pos ID</th>
                    <th className="py-1 pr-2">Symbol</th>
                    <th className="py-1 pr-2">Vol / Price</th>
                    <th className="py-1 pr-2">SL / TP</th>
                    <th className="py-1">Setup Time</th>
                  </tr>
                </thead>
                <tbody>
                  {hOrders.map((o) => (
                    <tr key={String(o.order_ticket)} className="border-b border-slate-900/70">
                      <td className="py-1 pr-2 text-cyan-300">#{String(o.order_ticket)}</td>
                      <td className="py-1 pr-2">#{String(o.position_id)}</td>
                      <td className="py-1 pr-2">{String(o.symbol)}</td>
                      <td className="py-1 pr-2">
                        {String(o.volume_initial)} @ {String(o.price_open)}
                      </td>
                      <td className="py-1 pr-2 text-slate-400">
                        {String(o.sl ?? "--")} / {String(o.tp ?? "--")}
                      </td>
                      <td className="py-1 text-slate-400">{String(o.setup_time_utc)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {tab === "CURRENT_OPEN_POSITIONS" && (
        <div className="max-h-48 overflow-y-auto text-[11px]">
          {openPos.length === 0 ? (
            <div className="py-2 text-center text-slate-500">No open MT5 positions.</div>
          ) : (
            <table className="w-full text-left">
              <thead className="border-b border-slate-800 text-slate-400">
                <tr>
                  <th className="py-1 pr-2">Ticket</th>
                  <th className="py-1 pr-2">Symbol</th>
                  <th className="py-1 pr-2">Dir</th>
                  <th className="py-1 pr-2">Vol</th>
                  <th className="py-1 pr-2">Entry → Now</th>
                  <th className="py-1 pr-2">SL / TP</th>
                  <th className="py-1">Floating P&amp;L</th>
                </tr>
              </thead>
              <tbody>
                {openPos.map((p) => (
                  <tr key={String(p.position_ticket)} className="border-b border-slate-900/70">
                    <td className="py-1 pr-2">#{String(p.position_ticket)}</td>
                    <td className="py-1 pr-2 font-semibold">{String(p.symbol)}</td>
                    <td className="py-1 pr-2">
                      <TradeDirectionBadge direction={String(p.direction)} />
                    </td>
                    <td className="py-1 pr-2">{String(p.volume)}</td>
                    <td className="py-1 pr-2">
                      {String(p.entry_price)} → {String(p.current_price)}
                    </td>
                    <td className="py-1 pr-2">
                      {String(p.sl ?? "--")} / {String(p.tp ?? "--")}
                    </td>
                    <td className="py-1">
                      <PnLValue value={Number(p.floating_pnl ?? 0)} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}

      {tab === "CURRENT_PENDING_ORDERS" && (
        <div className="max-h-48 overflow-y-auto text-[11px]">
          {pendingOrd.length === 0 ? (
            <div className="py-2 text-center text-slate-500">No pending MT5 orders.</div>
          ) : (
            <table className="w-full text-left">
              <thead className="border-b border-slate-800 text-slate-400">
                <tr>
                  <th className="py-1 pr-2">Ticket</th>
                  <th className="py-1 pr-2">Symbol</th>
                  <th className="py-1 pr-2">Type</th>
                  <th className="py-1 pr-2">Vol</th>
                  <th className="py-1 pr-2">Price</th>
                  <th className="py-1">SL / TP</th>
                </tr>
              </thead>
              <tbody>
                {pendingOrd.map((o) => (
                  <tr key={String(o.order_ticket)} className="border-b border-slate-900/70">
                    <td className="py-1 pr-2">#{String(o.order_ticket)}</td>
                    <td className="py-1 pr-2 font-semibold">{String(o.symbol)}</td>
                    <td className="py-1 pr-2">{String(o.order_type)}</td>
                    <td className="py-1 pr-2">{String(o.volume)}</td>
                    <td className="py-1 pr-2">{String(o.price)}</td>
                    <td className="py-1">
                      {String(o.sl ?? "--")} / {String(o.tp ?? "--")}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}

      {tab === "CYCLE_13_STRATEGY_HISTORY" && (
        <div className="py-2 text-[11px] text-slate-300">
          Cycle 13 (`CYCLE_13_FRESH_DEMO`) isolated metrics are shown in the Active Phase banner
          directly below, separate from Complete MT5 Account History above.
        </div>
      )}

      {selectedTrade && (
        <div className="mt-2 rounded border border-cyan-500/40 bg-slate-950/90 p-2 text-[11px]">
          <div className="mb-1 flex items-center justify-between">
            <span className="font-semibold text-cyan-300">
              Position #{String(selectedTrade.position_id)} Details ({String(selectedTrade.symbol)}{" "}
              {String(selectedTrade.direction)})
            </span>
            <button
              type="button"
              onClick={() => setSelectedTrade(null)}
              className="rounded border border-slate-700 px-2 py-0.5 text-[10px] text-slate-300 hover:bg-slate-800"
            >
              Close
            </button>
          </div>
          <div className="grid grid-cols-2 gap-1 text-slate-300 md:grid-cols-4">
            <div>Deal Tickets: {JSON.stringify(selectedTrade.deal_tickets)}</div>
            <div>Order Tickets: {JSON.stringify(selectedTrade.order_tickets)}</div>
            <div>Source: {String(selectedTrade.execution_source)}</div>
            <div>Strategy: {String(selectedTrade.strategy_id ?? "UNSPECIFIED")}</div>
            <div>Opened: {String(selectedTrade.opened_at_utc)}</div>
            <div>Closed: {String(selectedTrade.closed_at_utc ?? "--")}</div>
            <div>
              SL / TP: {String(selectedTrade.stop_loss ?? "--")} /{" "}
              {String(selectedTrade.take_profit ?? "--")}
            </div>
            <div>
              Net P&amp;L: <PnLValue value={Number(selectedTrade.net_pnl ?? 0)} />
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
