"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { GlobalMarketSelector } from "@/components/GlobalMarketSelector";
import {
  DrawdownValue,
  PnLValue,
  SemanticValue,
} from "@/components/SemanticValue";
import { TerminalShell } from "@/components/TerminalShell";
import { usePageMarketSelection } from "@/lib/marketRegistry";
import type { SystemStatusResponse } from "@/lib/types";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000";

interface StrategyMeta {
  strategy_id: string;
  strategy_name: string;
  category: string;
}

interface PerformanceMetrics {
  win_rate: number;
  profit_factor: number;
  net_profit: number;
  gross_profit: number;
  gross_loss: number;
  expectancy: number;
  max_drawdown: number;
  max_drawdown_pct: number;
  sharpe_ratio: number;
  sortino_ratio: number;
  calmar_ratio: number;
  recovery_factor: number;
  average_win: number;
  average_loss: number;
  total_trades: number;
  average_risk_to_reward: number;
  total_return_pct: number;
  var_95_pct: number;
  cvar_95_pct: number;
}

interface CostBreakdown {
  total_spread_cost: number;
  total_commission_cost: number;
  total_slippage_cost: number;
  total_swap_cost: number;
  total_transaction_cost: number;
  avg_cost_per_trade: number;
  cost_source: string;
  notes: string[];
}

interface EquityPoint {
  timestamp_utc: string;
  balance: number;
  equity: number;
  drawdown_pct: number;
}

interface WalkForwardFold {
  fold_index: number;
  train_start_utc: string;
  train_end_utc: string;
  test_start_utc: string;
  test_end_utc: string;
  train_bars: number;
  test_bars: number;
  in_sample_metrics: PerformanceMetrics;
  out_of_sample_metrics: PerformanceMetrics;
  degradation_ratio: number;
}

interface WalkForwardResult {
  method: string;
  folds: WalkForwardFold[];
  oos_score: number;
  oos_consistency_pct: number;
  overfitting_detected: boolean;
  overfitting_reasons: string[];
}

interface MonteCarloResult {
  simulations: number;
  seed: number;
  median_net_profit: number;
  p5_net_profit: number;
  p95_net_profit: number;
  median_max_dd_pct: number;
  p95_max_dd_pct: number;
  p99_max_dd_pct: number;
  probability_of_ruin_pct: number;
  probability_of_profit_pct: number;
  cost_stress_net_profit: number;
}

interface ValidationSummary {
  strategy_id: string;
  symbol: string;
  timeframe: string;
  validation_status: string;
  oos_score: number;
  oos_win_rate: number;
  oos_profit_factor: number;
  oos_sharpe: number;
  oos_max_dd_pct: number;
  oos_trades: number;
  monte_carlo_p95_dd_pct: number;
  eligibility_note: string;
  reasons: string[];
}

interface TradeRecord {
  trade_id: string;
  direction: string;
  entry_time_utc: string;
  exit_time_utc: string;
  entry_price: number;
  exit_price: number;
  lot_size: number;
  gross_pnl: number;
  net_pnl: number;
  r_multiple: number;
  exit_reason: string;
  conservative_intrabar_flag: boolean;
}

interface BacktestRun {
  run_id: string;
  strategy_id: string;
  symbol: string;
  timeframe: string;
  status: string;
  status_reason?: string;
  metrics: PerformanceMetrics;
  in_sample_metrics?: PerformanceMetrics | null;
  out_of_sample_metrics?: PerformanceMetrics | null;
  cost_breakdown: CostBreakdown;
  equity_curve: EquityPoint[];
  trades: TradeRecord[];
  walk_forward?: WalkForwardResult | null;
  monte_carlo?: MonteCarloResult | null;
  validation_summary?: ValidationSummary | null;
  duration_ms: number;
  created_at_utc: string;
}

interface DatasetInfo {
  dataset_id: string;
  symbol: string;
  timeframe: string;
  start_utc: string;
  end_utc: string;
  bar_count: number;
  source: string;
  quality: {
    is_valid: boolean;
    issues: string[];
    spread_data_source: string;
  };
}

interface MT5TesterStatus {
  terminal_installed: boolean;
  terminal_path?: string | null;
  bridge_mode: string;
  automated_execution_supported: boolean;
  generated_ini_preview: string;
  notes: string[];
}

export default function BacktestingPage() {
  const [statusData, setStatusData] = useState<SystemStatusResponse | null>(null);
  const [backendError, setBackendError] = useState<string | null>(null);

  const [strategies, setStrategies] = useState<StrategyMeta[]>([]);
  const [runs, setRuns] = useState<BacktestRun[]>([]);
  const [selectedRun, setSelectedRun] = useState<BacktestRun | null>(null);
  const [datasets, setDatasets] = useState<DatasetInfo[]>([]);
  const [validations, setValidations] = useState<ValidationSummary[]>([]);
  const [mt5Tester, setMt5Tester] = useState<MT5TesterStatus | null>(null);
  const [activeTab, setActiveTab] = useState<"overview" | "wf" | "mc" | "trades" | "data" | "compare">("overview");

  // Form state
  const [strategyId, setStrategyId] = useState("TF_01");
  const [symbol, setSymbol] = usePageMarketSelection("backtesting");
  const [timeframe, setTimeframe] = useState("H1");
  const [barCount, setBarCount] = useState(500);
  const [initialBalance, setInitialBalance] = useState(10000);
  const [directionMode, setDirectionMode] = useState("LONG_SHORT");
  const [slPips, setSlPips] = useState(30);
  const [tpPips, setTpPips] = useState(60);
  const [slippageScenario, setSlippageScenario] = useState("NORMAL");
  const [commissionPerLot, setCommissionPerLot] = useState(7.0);
  const [wfEnabled, setWfEnabled] = useState(true);
  const [mcEnabled, setMcEnabled] = useState(true);
  const [running, setRunning] = useState(false);
  const [actionMessage, setActionMessage] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    try {
      const [sysRes, libRes, runsRes, dsRes, valRes, mt5Res] = await Promise.all([
        fetch(`${API_BASE}/api/v1/system/status`),
        fetch(`${API_BASE}/api/v1/strategies?limit=200`),
        fetch(`${API_BASE}/api/v1/backtesting/runs?limit=25`),
        fetch(`${API_BASE}/api/v1/backtesting/datasets`),
        fetch(`${API_BASE}/api/v1/backtesting/validations`),
        fetch(`${API_BASE}/api/v1/backtesting/mt5-tester/status`),
      ]);
      if (sysRes.ok) {
        setStatusData(await sysRes.json());
        setBackendError(null);
      }
      if (libRes.ok) {
        const libData = await libRes.json();
        const items: StrategyMeta[] = Array.isArray(libData) ? libData : libData.strategies ?? [];
        setStrategies(items);
        if (items.length > 0 && !items.some((s) => s.strategy_id === strategyId)) {
          setStrategyId(items[0].strategy_id);
        }
      }
      if (runsRes.ok) {
        const rData: BacktestRun[] = await runsRes.json();
        setRuns(rData);
        if (!selectedRun && rData.length > 0) {
          setSelectedRun(rData[0]);
        }
      }
      if (dsRes.ok) setDatasets(await dsRes.json());
      if (valRes.ok) setValidations(await valRes.json());
      if (mt5Res.ok) setMt5Tester(await mt5Res.json());
    } catch (err) {
      setBackendError(err instanceof Error ? err.message : "Backend unreachable");
    }
  }, [selectedRun, strategyId]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleRunBacktest = async () => {
    setRunning(true);
    setActionMessage(null);
    try {
      const res = await fetch(`${API_BASE}/api/v1/backtesting/run`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          async_mode: false,
          config: {
            strategy_id: strategyId,
            symbol,
            timeframe,
            bar_count: barCount,
            initial_balance: initialBalance,
            direction_mode: directionMode,
            stop_loss_pips: slPips,
            take_profit_pips: tpPips,
            walk_forward_enabled: wfEnabled,
            monte_carlo_enabled: mcEnabled,
            transaction_costs: {
              commission_per_lot: commissionPerLot,
              slippage_scenario: slippageScenario,
            },
          },
        }),
      });
      if (!res.ok) {
        const txt = await res.text();
        setActionMessage(`Backtest request failed: ${txt}`);
      } else {
        const run: BacktestRun = await res.json();
        setSelectedRun(run);
        setActionMessage(
          `Run ${run.run_id} finished with status ${run.status}${run.status_reason ? ` — ${run.status_reason}` : ""}`
        );
        await loadAll();
      }
    } catch (err) {
      setActionMessage(err instanceof Error ? err.message : "Request error");
    } finally {
      setRunning(false);
    }
  };

  const handleSyncDataset = async () => {
    setActionMessage(null);
    try {
      const res = await fetch(`${API_BASE}/api/v1/backtesting/datasets/sync`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ symbol, timeframe, bar_count: barCount, force_refresh: true }),
      });
      if (res.ok) {
        const ds: DatasetInfo = await res.json();
        setActionMessage(`Dataset ${ds.symbol} ${ds.timeframe}: ${ds.bar_count} bars (${ds.source})`);
        await loadAll();
      }
    } catch (err) {
      setActionMessage(err instanceof Error ? err.message : "Sync failed");
    }
  };

  const equitySvgPath = useMemo(() => {
    const pts = selectedRun?.equity_curve ?? [];
    if (pts.length < 2) return "";
    const vals = pts.map((p) => p.equity);
    const minV = Math.min(...vals);
    const maxV = Math.max(...vals);
    const span = Math.max(1e-6, maxV - minV);
    return pts
      .map((p, idx) => {
        const x = (idx / (pts.length - 1)) * 600;
        const y = 140 - ((p.equity - minV) / span) * 120;
        return `${idx === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join(" ");
  }, [selectedRun]);

  return (
    <TerminalShell statusData={statusData} backendError={backendError}>
      <div className="space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-lg font-semibold text-slate-100">
              M15 Quantitative Backtesting &amp; Strategy Validation Lab
            </h1>
            <p className="font-mono text-xs text-slate-400">
              VectorBT + QuantStats + Empyrical • Realistic Costs • Chronological Walk-Forward • Monte Carlo
            </p>
          </div>
          <div className="flex items-center gap-2 font-mono text-xs">
            <span className="rounded border border-amber-500/40 bg-amber-500/10 px-2.5 py-1 text-amber-300">
              RESEARCH ONLY • NO LIVE EXECUTION
            </span>
          </div>
        </div>

        {/* Configuration + Quick Launch */}
        <section className="rounded-lg border border-slate-800 bg-[#0b101b] p-4">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="font-mono text-xs font-semibold uppercase tracking-wider text-cyan-300">
              New Backtest Configuration
            </h2>
            <div className="flex gap-2">
              <button
                onClick={handleSyncDataset}
                className="rounded border border-slate-700 bg-slate-800 px-3 py-1 font-mono text-xs text-slate-200 hover:bg-slate-700"
              >
                Sync MT5/Parquet Data
              </button>
              <button
                onClick={handleRunBacktest}
                disabled={running}
                className="rounded bg-cyan-600 px-4 py-1 font-mono text-xs font-semibold text-white hover:bg-cyan-500 disabled:opacity-50"
              >
                {running ? "Running Backtest..." : "Run Validation"}
              </button>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-6">
            <label className="space-y-1 font-mono text-[11px] text-slate-400">
              <span>Strategy (M12)</span>
              <select
                value={strategyId}
                onChange={(e) => setStrategyId(e.target.value)}
                className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1.5 text-xs text-slate-100"
              >
                {strategies.length === 0 ? (
                  <option value="TF_01">TF_01 (EMA 9/21 Crossover)</option>
                ) : (
                  strategies.map((s) => (
                    <option key={s.strategy_id} value={s.strategy_id}>
                      {s.strategy_name}
                    </option>
                  ))
                )}
              </select>
            </label>

            <div className="space-y-1 font-mono text-[11px] text-slate-400">
              <span>Symbol</span>
              <GlobalMarketSelector
                mode="single"
                value={symbol}
                onChange={(sym) => setSymbol(sym)}
                compact
                testId="backtesting-market-selector"
              />
            </div>

            <label className="space-y-1 font-mono text-[11px] text-slate-400">
              <span>Timeframe</span>
              <select
                value={timeframe}
                onChange={(e) => setTimeframe(e.target.value)}
                className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1.5 text-xs text-slate-100"
              >
                {["M5", "M15", "M30", "H1", "H4", "D1"].map((tf) => (
                  <option key={tf} value={tf}>
                    {tf}
                  </option>
                ))}
              </select>
            </label>

            <label className="space-y-1 font-mono text-[11px] text-slate-400">
              <span>Bars</span>
              <input
                type="number"
                value={barCount}
                onChange={(e) => setBarCount(Number(e.target.value))}
                className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1.5 text-xs text-slate-100"
              />
            </label>

            <label className="space-y-1 font-mono text-[11px] text-slate-400">
              <span>Direction</span>
              <select
                value={directionMode}
                onChange={(e) => setDirectionMode(e.target.value)}
                className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1.5 text-xs text-slate-100"
              >
                <option value="LONG_SHORT">LONG_SHORT</option>
                <option value="LONG_ONLY">LONG_ONLY</option>
                <option value="SHORT_ONLY">SHORT_ONLY</option>
              </select>
            </label>

            <label className="space-y-1 font-mono text-[11px] text-slate-400">
              <span>Slippage</span>
              <select
                value={slippageScenario}
                onChange={(e) => setSlippageScenario(e.target.value)}
                className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1.5 text-xs text-slate-100"
              >
                <option value="NORMAL">NORMAL</option>
                <option value="ELEVATED">ELEVATED</option>
                <option value="SEVERE">SEVERE</option>
              </select>
            </label>

            <label className="space-y-1 font-mono text-[11px] text-slate-400">
              <span>Balance ($)</span>
              <input
                type="number"
                value={initialBalance}
                onChange={(e) => setInitialBalance(Number(e.target.value))}
                className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1.5 text-xs text-slate-100"
              />
            </label>

            <label className="space-y-1 font-mono text-[11px] text-slate-400">
              <span>SL (pips)</span>
              <input
                type="number"
                value={slPips}
                onChange={(e) => setSlPips(Number(e.target.value))}
                className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1.5 text-xs text-slate-100"
              />
            </label>

            <label className="space-y-1 font-mono text-[11px] text-slate-400">
              <span>TP (pips)</span>
              <input
                type="number"
                value={tpPips}
                onChange={(e) => setTpPips(Number(e.target.value))}
                className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1.5 text-xs text-slate-100"
              />
            </label>

            <label className="space-y-1 font-mono text-[11px] text-slate-400">
              <span>Comm / Lot ($)</span>
              <input
                type="number"
                value={commissionPerLot}
                onChange={(e) => setCommissionPerLot(Number(e.target.value))}
                className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1.5 text-xs text-slate-100"
              />
            </label>

            <label className="flex items-center gap-2 pt-5 font-mono text-xs text-slate-300">
              <input
                type="checkbox"
                checked={wfEnabled}
                onChange={(e) => setWfEnabled(e.target.checked)}
              />
              Walk-Forward
            </label>

            <label className="flex items-center gap-2 pt-5 font-mono text-xs text-slate-300">
              <input
                type="checkbox"
                checked={mcEnabled}
                onChange={(e) => setMcEnabled(e.target.checked)}
              />
              Monte Carlo
            </label>
          </div>

          {actionMessage && (
            <p className="mt-3 rounded border border-slate-700 bg-slate-900/70 px-3 py-2 font-mono text-xs text-cyan-200">
              {actionMessage}
            </p>
          )}
        </section>

        {/* Sub-navigation Tabs */}
        <div className="flex flex-wrap gap-2 border-b border-slate-800 pb-2 font-mono text-xs">
          {(
            [
              ["overview", "Metrics & Equity"],
              ["wf", "Walk-Forward"],
              ["mc", "Monte Carlo"],
              ["trades", "Trade Ledger"],
              ["compare", "Validation Leaderboard"],
              ["data", "Data & MT5 Bridge"],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              onClick={() => setActiveTab(key)}
              className={`rounded px-3 py-1.5 ${
                activeTab === key
                  ? "bg-cyan-500/20 text-cyan-300 border border-cyan-500/40"
                  : "text-slate-400 hover:bg-slate-800/60"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        {/* Main Workspace Split: Run History Sidebar + Selected Run Detail */}
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-4">
          <aside className="rounded-lg border border-slate-800 bg-[#0b101b] p-3">
            <h3 className="mb-2 font-mono text-xs font-semibold uppercase text-slate-400">
              Recent Runs ({runs.length})
            </h3>
            <div className="max-h-[480px] space-y-2 overflow-y-auto">
              {runs.length === 0 ? (
                <p className="font-mono text-xs text-slate-500">No backtest runs recorded yet.</p>
              ) : (
                runs.map((r) => (
                  <button
                    key={r.run_id}
                    onClick={() => setSelectedRun(r)}
                    className={`w-full rounded border p-2 text-left font-mono text-xs ${
                      selectedRun?.run_id === r.run_id
                        ? "border-cyan-500/50 bg-cyan-500/10"
                        : "border-slate-800 bg-slate-900/50 hover:border-slate-700"
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-slate-200">{r.strategy_id}</span>
                      <span
                        className={
                          r.status === "COMPLETED"
                            ? "text-emerald-400"
                            : r.status === "INCOMPLETE"
                              ? "text-amber-400"
                              : "text-rose-400"
                        }
                      >
                        {r.status}
                      </span>
                    </div>
                    <div className="mt-1 flex justify-between text-[11px] text-slate-400">
                      <span>
                        {r.symbol} • {r.timeframe}
                      </span>
                      <span>${r.metrics.net_profit.toFixed(2)}</span>
                    </div>
                  </button>
                ))
              )}
            </div>
          </aside>

          <div className="space-y-4 lg:col-span-3">
            {activeTab === "overview" && selectedRun && (
              <div className="space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800 bg-[#0b101b] p-4">
                  <div>
                    <div className="font-mono text-sm font-semibold text-slate-100">
                      {selectedRun.strategy_id} ({selectedRun.symbol} {selectedRun.timeframe})
                    </div>
                    <div className="font-mono text-xs text-slate-400">
                      Run {selectedRun.run_id} • {selectedRun.duration_ms.toFixed(1)} ms •{" "}
                      {selectedRun.status_reason}
                    </div>
                  </div>
                  <div className="flex gap-2 font-mono text-xs">
                    {selectedRun.metrics.total_trades < 20 && (
                      <span className="rounded border border-amber-500/40 bg-amber-500/15 px-2.5 py-1 text-amber-300">
                        INSUFFICIENT SAMPLE ({selectedRun.metrics.total_trades} &lt; 20 trades)
                      </span>
                    )}
                    <button
                      type="button"
                      onClick={async () => {
                        setActionMessage("Running Multi-Market Batch Backtest (TF_01/BR_01/MR_01)...");
                        const r = await fetch(`${API_BASE}/api/v1/backtesting/batch-multi`, {
                          method: "POST",
                          headers: { "Content-Type": "application/json" },
                          body: JSON.stringify({ market_scope: "ALL_FOREX", timeframe, bar_count: barCount, limit_symbols: 5 }),
                        });
                        if (r.ok) {
                          const d = await r.json();
                          setActionMessage(`Multi-Market Batch completed: ${d.runs_completed} independent runs.`);
                          await loadAll();
                        }
                      }}
                      className="rounded border border-cyan-500/40 bg-cyan-500/15 px-3 py-1 text-cyan-200 hover:bg-cyan-500/25"
                    >
                      Multi-Market Batch
                    </button>
                    <a
                      href={`${API_BASE}/api/v1/backtesting/runs/${selectedRun.run_id}/export/json`}
                      className="rounded border border-slate-700 bg-slate-800 px-3 py-1 text-slate-200 hover:bg-slate-700"
                    >
                      Export JSON
                    </a>
                    <a
                      href={`${API_BASE}/api/v1/backtesting/runs/${selectedRun.run_id}/export/csv`}
                      className="rounded border border-slate-700 bg-slate-800 px-3 py-1 text-slate-200 hover:bg-slate-700"
                    >
                      Export CSV
                    </a>
                  </div>
                </div>

                {/* 14+ Metrics Grid */}
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-5">
                  <div className="rounded border border-slate-800 bg-[#0b101b] p-3 font-mono">
                    <div className="text-[11px] text-slate-400">Net Profit</div>
                    <div className="mt-1 text-base font-bold"><PnLValue value={selectedRun.metrics.net_profit} currency="$" /></div>
                  </div>
                  <div className="rounded border border-slate-800 bg-[#0b101b] p-3 font-mono">
                    <div className="text-[11px] text-slate-400">Win Rate</div>
                    <div className="mt-1 text-base font-bold"><SemanticValue kind="info">{selectedRun.metrics.win_rate.toFixed(2)}%</SemanticValue></div>
                  </div>
                  <div className="rounded border border-slate-800 bg-[#0b101b] p-3 font-mono">
                    <div className="text-[11px] text-slate-400">Profit Factor</div>
                    <div className="mt-1 text-base font-bold">
                      <SemanticValue kind={selectedRun.metrics.total_trades < 20 ? "muted" : selectedRun.metrics.profit_factor >= 1 ? "profit" : "loss"}>
                        {selectedRun.metrics.profit_factor >= 99 && selectedRun.metrics.total_trades < 20
                          ? "Undefined (0 losses)"
                          : selectedRun.metrics.profit_factor.toFixed(2)}
                      </SemanticValue>
                    </div>
                  </div>
                  <div className="rounded border border-slate-800 bg-[#0b101b] p-3 font-mono">
                    <div className="text-[11px] text-slate-400">Expectancy</div>
                    <div className="mt-1 text-base font-bold"><PnLValue value={selectedRun.metrics.expectancy} currency="$" /></div>
                  </div>
                  <div className="rounded border border-slate-800 bg-[#0b101b] p-3 font-mono">
                    <div className="text-[11px] text-slate-400">Max Drawdown</div>
                    <div className="mt-1 text-base font-bold"><DrawdownValue value={selectedRun.metrics.max_drawdown_pct} limit={5} /></div>
                  </div>
                  {[
                    ["Sharpe Ratio", selectedRun.metrics.sharpe_ratio.toFixed(2)],
                    ["Sortino Ratio", selectedRun.metrics.sortino_ratio.toFixed(2)],
                    ["Recovery Factor", selectedRun.metrics.recovery_factor.toFixed(2)],
                    ["Avg R:R", selectedRun.metrics.average_risk_to_reward.toFixed(2)],
                    ["Total Trades", String(selectedRun.metrics.total_trades)],
                  ].map(([lbl, val]) => (
                    <div
                      key={lbl}
                      className="rounded border border-slate-800 bg-[#0b101b] p-3 font-mono"
                    >
                      <div className="text-[11px] text-slate-400">{lbl}</div>
                      <div className="mt-1 text-base font-bold text-slate-100">{val}</div>
                    </div>
                  ))}
                </div>

                {/* Equity Curve SVG */}
                <div className="rounded-lg border border-slate-800 bg-[#0b101b] p-4">
                  <h3 className="mb-2 font-mono text-xs font-semibold uppercase text-slate-400">
                    Net Equity Curve ({selectedRun.equity_curve.length} bars)
                  </h3>
                  {equitySvgPath ? (
                    <svg viewBox="0 0 600 150" className="h-40 w-full rounded bg-slate-950/60">
                      <path d={equitySvgPath} fill="none" stroke="#22d3ee" strokeWidth="2" />
                    </svg>
                  ) : (
                    <p className="font-mono text-xs text-slate-500">No equity curve points.</p>
                  )}
                </div>

                {/* Transaction Cost Breakdown */}
                <div className="rounded-lg border border-slate-800 bg-[#0b101b] p-4 font-mono text-xs">
                  <div className="mb-2 flex items-center justify-between">
                    <span className="font-semibold uppercase text-slate-300">
                      Transaction Cost Breakdown ({selectedRun.cost_breakdown.cost_source})
                    </span>
                    <span className="text-rose-300">
                      Total Cost: ${selectedRun.cost_breakdown.total_transaction_cost.toFixed(2)}
                    </span>
                  </div>
                  <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 text-slate-300">
                    <div>Spread: ${selectedRun.cost_breakdown.total_spread_cost.toFixed(2)}</div>
                    <div>Commission: ${selectedRun.cost_breakdown.total_commission_cost.toFixed(2)}</div>
                    <div>Slippage: ${selectedRun.cost_breakdown.total_slippage_cost.toFixed(2)}</div>
                    <div>Swap: ${selectedRun.cost_breakdown.total_swap_cost.toFixed(2)}</div>
                  </div>
                </div>
              </div>
            )}

            {activeTab === "wf" && selectedRun && (
              <div className="rounded-lg border border-slate-800 bg-[#0b101b] p-4 font-mono text-xs">
                <h3 className="mb-3 font-semibold uppercase text-slate-300">
                  Chronological Walk-Forward Validation
                </h3>
                {selectedRun.walk_forward ? (
                  <div className="space-y-3">
                    <div className="flex flex-wrap gap-4 text-slate-200">
                      <span>Method: {selectedRun.walk_forward.method}</span>
                      <span>OOS Score: {selectedRun.walk_forward.oos_score.toFixed(2)}/100</span>
                      <span>
                        Consistency: {selectedRun.walk_forward.oos_consistency_pct.toFixed(1)}%
                      </span>
                      <span
                        className={
                          selectedRun.walk_forward.overfitting_detected
                            ? "text-rose-400"
                            : "text-emerald-400"
                        }
                      >
                        Overfitting:{" "}
                        {selectedRun.walk_forward.overfitting_detected ? "DETECTED" : "NONE"}
                      </span>
                    </div>
                    <table className="w-full border-collapse text-left">
                      <thead>
                        <tr className="border-b border-slate-800 text-slate-400">
                          <th className="py-1">Fold</th>
                          <th>Train Bars</th>
                          <th>Test Bars</th>
                          <th>IS Net</th>
                          <th>OOS Net</th>
                          <th>OOS PF</th>
                          <th>Degradation</th>
                        </tr>
                      </thead>
                      <tbody>
                        {selectedRun.walk_forward.folds.map((f) => (
                          <tr key={f.fold_index} className="border-b border-slate-800/60">
                            <td className="py-1.5">#{f.fold_index}</td>
                            <td>{f.train_bars}</td>
                            <td>{f.test_bars}</td>
                            <td>${f.in_sample_metrics.net_profit.toFixed(2)}</td>
                            <td>${f.out_of_sample_metrics.net_profit.toFixed(2)}</td>
                            <td>{f.out_of_sample_metrics.profit_factor.toFixed(2)}</td>
                            <td>{f.degradation_ratio.toFixed(2)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <p className="text-slate-500">Walk-forward was not enabled for this run.</p>
                )}
              </div>
            )}

            {activeTab === "mc" && selectedRun && (
              <div className="rounded-lg border border-slate-800 bg-[#0b101b] p-4 font-mono text-xs">
                <h3 className="mb-3 font-semibold uppercase text-slate-300">
                  Monte Carlo Robustness Analysis
                </h3>
                {selectedRun.monte_carlo ? (
                  <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
                    <div>Simulations: {selectedRun.monte_carlo.simulations} (seed {selectedRun.monte_carlo.seed})</div>
                    <div>Median Profit: ${selectedRun.monte_carlo.median_net_profit.toFixed(2)}</div>
                    <div>P5 / P95 Profit: ${selectedRun.monte_carlo.p5_net_profit.toFixed(2)} / ${selectedRun.monte_carlo.p95_net_profit.toFixed(2)}</div>
                    <div>Median Max DD: {selectedRun.monte_carlo.median_max_dd_pct.toFixed(2)}%</div>
                    <div>P95 / P99 Max DD: {selectedRun.monte_carlo.p95_max_dd_pct.toFixed(2)}% / {selectedRun.monte_carlo.p99_max_dd_pct.toFixed(2)}%</div>
                    <div>Prob of Ruin: {selectedRun.monte_carlo.probability_of_ruin_pct.toFixed(2)}%</div>
                    <div>Prob of Profit: {selectedRun.monte_carlo.probability_of_profit_pct.toFixed(2)}%</div>
                    <div>+50% Cost Stress Net: ${selectedRun.monte_carlo.cost_stress_net_profit.toFixed(2)}</div>
                  </div>
                ) : (
                  <p className="text-slate-500">Monte Carlo was not enabled for this run.</p>
                )}
              </div>
            )}

            {activeTab === "trades" && selectedRun && (
              <div className="overflow-x-auto rounded-lg border border-slate-800 bg-[#0b101b] p-4 font-mono text-xs">
                <h3 className="mb-3 font-semibold uppercase text-slate-300">
                  Trade Ledger ({selectedRun.trades.length})
                </h3>
                <table className="w-full text-left">
                  <thead>
                    <tr className="border-b border-slate-800 text-slate-400">
                      <th className="py-1">ID</th>
                      <th>Dir</th>
                      <th>Entry</th>
                      <th>Exit</th>
                      <th>Gross</th>
                      <th>Net PnL</th>
                      <th>R</th>
                      <th>Reason</th>
                    </tr>
                  </thead>
                  <tbody>
                    {selectedRun.trades.slice(0, 100).map((t) => (
                      <tr key={t.trade_id} className="border-b border-slate-800/50">
                        <td className="py-1">{t.trade_id}</td>
                        <td>{t.direction}</td>
                        <td>{t.entry_price.toFixed(5)}</td>
                        <td>{t.exit_price.toFixed(5)}</td>
                        <td>${t.gross_pnl.toFixed(2)}</td>
                        <td className={t.net_pnl >= 0 ? "text-emerald-400" : "text-rose-400"}>
                          ${t.net_pnl.toFixed(2)}
                        </td>
                        <td>{t.r_multiple.toFixed(2)}R</td>
                        <td>{t.exit_reason}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {activeTab === "compare" && (
              <div className="overflow-x-auto rounded-lg border border-slate-800 bg-[#0b101b] p-4 font-mono text-xs">
                <h3 className="mb-3 font-semibold uppercase text-slate-300">
                  Strategy Validation Leaderboard ({validations.length})
                </h3>
                <table className="w-full text-left">
                  <thead>
                    <tr className="border-b border-slate-800 text-slate-400">
                      <th className="py-1">Strategy</th>
                      <th>Symbol/TF</th>
                      <th>Verdict</th>
                      <th>OOS Score</th>
                      <th>OOS PF</th>
                      <th>OOS DD%</th>
                      <th>Eligibility</th>
                    </tr>
                  </thead>
                  <tbody>
                    {validations.map((v) => (
                      <tr
                        key={`${v.strategy_id}_${v.symbol}_${v.timeframe}`}
                        className="border-b border-slate-800/50"
                      >
                        <td className="py-1.5">{v.strategy_id}</td>
                        <td>
                          {v.symbol} {v.timeframe}
                        </td>
                        <td
                          className={
                            v.validation_status === "PASS" ? "text-emerald-400" : "text-rose-400"
                          }
                        >
                          {v.validation_status}
                        </td>
                        <td>{v.oos_score.toFixed(2)}</td>
                        <td>{v.oos_profit_factor.toFixed(2)}</td>
                        <td>{v.oos_max_dd_pct.toFixed(2)}%</td>
                        <td className="text-slate-400">{v.eligibility_note}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {activeTab === "data" && (
              <div className="space-y-4 font-mono text-xs">
                <div className="rounded-lg border border-slate-800 bg-[#0b101b] p-4">
                  <h3 className="mb-2 font-semibold uppercase text-slate-300">
                    DuckDB / Parquet Historical Datasets ({datasets.length})
                  </h3>
                  {datasets.map((d) => (
                    <div
                      key={d.dataset_id}
                      className="flex flex-wrap justify-between border-b border-slate-800/60 py-1.5"
                    >
                      <span>
                        {d.symbol} {d.timeframe} ({d.bar_count} bars • {d.source})
                      </span>
                      <span className={d.quality.is_valid ? "text-emerald-400" : "text-amber-400"}>
                        {d.quality.is_valid ? "VALID" : "INVALID"}
                      </span>
                    </div>
                  ))}
                </div>

                {mt5Tester && (
                  <div className="rounded-lg border border-slate-800 bg-[#0b101b] p-4">
                    <h3 className="mb-2 font-semibold uppercase text-slate-300">
                      MT5 Strategy Tester Bridge ({mt5Tester.bridge_mode})
                    </h3>
                    <p className="text-slate-300">
                      Terminal Installed: {mt5Tester.terminal_installed ? "YES" : "NO"}{" "}
                      {mt5Tester.terminal_path ? `(${mt5Tester.terminal_path})` : ""}
                    </p>
                    <p className="mt-1 text-amber-300">
                      Automated Execution Supported: {String(mt5Tester.automated_execution_supported)}
                    </p>
                    <pre className="mt-2 overflow-x-auto rounded bg-slate-950 p-2 text-[11px] text-slate-300">
                      {mt5Tester.generated_ini_preview}
                    </pre>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      </div>
    </TerminalShell>
  );
}
