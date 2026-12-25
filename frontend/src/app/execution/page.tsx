"use client";

import { useCallback, useEffect, useState } from "react";
import { TerminalShell } from "@/components/TerminalShell";
import { ReconciledTradeLedger } from "@/components/ReconciledTradeLedger";
import { IsolatedExchangePanel, ProviderCapabilityMatrix } from "@/components/ExchangeAccountPanels";
import {
  formatPnl,
  getDirectionColor,
  getOrderStatusColor,
  getPnlColor,
} from "@/lib/semanticColors";
import type { SystemStatusResponse } from "@/lib/types";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000";

interface ExecStatus {
  execution_mode: string;
  allow_live_execution: boolean;
  account_trade_mode: string;
  mt5_connected: boolean;
  kill_switch_active: boolean;
  open_positions: number;
  orders_count: number;
  trades_count: number;
  last_reconciliation_utc?: string | null;
  reconciliation_interval_seconds: number;
}

interface MT5Order {
  internal_order_id: string;
  broker_order_ticket?: number | null;
  symbol: string;
  direction: string;
  order_type: string;
  requested_volume: number;
  executed_volume: number;
  requested_price?: number | null;
  actual_fill_price?: number | null;
  slippage_signed: number;
  retcode?: number | null;
  status: string;
  sl_tp_verified: boolean;
  broker_comment: string;
}

interface MT5Position {
  position_ticket: number;
  symbol: string;
  direction: string;
  volume: number;
  entry_price: number;
  current_price: number;
  sl?: number | null;
  tp?: number | null;
  floating_pnl: number;
  estimated_net_pnl?: number;
  configured_tp_money?: number | null;
  configured_sl_money?: number | null;
  remaining_to_tp_money?: number | null;
  remaining_to_sl_money?: number | null;
  active_risk_mode?: string;
  break_even_applied: boolean;
  trailing_enabled: boolean;
  sl_tp_verified: boolean;
  status: string;
}

interface RiskControlSummary {
  active_risk_mode: string;
  enable_money_tp: boolean;
  enable_money_sl: boolean;
  take_profit_amount: number;
  stop_loss_amount: number;
  account_currency: string;
  apply_to_existing_positions: boolean;
  max_open_positions: number;
  max_daily_loss_pct: number;
  daily_drawdown_pct: number;
  global_trading_enabled: boolean;
}

interface MT5Trade {
  trade_id: string;
  position_ticket: number;
  symbol: string;
  direction: string;
  strategy_id?: string;
  entry_price: number;
  exit_price: number;
  executed_volume: number;
  realized_pnl: number;
  commission?: number;
  swap?: number;
  holding_seconds?: number;
  opened_at_utc?: string;
  closed_at_utc?: string;
  exit_reason: string;
}

interface ExecSettings {
  execution_mode: string;
  allow_live_execution: boolean;
  break_even_enabled: boolean;
  break_even_activation_pips: number;
  break_even_offset_pips: number;
  trailing_enabled: boolean;
  trailing_distance_pips: number;
  trailing_step_pips: number;
  partial_close_pct: number;
  reconciliation_interval_seconds: number;
  max_retries: number;
}

export default function ExecutionPage() {
  const [statusData, setStatusData] = useState<SystemStatusResponse | null>(null);
  const [backendError, setBackendError] = useState<string | null>(null);

  const [execStatus, setExecStatus] = useState<ExecStatus | null>(null);
  const [mt5Acct, setMt5Acct] = useState<Record<string, unknown> | null>(null);
  const [orders, setOrders] = useState<MT5Order[]>([]);
  const [positions, setPositions] = useState<MT5Position[]>([]);
  const [trades, setTrades] = useState<MT5Trade[]>([]);
  const [discrepancies, setDiscrepancies] = useState<
    { discrepancy_id: string; discrepancy_type: string; symbol: string; details: string }[]
  >([]);
  const [settings, setSettings] = useState<ExecSettings | null>(null);
  const [riskCtrl, setRiskCtrl] = useState<RiskControlSummary | null>(null);
  const [tab, setTab] = useState<"positions" | "orders" | "trades" | "recon" | "settings">(
    "positions"
  );
  const [venueView, setVenueView] = useState<"mt5" | "binance_spot" | "binance_futures" | "matrix">("mt5");
  const [selectedTrade, setSelectedTrade] = useState<MT5Trade | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    try {
      const [sysRes, stRes, acctRes, ordRes, posRes, trRes, recRes, setRes, riskRes] =
        await Promise.all([
          fetch(`${API_BASE}/api/v1/system/status`),
          fetch(`${API_BASE}/api/v1/execution/status`),
          fetch(`${API_BASE}/api/v1/mt5/account`),
          fetch(`${API_BASE}/api/v1/mt5/orders`),
          fetch(`${API_BASE}/api/v1/mt5/positions`),
          fetch(`${API_BASE}/api/v1/mt5/deals`),
          fetch(`${API_BASE}/api/v1/execution/reconciliation`),
          fetch(`${API_BASE}/api/v1/execution/settings`),
          fetch(`${API_BASE}/api/v1/risk/overview`),
        ]);
      if (sysRes.ok) {
        setStatusData(await sysRes.json());
        setBackendError(null);
      }
      if (stRes.ok) setExecStatus(await stRes.json());
      if (acctRes.ok) {
        const a = await acctRes.json();
        setMt5Acct(a.account ?? null);
      }
      if (ordRes.ok) setOrders(await ordRes.json());
      if (posRes.ok) setPositions(await posRes.json());
      if (trRes.ok) setTrades(await trRes.json());
      if (recRes.ok) {
        const r = await recRes.json();
        setDiscrepancies(r.discrepancies ?? []);
      }
      if (setRes.ok) setSettings(await setRes.json());
      if (riskRes.ok) {
        const rk = await riskRes.json();
        const mm = rk.money_management ?? {};
        const rs = rk.settings ?? {};
        const dd = rk.drawdown ?? {};
        const ks = rk.kill_switch ?? {};
        setRiskCtrl({
          active_risk_mode: mm.active_risk_mode ?? "PERCENTAGE_RISK",
          enable_money_tp: Boolean(mm.enable_money_tp),
          enable_money_sl: Boolean(mm.enable_money_sl),
          take_profit_amount: Number(mm.take_profit_amount ?? 100),
          stop_loss_amount: Number(mm.stop_loss_amount ?? 200),
          account_currency: String(mm.account_currency ?? "USD"),
          apply_to_existing_positions: Boolean(mm.apply_to_existing_positions),
          max_open_positions: Number(rs.max_open_positions ?? 10),
          max_daily_loss_pct: Number(rs.max_daily_loss_pct ?? 3),
          daily_drawdown_pct: Number(dd.daily_drawdown_pct ?? 0),
          global_trading_enabled: Boolean(ks.global_trading_enabled ?? true),
        });
      }
    } catch (err) {
      setBackendError(err instanceof Error ? err.message : "Backend unreachable");
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleMt5Action = async (action: "connect" | "disconnect") => {
    const res = await fetch(`${API_BASE}/api/v1/mt5/${action}`, { method: "POST" });
    const d = await res.json();
    setMsg(`MT5 ${action}: connected=${String(d.connected)}${d.error ? ` — ${d.error}` : ""}`);
    await loadAll();
  };

  const handleReconcile = async () => {
    const res = await fetch(`${API_BASE}/api/v1/execution/reconcile`, { method: "POST" });
    if (res.ok) {
      const d = await res.json();
      setMsg(
        `Reconciled (${d.broker_open_positions} broker positions, ${d.new_discrepancies} new discrepancies).`
      );
      await loadAll();
    }
  };

  const handlePosAction = async (ticket: number, action: "break-even" | "partial-close" | "close") => {
    if (
      (action === "close" || action === "partial-close") &&
      !window.confirm(`Confirm ${action} for MT5 position #${ticket}?`)
    ) {
      return;
    }
    const res = await fetch(`${API_BASE}/api/v1/execution/positions/${ticket}/${action}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body:
        action === "partial-close"
          ? JSON.stringify({ fraction: 0.5, confirm: true })
          : action === "close"
            ? JSON.stringify({ confirm: true })
            : undefined,
    });
    setMsg(res.ok ? `Position #${ticket}: ${action} completed.` : `Action failed: ${await res.text()}`);
    await loadAll();
  };

  const handleSaveSettings = async () => {
    if (!settings) return;
    if (
      settings.allow_live_execution &&
      !window.confirm("WARNING: Enabling MT5_LIVE permits real-money orders after M18 approval. Continue?")
    ) {
      return;
    }
    const res = await fetch(`${API_BASE}/api/v1/execution/settings`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(settings),
    });
    if (res.ok) {
      setMsg("Execution & position management settings saved.");
      await loadAll();
    }
  };

  return (
    <TerminalShell statusData={statusData} backendError={backendError}>
      <div className="space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-800 bg-[#0b101b] p-3">
          <div>
            <h1 className="text-lg font-semibold text-slate-100">
              M19 MT5 Execution &amp; Position Management Engine
            </h1>
            <p className="font-mono text-xs text-slate-400">
              M18 Signed ApprovedOrder Required • 5s Broker Reconciliation • Demo-First Safety
            </p>
          </div>
          <div className="flex gap-2 font-mono text-xs">
            <button
              onClick={() => handleMt5Action("connect")}
              className="rounded bg-cyan-700 px-3 py-1 text-white hover:bg-cyan-600"
            >
              Connect MT5
            </button>
            <button
              onClick={() => handleMt5Action("disconnect")}
              className="rounded border border-slate-700 bg-slate-800 px-3 py-1 text-slate-200"
            >
              Disconnect
            </button>
            <button
              onClick={handleReconcile}
              className="rounded border border-emerald-600/50 bg-emerald-900/30 px-3 py-1 text-emerald-200"
            >
              Reconcile Now
            </button>
          </div>
        </div>

        {/* Strictly Separated Venue Switcher (Never Combines Balances) */}
        <div className="flex flex-wrap items-center gap-2 border-b border-slate-800 pb-3 font-mono text-xs">
          {(
            [
              ["mt5", "MT5 DEMO Account"],
              ["binance_spot", "Binance Spot (Isolated)"],
              ["binance_futures", "Binance Futures (Isolated)"],
              ["matrix", "Provider Capability Matrix"],
            ] as const
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              onClick={() => setVenueView(id)}
              className={`rounded border px-3 py-1.5 transition ${
                venueView === id
                  ? "border-cyan-400/60 bg-cyan-500/15 font-semibold text-cyan-200"
                  : "border-slate-700 bg-[#0d131f] text-slate-400 hover:text-slate-200"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        {venueView === "binance_spot" && (
          <IsolatedExchangePanel venueSlug="binance-spot" title="Binance Spot" />
        )}
        {venueView === "binance_futures" && (
          <IsolatedExchangePanel venueSlug="binance-futures" title="Binance USD-M Futures" />
        )}
        {venueView === "matrix" && <ProviderCapabilityMatrix />}

        {venueView === "mt5" && (
        <div className="space-y-5">

        {/* Status KPIs */}
        {execStatus && (
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-7">
            {[
              ["Mode", execStatus.execution_mode],
              ["Live Enabled", execStatus.allow_live_execution ? "YES" : "DISABLED"],
              ["Account Type", execStatus.account_trade_mode],
              ["MT5 Connected", execStatus.mt5_connected ? "YES" : "NO"],
              ["Kill Switch", execStatus.kill_switch_active ? "ACTIVE" : "CLEAR"],
              ["Open Positions", String(execStatus.open_positions)],
              ["Orders / Trades", `${execStatus.orders_count} / ${execStatus.trades_count}`],
            ].map(([k, v]) => (
              <div key={k} className="rounded border border-slate-800 bg-[#0b101b] p-2.5 font-mono">
                <div className="text-[11px] text-slate-400">{k}</div>
                <div className="mt-0.5 text-sm font-semibold text-slate-100">{v}</div>
              </div>
            ))}
          </div>
        )}

        {mt5Acct && (
          <div className="rounded border border-slate-800 bg-[#0b101b] p-3 font-mono text-xs text-slate-300">
            Broker: {String(mt5Acct.company ?? mt5Acct.server ?? "--")} ({String(mt5Acct.server ?? "--")}) •
            Balance: {String(mt5Acct.balance ?? 0)} {String(mt5Acct.currency ?? "")} • Equity:{" "}
            {String(mt5Acct.equity ?? 0)} • Free Margin: {String(mt5Acct.margin_free ?? 0)}
          </div>
        )}

        {riskCtrl && (
          <div className="grid gap-2 rounded border border-slate-800 bg-[#0b101b] p-3 font-mono text-[11px] sm:grid-cols-3 lg:grid-cols-6">
            <div>
              <span className="text-slate-500">ACTIVE RISK MODE</span>
              <p className="font-semibold text-cyan-300">{riskCtrl.active_risk_mode}</p>
            </div>
            <div>
              <span className="text-slate-500">MONEY TP / SL</span>
              <p className="text-slate-200">
                {riskCtrl.enable_money_tp ? `+${riskCtrl.take_profit_amount}` : "OFF"} /{" "}
                {riskCtrl.enable_money_sl ? `-${riskCtrl.stop_loss_amount}` : "OFF"}{" "}
                {riskCtrl.account_currency}
              </p>
            </div>
            <div>
              <span className="text-slate-500">AUTO TRADING</span>
              <p
                className={
                  riskCtrl.global_trading_enabled && !execStatus?.kill_switch_active
                    ? "text-emerald-300"
                    : "text-rose-300"
                }
              >
                {riskCtrl.global_trading_enabled && !execStatus?.kill_switch_active ? "ON" : "OFF"}
              </p>
            </div>
            <div>
              <span className="text-slate-500">MAX POSITIONS</span>
              <p className="text-slate-200">
                {execStatus?.open_positions ?? 0} / {riskCtrl.max_open_positions}
              </p>
            </div>
            <div>
              <span className="text-slate-500">DAILY DD / LIMIT</span>
              <p className="text-slate-200">
                {riskCtrl.daily_drawdown_pct.toFixed(2)}% / {riskCtrl.max_daily_loss_pct}%
              </p>
            </div>
            <div className="flex items-center justify-end">
              {riskCtrl.apply_to_existing_positions && (
                <button
                  type="button"
                  onClick={async () => {
                    if (
                      !window.confirm(
                        "Apply configured Money SL/TP to all eligible open MT5 positions?"
                      )
                    )
                      return;
                    const res = await fetch(`${API_BASE}/api/v1/mt5/positions/apply-money-sltp`, {
                      method: "POST",
                      headers: { "Content-Type": "application/json" },
                      body: JSON.stringify({ confirm: true }),
                    });
                    setMsg(
                      res.ok
                        ? `Applied money SL/TP: ${JSON.stringify(await res.json())}`
                        : `Apply failed: ${await res.text()}`
                    );
                    await loadAll();
                  }}
                  className="rounded border border-amber-500/40 bg-amber-500/10 px-2.5 py-1 text-amber-300 hover:bg-amber-500/20"
                >
                  Apply Money SL/TP to Open
                </button>
              )}
            </div>
          </div>
        )}

        {msg && (
          <p className="rounded border border-slate-700 bg-slate-900/70 px-3 py-2 font-mono text-xs text-cyan-200">
            {msg}
          </p>
        )}

        <div className="flex flex-wrap gap-2 border-b border-slate-800 pb-2 font-mono text-xs">
          {(
            [
              ["positions", `Open Positions (${positions.length})`],
              ["orders", `Orders (${orders.length})`],
              ["trades", `Trades (${trades.length})`],
              ["recon", `Reconciliation (${discrepancies.length})`],
              ["settings", "Position Settings"],
            ] as const
          ).map(([k, lbl]) => (
            <button
              key={k}
              onClick={() => setTab(k)}
              className={`rounded px-3 py-1.5 ${
                tab === k
                  ? "border border-cyan-500/40 bg-cyan-500/20 text-cyan-300"
                  : "text-slate-400 hover:bg-slate-800/60"
              }`}
            >
              {lbl}
            </button>
          ))}
        </div>

        {tab === "positions" && (
          <div className="overflow-x-auto rounded-lg border border-slate-800 bg-[#0b101b] p-4 font-mono text-xs">
            {positions.length === 0 ? (
              <p className="text-slate-500">No open MT5 positions.</p>
            ) : (
              <table className="w-full text-left">
                <thead>
                  <tr className="border-b border-slate-800 text-slate-400">
                    <th className="py-1">Ticket</th>
                    <th>Symbol</th>
                    <th>Dir</th>
                    <th>Vol</th>
                    <th>Entry</th>
                    <th>SL / TP</th>
                    <th>Net PnL</th>
                    <th>Rem TP / SL</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {positions.map((p) => (
                    <tr key={p.position_ticket} className="border-b border-slate-800/50">
                      <td className="py-1.5">{p.position_ticket}</td>
                      <td>{p.symbol}</td>
                      <td>{p.direction}</td>
                      <td>{p.volume}</td>
                      <td>{p.entry_price.toFixed(5)}</td>
                      <td>
                        {p.sl ?? "-"} / {p.tp ?? "-"}
                      </td>
                      <td
                        className={
                          (p.estimated_net_pnl ?? p.floating_pnl) >= 0
                            ? "text-emerald-400"
                            : "text-rose-400"
                        }
                      >
                        ${(p.estimated_net_pnl ?? p.floating_pnl).toFixed(2)}
                      </td>
                      <td className="text-[11px] text-slate-300">
                        {p.remaining_to_tp_money != null ? `+${p.remaining_to_tp_money}` : "--"} /{" "}
                        {p.remaining_to_sl_money != null ? `-${p.remaining_to_sl_money}` : "--"}
                      </td>
                      <td className="flex gap-1 py-1">
                        <button
                          onClick={() => handlePosAction(p.position_ticket, "break-even")}
                          className="rounded bg-slate-700 px-2 py-0.5 text-slate-200"
                        >
                          BE
                        </button>
                        <button
                          onClick={() => handlePosAction(p.position_ticket, "partial-close")}
                          className="rounded bg-slate-700 px-2 py-0.5 text-slate-200"
                        >
                          50%
                        </button>
                        <button
                          onClick={() => handlePosAction(p.position_ticket, "close")}
                          className="rounded bg-rose-800 px-2 py-0.5 text-white"
                        >
                          Close
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        )}

        {tab === "orders" && (
          <div className="overflow-x-auto rounded-lg border border-slate-800 bg-[#0b101b] p-4 font-mono text-xs">
            <table className="w-full text-left">
              <thead>
                <tr className="border-b border-slate-800 text-slate-400">
                  <th className="py-1">Order</th>
                  <th>Symbol</th>
                  <th>Dir</th>
                  <th>Vol</th>
                  <th>Fill</th>
                  <th>Slippage</th>
                  <th>Status</th>
                  <th>SL/TP</th>
                </tr>
              </thead>
              <tbody>
                {orders.slice(0, 50).map((o) => (
                  <tr key={o.internal_order_id} className="border-b border-slate-800/50 hover:bg-slate-900/40">
                    <td className="py-1 text-sem-muted">{o.internal_order_id}</td>
                    <td className="font-semibold text-slate-100">{o.symbol}</td>
                    <td className={`font-semibold ${getDirectionColor(o.direction)}`}>{o.direction}</td>
                    <td className="text-sem-info">{o.executed_volume}</td>
                    <td className="text-sem-info">{o.actual_fill_price?.toFixed(5) ?? "-"}</td>
                    <td className={o.slippage_signed < 0 ? "text-sem-risk" : o.slippage_signed > 0 ? "text-sem-profit" : "text-sem-muted"}>
                      {o.slippage_signed}
                    </td>
                    <td className={`font-semibold ${getOrderStatusColor(o.status)}`}>{o.status}</td>
                    <td className={`font-semibold ${getOrderStatusColor(o.sl_tp_verified ? "VERIFIED" : "UNVERIFIED")}`}>
                      {o.sl_tp_verified ? "VERIFIED" : "UNVERIFIED"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {tab === "trades" && (
          <div className="overflow-x-auto rounded-lg border border-slate-800 bg-[#0b101b] p-4 font-mono text-xs">
            <table className="w-full text-left">
              <thead>
                <tr className="border-b border-slate-800 text-slate-400">
                  <th className="py-1">Ticket</th>
                  <th>Symbol</th>
                  <th>Strategy</th>
                  <th>Dir</th>
                  <th>Vol</th>
                  <th>Entry</th>
                  <th>Exit</th>
                  <th>PnL</th>
                  <th>Reason</th>
                  <th>Review</th>
                </tr>
              </thead>
              <tbody>
                {trades.slice(0, 50).map((t) => (
                  <tr key={t.trade_id} className="border-b border-slate-800/50 hover:bg-slate-900/50">
                    <td className="py-1 text-sem-muted">{t.position_ticket}</td>
                    <td className="font-semibold text-slate-100">{t.symbol}</td>
                    <td className="text-sem-info">{t.strategy_id ?? "MT5_DEMO"}</td>
                    <td className={`font-semibold ${getDirectionColor(t.direction)}`}>{t.direction}</td>
                    <td className="text-sem-info">{t.executed_volume}</td>
                    <td className="text-sem-info">{t.entry_price.toFixed(5)}</td>
                    <td className="text-blue-400">{t.exit_price.toFixed(5)}</td>
                    <td className={`font-semibold ${getPnlColor(t.realized_pnl)}`}>
                      {formatPnl(t.realized_pnl, { currency: "$" })}
                    </td>
                    <td className={getOrderStatusColor(t.exit_reason)}>{t.exit_reason}</td>
                    <td>
                      <button
                        type="button"
                        onClick={() => setSelectedTrade(t)}
                        className="rounded border border-cyan-500/40 bg-cyan-500/10 px-2 py-0.5 text-[10px] text-cyan-200 hover:bg-cyan-500/20"
                      >
                        Inspect
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {selectedTrade && (
              <div className="terminal-enter mt-3 rounded border border-cyan-500/30 bg-[#090d16] p-3">
                <div className="mb-2 flex items-center justify-between">
                  <strong className="text-cyan-300">
                    Trade Review: {selectedTrade.trade_id} ({selectedTrade.symbol} · {selectedTrade.direction})
                  </strong>
                  <button
                    type="button"
                    onClick={() => setSelectedTrade(null)}
                    className="text-slate-400 hover:text-slate-200"
                  >
                    Close
                  </button>
                </div>
                <div className="grid gap-2 sm:grid-cols-3 lg:grid-cols-6 text-[11px] text-slate-300">
                  <div>Strategy: <strong>{selectedTrade.strategy_id ?? "MT5_DEMO"}</strong></div>
                  <div>Volume: <strong>{selectedTrade.executed_volume}</strong></div>
                  <div>Entry / Exit: <strong>{selectedTrade.entry_price.toFixed(5)} / {selectedTrade.exit_price.toFixed(5)}</strong></div>
                  <div>Net PnL: <strong className={selectedTrade.realized_pnl >= 0 ? "text-emerald-300" : "text-rose-300"}>${selectedTrade.realized_pnl.toFixed(2)}</strong></div>
                  <div>Comm / Swap: <strong>${(selectedTrade.commission ?? 0).toFixed(2)} / ${(selectedTrade.swap ?? 0).toFixed(2)}</strong></div>
                  <div>Hold: <strong>{Math.round((selectedTrade.holding_seconds ?? 0) / 60)} min</strong></div>
                </div>
                <div className="mt-2 flex flex-wrap gap-4 text-[10px] text-slate-400">
                  <span>Opened: {selectedTrade.opened_at_utc ?? "--"}</span>
                  <span>Closed: {selectedTrade.closed_at_utc ?? "--"}</span>
                  <span>Exit Reason: {selectedTrade.exit_reason}</span>
                  <a
                    href={`/trading?symbol=${encodeURIComponent(selectedTrade.symbol)}`}
                    className="text-cyan-300 hover:underline"
                  >
                    Open Symbol Chart →
                  </a>
                </div>
              </div>
            )}
          </div>
        )}

        {tab === "recon" && (
          <div className="rounded-lg border border-slate-800 bg-[#0b101b] p-4 font-mono text-xs">
            <div className="mb-2 text-slate-300">
              Last Reconciliation: {execStatus?.last_reconciliation_utc ?? "Not yet run"} (Interval:{" "}
              {execStatus?.reconciliation_interval_seconds ?? 5}s)
            </div>
            {discrepancies.map((d) => (
              <div key={d.discrepancy_id} className="border-b border-slate-800/50 py-1 text-amber-300">
                [{d.discrepancy_type}] {d.symbol}: {d.details}
              </div>
            ))}
          </div>
        )}

        {tab === "settings" && settings && (
          <div className="rounded-lg border border-slate-800 bg-[#0b101b] p-4 font-mono text-xs">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <label className="space-y-1 text-slate-400">
                <span>Execution Mode</span>
                <select
                  value={settings.execution_mode}
                  onChange={(e) => setSettings({ ...settings, execution_mode: e.target.value })}
                  className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
                >
                  <option value="MT5_DEMO">MT5_DEMO</option>
                  <option value="MT5_LIVE">MT5_LIVE</option>
                </select>
              </label>
              <label className="flex items-center gap-2 pt-5 text-rose-300">
                <input
                  type="checkbox"
                  checked={settings.allow_live_execution}
                  onChange={(e) =>
                    setSettings({ ...settings, allow_live_execution: e.target.checked })
                  }
                />
                Allow MT5_LIVE
              </label>
              <label className="space-y-1 text-slate-400">
                <span>BE Activation (pips)</span>
                <input
                  type="number"
                  value={settings.break_even_activation_pips}
                  onChange={(e) =>
                    setSettings({
                      ...settings,
                      break_even_activation_pips: Number(e.target.value),
                    })
                  }
                  className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
                />
              </label>
              <label className="space-y-1 text-slate-400">
                <span>Reconcile Interval (s)</span>
                <input
                  type="number"
                  value={settings.reconciliation_interval_seconds}
                  onChange={(e) =>
                    setSettings({
                      ...settings,
                      reconciliation_interval_seconds: Number(e.target.value),
                    })
                  }
                  className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
                />
              </label>
            </div>
            <button
              onClick={handleSaveSettings}
              className="mt-3 rounded bg-cyan-600 px-4 py-1.5 text-white hover:bg-cyan-500"
            >
              Save Execution Settings
            </button>
          </div>
        )}
        <ReconciledTradeLedger />
        </div>
        )}
      </div>
    </TerminalShell>
  );
}
