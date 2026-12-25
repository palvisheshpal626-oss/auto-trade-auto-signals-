"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  Activity,
  BarChart3,
  Brain,
  OctagonAlert,
  Pause,
  Play,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  Square,
  TrendingUp,
} from "lucide-react";
import { FuturisticAIRobot } from "@/components/FuturisticAIRobot";
import { GlobalMarketSelector } from "@/components/GlobalMarketSelector";
import {
  DrawdownValue,
  PnLValue,
  RiskValue,
  SemanticValue,
  TradeDirectionBadge,
} from "@/components/SemanticValue";
import { StatusBadge } from "@/components/StatusBadge";
import { TerminalShell } from "@/components/TerminalShell";
import { getApiBaseUrl } from "@/lib/api";
import { deriveRobotState } from "@/lib/robotState";
import { useSystemStatus } from "@/lib/useSystemStatus";

interface FundManagerOverview {
  state: string;
  auto_enabled: boolean;
  paused: boolean;
  account_mode: string;
  live_enabled: boolean;
  balance: number;
  equity: number;
  free_margin: number;
  used_margin: number;
  currency: string;
  realized_pnl: number;
  unrealized_pnl: number;
  today_pnl: number;
  overall_return_pct: number;
  current_drawdown_pct: number;
  open_positions_count: number;
  active_strategies_count: number;
  current_portfolio_risk_usd: number;
  current_regime: string;
  last_scan_utc?: string | null;
  last_successful_trade_utc?: string | null;
  next_scan_utc?: string | null;
  cycles_completed: number;
  scans_completed: number;
  signals_generated: number;
  signals_rejected: number;
  orders_requested: number;
  orders_accepted: number;
  orders_rejected: number;
  risk_profile: {
    profile: string;
    risk_per_trade_pct: number;
    max_open_risk_pct: number;
    max_open_positions: number;
    max_daily_drawdown_pct: number;
    max_correlation_cluster: number;
    min_opportunity_score: number;
    min_rr_ratio: number;
    scan_interval_sec: number;
    cooldown_minutes: number;
    max_hold_minutes: number;
  };
  best_opportunity?: Record<string, unknown> | null;
  open_positions: Array<Record<string, unknown>>;
  recent_executions: Array<Record<string, unknown>>;
  recent_decisions: Array<{
    decision_id: string;
    timestamp_utc: string;
    state: string;
    action: string;
    symbol?: string | null;
    strategy_id?: string | null;
    detail: string;
  }>;
  trade_management_actions: Array<Record<string, unknown>>;
  diagnostics: Record<string, unknown>;
}

interface StrategyAllocItem {
  strategy_id: string;
  name: string;
  category: string;
  enabled: boolean;
  status_class: string;
  allocation_weight: number;
  sample_size: number;
  win_rate_pct: number;
  win_rate_ci_low_pct: number;
  win_rate_ci_high_pct: number;
  profit_factor: number;
  expectancy: number;
  net_profit: number;
  max_drawdown_pct: number;
  sharpe_ratio: number;
}

interface InternalSignalItem {
  signal_id: string;
  provider_strategy: string;
  symbol: string;
  direction: string;
  entry_price: number;
  stop_loss: number;
  take_profit_1: number;
  suggested_volume: number;
  risk_amount_currency: number;
  timeframe: string;
  created_at_utc: string;
  consumer_status: string;
  consumer_reason: string;
}

interface PerformanceReport {
  account_mode: string;
  currency: string;
  total_trades: number;
  winning_trades: number;
  losing_trades: number;
  breakeven_trades: number;
  win_rate_pct: number;
  win_rate_ci_95: [number, number];
  loss_rate_pct: number;
  gross_profit: number;
  gross_loss: number;
  net_profit: number;
  net_return_pct: number;
  unrealized_pnl: number;
  profit_factor: number;
  expectancy: number;
  average_win: number;
  average_loss: number;
  average_r_multiple: number;
  max_drawdown_pct: number;
  current_drawdown_pct: number;
  recovery_factor: number;
  sharpe_ratio: number;
  sortino_ratio: number;
  consecutive_wins: number;
  consecutive_losses: number;
  avg_holding_minutes: number;
  largest_win: number;
  largest_loss: number;
  total_commission: number;
  total_swap: number;
  total_spread_cost: number;
  total_slippage_cost: number;
  sample_reliable: boolean;
  minimum_reliable_sample: number;
  strategy_comparison: Array<{
    strategy_id: string;
    total_trades: number;
    win_rate_pct: number;
    win_rate_ci_low_pct: number;
    win_rate_ci_high_pct: number;
    net_profit: number;
    profit_factor: number;
    expectancy: number;
    max_drawdown_pct: number;
    avg_r_multiple: number;
    sharpe_ratio: number;
    status_class: string;
    sample_size: number;
  }>;
  equity_curve: Array<{ index: number; timestamp: string; equity: number; drawdown_pct: number; net_pnl: number }>;
  daily_pnl: Array<{ date: string; pnl: number }>;
}

interface ProjectionResult {
  is_hypothetical: boolean;
  data_basis_note: string;
  currency: string;
  disclaimer: string;
  scenarios: Array<{
    name: string;
    assumptions: string;
    horizons: Array<{
      months: number;
      starting_capital: number;
      estimated_gross_profit: number;
      estimated_costs: number;
      estimated_net_profit: number;
      estimated_ending_capital: number;
      drawdown_sensitivity_pct: number;
    }>;
  }>;
  monte_carlo: {
    simulations: number;
    horizon_months: number;
    data_basis: string;
    median_ending_capital: number;
    p10_ending_capital: number;
    p90_ending_capital: number;
    prob_dd_5pct: number;
    prob_dd_10pct: number;
    prob_dd_20pct: number;
    limitations: string[];
  };
}

interface LiveReadiness {
  live_enabled: boolean;
  ready_for_live: boolean;
  account_mode: string;
  checks: Array<{ id: string; label: string; passed: boolean; detail: string }>;
  blocking_reasons: string[];
}

export default function FundManagerPage() {
  const { data: statusData, error: statusError } = useSystemStatus();
  const baseUrl = getApiBaseUrl();

  const [tab, setTab] = useState<"command" | "strategies" | "performance" | "projections" | "readiness">("command");
  const [overview, setOverview] = useState<FundManagerOverview | null>(null);
  const [strategies, setStrategies] = useState<StrategyAllocItem[]>([]);
  const [signals, setSignals] = useState<InternalSignalItem[]>([]);
  const [perf, setPerf] = useState<PerformanceReport | null>(null);
  const [perfPeriod, setPerfPeriod] = useState("all");
  const [perfMode, setPerfMode] = useState("MT5_DEMO");
  const [perfCat, setPerfCat] = useState("");
  const [operatingMode, setOperatingMode] = useState<"SCAN_ONLY" | "SIGNAL_APPROVAL" | "AUTONOMOUS_DEMO">("AUTONOMOUS_DEMO");
  const [projection, setProjection] = useState<ProjectionResult | null>(null);
  const [readiness, setReadiness] = useState<LiveReadiness | null>(null);
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // Projection form inputs
  const [projCap, setProjCap] = useState(10000);
  const [projWr, setProjWr] = useState(52);
  const [projWin, setProjWin] = useState(150);
  const [projLoss, setProjLoss] = useState(100);
  const [projTradesM, setProjTradesM] = useState(25);
  const [projCost, setProjCost] = useState(3);
  const [projCompounding, setProjCompounding] = useState(true);

  const loadAll = useCallback(async () => {
    try {
      const perfQs = new URLSearchParams({ period: perfPeriod, account_mode: perfMode });
      if (perfCat) perfQs.set("category", perfCat);
      const [ovR, stR, sigR, pfR, rdR] = await Promise.all([
        fetch(`${baseUrl}/api/v1/fund-manager/overview`, { cache: "no-store" }),
        fetch(`${baseUrl}/api/v1/fund-manager/strategies?limit=60`, { cache: "no-store" }),
        fetch(`${baseUrl}/api/v1/fund-manager/signals?limit=40`, { cache: "no-store" }),
        fetch(`${baseUrl}/api/v1/fund-manager/performance?${perfQs.toString()}`, { cache: "no-store" }),
        fetch(`${baseUrl}/api/v1/fund-manager/live-readiness`, { cache: "no-store" }),
      ]);
      if (ovR.ok) setOverview(await ovR.json());
      if (stR.ok) setStrategies((await stR.json()).strategies ?? []);
      if (sigR.ok) setSignals((await sigR.json()).signals ?? []);
      if (pfR.ok) setPerf(await pfR.json());
      if (rdR.ok) setReadiness(await rdR.json());
    } catch {
      // handled by status banner
    }
  }, [baseUrl, perfPeriod, perfMode, perfCat]);

  useEffect(() => {
    void loadAll();
    const t = setInterval(() => void loadAll(), 15000);
    return () => clearInterval(t);
  }, [loadAll]);

  async function runProjection() {
    setBusy(true);
    try {
      const r = await fetch(`${baseUrl}/api/v1/fund-manager/projections`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          initial_capital: projCap,
          expected_win_rate_pct: projWr,
          average_win_amount: projWin,
          average_loss_amount: projLoss,
          expected_trades_per_month: projTradesM,
          cost_per_trade: projCost,
          compounding: projCompounding,
          account_mode: perfMode,
        }),
      });
      if (r.ok) setProjection(await r.json());
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    if (tab === "projections" && !projection) {
      void runProjection();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab]);

  async function sendControl(action: string) {
    setBusy(true);
    setActionMsg(`Executing ${action}...`);
    try {
      const r = await fetch(`${baseUrl}/api/v1/fund-manager/control`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(
          action === "start"
            ? { action, mode: operatingMode, confirm_demo: operatingMode === "AUTONOMOUS_DEMO" }
            : { action }
        ),
      });
      const d = await r.json();
      if (d && d.started === false) {
        const blocker = d.blocker_code ? `[${String(d.blocker_code)} · ${String(d.affected_module ?? "")}] ` : "";
        const fix = d.corrective_action ? ` — Action: ${String(d.corrective_action)}` : "";
        setActionMsg(`${action} blocked (${String(d.state ?? "LOCKED")}): ${blocker}${String(d.reason ?? "Risk lock active")}${fix}`);
      } else if (action === "start" && d?.started) {
        setActionMsg(
          `Auto Trading STARTED (${String(d.operating_mode ?? operatingMode)}) — Worker ${String(d.state ?? "RUNNING")}, Opportunity Hunter ON, scanning markets...`
        );
      } else if (action === "stop") {
        setActionMsg("Auto Trading STOPPED (existing open positions preserved).");
      } else if (action === "pause") {
        setActionMsg("Auto Trading PAUSED (open position monitoring preserved).");
      } else if (action === "resume") {
        setActionMsg("Auto Trading RESUMED — scanning markets.");
      } else if (action === "run_cycle") {
        setActionMsg(`Cycle finished: ${String(d?.outcome ?? d?.status ?? "COMPLETED")}`);
      } else {
        setActionMsg(`${action}: ${String(d?.state ?? "OK")}`);
      }
      await loadAll();
    } finally {
      setBusy(false);
    }
  }

  async function handleCloseAll() {
    if (!window.confirm("Confirm: Close ALL open MT5 DEMO positions immediately?")) return;
    setBusy(true);
    try {
      const r = await fetch(`${baseUrl}/api/v1/fund-manager/close-all`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ confirm: true }),
      });
      const d = await r.json();
      setActionMsg(`Close All: closed=${(d.closed_tickets ?? []).length}`);
      await loadAll();
    } finally {
      setBusy(false);
    }
  }

  async function changeProfile(profile: string) {
    const r = await fetch(`${baseUrl}/api/v1/fund-manager/risk-profile`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ profile }),
    });
    if (r.ok) {
      setActionMsg(`Risk profile set to ${profile}`);
      await loadAll();
    }
  }

  async function toggleStrategy(strategy_id: string, enabled: boolean) {
    await fetch(`${baseUrl}/api/v1/fund-manager/strategy-toggle`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ strategy_id, enabled }),
    });
    await loadAll();
  }

  return (
    <TerminalShell statusData={statusData} backendError={statusError}>
      <div className="space-y-4 font-mono text-xs">
        {/* Header & Top-Level Summary */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-3">
          <div>
            <h1 className="text-lg font-semibold text-slate-100">
              AI Autonomous Fund Manager &amp; Performance Intelligence
            </h1>
            <p className="text-[11px] text-slate-400">
              Full-day DEMO coordinator • M01–M24 integrated • M18 Risk Firewall mandatory
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge
              status={
                overview?.state === "SAFETY_HALT"
                  ? "SAFETY HALT"
                  : overview?.state === "PAUSED"
                    ? "PAUSED"
                    : overview?.state === "STOPPED"
                      ? "STOPPED"
                      : overview?.state === "SCANNING"
                        ? "SCANNING"
                        : overview?.state === "ANALYZING"
                          ? "ANALYZING"
                          : overview?.state === "EXECUTING" || overview?.state === "VERIFYING_EXECUTION"
                            ? "TRADE EXECUTED"
                            : overview?.state === "POSITION_MONITORING" || overview?.state === "MANAGING_POSITIONS"
                              ? "MANAGING POSITION"
                              : overview?.state === "WAITING_FOR_ELIGIBILITY"
                                ? "WAITING FOR SETUP"
                                : overview?.auto_enabled
                                  ? "RUNNING"
                                  : overview?.state ?? "STOPPED"
              }
            />
            <span className="rounded border border-slate-700 bg-slate-900 px-2 py-0.5 text-[11px] text-slate-300">
              {overview?.state ?? "STOPPED"}
            </span>
            <span className="rounded border border-cyan-500/30 bg-cyan-500/10 px-2 py-0.5 text-[11px] text-cyan-300">
              {overview?.account_mode ?? "MT5_DEMO"} {overview?.live_enabled ? "(LIVE)" : "(DEMO SAFE)"}
            </span>
            <button
              type="button"
              onClick={() => void loadAll()}
              className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-900 px-2.5 py-1 text-slate-200 hover:bg-slate-800"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </button>
          </div>
        </div>

        {/* Top-Level KPI Strip */}
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-6">
          <div className="rounded border border-slate-800 bg-[#0d131f] p-2.5">
            <div className="text-[10px] text-slate-400">BALANCE / EQUITY</div>
            <div className="mt-1 font-semibold text-slate-100 tabular-nums">
              {overview?.balance.toFixed(2) ?? "--"} / {overview?.equity.toFixed(2) ?? "--"} {overview?.currency ?? "USD"}
            </div>
          </div>
          <div className="rounded border border-slate-800 bg-[#0d131f] p-2.5">
            <div className="text-[10px] text-slate-400">FREE / USED MARGIN</div>
            <div className="mt-1 font-semibold text-slate-100 tabular-nums">
              {overview?.free_margin.toFixed(2) ?? "--"} / {overview?.used_margin.toFixed(2) ?? "--"}
            </div>
          </div>
          <div className="rounded border border-slate-800 bg-[#0d131f] p-2.5">
            <div className="text-[10px] text-slate-400">REALIZED / UNREALIZED P&amp;L</div>
            <div className="mt-1 font-semibold tabular-nums">
              <PnLValue value={overview?.realized_pnl} currency="" /> /{" "}
              <PnLValue value={overview?.unrealized_pnl} currency="" />
            </div>
          </div>
          <div className="rounded border border-slate-800 bg-[#0d131f] p-2.5">
            <div className="text-[10px] text-slate-400">RETURN / DRAWDOWN</div>
            <div className="mt-1 font-semibold tabular-nums">
              <PnLValue value={overview?.overall_return_pct ?? 0} isPercent /> / DD{" "}
              <DrawdownValue value={overview?.current_drawdown_pct ?? 0} limit={overview?.risk_profile?.max_daily_drawdown_pct ?? 5} />
            </div>
          </div>
          <div className="rounded border border-slate-800 bg-[#0d131f] p-2.5">
            <div className="text-[10px] text-slate-400">OPEN POS / ACTIVE STRATS</div>
            <div className="mt-1 font-semibold text-slate-100 tabular-nums">
              {overview?.open_positions_count ?? 0} / {overview?.active_strategies_count ?? 0}
            </div>
          </div>
          <div className="rounded border border-slate-800 bg-[#0d131f] p-2.5">
            <div className="text-[10px] text-slate-400">REGIME / PORTFOLIO RISK</div>
            <div className="mt-1 font-semibold tabular-nums">
              <SemanticValue kind="info">{overview?.current_regime ?? "UNKNOWN"}</SemanticValue> ·{" "}
              <RiskValue value={overview?.current_portfolio_risk_usd ?? 0} currency={` ${overview?.currency ?? "USD"}`} />
            </div>
          </div>
        </div>

        {/* Operating Controls Bar */}
        <div className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-800 bg-[#0b101b] p-3">
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Auto Trader Operating Mode"
              value={operatingMode}
              onChange={(e) => setOperatingMode(e.target.value as typeof operatingMode)}
              className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-cyan-200"
            >
              <option value="AUTONOMOUS_DEMO">MODE: AUTONOMOUS DEMO</option>
              <option value="SIGNAL_APPROVAL">MODE: SIGNAL APPROVAL</option>
              <option value="SCAN_ONLY">MODE: SCAN ONLY</option>
            </select>
            <button
              type="button"
              disabled={busy}
              onClick={() => void sendControl("start")}
              className="inline-flex items-center gap-1 rounded bg-emerald-600 px-2.5 py-1 font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
            >
              <Play className="h-3.5 w-3.5" /> Start Auto Trading
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => void sendControl("pause")}
              className="inline-flex items-center gap-1 rounded border border-amber-500/40 bg-amber-500/15 px-2.5 py-1 text-amber-200"
            >
              <Pause className="h-3.5 w-3.5" /> Pause
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => void sendControl("resume")}
              className="inline-flex items-center gap-1 rounded border border-cyan-500/40 bg-cyan-500/15 px-2.5 py-1 text-cyan-200"
            >
              <Play className="h-3.5 w-3.5" /> Resume
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => void sendControl("stop")}
              className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-800 px-2.5 py-1 text-slate-200"
            >
              <Square className="h-3.5 w-3.5" /> Stop New Entries
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => void sendControl("run_cycle")}
              className="inline-flex items-center gap-1 rounded border border-cyan-500/40 bg-cyan-500/10 px-2.5 py-1 text-cyan-300"
            >
              <Activity className="h-3.5 w-3.5" /> Run Cycle
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => void sendControl("restart")}
              className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-900 px-2.5 py-1 text-slate-300"
            >
              <RotateCcw className="h-3.5 w-3.5" /> Restart
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => void sendControl("emergency_stop")}
              className="inline-flex items-center gap-1 rounded border border-rose-500/50 bg-rose-500/20 px-2.5 py-1 font-semibold text-rose-200"
            >
              <OctagonAlert className="h-3.5 w-3.5" /> Emergency Stop
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleCloseAll()}
              className="inline-flex items-center gap-1 rounded border border-rose-500/40 bg-rose-950/60 px-2.5 py-1 text-rose-200"
            >
              <ShieldAlert className="h-3.5 w-3.5" /> Close All (Confirm)
            </button>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <GlobalMarketSelector
              mode="multi"
              values={[]}
              preset="ALL_MARKETS"
              showPresets
              placeholder="Universe: All Markets"
              compact
              className="w-48"
              testId="fund-manager-universe-selector"
            />
            <span className="text-slate-400">Risk Profile:</span>
            <select
              value={overview?.risk_profile.profile ?? "BALANCED"}
              onChange={(e) => void changeProfile(e.target.value)}
              className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
            >
              <option value="CONSERVATIVE">CONSERVATIVE</option>
              <option value="BALANCED">BALANCED</option>
              <option value="AGGRESSIVE">AGGRESSIVE</option>
            </select>
          </div>
        </div>

        {actionMsg && (
          <div className="rounded border border-cyan-500/30 bg-cyan-500/10 px-3 py-1.5 text-[11px] text-cyan-200">
            {actionMsg}
          </div>
        )}

        {Boolean(overview?.diagnostics?.safety_halt_reason) && (
          <div className="rounded border border-rose-500/60 bg-rose-950/70 px-3 py-2 text-[11px] text-rose-200">
            <strong>SAFETY HALT:</strong> {String(overview?.diagnostics?.safety_halt_reason)}
          </div>
        )}

        {Array.isArray(overview?.diagnostics?.critical_risk_warnings) &&
          (overview?.diagnostics?.critical_risk_warnings as string[]).length > 0 && (
            <div className="space-y-1 rounded border border-amber-500/60 bg-amber-950/60 px-3 py-2 text-[11px] text-amber-200">
              {(overview?.diagnostics?.critical_risk_warnings as string[]).map((w, idx) => (
                <div key={idx}>{w}</div>
              ))}
            </div>
          )}

        {/* Section Tabs */}
        <div className="flex flex-wrap gap-1 border-b border-slate-800 pb-2">
          {[
            { id: "command", label: "Command Center", icon: Brain },
            { id: "strategies", label: "Strategy Portfolio & Signals", icon: Activity },
            { id: "performance", label: "Performance Intelligence", icon: BarChart3 },
            { id: "projections", label: "Profit Forecast & Monte Carlo", icon: TrendingUp },
            { id: "readiness", label: "Live Readiness Gate", icon: ShieldCheck },
          ].map((t) => {
            const Icon = t.icon;
            return (
              <button
                key={t.id}
                type="button"
                onClick={() => setTab(t.id as typeof tab)}
                className={`inline-flex items-center gap-1.5 rounded px-3 py-1.5 text-xs ${
                  tab === t.id
                    ? "border border-cyan-500/40 bg-cyan-500/15 text-cyan-200"
                    : "text-slate-400 hover:bg-slate-800/60 hover:text-slate-200"
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                {t.label}
              </button>
            );
          })}
        </div>

        {/* TAB 1: COMMAND CENTER */}
        {tab === "command" && (
          <div className="space-y-4 terminal-enter">
            <FuturisticAIRobot
              telemetry={deriveRobotState({
                systemStatus: statusData,
                backendError: statusError,
                fundManager: overview,
              })}
              variant="compact"
              showHudPanels
              testId="fund-manager-ai-robot"
            />
            <div className="grid gap-4 lg:grid-cols-2">
              <div className="terminal-card p-3.5">
                <div className="mb-2 flex items-center justify-between font-semibold text-cyan-300">
                  <span>Engine Health &amp; Cycle Telemetry</span>
                  <span className="text-[11px] text-[var(--text-muted)]">Scans: <SemanticValue kind="info">{overview?.scans_completed ?? 0}</SemanticValue></span>
                </div>
                <div className="grid grid-cols-2 gap-2 text-[11px] text-slate-300">
                  <div>Worker Active: <SemanticValue kind={overview?.diagnostics?.worker_active ? "profit" : "muted"} className="font-bold">{overview?.diagnostics?.worker_active ? "YES (CONTINUOUS)" : "NO (STOPPED)"}</SemanticValue></div>
                  <div>Heartbeat: <strong>{String(overview?.diagnostics?.worker_heartbeat_utc ?? "--")}</strong></div>
                  <div>Cycles Completed: <SemanticValue kind="info" className="font-bold">{overview?.cycles_completed ?? 0}</SemanticValue></div>
                  <div>Cycle Duration: <strong>{String(overview?.diagnostics?.last_cycle_duration_ms ?? 0)} ms</strong></div>
                  <div>Last Scan: <strong>{overview?.last_scan_utc ?? "--"}</strong></div>
                  <div>Next Scan: <strong>{overview?.next_scan_utc ?? "--"}</strong></div>
                  <div>Symbols Scanned: <SemanticValue kind="info" className="font-bold">{String(overview?.diagnostics?.symbols_scanned ?? 0)} / {String(overview?.diagnostics?.symbols_discovered ?? 0)}</SemanticValue></div>
                  <div>Position Capacity: <SemanticValue kind={Number(overview?.diagnostics?.available_position_capacity ?? 0) > 0 ? "profit" : "warning"} className="font-bold">{String(overview?.diagnostics?.available_position_capacity ?? 0)} free ({overview?.open_positions_count ?? 0}/{overview?.risk_profile.max_open_positions ?? 0})</SemanticValue></div>
                  <div>Eligible / Rejected: <SemanticValue kind="profit" className="font-bold">{String(overview?.diagnostics?.eligible_opportunities_count ?? 0)}</SemanticValue> / <SemanticValue kind="warning" className="font-bold">{String(overview?.diagnostics?.rejected_opportunities_count ?? 0)}</SemanticValue></div>
                  <div>Signals (Gen / Rej): <SemanticValue kind="info" className="font-bold">{overview?.signals_generated ?? 0}</SemanticValue> / <SemanticValue kind="warning" className="font-bold">{overview?.signals_rejected ?? 0}</SemanticValue></div>
                  <div>Orders (Acc / Rej): <SemanticValue kind="profit" className="font-bold">{overview?.orders_accepted ?? 0}</SemanticValue> / <SemanticValue kind="loss" className="font-bold">{overview?.orders_rejected ?? 0}</SemanticValue></div>
                  <div>Last Trade: <strong>{overview?.last_successful_trade_utc ?? "--"}</strong></div>
                  <div>Last Error: <SemanticValue kind={overview?.diagnostics?.last_error ? "loss" : "muted"} className="font-bold">{String(overview?.diagnostics?.last_error ?? "None")}</SemanticValue></div>
                </div>
                <div className="mt-2 flex flex-wrap items-center justify-between gap-2 border-t border-slate-800/80 pt-2 text-[10px] text-slate-300">
                  <span>
                    Config v{String(overview?.diagnostics?.config_version ?? 1)} • Daily Lock:{" "}
                    <StatusBadge
                      status={String(
                        (overview?.diagnostics?.daily_ledger as Record<string, unknown> | undefined)
                          ?.lock_state ?? "UNLOCKED"
                      )}
                    />{" "}
                    • Loss Used:{" "}
                    <SemanticValue
                      kind={
                        Number((overview?.diagnostics?.daily_ledger as Record<string, unknown> | undefined)?.daily_loss_used_usd ?? 0) > 0
                          ? "loss"
                          : "muted"
                      }
                    >
                      ${String((overview?.diagnostics?.daily_ledger as Record<string, unknown> | undefined)?.daily_loss_used_usd ?? 0)}
                    </SemanticValue>{" "}
                    /{" "}
                    <SemanticValue kind="info">
                      ${String((overview?.diagnostics?.daily_ledger as Record<string, unknown> | undefined)?.daily_loss_limit_usd ?? 0)}
                    </SemanticValue>{" "}
                    • Target:{" "}
                    <SemanticValue kind="profit">
                      {String((overview?.diagnostics?.daily_ledger as Record<string, unknown> | undefined)?.profit_target_progress_pct ?? 0)}%
                    </SemanticValue>
                  </span>
                  <Link href="/risk" className="text-cyan-300 hover:underline">
                    Risk, Profit Target &amp; Loss Analysis →
                  </Link>
                </div>
                <p className="mt-1 text-[10px] text-amber-300/90">
                  {String(overview?.diagnostics?.local_pc_limitation ?? "")}
                </p>
              </div>

              <div className="terminal-card p-3.5">
                <div className="mb-2 flex items-center justify-between font-semibold text-cyan-300">
                  <span>Best Opportunity Snapshot</span>
                  <Link href="/opportunities" className="text-[11px] text-cyan-300 hover:underline">
                    Open Auto Find →
                  </Link>
                </div>
                {overview?.best_opportunity ? (
                  <div className="space-y-1 text-[11px] text-slate-300">
                    <div className="flex items-center gap-2">
                      <strong className="text-sm text-slate-100">
                        {String(overview.best_opportunity.symbol)} {String(overview.best_opportunity.signal_class)}
                      </strong>
                      <span className="text-cyan-300">Score {String(overview.best_opportunity.score)}/100</span>
                    </div>
                    <div>
                      Entry: {String(overview.best_opportunity.entry_price)} | SL: {String(overview.best_opportunity.stop_loss)} | TP1: {String(overview.best_opportunity.take_profit_1)}
                    </div>
                    <div>
                      Strategy: {String(overview.best_opportunity.selected_strategy)} | Risk: {String(overview.best_opportunity.risk_amount_currency)} {String(overview.best_opportunity.account_currency)}
                    </div>
                  </div>
                ) : (
                  <p className="text-slate-400">No cached scan yet. Run a cycle or scan markets in /opportunities.</p>
                )}
              </div>
            </div>

            <div className="grid gap-4 lg:grid-cols-2">
              <div className="rounded border border-slate-800 bg-[#0d131f] p-3">
                <div className="mb-2 font-semibold text-slate-200">
                  Live Open Positions ({overview?.open_positions.length ?? 0})
                </div>
                <div className="max-h-56 overflow-auto">
                  <table className="w-full text-left text-[11px]">
                    <thead className="border-b border-slate-800 text-slate-400">
                      <tr><th className="py-1">Ticket</th><th className="py-1">Symbol</th><th className="py-1">Dir</th><th className="py-1">Vol</th><th className="py-1">PnL</th></tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/60">
                      {(overview?.open_positions ?? []).map((p) => (
                        <tr key={String(p.position_ticket)}>
                          <td className="py-1">#{String(p.position_ticket)}</td>
                          <td className="py-1 text-slate-200">{String(p.symbol)}</td>
                          <td className="py-1"><TradeDirectionBadge direction={String(p.direction)} /></td>
                          <td className="py-1">{String(p.volume)}</td>
                          <td className="py-1">
                            <PnLValue value={Number(p.floating_pnl ?? 0)} currency="" />
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              <div className="rounded border border-slate-800 bg-[#0d131f] p-3">
                <div className="mb-2 font-semibold text-slate-200">Fund Manager Decision Log</div>
                <div className="max-h-56 space-y-1.5 overflow-auto text-[11px]">
                  {(overview?.recent_decisions ?? []).map((d) => (
                    <div key={d.decision_id} className="rounded bg-[#090d16] p-2">
                      <div className="flex justify-between text-[10px] text-slate-400">
                        <span>{d.action} {d.symbol ? `· ${d.symbol}` : ""}</span>
                        <span>{d.timestamp_utc.slice(0, 19)}</span>
                      </div>
                      <div className="text-slate-200">{d.detail}</div>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        )}

        {/* TAB 2: STRATEGY PORTFOLIO & INTERNAL SIGNALS */}
        {tab === "strategies" && (
          <div className="space-y-4 terminal-enter">
            <div className="rounded border border-slate-800 bg-[#0d131f] p-3">
              <div className="mb-2 font-semibold text-slate-200">
                Strategy Portfolio Allocation ({strategies.length})
              </div>
              <div className="max-h-80 overflow-auto">
                <table className="w-full text-left text-[11px]">
                  <thead className="border-b border-slate-800 text-slate-400">
                    <tr>
                      <th className="py-1">ID</th>
                      <th className="py-1">Category</th>
                      <th className="py-1">Status</th>
                      <th className="py-1">Weight</th>
                      <th className="py-1">Sample</th>
                      <th className="py-1">Win% (95% CI)</th>
                      <th className="py-1">PF</th>
                      <th className="py-1">Toggle</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/60">
                    {strategies.map((s) => (
                      <tr key={s.strategy_id}>
                        <td className="py-1 font-semibold text-slate-200">{s.strategy_id}</td>
                        <td className="py-1 text-slate-400">{s.category}</td>
                        <td className="py-1"><StatusBadge status={s.status_class} /></td>
                        <td className="py-1">{s.allocation_weight}</td>
                        <td className="py-1">{s.sample_size}</td>
                        <td className="py-1">
                          {s.win_rate_pct}% ({s.win_rate_ci_low_pct}–{s.win_rate_ci_high_pct}%)
                        </td>
                        <td className="py-1">{s.profit_factor}</td>
                        <td className="py-1">
                          <button
                            type="button"
                            onClick={() => void toggleStrategy(s.strategy_id, !s.enabled)}
                            className={`rounded border px-2 py-0.5 text-[10px] ${
                              s.enabled
                                ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-300"
                                : "border-slate-700 bg-slate-800 text-slate-400"
                            }`}
                          >
                            {s.enabled ? "ENABLED" : "DISABLED"}
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="rounded border border-slate-800 bg-[#0d131f] p-3">
              <div className="mb-2 font-semibold text-slate-200">
                Internal Copy-Trading Signal Queue ({signals.length})
              </div>
              <div className="max-h-64 overflow-auto">
                <table className="w-full text-left text-[11px]">
                  <thead className="border-b border-slate-800 text-slate-400">
                    <tr>
                      <th className="py-1">Signal</th>
                      <th className="py-1">Provider</th>
                      <th className="py-1">Symbol</th>
                      <th className="py-1">Dir</th>
                      <th className="py-1">Risk</th>
                      <th className="py-1">Consumer Status</th>
                      <th className="py-1">Reason</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/60">
                    {signals.map((sg) => (
                      <tr key={sg.signal_id}>
                        <td className="py-1">{sg.signal_id}</td>
                        <td className="py-1 text-cyan-300">{sg.provider_strategy}</td>
                        <td className="py-1 text-slate-200">{sg.symbol}</td>
                        <td className="py-1">{sg.direction}</td>
                        <td className="py-1">{sg.risk_amount_currency}</td>
                        <td className="py-1"><StatusBadge status={sg.consumer_status} /></td>
                        <td className="py-1 text-slate-400">{sg.consumer_reason || "--"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        )}

        {/* TAB 3: PERFORMANCE INTELLIGENCE */}
        {tab === "performance" && perf && (
          <div className="space-y-4 terminal-enter">
            <div className="flex flex-wrap items-center gap-2 rounded border border-slate-800 bg-[#0b101b] p-2.5">
              <select value={perfPeriod} onChange={(e) => setPerfPeriod(e.target.value)} className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-200">
                <option value="today">Today</option>
                <option value="7d">Last 7 Days</option>
                <option value="30d">Last 30 Days</option>
                <option value="90d">Last 90 Days</option>
                <option value="all">All Time</option>
              </select>
              <select value={perfMode} onChange={(e) => setPerfMode(e.target.value)} className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-200">
                <option value="MT5_DEMO">MT5_DEMO</option>
                <option value="PAPER">PAPER</option>
              </select>
              <select value={perfCat} onChange={(e) => setPerfCat(e.target.value)} className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-200">
                <option value="">All Asset Classes</option>
                <option value="FOREX">FOREX</option>
                <option value="CRYPTO">CRYPTO</option>
                <option value="METALS">METALS</option>
              </select>
              <span className={`ml-auto rounded px-2 py-0.5 text-[10px] ${perf.sample_reliable ? "bg-emerald-500/15 text-emerald-300" : "bg-amber-500/15 text-amber-300"}`}>
                Sample: {perf.total_trades}/{perf.minimum_reliable_sample} ({perf.sample_reliable ? "STATISTICALLY RELIABLE" : "SMALL SAMPLE"})
              </span>
            </div>

            <div className="grid gap-2 sm:grid-cols-3 lg:grid-cols-6">
              <div className="rounded border border-slate-800 bg-[#0d131f] p-2">
                <div className="text-[10px] text-slate-400">Total / W / L / BE</div>
                <div className="mt-0.5 font-semibold text-slate-100 tabular-nums">
                  {perf.total_trades} (<SemanticValue kind="profit">{perf.winning_trades}</SemanticValue>/
                  <SemanticValue kind="loss">{perf.losing_trades}</SemanticValue>/
                  <SemanticValue kind="muted">{perf.breakeven_trades}</SemanticValue>)
                </div>
              </div>
              <div className="rounded border border-slate-800 bg-[#0d131f] p-2">
                <div className="text-[10px] text-slate-400">Win Rate (95% CI)</div>
                <div className="mt-0.5 font-semibold tabular-nums">
                  <SemanticValue kind="info">{perf.win_rate_pct}%</SemanticValue>{" "}
                  <span className="text-[10px] text-slate-400">({perf.win_rate_ci_95[0]}–{perf.win_rate_ci_95[1]}%)</span>
                </div>
              </div>
              <div className="rounded border border-slate-800 bg-[#0d131f] p-2">
                <div className="text-[10px] text-slate-400">Net Profit (Realized)</div>
                <div className="mt-0.5 font-semibold tabular-nums">
                  <PnLValue value={perf.net_profit} currency={` ${perf.currency}`} />
                </div>
              </div>
              <div className="rounded border border-slate-800 bg-[#0d131f] p-2">
                <div className="text-[10px] text-slate-400">Profit Factor / Exp</div>
                <div className="mt-0.5 font-semibold tabular-nums">
                  <SemanticValue kind={perf.profit_factor >= 1 ? "profit" : "loss"}>{perf.profit_factor}</SemanticValue> /{" "}
                  <PnLValue value={perf.expectancy} currency="" />
                </div>
              </div>
              <div className="rounded border border-slate-800 bg-[#0d131f] p-2">
                <div className="text-[10px] text-slate-400">Sharpe / Sortino</div>
                <div className="mt-0.5 font-semibold tabular-nums">
                  <SemanticValue kind={perf.sharpe_ratio >= 0 ? "info" : "loss"}>{perf.sharpe_ratio}</SemanticValue> /{" "}
                  <SemanticValue kind={perf.sortino_ratio >= 0 ? "info" : "loss"}>{perf.sortino_ratio}</SemanticValue>
                </div>
              </div>
              <div className="rounded border border-slate-800 bg-[#0d131f] p-2">
                <div className="text-[10px] text-slate-400">Max DD / Avg R</div>
                <div className="mt-0.5 font-semibold tabular-nums">
                  <DrawdownValue value={perf.max_drawdown_pct} limit={5} /> /{" "}
                  <PnLValue value={perf.average_r_multiple} currency="" />R
                </div>
              </div>
              <div className="rounded border border-slate-800 bg-[#0d131f] p-2">
                <div className="text-[10px] text-slate-400">Avg Win / Avg Loss</div>
                <div className="mt-0.5 font-semibold tabular-nums">
                  <SemanticValue kind="profit">{perf.average_win}</SemanticValue> /{" "}
                  <SemanticValue kind="loss">{perf.average_loss}</SemanticValue>
                </div>
              </div>
              <div className="rounded border border-slate-800 bg-[#0d131f] p-2">
                <div className="text-[10px] text-slate-400">Largest W / L</div>
                <div className="mt-0.5 font-semibold tabular-nums">
                  <SemanticValue kind="profit">{perf.largest_win}</SemanticValue> /{" "}
                  <SemanticValue kind="loss">{perf.largest_loss}</SemanticValue>
                </div>
              </div>
              <div className="rounded border border-slate-800 bg-[#0d131f] p-2">
                <div className="text-[10px] text-slate-400">Consec W / L</div>
                <div className="mt-0.5 font-semibold tabular-nums">
                  <SemanticValue kind="profit">{perf.consecutive_wins}</SemanticValue> /{" "}
                  <SemanticValue kind="loss">{perf.consecutive_losses}</SemanticValue>
                </div>
              </div>
              <div className="rounded border border-slate-800 bg-[#0d131f] p-2">
                <div className="text-[10px] text-slate-400">Recovery Factor</div>
                <div className="mt-0.5 font-semibold tabular-nums">
                  <SemanticValue kind={perf.recovery_factor >= 1 ? "profit" : "warning"}>{perf.recovery_factor}</SemanticValue>
                </div>
              </div>
              <div className="rounded border border-slate-800 bg-[#0d131f] p-2">
                <div className="text-[10px] text-slate-400">Avg Hold (min)</div>
                <div className="mt-0.5 font-semibold text-slate-100 tabular-nums">{perf.avg_holding_minutes}</div>
              </div>
              <div className="rounded border border-slate-800 bg-[#0d131f] p-2">
                <div className="text-[10px] text-slate-400">Costs (Comm/Swap/Slip)</div>
                <div className="mt-0.5 font-semibold tabular-nums">
                  <SemanticValue kind="risk">{perf.total_commission}/{perf.total_swap}/{perf.total_slippage_cost}</SemanticValue>
                </div>
              </div>
            </div>

            <div className="rounded border border-slate-800 bg-[#0d131f] p-3">
              <div className="mb-2 font-semibold text-slate-200">Strategy Ranking &amp; Comparison (Reconciled Closed Trades)</div>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-[11px]">
                  <thead className="border-b border-slate-800 text-slate-400">
                    <tr>
                      <th className="py-1">Strategy</th>
                      <th className="py-1">Trades</th>
                      <th className="py-1">Win% (95% CI)</th>
                      <th className="py-1">Net Profit</th>
                      <th className="py-1">PF</th>
                      <th className="py-1">Expectancy</th>
                      <th className="py-1">Max DD</th>
                      <th className="py-1">Avg R</th>
                      <th className="py-1">Sharpe</th>
                      <th className="py-1">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/60">
                    {perf.strategy_comparison.length === 0 ? (
                      <tr><td colSpan={10} className="py-3 text-center text-slate-500">No closed trades recorded for selected filters.</td></tr>
                    ) : (
                      perf.strategy_comparison.map((row) => (
                        <tr key={row.strategy_id}>
                          <td className="py-1 font-semibold text-slate-200">{row.strategy_id}</td>
                          <td className="py-1">{row.total_trades}</td>
                          <td className="py-1">{row.win_rate_pct}% ({row.win_rate_ci_low_pct}–{row.win_rate_ci_high_pct}%)</td>
                          <td className="py-1"><PnLValue value={row.net_profit} currency="" /></td>
                          <td className="py-1"><SemanticValue kind={row.profit_factor >= 1 ? "profit" : "loss"}>{row.profit_factor}</SemanticValue></td>
                          <td className="py-1"><PnLValue value={row.expectancy} currency="" /></td>
                          <td className="py-1"><DrawdownValue value={row.max_drawdown_pct} limit={5} /></td>
                          <td className="py-1">{row.avg_r_multiple}R</td>
                          <td className="py-1">{row.sharpe_ratio}</td>
                          <td className="py-1"><StatusBadge status={row.status_class} /></td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        )}

        {/* TAB 4: PROFIT FORECAST & MONTE CARLO */}
        {tab === "projections" && (
          <div className="space-y-4 terminal-enter">
            <div className="grid gap-3 rounded border border-slate-800 bg-[#0d131f] p-3 sm:grid-cols-3 lg:grid-cols-7">
              <label className="space-y-1 text-[10px] text-slate-400">
                <span>Initial Capital</span>
                <input type="number" value={projCap} onChange={(e) => setProjCap(Number(e.target.value))} className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-xs text-slate-100" />
              </label>
              <label className="space-y-1 text-[10px] text-slate-400">
                <span>Win Rate %</span>
                <input type="number" value={projWr} onChange={(e) => setProjWr(Number(e.target.value))} className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-xs text-slate-100" />
              </label>
              <label className="space-y-1 text-[10px] text-slate-400">
                <span>Avg Win ($)</span>
                <input type="number" value={projWin} onChange={(e) => setProjWin(Number(e.target.value))} className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-xs text-slate-100" />
              </label>
              <label className="space-y-1 text-[10px] text-slate-400">
                <span>Avg Loss ($)</span>
                <input type="number" value={projLoss} onChange={(e) => setProjLoss(Number(e.target.value))} className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-xs text-slate-100" />
              </label>
              <label className="space-y-1 text-[10px] text-slate-400">
                <span>Trades / Month</span>
                <input type="number" value={projTradesM} onChange={(e) => setProjTradesM(Number(e.target.value))} className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-xs text-slate-100" />
              </label>
              <label className="space-y-1 text-[10px] text-slate-400">
                <span>Cost / Trade ($)</span>
                <input type="number" value={projCost} onChange={(e) => setProjCost(Number(e.target.value))} className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-xs text-slate-100" />
              </label>
              <div className="flex flex-col justify-end gap-1">
                <label className="flex items-center gap-1 text-[10px] text-slate-300">
                  <input type="checkbox" checked={projCompounding} onChange={(e) => setProjCompounding(e.target.checked)} />
                  Compounding
                </label>
                <button type="button" disabled={busy} onClick={() => void runProjection()} className="rounded bg-cyan-600 px-2 py-1 font-semibold text-white hover:bg-cyan-500">
                  Simulate
                </button>
              </div>
            </div>

            {projection && (
              <>
                <div className="rounded border border-amber-500/40 bg-amber-500/10 p-2.5 text-[11px] text-amber-200">
                  <strong>{projection.is_hypothetical ? "HYPOTHETICAL SIMULATION" : "HISTORICAL CALIBRATION"}:</strong>{" "}
                  {projection.data_basis_note} — {projection.disclaimer}
                </div>
                <div className="grid gap-4 lg:grid-cols-3">
                  {projection.scenarios.map((sc) => (
                    <div key={sc.name} className="rounded border border-slate-800 bg-[#0d131f] p-3">
                      <div className="font-semibold text-cyan-300">{sc.name} Scenario</div>
                      <div className="mb-2 text-[10px] text-slate-400">{sc.assumptions}</div>
                      <table className="w-full text-left text-[11px]">
                        <thead className="border-b border-slate-800 text-slate-400">
                          <tr><th className="py-1">Mo</th><th className="py-1">Net</th><th className="py-1">Costs</th><th className="py-1">Ending</th></tr>
                        </thead>
                        <tbody className="divide-y divide-slate-800/60">
                          {sc.horizons.map((h) => (
                            <tr key={h.months}>
                              <td className="py-1">{h.months}M</td>
                              <td className={h.estimated_net_profit >= 0 ? "text-emerald-300" : "text-rose-300"}>{h.estimated_net_profit}</td>
                              <td className="py-1 text-slate-400">{h.estimated_costs}</td>
                              <td className="py-1 font-semibold text-slate-100">{h.estimated_ending_capital}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  ))}
                </div>
                <div className="rounded border border-slate-800 bg-[#0d131f] p-3">
                  <div className="mb-1 font-semibold text-slate-200">
                    Monte Carlo ({projection.monte_carlo.simulations} Paths · {projection.monte_carlo.horizon_months}M · {projection.monte_carlo.data_basis})
                  </div>
                  <div className="grid gap-2 sm:grid-cols-3 lg:grid-cols-6 text-[11px]">
                    <div>P10 Capital: <strong className="text-rose-300">{projection.monte_carlo.p10_ending_capital}</strong></div>
                    <div>Median Capital: <strong className="text-cyan-300">{projection.monte_carlo.median_ending_capital}</strong></div>
                    <div>P90 Capital: <strong className="text-emerald-300">{projection.monte_carlo.p90_ending_capital}</strong></div>
                    <div>P(DD ≥ 5%): <strong>{projection.monte_carlo.prob_dd_5pct}%</strong></div>
                    <div>P(DD ≥ 10%): <strong>{projection.monte_carlo.prob_dd_10pct}%</strong></div>
                    <div>P(DD ≥ 20%): <strong>{projection.monte_carlo.prob_dd_20pct}%</strong></div>
                  </div>
                </div>
              </>
            )}
          </div>
        )}

        {/* TAB 5: LIVE READINESS GATE */}
        {tab === "readiness" && readiness && (
          <div className="space-y-3 rounded border border-slate-800 bg-[#0d131f] p-4 terminal-enter">
            <div className="flex items-center justify-between">
              <div className="font-semibold text-slate-100">
                LIVE Account Readiness Gate (Default: MT5_DEMO Only)
              </div>
              <StatusBadge status={readiness.ready_for_live ? "approved" : "disabled"} />
            </div>
            <div className="space-y-2">
              {readiness.checks.map((c) => (
                <div key={c.id} className="flex items-center justify-between rounded bg-[#090d16] px-3 py-2">
                  <div>
                    <div className="text-slate-200">{c.label}</div>
                    <div className="text-[10px] text-slate-400">{c.detail}</div>
                  </div>
                  <StatusBadge status={c.passed ? "approved" : "rejected"} />
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </TerminalShell>
  );
}
