"use client";

import { useCallback, useEffect, useState } from "react";
import { Activity, BarChart3, FlaskConical, RefreshCw, ShieldAlert, TrendingUp } from "lucide-react";
import { GlobalMarketSelector } from "@/components/GlobalMarketSelector";
import { PnLValue, SemanticValue } from "@/components/SemanticValue";
import { StatusBadge } from "@/components/StatusBadge";
import { TerminalShell } from "@/components/TerminalShell";
import { getApiBaseUrl } from "@/lib/api";
import { usePageMarketSelection } from "@/lib/marketRegistry";
import { useSystemStatus } from "@/lib/useSystemStatus";

interface QuantDashboardData {
  strict_separation: {
    BACKTEST: { runs_count: number };
    SHADOW: { tournaments_count: number };
    PAPER: { closed_trades: number; net_pnl: number };
    MT5_DEMO: { closed_trades: number; net_pnl: number };
  };
  edge_discoveries: Array<{
    edge_id: string;
    symbol: string;
    timeframe: string;
    strategy_id: string;
    total_trades: number;
    win_rate_pct: number;
    win_rate_ci_95: [number, number];
    net_expectancy: number;
    profit_factor: number;
    max_drawdown_pct: number;
    stressed_net_expectancy: number;
    cost_sensitivity_pct: number;
    validation_status: string;
    rejection_reason: string;
  }>;
  cv_validations: Array<{
    validation_id: string;
    symbol: string;
    timeframe: string;
    strategy_id: string;
    overall_oos_trades: number;
    overall_oos_expectancy: number;
    overall_oos_pf: number;
    passed_validation: boolean;
    rejection_reasons: string[];
    cost_stress_results: Array<{
      cost_multiplier: number;
      trades: number;
      net_profit: number;
      profit_factor: number;
      expectancy: number;
    }>;
  }>;
  portfolio_optimization: {
    allocation_method: string;
    strategies_evaluated: number;
    weights: Array<{
      strategy_id: string;
      raw_weight: number;
      capped_weight: number;
      risk_contribution_pct: number;
      expectancy: number;
      max_drawdown_pct: number;
      avg_correlation: number;
    }>;
    correlation_pairs: Array<{ strategy_a: string; strategy_b: string; correlation: number }>;
    concentration_warnings: string[];
  };
  execution_intelligence: {
    account_mode: string;
    total_orders_analyzed: number;
    avg_slippage_points: number;
    max_slippage_points: number;
    rejection_rate_pct: number;
    partial_fill_count: number;
    filling_mode_distribution: Record<string, number>;
    symbol_stats: Array<{ symbol: string; orders: number; avg_slippage: number; rejections: number }>;
  };
  drift_monitoring: {
    monitored_count: number;
    suspended_strategies: string[];
    items: Array<{
      strategy_id: string;
      sample_size: number;
      recent_expectancy: number;
      baseline_expectancy: number;
      recent_losing_streak: number;
      drift_status: string;
      suspended: boolean;
      reason: string;
    }>;
  };
  shadow_tournaments: Array<{
    tournament_id: string;
    symbol: string;
    timeframe: string;
    bars_used: number;
    cost_model: string;
    entries: Array<{
      rank: number;
      strategy_id: string;
      trades: number;
      win_rate_pct: number;
      net_expectancy: number;
      profit_factor: number;
      max_drawdown_pct: number;
      eligible_for_demo_promotion: boolean;
      reason: string;
    }>;
  }>;
  session_intelligence: {
    sessions: Array<{ session: string; trades: number; net_pnl: number; win_rate_pct: number }>;
    day_of_week: Array<{ day: string; trades: number; net_pnl: number }>;
  };
  trade_attribution: Array<{
    trade_id: string;
    symbol: string;
    strategy_id: string;
    regime: string;
    session: string;
    net_pnl: number;
    execution_cost_total: number;
    attribution_summary: string;
  }>;
}

interface RiskOfRuinRes {
  seed: number;
  simulations: number;
  trades_horizon: number;
  data_basis: string;
  prob_dd_5pct: number;
  prob_dd_10pct: number;
  prob_dd_20pct: number;
  prob_ruin_30pct: number;
  expected_max_losing_streak: number;
  median_recovery_trades: number;
  shocked_prob_dd_20pct: number;
  limitations: string[];
}

export default function QuantResearchPage() {
  const { data: statusData, error: statusError } = useSystemStatus();
  const baseUrl = getApiBaseUrl();

  const [tab, setTab] = useState<"edge" | "cv" | "portfolio" | "ruin" | "drift" | "execution" | "pipeline">("edge");
  const [dash, setDash] = useState<QuantDashboardData | null>(null);
  const [ruin, setRuin] = useState<RiskOfRuinRes | null>(null);
  const [pipeData, setPipeData] = useState<{
    dq?: Record<string, unknown>;
    regime?: Record<string, unknown>;
    meta?: Record<string, unknown>;
    ablation?: Record<string, unknown>;
    parity?: Record<string, unknown>;
    libs?: { libraries?: Array<Record<string, unknown>> };
    qs?: Record<string, unknown>;
    vbt?: Record<string, unknown>;
  } | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  const [cvSym, setCvSym] = usePageMarketSelection("quant_research");
  const [cvTf, setCvTf] = useState("H1");
  const [cvStrat, setCvStrat] = useState("TF_01");
  const [ruinSeed, setRuinSeed] = useState(42);
  const [ruinRiskPct, setRuinRiskPct] = useState(1.0);

  const loadDashboard = useCallback(async () => {
    try {
      const r = await fetch(`${baseUrl}/api/v1/quant/dashboard`, { cache: "no-store" });
      if (r.ok) setDash(await r.json());
    } catch {
      // handled by status banner
    }
  }, [baseUrl]);

  useEffect(() => {
    void loadDashboard();
  }, [loadDashboard]);

  async function runEdgeDiscovery() {
    setBusy(true);
    setMsg("Running Edge Discovery across symbols & timeframes...");
    try {
      const r = await fetch(`${baseUrl}/api/v1/quant/edge-discovery`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          symbols: ["EURUSD", "GBPUSD"],
          timeframes: ["M15", "H1"],
          strategy_ids: ["TF_01", "MR_01", "BR_01"],
        }),
      });
      if (r.ok) {
        const d = await r.json();
        setMsg(`Edge Discovery complete: tested=${d.total_tested}, validated=${d.validated_count}, rejected=${d.rejected_count}`);
        await loadDashboard();
      }
    } finally {
      setBusy(false);
    }
  }

  async function runPurgedCV() {
    setBusy(true);
    setMsg(`Running Purged Walk-Forward CV for ${cvStrat} on ${cvSym} (${cvTf})...`);
    try {
      const r = await fetch(`${baseUrl}/api/v1/quant/purged-cv`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ symbol: cvSym, timeframe: cvTf, strategy_id: cvStrat }),
      });
      if (r.ok) {
        const d = await r.json();
        setMsg(`Purged CV ${d.passed_validation ? "PASSED" : "REJECTED"} (OOS PF=${d.overall_oos_pf}, Exp=${d.overall_oos_expectancy})`);
        await loadDashboard();
      }
    } finally {
      setBusy(false);
    }
  }

  async function runShadowTournament() {
    setBusy(true);
    setMsg(`Running Shadow Tournament on ${cvSym} (${cvTf})...`);
    try {
      const r = await fetch(`${baseUrl}/api/v1/quant/shadow-tournament`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ symbol: cvSym, timeframe: cvTf }),
      });
      if (r.ok) {
        setMsg("Shadow Tournament complete (parallel identical-cost evaluation).");
        await loadDashboard();
      }
    } finally {
      setBusy(false);
    }
  }

  async function runRiskOfRuin() {
    setBusy(true);
    try {
      const r = await fetch(`${baseUrl}/api/v1/quant/risk-of-ruin`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ seed: ruinSeed, risk_per_trade_pct: ruinRiskPct, simulations: 1000 }),
      });
      if (r.ok) setRuin(await r.json());
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    if (tab === "ruin" && !ruin) {
      void runRiskOfRuin();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab]);

  return (
    <TerminalShell statusData={statusData} backendError={statusError}>
      <div className="space-y-4 font-mono text-xs">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-3">
          <div>
            <h1 className="text-lg font-semibold text-slate-100">
              Quantitative Edge Discovery &amp; Profitability Research Lab
            </h1>
            <p className="text-[11px] text-slate-400">
              Purged Walk-Forward CV • Cost Stress Testing • Portfolio Risk Parity • Drift &amp; Shadow Tournament
            </p>
          </div>
          <button
            type="button"
            onClick={() => void loadDashboard()}
            className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-900 px-2.5 py-1 text-slate-200 hover:bg-slate-800"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </button>
        </div>

        {/* Strict Environment Separation Banner */}
        {dash && (
          <div className="grid gap-2 sm:grid-cols-4">
            <div className="rounded border border-slate-800 bg-[#0d131f] p-2.5">
              <div className="text-[10px] text-slate-400">BACKTEST (ISOLATED)</div>
              <div className="mt-0.5 font-semibold text-slate-100">{dash.strict_separation.BACKTEST.runs_count} Cached Runs</div>
            </div>
            <div className="rounded border border-slate-800 bg-[#0d131f] p-2.5">
              <div className="text-[10px] text-slate-400">SHADOW TOURNAMENTS</div>
              <div className="mt-0.5 font-semibold text-cyan-300">{dash.strict_separation.SHADOW.tournaments_count} Runs</div>
            </div>
            <div className="rounded border border-slate-800 bg-[#0d131f] p-2.5">
              <div className="text-[10px] text-slate-400">PAPER (VIRTUAL)</div>
              <div className="mt-0.5 font-semibold text-slate-100">
                {dash.strict_separation.PAPER.closed_trades} Trades (<PnLValue value={dash.strict_separation.PAPER.net_pnl} currency="$" />)
              </div>
            </div>
            <div className="rounded border border-emerald-500/30 bg-[#0d131f] p-2.5">
              <div className="text-[10px] text-emerald-300">MT5 DEMO (FORWARD)</div>
              <div className="mt-0.5 font-semibold text-slate-100">
                {dash.strict_separation.MT5_DEMO.closed_trades} Trades (<PnLValue value={dash.strict_separation.MT5_DEMO.net_pnl} currency="$" />)
              </div>
            </div>
          </div>
        )}

        {msg && (
          <div className="rounded border border-cyan-500/30 bg-cyan-500/10 px-3 py-1.5 text-[11px] text-cyan-200">
            {msg}
          </div>
        )}

        {/* Tabs */}
        <div className="flex flex-wrap gap-1 border-b border-slate-800 pb-2">
          {[
            { id: "edge", label: "Edge Discovery", icon: FlaskConical },
            { id: "cv", label: "Purged Walk-Forward CV", icon: BarChart3 },
            { id: "portfolio", label: "Portfolio & Correlation", icon: TrendingUp },
            { id: "ruin", label: "Risk-of-Ruin & Shock", icon: ShieldAlert },
            { id: "drift", label: "Drift & Shadow Tournament", icon: Activity },
            { id: "execution", label: "Execution, Sessions & Attribution", icon: BarChart3 },
            { id: "pipeline", label: "Regime, Meta-Label & Ablation", icon: FlaskConical },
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

        {/* TAB 1: EDGE DISCOVERY */}
        {tab === "pipeline" && (
          <div className="space-y-3 terminal-enter">
            <div className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-800 bg-[#0b101b] p-3">
              <div className="flex flex-wrap items-center gap-2">
                <input
                  value={cvSym}
                  onChange={(e) => setCvSym(e.target.value.toUpperCase())}
                  className="w-24 rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-200"
                  placeholder="Symbol"
                />
                <select
                  value={cvTf}
                  onChange={(e) => setCvTf(e.target.value)}
                  className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-200"
                >
                  <option value="M15">M15</option>
                  <option value="H1">H1</option>
                  <option value="H4">H4</option>
                </select>
                <span className="text-[11px] text-slate-400">
                  Data Quality &amp; Leakage Gate + Regime + Meta-Label Calibration + Entry-Filter Ablation
                </span>
              </div>
              <button
                type="button"
                disabled={busy}
                onClick={async () => {
                  setBusy(true);
                  setMsg(null);
                  try {
                    const [dqR, regR, metaR, ablR, parR, libR, qsR, vbtR] = await Promise.all([
                      fetch(`${baseUrl}/api/v1/quant/data-quality/${cvSym}?timeframe=${cvTf}`),
                      fetch(`${baseUrl}/api/v1/quant/regime/${cvSym}?timeframe=${cvTf}`),
                      fetch(`${baseUrl}/api/v1/quant/meta-label/evaluate?symbol=${cvSym}&timeframe=${cvTf}&strategy_id=${cvStrat}`, { method: "POST" }),
                      fetch(`${baseUrl}/api/v1/quant/ablation?symbol=${cvSym}&timeframe=${cvTf}`, { method: "POST" }),
                      fetch(`${baseUrl}/api/v1/quant/indicator-parity/${cvSym}?timeframe=${cvTf}`),
                      fetch(`${baseUrl}/api/v1/quant/libraries`),
                      fetch(`${baseUrl}/api/v1/quant/quantstats?account_mode=MT5_DEMO`),
                      fetch(`${baseUrl}/api/v1/quant/vectorbt-research?symbol=${cvSym}&timeframe=${cvTf}`, { method: "POST" }),
                    ]);
                    setPipeData({
                      dq: dqR.ok ? await dqR.json() : undefined,
                      regime: regR.ok ? await regR.json() : undefined,
                      meta: metaR.ok ? await metaR.json() : undefined,
                      ablation: ablR.ok ? await ablR.json() : undefined,
                      parity: parR.ok ? await parR.json() : undefined,
                      libs: libR.ok ? await libR.json() : undefined,
                      qs: qsR.ok ? await qsR.json() : undefined,
                      vbt: vbtR.ok ? await vbtR.json() : undefined,
                    });
                    setMsg(`Quant pipeline audit completed for ${cvSym} ${cvTf}`);
                  } finally {
                    setBusy(false);
                  }
                }}
                className="rounded bg-cyan-600 px-3 py-1 font-semibold text-white hover:bg-cyan-500 disabled:opacity-50"
              >
                Run Full Pipeline Audit
              </button>
            </div>

            {pipeData && (
              <div className="grid gap-3 lg:grid-cols-2">
                <div className="rounded border border-slate-800 bg-[#0d131f] p-3 text-[11px]">
                  <div className="mb-1.5 font-semibold text-cyan-300">Data Quality &amp; Leakage Gate</div>
                  <div className="space-y-1 text-slate-300">
                    <div>
                      Valid: <SemanticValue kind={pipeData.dq?.is_valid ? "profit" : "loss"}>{String(pipeData.dq?.is_valid ?? false)}</SemanticValue> | Bars: {String(pipeData.dq?.total_bars ?? 0)}
                    </div>
                    <div>
                      PIT Feature Leakage Test:{" "}
                      <SemanticValue kind={pipeData.dq?.feature_leakage_test_passed ? "profit" : "loss"}>
                        {pipeData.dq?.feature_leakage_test_passed ? "PASSED (Zero Future Leakage)" : "FAILED / NOT RUN"}
                      </SemanticValue>
                    </div>
                    <div className="text-slate-400">
                      Duplicates: {String(pipeData.dq?.duplicate_timestamps ?? 0)} | Invalid OHLC: {String(pipeData.dq?.invalid_ohlc_bars ?? 0)} | Gaps: {String(pipeData.dq?.missing_candle_gaps ?? 0)}
                    </div>
                  </div>
                </div>

                <div className="rounded border border-slate-800 bg-[#0d131f] p-3 text-[11px]">
                  <div className="mb-1.5 font-semibold text-cyan-300">Market Regime &amp; GMM Challenger</div>
                  <div className="space-y-1 text-slate-300">
                    <div>
                      Regime: <SemanticValue kind="info" className="font-bold">{String(pipeData.regime?.regime ?? "UNCERTAIN")}</SemanticValue> (Conf: {String(pipeData.regime?.confidence ?? 0)})
                    </div>
                    <div>
                      ADX: {String(pipeData.regime?.adx ?? 0)} | ATR Pct: {String(pipeData.regime?.atr_percentile ?? 0)} | Stability: {String(pipeData.regime?.state_stability ?? 0)}
                    </div>
                    <div className="text-slate-400">
                      Challenger: {String(pipeData.regime?.challenger_model ?? "none")} (Promoted: {String(pipeData.regime?.challenger_promoted ?? false)})
                    </div>
                  </div>
                </div>

                {pipeData.parity && (
                  <div className="rounded border border-slate-800 bg-[#0d131f] p-3 text-[11px]">
                    <div className="mb-1.5 font-semibold text-cyan-300">TA-Lib &amp; Pandas-TA Parity Gate</div>
                    <div className="text-slate-300">
                      Status: <SemanticValue kind={pipeData.parity.status === "PASSED" ? "profit" : "warning"}>{String(pipeData.parity.status ?? "UNKNOWN")}</SemanticValue> | Bars: {String(pipeData.parity.bars ?? 0)}
                    </div>
                    <div className="mt-1 space-y-0.5 text-slate-400">
                      {(Array.isArray(pipeData.parity.checks) ? pipeData.parity.checks : []).map((c: Record<string, unknown>, idx: number) => (
                        <div key={idx}>
                          {String(c.indicator)}: MAE={String(c.mae)} (<SemanticValue kind={c.parity_ok ? "profit" : "loss"}>{c.parity_ok ? "OK" : "FAIL"}</SemanticValue>)
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {pipeData.vbt && (
                  <div className="rounded border border-slate-800 bg-[#0d131f] p-3 text-[11px]">
                    <div className="mb-1.5 font-semibold text-cyan-300">QuantStats &amp; VectorBT Research Challenger</div>
                    <div className="text-slate-300">
                      VectorBT ({String(pipeData.vbt.status ?? "--")}): Trades={String(pipeData.vbt.total_trades ?? 0)} | Return=<PnLValue value={Number(pipeData.vbt.total_return_pct ?? 0)} isPercent /> | PF={String(pipeData.vbt.profit_factor ?? 0)}
                    </div>
                    {pipeData.qs && (
                      <div className="mt-1 text-slate-400">
                        QuantStats MT5_DEMO ({String(pipeData.qs.status ?? "--")}): Sharpe={String(pipeData.qs.sharpe ?? "--")} | Sortino={String(pipeData.qs.sortino ?? "--")} | MaxDD={String(pipeData.qs.max_drawdown_pct ?? "--")}%
                      </div>
                    )}
                  </div>
                )}

                {pipeData.libs?.libraries && (
                  <div className="rounded border border-slate-800 bg-[#0d131f] p-3 text-[11px] lg:col-span-2">
                    <div className="mb-1.5 font-semibold text-cyan-300">Verifiable Quantitative Library Manifest</div>
                    <div className="overflow-x-auto">
                      <table className="w-full text-left">
                        <thead className="border-b border-slate-800 text-slate-400">
                          <tr><th className="py-1">Library</th><th>Version</th><th>Status</th><th>License</th><th>Usage</th></tr>
                        </thead>
                        <tbody className="divide-y divide-slate-800/60">
                          {pipeData.libs.libraries.map((lib) => (
                            <tr key={String(lib.name)}>
                              <td className="py-1 font-semibold text-slate-200">{String(lib.name)}</td>
                              <td>{String(lib.version)}</td>
                              <td>
                                <SemanticValue kind={lib.integration_status === "INTEGRATED" ? "profit" : lib.integration_status === "RESEARCH_ONLY" ? "info" : "warning"}>
                                  {String(lib.integration_status)}
                                </SemanticValue>
                              </td>
                              <td className="text-slate-400">{String(lib.license)}</td>
                              <td className="text-slate-400">{String(lib.usage_location)}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        )}

        {tab === "edge" && (
          <div className="space-y-3 terminal-enter">
            <div className="flex items-center justify-between rounded border border-slate-800 bg-[#0b101b] p-3">
              <span className="text-slate-300">
                Scan EURUSD/GBPUSD (M15/H1) across TF_01, MR_01, BR_01 with 1.5x spread stress test
              </span>
              <button
                type="button"
                disabled={busy}
                onClick={() => void runEdgeDiscovery()}
                className="rounded bg-cyan-600 px-3 py-1 font-semibold text-white hover:bg-cyan-500 disabled:opacity-50"
              >
                Run Edge Discovery
              </button>
            </div>
            <div className="overflow-x-auto rounded border border-slate-800 bg-[#0d131f] p-3">
              <table className="w-full text-left text-[11px]">
                <thead className="border-b border-slate-800 text-slate-400">
                  <tr>
                    <th className="py-1">Symbol / TF</th>
                    <th>Strategy</th>
                    <th>Trades</th>
                    <th>Win% (95% CI)</th>
                    <th>Net Exp</th>
                    <th>PF</th>
                    <th>Stressed Exp</th>
                    <th>Status</th>
                    <th>Reason</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60">
                  {(dash?.edge_discoveries ?? []).length === 0 ? (
                    <tr><td colSpan={9} className="py-4 text-center text-slate-500">Click &quot;Run Edge Discovery&quot; to evaluate historical candidates.</td></tr>
                  ) : (
                    (dash?.edge_discoveries ?? []).map((e) => (
                      <tr key={e.edge_id}>
                        <td className="py-1 text-slate-200">{e.symbol} · {e.timeframe}</td>
                        <td className="text-cyan-300">{e.strategy_id}</td>
                        <td>{e.total_trades}</td>
                        <td>{e.win_rate_pct}% ({e.win_rate_ci_95[0]}–{e.win_rate_ci_95[1]}%)</td>
                        <td className={e.net_expectancy >= 0 ? "text-emerald-300" : "text-rose-300"}>{e.net_expectancy}</td>
                        <td>{e.profit_factor}</td>
                        <td>{e.stressed_net_expectancy}</td>
                        <td><StatusBadge status={e.validation_status === "CANDIDATE_VALIDATED" ? "approved" : "rejected"} /></td>
                        <td className="text-slate-400">{e.rejection_reason || "Passed"}</td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {/* TAB 2: PURGED WALK-FORWARD CV */}
        {tab === "cv" && (
          <div className="space-y-3 terminal-enter">
            <div className="flex flex-wrap items-center gap-2 rounded border border-slate-800 bg-[#0b101b] p-3">
              <GlobalMarketSelector
                mode="single"
                value={cvSym}
                onChange={(sym) => setCvSym(sym)}
                compact
                className="w-44"
                testId="quant-market-selector"
              />
              <select value={cvTf} onChange={(e) => setCvTf(e.target.value)} className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100">
                <option value="M15">M15</option>
                <option value="H1">H1</option>
                <option value="H4">H4</option>
              </select>
              <input value={cvStrat} onChange={(e) => setCvStrat(e.target.value.toUpperCase())} className="w-24 rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100" />
              <button type="button" disabled={busy} onClick={() => void runPurgedCV()} className="rounded bg-cyan-600 px-3 py-1 font-semibold text-white hover:bg-cyan-500">
                Run Purged CV (Embargo=10)
              </button>
            </div>
            <div className="space-y-2">
              {(dash?.cv_validations ?? []).map((cv) => (
                <div key={cv.validation_id} className="rounded border border-slate-800 bg-[#0d131f] p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <strong className="text-slate-100">
                      {cv.strategy_id} on {cv.symbol} ({cv.timeframe}) — OOS Trades: {cv.overall_oos_trades}, OOS PF: {cv.overall_oos_pf}, Exp: {cv.overall_oos_expectancy}
                    </strong>
                    <StatusBadge status={cv.passed_validation ? "approved" : "rejected"} />
                  </div>
                  {cv.rejection_reasons.length > 0 && (
                    <div className="mt-1 text-rose-300">Rejected: {cv.rejection_reasons.join("; ")}</div>
                  )}
                  <div className="mt-2 flex flex-wrap gap-3 text-[11px] text-slate-300">
                    {cv.cost_stress_results.map((cs) => (
                      <span key={cs.cost_multiplier} className="rounded bg-[#090d16] px-2 py-1">
                        {cs.cost_multiplier}x Cost: Net ${cs.net_profit} (PF {cs.profit_factor})
                      </span>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* TAB 3: PORTFOLIO OPTIMIZER & CORRELATION */}
        {tab === "portfolio" && dash && (
          <div className="space-y-3 terminal-enter">
            {dash.portfolio_optimization.concentration_warnings.length > 0 && (
              <div className="rounded border border-amber-500/40 bg-amber-500/10 p-2.5 text-amber-200">
                {dash.portfolio_optimization.concentration_warnings.join(" | ")}
              </div>
            )}
            <div className="overflow-x-auto rounded border border-slate-800 bg-[#0d131f] p-3">
              <div className="mb-2 font-semibold text-slate-200">
                Multi-Strategy Capped Risk Allocation ({dash.portfolio_optimization.allocation_method})
              </div>
              <table className="w-full text-left text-[11px]">
                <thead className="border-b border-slate-800 text-slate-400">
                  <tr><th className="py-1">Strategy</th><th>Capped Weight</th><th>Risk Contrib %</th><th>Expectancy</th><th>Max DD %</th><th>Avg Corr</th></tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60">
                  {dash.portfolio_optimization.weights.map((w) => (
                    <tr key={w.strategy_id}>
                      <td className="py-1 font-semibold text-cyan-300">{w.strategy_id}</td>
                      <td>{w.capped_weight}</td>
                      <td>{w.risk_contribution_pct}%</td>
                      <td>{w.expectancy}</td>
                      <td>{w.max_drawdown_pct}%</td>
                      <td>{w.avg_correlation}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {/* TAB 4: RISK-OF-RUIN & SHOCK */}
        {tab === "ruin" && (
          <div className="space-y-3 terminal-enter">
            <div className="flex flex-wrap items-center gap-3 rounded border border-slate-800 bg-[#0b101b] p-3">
              <label className="text-slate-400">Seed: <input type="number" value={ruinSeed} onChange={(e) => setRuinSeed(Number(e.target.value))} className="ml-1 w-20 rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100" /></label>
              <label className="text-slate-400">Risk/Trade %: <input type="number" step="0.1" value={ruinRiskPct} onChange={(e) => setRuinRiskPct(Number(e.target.value))} className="ml-1 w-20 rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100" /></label>
              <button type="button" disabled={busy} onClick={() => void runRiskOfRuin()} className="rounded bg-cyan-600 px-3 py-1 font-semibold text-white hover:bg-cyan-500">
                Simulate Risk-of-Ruin
              </button>
            </div>
            {ruin && (
              <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-4 rounded border border-slate-800 bg-[#0d131f] p-4">
                <div><span className="text-slate-400">Data Basis</span><div className="font-semibold text-cyan-300">{ruin.data_basis}</div></div>
                <div><span className="text-slate-400">P(DD ≥ 5% / 10%)</span><div className="font-semibold text-slate-100">{ruin.prob_dd_5pct}% / {ruin.prob_dd_10pct}%</div></div>
                <div><span className="text-slate-400">P(DD ≥ 20% / Ruin 30%)</span><div className="font-semibold text-rose-300">{ruin.prob_dd_20pct}% / {ruin.prob_ruin_30pct}%</div></div>
                <div><span className="text-slate-400">Shocked P(DD ≥ 20%)</span><div className="font-semibold text-amber-300">{ruin.shocked_prob_dd_20pct}%</div></div>
                <div><span className="text-slate-400">Expected Max Losing Streak</span><div className="font-semibold text-slate-100">{ruin.expected_max_losing_streak} trades</div></div>
                <div><span className="text-slate-400">Median Recovery Time</span><div className="font-semibold text-slate-100">{ruin.median_recovery_trades} trades</div></div>
              </div>
            )}
          </div>
        )}

        {/* TAB 5: DRIFT & SHADOW TOURNAMENT */}
        {tab === "drift" && (
          <div className="space-y-4 terminal-enter">
            <div className="rounded border border-slate-800 bg-[#0d131f] p-3">
              <div className="mb-2 flex items-center justify-between">
                <strong className="text-slate-200">Strategy Drift Detection &amp; Suspension ({dash?.drift_monitoring.monitored_count ?? 0})</strong>
                <button type="button" onClick={() => void runShadowTournament()} className="rounded bg-cyan-600 px-3 py-1 font-semibold text-white hover:bg-cyan-500">
                  Run Shadow Tournament ({cvSym} {cvTf})
                </button>
              </div>
              <div className="space-y-1.5">
                {(dash?.drift_monitoring.items ?? []).map((d) => (
                  <div key={d.strategy_id} className="flex flex-wrap items-center justify-between rounded bg-[#090d16] px-3 py-2">
                    <div>
                      <strong className="text-slate-200">{d.strategy_id}</strong> (n={d.sample_size}, recExp=${d.recent_expectancy}, streak={d.recent_losing_streak})
                      {d.reason && <span className="ml-2 text-amber-300">{d.reason}</span>}
                    </div>
                    <StatusBadge status={d.drift_status} />
                  </div>
                ))}
              </div>
            </div>

            {(dash?.shadow_tournaments ?? []).map((trn) => (
              <div key={trn.tournament_id} className="rounded border border-slate-800 bg-[#0d131f] p-3">
                <div className="mb-2 font-semibold text-cyan-300">
                  Shadow Tournament: {trn.symbol} ({trn.timeframe}) · {trn.cost_model}
                </div>
                <table className="w-full text-left text-[11px]">
                  <thead className="border-b border-slate-800 text-slate-400">
                    <tr><th className="py-1">Rank</th><th>Strategy</th><th>Trades</th><th>Win%</th><th>Net Exp</th><th>PF</th><th>MaxDD</th><th>DEMO Eligible</th></tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/60">
                    {trn.entries.map((e) => (
                      <tr key={e.strategy_id}>
                        <td className="py-1">#{e.rank}</td>
                        <td className="text-slate-200">{e.strategy_id}</td>
                        <td>{e.trades}</td>
                        <td>{e.win_rate_pct}%</td>
                        <td>{e.net_expectancy}</td>
                        <td>{e.profit_factor}</td>
                        <td>{e.max_drawdown_pct}%</td>
                        <td><StatusBadge status={e.eligible_for_demo_promotion ? "approved" : "rejected"} /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ))}
          </div>
        )}

        {/* TAB 6: EXECUTION, SESSIONS & ATTRIBUTION */}
        {tab === "execution" && dash && (
          <div className="grid gap-4 lg:grid-cols-2 terminal-enter">
            <div className="rounded border border-slate-800 bg-[#0d131f] p-3">
              <div className="mb-2 font-semibold text-slate-200">
                Execution Intelligence ({dash.execution_intelligence.total_orders_analyzed} Orders)
              </div>
              <div className="grid grid-cols-2 gap-2 text-[11px] text-slate-300">
                <div>Avg Slippage: <strong>{dash.execution_intelligence.avg_slippage_points} pts</strong></div>
                <div>Max Slippage: <strong>{dash.execution_intelligence.max_slippage_points} pts</strong></div>
                <div>Rejection Rate: <strong>{dash.execution_intelligence.rejection_rate_pct}%</strong></div>
                <div>Partial Fills: <strong>{dash.execution_intelligence.partial_fill_count}</strong></div>
              </div>
            </div>
            <div className="rounded border border-slate-800 bg-[#0d131f] p-3">
              <div className="mb-2 font-semibold text-slate-200">Session Performance (UTC)</div>
              <div className="space-y-1 text-[11px]">
                {dash.session_intelligence.sessions.map((s) => (
                  <div key={s.session} className="flex justify-between rounded bg-[#090d16] px-2 py-1">
                    <span className="text-slate-200">{s.session} ({s.trades} trades)</span>
                    <span className={s.net_pnl >= 0 ? "text-emerald-300" : "text-rose-300"}>${s.net_pnl} ({s.win_rate_pct}%)</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}
      </div>
    </TerminalShell>
  );
}
