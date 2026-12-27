"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { LineChart, Play, Power, Radar, RefreshCw, ShieldCheck, Square, Target } from "lucide-react";
import {
  CryptoFuturesOpportunityCard,
  type UnifiedOpportunityCardData,
} from "@/components/CryptoFuturesOpportunityCard";
import { FuturisticAIRobot } from "@/components/FuturisticAIRobot";
import { ReadyOpportunitySearchBar } from "@/components/ReadyOpportunitySearchBar";
import { MultiExchangeStageBPanel } from "@/components/MultiExchangeStageBPanel";
import { GlobalMarketSelector } from "@/components/GlobalMarketSelector";
import {
  CategoryBadge,
  RiskValue,
  SemanticValue,
  SpreadValue,
  TradeDirectionBadge,
} from "@/components/SemanticValue";
import { TerminalShell } from "@/components/TerminalShell";
import { getApiBaseUrl } from "@/lib/api";
import { deriveRobotState } from "@/lib/robotState";
import { useSystemStatus } from "@/lib/useSystemStatus";

interface TimeframeDetail {
  timeframe: string;
  available: boolean;
  direction: string;
  ema_aligned: boolean;
  rsi?: number | null;
  atr?: number | null;
}

interface OpportunityCandidate extends UnifiedOpportunityCardData {
  timeframe_details?: TimeframeDetail[];
  strategy_contributions?: Array<{
    name: string;
    type?: string;
    category?: string;
    direction?: string;
    result?: string;
    score?: number;
    data_status?: string;
  }>;
  analyzer_contributions?: Array<{
    name: string;
    type?: string;
    direction?: string;
    result?: string;
    score?: number;
    data_status?: string;
  }>;
  quant_intelligence?: {
    availability_status?: string;
    regime?: string;
    regime_confidence?: number;
    regime_compatible?: boolean;
    regime_note?: string;
    talib_parity_status?: string;
    meta_decision?: string;
    raw_probability?: number | null;
    calibrated_probability?: number | null;
    calibration_status?: string;
    calibration_ece?: number | null;
    expected_net_value_r?: number | null;
    model_version?: string;
    meta_reason?: string;
  };
  chart_intelligence_snapshot?: {
    indicators_evaluated?: number;
    indicators_valid?: number;
    candlestick_patterns_count?: number;
    chart_formations_count?: number;
    skills_evaluated?: number;
    smc_active_obs?: number;
    smc_active_fvgs?: number;
    smc_invalidated_excluded?: number;
  };
  hunter_status?: string;
  hunter_evaluation?: {
    passed?: boolean;
    decision?: string;
    gate_failures?: string[];
  };
  position_size_lots?: number | null;
  risk_amount_currency?: number | null;
  reward_amount_currency?: number | null;
  reward_tp1?: number | null;
  reward_tp2?: number | null;
  reward_tp3?: number | null;
  estimated_margin?: number | null;
  free_margin?: number | null;
  total_exposure?: number | null;
  account_currency: string;
  market_session?: string;
  market_status?: string;
  news_macro_impact?: string;
  signal_freshness_sec: number;
  entry_quality: string;
  reasons: string[];
  conflicts: string[];
  invalidation_price?: number | null;
  invalidation_reason: string;
  data_source: string;
  signal_timestamp_utc: string;
  rejected?: boolean;
  rejection_reasons: string[];
}

type MarketSelectorMode = "CRYPTO_FUTURES" | "FOREX_MT5" | "ALL";

interface MarketDiagnostics {
  empty_state_code?: string;
  empty_state_title?: string;
  empty_state_detail?: string;
  scanner_running?: boolean;
  scan_in_progress?: boolean;
  provider_status?: string;
  ws_state?: string;
  eligible_contracts?: number;
  analyzed_count?: number;
  stale_count?: number;
  long_count?: number;
  short_count?: number;
  wait_count?: number;
  active_count?: number;
  shadow_count?: number;
  rejected_count?: number;
  expired_count?: number;
  resolved_count?: number;
  qualified_count?: number;
  research_count?: number;
  top_rejection_reasons?: Array<{ reason: string; count: number }>;
  last_scan_id?: string | null;
  last_scan_utc?: string | null;
  last_update_utc?: string | null;
  calibration_status?: string;
  calibration_display?: string;
  calibration_reason?: string;
  calibration_sample_size?: number;
  calibration_min_floor?: number;
}

interface GlobalScanResult {
  scan_id: string;
  market_filter?: string;
  timestamp_utc: string;
  completed_at_utc?: string | null;
  total_discovered: number;
  total_scanned: number;
  eligible_count: number;
  qualified_count?: number;
  rejected_count: number;
  expired_signals_count?: number;
  resolved_signals_count?: number;
  best_opportunity: OpportunityCandidate | null;
  second_best: OpportunityCandidate | null;
  third_best: OpportunityCandidate | null;
  no_trade_reason?: string | null;
  ranked_opportunities: OpportunityCandidate[];
  qualified_opportunities?: OpportunityCandidate[];
  active_long?: OpportunityCandidate[];
  active_short?: OpportunityCandidate[];
  shadow_signals?: OpportunityCandidate[];
  research_candidates?: OpportunityCandidate[];
  rejected_candidates: OpportunityCandidate[];
  diagnostics?: MarketDiagnostics;
  market_diagnostics?: MarketDiagnostics | Record<string, MarketDiagnostics>;
  provider_label?: string;
  exchange?: string;
  contract_type?: string;
  source_mode?: string;
  adapter_capability?: string;
}

interface ScanHistorySummary {
  scan_id: string;
  timestamp_utc: string;
  total_discovered: number;
  total_scanned: number;
  eligible_count: number;
  rejected_count: number;
  best_symbol?: string | null;
  best_signal: string;
  best_score?: number | null;
}

interface PerformanceReport {
  total_signals: number;
  open_signals: number;
  wins: number;
  losses: number;
  expired: number;
}

interface AutoTraderStatus {
  config: {
    mode: "MANUAL" | "SIGNAL_APPROVAL" | "AUTONOMOUS_DEMO";
    auto_enabled: boolean;
    timeframe: string;
    min_score: number;
    min_rr: number;
    cooldown_minutes: number;
    scan_interval_sec: number;
  };
  auto_loop_running: boolean;
}

export default function OpportunitiesPage() {
  const { data: statusData, error: backendError } = useSystemStatus();
  const baseUrl = getApiBaseUrl();

  const [marketMode, setMarketMode] = useState<MarketSelectorMode>("CRYPTO_FUTURES");
  const [marketLoading, setMarketLoading] = useState(true);
  const [marketError, setMarketError] = useState<string | null>(null);
  const [lastUpdatedUtc, setLastUpdatedUtc] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const [scan, setScan] = useState<GlobalScanResult | null>(null);
  const [history, setHistory] = useState<ScanHistorySummary[]>([]);
  const [unifiedSignals, setUnifiedSignals] = useState<Array<{
    signal_id: string;
    instrument: string;
    market: string;
    provider: string;
    timeframe: string;
    strategy: string;
    direction: string;
    lifecycle_state: string;
    final_decision: string;
    detected_patterns: string[];
    mtf_agreement: string;
    calibration_status: string;
    entry_ref?: number | null;
    sl_ref?: number | null;
    tp_ref?: number | null;
    risk_reward?: number | null;
    expiration_utc: string;
    rejection_reasons: string[];
    execution_eligible: boolean;
  }>>([]);
  const [generatingUnified, setGeneratingUnified] = useState(false);

  const loadUnifiedSignals = useCallback(async (activeMarket: MarketSelectorMode) => {
    try {
      const mParam = activeMarket === "ALL" ? "ALL" : activeMarket;
      const r = await fetch(
        `${baseUrl}/api/v1/opportunities/unified-signals?market=${encodeURIComponent(mParam)}&limit=40`,
        { cache: "no-store" }
      );
      if (r.ok) {
        const d = await r.json();
        setUnifiedSignals(d.signals ?? []);
      } else {
        setUnifiedSignals([]);
      }
    } catch {
      setUnifiedSignals([]);
    }
  }, [baseUrl]);

  useEffect(() => {
    setUnifiedSignals([]);
    void loadUnifiedSignals(marketMode);
  }, [loadUnifiedSignals, marketMode]);

  const handleGenerateUnified = async () => {
    setGeneratingUnified(true);
    try {
      await fetch(`${baseUrl}/api/v1/opportunities/unified-signals/generate?run_pattern_scan=true`, { method: "POST" });
      await loadUnifiedSignals(marketMode);
    } finally {
      setGeneratingUnified(false);
    }
  };
  const [perf, setPerf] = useState<PerformanceReport | null>(null);
  const [autoStatus, setAutoStatus] = useState<AutoTraderStatus | null>(null);
  const [hunter, setHunter] = useState<{
    state: string;
    status_banner: string;
    heartbeat_utc?: string | null;
    last_scan_utc?: string | null;
    next_scan_utc?: string | null;
    config: {
      hunter_enabled: boolean;
      min_calibrated_win_probability: number;
      probability_mode: string;
      min_validation_sample: number;
      scan_interval_sec: number;
      auto_execute_demo: boolean;
      execution_mode: string;
      live_execution_enabled: boolean;
    };
    main_auto_active?: boolean;
    effective_auto_execute?: boolean;
    execution_blockers?: string[];
    reconciliation?: {
      scan_id?: string;
      scanned?: number;
      submitted_to_hunter?: number;
      analyzed?: number;
      qualified?: number;
      rejected?: number;
      abstained?: number;
      failed?: number;
      duplicate?: number;
    };
    qualified_candidate?: Record<string, unknown> | null;
    gate_evaluations?: Array<{
      symbol: string;
      direction: string;
      strategy_id: string;
      passed: boolean;
      decision: string;
      calibrated_probability?: number | null;
      calibration_status: string;
      expected_net_value_r?: number | null;
      gate_failures: string[];
    }>;
    probability_bands?: Array<{
      band: string;
      observations: number;
      wins: number;
      losses: number;
      empirical_win_rate_pct?: number | null;
      ci_95: [number, number];
      net_expectancy_r: number;
      status: string;
    }>;
  } | null>(null);
  const [hunterMinProbPct, setHunterMinProbPct] = useState(80);
  const [hunterMinSample, setHunterMinSample] = useState(30);
  const [hunterIntervalSec, setHunterIntervalSec] = useState(60);
  const [confirmBelow80Open, setConfirmBelow80Open] = useState(false);
  const [hunterSaveMsg, setHunterSaveMsg] = useState<string | null>(null);

  const [timeframe, setTimeframe] = useState("M15");
  const [scanning, setScanning] = useState(false);
  const [orderMsg, setOrderMsg] = useState<string | null>(null);
  const [selectedDetail, setSelectedDetail] = useState<OpportunityCandidate | null>(null);

  const [searchSym, setSearchSym] = useState("");
  const [filterCat, setFilterCat] = useState("");
  const [filterDir, setFilterDir] = useState("");
  const [sortBy, setSortBy] = useState<"score" | "rr" | "spread">("score");

  const loadMarketOpportunities = useCallback(async (targetMarket: MarketSelectorMode, showSpinner = false) => {
    abortRef.current?.abort();
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    if (showSpinner) {
      setMarketLoading(true);
      setMarketError(null);
    }
    try {
      const res = await fetch(
        `${baseUrl}/api/v1/opportunities/latest?market=${encodeURIComponent(targetMarket)}`,
        { cache: "no-store", signal: ctrl.signal }
      );
      if (!res.ok) {
        throw new Error(`HTTP ${res.status} loading ${targetMarket} opportunities`);
      }
      const data = (await res.json()) as GlobalScanResult;
      if (ctrl.signal.aborted) return;
      // Strict guard: never display stale records from a different market filter
      if (data.market_filter && data.market_filter !== targetMarket) {
        setScan(null);
      } else {
        setScan(data);
      }
      setLastUpdatedUtc(new Date().toISOString());
      setMarketError(null);
    } catch (e) {
      if (ctrl.signal.aborted) return;
      setScan(null);
      setMarketError(e instanceof Error ? e.message : "Failed to load market opportunities");
    } finally {
      if (!ctrl.signal.aborted) setMarketLoading(false);
    }
  }, [baseUrl]);

  const loadLatest = useCallback(async (targetMarket: MarketSelectorMode = marketMode) => {
    try {
      const [, pRes, hRes, aRes, huRes] = await Promise.allSettled([
        loadMarketOpportunities(targetMarket, false),
        fetch(`${baseUrl}/api/v1/opportunities/performance`, { cache: "no-store" }),
        fetch(`${baseUrl}/api/v1/opportunities/history`, { cache: "no-store" }),
        fetch(`${baseUrl}/api/v1/auto-trader/status`, { cache: "no-store" }),
        fetch(`${baseUrl}/api/v1/opportunities/hunter/status`, { cache: "no-store" }),
      ]);
      if (pRes.status === "fulfilled" && pRes.value.ok) setPerf(await pRes.value.json());
      if (hRes.status === "fulfilled" && hRes.value.ok) {
        const hd = await hRes.value.json();
        setHistory(hd.scans ?? []);
      }
      if (aRes.status === "fulfilled" && aRes.value.ok) setAutoStatus(await aRes.value.json());
      if (huRes.status === "fulfilled" && huRes.value.ok) {
        const hd = await huRes.value.json();
        setHunter(hd);
        if (hd.config) {
          setHunterMinProbPct(Math.round((hd.config.min_calibrated_win_probability ?? 0.8) * 100));
          setHunterMinSample(hd.config.min_validation_sample ?? 30);
          setHunterIntervalSec(hd.config.scan_interval_sec ?? 60);
        }
      }
    } catch {
      // handled by status banner
    }
  }, [baseUrl, loadMarketOpportunities, marketMode]);

  const handleMarketSwitch = useCallback((next: MarketSelectorMode) => {
    if (next === marketMode) return;
    // §12: Clear immediately so previous market rows never flash on screen during switch
    abortRef.current?.abort();
    setScan(null);
    setSelectedDetail(null);
    setOrderMsg(null);
    setMarketError(null);
    setMarketLoading(true);
    setMarketMode(next);
  }, [marketMode]);

  useEffect(() => {
    void loadMarketOpportunities(marketMode, true);
    void loadLatest(marketMode);
    const timer = setInterval(() => {
      void loadMarketOpportunities(marketMode, false);
      void fetch(`${baseUrl}/api/v1/opportunities/hunter/status`, { cache: "no-store" })
        .then((r) => (r.ok ? r.json() : null))
        .then((hd) => {
          if (hd) setHunter(hd);
        })
        .catch(() => {});
    }, 10000);
    return () => {
      clearInterval(timer);
      abortRef.current?.abort();
    };
  }, [loadLatest, loadMarketOpportunities, baseUrl, marketMode]);

  async function handleScanAll() {
    setScanning(true);
    setOrderMsg(null);
    setMarketError(null);
    try {
      if (marketMode === "CRYPTO_FUTURES") {
        const r = await fetch(`${baseUrl}/api/v1/crypto-futures/scan?max_symbols=10`, { method: "POST" });
        if (!r.ok) throw new Error(`Crypto Futures scan failed (HTTP ${r.status})`);
        await loadMarketOpportunities("CRYPTO_FUTURES", false);
      } else {
        const r = await fetch(
          `${baseUrl}/api/v1/opportunities/scan?timeframe=${timeframe}&max_candidates=15`,
          { method: "POST" }
        );
        if (!r.ok) throw new Error(`Scan failed (HTTP ${r.status})`);
        await loadLatest(marketMode);
      }
    } catch (e) {
      setMarketError(e instanceof Error ? e.message : "Scan failed");
    } finally {
      setScanning(false);
    }
  }

  async function handleDemoOrder(confirm: boolean) {
    if (
      confirm &&
      !window.confirm(
        `Submit MT5 DEMO ${best?.direction} ${best?.symbol} (${best?.position_size_lots} lots) through M18 -> M19?`
      )
    ) {
      return;
    }
    setOrderMsg(null);
    const r = await fetch(`${baseUrl}/api/v1/opportunities/best/prepare-demo-order`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ confirm }),
    });
    const rawText = await r.text();
    try {
      const parsed = JSON.parse(rawText);
      if (parsed.approved === false || parsed.executed === false) {
        const reasons = Array.isArray(parsed.reasons) && parsed.reasons.length > 0
          ? parsed.reasons.join("; ")
          : parsed.detail ?? "Rejected by risk/execution gate";
        const mod = parsed.failing_module ? `[${parsed.failing_module}] ` : "";
        const rule = parsed.blocking_rule_id ? `(${parsed.blocking_rule_id}) ` : "";
        setOrderMsg(`${mod}${rule}${reasons}`);
      } else {
        setOrderMsg(JSON.stringify(parsed));
      }
    } catch {
      setOrderMsg(rawText);
    }
  }

  async function toggleAutoTrader(enable: boolean, mode?: "MANUAL" | "SIGNAL_APPROVAL" | "AUTONOMOUS_DEMO") {
    const nextMode = mode ?? autoStatus?.config.mode ?? "SIGNAL_APPROVAL";
    const confirmAuto = nextMode === "AUTONOMOUS_DEMO";
    if (enable && confirmAuto) {
      if (
        !window.confirm(
          "Enable AUTONOMOUS DEMO trading? Qualified signals will execute in MT5_DEMO subject to M18 Risk Firewall."
        )
      ) {
        return;
      }
    }
    const r = await fetch(`${baseUrl}/api/v1/auto-trader/mode`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        ...(autoStatus?.config ?? {}),
        mode: nextMode,
        auto_enabled: enable,
        timeframe,
        confirm_autonomous_demo: confirmAuto,
      }),
    });
    if (r.ok) await loadLatest();
  }

  async function handleStopAuto() {
    await fetch(`${baseUrl}/api/v1/auto-trader/stop`, { method: "POST" });
    await loadLatest();
  }

  const allMarkets = useMemo(() => {
    if (!scan) return [];
    const seen = new Set<string>();
    const combined: OpportunityCandidate[] = [];
    for (const grp of [
      scan.ranked_opportunities ?? [],
      scan.shadow_signals ?? [],
      scan.research_candidates ?? [],
      scan.rejected_candidates ?? [],
    ]) {
      for (const c of grp) {
        const key = c.signal_id ? `id:${c.signal_id}` : `sym:${c.provider ?? ""}:${c.symbol}:${c.direction}:${c.timeframe}:${c.selected_strategy}`;
        if (!seen.has(key)) {
          seen.add(key);
          combined.push(c);
        }
      }
    }
    return combined
      .filter((c) => (!searchSym ? true : c.symbol.includes(searchSym.toUpperCase())))
      .filter((c) => (!filterCat ? true : (c.market || c.category) === filterCat || c.category === filterCat))
      .filter((c) => (!filterDir ? true : c.direction === filterDir))
      .sort((a, b) => {
        if (sortBy === "rr") return (b.risk_reward ?? 0) - (a.risk_reward ?? 0);
        if (sortBy === "spread") {
          const sa = a.market === "CRYPTO_FUTURES" ? (a.spread_bps ?? 9999) : (a.spread_points ?? 9999);
          const sb = b.market === "CRYPTO_FUTURES" ? (b.spread_bps ?? 9999) : (b.spread_points ?? 9999);
          return sa - sb;
        }
        return b.score - a.score;
      });
  }, [scan, searchSym, filterCat, filterDir, sortBy]);

  const cfDiag: MarketDiagnostics | null = useMemo(() => {
    if (!scan) return null;
    if (marketMode === "CRYPTO_FUTURES") return scan.diagnostics ?? null;
    if (marketMode === "ALL") {
      const md = scan.market_diagnostics as Record<string, MarketDiagnostics> | undefined;
      return md?.CRYPTO_FUTURES ?? null;
    }
    return null;
  }, [scan, marketMode]);

  const fxDiag: MarketDiagnostics | null = useMemo(() => {
    if (!scan) return null;
    if (marketMode === "FOREX_MT5") return (scan.market_diagnostics as MarketDiagnostics | undefined) ?? null;
    if (marketMode === "ALL") {
      const md = scan.market_diagnostics as Record<string, MarketDiagnostics> | undefined;
      return md?.FOREX_MT5 ?? null;
    }
    return null;
  }, [scan, marketMode]);

  const best = scan?.best_opportunity ?? null;
  const bestIsCrypto = best ? (best.market === "CRYPTO_FUTURES" || best.provider === "binance_futures_public") : false;
  const autoOn = Boolean(autoStatus?.config.auto_enabled && autoStatus?.auto_loop_running);

  return (
    <TerminalShell statusData={statusData} backendError={backendError}>
      <div className="space-y-4 font-mono text-xs">
        <ReadyOpportunitySearchBar />
        <MultiExchangeStageBPanel baseUrl={baseUrl} />
        {/* Header & Scan Controls */}
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h1 className="flex items-center gap-2 text-lg font-bold text-slate-100">
              <Target className="h-5 w-5 text-cyan-400" />
              Auto Find &amp; Autonomous DEMO Auto Trader
            </h1>
            <p className="text-[11px] text-slate-400">
              Global multi-market scanner, MTF + M11–M18 ranker, and DEMO-only execution controller.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={timeframe}
              onChange={(e) => setTimeframe(e.target.value)}
              className="rounded border border-slate-700 bg-slate-900 px-2 py-1.5 text-slate-100"
            >
              {["M1", "M5", "M15", "M30", "H1", "H4", "D1"].map((tf) => (
                <option key={tf} value={tf}>
                  {tf}
                </option>
              ))}
            </select>
            <button
              type="button"
              disabled={scanning}
              onClick={() => void handleScanAll()}
              className="flex items-center gap-1.5 rounded border border-cyan-500/40 bg-cyan-500/20 px-3 py-1.5 font-semibold text-cyan-200 hover:bg-cyan-500/30 disabled:opacity-50"
            >
              <Radar className={`h-4 w-4 ${scanning ? "animate-spin" : ""}`} />
              {scanning ? "Scanning All Markets..." : "SCAN ALL MARKETS"}
            </button>
          </div>
        </div>

        {/* Auto Trader ON/OFF Bar */}
        <div className="flex flex-wrap items-center justify-between gap-3 rounded border border-slate-800 bg-[#0b101b] p-3">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-semibold text-slate-200">Auto Trader (DEMO Only):</span>
            {(["MANUAL", "SIGNAL_APPROVAL", "AUTONOMOUS_DEMO"] as const).map((m) => (
              <button
                key={m}
                type="button"
                onClick={() => void toggleAutoTrader(false, m)}
                className={`rounded border px-2.5 py-1 text-[11px] ${
                  autoStatus?.config.mode === m
                    ? "border-cyan-500/50 bg-cyan-500/20 text-cyan-200"
                    : "border-slate-700 bg-slate-900 text-slate-400"
                }`}
              >
                {m}
              </button>
            ))}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[11px] text-slate-400">
              MinScore: {autoStatus?.config.min_score ?? 65} | MinR:R:{" "}
              {autoStatus?.config.min_rr ?? 1.5} | Cooldown:{" "}
              {autoStatus?.config.cooldown_minutes ?? 30}m
            </span>
            <button
              type="button"
              onClick={() =>
                void toggleAutoTrader(!autoOn, autoOn ? undefined : "AUTONOMOUS_DEMO")
              }
              className={`flex items-center gap-1 rounded px-3 py-1 font-semibold ${
                autoOn
                  ? "bg-emerald-600 text-white"
                  : "border border-emerald-500/40 bg-emerald-500/15 text-emerald-300"
              }`}
            >
              <Power className="h-3.5 w-3.5" />
              {autoOn ? "AUTO: ON" : "AUTO: OFF"}
            </button>
            <button
              type="button"
              onClick={() => void handleStopAuto()}
              className="flex items-center gap-1 rounded border border-rose-500/40 bg-rose-500/15 px-3 py-1 text-rose-300 hover:bg-rose-500/25"
            >
              <Square className="h-3.5 w-3.5" />
              STOP AUTO
            </button>
            <button
              type="button"
              onClick={async () => {
                await fetch(`${baseUrl}/api/v1/auto-trader/run-cycle`, { method: "POST" });
                await loadLatest();
              }}
              className="flex items-center gap-1 rounded border border-slate-700 bg-slate-800 px-2.5 py-1 text-slate-200"
            >
              <Play className="h-3 w-3" />
              Run Cycle
            </button>
          </div>
        </div>

        {/* AI High-Confidence Opportunity Hunter (80%+ Calibrated Gate) */}
        {hunter && (
          <div className="space-y-3 rounded-lg border border-cyan-500/30 bg-[#0b101b] p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <Radar className="h-4 w-4 text-cyan-400" />
                <span className="font-bold text-cyan-300">
                  AI HIGH-CONFIDENCE OPPORTUNITY HUNTER ({Math.round((hunter.config.min_calibrated_win_probability ?? 0.8) * 100)}%+ CALIBRATED GATE)
                </span>
                <SemanticValue kind={hunter.qualified_candidate ? "profit" : "info"} className="rounded border border-cyan-500/30 bg-cyan-500/10 px-2 py-0.5 text-[10px]">
                  {hunter.state}
                </SemanticValue>
              </div>
              <div className="flex flex-wrap items-center gap-2 text-[11px]">
                <span className="text-slate-400">
                  Mode: <strong className="text-slate-200">{hunter.config.execution_mode}</strong> (LIVE: DISABLED)
                </span>
                <button
                  type="button"
                  onClick={async () => {
                    const r = await fetch(
                      `${baseUrl}/api/v1/opportunities/hunter/toggle?enabled=${!hunter.config.hunter_enabled}`,
                      { method: "POST" }
                    );
                    if (r.ok) setHunter(await r.json());
                  }}
                  className={`rounded border px-2.5 py-1 font-semibold ${
                    hunter.config.hunter_enabled
                      ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-300"
                      : "border-slate-700 bg-slate-800 text-slate-300"
                  }`}
                >
                  Hunter: {hunter.config.hunter_enabled ? "ON" : "PAUSED"}
                </button>
              </div>
            </div>

            <div className={`rounded border px-3 py-2 text-[11px] font-semibold ${
              hunter.qualified_candidate
                ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-300"
                : "border-amber-500/30 bg-amber-500/10 text-amber-200"
            }`}>
              {hunter.qualified_candidate
                ? hunter.status_banner
                : `NO QUALIFYING SETUP — CONTINUOUSLY SEARCHING (WAITING FOR A VALIDATED ${Math.round((hunter.config.min_calibrated_win_probability ?? 0.8) * 100)}%+ OPPORTUNITY)`}
            </div>

            <FuturisticAIRobot
              telemetry={deriveRobotState({
                systemStatus: statusData,
                backendError,
                hunter: {
                  hunter_state: hunter.state,
                  config: hunter.config,
                  best_qualified: (hunter.qualified_candidate as never) ?? (scan?.best_opportunity as never) ?? null,
                  last_scan_stats: scan ? { total_scanned: scan.total_scanned, eligible: scan.eligible_count } : undefined,
                },
              })}
              variant="compact"
              showHudPanels
              testId="hunter-ai-robot"
            />

            <div className="grid gap-3 lg:grid-cols-2">
              {/* Hunter Settings */}
              <div className="space-y-2 rounded border border-slate-800 bg-[#0d131f] p-3 text-[11px]">
                <div className="font-semibold text-slate-200">Opportunity Hunter Settings ({hunter.config.probability_mode})</div>
                <div className="grid grid-cols-3 gap-2">
                  <label className="text-slate-400">
                    Min Cal Prob (%)
                    <input
                      type="number"
                      min={50}
                      max={95}
                      value={hunterMinProbPct}
                      onChange={(e) => setHunterMinProbPct(Math.max(50, Math.min(95, Number(e.target.value) || 50)))}
                      className="mt-0.5 w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
                    />
                  </label>
                  <label className="text-slate-400">
                    Min Sample
                    <input
                      type="number"
                      min={10}
                      max={1000}
                      value={hunterMinSample}
                      onChange={(e) => setHunterMinSample(Number(e.target.value))}
                      className="mt-0.5 w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
                    />
                  </label>
                  <label className="text-slate-400">
                    Scan Interval (s)
                    <input
                      type="number"
                      min={15}
                      max={3600}
                      value={hunterIntervalSec}
                      onChange={(e) => setHunterIntervalSec(Number(e.target.value))}
                      className="mt-0.5 w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
                    />
                  </label>
                </div>
                <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                  <span className="text-[10px] text-slate-400">
                    Heartbeat: {hunter.heartbeat_utc ? hunter.heartbeat_utc.slice(0, 19) : "--"} | Auto-Execute:{" "}
                    <span
                      className={
                        hunter.effective_auto_execute
                          ? "font-semibold text-sem-profit"
                          : hunter.config.auto_execute_demo
                            ? "font-semibold text-sem-warning"
                            : "text-sem-muted"
                      }
                    >
                      {hunter.effective_auto_execute
                        ? "ACTIVE (MT5_DEMO)"
                        : hunter.config.auto_execute_demo
                          ? "ARMED (MAIN AUTO OFF)"
                          : "OFF"}
                    </span>
                  </span>
                  {hunter.execution_blockers && hunter.execution_blockers.length > 0 && (
                    <span className="text-[10px] text-sem-warning">
                      Blocker: {hunter.execution_blockers[0]}
                    </span>
                  )}
                  <button
                    type="button"
                    onClick={async () => {
                      setHunterSaveMsg(null);
                      if (hunterMinProbPct < 80) {
                        setConfirmBelow80Open(true);
                        return;
                      }
                      const r = await fetch(`${baseUrl}/api/v1/opportunities/hunter/config`, {
                        method: "PUT",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({
                          min_calibrated_win_probability: hunterMinProbPct / 100,
                          min_validation_sample: hunterMinSample,
                          scan_interval_sec: hunterIntervalSec,
                        }),
                      });
                      if (r.ok) {
                        setHunter(await r.json());
                        setHunterSaveMsg(`Saved active Hunter threshold: ${hunterMinProbPct}% (MT5_DEMO only).`);
                      } else {
                        const err = await r.json().catch(() => ({}));
                        setHunterSaveMsg(String(err.detail ?? "Failed to save Hunter settings."));
                      }
                    }}
                    className="rounded border border-cyan-500/40 bg-cyan-500/15 px-2.5 py-1 text-cyan-200 hover:bg-cyan-500/25"
                  >
                    Save Hunter Settings
                  </button>
                </div>
                {hunterMinProbPct < 80 && (
                  <div className="rounded border border-amber-500/40 bg-amber-500/10 px-2.5 py-1.5 text-[10px] text-amber-200">
                    Warning: Lowering the minimum calibrated probability below 80% may increase the frequency of trades and the risk of losses. Other validation and M18/M19 controls remain mandatory.
                  </div>
                )}
                {hunterSaveMsg && (
                  <div className="text-[10px] text-cyan-300">{hunterSaveMsg}</div>
                )}
                {confirmBelow80Open && (
                  <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
                    <div className="max-w-md space-y-3 rounded border border-amber-500/50 bg-[#0b101b] p-4 text-xs text-slate-200 shadow-xl">
                      <div className="font-semibold text-amber-300">Confirm Lower Hunter Probability Threshold ({hunterMinProbPct}%)</div>
                      <p className="text-slate-300">
                        Lowering the minimum calibrated probability may increase the frequency of trades and the risk of losses. A lower probability does not guarantee profitability. Other validation and risk controls remain mandatory.
                      </p>
                      <p className="text-[11px] text-cyan-300">
                        MT5 LIVE remains permanently disabled; this affects DEMO Hunter evaluation only.
                      </p>
                      <div className="flex justify-end gap-2 pt-1">
                        <button
                          type="button"
                          onClick={() => setConfirmBelow80Open(false)}
                          className="rounded border border-slate-700 bg-slate-900 px-3 py-1 text-slate-300"
                        >
                          Cancel
                        </button>
                        <button
                          type="button"
                          onClick={async () => {
                            const r = await fetch(`${baseUrl}/api/v1/opportunities/hunter/config`, {
                              method: "PUT",
                              headers: { "Content-Type": "application/json" },
                              body: JSON.stringify({
                                min_calibrated_win_probability: hunterMinProbPct / 100,
                                min_validation_sample: hunterMinSample,
                                scan_interval_sec: hunterIntervalSec,
                                confirm_below_80: true,
                              }),
                            });
                            setConfirmBelow80Open(false);
                            if (r.ok) {
                              setHunter(await r.json());
                              setHunterSaveMsg(`Confirmed & saved active Hunter threshold: ${hunterMinProbPct}% (MT5_DEMO only).`);
                            } else {
                              const err = await r.json().catch(() => ({}));
                              setHunterSaveMsg(String(err.detail ?? "Failed to update Hunter threshold."));
                            }
                          }}
                          className="rounded border border-amber-500/50 bg-amber-500/20 px-3 py-1 font-semibold text-amber-200"
                        >
                          Confirm &amp; Apply {hunterMinProbPct}%
                        </button>
                      </div>
                    </div>
                  </div>
                )}
              </div>

              {/* Gate Failure Diagnostics & Probability Bands */}
              <div className="space-y-2 rounded border border-slate-800 bg-[#0d131f] p-3 text-[11px]">
                <div className="flex flex-wrap items-center justify-between gap-1 font-semibold text-slate-200">
                  <span>80%+ Gate Evaluation &amp; Cohort Reliability</span>
                  {hunter.reconciliation && (
                    <span className="text-[10px] font-normal text-cyan-300">
                      Scan {hunter.reconciliation.scan_id ?? "--"} | Sub: {hunter.reconciliation.submitted_to_hunter ?? 0} | Anal: {hunter.reconciliation.analyzed ?? 0} | Qual: {hunter.reconciliation.qualified ?? 0} | Rej: {hunter.reconciliation.rejected ?? 0} | Abst: {hunter.reconciliation.abstained ?? 0}
                    </span>
                  )}
                </div>
                {(hunter.gate_evaluations ?? []).slice(0, 2).map((g, i) => (
                  <div key={i} className="rounded bg-slate-950/70 p-2">
                    <span className="font-semibold text-slate-200">{g.symbol} {g.direction} ({g.strategy_id})</span>{" "}
                    — <SemanticValue kind={g.passed ? "profit" : "warning"}>{g.decision}</SemanticValue>{" "}
                    <span className="text-[10px] text-cyan-300">
                      (Threshold: {Math.round((Number((g as Record<string, unknown>).configured_threshold ?? hunter.config.min_calibrated_win_probability ?? 0.8)) * 100)}%)
                    </span>
                    {g.gate_failures.length > 0 && (
                      <div className="mt-0.5 text-[10px] text-slate-400">{g.gate_failures.join(" | ")}</div>
                    )}
                  </div>
                ))}
                <div className="grid grid-cols-4 gap-1 text-[10px]">
                  {(hunter.probability_bands ?? []).map((b) => (
                    <div key={b.band} className="rounded border border-slate-800 bg-slate-950/50 p-1.5">
                      <div className="text-cyan-300">{b.band}</div>
                      <div className="text-slate-300">n={b.observations} | {b.empirical_win_rate_pct != null ? `${b.empirical_win_rate_pct}%` : "--"}</div>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        )}

        {/* Phase 18.1 Market Selector Bar (Backend + Frontend Filtered; Zero Stale Flash) */}
        <div
          data-testid="opportunity-market-selector"
          className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-cyan-500/35 bg-[#0b101b] px-3 py-2.5"
        >
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[11px] font-bold uppercase tracking-wider text-slate-300">
              Market View:
            </span>
            {(
              [
                ["CRYPTO_FUTURES", "CRYPTO FUTURES"],
                ["FOREX_MT5", "FOREX / MT5"],
                ["ALL", "ALL MARKETS"],
              ] as Array<[MarketSelectorMode, string]>
            ).map(([id, label]) => (
              <button
                key={id}
                type="button"
                data-testid={`market-tab-${id}`}
                onClick={() => handleMarketSwitch(id)}
                className={`rounded border px-3 py-1 text-[11px] font-bold transition ${
                  marketMode === id
                    ? "border-cyan-400/70 bg-cyan-500/20 text-cyan-100"
                    : "border-slate-700 bg-slate-900 text-slate-400 hover:border-slate-600 hover:text-slate-200"
                }`}
              >
                {label}
              </button>
            ))}
          </div>
          <div className="flex flex-wrap items-center gap-2 text-[10px] text-slate-400">
            {marketMode === "CRYPTO_FUTURES" && (
              <span className="rounded border border-violet-500/40 bg-violet-500/15 px-2 py-0.5 text-violet-200">
                BINANCE_FUTURES • USDⓈ-M USDT PERPETUAL • SHADOW • DATA_ONLY
              </span>
            )}
            {marketMode === "FOREX_MT5" && (
              <span className="rounded border border-slate-700 bg-slate-900 px-2 py-0.5 text-slate-300">
                MT5 Broker Terminal (MetaQuotes-Demo) • MT5_DEMO
              </span>
            )}
            <span>
              Last Update:{" "}
              <strong className="text-slate-200">
                {lastUpdatedUtc ? lastUpdatedUtc.slice(0, 19).replace("T", " ") + " UTC" : "--"}
              </strong>
            </span>
            <button
              type="button"
              onClick={() => void loadMarketOpportunities(marketMode, true)}
              className="flex items-center gap-1 rounded border border-slate-700 bg-slate-900 px-2 py-0.5 text-slate-200 hover:bg-slate-800"
            >
              <RefreshCw className={`h-3 w-3 ${marketLoading ? "animate-spin" : ""}`} />
              Refresh
            </button>
          </div>
        </div>

        {/* Scan Summary Strip */}
        <div className="grid grid-cols-2 gap-2 md:grid-cols-6">
          {[
            ["Scan ID", scan?.scan_id ?? "--"],
            ["Discovered / Scanned", `${scan?.total_discovered ?? 0} / ${scan?.total_scanned ?? 0}`],
            ["Qualified", scan?.qualified_count ?? scan?.eligible_count ?? 0],
            ["Shadow / Research", `${(scan?.shadow_signals?.length ?? 0)} / ${(scan?.research_candidates?.length ?? 0)}`],
            ["Rejected", scan?.rejected_count ?? 0],
            [
              marketMode === "CRYPTO_FUTURES" ? "Resolved / Expired" : "Tracked (W / L)",
              marketMode === "CRYPTO_FUTURES"
                ? `${scan?.resolved_signals_count ?? 0} / ${scan?.expired_signals_count ?? 0}`
                : `${perf?.wins ?? 0} / ${perf?.losses ?? 0}`,
            ],
          ].map(([k, v]) => (
            <div key={String(k)} className="rounded border border-slate-800 bg-[#0b101b] p-2">
              <div className="text-[10px] text-slate-500">{k}</div>
              <div className="mt-0.5 truncate text-sm font-bold text-slate-100">{v}</div>
            </div>
          ))}
        </div>

        {/* LARGE BEST TRADE OPPORTUNITY CARD */}
        <div className="rounded border border-cyan-500/40 bg-[#0b101b] p-4" data-testid="best-opportunity-panel">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-2">
            <span className="text-sm font-bold text-cyan-300">
              {marketMode === "CRYPTO_FUTURES"
                ? "BEST CRYPTO FUTURES OPPORTUNITY"
                : marketMode === "FOREX_MT5"
                  ? "BEST FOREX / MT5 TRADE OPPORTUNITY"
                  : "BEST TRADE OPPORTUNITY (ALL MARKETS)"}
            </span>
            <span className="text-[11px] text-slate-400">
              {best ? `Signal Time: ${best.signal_timestamp_utc}` : scan?.timestamp_utc ?? "--"}
            </span>
          </div>

          {marketLoading && !scan ? (
            <div className="rounded border border-cyan-500/30 bg-cyan-500/10 p-4 text-cyan-200">
              <div className="font-bold">Loading {marketMode.replace(/_/g, " ")} opportunities...</div>
              <div className="mt-1 text-[11px] text-slate-300">
                Clearing previous market view to prevent stale cross-market display.
              </div>
            </div>
          ) : marketError ? (
            <div className="rounded border border-rose-500/40 bg-rose-500/10 p-4 text-rose-200">
              <div className="font-bold">API Error Loading {marketMode.replace(/_/g, " ")}</div>
              <div className="mt-1 text-[11px]">{marketError}</div>
              <div className="mt-2 text-[10px] text-slate-300">
                No fallback to Forex or cached records performed.
              </div>
              <button
                type="button"
                onClick={() => void loadMarketOpportunities(marketMode, true)}
                className="mt-2 rounded border border-rose-400/50 bg-rose-500/20 px-3 py-1 text-[11px] font-semibold text-rose-100"
              >
                Retry Request
              </button>
            </div>
          ) : !best ? (
            <div className="space-y-3">
              <div className={`rounded border p-4 ${
                cfDiag?.empty_state_code === "PROVIDER_UNAVAILABLE" || fxDiag?.provider_status === "UNAVAILABLE"
                  ? "border-rose-500/40 bg-rose-500/10 text-rose-200"
                  : "border-amber-500/35 bg-amber-500/10 text-amber-200"
              }`}>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="text-sm font-bold">
                    {marketMode === "CRYPTO_FUTURES"
                      ? (cfDiag?.empty_state_title || "NO QUALIFIED CRYPTO FUTURES OPPORTUNITY")
                      : marketMode === "FOREX_MT5"
                        ? (fxDiag?.empty_state_title || "NO QUALIFIED FOREX / MT5 OPPORTUNITY")
                        : "NO QUALIFIED TRADE OPPORTUNITY"}
                  </div>
                  {cfDiag?.empty_state_code && (
                    <span className="rounded border border-amber-500/40 bg-slate-950/60 px-2 py-0.5 text-[10px] text-amber-200">
                      {cfDiag.empty_state_code}
                    </span>
                  )}
                </div>
                <div className="mt-1 text-[11px]">
                  {cfDiag?.empty_state_detail || scan?.no_trade_reason || "Zero candidates satisfied all mandatory qualification gates."}
                </div>

                {marketMode !== "FOREX_MT5" && cfDiag && (
                  <div className="mt-3 space-y-2 border-t border-amber-500/20 pt-2.5 text-[11px] text-slate-200">
                    <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-7">
                      <div className="rounded bg-slate-950/70 p-2"><div className="text-[9px] text-slate-400">Provider / WS</div><div className="font-semibold">{cfDiag.provider_status} • {cfDiag.ws_state}</div></div>
                      <div className="rounded bg-slate-950/70 p-2"><div className="text-[9px] text-slate-400">Analyzed</div><div className="font-semibold">{cfDiag.analyzed_count ?? 0}</div></div>
                      <div className="rounded bg-slate-950/70 p-2"><div className="text-[9px] text-slate-400">LONG Active</div><div className="font-semibold text-emerald-400">{cfDiag.long_count ?? 0}</div></div>
                      <div className="rounded bg-slate-950/70 p-2"><div className="text-[9px] text-slate-400">SHORT Active</div><div className="font-semibold text-rose-400">{cfDiag.short_count ?? 0}</div></div>
                      <div className="rounded bg-slate-950/70 p-2"><div className="text-[9px] text-slate-400">WAIT</div><div className="font-semibold text-amber-300">{cfDiag.wait_count ?? 0}</div></div>
                      <div className="rounded bg-slate-950/70 p-2"><div className="text-[9px] text-slate-400">Rejected</div><div className="font-semibold text-rose-300">{cfDiag.rejected_count ?? 0}</div></div>
                      <div className="rounded bg-slate-950/70 p-2"><div className="text-[9px] text-slate-400">Qualified</div><div className="font-semibold text-cyan-300">{cfDiag.qualified_count ?? 0}</div></div>
                    </div>
                    <div className="flex flex-wrap gap-3 text-[10px] text-slate-300">
                      <span>Scanner: <strong>{cfDiag.scanner_running ? (cfDiag.scan_in_progress ? "SCAN_IN_PROGRESS" : "RUNNING") : "STOPPED"}</strong></span>
                      <span>Stale Symbols: <strong>{cfDiag.stale_count ?? 0}</strong></span>
                      <span>Last Scan: <strong>{cfDiag.last_scan_utc ? cfDiag.last_scan_utc.slice(0, 19).replace("T", " ") + " UTC" : "NONE"}</strong></span>
                      <span className="text-amber-300"><strong>{cfDiag.calibration_display || "WIN PROBABILITY: UNAVAILABLE"}</strong> ({cfDiag.calibration_sample_size ?? 0}/{cfDiag.calibration_min_floor ?? 30})</span>
                    </div>
                    {cfDiag.top_rejection_reasons && cfDiag.top_rejection_reasons.length > 0 && (
                      <div className="rounded bg-slate-950/70 p-2 text-[10px]">
                        <div className="font-semibold text-amber-200">Main Qualification Blockers / Rejection Reasons:</div>
                        <ul className="mt-0.5 list-disc pl-4 text-slate-300">
                          {cfDiag.top_rejection_reasons.map((tr, i) => (
                            <li key={i}>{tr.reason} <span className="text-slate-500">({tr.count})</span></li>
                          ))}
                        </ul>
                      </div>
                    )}
                  </div>
                )}
              </div>

              {/* Separate actual Crypto Futures Shadow / Research candidates below NO QUALIFIED banner */}
              {marketMode !== "FOREX_MT5" && ((scan?.active_long?.length ?? 0) > 0 || (scan?.active_short?.length ?? 0) > 0) && (
                <div className="space-y-3 pt-1">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-bold uppercase tracking-wider text-cyan-300">
                      Actual Crypto Futures Research &amp; Shadow Candidates (Not Qualified for Execution)
                    </span>
                    <span className="text-[10px] text-slate-400">
                      Source: binance_futures_public (`cf_signals`) • SHADOW / DATA_ONLY
                    </span>
                  </div>
                  {[...(scan?.active_long ?? []).slice(0, 3), ...(scan?.active_short ?? []).slice(0, 3)].map((item) => (
                    <CryptoFuturesOpportunityCard key={item.signal_id || `${item.symbol}-${item.direction}-${item.selected_strategy}`} item={item} />
                  ))}
                </div>
              )}

              {/* Separate Forex research candidates awaiting calibration */}
              {marketMode !== "CRYPTO_FUTURES" && (scan?.research_candidates?.filter((c) => c.market !== "CRYPTO_FUTURES").length ?? 0) > 0 && (
                <div className="rounded border border-slate-800 bg-slate-950/60 p-3 text-[11px]">
                  <div className="mb-1.5 font-semibold text-slate-200">
                    Forex / MT5 Research Candidates Awaiting Qualification Gates (Not Promoted to Best Opportunity)
                  </div>
                  <div className="space-y-1">
                    {(scan?.research_candidates ?? [])
                      .filter((c) => c.market !== "CRYPTO_FUTURES")
                      .slice(0, 5)
                      .map((c, idx) => (
                        <div key={`${c.symbol}-${idx}`} className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800/60 py-1">
                          <span className="font-semibold text-slate-200">
                            {c.symbol} {c.direction} ({c.timeframe} • {c.selected_strategy})
                          </span>
                          <span className="text-amber-300">{c.qualification_status || "RESEARCH_CANDIDATE"}</span>
                          <span className="text-slate-400">Score {c.score}/100 (not win prob) • {c.qualification_reasons?.[0] ?? "Awaiting calibration"}</span>
                        </div>
                      ))}
                  </div>
                </div>
              )}
            </div>
          ) : bestIsCrypto ? (
            <CryptoFuturesOpportunityCard item={best} />
          ) : (
            <div className="space-y-4">
              <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
                {/* Identity & Analysis */}
                <div className="space-y-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-2xl font-bold text-slate-100">{best.symbol}</span>
                    <TradeDirectionBadge direction={best.direction} className="px-2 py-0.5 text-xs" />
                    <span className="rounded border border-emerald-500/50 bg-emerald-500/15 px-2 py-0.5 text-[10px] font-bold text-emerald-300">
                      QUALIFIED
                    </span>
                    <span className="rounded bg-slate-800 px-2 py-0.5 text-slate-300">
                      {best.timeframe} · {best.category} · {best.provider_label || "MT5"}
                    </span>
                  </div>
                  <div className="text-[11px] text-slate-300">
                    Score: <SemanticValue kind="info" className="font-bold">{best.score}/100</SemanticValue> (opportunity ranking score, not win probability)
                  </div>
                  <div className="text-[11px] text-slate-300">
                    Strategy: <strong>{best.selected_strategy}</strong> | Regime:{" "}
                    <strong>{best.regime ?? "UNKNOWN"}</strong> | Session:{" "}
                    <strong>{best.market_session ?? "UNKNOWN"}</strong>
                  </div>
                  <div className="text-[11px] text-slate-300">
                    MTF Alignment: <strong>{best.mtf_alignment?.join(" + ") || "None"}</strong>
                  </div>
                  <div className="text-[11px] text-slate-400">
                    TA: {best.ta_confirmation ?? "UNAVAILABLE"} | News: {best.news_macro_impact ?? "CLEAR"}
                  </div>
                  <div className="text-[11px] text-slate-400">Source: {best.data_source}</div>
                </div>

                {/* Trade Setup & Monetary Risk */}
                <div className="grid grid-cols-2 gap-2 rounded border border-slate-800 bg-slate-950/60 p-3 text-[11px]">
                  <div>Entry: <SemanticValue kind="neutral" className="font-bold">{best.entry_price}</SemanticValue></div>
                  <div>Stop Loss: <SemanticValue kind="loss" className="font-bold">{best.stop_loss}</SemanticValue></div>
                  <div>TP 1: <SemanticValue kind="profit" className="font-bold">{best.take_profit_1}</SemanticValue> ({best.reward_tp1} {best.account_currency})</div>
                  <div>TP 2: <SemanticValue kind="profit" className="font-bold">{best.take_profit_2}</SemanticValue> ({best.reward_tp2} {best.account_currency})</div>
                  <div>TP 3: <SemanticValue kind="profit" className="font-bold">{best.take_profit_3}</SemanticValue> ({best.reward_tp3} {best.account_currency})</div>
                  <div>Risk/Reward: <SemanticValue kind="info" className="font-bold">1:{best.risk_reward}</SemanticValue></div>
                  <div>Lot Size: <SemanticValue kind="neutral" className="font-bold">{best.position_size_lots}</SemanticValue></div>
                  <div>
                    Risk:{" "}
                    <RiskValue value={best.risk_amount_currency} currency={` ${best.account_currency}`} className="font-bold" />
                  </div>
                  <div>Est. Margin: <strong>{best.estimated_margin ?? "--"}</strong></div>
                  <div>Free Margin: <strong>{best.free_margin ?? "--"}</strong></div>
                  <div>Spread: <strong>{best.spread_points ?? "--"} pts</strong></div>
                  <div>Invalidation: <SemanticValue kind="warning" className="font-bold">{best.invalidation_price}</SemanticValue></div>
                </div>

                {/* Evidence & Actions */}
                <div className="space-y-2 text-[11px]">
                  <div>
                    <div className="font-semibold text-emerald-300">SUPPORTING REASONS</div>
                    <ul className="list-disc pl-4 text-slate-300">
                      {best.reasons.map((r, i) => (
                        <li key={i}>{r}</li>
                      ))}
                    </ul>
                  </div>
                  {best.conflicts.length > 0 && (
                    <div>
                      <div className="font-semibold text-amber-300">CONFLICTS</div>
                      <ul className="list-disc pl-4 text-slate-400">
                        {best.conflicts.map((c, i) => (
                          <li key={i}>{c}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                  <div className="flex flex-wrap gap-2 pt-1">
                    <button
                      type="button"
                      onClick={() => void handleScanAll()}
                      className="rounded border border-slate-700 bg-slate-800 px-2.5 py-1 text-slate-200"
                    >
                      Analyze Again
                    </button>
                    <Link
                      href={`/trading?symbol=${encodeURIComponent(best.symbol)}&timeframe=${encodeURIComponent(best.timeframe)}&direction=${encodeURIComponent(best.direction)}&entry=${best.entry_price ?? ""}&sl=${best.stop_loss ?? ""}&tp1=${best.take_profit_1 ?? ""}&tp2=${best.take_profit_2 ?? ""}&tp3=${best.take_profit_3 ?? ""}&invalidation=${best.invalidation_price ?? ""}&strategy=${encodeURIComponent(best.selected_strategy)}&rr=${best.risk_reward ?? ""}&score=${best.score}`}
                      className="flex items-center gap-1 rounded border border-cyan-500/40 bg-cyan-500/15 px-2.5 py-1 text-cyan-200"
                    >
                      <LineChart className="h-3.5 w-3.5" />
                      View Chart
                    </Link>
                    <button
                      type="button"
                      onClick={() => void handleDemoOrder(false)}
                      className="flex items-center gap-1 rounded border border-emerald-500/40 bg-emerald-500/15 px-2.5 py-1 text-emerald-300"
                    >
                      <ShieldCheck className="h-3.5 w-3.5" />
                      Validate M18
                    </button>
                    {(() => {
                      const hunterOn = hunter?.config.hunter_enabled ?? true;
                      const hStatus = best.hunter_status ?? "RAW_OPPORTUNITY";
                      const qi = best.quant_intelligence;
                      const canExec = !hunterOn || hStatus === "HUNTER_QUALIFIED";
                      let btnLabel = "APPROVE DEMO TRADE";
                      if (hunterOn && hStatus !== "HUNTER_QUALIFIED") {
                        if (hStatus === "RAW_OPPORTUNITY") btnLabel = "WAITING FOR HUNTER EVALUATION";
                        else if (qi?.calibration_status && qi.calibration_status !== "CALIBRATED") btnLabel = "CALIBRATION REQUIRED";
                        else if (qi?.expected_net_value_r != null && qi.expected_net_value_r <= 0) btnLabel = "NEGATIVE EXPECTED VALUE";
                        else if (qi?.calibrated_probability != null && qi.calibrated_probability < (hunter?.config.min_calibrated_win_probability ?? 0.8)) btnLabel = "BELOW 80% THRESHOLD";
                        else btnLabel = "REJECTED BY 80% HUNTER";
                      }
                      return (
                        <button
                          type="button"
                          disabled={!canExec}
                          onClick={() => void handleDemoOrder(true)}
                          className={`rounded px-3 py-1 font-semibold text-white ${
                            canExec
                              ? "bg-emerald-600 hover:bg-emerald-500"
                              : "cursor-not-allowed border border-rose-500/40 bg-rose-950/60 text-rose-300 opacity-80"
                          }`}
                        >
                          {btnLabel}
                        </button>
                      );
                    })()}
                  </div>
                  {orderMsg && (
                    <pre id="orderMsg" className="max-h-24 overflow-auto whitespace-pre-wrap rounded bg-slate-950 p-2 text-[10px] text-slate-300">
                      {orderMsg}
                    </pre>
                  )}
                </div>
              </div>

              {best.chart_intelligence_snapshot && (
                <div className="grid grid-cols-2 gap-2 rounded border border-slate-800 bg-slate-950/60 p-3 text-[11px] sm:grid-cols-4">
                  <div>
                    <span className="text-slate-400">M03/M04 Indicators:</span>{" "}
                    <SemanticValue kind="info">
                      {best.chart_intelligence_snapshot.indicators_valid ?? 0} / {best.chart_intelligence_snapshot.indicators_evaluated ?? 0}
                    </SemanticValue>
                  </div>
                  <div>
                    <span className="text-slate-400">Candles / Formations:</span>{" "}
                    <SemanticValue kind="important">
                      {best.chart_intelligence_snapshot.candlestick_patterns_count ?? 0} / {best.chart_intelligence_snapshot.chart_formations_count ?? 0}
                    </SemanticValue>
                  </div>
                  <div>
                    <span className="text-slate-400">Chart Skills:</span>{" "}
                    <SemanticValue kind="purple">
                      {best.chart_intelligence_snapshot.skills_evaluated ?? 0}
                    </SemanticValue>
                  </div>
                  <div>
                    <span className="text-slate-400">SMC Active (Excl. Invalid):</span>{" "}
                    <SemanticValue kind="profit">
                      {(best.chart_intelligence_snapshot.smc_active_obs ?? 0) + (best.chart_intelligence_snapshot.smc_active_fvgs ?? 0)}
                    </SemanticValue>{" "}
                    <span className="text-slate-500">({best.chart_intelligence_snapshot.smc_invalidated_excluded ?? 0} excl)</span>
                  </div>
                </div>
              )}

              {best.quant_intelligence && best.quant_intelligence.availability_status && (
                <div className="grid grid-cols-1 gap-2 rounded border border-slate-800 bg-slate-950/60 p-3 text-[11px] sm:grid-cols-4">
                  <div>
                    <span className="text-slate-400">TA-Lib Parity:</span>{" "}
                    <SemanticValue kind={best.quant_intelligence.talib_parity_status === "PASSED" ? "profit" : "warning"}>
                      {best.quant_intelligence.talib_parity_status ?? "UNKNOWN"}
                    </SemanticValue>
                  </div>
                  <div>
                    <span className="text-slate-400">Quant Regime:</span>{" "}
                    <SemanticValue kind={best.quant_intelligence.regime_compatible ? "info" : "warning"}>
                      {best.quant_intelligence.regime ?? "UNCERTAIN"}
                    </SemanticValue>{" "}
                    ({best.quant_intelligence.regime_compatible ? "Compatible" : "Mismatch"})
                  </div>
                  <div>
                    <span className="text-slate-400">ML Meta-Label:</span>{" "}
                    <SemanticValue
                      kind={
                        best.quant_intelligence.meta_decision === "APPROVE_CANDIDATE"
                          ? "profit"
                          : best.quant_intelligence.meta_decision === "REJECT"
                            ? "loss"
                            : "warning"
                      }
                    >
                      {best.quant_intelligence.meta_decision ?? "ABSTAIN"}
                    </SemanticValue>{" "}
                    <span className="text-slate-400">
                      (CalProb: {best.quant_intelligence.calibrated_probability ?? "--"} [{best.quant_intelligence.calibration_status ?? "UNCALIBRATED"}] | Raw: {best.quant_intelligence.raw_probability ?? "--"})
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-400">Expected Net Value:</span>{" "}
                    <SemanticValue
                      kind={
                        best.quant_intelligence.expected_net_value_r == null
                          ? "disabled"
                          : best.quant_intelligence.expected_net_value_r > 0
                            ? "profit"
                            : "loss"
                      }
                    >
                      {best.quant_intelligence.expected_net_value_r != null
                        ? `${best.quant_intelligence.expected_net_value_r}R`
                        : "--"}
                    </SemanticValue>{" "}
                    <span className="text-slate-500">[{best.quant_intelligence.model_version ?? "untrained"}]</span>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>

        {/* 2nd & 3rd Best Alternatives */}
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          {[
            ["SECOND BEST", scan?.second_best],
            ["THIRD BEST", scan?.third_best],
          ].map(([title, item]) => {
            const c = item as OpportunityCandidate | null | undefined;
            return (
              <div key={String(title)} className="rounded border border-slate-800 bg-[#0b101b] p-3">
                <div className="mb-1 text-[11px] font-bold text-slate-400">{String(title)}</div>
                {c ? (
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-bold text-slate-100">
                      {c.symbol} · {c.signal_class} ({c.timeframe})
                    </span>
                    <span className="text-cyan-300">
                      Score {c.score} | R:R 1:{c.risk_reward} | Risk {c.risk_amount_currency} {c.account_currency}
                    </span>
                  </div>
                ) : (
                  <span className="text-slate-500">No qualifying alternative setup</span>
                )}
              </div>
            );
          })}
        </div>

        {/* All Scanned Markets Table (Search, Filter, Sort, Inspect) */}
        <div className="space-y-2 rounded border border-slate-800 bg-[#0b101b] p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-semibold text-slate-200">
              All Scanned Markets &amp; Decisions ({allMarkets.length})
            </span>
            <div className="flex flex-wrap items-center gap-2">
              <GlobalMarketSelector
                mode="single"
                value={searchSym}
                onChange={(sym) => setSearchSym(sym)}
                allowClear
                placeholder="Filter market..."
                compact
                className="w-44"
                testId="opportunities-market-selector"
              />
              <input
                type="text"
                placeholder="Search symbol..."
                value={searchSym}
                onChange={(e) => setSearchSym(e.target.value)}
                className="w-32 rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
              />
              <select
                value={filterCat}
                onChange={(e) => setFilterCat(e.target.value)}
                className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
              >
                <option value="">All Categories</option>
                <option value="CRYPTO_FUTURES">CRYPTO_FUTURES</option>
                <option value="FOREX">FOREX</option>
                <option value="CRYPTO">CRYPTO (MT5)</option>
                <option value="METALS">METALS</option>
                <option value="INDICES">INDICES</option>
                <option value="OTHER">OTHER</option>
              </select>
              <select
                value={filterDir}
                onChange={(e) => setFilterDir(e.target.value)}
                className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
              >
                <option value="">All Directions</option>
                <option value="LONG">LONG</option>
                <option value="SHORT">SHORT</option>
                <option value="BUY">BUY</option>
                <option value="SELL">SELL</option>
                <option value="WAIT">WAIT</option>
              </select>
              <select
                value={sortBy}
                onChange={(e) => setSortBy(e.target.value as "score" | "rr" | "spread")}
                className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
              >
                <option value="score">Sort: Score</option>
                <option value="rr">Sort: R:R</option>
                <option value="spread">Sort: Spread</option>
              </select>
            </div>
          </div>

          <div className="max-h-72 overflow-auto rounded-lg border border-[var(--border-subtle)]">
            <table className="terminal-table text-left text-[11px]">
              <thead className="sticky top-0">
                <tr>
                  <th className="px-2 py-1.5">Symbol</th>
                  <th className="px-2 py-1.5">Market / Provider</th>
                  <th className="px-2 py-1.5">Dir</th>
                  <th className="px-2 py-1.5">TF</th>
                  <th className="px-2 py-1.5 text-right">Score</th>
                  <th className="px-2 py-1.5">Entry / SL / TP1</th>
                  <th className="px-2 py-1.5 text-right">R:R</th>
                  <th className="px-2 py-1.5 text-right">Cost / Risk</th>
                  <th className="px-2 py-1.5 text-right">Spread</th>
                  <th className="px-2 py-1.5">Qualification</th>
                  <th className="px-2 py-1.5">Reason</th>
                </tr>
              </thead>
              <tbody>
                {allMarkets.length === 0 && (
                  <tr>
                    <td colSpan={11} className="px-3 py-6 text-center text-slate-500">
                      {marketLoading ? "Loading market records..." : `No records for ${marketMode.replace(/_/g, " ")}.`}
                    </td>
                  </tr>
                )}
                {allMarkets.slice(0, 80).map((m, idx) => {
                  const isCF = m.market === "CRYPTO_FUTURES" || m.provider === "binance_futures_public";
                  const qs = m.qualification_status || (m.rejected ? "REJECTED_CANDIDATE" : "RESEARCH_CANDIDATE");
                  return (
                    <tr
                      key={m.signal_id || `${m.symbol}-${idx}`}
                      onClick={() => setSelectedDetail(m)}
                      className="cursor-pointer"
                    >
                      <td className="px-2 py-1.5 font-semibold text-slate-100">{m.symbol}</td>
                      <td className="px-2 py-1.5">
                        <div className="flex flex-wrap items-center gap-1">
                          <CategoryBadge category={m.market || m.category} />
                          <span className="rounded bg-slate-900 px-1 py-0.5 text-[9px] text-cyan-300">
                            {m.provider_label || (isCF ? "BINANCE_FUTURES" : "MT5")}
                          </span>
                          {isCF && (
                            <span className="rounded bg-amber-500/15 px-1 py-0.5 text-[9px] text-amber-300">
                              DATA_ONLY
                            </span>
                          )}
                        </div>
                      </td>
                      <td className="px-2 py-1.5"><TradeDirectionBadge direction={m.direction} /></td>
                      <td className="px-2 py-1.5 text-[var(--text-secondary)]">{m.timeframe}</td>
                      <td className="px-2 py-1.5 text-right font-semibold"><SemanticValue kind="info">{m.score}</SemanticValue></td>
                      <td className="px-2 py-1.5 tabular-nums">
                        <SemanticValue kind="neutral">{m.entry_price ?? "--"}</SemanticValue> /{" "}
                        <SemanticValue kind="loss">{m.stop_loss ?? "--"}</SemanticValue> /{" "}
                        <SemanticValue kind="profit">{m.take_profit_1 ?? "--"}</SemanticValue>
                      </td>
                      <td className="px-2 py-1.5 text-right text-sem-important">{m.risk_reward ? `1:${m.risk_reward}` : "--"}</td>
                      <td className="px-2 py-1.5 text-right">
                        {isCF ? (
                          <span className="text-amber-200">{m.estimated_total_cost_bps != null ? `${m.estimated_total_cost_bps} bps` : "--"}</span>
                        ) : m.risk_amount_currency ? (
                          <RiskValue value={m.risk_amount_currency} currency={` ${m.account_currency}`} />
                        ) : (
                          <SemanticValue kind="disabled">--</SemanticValue>
                        )}
                      </td>
                      <td className="px-2 py-1.5 text-right">
                        {isCF ? (
                          <span className="text-slate-300">{m.spread_bps != null ? `${m.spread_bps.toFixed(2)} bps` : "--"}</span>
                        ) : (
                          <SpreadValue value={m.spread_points} wideThreshold={35} />
                        )}
                      </td>
                      <td className="px-2 py-1.5">
                        <SemanticValue
                          kind={
                            qs === "QUALIFIED_OPPORTUNITY"
                              ? "profit"
                              : qs === "REJECTED_CANDIDATE"
                                ? "loss"
                                : qs === "SHADOW_SIGNAL"
                                  ? "info"
                                  : "warning"
                          }
                          className="font-semibold"
                        >
                          {qs === "QUALIFIED_OPPORTUNITY" ? "QUALIFIED" : qs.replace(/_/g, " ")}
                        </SemanticValue>
                      </td>
                      <td className="max-w-[260px] truncate px-2 py-1.5 text-[var(--text-muted)]">
                        {m.rejection_reasons?.[0] ?? m.qualification_reasons?.[0] ?? m.reasons?.[0] ?? "—"}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>

        {/* Selected Market Decision Record Modal/Panel */}
        {selectedDetail && (
          selectedDetail.market === "CRYPTO_FUTURES" || selectedDetail.provider === "binance_futures_public" ? (
            <div className="space-y-2">
              <div className="flex items-center justify-end">
                <button
                  type="button"
                  onClick={() => setSelectedDetail(null)}
                  className="rounded border border-slate-700 bg-slate-900 px-2.5 py-0.5 text-[11px] text-slate-300 hover:text-slate-100"
                >
                  Close Detail
                </button>
              </div>
              <CryptoFuturesOpportunityCard item={selectedDetail} />
            </div>
          ) : (
          <div className="terminal-enter space-y-2 rounded border border-slate-700 bg-slate-950 p-3 text-[11px]">
            <div className="flex items-center justify-between">
              <strong className="text-cyan-300">
                Decision Record: {selectedDetail.symbol} ({selectedDetail.direction} · {selectedDetail.timeframe})
              </strong>
              <div className="flex items-center gap-2">
                <Link
                  href={`/trading?symbol=${encodeURIComponent(selectedDetail.symbol)}&timeframe=${encodeURIComponent(selectedDetail.timeframe)}&direction=${encodeURIComponent(selectedDetail.direction)}&entry=${selectedDetail.entry_price ?? ""}&sl=${selectedDetail.stop_loss ?? ""}&tp1=${selectedDetail.take_profit_1 ?? ""}&tp2=${selectedDetail.take_profit_2 ?? ""}&tp3=${selectedDetail.take_profit_3 ?? ""}&invalidation=${selectedDetail.invalidation_price ?? ""}&strategy=${encodeURIComponent(selectedDetail.selected_strategy)}&rr=${selectedDetail.risk_reward ?? ""}&score=${selectedDetail.score}`}
                  className="rounded border border-cyan-500/40 bg-cyan-500/15 px-2 py-0.5 text-cyan-200"
                >
                  Open Chart
                </Link>
                <button
                  type="button"
                  onClick={() => setSelectedDetail(null)}
                  className="text-slate-400 hover:text-slate-200"
                >
                  Close
                </button>
              </div>
            </div>
            <div className="flex flex-wrap gap-3 text-slate-300">
              {(selectedDetail.timeframe_details ?? []).map((td) => (
                <span key={td.timeframe}>
                  {td.timeframe}:{" "}
                  <strong>{td.available ? `${td.direction} (RSI ${td.rsi ?? "--"})` : "N/A"}</strong>
                </span>
              ))}
            </div>
            {((selectedDetail.analyzer_contributions ?? []).length > 0 ||
              (selectedDetail.strategy_contributions ?? []).length > 0) && (
              <div className="overflow-x-auto pt-1">
                <table className="w-full text-left text-[10px]">
                  <thead className="border-b border-slate-800 text-slate-400">
                    <tr>
                      <th className="py-1">Strategy / Analyzer</th>
                      <th className="py-1">Result</th>
                      <th className="py-1">Direction</th>
                      <th className="py-1">Score</th>
                      <th className="py-1">Data Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/50">
                    {[
                      ...(selectedDetail.analyzer_contributions ?? []),
                      ...(selectedDetail.strategy_contributions ?? []).slice(0, 12),
                    ].map((row, rIdx) => (
                      <tr key={`${row.name}-${rIdx}`}>
                        <td className="py-0.5 text-slate-200">{row.name}</td>
                        <td className="py-0.5 text-slate-300">{row.result ?? "--"}</td>
                        <td className="py-0.5 text-cyan-300">{row.direction ?? "--"}</td>
                        <td className="py-0.5">{row.score ?? "--"}</td>
                        <td className="py-0.5 text-emerald-300">{row.data_status ?? "VALID"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
          )
        )}

        {/* Unified Multi-Market Signals (Crypto + Forex + MT5 Lifecycle) */}
        <div className="space-y-2 rounded border border-slate-800 bg-[#0b101b] p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="font-semibold text-cyan-300">
                Unified Multi-Market Lifecycle Signals ({unifiedSignals.length})
              </div>
              <div className="text-[10px] text-slate-400">
                Shared by Best Trade Opportunity & Autonomous Controller. External feeds remain DATA_ONLY; M18 Risk Firewall mandatory.
              </div>
            </div>
            <button
              type="button"
              disabled={generatingUnified}
              onClick={() => void handleGenerateUnified()}
              className="rounded border border-cyan-500/40 bg-cyan-500/15 px-3 py-1 text-[11px] text-cyan-300 hover:bg-cyan-500/25 disabled:opacity-50"
            >
              {generatingUnified ? "Generating..." : "Refresh Unified Signals"}
            </button>
          </div>
          <div className="max-h-64 overflow-auto">
            <table className="w-full text-left text-[11px]">
              <thead className="border-b border-slate-800 text-slate-500">
                <tr>
                  <th className="py-1">Symbol</th>
                  <th className="py-1">Market</th>
                  <th className="py-1">Dir / State</th>
                  <th className="py-1">Patterns</th>
                  <th className="py-1">MTF</th>
                  <th className="py-1">Ref Entry / SL / TP</th>
                  <th className="py-1">Cal.</th>
                  <th className="py-1">Notes</th>
                  <th className="py-1">Chart</th>
                </tr>
              </thead>
              <tbody>
                {unifiedSignals.map((s) => (
                  <tr key={s.signal_id} className="border-b border-slate-800/50">
                    <td className="py-1.5 font-semibold text-slate-100">{s.instrument}</td>
                    <td className="py-1.5 text-slate-400">{s.market}</td>
                    <td className="py-1.5">
                      <span className={s.direction === "BUY" ? "font-bold text-emerald-400" : s.direction === "SELL" ? "font-bold text-rose-400" : "font-bold text-amber-300"}>
                        {s.final_decision}
                      </span>{" "}
                      <span className="text-[10px] text-slate-400">({s.lifecycle_state})</span>
                    </td>
                    <td className="max-w-[160px] truncate py-1.5 text-slate-300">{s.detected_patterns.join(", ") || "—"}</td>
                    <td className="py-1.5 text-cyan-300">{s.mtf_agreement}</td>
                    <td className="py-1.5 text-slate-300">{s.entry_ref ?? "—"} / {s.sl_ref ?? "—"} / {s.tp_ref ?? "—"}</td>
                    <td className="py-1.5 text-slate-500">{s.calibration_status}</td>
                    <td className="max-w-[200px] truncate py-1.5 text-slate-400">{s.rejection_reasons[0] ?? "—"}</td>
                    <td className="py-1.5">
                      <Link
                        href={`/trading?symbol=${encodeURIComponent(s.instrument)}&provider=${encodeURIComponent(s.provider)}&market=${encodeURIComponent(s.market)}&timeframe=${encodeURIComponent(s.timeframe)}&loadPatterns=1`}
                        className="rounded border border-cyan-500/40 bg-cyan-500/10 px-2 py-0.5 text-[10px] text-cyan-300 hover:bg-cyan-500/20"
                      >
                        Chart
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {/* Scan History */}
        <div className="rounded border border-slate-800 bg-[#0b101b] p-3">
          <div className="mb-2 font-semibold text-slate-200">Scan History ({history.length})</div>
          <div className="max-h-36 overflow-auto text-[11px]">
            {history.map((h) => (
              <div
                key={h.scan_id}
                onClick={async () => {
                  const r = await fetch(`${baseUrl}/api/v1/opportunities/scan/${h.scan_id}`);
                  if (r.ok) setScan(await r.json());
                }}
                className="flex cursor-pointer items-center justify-between border-b border-slate-800/50 py-1 hover:bg-slate-900/60"
              >
                <span>
                  {h.scan_id} · {h.timestamp_utc}
                </span>
                <span>
                  Discovered {h.total_discovered} | Scanned {h.total_scanned} | Eligible{" "}
                  {h.eligible_count} | Best: <strong>{h.best_symbol ?? "NO TRADE"}</strong> (
                  {h.best_signal})
                </span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </TerminalShell>
  );
}
