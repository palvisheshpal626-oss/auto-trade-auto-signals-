"use client";

import { useCallback, useEffect, useState } from "react";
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

interface ParameterSpec {
  name: string;
  param_type: string;
  low?: number | null;
  high?: number | null;
  step?: number | null;
  default_value?: unknown;
  target: string;
}

interface SearchSpaceSchema {
  strategy_id: string;
  strategy_version: string;
  category: string;
  parameters: ParameterSpec[];
  constraints: string[];
}

interface TrialRecord {
  trial_id: string;
  trial_number: number;
  status: string;
  parameters: Record<string, unknown>;
  objective_values: number[];
  duration_ms: number;
  failure_reason?: string | null;
  val_metrics?: {
    sharpe_ratio: number;
    profit_factor: number;
    max_drawdown_pct: number;
    net_profit: number;
    total_trades: number;
  } | null;
}

interface CandidateVersion {
  candidate_id: string;
  study_id: string;
  trial_id: string;
  strategy_id: string;
  original_version: string;
  optimized_version: string;
  original_parameters: Record<string, unknown>;
  optimized_parameters: Record<string, unknown>;
  parameter_diff: Record<string, { original: unknown; optimized: unknown }>;
  status: string;
  live_eligible: boolean;
  oos_metrics?: {
    net_profit: number;
    win_rate: number;
    profit_factor: number;
    sharpe_ratio: number;
    max_drawdown_pct: number;
    total_trades: number;
  } | null;
  overfitting_report?: {
    risk_score: number;
    is_high_risk: boolean;
    flags: string[];
  } | null;
  stability_report?: {
    stability_score: number;
    is_unstable: boolean;
    warnings: string[];
    neighbourhood: {
      parameter_name: string;
      parameter_value: unknown;
      delta_label: string;
      oos_sharpe: number;
      oos_profit_factor: number;
      oos_net_profit: number;
    }[];
  } | null;
}

interface StudyResult {
  study_id: string;
  study_name: string;
  status: string;
  status_reason?: string | null;
  sampler_used: string;
  sampler_reason: string;
  dataset_range?: string | null;
  completed_trials: number;
  pruned_trials: number;
  failed_trials: number;
  best_trial_id?: string | null;
  pareto_trial_ids: string[];
  trials: TrialRecord[];
  walk_forward_folds: {
    fold_index: number;
    train_bars: number;
    test_bars: number;
    in_sample_metrics: { net_profit: number; profit_factor: number };
    out_of_sample_metrics: { net_profit: number; profit_factor: number };
    degradation_ratio: number;
  }[];
  best_candidate?: CandidateVersion | null;
  elapsed_ms: number;
  config: {
    strategy_id: string;
    symbol: string;
    timeframe: string;
    objectives: string[];
  };
}

interface Overview {
  optuna_version: string;
  total_studies: number;
  running_studies: number;
  completed_studies: number;
  failed_studies: number;
  strategies_optimized: number;
  total_trials: number;
  validated_candidates: number;
  unstable_candidates: number;
}

export default function OptimizerPage() {
  const [statusData, setStatusData] = useState<SystemStatusResponse | null>(null);
  const [backendError, setBackendError] = useState<string | null>(null);

  const [overview, setOverview] = useState<Overview | null>(null);
  const [strategies, setStrategies] = useState<StrategyMeta[]>([]);
  const [studies, setStudies] = useState<StudyResult[]>([]);
  const [selectedStudy, setSelectedStudy] = useState<StudyResult | null>(null);
  const [searchSpace, setSearchSpace] = useState<SearchSpaceSchema | null>(null);
  const [tab, setTab] = useState<"trials" | "best" | "pareto" | "wf" | "stability" | "compare">(
    "best"
  );

  // Form
  const [strategyId, setStrategyId] = useState("TF_01");
  const [symbol, setSymbol] = usePageMarketSelection("optimizer");
  const [timeframe, setTimeframe] = useState("H1");
  const [sampler, setSampler] = useState("TPE");
  const [nTrials, setNTrials] = useState(10);
  const [barCount, setBarCount] = useState(320);
  const [objSharpe, setObjSharpe] = useState(true);
  const [objMinDD, setObjMinDD] = useState(true);
  const [objExpectancy, setObjExpectancy] = useState(false);
  const [running, setRunning] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    try {
      const [sysRes, ovRes, libRes, stRes] = await Promise.all([
        fetch(`${API_BASE}/api/v1/system/status`),
        fetch(`${API_BASE}/api/v1/optimizer/overview`),
        fetch(`${API_BASE}/api/v1/strategies?limit=240`),
        fetch(`${API_BASE}/api/v1/optimizer/studies?limit=25`),
      ]);
      if (sysRes.ok) {
        setStatusData(await sysRes.json());
        setBackendError(null);
      }
      if (ovRes.ok) setOverview(await ovRes.json());
      if (libRes.ok) {
        const d = await libRes.json();
        setStrategies(Array.isArray(d) ? d : d.strategies ?? []);
      }
      if (stRes.ok) {
        const sList: StudyResult[] = await stRes.json();
        setStudies(sList);
        if (!selectedStudy && sList.length > 0) {
          setSelectedStudy(sList[0]);
        }
      }
    } catch (err) {
      setBackendError(err instanceof Error ? err.message : "Backend unreachable");
    }
  }, [selectedStudy]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  useEffect(() => {
    const loadSpace = async () => {
      try {
        const r = await fetch(`${API_BASE}/api/v1/optimizer/strategies/${strategyId}/parameters`);
        if (r.ok) setSearchSpace(await r.json());
      } catch {
        // ignore
      }
    };
    void loadSpace();
  }, [strategyId]);

  const handleRunStudy = async () => {
    const objectives: string[] = [];
    if (objSharpe) objectives.push("SHARPE_RATIO");
    if (objMinDD) objectives.push("MIN_MAX_DRAWDOWN");
    if (objExpectancy) objectives.push("EXPECTANCY");
    if (objectives.length === 0) objectives.push("SHARPE_RATIO");

    setRunning(true);
    setMsg(null);
    try {
      const res = await fetch(`${API_BASE}/api/v1/optimizer/studies`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          run_sync: true,
          config: {
            strategy_id: strategyId,
            symbol,
            timeframe,
            sampler,
            objectives,
            n_trials: nTrials,
            bar_count: barCount,
          },
        }),
      });
      if (!res.ok) {
        setMsg(`Study error: ${await res.text()}`);
      } else {
        const st: StudyResult = await res.json();
        setSelectedStudy(st);
        setMsg(`Study ${st.study_id} (${st.status}): ${st.status_reason ?? ""}`);
        await loadAll();
      }
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Request failed");
    } finally {
      setRunning(false);
    }
  };

  const handleCandidateAction = async (candidateId: string, action: "APPROVE_FOR_PAPER" | "REJECT") => {
    const res = await fetch(`${API_BASE}/api/v1/optimizer/candidates/${candidateId}/validate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action }),
    });
    if (res.ok) {
      setMsg(`Candidate ${candidateId} updated (${action}).`);
      await loadAll();
    }
  };

  const paretoSet = new Set(selectedStudy?.pareto_trial_ids ?? []);
  const paretoTrials = (selectedStudy?.trials ?? []).filter((t) => paretoSet.has(t.trial_id));

  return (
    <TerminalShell statusData={statusData} backendError={backendError}>
      <div className="space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-lg font-semibold text-slate-100">
              M16 Advanced AI Strategy Parameter Optimizer (Optuna)
            </h1>
            <p className="font-mono text-xs text-slate-400">
              Bayesian TPE / NSGA-II Multi-Objective • Chronological Train/Val/OOS • Overfitting &amp; Stability Guard
            </p>
          </div>
          <span className="rounded border border-amber-500/40 bg-amber-500/10 px-2.5 py-1 font-mono text-xs text-amber-300">
            VERSIONED CANDIDATES ONLY • NO AUTO LIVE APPROVAL
          </span>
        </div>

        {/* Overview Cards */}
        {overview && (
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-8">
            {[
              ["Optuna", overview.optuna_version],
              ["Studies", String(overview.total_studies)],
              ["Running", String(overview.running_studies)],
              ["Completed", String(overview.completed_studies)],
              ["Failed", String(overview.failed_studies)],
              ["Total Trials", String(overview.total_trials)],
              ["Validated", String(overview.validated_candidates)],
              ["Unstable", String(overview.unstable_candidates)],
            ].map(([k, v]) => (
              <div key={k} className="rounded border border-slate-800 bg-[#0b101b] p-2.5 font-mono">
                <div className="text-[11px] text-slate-400">{k}</div>
                <div className="mt-0.5 text-sm font-semibold text-slate-100">{v}</div>
              </div>
            ))}
          </div>
        )}

        {/* New Optimization Form */}
        <section className="rounded-lg border border-slate-800 bg-[#0b101b] p-4">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="font-mono text-xs font-semibold uppercase tracking-wider text-cyan-300">
              New Optimization Study
            </h2>
            <button
              onClick={handleRunStudy}
              disabled={running}
              className="rounded bg-cyan-600 px-4 py-1.5 font-mono text-xs font-semibold text-white hover:bg-cyan-500 disabled:opacity-50"
            >
              {running ? "Optimizing..." : "Launch Optuna Study"}
            </button>
          </div>

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-6">
            <label className="space-y-1 font-mono text-[11px] text-slate-400">
              <span>Strategy</span>
              <select
                value={strategyId}
                onChange={(e) => setStrategyId(e.target.value)}
                className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1.5 text-xs text-slate-100"
              >
                {strategies.length === 0 ? (
                  <option value="TF_01">TF_01</option>
                ) : (
                  strategies.map((s) => (
                    <option key={s.strategy_id} value={s.strategy_id}>
                      {s.strategy_id} — {s.strategy_name}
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
                testId="optimizer-market-selector"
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
              <span>Sampler</span>
              <select
                value={sampler}
                onChange={(e) => setSampler(e.target.value)}
                className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1.5 text-xs text-slate-100"
              >
                <option value="TPE">TPE (Bayesian)</option>
                <option value="NSGA_II">NSGA-II (Multi-Obj)</option>
                <option value="CMA_ES">CMA-ES</option>
                <option value="GRID">Grid</option>
                <option value="RANDOM">Random</option>
              </select>
            </label>

            <label className="space-y-1 font-mono text-[11px] text-slate-400">
              <span>Trial Budget</span>
              <input
                type="number"
                value={nTrials}
                onChange={(e) => setNTrials(Number(e.target.value))}
                className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1.5 text-xs text-slate-100"
              />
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
          </div>

          <div className="mt-3 flex flex-wrap gap-4 font-mono text-xs text-slate-300">
            <label className="flex items-center gap-1.5">
              <input type="checkbox" checked={objSharpe} onChange={(e) => setObjSharpe(e.target.checked)} />
              Maximize Sharpe
            </label>
            <label className="flex items-center gap-1.5">
              <input type="checkbox" checked={objMinDD} onChange={(e) => setObjMinDD(e.target.checked)} />
              Minimize Max DD
            </label>
            <label className="flex items-center gap-1.5">
              <input type="checkbox" checked={objExpectancy} onChange={(e) => setObjExpectancy(e.target.checked)} />
              Maximize Expectancy
            </label>
          </div>

          {searchSpace && (
            <div className="mt-3 rounded border border-slate-800 bg-slate-950/60 p-2.5 font-mono text-[11px] text-slate-400">
              <span className="text-slate-200">Validated Search Space ({searchSpace.parameters.length} params): </span>
              {searchSpace.parameters.map((p) => `${p.name} [${p.low ?? ""}..${p.high ?? ""}]`).join(" • ")}
            </div>
          )}

          {msg && (
            <p className="mt-3 rounded border border-slate-700 bg-slate-900/70 px-3 py-2 font-mono text-xs text-cyan-200">
              {msg}
            </p>
          )}
        </section>

        {/* Tabs */}
        <div className="flex flex-wrap gap-2 border-b border-slate-800 pb-2 font-mono text-xs">
          {(
            [
              ["best", "Best Parameters & Version"],
              ["trials", "Trial Explorer"],
              ["pareto", "Pareto Front"],
              ["wf", "Walk-Forward"],
              ["stability", "Parameter Stability"],
              ["compare", "Study Comparison"],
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

        <div className="grid grid-cols-1 gap-4 lg:grid-cols-4">
          <aside className="rounded-lg border border-slate-800 bg-[#0b101b] p-3">
            <h3 className="mb-2 font-mono text-xs font-semibold uppercase text-slate-400">
              Studies ({studies.length})
            </h3>
            <div className="max-h-[450px] space-y-2 overflow-y-auto">
              {studies.map((s) => (
                <button
                  key={s.study_id}
                  onClick={() => setSelectedStudy(s)}
                  className={`w-full rounded border p-2 text-left font-mono text-xs ${
                    selectedStudy?.study_id === s.study_id
                      ? "border-cyan-500/50 bg-cyan-500/10"
                      : "border-slate-800 bg-slate-900/50"
                  }`}
                >
                  <div className="flex justify-between">
                    <span className="font-semibold text-slate-200">{s.config.strategy_id}</span>
                    <span className={s.status === "COMPLETED" ? "text-emerald-400" : "text-amber-400"}>
                      {s.status}
                    </span>
                  </div>
                  <div className="mt-1 text-[11px] text-slate-400">
                    {s.config.symbol} {s.config.timeframe} • {s.sampler_used} • {s.completed_trials} trials
                  </div>
                </button>
              ))}
            </div>
          </aside>

          <div className="space-y-4 lg:col-span-3">
            {selectedStudy && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800 bg-[#0b101b] p-3 font-mono text-xs">
                <div>
                  <span className="font-semibold text-slate-100">{selectedStudy.study_id}</span>
                  <span className="ml-2 text-slate-400">
                    {selectedStudy.sampler_used} • {selectedStudy.completed_trials} complete /{" "}
                    {selectedStudy.pruned_trials} pruned • {selectedStudy.elapsed_ms.toFixed(0)} ms
                  </span>
                </div>
                <a
                  href={`${API_BASE}/api/v1/optimizer/studies/${selectedStudy.study_id}/export/csv`}
                  className="rounded border border-slate-700 bg-slate-800 px-3 py-1 text-slate-200 hover:bg-slate-700"
                >
                  Export Trials CSV
                </a>
              </div>
            )}

            {tab === "best" && selectedStudy?.best_candidate && (
              <div className="space-y-4 rounded-lg border border-slate-800 bg-[#0b101b] p-4 font-mono text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <div className="text-sm font-semibold text-slate-100">
                      Version {selectedStudy.best_candidate.optimized_version} (from{" "}
                      {selectedStudy.best_candidate.original_version})
                    </div>
                    <div className="text-slate-400">
                      Candidate {selectedStudy.best_candidate.candidate_id} • Status:{" "}
                      {selectedStudy.best_candidate.status}
                    </div>
                  </div>
                  <div className="flex gap-2">
                    <button
                      onClick={() =>
                        handleCandidateAction(
                          selectedStudy.best_candidate!.candidate_id,
                          "APPROVE_FOR_PAPER"
                        )
                      }
                      className="rounded bg-emerald-700 px-3 py-1 text-white hover:bg-emerald-600"
                    >
                      Mark Awaiting Paper
                    </button>
                    <button
                      onClick={() =>
                        handleCandidateAction(selectedStudy.best_candidate!.candidate_id, "REJECT")
                      }
                      className="rounded bg-rose-800 px-3 py-1 text-white hover:bg-rose-700"
                    >
                      Reject
                    </button>
                  </div>
                </div>

                {selectedStudy.best_candidate.oos_metrics && (
                  <div className="grid grid-cols-2 gap-2 sm:grid-cols-5">
                    <div>OOS Net: <PnLValue value={selectedStudy.best_candidate.oos_metrics.net_profit} currency="$" /></div>
                    <div>OOS Win Rate: <SemanticValue kind="info">{selectedStudy.best_candidate.oos_metrics.win_rate.toFixed(1)}%</SemanticValue></div>
                    <div>
                      OOS PF:{" "}
                      <SemanticValue kind={selectedStudy.best_candidate.oos_metrics.profit_factor >= 1 ? "profit" : "loss"}>
                        {selectedStudy.best_candidate.oos_metrics.profit_factor.toFixed(2)}
                      </SemanticValue>
                    </div>
                    <div>OOS Sharpe: <SemanticValue kind="info">{selectedStudy.best_candidate.oos_metrics.sharpe_ratio.toFixed(2)}</SemanticValue></div>
                    <div>OOS Max DD: <DrawdownValue value={selectedStudy.best_candidate.oos_metrics.max_drawdown_pct} limit={5} /></div>
                  </div>
                )}

                {selectedStudy.best_candidate.overfitting_report && (
                  <div className="rounded border border-slate-800 bg-slate-950/60 p-3">
                    <div>
                      Overfitting Risk Indicator:{" "}
                      <span
                        className={
                          selectedStudy.best_candidate.overfitting_report.is_high_risk
                            ? "text-rose-400"
                            : "text-emerald-400"
                        }
                      >
                        {selectedStudy.best_candidate.overfitting_report.risk_score}/100
                      </span>
                    </div>
                    {selectedStudy.best_candidate.overfitting_report.flags.map((f, idx) => (
                      <div key={idx} className="mt-1 text-amber-300">
                        • {f}
                      </div>
                    ))}
                  </div>
                )}

                <table className="w-full text-left">
                  <thead>
                    <tr className="border-b border-slate-800 text-slate-400">
                      <th className="py-1">Parameter</th>
                      <th>Original</th>
                      <th>Optimized</th>
                    </tr>
                  </thead>
                  <tbody>
                    {Object.entries(selectedStudy.best_candidate.optimized_parameters).map(([k, v]) => (
                      <tr key={k} className="border-b border-slate-800/50">
                        <td className="py-1">{k}</td>
                        <td>{String(selectedStudy.best_candidate?.original_parameters[k] ?? "default")}</td>
                        <td className="text-cyan-300">{String(v)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {tab === "trials" && selectedStudy && (
              <div className="overflow-x-auto rounded-lg border border-slate-800 bg-[#0b101b] p-4 font-mono text-xs">
                <table className="w-full text-left">
                  <thead>
                    <tr className="border-b border-slate-800 text-slate-400">
                      <th className="py-1">#</th>
                      <th>Status</th>
                      <th>Objectives</th>
                      <th>Val Sharpe</th>
                      <th>Val PF</th>
                      <th>Val DD%</th>
                      <th>Parameters</th>
                    </tr>
                  </thead>
                  <tbody>
                    {selectedStudy.trials.map((t) => (
                      <tr key={t.trial_id} className="border-b border-slate-800/50">
                        <td className="py-1">{t.trial_number}</td>
                        <td>{t.status}</td>
                        <td>{t.objective_values.map((v) => v.toFixed(2)).join(", ")}</td>
                        <td>{t.val_metrics?.sharpe_ratio.toFixed(2) ?? "-"}</td>
                        <td>{t.val_metrics?.profit_factor.toFixed(2) ?? "-"}</td>
                        <td>{t.val_metrics?.max_drawdown_pct.toFixed(2) ?? "-"}</td>
                        <td className="text-[11px] text-slate-400">{JSON.stringify(t.parameters)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {tab === "pareto" && selectedStudy && (
              <div className="rounded-lg border border-slate-800 bg-[#0b101b] p-4 font-mono text-xs">
                <h3 className="mb-2 font-semibold uppercase text-slate-300">
                  Pareto-Front Non-Dominated Trials ({paretoTrials.length})
                </h3>
                {paretoTrials.map((t) => (
                  <div key={t.trial_id} className="border-b border-slate-800/50 py-1.5">
                    Trial #{t.trial_number}: Objectives [{t.objective_values.map((v) => v.toFixed(3)).join(", ")}] —{" "}
                    {JSON.stringify(t.parameters)}
                  </div>
                ))}
              </div>
            )}

            {tab === "wf" && selectedStudy && (
              <div className="rounded-lg border border-slate-800 bg-[#0b101b] p-4 font-mono text-xs">
                <h3 className="mb-2 font-semibold uppercase text-slate-300">
                  Walk-Forward OOS Folds ({selectedStudy.walk_forward_folds.length})
                </h3>
                {selectedStudy.walk_forward_folds.map((f) => (
                  <div key={f.fold_index} className="border-b border-slate-800/50 py-1.5">
                    Fold #{f.fold_index}: IS Net ${f.in_sample_metrics.net_profit.toFixed(2)} | OOS Net $
                    {f.out_of_sample_metrics.net_profit.toFixed(2)} | OOS PF{" "}
                    {f.out_of_sample_metrics.profit_factor.toFixed(2)}
                  </div>
                ))}
              </div>
            )}

            {tab === "stability" && selectedStudy?.best_candidate?.stability_report && (
              <div className="rounded-lg border border-slate-800 bg-[#0b101b] p-4 font-mono text-xs">
                <h3 className="mb-2 font-semibold uppercase text-slate-300">
                  Parameter Neighbourhood Stability (
                  {selectedStudy.best_candidate.stability_report.stability_score}/100)
                </h3>
                <table className="w-full text-left">
                  <thead>
                    <tr className="border-b border-slate-800 text-slate-400">
                      <th className="py-1">Parameter</th>
                      <th>Delta</th>
                      <th>Value</th>
                      <th>Val Sharpe</th>
                      <th>Val PF</th>
                      <th>Val Net</th>
                    </tr>
                  </thead>
                  <tbody>
                    {selectedStudy.best_candidate.stability_report.neighbourhood.map((pt, i) => (
                      <tr key={i} className="border-b border-slate-800/50">
                        <td className="py-1">{pt.parameter_name}</td>
                        <td>{pt.delta_label}</td>
                        <td>{String(pt.parameter_value)}</td>
                        <td>{pt.oos_sharpe.toFixed(2)}</td>
                        <td>{pt.oos_profit_factor.toFixed(2)}</td>
                        <td>${pt.oos_net_profit.toFixed(2)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {tab === "compare" && (
              <div className="rounded-lg border border-slate-800 bg-[#0b101b] p-4 font-mono text-xs">
                <h3 className="mb-2 font-semibold uppercase text-slate-300">Study Comparison</h3>
                <table className="w-full text-left">
                  <thead>
                    <tr className="border-b border-slate-800 text-slate-400">
                      <th className="py-1">Study</th>
                      <th>Strategy</th>
                      <th>Sampler</th>
                      <th>Trials</th>
                      <th>OOS Net</th>
                      <th>Candidate Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {studies.map((s) => (
                      <tr key={s.study_id} className="border-b border-slate-800/50">
                        <td className="py-1">{s.study_id}</td>
                        <td>{s.config.strategy_id}</td>
                        <td>{s.sampler_used}</td>
                        <td>{s.completed_trials}</td>
                        <td>${s.best_candidate?.oos_metrics?.net_profit.toFixed(2) ?? "0.00"}</td>
                        <td>{s.best_candidate?.status ?? "-"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      </div>
    </TerminalShell>
  );
}
