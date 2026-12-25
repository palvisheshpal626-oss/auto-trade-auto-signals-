"use client";

import { useCallback, useEffect, useState } from "react";
import { GlobalMarketSelector } from "@/components/GlobalMarketSelector";
import { MT5LiveAccountSyncPanel } from "@/components/MT5LiveAccountSyncPanel";
import { getApiBaseUrl } from "@/lib/api";
import { PnLValue, SemanticValue, TradeDirectionBadge } from "@/components/SemanticValue";
import { getCostColor, getOrderStatusColor } from "@/lib/semanticColors";

interface LedgerItem {
  trade_id: string;
  mt5_ticket?: number | null;
  position_id?: number | null;
  symbol: string;
  direction: string;
  strategy_id: string;
  timeframe: string;
  volume?: number | null;
  entry_price?: number | null;
  exit_price?: number | null;
  stop_loss?: number | null;
  take_profit?: number | null;
  gross_pnl?: number | null;
  commission?: number | null;
  swap?: number | null;
  slippage?: number | null;
  net_pnl?: number | null;
  r_multiple?: number | null;
  duration_minutes?: number | null;
  entry_time_utc?: string | null;
  exit_time_utc?: string | null;
  exit_reason?: string | null;
  status: string;
  execution_mode: string;
  reconciliation_status: string;
}

const VIEWS = [
  "CLOSED_TRADES",
  "OPEN_POSITIONS",
  "EXECUTED_DEALS",
  "ORDER_HISTORY",
  "PENDING_ORDERS",
  "CANCELLED_ORDERS",
  "REJECTED_ORDERS",
  "FAILED_EXECUTIONS",
  "EMERGENCY_CLOSURES",
];

const STATUS_FILTERS = [
  "ALL",
  "OPEN",
  "CLOSED",
  "PROFIT",
  "LOSS",
  "BREAKEVEN",
  "CANCELLED",
  "REJECTED",
  "FAILED",
  "EMERGENCY CLOSED",
];

export function ReconciledTradeLedger() {
  const baseUrl = getApiBaseUrl();
  const [view, setView] = useState("CLOSED_TRADES");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [mode, setMode] = useState("MT5_DEMO");
  const [symbol, setSymbol] = useState("");
  const [direction, setDirection] = useState("");
  const [items, setItems] = useState<LedgerItem[]>([]);
  const [meta, setMeta] = useState<{
    total: number;
    reconciled_count: number;
    unreconciled_count: number;
    account_login?: number | null;
    broker_server?: string | null;
  } | null>(null);
  const [phaseData, setPhaseData] = useState<{
    active_phase_id: string;
    baseline?: {
      started_at_utc?: string;
      account_snapshot?: { balance?: number; equity?: number; margin_free?: number };
    };
    cycle_13_performance?: {
      executed_trades: number;
      buy_trades: number;
      sell_trades: number;
      win_rate_pct: number;
      profit_factor?: number | null;
      net_expectancy: number;
      realized_pnl: number;
      floating_pnl: number;
      execution_rejection_rate_pct?: number;
      risk_limit_violations?: number;
    };
    historical_phase?: {
      phase_id: string;
      performance?: { executed_trades: number; realized_pnl: number; win_rate_pct: number };
    };
  } | null>(null);

  const loadLedger = useCallback(async () => {
    try {
      const qs = new URLSearchParams({
        view,
        status_filter: statusFilter,
        execution_mode: mode,
        page_size: "50",
      });
      if (symbol.trim()) qs.set("symbol", symbol.trim().toUpperCase());
      if (direction) qs.set("direction", direction);
      const r = await fetch(`${baseUrl}/api/v1/execution/trade-ledger?${qs.toString()}`);
      if (r.ok) {
        const d = await r.json();
        setItems(d.items ?? []);
        setMeta({
          total: d.total ?? 0,
          reconciled_count: d.reconciled_count ?? 0,
          unreconciled_count: d.unreconciled_count ?? 0,
          account_login: d.account_login,
          broker_server: d.broker_server,
        });
      }
    } catch {
      /* ignore transient */
    }
  }, [baseUrl, view, statusFilter, mode, symbol, direction]);

  const loadPhases = useCallback(async () => {
    try {
      const r = await fetch(`${baseUrl}/api/v1/execution/phases/cycle-13`);
      if (r.ok) setPhaseData(await r.json());
    } catch {
      /* ignore transient */
    }
  }, [baseUrl]);

  useEffect(() => {
    void loadLedger();
    void loadPhases();
  }, [loadLedger, loadPhases]);

  return (
    <div className="rounded border border-slate-800 bg-[#0d131f] p-3 font-mono text-xs">
      <MT5LiveAccountSyncPanel />
      {phaseData && (
        <div className="mb-3 grid grid-cols-1 gap-2 rounded border border-slate-800 bg-slate-900/60 p-2 text-[11px] md:grid-cols-2">
          <div>
            <div className="font-semibold text-cyan-300">
              ACTIVE PHASE: {phaseData.active_phase_id} (Fresh DEMO Baseline)
            </div>
            <div className="mt-1 text-slate-300">
              Trades: {phaseData.cycle_13_performance?.executed_trades ?? 0} (BUY{" "}
              {phaseData.cycle_13_performance?.buy_trades ?? 0} / SELL{" "}
              {phaseData.cycle_13_performance?.sell_trades ?? 0}) • WR:{" "}
              {phaseData.cycle_13_performance?.win_rate_pct ?? 0}% • PF:{" "}
              {phaseData.cycle_13_performance?.profit_factor ?? "--"} • Realized:{" "}
              <PnLValue value={phaseData.cycle_13_performance?.realized_pnl ?? 0} /> • Floating:{" "}
              <PnLValue value={phaseData.cycle_13_performance?.floating_pnl ?? 0} />
            </div>
            <div className="mt-0.5 text-slate-400">
              Baseline Bal: ${phaseData.baseline?.account_snapshot?.balance ?? "--"} • Eq: $
              {phaseData.baseline?.account_snapshot?.equity ?? "--"} • Rej Rate:{" "}
              {phaseData.cycle_13_performance?.execution_rejection_rate_pct ?? 0}% • Risk Blocks:{" "}
              {phaseData.cycle_13_performance?.risk_limit_violations ?? 0}
            </div>
          </div>
          <div className="border-t border-slate-800 pt-1 md:border-l md:border-t-0 md:pl-3 md:pt-0">
            <div className="font-semibold text-amber-300">
              ARCHIVED HISTORY: {phaseData.historical_phase?.phase_id ?? "PRE_CYCLE_13_ARCHIVE"}
            </div>
            <div className="mt-1 text-slate-300">
              Preserved Trades: {phaseData.historical_phase?.performance?.executed_trades ?? 0} • WR:{" "}
              {phaseData.historical_phase?.performance?.win_rate_pct ?? 0}% • Historical P&amp;L:{" "}
              <PnLValue value={phaseData.historical_phase?.performance?.realized_pnl ?? 0} />
            </div>
            <div className="mt-0.5 text-slate-500">
              Historical P&amp;L is strictly isolated from Cycle 13 strategy metrics.
            </div>
          </div>
        </div>
      )}
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold text-slate-100">
            Reconciled Trade &amp; Execution Ledger ({meta?.account_login ?? "--"} •{" "}
            {meta?.broker_server ?? "MT5"})
          </h2>
          <p className="text-[11px] text-slate-400">
            Total: {meta?.total ?? 0} • Reconciled: {meta?.reconciled_count ?? 0} • Unreconciled:{" "}
            {meta?.unreconciled_count ?? 0}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-[11px]">
          <select
            value={mode}
            onChange={(e) => setMode(e.target.value)}
            className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
          >
            <option value="MT5_DEMO">MT5_DEMO</option>
            <option value="PAPER">PAPER</option>
            <option value="ALL">ALL MODES</option>
          </select>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
          >
            {STATUS_FILTERS.map((sf) => (
              <option key={sf} value={sf}>
                {sf}
              </option>
            ))}
          </select>
          <select
            value={direction}
            onChange={(e) => setDirection(e.target.value)}
            className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
          >
            <option value="">ALL DIR</option>
            <option value="BUY">BUY</option>
            <option value="SELL">SELL</option>
          </select>
          <GlobalMarketSelector
            mode="single"
            value={symbol}
            onChange={(sym) => setSymbol(sym)}
            allowClear
            placeholder="All Symbols"
            compact
            className="w-40"
            testId="ledger-market-selector"
          />
        </div>
      </div>

      <div className="mb-2 flex flex-wrap gap-1 border-b border-slate-800 pb-2">
        {VIEWS.map((v) => (
          <button
            key={v}
            type="button"
            onClick={() => setView(v)}
            className={`rounded px-2 py-1 text-[10px] ${
              view === v
                ? "border border-cyan-500/50 bg-cyan-500/15 text-cyan-200"
                : "border border-slate-800 bg-slate-900/60 text-slate-400 hover:text-slate-200"
            }`}
          >
            {v.replaceAll("_", " ")}
          </button>
        ))}
      </div>

      <div className="max-h-72 overflow-x-auto overflow-y-auto">
        <table className="w-full text-left text-[11px]">
          <thead className="border-b border-slate-800 text-slate-400">
            <tr>
              <th className="py-1 pr-2">Ticket</th>
              <th className="py-1 pr-2">Symbol</th>
              <th className="py-1 pr-2">Dir</th>
              <th className="py-1 pr-2">Strat</th>
              <th className="py-1 pr-2">Vol</th>
              <th className="py-1 pr-2">Entry</th>
              <th className="py-1 pr-2">Exit</th>
              <th className="py-1 pr-2">SL / TP</th>
              <th className="py-1 pr-2">Gross</th>
              <th className="py-1 pr-2">Comm/Swap</th>
              <th className="py-1 pr-2">Net P&amp;L</th>
              <th className="py-1 pr-2">Dur(m)</th>
              <th className="py-1 pr-2">Reason</th>
              <th className="py-1">Reconcile</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/60 text-slate-300">
            {items.map((it, idx) => (
              <tr key={`${it.trade_id}-${idx}`}>
                <td className="py-1 pr-2 text-sem-muted">{it.mt5_ticket ?? "--"}</td>
                <td className="py-1 pr-2 font-semibold text-slate-100">{it.symbol}</td>
                <td className="py-1 pr-2"><TradeDirectionBadge direction={it.direction} /></td>
                <td className="py-1 pr-2 text-sem-info">{it.strategy_id}</td>
                <td className="py-1 pr-2 tabular-nums text-sem-info">{it.volume ?? "--"}</td>
                <td className="py-1 pr-2 tabular-nums text-sem-info">{it.entry_price ?? "--"}</td>
                <td className="py-1 pr-2 tabular-nums text-blue-400">{it.exit_price ?? "--"}</td>
                <td className="py-1 pr-2 tabular-nums">
                  <SemanticValue kind="loss">{it.stop_loss ?? "--"}</SemanticValue>
                  <span className="text-sem-muted"> / </span>
                  <SemanticValue kind="profit">{it.take_profit ?? "--"}</SemanticValue>
                </td>
                <td className="py-1 pr-2"><PnLValue value={it.gross_pnl} /></td>
                <td className="py-1 pr-2 tabular-nums">
                  <span className={getCostColor(it.commission)}>
                    ${Number(it.commission ?? 0).toFixed(2)}
                  </span>
                  <span className="text-sem-muted">/</span>
                  <span className={getCostColor(it.swap)}>
                    ${Number(it.swap ?? 0).toFixed(2)}
                  </span>
                </td>
                <td className="py-1 pr-2"><PnLValue value={it.net_pnl} /></td>
                <td className="py-1 pr-2 tabular-nums text-sem-muted">{it.duration_minutes ?? "--"}</td>
                <td className={`py-1 pr-2 ${getOrderStatusColor(it.exit_reason)}`}>{it.exit_reason ?? "--"}</td>
                <td className="py-1">
                  <span
                    className={`rounded px-1.5 py-0.5 text-[10px] ${
                      it.reconciliation_status === "RECONCILED"
                        ? "bg-emerald-500/20 text-sem-profit"
                        : "bg-amber-500/20 text-sem-warning"
                    }`}
                  >
                    {it.reconciliation_status}
                  </span>
                </td>
              </tr>
            ))}
            {items.length === 0 && (
              <tr>
                <td colSpan={14} className="py-4 text-center text-slate-500">
                  No records match this view &amp; filter.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
