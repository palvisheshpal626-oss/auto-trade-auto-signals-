"use client";

import { useCallback, useEffect, useState } from "react";
import { GlobalMarketSelector } from "@/components/GlobalMarketSelector";
import {
  DrawdownValue,
  PnLValue,
  SemanticValue,
} from "@/components/SemanticValue";
import { StatusBadge } from "@/components/StatusBadge";
import { TerminalShell } from "@/components/TerminalShell";
import type { SystemStatusResponse } from "@/lib/types";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000";

interface PortfolioReport {
  execution_mode: string;
  account: {
    currency: string;
    balance: number;
    equity: number;
    floating_pnl: number;
    realized_pnl: number;
    total_pnl: number;
    daily_pnl: number;
    weekly_pnl: number;
    monthly_pnl: number;
    total_return_pct: number;
  };
  drawdown: {
    current_drawdown_pct: number;
    max_drawdown_pct: number;
    ulcer_index: number;
    consecutive_wins: number;
    consecutive_losses: number;
  };
  trades: {
    total_trades: number;
    win_rate: number;
    profit_factor: number;
    expectancy: number;
    sharpe_ratio: number;
    sortino_ratio: number;
    calmar_ratio: number;
    recovery_factor: number;
    sample_warning?: string | null;
  };
  strategy_attribution: {
    strategy_id: string;
    total_trades: number;
    win_rate: number;
    net_pnl: number;
    profit_factor: number;
    status_label: string;
  }[];
  symbol_attribution: {
    symbol: string;
    total_trades: number;
    win_rate: number;
    net_pnl: number;
    long_pnl: number;
    short_pnl: number;
  }[];
}

interface LearningOverview {
  champion?: { model_id: string; model_name: string; version: string } | null;
  candidates: {
    model_id: string;
    model_name: string;
    version: string;
    role: string;
    oos_expectancy: number;
    oos_sharpe: number;
    human_approved: boolean;
  }[];
  evaluations_count: number;
  verified_training_trades?: number;
  shadow_observations_count?: number;
  learning_paused?: boolean;
  optimization_paused?: boolean;
  monitoring_active?: boolean;
  last_learning_update_utc?: string | null;
  last_training_utc?: string | null;
  river_online?: {
    library: string;
    samples_learned: number;
    skipped_breakeven?: number;
    duplicate_blocked?: number;
    accuracy: number | null;
    log_loss: number | null;
    majority_baseline_accuracy?: number | null;
    constant_baseline_log_loss?: number | null;
    beats_majority_baseline?: boolean;
    beats_logloss_baseline?: boolean;
    last_updated_utc: string | null;
  };
  last_feature_drift?: {
    status: string;
    ks_statistic: number;
    p_value: number;
    psi: number;
    wasserstein: number;
  } | null;
  optimization_jobs?: {
    job_id: string;
    strategy_id: string;
    symbol: string;
    timeframe: string;
    status: string;
    current_trial: number;
    total_trials: number;
    oos_expectancy: number | null;
    oos_win_rate_pct: number | null;
    sample_trades?: number;
    mlflow_run_id: string | null;
    mlflow_status?: string;
    mlflow_error?: string | null;
    rejection_reason: string | null;
  }[];
  last_drift?: {
    drift_detected: boolean;
    baseline_win_rate: number;
    recent_win_rate: number;
    p_value: number;
    recommendation: string;
  } | null;
  human_gate_enforced: boolean;
}

export default function PortfolioPage() {
  const [statusData, setStatusData] = useState<SystemStatusResponse | null>(null);
  const [backendError, setBackendError] = useState<string | null>(null);

  const [mode, setMode] = useState("PAPER");
  const [symbolFilter, setSymbolFilter] = useState("");
  const [report, setReport] = useState<PortfolioReport | null>(null);
  const [learning, setLearning] = useState<LearningOverview | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  const [pnlPeriod, setPnlPeriod] = useState("LAST_24H");
  const [periodPnl, setPeriodPnl] = useState<{
    period_key: string;
    period_start_utc: string | null;
    period_end_utc: string;
    reset_timestamp_utc: string | null;
    data_status: string;
    data_warning?: string | null;
    total_closed_trades: number;
    winning_trades: number;
    losing_trades: number;
    breakeven_trades: number;
    win_rate: number;
    realized_gross_profit: number;
    commission: number;
    swap: number;
    fees: number;
    realized_net_pnl: number;
    avg_win: number;
    avg_loss: number;
    profit_factor: number;
    max_drawdown_pct: number | null;
    floating_pnl: number;
    trades: {
      trade_id: string;
      symbol: string;
      direction: string;
      volume: number;
      gross_profit: number;
      commission: number;
      swap: number;
      fees: number;
      net_pnl: number;
      exit_time_utc: string;
    }[];
  } | null>(null);
  const [snapshots, setSnapshots] = useState<{
    snapshot_id: string;
    created_at_utc: string;
    trigger_type: string;
    period_key: string;
    total_closed_trades: number;
    net_pnl: number;
    win_rate: number;
    profit_factor: number;
  }[]>([]);
  const [resetConfirmOpen, setResetConfirmOpen] = useState(false);
  const [selectedSnapshot, setSelectedSnapshot] = useState<Record<string, unknown> | null>(null);
  const [compareA, setCompareA] = useState("");
  const [compareB, setCompareB] = useState("");
  const [compareResult, setCompareResult] = useState<{
    deltas: {
      trades_delta: number;
      net_pnl_delta: number;
      gross_profit_delta: number;
      costs_delta: number;
      win_rate_delta: number;
      profit_factor_delta: number;
    };
  } | null>(null);
  const [strategyProfiles, setStrategyProfiles] = useState<{
    strategy_id: string;
    actual_trades: number;
    win_rate_pct: number | null;
    non_breakeven_win_rate_pct: number | null;
    net_expectancy: number;
    profit_factor: number;
    shadow_observations: number;
    shadow_win_rate_pct: number | null;
    evidence_quality: string;
    status: string;
  }[]>([]);
  const [shadowRecords, setShadowRecords] = useState<{
    shadow_id: string;
    symbol: string;
    timeframe: string;
    strategy_id: string;
    direction: string;
    rejection_stage: string;
    hypothetical_outcome: string;
    hypothetical_net_r: number | null;
    signal_timestamp_utc: string;
  }[]>([]);
  const [learningEvents, setLearningEvents] = useState<{
    event_id: string;
    event_type: string;
    symbol: string | null;
    strategy_id: string | null;
    message: string;
    timestamp_utc: string;
  }[]>([]);
  const [optStrategy, setOptStrategy] = useState("TF_01");
  const [optSymbol, setOptSymbol] = useState("EURUSD");
  const [optTimeframe, setOptTimeframe] = useState("M15");
  const [eventFilter, setEventFilter] = useState("");
  const [lossSummary, setLossSummary] = useState<{
    total_losses_analyzed: number;
    avoidable_count: number;
    valid_strategy_losses_count: number;
    category_counts: Record<string, number>;
    recurring_mistakes: { category: string; count: number }[];
    recent_lessons: { lesson_id: string; symbol: string; strategy_id: string; category: string; avoidable: boolean; net_pnl: number; lesson_text: string }[];
  } | null>(null);
  const [scannerCov, setScannerCov] = useState<{
    batch_number: number;
    unique_scanned_count: number;
    total_discovered: number;
  } | null>(null);

  const fmtIST = (iso: string | null | undefined) => {
    if (!iso) return "--";
    try {
      return new Date(iso).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" }) + " IST";
    } catch {
      return iso;
    }
  };

  const loadAll = useCallback(async () => {
    try {
      const [sysRes, repRes, lrnRes, pnlRes, snapRes, stratRes, shdRes, evRes, lossRes, scRes] = await Promise.all([
        fetch(`${API_BASE}/api/v1/system/status`),
        fetch(`${API_BASE}/api/v1/portfolio/report?execution_mode=${mode}`),
        fetch(`${API_BASE}/api/v1/learning/overview`),
        fetch(`${API_BASE}/api/v1/portfolio/pnl-period?period=${encodeURIComponent(pnlPeriod)}`),
        fetch(`${API_BASE}/api/v1/portfolio/pnl-snapshots?limit=30`),
        fetch(`${API_BASE}/api/v1/learning/strategies`),
        fetch(`${API_BASE}/api/v1/learning/shadow?limit=30`),
        fetch(`${API_BASE}/api/v1/learning/events?limit=40`),
        fetch(`${API_BASE}/api/v1/learning/losses`),
        fetch(`${API_BASE}/api/v1/scanner/overview`),
      ]);
      if (sysRes.ok) {
        setStatusData(await sysRes.json());
        setBackendError(null);
      }
      if (repRes.ok) setReport(await repRes.json());
      if (lrnRes.ok) setLearning(await lrnRes.json());
      if (pnlRes.ok) setPeriodPnl(await pnlRes.json());
      if (snapRes.ok) {
        const sd = await snapRes.json();
        setSnapshots(sd.snapshots ?? []);
      }
      if (stratRes.ok) {
        const st = await stratRes.json();
        setStrategyProfiles(st.strategies ?? []);
      }
      if (shdRes.ok) {
        const sh = await shdRes.json();
        setShadowRecords(sh.records ?? []);
      }
      if (evRes.ok) {
        const ev = await evRes.json();
        setLearningEvents(ev.events ?? []);
      }
      if (lossRes.ok) setLossSummary(await lossRes.json());
      if (scRes.ok) setScannerCov(await scRes.json());
    } catch (err) {
      setBackendError(err instanceof Error ? err.message : "Backend unreachable");
    }
  }, [mode, pnlPeriod]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleEvaluate = async () => {
    const res = await fetch(`${API_BASE}/api/v1/learning/evaluate-trades`, { method: "POST" });
    if (res.ok) {
      const evs = await res.json();
      setMsg(`Evaluated ${evs.length} newly closed trade(s).`);
      await loadAll();
    }
  };

  const handleDrift = async () => {
    const res = await fetch(`${API_BASE}/api/v1/learning/drift-check`, { method: "POST" });
    if (res.ok) {
      const d = await res.json();
      setMsg(`Drift Check: ${d.recommendation}`);
      await loadAll();
    }
  };

  const handlePromote = async (modelId: string) => {
    if (!window.confirm(`Confirm human approval to promote ${modelId} to CHAMPION?`)) return;
    const res = await fetch(`${API_BASE}/api/v1/learning/promote`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ model_id: modelId, confirm: true, reason: "Operator UI approval" }),
    });
    setMsg(res.ok ? `Promoted ${modelId} to CHAMPION.` : `Promotion failed: ${await res.text()}`);
    await loadAll();
  };

  return (
    <TerminalShell statusData={statusData} backendError={backendError}>
      <div className="space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-lg font-semibold text-slate-100">
              M20 Portfolio Analytics &amp; M21 Self-Learning Governance
            </h1>
            <p className="font-mono text-xs text-slate-400">
              Strict Paper/Demo/Live Separation • Strategy &amp; Symbol Attribution • Human-Gated Champion/Challenger
            </p>
          </div>
          <select
            value={mode}
            onChange={(e) => setMode(e.target.value)}
            className="rounded border border-slate-700 bg-slate-900 px-3 py-1.5 font-mono text-xs text-slate-100"
          >
            <option value="PAPER">MODE: PAPER</option>
            <option value="MT5_DEMO">MODE: MT5_DEMO</option>
            <option value="MT5_LIVE">MODE: MT5_LIVE</option>
          </select>
        </div>

        {/* Period PnL Tracking, Reset PnL & Persistent Snapshots */}
        <section className="space-y-3 rounded border border-slate-800 bg-[#0b101b] p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-cyan-200">
                MT5 Period PnL Tracking &amp; Reporting Baseline
              </h2>
              <p className="font-mono text-[11px] text-slate-400">
                Last Reset (IST): {fmtIST(periodPnl?.reset_timestamp_utc)} • Data Status: {periodPnl?.data_status ?? "LOADING"}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2 font-mono text-xs">
              <select
                aria-label="PnL Reporting Period"
                value={pnlPeriod}
                onChange={(e) => setPnlPeriod(e.target.value)}
                className="rounded border border-slate-700 bg-slate-900 px-2.5 py-1 text-slate-100"
              >
                <option value="LAST_24H">Last 24 Hours</option>
                <option value="LAST_2D">Last 2 Days</option>
                <option value="LAST_4D">Last 4 Days</option>
                <option value="LAST_7D">Last 7 Days</option>
                <option value="LAST_30D">Last 30 Days</option>
                <option value="ALL_TIME">All Time</option>
                <option value="SINCE_LAST_RESET">Since Last Reset</option>
              </select>
              <button
                type="button"
                onClick={() => setResetConfirmOpen(true)}
                className="rounded border border-amber-500/40 bg-amber-500/15 px-3 py-1 font-semibold text-amber-200 hover:bg-amber-500/25"
              >
                Reset PnL
              </button>
            </div>
          </div>

          {periodPnl?.data_warning && (
            <div className="rounded border border-amber-500/40 bg-amber-500/10 px-3 py-1.5 font-mono text-xs text-amber-200">
              {periodPnl.data_warning}
            </div>
          )}

          {periodPnl && (
            <div className="grid grid-cols-2 gap-2.5 font-mono sm:grid-cols-4 lg:grid-cols-7">
              <div className="rounded border border-slate-800 bg-slate-950/60 p-2">
                <div className="text-[10px] text-slate-400">Realized Net PnL</div>
                <div className="mt-0.5 text-sm font-semibold">
                  <PnLValue value={periodPnl.realized_net_pnl} currency="$" />
                </div>
              </div>
              <div className="rounded border border-slate-800 bg-slate-950/60 p-2">
                <div className="text-[10px] text-slate-400">Realized Gross</div>
                <div className="mt-0.5 text-sm font-semibold">
                  <PnLValue value={periodPnl.realized_gross_profit} currency="$" />
                </div>
              </div>
              <div className="rounded border border-slate-800 bg-slate-950/60 p-2">
                <div className="text-[10px] text-slate-400">Comm / Swap / Fees</div>
                <div className="mt-0.5 text-xs text-slate-200">
                  {periodPnl.commission.toFixed(2)} / {periodPnl.swap.toFixed(2)} / {periodPnl.fees.toFixed(2)}
                </div>
              </div>
              <div className="rounded border border-slate-800 bg-slate-950/60 p-2">
                <div className="text-[10px] text-slate-400">Closed (W / L / BE)</div>
                <div className="mt-0.5 text-xs text-slate-100">
                  {periodPnl.total_closed_trades} ({periodPnl.winning_trades}/{periodPnl.losing_trades}/{periodPnl.breakeven_trades})
                </div>
              </div>
              <div className="rounded border border-slate-800 bg-slate-950/60 p-2">
                <div className="text-[10px] text-slate-400">Win Rate / PF</div>
                <div className="mt-0.5 text-xs text-slate-100">
                  {periodPnl.win_rate.toFixed(1)}% / {periodPnl.profit_factor.toFixed(2)}
                </div>
              </div>
              <div className="rounded border border-slate-800 bg-slate-950/60 p-2">
                <div className="text-[10px] text-slate-400">Avg Win / Avg Loss</div>
                <div className="mt-0.5 text-xs text-slate-100">
                  ${periodPnl.avg_win.toFixed(2)} / ${periodPnl.avg_loss.toFixed(2)}
                </div>
              </div>
              <div className="rounded border border-slate-800 bg-slate-950/60 p-2">
                <div className="text-[10px] text-slate-400">Floating PnL (Open)</div>
                <div className="mt-0.5 text-sm font-semibold">
                  <PnLValue value={periodPnl.floating_pnl} currency="$" />
                </div>
              </div>
            </div>
          )}

          {/* PnL History Snapshots & Comparison */}
          <div className="space-y-2 border-t border-slate-800 pt-3 font-mono text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-semibold text-slate-200">
                PnL History Snapshots ({snapshots.length})
              </span>
              {snapshots.length >= 2 && (
                <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                  <select
                    value={compareA}
                    onChange={(e) => setCompareA(e.target.value)}
                    className="rounded border border-slate-700 bg-slate-900 px-2 py-0.5 text-slate-200"
                  >
                    <option value="">Compare A...</option>
                    {snapshots.map((s) => (
                      <option key={s.snapshot_id} value={s.snapshot_id}>
                        {s.snapshot_id.slice(-12)} (${s.net_pnl.toFixed(2)})
                      </option>
                    ))}
                  </select>
                  <select
                    value={compareB}
                    onChange={(e) => setCompareB(e.target.value)}
                    className="rounded border border-slate-700 bg-slate-900 px-2 py-0.5 text-slate-200"
                  >
                    <option value="">Compare B...</option>
                    {snapshots.map((s) => (
                      <option key={s.snapshot_id} value={s.snapshot_id}>
                        {s.snapshot_id.slice(-12)} (${s.net_pnl.toFixed(2)})
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    disabled={!compareA || !compareB}
                    onClick={async () => {
                      const r = await fetch(
                        `${API_BASE}/api/v1/portfolio/pnl-snapshots/compare?a=${encodeURIComponent(compareA)}&b=${encodeURIComponent(compareB)}`
                      );
                      if (r.ok) setCompareResult(await r.json());
                    }}
                    className="rounded border border-cyan-500/40 bg-cyan-500/15 px-2 py-0.5 text-cyan-200 disabled:opacity-40"
                  >
                    Compare
                  </button>
                </div>
              )}
            </div>

            {compareResult && (
              <div className="rounded border border-cyan-500/30 bg-cyan-500/10 p-2 text-[11px] text-cyan-100">
                Comparison Delta (B − A): Trades {compareResult.deltas.trades_delta >= 0 ? "+" : ""}{compareResult.deltas.trades_delta} | Net PnL {compareResult.deltas.net_pnl_delta >= 0 ? "+" : ""}${compareResult.deltas.net_pnl_delta.toFixed(2)} | Win Rate {compareResult.deltas.win_rate_delta >= 0 ? "+" : ""}{compareResult.deltas.win_rate_delta.toFixed(2)}% | PF {compareResult.deltas.profit_factor_delta >= 0 ? "+" : ""}{compareResult.deltas.profit_factor_delta.toFixed(2)}
              </div>
            )}

            {snapshots.length > 0 && (
              <div className="max-h-44 overflow-auto">
                <table className="w-full text-left text-[11px]">
                  <thead className="border-b border-slate-800 text-slate-400">
                    <tr>
                      <th className="py-1">Snapshot ID</th>
                      <th className="py-1">Reset / Saved (IST)</th>
                      <th className="py-1">Period</th>
                      <th className="py-1">Trades</th>
                      <th className="py-1">Net PnL</th>
                      <th className="py-1">Win Rate</th>
                      <th className="py-1">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/60">
                    {snapshots.map((s) => (
                      <tr key={s.snapshot_id}>
                        <td className="py-1 text-slate-300">{s.snapshot_id}</td>
                        <td className="py-1 text-slate-400">{fmtIST(s.created_at_utc)}</td>
                        <td className="py-1 text-slate-300">{s.period_key}</td>
                        <td className="py-1 text-slate-200">{s.total_closed_trades}</td>
                        <td className="py-1"><PnLValue value={s.net_pnl} currency="$" /></td>
                        <td className="py-1 text-slate-200">{s.win_rate.toFixed(1)}%</td>
                        <td className="py-1">
                          <button
                            type="button"
                            onClick={async () => {
                              const r = await fetch(`${API_BASE}/api/v1/portfolio/pnl-snapshots/${encodeURIComponent(s.snapshot_id)}`);
                              if (r.ok) setSelectedSnapshot(await r.json());
                            }}
                            className="rounded border border-slate-700 bg-slate-900 px-2 py-0.5 text-[10px] text-cyan-300 hover:bg-slate-800"
                          >
                            View Trades
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </section>

        {resetConfirmOpen && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
            <div className="max-w-md space-y-3 rounded border border-amber-500/40 bg-[#0b101b] p-4 font-mono text-xs text-slate-200 shadow-xl">
              <div className="font-semibold text-amber-300">Confirm PnL Reporting Reset</div>
              <p className="text-slate-300">
                The current PnL reporting period will be archived into a persistent PnL History snapshot, and a new reporting baseline will start from now.
              </p>
              <p className="text-[11px] text-cyan-300">
                All original MT5 broker deals, trade history, orders, and positions remain completely preserved.
              </p>
              <div className="flex justify-end gap-2 pt-1">
                <button
                  type="button"
                  onClick={() => setResetConfirmOpen(false)}
                  className="rounded border border-slate-700 bg-slate-900 px-3 py-1 text-slate-300"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={async () => {
                    const r = await fetch(`${API_BASE}/api/v1/portfolio/pnl-reset`, {
                      method: "POST",
                      headers: { "Content-Type": "application/json" },
                      body: JSON.stringify({ confirm: true }),
                    });
                    setResetConfirmOpen(false);
                    if (r.ok) {
                      const d = await r.json();
                      setPnlPeriod("SINCE_LAST_RESET");
                      setMsg(`PnL reset archived as ${d.archived_snapshot?.snapshot_id}.`);
                      await loadAll();
                    }
                  }}
                  className="rounded border border-amber-500/50 bg-amber-500/20 px-3 py-1 font-semibold text-amber-200"
                >
                  Confirm &amp; Archive Snapshot
                </button>
              </div>
            </div>
          </div>
        )}

        {selectedSnapshot && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
            <div className="max-h-[80vh] w-full max-w-2xl space-y-3 overflow-auto rounded border border-slate-700 bg-[#0b101b] p-4 font-mono text-xs text-slate-200 shadow-xl">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-cyan-300">Snapshot: {String(selectedSnapshot.snapshot_id ?? "")}</span>
                <button
                  type="button"
                  onClick={() => setSelectedSnapshot(null)}
                  className="rounded border border-slate-700 bg-slate-900 px-2 py-0.5 text-slate-300"
                >
                  Close
                </button>
              </div>
              <div className="text-[11px] text-slate-400">
                Created: {fmtIST(String(selectedSnapshot.created_at_utc ?? ""))} | Balance: ${Number(selectedSnapshot.account_balance ?? 0).toFixed(2)} | Equity: ${Number(selectedSnapshot.account_equity ?? 0).toFixed(2)}
              </div>
              <div className="text-[11px] text-slate-300">
                Underlying Trades ({Array.isArray(selectedSnapshot.trades) ? selectedSnapshot.trades.length : 0})
              </div>
              <table className="w-full text-left text-[11px]">
                <thead className="border-b border-slate-800 text-slate-400">
                  <tr>
                    <th className="py-1">Symbol</th>
                    <th className="py-1">Dir</th>
                    <th className="py-1">Gross</th>
                    <th className="py-1">Costs</th>
                    <th className="py-1">Net PnL</th>
                    <th className="py-1">Exit (IST)</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60">
                  {(Array.isArray(selectedSnapshot.trades) ? selectedSnapshot.trades : []).map((t: Record<string, unknown>, idx: number) => (
                    <tr key={idx}>
                      <td className="py-1 text-slate-200">{String(t.symbol ?? "")}</td>
                      <td className="py-1 text-slate-300">{String(t.direction ?? "")}</td>
                      <td className="py-1">${Number(t.gross_profit ?? 0).toFixed(2)}</td>
                      <td className="py-1">${(Number(t.commission ?? 0) + Number(t.swap ?? 0) + Number(t.fees ?? 0)).toFixed(2)}</td>
                      <td className="py-1"><PnLValue value={Number(t.net_pnl ?? 0)} currency="$" /></td>
                      <td className="py-1 text-slate-400">{fmtIST(String(t.exit_time_utc ?? ""))}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {report && (
          <>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-8">
              <div className="rounded border border-slate-800 bg-[#0b101b] p-2.5 font-mono">
                <div className="text-[11px] text-slate-400">Balance</div>
                <div className="mt-0.5 text-sm font-semibold text-slate-100">${report.account.balance.toFixed(2)}</div>
              </div>
              <div className="rounded border border-slate-800 bg-[#0b101b] p-2.5 font-mono">
                <div className="text-[11px] text-slate-400">Equity</div>
                <div className="mt-0.5 text-sm font-semibold text-slate-100">${report.account.equity.toFixed(2)}</div>
              </div>
              <div className="rounded border border-slate-800 bg-[#0b101b] p-2.5 font-mono">
                <div className="text-[11px] text-slate-400">Total P&amp;L</div>
                <div className="mt-0.5 text-sm font-semibold">
                  <PnLValue value={report.account.total_pnl} currency="$" />
                </div>
              </div>
              <div className="rounded border border-slate-800 bg-[#0b101b] p-2.5 font-mono">
                <div className="text-[11px] text-slate-400">Return %</div>
                <div className="mt-0.5 text-sm font-semibold">
                  <PnLValue value={report.account.total_return_pct} isPercent />
                </div>
              </div>
              <div className="rounded border border-slate-800 bg-[#0b101b] p-2.5 font-mono">
                <div className="text-[11px] text-slate-400">Max DD</div>
                <div className="mt-0.5 text-sm font-semibold">
                  <DrawdownValue value={report.drawdown.max_drawdown_pct} limit={5} />
                </div>
              </div>
              <div className="rounded border border-slate-800 bg-[#0b101b] p-2.5 font-mono">
                <div className="text-[11px] text-slate-400">Win Rate</div>
                <div className="mt-0.5 text-sm font-semibold">
                  <SemanticValue kind="info">{report.trades.win_rate.toFixed(1)}%</SemanticValue>
                </div>
              </div>
              <div className="rounded border border-slate-800 bg-[#0b101b] p-2.5 font-mono">
                <div className="text-[11px] text-slate-400">Profit Factor</div>
                <div className="mt-0.5 text-sm font-semibold">
                  <SemanticValue kind={report.trades.profit_factor >= 1 ? "profit" : "loss"}>
                    {report.trades.profit_factor.toFixed(2)}
                  </SemanticValue>
                </div>
              </div>
              <div className="rounded border border-slate-800 bg-[#0b101b] p-2.5 font-mono">
                <div className="text-[11px] text-slate-400">Sharpe</div>
                <div className="mt-0.5 text-sm font-semibold">
                  <SemanticValue kind={report.trades.sharpe_ratio >= 0 ? "info" : "loss"}>
                    {report.trades.sharpe_ratio.toFixed(2)}
                  </SemanticValue>
                </div>
              </div>
            </div>

            <div className="grid grid-cols-1 gap-4 lg:grid-cols-2 font-mono text-xs">
              <div className="rounded-lg border border-slate-800 bg-[#0b101b] p-4">
                <h2 className="mb-2 font-semibold uppercase text-cyan-300">
                  Strategy Attribution ({report.strategy_attribution.length})
                </h2>
                {report.strategy_attribution.length === 0 ? (
                  <p className="text-slate-500">No closed trades in {mode} mode yet.</p>
                ) : (
                  <table className="w-full text-left">
                    <thead>
                      <tr className="border-b border-slate-800 text-slate-400">
                        <th className="py-1">Strategy</th>
                        <th>Trades</th>
                        <th>Win%</th>
                        <th>Net PnL</th>
                        <th>Status</th>
                      </tr>
                    </thead>
                    <tbody>
                      {report.strategy_attribution.map((s) => (
                        <tr key={s.strategy_id} className="border-b border-slate-800/50">
                          <td className="py-1">{s.strategy_id}</td>
                          <td>{s.total_trades}</td>
                          <td>{s.win_rate.toFixed(1)}%</td>
                          <td><PnLValue value={s.net_pnl} currency="$" /></td>
                          <td><StatusBadge status={s.status_label} /></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>

              <div className="rounded-lg border border-slate-800 bg-[#0b101b] p-4">
                <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                  <h2 className="font-semibold uppercase text-cyan-300">
                    Symbol Attribution ({report.symbol_attribution.length})
                  </h2>
                  <GlobalMarketSelector
                    mode="single"
                    value={symbolFilter}
                    onChange={(sym) => setSymbolFilter(sym)}
                    allowClear
                    placeholder="Filter symbol..."
                    compact
                    className="w-40"
                    testId="portfolio-market-selector"
                  />
                </div>
                {report.symbol_attribution.length === 0 ? (
                  <p className="text-slate-500">No symbol attribution data yet.</p>
                ) : (
                  <table className="w-full text-left">
                    <thead>
                      <tr className="border-b border-slate-800 text-slate-400">
                        <th className="py-1">Symbol</th>
                        <th>Trades</th>
                        <th>Long PnL</th>
                        <th>Short PnL</th>
                        <th>Net PnL</th>
                      </tr>
                    </thead>
                    <tbody>
                      {report.symbol_attribution
                        .filter((s) => !symbolFilter || s.symbol.toUpperCase() === symbolFilter.toUpperCase())
                        .map((s) => (
                        <tr key={s.symbol} className="border-b border-slate-800/50">
                          <td className="py-1">{s.symbol}</td>
                          <td>{s.total_trades}</td>
                          <td><PnLValue value={s.long_pnl} currency="$" /></td>
                          <td><PnLValue value={s.short_pnl} currency="$" /></td>
                          <td><PnLValue value={s.net_pnl} currency="$" /></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>
            </div>
          </>
        )}

        {msg && (
          <p className="rounded border border-slate-700 bg-slate-900/70 px-3 py-2 font-mono text-xs text-cyan-200">
            {msg}
          </p>
        )}

        {report && (report.strategy_attribution.length > 0 || report.symbol_attribution.length > 0) && (
          <section className="grid gap-4 md:grid-cols-2 font-mono text-xs terminal-enter">
            <div className="rounded-lg border border-slate-800 bg-[#0b101b] p-4">
              <h2 className="mb-2 font-semibold uppercase text-cyan-300">
                Profit &amp; Trade Distribution by Strategy
              </h2>
              <div className="space-y-2">
                {report.strategy_attribution.slice(0, 8).map((s) => {
                  const maxAbs = Math.max(
                    ...report.strategy_attribution.map((x) => Math.abs(x.net_pnl)),
                    1
                  );
                  const pct = Math.min(100, Math.round((Math.abs(s.net_pnl) / maxAbs) * 100));
                  return (
                    <div key={s.strategy_id} className="space-y-0.5">
                      <div className="flex justify-between text-[11px]">
                        <span className="text-slate-200">{s.strategy_id} ({s.total_trades})</span>
                        <PnLValue value={s.net_pnl} currency="$" />
                      </div>
                      <div className="h-1.5 w-full overflow-hidden rounded bg-slate-900">
                        <div
                          className={`h-full ${s.net_pnl >= 0 ? "bg-emerald-500" : "bg-rose-500"}`}
                          style={{ width: `${Math.max(4, pct)}%` }}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
            <div className="rounded-lg border border-slate-800 bg-[#0b101b] p-4">
              <h2 className="mb-2 font-semibold uppercase text-cyan-300">
                Exposure &amp; Net PnL by Symbol
              </h2>
              <div className="space-y-2">
                {report.symbol_attribution.slice(0, 8).map((s) => {
                  const maxTrades = Math.max(
                    ...report.symbol_attribution.map((x) => x.total_trades),
                    1
                  );
                  const pct = Math.min(100, Math.round((s.total_trades / maxTrades) * 100));
                  return (
                    <div key={s.symbol} className="space-y-0.5">
                      <div className="flex justify-between text-[11px]">
                        <span className="text-slate-200">{s.symbol} ({s.total_trades} trades)</span>
                        <PnLValue value={s.net_pnl} currency="$" />
                      </div>
                      <div className="h-1.5 w-full overflow-hidden rounded bg-slate-900">
                        <div className="h-full bg-cyan-500" style={{ width: `${Math.max(6, pct)}%` }} />
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>

            {/* Loss Root-Cause Categories & Mistake Lessons */}
            {lossSummary && (
              <div className="mt-4 space-y-2 border-t border-slate-800 pt-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-cyan-300">
                    Loss Root-Cause Analysis &amp; Mistake Database ({lossSummary.total_losses_analyzed} losses • {lossSummary.avoidable_count} avoidable / {lossSummary.valid_strategy_losses_count} market variance)
                  </span>
                  <div className="flex flex-wrap gap-1.5 text-[10px]">
                    {Object.entries(lossSummary.category_counts).map(([cat, cnt]) => (
                      <span key={cat} className="rounded border border-rose-500/30 bg-rose-500/10 px-2 py-0.5 text-rose-200">
                        {cat}: {cnt}
                      </span>
                    ))}
                  </div>
                </div>
                {lossSummary.recent_lessons.length > 0 && (
                  <div className="max-h-32 overflow-auto text-[11px]">
                    {lossSummary.recent_lessons.slice(0, 6).map((ls) => (
                      <div key={ls.lesson_id} className="border-b border-slate-800/50 py-1 text-slate-300">
                        <span className={ls.avoidable ? "text-amber-300" : "text-slate-400"}>[{ls.category}]</span>{" "}
                        {ls.lesson_text} (<PnLValue value={ls.net_pnl} currency="$" />)
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </section>
        )}

        {learning && (
          <section className="rounded-lg border border-slate-800 bg-[#0b101b] p-4 font-mono text-xs">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="font-semibold uppercase text-cyan-300">
                  M21 Champion / Challenger Governance (Human Approval Required)
                </h2>
                <p className="text-slate-400">
                  Active Champion: {learning.champion?.model_name ?? "None"} (v
                  {learning.champion?.version ?? "-"}) • Post-Trade Evaluations:{" "}
                  {learning.evaluations_count}
                </p>
              </div>
              <div className="flex gap-2">
                <button
                  onClick={handleEvaluate}
                  className="rounded border border-slate-700 bg-slate-800 px-3 py-1 text-slate-200"
                >
                  Evaluate Closed Trades
                </button>
                <button
                  onClick={handleDrift}
                  className="rounded bg-cyan-700 px-3 py-1 text-white"
                >
                  Check Model Drift
                </button>
              </div>
            </div>

            <table className="w-full text-left">
              <thead>
                <tr className="border-b border-slate-800 text-slate-400">
                  <th className="py-1">Model</th>
                  <th>Version</th>
                  <th>Role</th>
                  <th>OOS Expectancy</th>
                  <th>OOS Sharpe</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {learning.candidates.map((c) => (
                  <tr key={c.model_id} className="border-b border-slate-800/50">
                    <td className="py-1.5">{c.model_name}</td>
                    <td>{c.version}</td>
                    <td className={c.role === "CHAMPION" ? "text-emerald-400" : "text-amber-300"}>
                      {c.role}
                    </td>
                    <td>${c.oos_expectancy.toFixed(2)}</td>
                    <td>{c.oos_sharpe.toFixed(2)}</td>
                    <td>
                      {c.role === "CHALLENGER" && (
                        <button
                          onClick={() => handlePromote(c.model_id)}
                          className="rounded bg-emerald-700 px-2 py-0.5 text-white"
                        >
                          Approve &amp; Promote
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>

            {/* Autonomous Learning Overview, River Online ML & Controls */}
            <div className="mt-4 grid gap-3 border-t border-slate-800 pt-4 md:grid-cols-4">
              <div className="rounded border border-slate-800 bg-slate-950/60 p-2.5">
                <div className="text-[10px] text-slate-400">River Online Learner</div>
                <div className="mt-0.5 text-slate-100">
                  Learned: {learning.river_online?.samples_learned ?? 0} | BE Skipped: {learning.river_online?.skipped_breakeven ?? 0}
                </div>
                <div className="text-[10px] text-slate-400">
                  Acc: {learning.river_online?.accuracy != null ? `${(learning.river_online.accuracy * 100).toFixed(1)}%` : "N/A"} vs Maj{" "}
                  {learning.river_online?.majority_baseline_accuracy != null ? `${(learning.river_online.majority_baseline_accuracy * 100).toFixed(1)}%` : "N/A"} | LL:{" "}
                  {learning.river_online?.log_loss != null ? learning.river_online.log_loss.toFixed(3) : "N/A"}
                </div>
              </div>
              <div className="rounded border border-slate-800 bg-slate-950/60 p-2.5">
                <div className="text-[10px] text-slate-400">Training &amp; Shadow Counts</div>
                <div className="mt-0.5 text-slate-100">
                  Verified Trades: {learning.verified_training_trades ?? 0} | Shadow: {learning.shadow_observations_count ?? 0}
                </div>
                <div className="text-[10px] text-slate-400">
                  Last Update: {fmtIST(learning.last_learning_update_utc)} | Scanner: {scannerCov ? `${scannerCov.unique_scanned_count}/${scannerCov.total_discovered} (B#${scannerCov.batch_number})` : "--"}
                </div>
              </div>
              <div className="rounded border border-slate-800 bg-slate-950/60 p-2.5">
                <div className="text-[10px] text-slate-400">Drift Monitor (KS / PSI)</div>
                <div className="mt-0.5 text-slate-100">
                  {learning.last_feature_drift?.status ?? (learning.last_drift?.drift_detected ? "DRIFT_DETECTED" : "STABLE")}
                </div>
                <div className="text-[10px] text-slate-400">
                  PSI: {learning.last_feature_drift?.psi ?? 0} | KS p: {learning.last_drift?.p_value ?? "--"}
                </div>
              </div>
              <div className="rounded border border-slate-800 bg-slate-950/60 p-2.5 space-y-1.5">
                <div className="text-[10px] text-slate-400">Autonomous Ops (MT5-Safe)</div>
                <div className="flex flex-wrap gap-1">
                  <button
                    type="button"
                    onClick={async () => {
                      await fetch(`${API_BASE}/api/v1/learning/control?action=${learning.learning_paused ? "RESUME_LEARNING" : "PAUSE_LEARNING"}`, { method: "POST" });
                      await loadAll();
                    }}
                    className="rounded border border-slate-700 bg-slate-900 px-2 py-0.5 text-[10px] text-cyan-200"
                  >
                    {learning.learning_paused ? "Resume Learning" : "Pause Learning"}
                  </button>
                  <button
                    type="button"
                    onClick={async () => {
                      await fetch(`${API_BASE}/api/v1/learning/control?action=${learning.optimization_paused ? "RESUME_OPTIMIZATION" : "PAUSE_OPTIMIZATION"}`, { method: "POST" });
                      await loadAll();
                    }}
                    className="rounded border border-slate-700 bg-slate-900 px-2 py-0.5 text-[10px] text-amber-200"
                  >
                    {learning.optimization_paused ? "Resume Opt" : "Pause Opt"}
                  </button>
                </div>
              </div>
            </div>

            {/* Optuna Strategy Evolution */}
            <div className="mt-4 space-y-2 border-t border-slate-800 pt-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold text-cyan-300">Optuna Strategy Evolution &amp; MLflow Tracking</span>
                <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                  <input
                    value={optStrategy}
                    onChange={(e) => setOptStrategy(e.target.value)}
                    placeholder="Strategy"
                    className="w-24 rounded border border-slate-700 bg-slate-900 px-2 py-0.5 text-slate-100"
                  />
                  <input
                    value={optSymbol}
                    onChange={(e) => setOptSymbol(e.target.value)}
                    placeholder="Symbol"
                    className="w-24 rounded border border-slate-700 bg-slate-900 px-2 py-0.5 text-slate-100"
                  />
                  <select
                    value={optTimeframe}
                    onChange={(e) => setOptTimeframe(e.target.value)}
                    className="rounded border border-slate-700 bg-slate-900 px-2 py-0.5 text-slate-100"
                  >
                    <option value="M15">M15</option>
                    <option value="H1">H1</option>
                    <option value="H4">H4</option>
                  </select>
                  <button
                    type="button"
                    onClick={async () => {
                      const r = await fetch(`${API_BASE}/api/v1/learning/optimize`, {
                        method: "POST",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({ strategy_id: optStrategy, symbol: optSymbol, timeframe: optTimeframe, total_trials: 10 }),
                      });
                      if (r.ok) {
                        const j = await r.json();
                        setMsg(`Started Optuna job ${j.job_id} (${optStrategy} ${optSymbol} ${optTimeframe}).`);
                        await loadAll();
                      }
                    }}
                    className="rounded border border-cyan-500/40 bg-cyan-500/15 px-2.5 py-0.5 text-cyan-200"
                  >
                    Run Optuna Evolution
                  </button>
                </div>
              </div>
              {(learning.optimization_jobs ?? []).length > 0 && (
                <div className="max-h-36 overflow-auto text-[11px]">
                  {(learning.optimization_jobs ?? []).map((j) => (
                    <div key={j.job_id} className="flex flex-wrap items-center justify-between border-b border-slate-800/50 py-1">
                      <span className="text-slate-200">
                        {j.job_id} • {j.strategy_id} {j.symbol} {j.timeframe} • {j.status} ({j.current_trial}/{j.total_trials})
                      </span>
                      <span className="text-slate-400">
                        OOS Exp: {j.oos_expectancy != null ? `${j.oos_expectancy}R` : "--"} (n={j.sample_trades ?? 0}) | MLflow: {j.mlflow_status ?? "--"} {j.mlflow_run_id ? `(${j.mlflow_run_id.slice(0, 8)})` : ""} {j.rejection_reason ? `| ${j.rejection_reason}` : ""}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Strategy Intelligence (Actual vs Shadow Strictly Separated) */}
            {strategyProfiles.length > 0 && (
              <div className="mt-4 space-y-2 border-t border-slate-800 pt-3">
                <div className="font-semibold text-cyan-300">Strategy Intelligence (Actual MT5 vs Shadow Separated)</div>
                <div className="max-h-40 overflow-auto">
                  <table className="w-full text-left text-[11px]">
                    <thead className="border-b border-slate-800 text-slate-400">
                      <tr>
                        <th className="py-1">Strategy</th>
                        <th>Actual Trades</th>
                        <th>Actual WR</th>
                        <th>Non-BE WR</th>
                        <th>Expectancy</th>
                        <th>PF</th>
                        <th>Shadow Obs (WR)</th>
                        <th>Status</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/50">
                      {strategyProfiles.map((sp) => (
                        <tr key={sp.strategy_id}>
                          <td className="py-1 text-slate-200">{sp.strategy_id}</td>
                          <td>{sp.actual_trades}</td>
                          <td>{sp.win_rate_pct != null ? `${sp.win_rate_pct}%` : "N/A"}</td>
                          <td>{sp.non_breakeven_win_rate_pct != null ? `${sp.non_breakeven_win_rate_pct}%` : "N/A"}</td>
                          <td>${sp.net_expectancy.toFixed(2)}</td>
                          <td>{sp.profit_factor.toFixed(2)}</td>
                          <td className="text-slate-400">{sp.shadow_observations} ({sp.shadow_win_rate_pct != null ? `${sp.shadow_win_rate_pct}%` : "N/A"})</td>
                          <td className="text-cyan-300">{sp.status}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {/* Shadow Opportunity Learning & Event History */}
            <div className="mt-4 grid gap-4 border-t border-slate-800 pt-3 md:grid-cols-2">
              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-cyan-300">Shadow Opportunity Learning ({shadowRecords.length})</span>
                  <button
                    type="button"
                    onClick={async () => {
                      const r = await fetch(`${API_BASE}/api/v1/learning/shadow/evaluate`, { method: "POST" });
                      if (r.ok) {
                        const d = await r.json();
                        setMsg(`Evaluated ${d.evaluated_count} pending shadow outcomes.`);
                        await loadAll();
                      }
                    }}
                    className="rounded border border-slate-700 bg-slate-900 px-2 py-0.5 text-[10px] text-slate-200"
                  >
                    Evaluate Pending Shadows
                  </button>
                </div>
                <div className="max-h-36 overflow-auto text-[11px]">
                  {shadowRecords.slice(0, 10).map((sr) => (
                    <div key={sr.shadow_id} className="border-b border-slate-800/50 py-1 text-slate-300">
                      {sr.symbol} {sr.direction} ({sr.strategy_id}) • {sr.rejection_stage} →{" "}
                      <span className="text-amber-300">{sr.hypothetical_outcome}</span>
                      {sr.hypothetical_net_r != null ? ` (${sr.hypothetical_net_r}R)` : ""}
                    </div>
                  ))}
                </div>
              </div>
              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-cyan-300">Learning Event History</span>
                  <input
                    value={eventFilter}
                    onChange={(e) => setEventFilter(e.target.value)}
                    placeholder="Filter type/symbol..."
                    className="w-36 rounded border border-slate-700 bg-slate-900 px-2 py-0.5 text-[10px] text-slate-100"
                  />
                </div>
                <div className="max-h-36 overflow-auto text-[11px]">
                  {learningEvents
                    .filter(
                      (ev) =>
                        !eventFilter ||
                        ev.event_type.toLowerCase().includes(eventFilter.toLowerCase()) ||
                        (ev.symbol ?? "").toLowerCase().includes(eventFilter.toLowerCase())
                    )
                    .slice(0, 12)
                    .map((ev) => (
                      <div key={ev.event_id} className="border-b border-slate-800/50 py-1 text-slate-300">
                        <span className="text-cyan-300">[{ev.event_type}]</span> {ev.message}{" "}
                        <span className="text-[10px] text-slate-500">{fmtIST(ev.timestamp_utc)}</span>
                      </div>
                    ))}
                </div>
              </div>
            </div>

            {/* Loss Root-Cause Categories & Mistake Lessons */}
            {lossSummary && (
              <div className="mt-4 space-y-2 border-t border-slate-800 pt-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-cyan-300">
                    Loss Root-Cause Analysis &amp; Mistake Database ({lossSummary.total_losses_analyzed} losses • {lossSummary.avoidable_count} avoidable / {lossSummary.valid_strategy_losses_count} market variance)
                  </span>
                  <div className="flex flex-wrap gap-1.5 text-[10px]">
                    {Object.entries(lossSummary.category_counts).map(([cat, cnt]) => (
                      <span key={cat} className="rounded border border-rose-500/30 bg-rose-500/10 px-2 py-0.5 text-rose-200">
                        {cat}: {cnt}
                      </span>
                    ))}
                  </div>
                </div>
                {lossSummary.recent_lessons.length > 0 && (
                  <div className="max-h-32 overflow-auto text-[11px]">
                    {lossSummary.recent_lessons.slice(0, 6).map((ls) => (
                      <div key={ls.lesson_id} className="border-b border-slate-800/50 py-1 text-slate-300">
                        <span className={ls.avoidable ? "text-amber-300" : "text-slate-400"}>[{ls.category}]</span>{" "}
                        {ls.lesson_text} (<PnLValue value={ls.net_pnl} currency="$" />)
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </section>
        )}
      </div>
    </TerminalShell>
  );
}
