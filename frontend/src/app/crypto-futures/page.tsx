"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Activity, BarChart3, Play, RefreshCw, ShieldAlert, TrendingDown, TrendingUp } from "lucide-react";
import {
  CryptoFuturesOpportunityCard,
  type UnifiedOpportunityCardData,
} from "@/components/CryptoFuturesOpportunityCard";
import { StatusBadge } from "@/components/StatusBadge";
import { TerminalShell } from "@/components/TerminalShell";
import { getApiBaseUrl } from "@/lib/api";
import { useSystemStatus } from "@/lib/useSystemStatus";

type TabId = "overview" | "scanner" | "signals" | "performance" | "backtest" | "fincept";

interface ContractRow {
  symbol: string;
  liquidity_tier: string;
  liquidity_score: number;
  data_state: string;
  last_price?: number | null;
  bid?: number | null;
  ask?: number | null;
  spread_bps?: number | null;
  quote_volume_24h: number;
  price_change_pct_24h: number;
  range_volatility_pct_24h?: number | null;
  funding_rate?: number | null;
  freshness_seconds?: number | null;
  mark_price?: number | null;
  index_price?: number | null;
}

interface SymbolAnalysisRow {
  symbol: string;
  provider: string;
  contract_type: string;
  liquidity_tier: string;
  liquidity_score: number;
  data_state: string;
  transport: string;
  bid?: number | null;
  ask?: number | null;
  mark_price?: number | null;
  index_price?: number | null;
  spread_bps?: number | null;
  freshness_seconds?: number | null;
  quote_volume_24h: number;
  open_interest_usd?: number | null;
  oi_change_4h_pct?: number | null;
  funding_rate_bps?: number | null;
  funding_extreme?: string;
  basis_bps?: number | null;
  market_regime: string;
  mtf_alignment: string;
  patterns_count: number;
  top_direction: string;
  top_rank_score: number;
  analyzed_at_utc: string;
  derivatives?: Record<string, unknown>;
  mtf?: Record<string, unknown>;
  regime?: Record<string, unknown>;
}

interface FuturesSignalRow {
  signal_id: string;
  instrument: string;
  provider: string;
  contract_type: string;
  timeframe: string;
  direction: string;
  strategy_id: string;
  lifecycle_state: string;
  outcome: string;
  entry_low?: number | null;
  entry_high?: number | null;
  entry_ref?: number | null;
  stop_loss?: number | null;
  tp1?: number | null;
  tp2?: number | null;
  risk_reward_tp1?: number | null;
  estimated_fee_bps?: number;
  estimated_slippage_bps?: number;
  estimated_funding_bps?: number;
  estimated_total_cost_bps: number;
  expected_net_value_r?: number | null;
  realized_r?: number | null;
  realized_net_r?: number | null;
  closed_at_utc?: string | null;
  holding_minutes?: number | null;
  source_mode?: string;
  resolution_source?: string | null;
  calibration_status: string;
  calibrated_probability?: number | null;
  historical_strategy_win_rate_pct?: number | null;
  resolved_sample_size?: number;
  strategy_validation_status: string;
  market_regime: string;
  mtf_confirmation: string;
  rank_score: number;
  rank_breakdown?: Record<string, number>;
  explanation: string;
  rejection_reasons: string[];
  transitions?: Array<{ from_state?: string | null; to_state: string; timestamp_utc: string; reason: string }>;
}

interface PerfGroup {
  total: number;
  long: number;
  short: number;
  wait: number;
  resolved_signals?: number;
  wins: number;
  losses: number;
  breakeven?: number;
  win_rate_pct: number | null;
  expectancy_net_r: number | null;
  profit_factor?: number | null;
  profit_factor_status?: string;
  wilson_ci_95?: { low_pct: number | null; high_pct: number | null };
}

interface TenWindowSlice {
  label: string;
  target_window: number | null;
  full_window_available: boolean;
  sample_note: string;
  window_start_utc: string | null;
  window_end_utc: string | null;
  resolved_signals: number;
  wins: number;
  losses: number;
  breakeven: number;
  win_rate_pct: number | null;
  wilson_ci_95: { low_pct: number | null; high_pct: number | null };
  profitable_per_10: number | null;
  losses_per_10: number | null;
  breakeven_per_10: number | null;
  profit_factor: number | null;
  profit_factor_status: string;
  expectancy_net_r: number | null;
  net_pnl_r: number | null;
}

interface StrategyLeaderboardRow {
  strategy_id: string;
  version: string;
  classification: string;
  validated_runs: number;
  validation_runs_total: number;
  total_signals_generated: number;
  resolved_signals: number;
  wins: number;
  losses: number;
  breakeven: number;
  win_rate_pct: number | null;
  wilson_ci_95: { low_pct: number | null; high_pct: number | null };
  profitable_per_10: number | null;
  profit_factor: number | null;
  profit_factor_status: string;
  expectancy_net_r: number | null;
  max_drawdown_r: number | null;
  backtest_oos_trades_total: number;
  backtest_avg_oos_expectancy_r: number | null;
  backtest_avg_wf_expectancy_r: number | null;
  backtest_avg_stress_15x_r: number | null;
  backtest_avg_stress_20x_r: number | null;
  backtest_max_dd_r: number | null;
}

interface CalibrationInfo {
  model_version: string;
  status: string;
  display: string;
  reason: string;
  sample_size: number;
  min_floor_required: number;
  promoted_min_required: number;
  observed_win_rate_pct: number | null;
  wilson_ci_95: { low_pct: number | null; high_pct: number | null };
  brier_score: number | null;
  log_loss: number | null;
  calibrated_probability_available: boolean;
  reliability_diagram: Array<{ bin: string; count: number; avg_predicted_prob: number; actual_win_freq: number }>;
}

interface FinceptBundle {
  adapter_version: string;
  legal_mode: string;
  validation_status: string;
  modules_count: number;
  available_count: number;
  captured_at_utc: string;
  modules: Record<string, {
    provider: string;
    module: string;
    symbol: string;
    timeframe: string;
    data_timestamp: string | null;
    data_provenance: string;
    availability_status: string;
    validation_status: string;
    processing_time_ms: number;
    output: Record<string, unknown>;
    error_reason: string | null;
  }>;
}

interface OverviewData {
  shadow_mode: boolean;
  live_trading_enabled: boolean;
  health: {
    eligible_contracts: number;
    excluded_contracts_summary: Record<string, number>;
    websocket: {
      effective_state: string;
      connected: boolean;
      messages_received: number;
      duplicates_dropped: number;
      reconnect_count: number;
    };
    rate_limit: { used_weight_1m: number; hard_limit_1m: number; rate_limit_hits: number };
  };
  last_cycle: Record<string, unknown> | null;
  breadth: { eligible_contracts: number; advancers: number; decliners: number; flat: number };
  top_movers: ContractRow[];
  high_volume: ContractRow[];
  funding_extremes: ContractRow[];
  volatility_rankings: ContractRow[];
  oi_changes: SymbolAnalysisRow[];
  analyzed_count: number;
  performance: {
    total_signals: number;
    long_signals: number;
    short_signals: number;
    wait_signals: number;
    active_signals: number;
    rejected_signals: number;
    expired_signals: number;
    resolved_trades: number;
    resolved_signals?: number;
    wins: number;
    losses: number;
    breakeven?: number;
    unresolved_signals?: number;
    win_rate_denominator?: number;
    win_rate_pct: number | null;
    wilson_ci_95?: { low_pct: number | null; high_pct: number | null };
    profitable_per_10?: number | null;
    profit_factor: number | null;
    profit_factor_status?: string;
    expectancy_net_r: number | null;
    net_pnl_r?: number | null;
    max_drawdown_r: number | null;
    avg_holding_minutes: number | null;
    estimated_costs_bps_sum: number;
    calibration?: CalibrationInfo;
    ten_signal_view?: {
      last_10: TenWindowSlice;
      last_50: TenWindowSlice;
      last_100: TenWindowSlice;
      all_time: TenWindowSlice;
      long_only: TenWindowSlice;
      short_only: TenWindowSlice;
    };
    strategy_leaderboard?: StrategyLeaderboardRow[];
    by_symbol: Record<string, PerfGroup>;
    by_timeframe: Record<string, PerfGroup>;
    by_strategy: Record<string, PerfGroup>;
    by_direction?: Record<string, PerfGroup>;
    by_regime: Record<string, PerfGroup>;
    by_execution_mode?: Record<string, PerfGroup>;
    sample_note: string;
  };
}

interface ValidationRow {
  strategy_id: string;
  symbol: string;
  timeframe: string;
  status: string;
  oos_trades: number;
  oos_win_rate_pct?: number | null;
  oos_profit_factor?: number | null;
  oos_expectancy_r?: number | null;
  oos_max_dd_pct?: number | null;
  reason?: string;
}

interface GateRow {
  id: number;
  gate: string;
  status: string;
  evidence: string;
}

function fmt(n: number | null | undefined, digits = 2): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return n.toLocaleString(undefined, { maximumFractionDigits: digits, minimumFractionDigits: 0 });
}

function fmtUsd(n: number | null | undefined): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  if (Math.abs(n) >= 1e9) return `$${(n / 1e9).toFixed(2)}B`;
  if (Math.abs(n) >= 1e6) return `$${(n / 1e6).toFixed(2)}M`;
  if (Math.abs(n) >= 1e3) return `$${(n / 1e3).toFixed(1)}K`;
  return `$${n.toFixed(0)}`;
}

interface OpportunityViewPayload {
  scan_id: string;
  best_opportunity: UnifiedOpportunityCardData | null;
  active_long: UnifiedOpportunityCardData[];
  active_short: UnifiedOpportunityCardData[];
  waiting_for_confirmation: UnifiedOpportunityCardData[];
  shadow_signals: UnifiedOpportunityCardData[];
  rejected_candidates: UnifiedOpportunityCardData[];
  expired_signals: UnifiedOpportunityCardData[];
  resolved_signals: UnifiedOpportunityCardData[];
  signal_history: UnifiedOpportunityCardData[];
  diagnostics: {
    empty_state_code?: string;
    empty_state_title?: string;
    empty_state_detail?: string;
    scanner_running?: boolean;
    scan_in_progress?: boolean;
    provider_status?: string;
    ws_state?: string;
    analyzed_count?: number;
    stale_count?: number;
    long_count?: number;
    short_count?: number;
    wait_count?: number;
    rejected_count?: number;
    expired_count?: number;
    resolved_count?: number;
    qualified_count?: number;
    top_rejection_reasons?: Array<{ reason: string; count: number }>;
    last_scan_utc?: string | null;
    last_update_utc?: string | null;
    calibration_display?: string;
    calibration_reason?: string;
    calibration_sample_size?: number;
    calibration_min_floor?: number;
  };
}

export default function CryptoFuturesPage() {
  const { data: statusData, error: statusError } = useSystemStatus();
  const [tab, setTab] = useState<TabId>("overview");
  const [overview, setOverview] = useState<OverviewData | null>(null);
  const [analyses, setAnalyses] = useState<SymbolAnalysisRow[]>([]);
  const [signals, setSignals] = useState<FuturesSignalRow[]>([]);
  const [oppView, setOppView] = useState<OpportunityViewPayload | null>(null);
  const [validations, setValidations] = useState<ValidationRow[]>([]);
  const [gates, setGates] = useState<{ verdict: string; demo_verdict?: string; demo_blockers?: string[]; pass_count: number; partial_count: number; fail_count: number; not_tested_count: number; gates: GateRow[] } | null>(null);
  const [fincept, setFincept] = useState<FinceptBundle | null>(null);
  const [coverage, setCoverage] = useState<Record<string, unknown> | null>(null);
  const [conflicts, setConflicts] = useState<{
    total_conflicts: number;
    same_tf_conflicts: number;
    cross_tf_conflicts: number;
    conflicts: Array<{
      conflict_id: string;
      symbol: string;
      conflict_type: string;
      resolution_policy: string;
      long_signals: Array<{ signal_id: string; timeframe: string; strategy_id: string; rank_score: number }>;
      short_signals: Array<{ signal_id: string; timeframe: string; strategy_id: string; rank_score: number }>;
    }>;
  } | null>(null);
  const [researchJobs, setResearchJobs] = useState<Array<{
    job_id: string;
    job_type: string;
    status: string;
    current_symbol?: string | null;
    current_strategy?: string | null;
    completed_configs: number;
    total_configs: number;
    elapsed_ms: number;
    failure_reason?: string | null;
  }>>([]);
  const [ablations, setAblations] = useState<Array<{
    ablation_id: string;
    strategy_id: string;
    symbol: string;
    timeframe: string;
    model_label: string;
    oos_trades: number;
    oos_win_rate_pct?: number | null;
    oos_expectancy_r?: number | null;
    stress_15x_exp_r?: number | null;
    classification: string;
  }>>([]);
  const [universeScreen, setUniverseScreen] = useState<{
    count?: number;
    eligible_universe?: number;
    screen_coverage_pct?: number;
    breadth?: { market_state?: string; advancers?: number; decliners?: number; advancers_pct?: number; median_change_24h_pct?: number };
  } | null>(null);
  const [research192, setResearch192] = useState<{
    available?: boolean;
    run_id?: string;
    holdout_failed_count?: number;
    auto_promotion_applied?: boolean;
    win_rate_target_70_80_status?: string;
    loss_analysis?: {
      resolved_total?: number;
      rolling_windows?: {
        last_10?: { actual_sample?: number; wins?: number; losses?: number; win_rate_pct?: number | null; net_r?: number };
        last_25?: { actual_sample?: number; sufficient_for_window?: boolean; wins?: number; losses?: number; win_rate_pct?: number | null };
      };
    };
    improved_validated_challengers?: Array<{ candidate: string; strategy_id: string; symbol: string; timeframe: string; filter: string; wf_trades: number; wf_wr_pct: number; wf_exp_r: number; holdout_exp_r: number | null; readiness_tier: string }>;
  } | null>(null);
  const [demoStatus, setDemoStatus] = useState<{ environment?: string; capability?: string; credential_source?: string; real_trading_authorized?: boolean } | null>(null);
  const [ml202, setMl202] = useState<{
    available?: boolean;
    run_id?: string;
    total_historical_samples?: number;
    best_ml_challenger?: string | null;
    auto_promotion_applied?: boolean;
    forward_evaluation?: {
      resolved_total?: number;
      independent_event_clusters?: number;
      win_rate_pct?: number;
      expectancy_net_r?: number;
      last_10?: { wins?: number; losses?: number; win_rate_pct?: number; net_r?: number };
      adwin_drift?: { drift_detected?: boolean; drift_points?: number };
      calibration?: { status?: string; platt_brier_skill?: number };
    };
  } | null>(null);
  const [dirFilter, setDirFilter] = useState<string>("ALL");
  const [selectedSig, setSelectedSig] = useState<FuturesSignalRow | null>(null);
  const [selectedSym, setSelectedSym] = useState<SymbolAnalysisRow | null>(null);
  const [busy, setBusy] = useState(false);
  const [btBusy, setBtBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const reqSeqRef = useRef(0);
  const inFlightRef = useRef(false);
  const abortRef = useRef<AbortController | null>(null);

  const loadAll = useCallback(async () => {
    if (inFlightRef.current) return;
    inFlightRef.current = true;
    const seq = ++reqSeqRef.current;
    abortRef.current?.abort();
    const ctrl = new AbortController();
    abortRef.current = ctrl;

    const fetchWithTimeout = async (url: string, label: string, timeoutMs = 12000) => {
      const tCtrl = new AbortController();
      const onParentAbort = () => tCtrl.abort();
      ctrl.signal.addEventListener("abort", onParentAbort, { once: true });
      const timer = setTimeout(() => tCtrl.abort(), timeoutMs);
      try {
        const res = await fetch(url, { cache: "no-store", signal: tCtrl.signal });
        if (!res.ok) throw new Error(`${label}: HTTP ${res.status}`);
        return await res.json();
      } finally {
        clearTimeout(timer);
        ctrl.signal.removeEventListener("abort", onParentAbort);
      }
    };

    try {
      const base = getApiBaseUrl();
      const endpoints: Array<{ label: string; url: string; apply: (d: unknown) => void }> = [
        { label: "overview", url: `${base}/api/v1/crypto-futures/overview`, apply: (d) => setOverview(d as OverviewData) },
        { label: "symbols", url: `${base}/api/v1/crypto-futures/symbols?limit=100`, apply: (d) => setAnalyses(((d as { items?: SymbolAnalysisRow[] }).items) || []) },
        { label: "signals", url: `${base}/api/v1/crypto-futures/signals?direction=${encodeURIComponent(dirFilter)}&limit=300`, apply: (d) => setSignals(((d as { signals?: FuturesSignalRow[] }).signals) || []) },
        { label: "validations", url: `${base}/api/v1/crypto-futures/validations`, apply: (d) => setValidations(((d as { validations?: ValidationRow[] }).validations) || []) },
        { label: "readiness-gates", url: `${base}/api/v1/crypto-futures/readiness-gates`, apply: (d) => setGates(d as typeof gates) },
        { label: "fincept-research", url: `${base}/api/v1/crypto-futures/fincept-research`, apply: (d) => setFincept(d as FinceptBundle) },
        { label: "opportunity-view", url: `${base}/api/v1/crypto-futures/opportunity-view?include_history=true&limit_signals=500`, apply: (d) => setOppView(d as OpportunityViewPayload) },
        { label: "coverage", url: `${base}/api/v1/crypto-futures/coverage`, apply: (d) => setCoverage(d as Record<string, unknown>) },
        { label: "conflicts", url: `${base}/api/v1/crypto-futures/conflicts`, apply: (d) => setConflicts(d as typeof conflicts) },
        { label: "research-jobs", url: `${base}/api/v1/crypto-futures/research-jobs?limit=10`, apply: (d) => setResearchJobs(((d as { jobs?: typeof researchJobs }).jobs) || []) },
        { label: "ablations", url: `${base}/api/v1/crypto-futures/ablations?limit=60`, apply: (d) => setAblations(((d as { ablations?: typeof ablations }).ablations) || []) },
        { label: "universe-screen", url: `${base}/api/v1/crypto-futures/universe-screen?limit=600`, apply: (d) => setUniverseScreen(d as typeof universeScreen) },
        { label: "research-19-2", url: `${base}/api/v1/crypto-futures/research-19-2`, apply: (d) => setResearch192(d as typeof research192) },
        { label: "demo-status", url: `${base}/api/v1/exchange/binance-futures/status`, apply: (d) => setDemoStatus(d as typeof demoStatus) },
        { label: "ml-phase20-2", url: `${base}/api/v1/crypto-futures/ml-phase20-2`, apply: (d) => setMl202(d as typeof ml202) },
      ];

      const settled = await Promise.allSettled(
        endpoints.map((ep) => fetchWithTimeout(ep.url, ep.label))
      );

      // Ignore stale responses if a newer refresh superseded this one or component unmounted
      if (seq !== reqSeqRef.current || ctrl.signal.aborted) return;

      const failed: string[] = [];
      settled.forEach((res, i) => {
        if (res.status === "fulfilled") {
          endpoints[i].apply(res.value);
        } else {
          const msg = res.reason instanceof Error ? res.reason.message : `${endpoints[i].label}: failed`;
          failed.push(msg);
        }
      });
      setErr(failed.length > 0 ? `Partial refresh failure (${failed.length}/${endpoints.length}): ${failed.slice(0, 4).join("; ")}${failed.length > 4 ? "..." : ""}` : null);
    } finally {
      if (seq === reqSeqRef.current) {
        inFlightRef.current = false;
      }
    }
  }, [dirFilter]);

  useEffect(() => {
    void loadAll();
    const id = setInterval(() => void loadAll(), 15000);
    return () => {
      clearInterval(id);
      abortRef.current?.abort();
      inFlightRef.current = false;
    };
  }, [loadAll]);

  const runScan = async () => {
    setBusy(true);
    setErr(null);
    try {
      const res = await fetch(`${getApiBaseUrl()}/api/v1/crypto-futures/scan?max_symbols=10`, { method: "POST" });
      if (!res.ok) throw new Error(`Scan failed: HTTP ${res.status}`);
      await loadAll();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Scan failed");
    } finally {
      setBusy(false);
    }
  };

  const runBacktest = async () => {
    setBtBusy(true);
    setErr(null);
    try {
      const res = await fetch(`${getApiBaseUrl()}/api/v1/crypto-futures/backtest?symbols=BTCUSDT,ETHUSDT,SOLUSDT&timeframe=H1&candle_limit=1000`, { method: "POST" });
      if (!res.ok) throw new Error(`Backtest failed: HTTP ${res.status}`);
      await loadAll();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Backtest failed");
    } finally {
      setBtBusy(false);
    }
  };

  const p = overview?.performance;
  const ws = overview?.health.websocket;

  return (
    <TerminalShell statusData={statusData} backendError={statusError}>
      <div className="space-y-4">
        {/* Header & Controls */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-3">
          <div>
            <h1 className="text-lg font-semibold tracking-tight text-slate-100">
              Crypto Futures Intelligence & Signal Engine
            </h1>
            <p className="font-mono text-[11px] text-slate-400">
              Binance USDⓈ-M USDT Perpetuals Only (No Spot/COIN-M/TradFi Mix) • SHADOW MODE • LIVE TRADING LOCKED
            </p>
          </div>
          <div className="flex items-center gap-2">
            <StatusBadge status={ws?.effective_state ?? "DISCONNECTED"} />
            <StatusBadge status={gates?.verdict ?? "NOT_READY_FOR_LIVE"} />
            <button
              onClick={() => void runScan()}
              disabled={busy}
              className="flex items-center gap-1.5 rounded border border-cyan-500/40 bg-cyan-500/15 px-3 py-1.5 font-mono text-xs text-cyan-200 hover:bg-cyan-500/25 disabled:opacity-50"
            >
              <Play className="h-3.5 w-3.5" />
              {busy ? "Scanning..." : "Run Futures Scan"}
            </button>
            <button
              onClick={() => void loadAll()}
              className="flex items-center gap-1.5 rounded border border-slate-700 bg-slate-800/60 px-2.5 py-1.5 font-mono text-xs text-slate-200 hover:bg-slate-700"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </button>
          </div>
        </div>

        {err && (
          <div className="rounded border border-rose-500/40 bg-rose-500/10 px-3 py-2 font-mono text-xs text-rose-300">
            {err}
          </div>
        )}

        {/* Top KPI Strip */}
        <div className="grid grid-cols-2 gap-2 md:grid-cols-4 lg:grid-cols-6">
          {[
            { label: "Eligible USDT Perps", value: fmt(overview?.health.eligible_contracts, 0), sub: "TRADING PERPETUAL" },
            { label: "Analyzed Pairs", value: fmt(overview?.analyzed_count, 0), sub: `Cycle: ${String(overview?.last_cycle?.scan_id ?? "—")}` },
            { label: "WS Stream / Dedup", value: `${ws?.messages_received ?? 0}`, sub: `Drop: ${ws?.duplicates_dropped ?? 0} • Reconn: ${ws?.reconnect_count ?? 0}` },
            { label: "Signals L / S / W", value: `${p?.long_signals ?? 0} / ${p?.short_signals ?? 0} / ${p?.wait_signals ?? 0}`, sub: `Active: ${p?.active_signals ?? 0} • Rej: ${p?.rejected_signals ?? 0}` },
            { label: "Resolved / WR%", value: `${p?.resolved_trades ?? 0} / ${p?.win_rate_pct != null ? `${p.win_rate_pct}%` : "UNAVAIL"}`, sub: `Exp: ${p?.expectancy_net_r != null ? `${p.expectancy_net_r}R` : "—"}` },
            { label: "REST Weight (1m)", value: `${overview?.health.rate_limit.used_weight_1m ?? 0} / ${overview?.health.rate_limit.hard_limit_1m ?? 2400}`, sub: `429/418 hits: ${overview?.health.rate_limit.rate_limit_hits ?? 0}` },
          ].map((k) => (
            <div key={k.label} className="rounded border border-slate-800 bg-[#0d131f] p-3">
              <div className="font-mono text-[10px] uppercase tracking-wider text-slate-400">{k.label}</div>
              <div className="mt-1 font-mono text-base font-semibold text-slate-100 tabular-nums">{k.value}</div>
              <div className="mt-0.5 truncate font-mono text-[10px] text-slate-500">{k.sub}</div>
            </div>
          ))}
        </div>

        {/* Navigation Tabs */}
        <div className="flex flex-wrap gap-1.5 border-b border-slate-800 pb-2">
          {(
            [
              ["overview", "Market Overview", Activity],
              ["scanner", "Futures Scanner", BarChart3],
              ["signals", "Signal Center & Lifecycle", TrendingUp],
              ["performance", "Performance Analytics", TrendingDown],
              ["backtest", "Validation & Readiness Gates", ShieldAlert],
              ["fincept", "Fincept Quant Research", Activity],
            ] as Array<[TabId, string, typeof Activity]>
          ).map(([id, label, Icon]) => (
            <button
              key={id}
              onClick={() => setTab(id)}
              className={`flex items-center gap-1.5 rounded px-3 py-1.5 font-mono text-xs transition ${
                tab === id
                  ? "border border-cyan-500/50 bg-cyan-500/15 text-cyan-200"
                  : "border border-slate-800 bg-[#0d131f] text-slate-400 hover:text-slate-200"
              }`}
            >
              <Icon className="h-3.5 w-3.5" />
              {label}
            </button>
          ))}
        </div>

        {/* TAB: OVERVIEW */}
        {tab === "overview" && overview && (
          <div className="space-y-4">
            {/* Phase 18.2 Market Coverage Progress Strip */}
            {coverage && (
              <div className="rounded border border-cyan-500/30 bg-[#0d131f] p-3 font-mono text-[11px]" data-testid="cf-coverage-panel">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold uppercase text-cyan-300">Progressive Full-Universe Coverage Scheduler</span>
                  <span className="text-[10px] text-slate-400">
                    RR Cursor: {String(coverage.rr_cursor ?? 0)} • Circuit: {coverage.circuit_open ? "OPEN" : "CLOSED"} • Remaining: {String(coverage.remaining_instruments ?? 0)}
                  </span>
                </div>
                <div className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-6">
                  <div className="rounded bg-[#090d16] p-2"><div className="text-[10px] text-slate-400">Eligible</div><div className="text-sm font-bold text-slate-100">{String(coverage.eligible_universe ?? 0)}</div></div>
                  <div className="rounded bg-[#090d16] p-2"><div className="text-[10px] text-slate-400">Current Batch</div><div className="text-sm font-bold text-cyan-200">{String(coverage.current_batch_size ?? 0)}</div></div>
                  <div className="rounded bg-[#090d16] p-2"><div className="text-[10px] text-slate-400">Window Analyzed</div><div className="text-sm font-bold text-emerald-300">{String(coverage.unique_analyzed_window ?? 0)}</div></div>
                  <div className="rounded bg-[#090d16] p-2"><div className="text-[10px] text-slate-400">Hist. Analyzed</div><div className="text-sm font-bold text-slate-200">{String(coverage.unique_analyzed_historical ?? 0)}</div></div>
                  <div className="rounded bg-[#090d16] p-2"><div className="text-[10px] text-slate-400">Coverage %</div><div className="text-sm font-bold text-cyan-300">{String(coverage.coverage_pct ?? 0)}%</div></div>
                  <div className="rounded bg-[#090d16] p-2"><div className="text-[10px] text-slate-400">Failed / Stale</div><div className="text-sm font-bold text-amber-300">{String(coverage.failed_count ?? 0)} / {String(coverage.stale_count ?? 0)}</div></div>
                </div>
                <div className="mt-2 h-1.5 w-full rounded bg-slate-800">
                  <div className="h-1.5 rounded bg-cyan-400" style={{ width: `${Math.min(100, Number(coverage.coverage_pct ?? 0))}%` }} />
                </div>
              </div>
            )}
            <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
              {/* Breadth */}
              <div className="rounded border border-slate-800 bg-[#0d131f] p-3">
                <h2 className="font-mono text-xs font-semibold uppercase text-slate-300">Market Breadth</h2>
                <div className="mt-2 flex items-baseline justify-between font-mono text-xs">
                  <span className="text-emerald-400">Advancers: {overview.breadth.advancers}</span>
                  <span className="text-rose-400">Decliners: {overview.breadth.decliners}</span>
                  <span className="text-slate-400">Flat: {overview.breadth.flat}</span>
                </div>
                <p className="mt-2 font-mono text-[10px] text-slate-500">
                  Excluded non-USDT/non-perpetual contracts:{" "}
                  {Object.entries(overview.health.excluded_contracts_summary || {})
                    .slice(0, 4)
                    .map(([k, v]) => `${k}=${v}`)
                    .join(", ") || "—"}
                </p>
              </div>
              {/* Top Movers */}
              <div className="rounded border border-slate-800 bg-[#0d131f] p-3">
                <h2 className="font-mono text-xs font-semibold uppercase text-slate-300">Top 24h Movers</h2>
                <div className="mt-2 space-y-1 font-mono text-[11px]">
                  {overview.top_movers.slice(0, 5).map((m) => (
                    <div key={m.symbol} className="flex justify-between">
                      <span className="text-slate-200">{m.symbol}</span>
                      <span className={m.price_change_pct_24h >= 0 ? "text-emerald-400 tabular-nums" : "text-rose-400 tabular-nums"}>
                        {m.price_change_pct_24h >= 0 ? "+" : ""}
                        {m.price_change_pct_24h.toFixed(2)}%
                      </span>
                    </div>
                  ))}
                </div>
              </div>
              {/* Funding Extremes */}
              <div className="rounded border border-slate-800 bg-[#0d131f] p-3">
                <h2 className="font-mono text-xs font-semibold uppercase text-slate-300">Funding Extremes (8h bps)</h2>
                <div className="mt-2 space-y-1 font-mono text-[11px]">
                  {overview.funding_extremes.slice(0, 5).map((m) => {
                    const bps = (m.funding_rate ?? 0) * 10000;
                    return (
                      <div key={m.symbol} className="flex justify-between">
                        <span className="text-slate-200">{m.symbol}</span>
                        <span className={bps >= 0 ? "text-amber-300 tabular-nums" : "text-cyan-300 tabular-nums"}>
                          {bps >= 0 ? "+" : ""}
                          {bps.toFixed(3)} bps
                        </span>
                      </div>
                    );
                  })}
                </div>
              </div>
              {/* High Volume */}
              <div className="rounded border border-slate-800 bg-[#0d131f] p-3">
                <h2 className="font-mono text-xs font-semibold uppercase text-slate-300">High 24h Quote Volume</h2>
                <div className="mt-2 space-y-1 font-mono text-[11px]">
                  {overview.high_volume.slice(0, 5).map((m) => (
                    <div key={m.symbol} className="flex justify-between">
                      <span className="text-slate-200">{m.symbol}</span>
                      <span className="text-slate-300 tabular-nums">{fmtUsd(m.quote_volume_24h)}</span>
                    </div>
                  ))}
                </div>
              </div>
              {/* OI Changes */}
              <div className="rounded border border-slate-800 bg-[#0d131f] p-3">
                <h2 className="font-mono text-xs font-semibold uppercase text-slate-300">OI Changes (4h)</h2>
                <div className="mt-2 space-y-1 font-mono text-[11px]">
                  {overview.oi_changes.length === 0 && <div className="text-slate-500">Run a scan to populate OI deltas.</div>}
                  {overview.oi_changes.slice(0, 5).map((a) => (
                    <div key={a.symbol} className="flex justify-between">
                      <span className="text-slate-200">{a.symbol}</span>
                      <span className={(a.oi_change_4h_pct ?? 0) >= 0 ? "text-emerald-400 tabular-nums" : "text-rose-400 tabular-nums"}>
                        {(a.oi_change_4h_pct ?? 0) >= 0 ? "+" : ""}
                        {fmt(a.oi_change_4h_pct, 2)}%
                      </span>
                    </div>
                  ))}
                </div>
              </div>
              {/* Volatility Rankings */}
              <div className="rounded border border-slate-800 bg-[#0d131f] p-3">
                <h2 className="font-mono text-xs font-semibold uppercase text-slate-300">24h Range Volatility</h2>
                <div className="mt-2 space-y-1 font-mono text-[11px]">
                  {overview.volatility_rankings.slice(0, 5).map((m) => (
                    <div key={m.symbol} className="flex justify-between">
                      <span className="text-slate-200">{m.symbol}</span>
                      <span className="text-violet-300 tabular-nums">{fmt(m.range_volatility_pct_24h, 2)}%</span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        )}

        {/* TAB: FUTURES SCANNER */}
        {tab === "scanner" && (
          <div className="grid gap-4 lg:grid-cols-3">
            <div className="overflow-auto rounded border border-slate-800 bg-[#0d131f] lg:col-span-2">
              <table className="w-full text-left font-mono text-[11px]">
                <thead className="border-b border-slate-800 bg-[#090d16] text-slate-400">
                  <tr>
                    <th className="px-2.5 py-2">Symbol</th>
                    <th className="px-2.5 py-2">Tier</th>
                    <th className="px-2.5 py-2">State / Age</th>
                    <th className="px-2.5 py-2 text-right">Bid / Ask</th>
                    <th className="px-2.5 py-2 text-right">Spread</th>
                    <th className="px-2.5 py-2 text-right">OI USD</th>
                    <th className="px-2.5 py-2 text-right">Fund bps</th>
                    <th className="px-2.5 py-2">Regime</th>
                    <th className="px-2.5 py-2">MTF</th>
                    <th className="px-2.5 py-2">Signal</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60">
                  {analyses.length === 0 && (
                    <tr><td colSpan={10} className="px-3 py-6 text-center text-slate-500">No analyzed pairs yet — click Run Futures Scan.</td></tr>
                  )}
                  {analyses.map((row) => (
                    <tr
                      key={row.symbol}
                      onClick={() => setSelectedSym(row)}
                      className={`cursor-pointer hover:bg-slate-800/40 ${selectedSym?.symbol === row.symbol ? "bg-cyan-500/10" : ""}`}
                    >
                      <td className="px-2.5 py-2 font-semibold text-slate-100">{row.symbol}</td>
                      <td className="px-2.5 py-2 text-slate-400">{row.liquidity_tier}</td>
                      <td className="px-2.5 py-2">
                        <span className={row.data_state === "LIVE" ? "text-emerald-400" : "text-amber-300"}>{row.data_state}</span>
                        <span className="ml-1 text-slate-500">{fmt(row.freshness_seconds, 1)}s</span>
                      </td>
                      <td className="px-2.5 py-2 text-right tabular-nums text-slate-200">{fmt(row.bid, 4)} / {fmt(row.ask, 4)}</td>
                      <td className="px-2.5 py-2 text-right tabular-nums text-slate-300">{fmt(row.spread_bps, 2)}bp</td>
                      <td className="px-2.5 py-2 text-right tabular-nums text-slate-300">{fmtUsd(row.open_interest_usd)}</td>
                      <td className="px-2.5 py-2 text-right tabular-nums text-amber-300">{fmt(row.funding_rate_bps, 3)}</td>
                      <td className="px-2.5 py-2 text-violet-300">{row.market_regime}</td>
                      <td className="px-2.5 py-2 text-slate-300">{row.mtf_alignment}</td>
                      <td className="px-2.5 py-2">
                        <span className={row.top_direction === "LONG" ? "text-emerald-400" : row.top_direction === "SHORT" ? "text-rose-400" : "text-slate-400"}>
                          {row.top_direction} ({fmt(row.top_rank_score, 1)})
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="rounded border border-slate-800 bg-[#0d131f] p-3 font-mono text-xs">
              <h2 className="font-semibold uppercase text-slate-300">Per-Contract Detail</h2>
              {selectedSym ? (
                <div className="mt-2 space-y-2 text-[11px]">
                  <div className="flex items-center justify-between">
                    <span className="text-sm font-semibold text-slate-100">{selectedSym.symbol}</span>
                    <Link
                      href={`/charts?symbol=${encodeURIComponent(selectedSym.symbol)}&provider=binance_futures_public&market=CRYPTO_FUTURES&timeframe=M15&loadPatterns=1`}
                      className="rounded border border-cyan-500/40 bg-cyan-500/15 px-2 py-0.5 text-[10px] text-cyan-200"
                    >
                      Open Chart →
                    </Link>
                  </div>
                  <div className="text-slate-400">Provider: {selectedSym.provider} ({selectedSym.contract_type}) • {selectedSym.transport}</div>
                  <div className="grid grid-cols-2 gap-1.5 rounded bg-[#090d16] p-2">
                    <div>Mark: <span className="text-slate-100">{fmt(selectedSym.mark_price, 4)}</span></div>
                    <div>Index: <span className="text-slate-100">{fmt(selectedSym.index_price, 4)}</span></div>
                    <div>Basis: <span className="text-cyan-300">{fmt(selectedSym.basis_bps, 2)} bps</span></div>
                    <div>OI 4h: <span className="text-emerald-300">{fmt(selectedSym.oi_change_4h_pct, 2)}%</span></div>
                    <div>Funding: <span className="text-amber-300">{fmt(selectedSym.funding_rate_bps, 3)} bps</span></div>
                    <div>Patterns: <span className="text-slate-100">{selectedSym.patterns_count}</span></div>
                  </div>
                  <div className="rounded bg-[#090d16] p-2 text-[10px] text-slate-400">
                    <div>Div: {String((selectedSym.derivatives ?? {}).price_oi_divergence ?? "—")}</div>
                    <div>OB Imb: {String((selectedSym.derivatives ?? {}).orderbook_imbalance ?? "—")} • Agg Imb: {String((selectedSym.derivatives ?? {}).agg_trade_imbalance ?? "—")}</div>
                    <div>Liq: {String((selectedSym.derivatives ?? {}).liquidation_pressure ?? "—")}</div>
                    <div className="mt-1 text-amber-300/80">{String((selectedSym.derivatives ?? {}).positioning_caveat ?? "")}</div>
                  </div>
                </div>
              ) : (
                <p className="mt-3 text-slate-500">Click a row to inspect live derivatives & chart link.</p>
              )}
            </div>
          </div>
        )}

        {/* TAB: SIGNALS (Phase 18.1 Sections A–F from Authoritative `cf_signals`) */}
        {tab === "signals" && (
          <div className="space-y-4 font-mono text-[11px]">
            {/* A. Best Crypto Futures Opportunity */}
            <div className="rounded border border-cyan-500/35 bg-[#0d131f] p-3.5" data-testid="cf-best-opportunity">
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-2">
                <h2 className="text-xs font-bold uppercase text-cyan-300">A. Best Crypto Futures Opportunity</h2>
                <span className="text-[10px] text-slate-400">
                  Last Update: {oppView?.diagnostics.last_update_utc ? oppView.diagnostics.last_update_utc.slice(0, 19).replace("T", " ") + " UTC" : "—"} •{" "}
                  <Link href="/opportunities" className="text-cyan-300 hover:underline">Open Best Trade Opportunity →</Link>
                </span>
              </div>
              {oppView?.best_opportunity ? (
                <CryptoFuturesOpportunityCard item={oppView.best_opportunity} />
              ) : (
                <div className="space-y-2 rounded border border-amber-500/35 bg-amber-500/10 p-3 text-amber-200">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-bold">
                      {oppView?.diagnostics.empty_state_title || "NO QUALIFIED CRYPTO FUTURES OPPORTUNITY"}
                    </span>
                    <span className="text-[10px]">{oppView?.diagnostics.empty_state_code || "LOADING"}</span>
                  </div>
                  <div className="text-[11px]">
                    {oppView?.diagnostics.empty_state_detail || "Awaiting opportunity view from backend..."}
                  </div>
                  {oppView?.diagnostics && (
                    <div className="flex flex-wrap gap-3 text-[10px] text-slate-200">
                      <span>Analyzed: <strong>{oppView.diagnostics.analyzed_count ?? 0}</strong></span>
                      <span>LONG: <strong className="text-emerald-400">{oppView.diagnostics.long_count ?? 0}</strong></span>
                      <span>SHORT: <strong className="text-rose-400">{oppView.diagnostics.short_count ?? 0}</strong></span>
                      <span>WAIT: <strong className="text-amber-300">{oppView.diagnostics.wait_count ?? 0}</strong></span>
                      <span>Rejected: <strong className="text-rose-300">{oppView.diagnostics.rejected_count ?? 0}</strong></span>
                      <span>Qualified: <strong className="text-cyan-300">{oppView.diagnostics.qualified_count ?? 0}</strong></span>
                      <span className="text-amber-300"><strong>{oppView.diagnostics.calibration_display || "WIN PROBABILITY: UNAVAILABLE"}</strong></span>
                    </div>
                  )}
                </div>
              )}
            </div>

            {/* B & C. Active LONG and Active SHORT Signals */}
            <div className="grid gap-4 lg:grid-cols-2">
              <div className="space-y-2 rounded border border-emerald-500/30 bg-[#0d131f] p-3" data-testid="cf-active-long">
                <h2 className="text-xs font-bold uppercase text-emerald-300">
                  B. Active LONG Signals ({oppView?.active_long.length ?? 0})
                </h2>
                {(!oppView || oppView.active_long.length === 0) ? (
                  <p className="py-3 text-slate-500">No active bullish Crypto Futures signals.</p>
                ) : (
                  <div className="space-y-2.5">
                    {oppView.active_long.map((item) => (
                      <CryptoFuturesOpportunityCard key={item.signal_id || item.symbol} item={item} compact />
                    ))}
                  </div>
                )}
              </div>

              <div className="space-y-2 rounded border border-rose-500/30 bg-[#0d131f] p-3" data-testid="cf-active-short">
                <h2 className="text-xs font-bold uppercase text-rose-300">
                  C. Active SHORT Signals ({oppView?.active_short.length ?? 0})
                </h2>
                {(!oppView || oppView.active_short.length === 0) ? (
                  <p className="py-3 text-slate-500">No active bearish Crypto Futures signals.</p>
                ) : (
                  <div className="space-y-2.5">
                    {oppView.active_short.map((item) => (
                      <CryptoFuturesOpportunityCard key={item.signal_id || item.symbol} item={item} compact />
                    ))}
                  </div>
                )}
              </div>
            </div>

            {/* D. Waiting for Confirmation */}
            <div className="overflow-auto rounded border border-slate-800 bg-[#0d131f] p-3" data-testid="cf-waiting">
              <h2 className="mb-2 text-xs font-bold uppercase text-amber-300">
                D. Waiting for Confirmation ({oppView?.waiting_for_confirmation.length ?? 0})
              </h2>
              <div className="max-h-64 overflow-auto">
                <table className="w-full text-left text-[10px]">
                  <thead className="sticky top-0 border-b border-slate-800 bg-[#090d16] text-slate-400">
                    <tr>
                      <th className="px-2 py-1.5">Signal ID</th>
                      <th className="px-2 py-1.5">Symbol / TF</th>
                      <th className="px-2 py-1.5">Strategy</th>
                      <th className="px-2 py-1.5">Regime / MTF</th>
                      <th className="px-2 py-1.5 text-right">Rank</th>
                      <th className="px-2 py-1.5">Note</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/60">
                    {(oppView?.waiting_for_confirmation ?? []).length === 0 && (
                      <tr><td colSpan={6} className="px-2 py-4 text-center text-slate-500">No candidates waiting for confirmation.</td></tr>
                    )}
                    {(oppView?.waiting_for_confirmation ?? []).slice(0, 60).map((w) => (
                      <tr key={w.signal_id || `${w.symbol}-${w.signal_timestamp_utc}`}>
                        <td className="px-2 py-1 text-cyan-300">{w.signal_id}</td>
                        <td className="px-2 py-1 font-semibold text-slate-100">{w.symbol} {w.timeframe}</td>
                        <td className="px-2 py-1 text-slate-300">{w.selected_strategy}</td>
                        <td className="px-2 py-1 text-slate-400">{w.regime} / {String((w.mtf_consensus ?? {}).overall_alignment ?? "—")}</td>
                        <td className="px-2 py-1 text-right tabular-nums text-cyan-200">{w.score.toFixed(1)}</td>
                        <td className="max-w-[260px] truncate px-2 py-1 text-slate-400">{w.reasons?.[0] ?? "Awaiting confirmation"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Active Opposing Signal Conflicts Panel (Phase 18.2 §10) */}
            {conflicts && (
              <div className="rounded border border-amber-500/35 bg-[#0d131f] p-3" data-testid="cf-conflicts-panel">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="text-xs font-bold uppercase text-amber-300">
                    Opposing Signal Conflicts ({conflicts.total_conflicts} • Same-TF: {conflicts.same_tf_conflicts} • Cross-TF: {conflicts.cross_tf_conflicts})
                  </h2>
                  <span className="text-[10px] text-slate-400">Policy: PRESERVE_BOTH_BLOCK_QUALIFICATION</span>
                </div>
                {conflicts.conflicts.length === 0 ? (
                  <p className="mt-1.5 text-slate-500">No unresolved opposing LONG/SHORT conflicts.</p>
                ) : (
                  <div className="mt-2 grid gap-2 md:grid-cols-2">
                    {conflicts.conflicts.map((cf) => (
                      <div key={cf.conflict_id} className="rounded border border-amber-500/25 bg-[#090d16] p-2 text-[10px]">
                        <div className="flex items-center justify-between">
                          <span className="font-bold text-slate-100">{cf.symbol}</span>
                          <span className="rounded bg-amber-500/15 px-1.5 py-0.5 text-amber-200">{cf.conflict_type}</span>
                        </div>
                        <div className="mt-1 text-emerald-300">LONG: {cf.long_signals.map((x) => `${x.signal_id} (${x.strategy_id.replace("CF_", "")})`).join(", ")}</div>
                        <div className="text-rose-300">SHORT: {cf.short_signals.map((x) => `${x.signal_id} (${x.strategy_id.replace("CF_", "")})`).join(", ")}</div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}

            {/* E. Rejected Candidates */}
            <div className="overflow-auto rounded border border-rose-500/25 bg-[#0d131f] p-3" data-testid="cf-rejected">
              <h2 className="mb-2 text-xs font-bold uppercase text-rose-300">
                E. Rejected Candidates ({oppView?.rejected_candidates.length ?? 0})
              </h2>
              <div className="max-h-72 overflow-auto">
                <table className="w-full text-left text-[10px]">
                  <thead className="sticky top-0 border-b border-slate-800 bg-[#090d16] text-slate-400">
                    <tr>
                      <th className="px-2 py-1.5">Signal ID</th>
                      <th className="px-2 py-1.5">Symbol / TF</th>
                      <th className="px-2 py-1.5">Dir</th>
                      <th className="px-2 py-1.5">Strategy</th>
                      <th className="px-2 py-1.5 text-right">Rank</th>
                      <th className="px-2 py-1.5">Rejection Reasons</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/60">
                    {(oppView?.rejected_candidates ?? []).length === 0 && (
                      <tr><td colSpan={6} className="px-2 py-4 text-center text-slate-500">No rejected directional candidates.</td></tr>
                    )}
                    {(oppView?.rejected_candidates ?? []).map((r) => (
                      <tr key={r.signal_id || `${r.symbol}-${r.direction}`}>
                        <td className="px-2 py-1 text-cyan-300">{r.signal_id}</td>
                        <td className="px-2 py-1 font-semibold text-slate-100">{r.symbol} {r.timeframe}</td>
                        <td className={r.direction === "LONG" ? "px-2 py-1 font-semibold text-emerald-400" : r.direction === "SHORT" ? "px-2 py-1 font-semibold text-rose-400" : "px-2 py-1 text-slate-400"}>{r.direction}</td>
                        <td className="px-2 py-1 text-slate-300">{r.selected_strategy}</td>
                        <td className="px-2 py-1 text-right tabular-nums text-slate-300">{r.score.toFixed(1)}</td>
                        <td className="px-2 py-1 text-rose-200">{(r.rejection_reasons ?? []).join(" | ") || "Gate rejected"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            {/* F. Signal History (Preserved Unmodified Historical Records) */}
            <div className="space-y-2 rounded border border-slate-800 bg-[#0d131f] p-3" data-testid="cf-signal-history">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-xs font-bold uppercase text-slate-200">
                  F. Signal History ({signals.length} loaded • {oppView?.diagnostics.resolved_count ?? 0} resolved / {oppView?.diagnostics.expired_count ?? 0} expired)
                </h2>
                <div className="flex gap-1.5">
                  {["ALL", "LONG", "SHORT", "WAIT"].map((d) => (
                    <button
                      key={d}
                      onClick={() => setDirFilter(d)}
                      className={`rounded border px-2 py-0.5 text-[10px] ${
                        dirFilter === d ? "border-cyan-500/50 bg-cyan-500/15 text-cyan-200" : "border-slate-800 bg-[#090d16] text-slate-400"
                      }`}
                    >
                      {d}
                    </button>
                  ))}
                </div>
              </div>
              <div className="grid gap-4 lg:grid-cols-3">
                <div className="max-h-96 overflow-auto rounded border border-slate-800 bg-[#090d16] lg:col-span-2">
                  <table className="w-full text-left text-[11px]">
                    <thead className="sticky top-0 border-b border-slate-800 bg-[#090d16] text-slate-400">
                      <tr>
                        <th className="px-2 py-2">Signal ID</th>
                        <th className="px-2 py-2">Symbol</th>
                        <th className="px-2 py-2">TF</th>
                        <th className="px-2 py-2">Dir</th>
                        <th className="px-2 py-2">Strategy</th>
                        <th className="px-2 py-2">State</th>
                        <th className="px-2 py-2 text-right">Entry / SL / TP1</th>
                        <th className="px-2 py-2 text-right">Rank</th>
                        <th className="px-2 py-2">Outcome</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/60">
                      {signals.length === 0 && (
                        <tr><td colSpan={9} className="px-3 py-6 text-center text-slate-500">No persisted signals matching filter.</td></tr>
                      )}
                      {signals.map((s) => (
                        <tr
                          key={s.signal_id}
                          onClick={() => setSelectedSig(s)}
                          className={`cursor-pointer hover:bg-slate-800/40 ${selectedSig?.signal_id === s.signal_id ? "bg-cyan-500/10" : ""}`}
                        >
                          <td className="px-2 py-2 text-[10px] text-cyan-300">{s.signal_id}</td>
                          <td className="px-2 py-2 font-semibold text-slate-100">{s.instrument}</td>
                          <td className="px-2 py-2 text-slate-400">{s.timeframe}</td>
                          <td className={`px-2 py-2 font-semibold ${s.direction === "LONG" ? "text-emerald-400" : s.direction === "SHORT" ? "text-rose-400" : "text-slate-400"}`}>{s.direction}</td>
                          <td className="px-2 py-2 text-slate-300">{s.strategy_id.replace("CF_", "")}</td>
                          <td className="px-2 py-2"><StatusBadge status={s.lifecycle_state} /></td>
                          <td className="px-2 py-2 text-right tabular-nums text-slate-200">{fmt(s.entry_ref, 3)} / {fmt(s.stop_loss, 3)} / {fmt(s.tp1, 3)}</td>
                          <td className="px-2 py-2 text-right tabular-nums text-cyan-300">{fmt(s.rank_score, 1)}</td>
                          <td className="px-2 py-2 text-slate-400">{s.outcome}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <div className="rounded border border-slate-800 bg-[#090d16] p-3 text-[11px]">
                  <h3 className="text-xs font-semibold uppercase text-slate-300">Signal Reasoning &amp; Lifecycle</h3>
                  {selectedSig ? (
                    <div className="mt-2 space-y-2 text-slate-300">
                      <div className="font-semibold text-slate-100">{selectedSig.signal_id} • {selectedSig.instrument} {selectedSig.direction}</div>
                      <div>Calibration: <span className="text-amber-300">{selectedSig.calibration_status}</span> • Validation: <span className="text-cyan-300">{selectedSig.strategy_validation_status}</span></div>
                      <div>Costs: {selectedSig.estimated_total_cost_bps} bps • Exp Net R: {selectedSig.expected_net_value_r ?? "UNAVAILABLE"}</div>
                      <div className="rounded bg-[#0d131f] p-2 text-slate-300">{selectedSig.explanation}</div>
                      {selectedSig.rejection_reasons.length > 0 && (
                        <div className="rounded border border-amber-500/30 bg-amber-500/10 p-2 text-[10px] text-amber-200">
                          {selectedSig.rejection_reasons.map((r) => <div key={r}>• {r}</div>)}
                        </div>
                      )}
                      {selectedSig.rank_breakdown && (
                        <div className="grid grid-cols-2 gap-1 rounded bg-[#0d131f] p-2 text-[10px]">
                          {Object.entries(selectedSig.rank_breakdown).map(([k, v]) => (
                            <div key={k} className="flex justify-between">
                              <span className="text-slate-400">{k}</span>
                              <span className="text-slate-200 tabular-nums">{v}</span>
                            </div>
                          ))}
                        </div>
                      )}
                      <div className="space-y-1">
                        <div className="text-[10px] uppercase text-slate-400">Transitions</div>
                        {(selectedSig.transitions ?? []).map((tr, i) => (
                          <div key={i} className="rounded bg-[#0d131f] px-2 py-1 text-[10px] text-slate-300">
                            {tr.from_state ?? "INIT"} → <span className="text-cyan-300">{tr.to_state}</span> — {tr.reason}
                          </div>
                        ))}
                      </div>
                    </div>
                  ) : (
                    <p className="mt-3 text-slate-500">Click any signal row to inspect transparent ranking &amp; lifecycle.</p>
                  )}
                </div>
              </div>
            </div>
          </div>
        )}

        {/* TAB: PERFORMANCE */}
        {tab === "performance" && p && (
          <div className="space-y-4">
            {/* A. Signal Performance Overview */}
            <div className="grid grid-cols-2 gap-2 md:grid-cols-4 lg:grid-cols-5">
              {[
                ["Total / Unresolved", `${p.total_signals} / ${p.unresolved_signals ?? 0}`, `SHADOW • L=${p.long_signals} S=${p.short_signals} W=${p.wait_signals}`],
                ["Resolved (W / L / BE)", `${p.resolved_signals ?? p.resolved_trades} (${p.wins} / ${p.losses} / ${p.breakeven ?? 0})`, `Denom: ${p.win_rate_denominator ?? p.wins + p.losses}`],
                ["Win Rate (95% CI)", p.win_rate_pct != null ? `${p.win_rate_pct}%` : "UNAVAILABLE", p.wilson_ci_95?.low_pct != null ? `CI ${p.wilson_ci_95.low_pct}%–${p.wilson_ci_95.high_pct}%` : "—"],
                ["Profit Factor", p.profit_factor != null ? String(p.profit_factor) : (p.profit_factor_status ?? "UNAVAILABLE"), `Net Exp: ${p.expectancy_net_r != null ? `${p.expectancy_net_r}R` : "—"}`],
                ["Profit / 10 • Cal", p.profitable_per_10 != null ? `${p.profitable_per_10} / 10` : "UNAVAILABLE", p.calibration?.display ?? "WIN PROBABILITY: UNAVAILABLE"],
              ].map(([l, v, sub]) => (
                <div key={l} className="rounded border border-slate-800 bg-[#0d131f] p-3">
                  <div className="font-mono text-[10px] uppercase text-slate-400">{l}</div>
                  <div className="mt-1 font-mono text-sm font-semibold text-slate-100 tabular-nums">{v}</div>
                  <div className="mt-0.5 truncate font-mono text-[10px] text-slate-500">{sub}</div>
                </div>
              ))}
            </div>
            <p className="font-mono text-[11px] text-slate-400">{p.sample_note}</p>

            {/* B. "10 Mein Se Kitne Profit?" Dedicated Cohort Table */}
            {p.ten_signal_view && (
              <div className="overflow-auto rounded border border-cyan-500/30 bg-[#0d131f] p-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="font-mono text-xs font-semibold uppercase text-cyan-200">
                    Out of 10 Resolved Signals (&ldquo;10 Mein Se Kitne Profit?&rdquo;)
                  </h2>
                  <span className="font-mono text-[10px] text-slate-400">
                    Formula: wins / resolved × 10 • WR = wins / (wins + losses) × 100
                  </span>
                </div>
                <table className="mt-2 w-full text-left font-mono text-[11px]">
                  <thead className="border-b border-slate-800 text-slate-400">
                    <tr>
                      <th className="py-1.5">Window</th>
                      <th className="text-right">Resolved</th>
                      <th className="text-right">W / L / BE</th>
                      <th className="text-right">Profit / 10</th>
                      <th className="text-right">Win Rate (95% CI)</th>
                      <th className="text-right">Profit Factor</th>
                      <th className="text-right">Net Exp R</th>
                      <th className="pl-2">Window Note</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/60">
                    {[
                      p.ten_signal_view.last_10,
                      p.ten_signal_view.last_50,
                      p.ten_signal_view.last_100,
                      p.ten_signal_view.all_time,
                      p.ten_signal_view.long_only,
                      p.ten_signal_view.short_only,
                    ].map((w) => (
                      <tr key={w.label}>
                        <td className="py-1.5 font-semibold text-slate-200">{w.label}</td>
                        <td className="text-right tabular-nums text-slate-300">{w.resolved_signals}</td>
                        <td className="text-right tabular-nums text-slate-300">{w.wins} / {w.losses} / {w.breakeven}</td>
                        <td className="text-right tabular-nums text-cyan-300">{w.profitable_per_10 ?? "—"}</td>
                        <td className="text-right tabular-nums text-slate-200">
                          {w.win_rate_pct != null ? `${w.win_rate_pct}%` : "UNAVAIL"}
                          {w.wilson_ci_95.low_pct != null ? ` (${w.wilson_ci_95.low_pct}–${w.wilson_ci_95.high_pct}%)` : ""}
                        </td>
                        <td className="text-right tabular-nums text-slate-300">{w.profit_factor ?? w.profit_factor_status}</td>
                        <td className="text-right tabular-nums text-slate-200">{w.expectancy_net_r != null ? `${w.expectancy_net_r}R` : "—"}</td>
                        <td className="pl-2 text-[10px] text-amber-300/90">{w.sample_note}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {/* C. Probability Calibration Panel */}
            {p.calibration && (
              <div className="rounded border border-slate-800 bg-[#0d131f] p-3 font-mono text-[11px]">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="text-xs font-semibold uppercase text-slate-300">
                    Statistical Win Probability Calibration ({p.calibration.model_version})
                  </h2>
                  <StatusBadge status={p.calibration.status} />
                </div>
                <div className="mt-2 grid gap-2 sm:grid-cols-4">
                  <div className="rounded bg-[#090d16] p-2">
                    <div className="text-[10px] text-slate-400">Status</div>
                    <div className="text-amber-300">{p.calibration.display}</div>
                  </div>
                  <div className="rounded bg-[#090d16] p-2">
                    <div className="text-[10px] text-slate-400">Sample / Floor</div>
                    <div className="text-slate-100">{p.calibration.sample_size} / {p.calibration.min_floor_required} (promote {p.calibration.promoted_min_required}+)</div>
                  </div>
                  <div className="rounded bg-[#090d16] p-2">
                    <div className="text-[10px] text-slate-400">Brier / Log Loss</div>
                    <div className="text-slate-100">{p.calibration.brier_score ?? "UNAVAIL"} / {p.calibration.log_loss ?? "UNAVAIL"}</div>
                  </div>
                  <div className="rounded bg-[#090d16] p-2">
                    <div className="text-[10px] text-slate-400">Observed WR (95% CI)</div>
                    <div className="text-slate-100">
                      {p.calibration.observed_win_rate_pct != null ? `${p.calibration.observed_win_rate_pct}%` : "—"}
                      {p.calibration.wilson_ci_95.low_pct != null ? ` (${p.calibration.wilson_ci_95.low_pct}–${p.calibration.wilson_ci_95.high_pct}%)` : ""}
                    </div>
                  </div>
                </div>
                <p className="mt-2 text-[10px] text-slate-400">{p.calibration.reason}</p>
                {p.calibration.reliability_diagram.length > 0 && (
                  <div className="mt-2 grid gap-1.5 sm:grid-cols-5">
                    {p.calibration.reliability_diagram.map((b) => (
                      <div key={b.bin} className="rounded bg-[#090d16] p-2 text-[10px]">
                        <div className="text-slate-400">{b.bin} (n={b.count})</div>
                        <div className="mt-1 flex items-center gap-1">
                          <span className="text-cyan-300">P:{(b.avg_predicted_prob * 100).toFixed(0)}%</span>
                          <span className="text-emerald-300">A:{(b.actual_win_freq * 100).toFixed(0)}%</span>
                        </div>
                        <div className="mt-1 h-1.5 w-full rounded bg-slate-800">
                          <div className="h-1.5 rounded bg-emerald-400" style={{ width: `${Math.min(100, Math.round(b.actual_win_freq * 100))}%` }} />
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}

            {/* D. Strategy Leaderboard (Honest Classification — Never Ranks Unvalidated Above Validated) */}
            {p.strategy_leaderboard && p.strategy_leaderboard.length > 0 && (
              <div className="overflow-auto rounded border border-slate-800 bg-[#0d131f] p-3">
                <h2 className="font-mono text-xs font-semibold uppercase text-slate-300">Strategy Leaderboard (SHADOW Live vs Historical OOS)</h2>
                <table className="mt-2 w-full text-left font-mono text-[10px]">
                  <thead className="border-b border-slate-800 text-slate-400">
                    <tr>
                      <th className="py-1.5">Strategy</th>
                      <th>Status</th>
                      <th className="text-right">Shadow W/L/BE</th>
                      <th className="text-right">Shadow WR% (CI)</th>
                      <th className="text-right">Shadow Exp R</th>
                      <th className="text-right">BT OOS n</th>
                      <th className="text-right">BT OOS Exp R</th>
                      <th className="text-right">WF Exp R</th>
                      <th className="text-right">1.5x / 2.0x</th>
                      <th className="text-right">BT MaxDD R</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/60">
                    {p.strategy_leaderboard.map((row) => (
                      <tr key={row.strategy_id}>
                        <td className="py-1.5 font-semibold text-slate-100">{row.strategy_id}</td>
                        <td><StatusBadge status={row.classification} /></td>
                        <td className="text-right tabular-nums text-slate-300">{row.wins}/{row.losses}/{row.breakeven}</td>
                        <td className="text-right tabular-nums text-slate-200">
                          {row.win_rate_pct != null ? `${row.win_rate_pct}%` : "—"}
                          {row.wilson_ci_95.low_pct != null ? ` (${row.wilson_ci_95.low_pct}–${row.wilson_ci_95.high_pct})` : ""}
                        </td>
                        <td className="text-right tabular-nums text-slate-200">{row.expectancy_net_r ?? "—"}</td>
                        <td className="text-right tabular-nums text-slate-400">{row.backtest_oos_trades_total}</td>
                        <td className="text-right tabular-nums text-slate-200">{row.backtest_avg_oos_expectancy_r ?? "—"}</td>
                        <td className="text-right tabular-nums text-slate-300">{row.backtest_avg_wf_expectancy_r ?? "—"}</td>
                        <td className="text-right tabular-nums text-slate-400">{row.backtest_avg_stress_15x_r ?? "—"} / {row.backtest_avg_stress_20x_r ?? "—"}</td>
                        <td className="text-right tabular-nums text-slate-400">{row.backtest_max_dd_r ?? "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {/* E. Breakdown Tables */}
            <div className="grid gap-4 lg:grid-cols-2">
              {([
                ["By Strategy", p.by_strategy],
                ["By Symbol", p.by_symbol],
                ["By Timeframe", p.by_timeframe],
                ["By Market Regime", p.by_regime],
              ] as Array<[string, Record<string, PerfGroup>]>).map(([title, grp]) => (
                <div key={title} className="overflow-auto rounded border border-slate-800 bg-[#0d131f] p-3">
                  <h2 className="font-mono text-xs font-semibold uppercase text-slate-300">{title}</h2>
                  <table className="mt-2 w-full text-left font-mono text-[11px]">
                    <thead className="border-b border-slate-800 text-slate-400">
                      <tr><th className="py-1">Key</th><th className="text-right">Tot</th><th className="text-right">L/S/W</th><th className="text-right">W/L</th><th className="text-right">WR%</th><th className="text-right">Exp R</th></tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/60">
                      {Object.entries(grp).map(([k, v]) => (
                        <tr key={k}>
                          <td className="py-1 text-slate-200">{k}</td>
                          <td className="text-right tabular-nums text-slate-300">{v.total}</td>
                          <td className="text-right tabular-nums text-slate-400">{v.long}/{v.short}/{v.wait}</td>
                          <td className="text-right tabular-nums text-slate-300">{v.wins}/{v.losses}</td>
                          <td className="text-right tabular-nums text-slate-300">{v.win_rate_pct ?? "—"}</td>
                          <td className="text-right tabular-nums text-slate-300">{v.expectancy_net_r ?? "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ))}
            </div>

            {/* F. Signal Outcome History (Actionable) */}
            <div className="overflow-auto rounded border border-slate-800 bg-[#0d131f] p-3">
              <h2 className="font-mono text-xs font-semibold uppercase text-slate-300">Actionable Signal Outcome History (SHADOW)</h2>
              <table className="mt-2 w-full text-left font-mono text-[10px]">
                <thead className="border-b border-slate-800 text-slate-400">
                  <tr>
                    <th className="py-1">Symbol / TF</th>
                    <th>Dir / Strategy</th>
                    <th className="text-right">Entry / SL / TP1 / TP2</th>
                    <th>Outcome</th>
                    <th className="text-right">Gross R</th>
                    <th className="text-right">Cost bps</th>
                    <th className="text-right">Net R</th>
                    <th className="text-right">Hold (m)</th>
                    <th className="pl-2">Resolved UTC</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60">
                  {signals.filter((s) => s.direction === "LONG" || s.direction === "SHORT").map((s) => (
                    <tr key={s.signal_id}>
                      <td className="py-1 font-semibold text-slate-100">{s.instrument} {s.timeframe}</td>
                      <td className="text-slate-300">{s.direction} • {s.strategy_id.replace("CF_", "")}</td>
                      <td className="text-right tabular-nums text-slate-300">{fmt(s.entry_ref, 4)} / {fmt(s.stop_loss, 4)} / {fmt(s.tp1, 4)} / {fmt(s.tp2, 4)}</td>
                      <td className={s.outcome.startsWith("WIN") ? "text-emerald-400" : s.outcome === "LOSS_SL" ? "text-rose-400" : "text-slate-400"}>{s.outcome}</td>
                      <td className="text-right tabular-nums text-slate-300">{s.realized_r ?? "—"}</td>
                      <td className="text-right tabular-nums text-slate-400">{s.estimated_total_cost_bps}</td>
                      <td className="text-right tabular-nums text-slate-100">{s.realized_net_r ?? "—"}</td>
                      <td className="text-right tabular-nums text-slate-400">{s.holding_minutes ?? "—"}</td>
                      <td className="pl-2 text-slate-500">{s.closed_at_utc ? s.closed_at_utc.slice(0, 19).replace("T", " ") : "UNRESOLVED"}</td>
                    </tr>
                  ))}
                  {signals.filter((s) => s.direction === "LONG" || s.direction === "SHORT").length === 0 && (
                    <tr><td colSpan={9} className="py-4 text-center text-slate-500">No actionable LONG/SHORT signals persisted yet.</td></tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {/* TAB: BACKTEST & READINESS GATES */}
        {tab === "backtest" && (
          <div className="space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="font-mono text-xs font-semibold uppercase text-slate-300">
                Purged Walk-Forward Validation ({validations.length} runs)
              </h2>
              <button
                onClick={() => void runBacktest()}
                disabled={btBusy}
                className="rounded border border-cyan-500/40 bg-cyan-500/15 px-3 py-1 font-mono text-xs text-cyan-200 hover:bg-cyan-500/25 disabled:opacity-50"
              >
                {btBusy ? "Running Walk-Forward..." : "Run H1 Validation (BTC/ETH/SOL)"}
              </button>
            </div>
            <div className="overflow-auto rounded border border-slate-800 bg-[#0d131f]">
              <table className="w-full text-left font-mono text-[11px]">
                <thead className="border-b border-slate-800 bg-[#090d16] text-slate-400">
                  <tr>
                    <th className="px-2.5 py-2">Strategy</th>
                    <th className="px-2.5 py-2">Symbol</th>
                    <th className="px-2.5 py-2">TF</th>
                    <th className="px-2.5 py-2">Status</th>
                    <th className="px-2.5 py-2 text-right">OOS Trades</th>
                    <th className="px-2.5 py-2 text-right">OOS WR%</th>
                    <th className="px-2.5 py-2 text-right">OOS PF</th>
                    <th className="px-2.5 py-2 text-right">OOS Exp R</th>
                    <th className="px-2.5 py-2">Reason</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60">
                  {validations.map((v, idx) => (
                    <tr key={`${v.strategy_id}-${v.symbol}-${v.timeframe}-${idx}`}>
                      <td className="px-2.5 py-1.5 text-slate-100">{v.strategy_id}</td>
                      <td className="px-2.5 py-1.5 text-slate-300">{v.symbol}</td>
                      <td className="px-2.5 py-1.5 text-slate-400">{v.timeframe}</td>
                      <td className="px-2.5 py-1.5"><StatusBadge status={v.status} /></td>
                      <td className="px-2.5 py-1.5 text-right tabular-nums">{v.oos_trades}</td>
                      <td className="px-2.5 py-1.5 text-right tabular-nums">{fmt(v.oos_win_rate_pct, 1)}</td>
                      <td className="px-2.5 py-1.5 text-right tabular-nums">{fmt(v.oos_profit_factor, 2)}</td>
                      <td className="px-2.5 py-1.5 text-right tabular-nums">{fmt(v.oos_expectancy_r, 3)}</td>
                      <td className="px-2.5 py-1.5 text-[10px] text-slate-400">{v.reason ?? "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {gates && (
              <div className="rounded border border-slate-800 bg-[#0d131f] p-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="font-mono text-xs font-semibold uppercase text-slate-300">
                    15 Real-Account Readiness Gates — LIVE: {gates.verdict} • DEMO: {gates.demo_verdict ?? "NOT_READY_FOR_DEMO"}
                  </h2>
                  <span className="font-mono text-[11px] text-slate-400">
                    PASS {gates.pass_count} • PARTIAL {gates.partial_count} • FAIL {gates.fail_count} • NOT TESTED {gates.not_tested_count}
                  </span>
                </div>
                {gates.demo_blockers && gates.demo_blockers.length > 0 && (
                  <div className="mt-1.5 font-mono text-[10px] text-amber-300">
                    Demo blockers: {gates.demo_blockers.join(" • ")}
                  </div>
                )}
                <div className="mt-2 grid gap-1.5 md:grid-cols-2 lg:grid-cols-3 font-mono text-[11px]">
                  {gates.gates.map((g) => (
                    <div key={g.id} className="rounded border border-slate-800 bg-[#090d16] p-2">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-slate-200">{g.id}. {g.gate}</span>
                        <StatusBadge status={g.status} />
                      </div>
                      <div className="mt-1 text-[10px] text-slate-400">{g.evidence}</div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Research Jobs Status (Phase 18.2 §14) */}
            {researchJobs.length > 0 && (
              <div className="rounded border border-cyan-500/30 bg-[#0d131f] p-3 font-mono text-[11px]" data-testid="cf-research-jobs">
                <h2 className="text-xs font-semibold uppercase text-cyan-300">Background Validation Research Jobs ({researchJobs.length})</h2>
                <div className="mt-2 space-y-1.5">
                  {researchJobs.slice(0, 6).map((j) => (
                    <div key={j.job_id} className="flex flex-wrap items-center justify-between gap-2 rounded bg-[#090d16] px-2.5 py-1.5 text-[10px]">
                      <span className="text-cyan-200">{j.job_id} • {j.job_type}</span>
                      <span className="text-slate-300">{j.completed_configs}/{j.total_configs} configs {j.current_symbol ? `(${j.current_symbol} ${j.current_strategy ?? ""})` : ""}</span>
                      <span className="text-slate-400">{(j.elapsed_ms / 1000).toFixed(1)}s</span>
                      <StatusBadge status={j.status} />
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Phase 19.3 Acceptance: Stage A Breadth, Binance DEMO Lock & 3-Fold WF Holdout Governance */}
            <div className="grid gap-3 md:grid-cols-3 font-mono text-[10px]" data-testid="cf-phase19-3-panel">
              <div className="rounded border border-emerald-500/30 bg-[#0d131f] p-3">
                <div className="text-[11px] font-bold uppercase text-emerald-300">Stage A Universe Breadth</div>
                <div className="mt-1.5 text-slate-200">
                  State: <span className="font-semibold text-emerald-200">{universeScreen?.breadth?.market_state ?? "UNAVAILABLE"}</span>
                </div>
                <div className="mt-0.5 text-slate-400">
                  Screened: {universeScreen?.count ?? 0}/{universeScreen?.eligible_universe ?? 0} ({universeScreen?.screen_coverage_pct ?? 0}%)
                </div>
                <div className="mt-0.5 text-slate-400">
                  Adv / Dec: {universeScreen?.breadth?.advancers ?? 0} / {universeScreen?.breadth?.decliners ?? 0} ({universeScreen?.breadth?.advancers_pct ?? 0}%) • Med 24h: {universeScreen?.breadth?.median_change_24h_pct ?? 0}%
                </div>
              </div>
              <div className="rounded border border-amber-500/30 bg-[#0d131f] p-3">
                <div className="text-[11px] font-bold uppercase text-amber-300">Binance Futures DEMO &amp; Safety Lock</div>
                <div className="mt-1.5 flex items-center gap-2">
                  <StatusBadge status={demoStatus?.capability ?? "DATA_ONLY"} />
                  <span className="text-slate-300">Env: {demoStatus?.environment ?? "DISABLED"}</span>
                </div>
                <div className="mt-1 text-slate-400">
                  Vault: {demoStatus?.credential_source ?? "NONE"} • Real Auth: {String(demoStatus?.real_trading_authorized ?? false)}
                </div>
                <div className="mt-0.5 text-amber-200/90">
                  {demoStatus?.credential_source === "NONE" ? "BLOCKED_MISSING_DEMO_CREDENTIALS" : "Configured (verify before execution)"}
                </div>
              </div>
              <div className="rounded border border-sky-500/30 bg-[#0d131f] p-3">
                <div className="text-[11px] font-bold uppercase text-sky-300">3-Fold WF &amp; Holdout Governance</div>
                <div className="mt-1.5 text-slate-200">
                  HOLDOUT_FAILED Blocked: <span className="font-bold text-rose-300">{research192?.holdout_failed_count ?? 0}</span> • Auto-Promo: {String(research192?.auto_promotion_applied ?? false)}
                </div>
                <div className="mt-0.5 text-slate-400">
                  70–80% WR Target: <span className="text-amber-300">{research192?.win_rate_target_70_80_status ?? "TARGET_NOT_ACHIEVED"}</span>
                </div>
                <div className="mt-0.5 text-slate-400">
                  Last-10 (P19.2 snap): {research192?.loss_analysis?.rolling_windows?.last_10?.wins ?? 0}W/{research192?.loss_analysis?.rolling_windows?.last_10?.losses ?? 0}L ({research192?.loss_analysis?.rolling_windows?.last_10?.win_rate_pct ?? "—"}%) • Run: {research192?.run_id ?? "—"}
                </div>
              </div>
            </div>

            {/* Phase 20.2 Adaptive ML, Calibration & Drift Summary */}
            {ml202?.available && (
              <div className="rounded border border-fuchsia-500/30 bg-[#0d131f] p-3 font-mono text-[10px]" data-testid="cf-phase20-2-ml">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-[11px] font-bold uppercase text-fuchsia-300">Phase 20.2 Adaptive ML &amp; Calibration ({ml202.run_id})</span>
                  <span className="text-slate-400">Samples: {ml202.total_historical_samples} • Auto-Promo: {String(ml202.auto_promotion_applied ?? false)}</span>
                </div>
                <div className="mt-1.5 grid gap-2 md:grid-cols-4 text-slate-300">
                  <div>Best ML Challenger: <span className="text-cyan-300">{ml202.best_ml_challenger ?? "—"}</span></div>
                  <div>Forward Clusters: <span className="text-slate-100">{ml202.forward_evaluation?.independent_event_clusters ?? 0}/{ml202.forward_evaluation?.resolved_total ?? 0}</span></div>
                  <div>Calib Status: <span className="text-amber-300">{ml202.forward_evaluation?.calibration?.status ?? "WIN_PROBABILITY_UNAVAILABLE"}</span></div>
                  <div>ADWIN Drift: <span className="text-emerald-300">{String(ml202.forward_evaluation?.adwin_drift?.drift_detected ?? false)}</span> ({ml202.forward_evaluation?.adwin_drift?.drift_points ?? 0} pts)</div>
                </div>
              </div>
            )}

            {research192?.improved_validated_challengers && research192.improved_validated_challengers.length > 0 && (
              <div className="overflow-auto rounded border border-emerald-500/30 bg-[#0d131f] p-3 font-mono text-[10px]">
                <h3 className="text-xs font-semibold uppercase text-emerald-300">Validated 3-Fold WF Challengers (Phase 19.2/19.3, No Auto-Promotion)</h3>
                <table className="mt-2 w-full text-left">
                  <thead className="border-b border-slate-800 text-slate-400">
                    <tr>
                      <th className="py-1">Candidate</th>
                      <th>Symbol / TF</th>
                      <th>Filter</th>
                      <th className="text-right">WF n</th>
                      <th className="text-right">WF WR%</th>
                      <th className="text-right">WF Exp R</th>
                      <th className="text-right">Holdout R</th>
                      <th className="pl-2">Tier</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/60">
                    {research192.improved_validated_challengers.map((c) => (
                      <tr key={`${c.candidate}-${c.filter}`}>
                        <td className="py-1 text-slate-100">{c.candidate} • {c.strategy_id.replace("CF_", "")}</td>
                        <td className="text-slate-300">{c.symbol} {c.timeframe}</td>
                        <td className="text-cyan-300">{c.filter}</td>
                        <td className="text-right tabular-nums">{c.wf_trades}</td>
                        <td className="text-right tabular-nums">{c.wf_wr_pct}%</td>
                        <td className="text-right tabular-nums text-emerald-300">{c.wf_exp_r}R</td>
                        <td className="text-right tabular-nums text-emerald-200">{c.holdout_exp_r ?? "—"}R</td>
                        <td className="pl-2"><StatusBadge status={c.readiness_tier} /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {/* E. Clean-Room Fincept Research Integration */}
            {fincept && (
              <div className="rounded border border-violet-500/30 bg-[#0d131f] p-3 font-mono text-[11px]">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="text-xs font-semibold uppercase text-violet-200">
                    Fincept-Adapted Quant Research ({fincept.available_count}/{fincept.modules_count} available)
                  </h2>
                  <span className="text-[10px] text-slate-400">
                    {fincept.legal_mode} • {fincept.validation_status}
                  </span>
                </div>
                <div className="mt-2 grid gap-2 md:grid-cols-2 lg:grid-cols-4">
                  {Object.entries(fincept.modules).map(([key, m]) => (
                    <div key={key} className="rounded border border-slate-800 bg-[#090d16] p-2 text-[10px]">
                      <div className="flex items-center justify-between gap-1">
                        <span className="font-semibold text-slate-100">{m.module}</span>
                        <StatusBadge status={m.availability_status} />
                      </div>
                      <div className="mt-0.5 text-slate-500">{m.provider} • {m.data_provenance}</div>
                      <div className="mt-1 text-slate-300">
                        {Object.entries(m.output || {})
                          .filter(([, v]) => typeof v !== "object" || v === null)
                          .slice(0, 4)
                          .map(([k, v]) => `${k}=${String(v)}`)
                          .join(" • ") || (m.error_reason ?? "—")}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
        {/* TAB: FINCEPT QUANT RESEARCH (Phase 18.2 §29) */}
        {tab === "fincept" && (
          <div className="space-y-4 font-mono text-[11px]" data-testid="cf-fincept-tab">
            {fincept ? (
              <div className="rounded border border-violet-500/35 bg-[#0d131f] p-3.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="text-xs font-bold uppercase text-violet-200">
                    Fincept Quant Research — Clean-Room Adapter ({fincept.available_count}/{fincept.modules_count} available)
                  </h2>
                  <span className="text-[10px] text-slate-400">
                    {fincept.adapter_version} • {fincept.legal_mode} • {fincept.validation_status}
                  </span>
                </div>
                <div className="mt-3 grid gap-2.5 md:grid-cols-2 lg:grid-cols-3">
                  {Object.entries(fincept.modules).map(([key, m]) => (
                    <div key={key} className="rounded border border-slate-800 bg-[#090d16] p-2.5 text-[10px]">
                      <div className="flex items-center justify-between gap-1">
                        <span className="font-bold text-slate-100">{key}</span>
                        <StatusBadge status={m.availability_status} />
                      </div>
                      <div className="mt-0.5 text-cyan-300">{m.module} • Asset: {m.symbol}</div>
                      <div className="mt-0.5 text-slate-500">{m.provider} • {m.data_provenance}</div>
                      <div className="mt-0.5 text-slate-400">TS: {m.data_timestamp ?? "UNAVAILABLE"} • {m.validation_status}</div>
                      <div className="mt-1.5 rounded bg-[#0d131f] p-1.5 text-slate-300">
                        {Object.entries(m.output || {})
                          .filter(([, v]) => typeof v !== "object" || v === null)
                          .slice(0, 6)
                          .map(([k, v]) => `${k}=${String(v)}`)
                          .join(" • ") || (m.error_reason ?? "—")}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            ) : (
              <div className="rounded border border-slate-800 bg-[#0d131f] p-4 text-slate-400">Loading Fincept Quant Research modules...</div>
            )}

            <div className="overflow-auto rounded border border-slate-800 bg-[#0d131f] p-3">
              <h2 className="text-xs font-bold uppercase text-cyan-300">Causal Feature Ablation Results (MODEL A–F, {ablations.length} runs)</h2>
              <p className="mt-0.5 text-[10px] text-slate-400">
                Unarchived point-in-time CFTC/VIX/FNG snapshots are NOT backfilled onto past bars to prevent publication-time leakage.
              </p>
              <table className="mt-2 w-full text-left text-[10px]">
                <thead className="border-b border-slate-800 text-slate-400">
                  <tr>
                    <th className="py-1.5">Strategy / Symbol / TF</th>
                    <th>Model</th>
                    <th className="text-right">OOS n</th>
                    <th className="text-right">OOS WR%</th>
                    <th className="text-right">OOS Exp R</th>
                    <th className="text-right">1.5x Stress R</th>
                    <th className="pl-2">Classification</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60">
                  {ablations.length === 0 && (
                    <tr><td colSpan={7} className="py-4 text-center text-slate-500">No feature ablation experiments recorded yet.</td></tr>
                  )}
                  {ablations.map((a) => (
                    <tr key={a.ablation_id}>
                      <td className="py-1.5 text-slate-100">{a.strategy_id.replace("CF_", "")} • {a.symbol} {a.timeframe}</td>
                      <td className="text-cyan-300">{a.model_label}</td>
                      <td className="text-right tabular-nums text-slate-300">{a.oos_trades}</td>
                      <td className="text-right tabular-nums text-slate-200">{a.oos_win_rate_pct ?? "—"}</td>
                      <td className="text-right tabular-nums text-slate-200">{a.oos_expectancy_r ?? "—"}</td>
                      <td className="text-right tabular-nums text-slate-300">{a.stress_15x_exp_r ?? "—"}</td>
                      <td className="pl-2"><StatusBadge status={a.classification} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
    </TerminalShell>
  );
}
