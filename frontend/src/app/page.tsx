"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { RefreshCw } from "lucide-react";
import { FuturisticAIRobot } from "@/components/FuturisticAIRobot";
import {
  DrawdownValue,
  PnLValue,
  RiskValue,
  SemanticValue,
} from "@/components/SemanticValue";
import { StatusBadge } from "@/components/StatusBadge";
import { TerminalShell } from "@/components/TerminalShell";
import { getApiBaseUrl } from "@/lib/api";
import { useRobotTelemetry } from "@/lib/robotState";
import { useSystemStatus } from "@/lib/useSystemStatus";

function maskLogin(login: number | string | null | undefined): string {
  if (login == null) return "No Session";
  const s = String(login);
  if (s.length <= 4) return "****";
  return `${"*".repeat(s.length - 4)}${s.slice(-4)}`;
}

export default function OverviewPage() {
  const { data, error, loading, refresh } = useSystemStatus();
  const robotTelemetry = useRobotTelemetry(data, error);
  const [fm, setFm] = useState<{
    state: string;
    realized_pnl: number;
    unrealized_pnl: number;
    today_pnl: number;
    overall_return_pct: number;
    current_drawdown_pct: number;
    open_positions_count: number;
    active_strategies_count: number;
    current_portfolio_risk_usd: number;
  } | null>(null);
  const [perf, setPerf] = useState<{
    win_rate_pct: number;
    profit_factor: number;
    expectancy: number;
    max_drawdown_pct: number;
    equity_curve: Array<{ equity: number }>;
  } | null>(null);

  useEffect(() => {
    const base = getApiBaseUrl();
    Promise.all([
      fetch(`${base}/api/v1/fund-manager/overview`).then((r) => (r.ok ? r.json() : null)),
      fetch(`${base}/api/v1/fund-manager/performance?period=all&account_mode=MT5_DEMO`).then((r) =>
        r.ok ? r.json() : null
      ),
    ])
      .then(([f, p]) => {
        if (f) setFm(f);
        if (p) setPerf(p);
      })
      .catch(() => {});
  }, []);

  const services = data?.services;
  const mt5 = services?.mt5;

  return (
    <TerminalShell statusData={data} backendError={error}>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-800/80 pb-4">
          <div>
            <h1 className="text-lg font-semibold tracking-tight text-slate-100">
              System Overview
            </h1>
            <p className="text-xs text-slate-400">
              M01–M24 Autonomous Trading Terminal — Live Infrastructure &amp; Bridge Telemetry (
              {getApiBaseUrl()})
            </p>
          </div>
          <button
            type="button"
            onClick={() => void refresh()}
            className="inline-flex items-center gap-2 rounded border border-slate-700 bg-slate-900 px-3 py-1.5 font-mono text-xs text-slate-200 transition-colors hover:border-cyan-500/50 hover:text-cyan-300"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh Telemetry
          </button>
        </div>

        {error && (
          <div className="rounded border border-rose-500/40 bg-rose-500/10 p-4 text-xs text-rose-200">
            <p className="font-mono font-semibold uppercase">Backend Unreachable</p>
            <p className="mt-1 text-rose-300/90">
              Could not connect to FastAPI at {getApiBaseUrl()} ({error}). Start the local backend
              server to view live system health.
            </p>
          </div>
        )}

        {/* AI Robot Command Centerpiece */}
        <FuturisticAIRobot
          telemetry={robotTelemetry}
          variant="hero"
          showHudPanels
          testId="overview-ai-robot"
        />

        {/* Primary Telemetry Grid */}
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="rounded border border-slate-800 bg-[#0d131f] p-4">
            <div className="flex items-center justify-between">
              <span className="font-mono text-[11px] uppercase text-slate-400">FastAPI Core</span>
              <StatusBadge status={data?.status ?? (error ? "disconnected" : "checking")} />
            </div>
            <p className="mt-3 font-mono text-xl font-semibold text-slate-100 tabular-nums">
              {data ? `v${data.version}` : "--"}
            </p>
            <p className="mt-1 font-mono text-[11px] text-slate-400">
              Python {data?.runtime.python_version ?? "--"} ({data?.runtime.architecture ?? "--"})
            </p>
          </div>

          <div className="rounded border border-slate-800 bg-[#0d131f] p-4">
            <div className="flex items-center justify-between">
              <span className="font-mono text-[11px] uppercase text-slate-400">MetaTrader 5</span>
              <StatusBadge status={mt5?.status ?? "checking"} />
            </div>
            <p className="mt-3 font-mono text-xl font-semibold text-slate-100 tabular-nums">
              {mt5?.account?.login ? maskLogin(mt5.account.login) : "No Session"}
            </p>
            <p className="mt-1 truncate font-mono text-[11px] text-slate-400">
              {mt5?.terminal?.company ?? mt5?.error ?? mt5?.note ?? "MT5 Terminal IPC Bridge"}
            </p>
          </div>

          <div className="rounded border border-slate-800 bg-[#0d131f] p-4">
            <div className="flex items-center justify-between">
              <span className="font-mono text-[11px] uppercase text-slate-400">
                Local Storage (T1-T3)
              </span>
              <StatusBadge status={services?.sqlite.status ?? "checking"} />
            </div>
            <p className="mt-3 font-mono text-xl font-semibold text-slate-100 tabular-nums">
              SQLite + DuckDB
            </p>
            <p className="mt-1 font-mono text-[11px] text-slate-400">
              Redis: {services?.redis.status ?? "--"} • WAL:{" "}
              {services?.sqlite.journal_mode?.toUpperCase() ?? "--"}
            </p>
          </div>

          <div className="rounded border border-slate-800 bg-[#0d131f] p-4">
            <div className="flex items-center justify-between">
              <span className="font-mono text-[11px] uppercase text-slate-400">
                Supabase Cloud (T4)
              </span>
              <StatusBadge status={services?.supabase.status ?? "checking"} />
            </div>
            <p className="mt-3 font-mono text-xl font-semibold text-slate-100">
              {services?.supabase.configured ? "Configured" : "Pending Keys"}
            </p>
            <p className="mt-1 font-mono text-[11px] text-slate-400">
              Backend-only • Auth disabled
            </p>
          </div>
        </div>

        {/* Account & Execution Guard Notice */}
        <div className="grid gap-4 lg:grid-cols-2">
          <div className="rounded border border-slate-800 bg-[#0d131f] p-4">
            <h2 className="font-mono text-xs font-semibold uppercase tracking-wider text-slate-300">
              MT5 Account Telemetry (Read-Only)
            </h2>
            <div className="mt-3 grid grid-cols-2 gap-3 font-mono text-xs tabular-nums">
              <div className="rounded bg-[#090d16] p-2.5">
                <span className="text-slate-500">Server</span>
                <p className="mt-0.5 text-slate-200">{mt5?.account?.server ?? "--"}</p>
              </div>
              <div className="rounded bg-[#090d16] p-2.5">
                <span className="text-slate-500">Mode / Leverage</span>
                <p className="mt-0.5 text-slate-200">
                  {mt5?.account
                    ? `${mt5.account.trade_mode ?? "--"} • 1:${mt5.account.leverage ?? "--"}`
                    : "--"}
                </p>
              </div>
              <div className="rounded bg-[#090d16] p-2.5">
                <span className="text-slate-500">Balance</span>
                <p className="mt-0.5 text-slate-200">
                  {mt5?.account?.balance != null
                    ? `${mt5.account.balance.toFixed(2)} ${mt5.account.currency ?? ""}`
                    : "--"}
                </p>
              </div>
              <div className="rounded bg-[#090d16] p-2.5">
                <span className="text-slate-500">Free Margin</span>
                <p className="mt-0.5 text-slate-200">
                  {mt5?.account?.margin_free != null
                    ? `${mt5.account.margin_free.toFixed(2)} ${mt5.account.currency ?? ""}`
                    : "--"}
                </p>
              </div>
            </div>
          </div>

          <div className="rounded border border-slate-800 bg-[#0d131f] p-4">
            <h2 className="font-mono text-xs font-semibold uppercase tracking-wider text-slate-300">
              Execution &amp; Safety Guardrails (M17–M19)
            </h2>
            <ul className="mt-3 space-y-2 text-xs text-slate-300">
              <li className="flex items-center justify-between rounded bg-[#090d16] px-3 py-2">
                <span>MT5 Execution Engine (M19)</span>
                <span className="font-mono text-cyan-300">
                  {mt5?.status === "connected"
                    ? `${mt5?.account?.trade_mode ?? "DEMO"} READY`
                    : "DISCONNECTED (SAFE)"}
                </span>
              </li>
              <li className="flex items-center justify-between rounded bg-[#090d16] px-3 py-2">
                <span>Paper Trading Simulation (M17)</span>
                <span className="font-mono text-slate-300">VIRTUAL BROKER (/paper)</span>
              </li>
              <li className="flex items-center justify-between rounded bg-[#090d16] px-3 py-2">
                <span>M18 Risk Firewall &amp; Localhost</span>
                <span className="font-mono text-emerald-300">ENFORCED • 127.0.0.1</span>
              </li>
            </ul>
          </div>
        </div>

        {/* Live Trading Command Center KPIs & Equity Curve */}
        <div className="grid gap-4 lg:grid-cols-3 terminal-enter">
          <div className="terminal-card rounded border border-slate-800 bg-[#0d131f] p-4 font-mono text-xs lg:col-span-2">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="font-semibold uppercase tracking-wider text-slate-300">
                Fund Manager Performance &amp; Risk Telemetry (MT5_DEMO)
              </h2>
              <Link href="/fund-manager" className="text-cyan-300 hover:underline">
                Open Fund Manager →
              </Link>
            </div>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
              <div className="rounded bg-[#090d16] p-2">
                <div className="text-[10px] text-slate-500">Auto State</div>
                <div className="mt-0.5 font-semibold text-slate-100 tabular-nums">
                  <StatusBadge status={fm?.state ?? "STOPPED"} />
                </div>
              </div>
              <div className="rounded bg-[#090d16] p-2">
                <div className="text-[10px] text-slate-500">Realized / Unreal</div>
                <div className="mt-0.5 font-semibold tabular-nums">
                  <PnLValue value={fm?.realized_pnl ?? 0} currency="" /> /{" "}
                  <PnLValue value={fm?.unrealized_pnl ?? 0} currency="" />
                </div>
              </div>
              <div className="rounded bg-[#090d16] p-2">
                <div className="text-[10px] text-slate-500">Win Rate / PF</div>
                <div className="mt-0.5 font-semibold tabular-nums">
                  <SemanticValue kind="info">{perf?.win_rate_pct ?? 0}%</SemanticValue> /{" "}
                  <SemanticValue kind={(perf?.profit_factor ?? 0) >= 1 ? "profit" : "loss"}>
                    {perf?.profit_factor ?? 0}
                  </SemanticValue>
                </div>
              </div>
              <div className="rounded bg-[#090d16] p-2">
                <div className="text-[10px] text-slate-500">Expectancy / MaxDD</div>
                <div className="mt-0.5 font-semibold tabular-nums">
                  <PnLValue value={perf?.expectancy ?? 0} currency="" /> /{" "}
                  <DrawdownValue value={perf?.max_drawdown_pct ?? 0} limit={5} />
                </div>
              </div>
              <div className="rounded bg-[#090d16] p-2">
                <div className="text-[10px] text-slate-500">Open Pos / Strats</div>
                <div className="mt-0.5 font-semibold text-slate-100 tabular-nums">
                  {fm?.open_positions_count ?? 0} / {fm?.active_strategies_count ?? 0}
                </div>
              </div>
              <div className="rounded bg-[#090d16] p-2">
                <div className="text-[10px] text-slate-500">Portfolio Risk</div>
                <div className="mt-0.5 font-semibold tabular-nums">
                  <RiskValue value={fm?.current_portfolio_risk_usd ?? 0} currency=" USD" />
                </div>
              </div>
              <div className="rounded bg-[#090d16] p-2">
                <div className="text-[10px] text-slate-500">Today P&amp;L</div>
                <div className="mt-0.5 font-semibold tabular-nums">
                  <PnLValue value={fm?.today_pnl ?? 0} currency=" USD" />
                </div>
              </div>
              <div className="rounded bg-[#090d16] p-2">
                <div className="text-[10px] text-slate-500">Overall Return</div>
                <div className="mt-0.5 font-semibold tabular-nums">
                  <PnLValue value={fm?.overall_return_pct ?? 0} isPercent />
                </div>
              </div>
            </div>
          </div>

          <div className="terminal-card rounded border border-slate-800 bg-[#0d131f] p-4 font-mono text-xs">
            <div className="mb-2 font-semibold uppercase tracking-wider text-slate-300">
              Live Closed-Trade Equity Curve
            </div>
            {perf && perf.equity_curve.length >= 2 ? (
              (() => {
                const pts = perf.equity_curve;
                const minE = Math.min(...pts.map((p) => p.equity));
                const maxE = Math.max(...pts.map((p) => p.equity));
                const span = Math.max(maxE - minE, 1);
                const poly = pts
                  .map((p, i) => {
                    const x = (i / Math.max(pts.length - 1, 1)) * 280;
                    const y = 85 - ((p.equity - minE) / span) * 75;
                    return `${x.toFixed(1)},${y.toFixed(1)}`;
                  })
                  .join(" ");
                return (
                  <svg viewBox="0 0 280 95" className="h-24 w-full rounded bg-[#090d16] p-1">
                    <polyline fill="none" stroke="#38bdf8" strokeWidth="2" points={poly} />
                  </svg>
                );
              })()
            ) : (
              <p className="py-6 text-center text-slate-500">
                Awaiting &gt;=2 closed DEMO trades to plot equity curve.
              </p>
            )}
          </div>
        </div>
      </div>
    </TerminalShell>
  );
}
