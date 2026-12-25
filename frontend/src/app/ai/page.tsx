"use client";

import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  BookOpen,
  Bot,
  Brain,
  CheckCircle2,
  Cpu,
  Database,
  Play,
  RefreshCw,
  Search,
  ShieldAlert,
} from "lucide-react";
import { GlobalMarketSelector } from "@/components/GlobalMarketSelector";
import { TerminalShell } from "@/components/TerminalShell";
import { getApiBaseUrl } from "@/lib/api";
import { usePageMarketSelection } from "@/lib/marketRegistry";
import { useSystemStatus } from "@/lib/useSystemStatus";

interface HardwareProfile {
  cpu_name: string;
  cpu_cores: number;
  ram_total_gb: number;
  ram_available_gb: number;
  gpu_name: string | null;
  cuda_available: boolean;
  execution_mode: string;
  ollama_installed: boolean;
  ollama_models: string[];
}

interface RAGStatus {
  backend: string;
  embedding_model: string;
  total_documents: number;
  total_chunks: number;
  last_indexed_utc: string | null;
}

interface AIOverview {
  timestamp_utc: string;
  hardware: HardwareProfile;
  agent_count: number;
  models_registered: number;
  experiments_logged: number;
  rag_status: RAGStatus;
}

interface AgentSpec {
  agent_id: string;
  name: string;
  role: string;
}

interface AgentReport {
  agent_id: string;
  agent_name: string;
  role: string;
  execution_status: string;
  data_quality: string;
  confidence: number | null;
  duration_ms: number;
  supporting_evidence: string[];
  conflicting_evidence: string[];
  limitations: string[];
}

interface ModelRegistryEntry {
  model_id: string;
  name: string;
  model_family: string;
  version: string;
  stage: string;
  approval_status: string;
  mlflow_run_id: string | null;
  metrics: Record<string, number>;
  calibration_metrics: Record<string, number>;
  approved_by_human: boolean;
  trained_at_utc: string;
}

interface RAGDocument {
  document_id: string;
  title: string;
  doc_type: string;
  chunk_count: number;
  indexed_at_utc: string;
}

interface RAGCitation {
  document_id: string;
  document_name: string;
  section_ref: string;
  text: string;
  score: number;
}

interface FinalReport {
  report_id: string;
  symbol: string;
  timeframe: string;
  generated_at_utc: string;
  regime: {
    current_regime: string;
    regime_probability: number;
    confidence: number;
    changepoint_detected: boolean;
    alternative_regimes: Record<string, number>;
  };
  trend_forecast: {
    prediction_id: string;
    bullish_prob: number;
    bearish_prob: number;
    horizon_bars: number;
    is_calibrated: boolean;
    model_family: string;
  };
  volatility_forecast: {
    forecast_volatility: number;
    lower_interval: number;
    upper_interval: number;
    volatility_regime: string;
    model_family: string;
  };
  calibrated_probability: {
    model_id: string;
    calibration_method: string;
    calibrated_prob: number;
    brier_score: number | null;
    ece: number | null;
    roc_auc: number | null;
    sample_count: number;
  };
  anomalies: Array<{ anomaly_id: string; category: string; severity: string; evidence: string }>;
  drift_status: {
    severity: string;
    drift_score: number;
    drifted_features: string[];
    challenger_recommended: boolean;
  } | null;
  explainability: {
    method: string;
    top_positive: Array<{ feature: string; value: number; contribution: number }>;
    top_negative: Array<{ feature: string; value: number; contribution: number }>;
  } | null;
  agent_reports: Record<string, AgentReport>;
  agreements: string[];
  disagreements: string[];
  missing_data: string[];
  rag_citations: RAGCitation[];
  executable_order: boolean;
}

export default function AIResearchPage() {
  const { data: statusData, error: backendError } = useSystemStatus();
  const [tab, setTab] = useState<"overview" | "agents" | "models" | "rag">("overview");
  const [overview, setOverview] = useState<AIOverview | null>(null);
  const [agents, setAgents] = useState<AgentSpec[]>([]);
  const [models, setModels] = useState<ModelRegistryEntry[]>([]);
  const [experiments, setExperiments] = useState<Array<Record<string, unknown>>>([]);
  const [ragDocs, setRagDocs] = useState<RAGDocument[]>([]);
  const [ragQuery, setRagQuery] = useState("risk firewall macro lockout");
  const [ragHits, setRagHits] = useState<RAGCitation[]>([]);
  const [newDocTitle, setNewDocTitle] = useState("");
  const [newDocText, setNewDocText] = useState("");
  const [symbol, setSymbol] = usePageMarketSelection("ai_research");
  const [timeframe, setTimeframe] = useState("M15");
  const [report, setReport] = useState<FinalReport | null>(null);
  const [running, setRunning] = useState(false);
  const [errMsg, setErrMsg] = useState<string | null>(null);

  const apiBase = getApiBaseUrl();

  const loadAll = useCallback(async () => {
    try {
      const [ovRes, agRes, modRes, expRes, docRes] = await Promise.all([
        fetch(`${apiBase}/api/v1/ai/overview`, { cache: "no-store" }),
        fetch(`${apiBase}/api/v1/agents`, { cache: "no-store" }),
        fetch(`${apiBase}/api/v1/ai/models`, { cache: "no-store" }),
        fetch(`${apiBase}/api/v1/mlflow/runs`, { cache: "no-store" }),
        fetch(`${apiBase}/api/v1/rag/documents`, { cache: "no-store" }),
      ]);
      if (ovRes.ok) setOverview((await ovRes.json()) as AIOverview);
      if (agRes.ok) {
        const d = (await agRes.json()) as { agents?: AgentSpec[] };
        setAgents(d.agents ?? []);
      }
      if (modRes.ok) {
        const d = (await modRes.json()) as { models?: ModelRegistryEntry[] };
        setModels(d.models ?? []);
      }
      if (expRes.ok) {
        const d = (await expRes.json()) as { runs?: Array<Record<string, unknown>> };
        setExperiments(d.runs ?? []);
      }
      if (docRes.ok) {
        const d = (await docRes.json()) as { documents?: RAGDocument[] };
        setRagDocs(d.documents ?? []);
      }
    } catch (e) {
      setErrMsg(e instanceof Error ? e.message : "Failed to load AI engine state.");
    }
  }, [apiBase]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleRunAnalysis = async () => {
    setRunning(true);
    setErrMsg(null);
    try {
      const res = await fetch(`${apiBase}/api/v1/agents/analyze`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ symbol, timeframe, timeout_seconds: 8.0 }),
      });
      if (!res.ok) {
        const body = (await res.json().catch(() => ({}))) as { detail?: string };
        throw new Error(body.detail || `HTTP ${res.status}`);
      }
      const data = (await res.json()) as { report: FinalReport };
      setReport(data.report);
      await loadAll();
    } catch (e) {
      setErrMsg(e instanceof Error ? e.message : "Analysis failed.");
    } finally {
      setRunning(false);
    }
  };

  const handleRagSearch = async () => {
    const res = await fetch(`${apiBase}/api/v1/rag/search`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query: ragQuery, top_k: 4 }),
    });
    if (res.ok) {
      const d = (await res.json()) as { citations?: RAGCitation[] };
      setRagHits(d.citations ?? []);
    }
  };

  const handleAddDoc = async () => {
    if (!newDocTitle.trim() || !newDocText.trim()) return;
    const res = await fetch(`${apiBase}/api/v1/rag/documents`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title: newDocTitle.trim(), text: newDocText.trim(), doc_type: "TXT" }),
    });
    if (res.ok) {
      setNewDocTitle("");
      setNewDocText("");
      await loadAll();
    }
  };

  const handleApproveModel = async (modelId: string) => {
    await fetch(`${apiBase}/api/v1/ai/models/${encodeURIComponent(modelId)}/approve`, {
      method: "POST",
    });
    await loadAll();
  };

  return (
    <TerminalShell statusData={statusData} backendError={backendError}>
      <div className="space-y-4">
        {/* Header */}
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-800 bg-[#0d131f] p-4">
          <div>
            <div className="flex items-center gap-2">
              <Brain className="h-5 w-5 text-cyan-400" />
              <h1 className="text-lg font-semibold text-slate-100">
                M11 AI/ML Engine, 15 Specialist Agents &amp; Local RAG
              </h1>
            </div>
            <p className="mt-0.5 font-mono text-xs text-slate-400">
              Regime • Calibrated Trend &amp; GARCH Vol • PyOD &amp; Drift • SHAP/LIME • MLflow • LangGraph 15 Agents • FAISS RAG
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <GlobalMarketSelector
              mode="single"
              value={symbol}
              onChange={(sym) => setSymbol(sym)}
              compact
              className="w-44"
              testId="ai-market-selector"
            />
            <select
              value={timeframe}
              onChange={(e) => setTimeframe(e.target.value)}
              className="rounded border border-slate-700 bg-[#070b12] px-2 py-1.5 font-mono text-xs text-slate-200"
            >
              {["M5", "M15", "M30", "H1", "H4", "D1"].map((tf) => (
                <option key={tf} value={tf}>
                  {tf}
                </option>
              ))}
            </select>
            <button
              onClick={() => void handleRunAnalysis()}
              disabled={running}
              className="flex items-center gap-1.5 rounded border border-cyan-500/40 bg-cyan-500/15 px-3 py-1.5 font-mono text-xs font-medium text-cyan-300 hover:bg-cyan-500/25 disabled:opacity-50"
            >
              <Play className="h-3.5 w-3.5" />
              {running ? "Running 15 Agents..." : "Run M11 Intelligence"}
            </button>
          </div>
        </div>

        {errMsg && (
          <div className="rounded border border-rose-500/40 bg-rose-500/10 px-3 py-2 font-mono text-xs text-rose-300">
            {errMsg}
          </div>
        )}

        {/* Tabs */}
        <div className="flex flex-wrap gap-2 border-b border-slate-800 pb-2">
          {[
            { id: "overview" as const, label: "AI Overview & Forecasts", icon: Activity },
            { id: "agents" as const, label: `15 Specialist Agents (${agents.length})`, icon: Bot },
            { id: "models" as const, label: `Models & MLflow (${models.length})`, icon: Database },
            { id: "rag" as const, label: `Local RAG (${ragDocs.length} docs)`, icon: BookOpen },
          ].map((t) => {
            const Icon = t.icon;
            return (
              <button
                key={t.id}
                onClick={() => setTab(t.id)}
                className={`flex items-center gap-1.5 rounded px-3 py-1.5 font-mono text-xs ${
                  tab === t.id
                    ? "border border-cyan-500/40 bg-cyan-500/15 text-cyan-300"
                    : "border border-slate-800 bg-[#0d131f] text-slate-400 hover:text-slate-200"
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                {t.label}
              </button>
            );
          })}
        </div>

        {/* TAB 1: OVERVIEW & FORECASTS */}
        {tab === "overview" && (
          <div className="space-y-4">
            {overview && (
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
                <div className="rounded-lg border border-slate-800 bg-[#0d131f] p-3 font-mono">
                  <div className="text-[11px] text-slate-400">HARDWARE MODE</div>
                  <div className="mt-1 text-base font-semibold text-cyan-300">
                    {overview.hardware.execution_mode} ({overview.hardware.cpu_cores} cores,{" "}
                    {overview.hardware.ram_total_gb}GB)
                  </div>
                  <div className="mt-0.5 text-[10px] text-slate-500">
                    Ollama: {overview.hardware.ollama_installed ? "ONLINE" : "OFFLINE (Deterministic Fallback)"}
                  </div>
                </div>
                <div className="rounded-lg border border-slate-800 bg-[#0d131f] p-3 font-mono">
                  <div className="text-[11px] text-slate-400">SPECIALIST AGENTS</div>
                  <div className="mt-1 text-2xl font-semibold text-slate-100">
                    {overview.agent_count}
                  </div>
                </div>
                <div className="rounded-lg border border-slate-800 bg-[#0d131f] p-3 font-mono">
                  <div className="text-[11px] text-slate-400">MLFLOW RUNS / MODELS</div>
                  <div className="mt-1 text-2xl font-semibold text-emerald-300">
                    {overview.experiments_logged} / {overview.models_registered}
                  </div>
                </div>
                <div className="rounded-lg border border-slate-800 bg-[#0d131f] p-3 font-mono">
                  <div className="text-[11px] text-slate-400">LOCAL RAG INDEX</div>
                  <div className="mt-1 text-base font-semibold text-amber-300">
                    {overview.rag_status.backend} ({overview.rag_status.total_chunks} chunks)
                  </div>
                </div>
              </div>
            )}

            {report ? (
              <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
                <div className="rounded-lg border border-slate-800 bg-[#0d131f] p-4 font-mono text-xs">
                  <div className="font-semibold text-cyan-300">MARKET REGIME (M11)</div>
                  <div className="mt-2 text-lg font-bold text-slate-100">
                    {report.regime.current_regime}
                  </div>
                  <div className="mt-1 text-slate-400">
                    Prob: {(report.regime.regime_probability * 100).toFixed(1)}% • Changepoint:{" "}
                    {report.regime.changepoint_detected ? "YES" : "NO"}
                  </div>
                </div>

                <div className="rounded-lg border border-slate-800 bg-[#0d131f] p-4 font-mono text-xs">
                  <div className="font-semibold text-emerald-300">CALIBRATED TREND FORECAST</div>
                  <div className="mt-2 text-lg font-bold text-slate-100">
                    P(UP): {(report.trend_forecast.bullish_prob * 100).toFixed(1)}%
                  </div>
                  <div className="mt-1 text-slate-400">
                    Method: {report.calibrated_probability.calibration_method} • Brier:{" "}
                    {report.calibrated_probability.brier_score ?? "N/A"}
                  </div>
                </div>

                <div className="rounded-lg border border-slate-800 bg-[#0d131f] p-4 font-mono text-xs">
                  <div className="font-semibold text-amber-300">GARCH VOLATILITY &amp; DRIFT</div>
                  <div className="mt-2 text-lg font-bold text-slate-100">
                    {report.volatility_forecast.volatility_regime} (
                    {(report.volatility_forecast.forecast_volatility * 100).toFixed(3)}%)
                  </div>
                  <div className="mt-1 text-slate-400">
                    Model: {report.volatility_forecast.model_family} • Drift:{" "}
                    {report.drift_status?.severity ?? "N/A"}
                  </div>
                </div>

                {report.explainability && (
                  <div className="rounded-lg border border-slate-800 bg-[#0d131f] p-4 font-mono text-xs lg:col-span-3">
                    <div className="font-semibold text-slate-200">
                      EXPLAINABLE AI ({report.explainability.method}) — FEATURE CONTRIBUTIONS
                    </div>
                    <div className="mt-2 grid grid-cols-1 gap-3 sm:grid-cols-2">
                      <div>
                        <div className="text-[11px] text-emerald-300">Top Positive</div>
                        {report.explainability.top_positive.map((c) => (
                          <div key={c.feature} className="flex justify-between py-0.5 text-slate-300">
                            <span>{c.feature}</span>
                            <span>+{c.contribution.toFixed(4)}</span>
                          </div>
                        ))}
                      </div>
                      <div>
                        <div className="text-[11px] text-rose-300">Top Negative</div>
                        {report.explainability.top_negative.map((c) => (
                          <div key={c.feature} className="flex justify-between py-0.5 text-slate-300">
                            <span>{c.feature}</span>
                            <span>{c.contribution.toFixed(4)}</span>
                          </div>
                        ))}
                      </div>
                    </div>
                  </div>
                )}
              </div>
            ) : (
              <div className="rounded-lg border border-slate-800 bg-[#0d131f] p-6 text-center font-mono text-xs text-slate-400">
                Click &quot;Run M11 Intelligence&quot; on a connected symbol with &ge;60 M01 candles to inspect live Regime, Trend, GARCH Volatility, SHAP, and 15-Agent Consensus.
              </div>
            )}
          </div>
        )}

        {/* TAB 2: 15 SPECIALIST AGENTS */}
        {tab === "agents" && (
          <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
            {agents.map((ag) => {
              const rep = report?.agent_reports?.[ag.agent_id];
              return (
                <div
                  key={ag.agent_id}
                  className="rounded-lg border border-slate-800 bg-[#0d131f] p-3 font-mono text-xs"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-cyan-300">
                      {ag.agent_id}: {ag.name}
                    </span>
                    <span className="rounded border border-slate-700 bg-slate-800 px-1.5 py-0.5 text-[10px] text-slate-300">
                      {rep ? rep.execution_status : "IDLE"}
                    </span>
                  </div>
                  <div className="mt-1 text-[11px] text-slate-400">{ag.role}</div>
                  {rep && (
                    <div className="mt-2 space-y-1 border-t border-slate-800 pt-2 text-[11px]">
                      {rep.supporting_evidence.map((s, i) => (
                        <div key={i} className="flex items-start gap-1 text-emerald-300">
                          <CheckCircle2 className="mt-0.5 h-3 w-3 shrink-0" />
                          <span>{s}</span>
                        </div>
                      ))}
                      {rep.conflicting_evidence.map((c, i) => (
                        <div key={i} className="flex items-start gap-1 text-amber-300">
                          <ShieldAlert className="mt-0.5 h-3 w-3 shrink-0" />
                          <span>{c}</span>
                        </div>
                      ))}
                      {rep.limitations.map((l, i) => (
                        <div key={i} className="text-slate-500">
                          • {l}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}

        {/* TAB 3: MODELS & MLFLOW */}
        {tab === "models" && (
          <div className="space-y-4">
            <div className="overflow-x-auto rounded-lg border border-slate-800 bg-[#0d131f]">
              <table className="w-full text-left font-mono text-xs">
                <thead className="border-b border-slate-800 bg-[#070b12] text-[11px] text-slate-400">
                  <tr>
                    <th className="px-3 py-2">Model ID</th>
                    <th className="px-3 py-2">Family</th>
                    <th className="px-3 py-2">Stage</th>
                    <th className="px-3 py-2">Brier / ECE</th>
                    <th className="px-3 py-2">Approval</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {models.length === 0 ? (
                    <tr>
                      <td colSpan={5} className="px-3 py-6 text-center text-slate-400">
                        No models trained in this session yet.
                      </td>
                    </tr>
                  ) : (
                    models.map((m) => (
                      <tr key={m.model_id}>
                        <td className="px-3 py-2 text-cyan-300">{m.model_id}</td>
                        <td className="px-3 py-2 text-slate-200">{m.model_family}</td>
                        <td className="px-3 py-2 text-amber-300">{m.stage}</td>
                        <td className="px-3 py-2 text-slate-300">
                          {m.calibration_metrics.brier_score?.toFixed(4) ?? "—"} /{" "}
                          {m.calibration_metrics.ece?.toFixed(4) ?? "—"}
                        </td>
                        <td className="px-3 py-2">
                          {m.approved_by_human ? (
                            <span className="text-emerald-300">APPROVED</span>
                          ) : (
                            <button
                              onClick={() => void handleApproveModel(m.model_id)}
                              className="rounded border border-emerald-500/40 bg-emerald-500/10 px-2 py-0.5 text-[11px] text-emerald-300"
                            >
                              Approve for Production
                            </button>
                          )}
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
            <div className="rounded-lg border border-slate-800 bg-[#0d131f] p-3 font-mono text-xs">
              <div className="font-semibold text-slate-200">
                MLflow Runs Logged: {experiments.length}
              </div>
            </div>
          </div>
        )}

        {/* TAB 4: LOCAL RAG KNOWLEDGE BASE */}
        {tab === "rag" && (
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
            <div className="space-y-3 lg:col-span-7">
              <div className="flex gap-2 rounded-lg border border-slate-800 bg-[#0d131f] p-3">
                <input
                  value={ragQuery}
                  onChange={(e) => setRagQuery(e.target.value)}
                  className="flex-1 rounded border border-slate-700 bg-[#070b12] px-3 py-1.5 font-mono text-xs text-slate-200"
                />
                <button
                  onClick={() => void handleRagSearch()}
                  className="flex items-center gap-1 rounded border border-cyan-500/40 bg-cyan-500/15 px-3 py-1.5 font-mono text-xs text-cyan-300"
                >
                  <Search className="h-3.5 w-3.5" /> Search RAG
                </button>
              </div>
              <div className="space-y-2">
                {ragHits.map((c, idx) => (
                  <div
                    key={idx}
                    className="rounded-lg border border-slate-800 bg-[#0d131f] p-3 font-mono text-xs"
                  >
                    <div className="flex justify-between text-[11px] text-cyan-300">
                      <span>
                        {c.document_name} ({c.section_ref})
                      </span>
                      <span>Score: {c.score}</span>
                    </div>
                    <p className="mt-1 text-slate-300">{c.text}</p>
                  </div>
                ))}
              </div>
            </div>

            <div className="space-y-3 lg:col-span-5">
              <div className="space-y-2 rounded-lg border border-slate-800 bg-[#0d131f] p-3 font-mono text-xs">
                <div className="font-semibold text-slate-200">Add Knowledge Document</div>
                <input
                  value={newDocTitle}
                  onChange={(e) => setNewDocTitle(e.target.value)}
                  placeholder="Document title"
                  className="w-full rounded border border-slate-700 bg-[#070b12] px-2.5 py-1.5 text-slate-200"
                />
                <textarea
                  value={newDocText}
                  onChange={(e) => setNewDocText(e.target.value)}
                  placeholder="Paste strategy rule, MT5/MQL5 doc, or research note..."
                  rows={4}
                  className="w-full rounded border border-slate-700 bg-[#070b12] p-2.5 text-slate-200"
                />
                <button
                  onClick={() => void handleAddDoc()}
                  className="flex items-center gap-1 rounded border border-emerald-500/40 bg-emerald-500/10 px-3 py-1.5 text-emerald-300"
                >
                  <Cpu className="h-3.5 w-3.5" /> Index Document
                </button>
              </div>

              <div className="space-y-1.5 rounded-lg border border-slate-800 bg-[#0d131f] p-3 font-mono text-xs">
                <div className="flex items-center justify-between font-semibold text-slate-200">
                  <span>Indexed Documents ({ragDocs.length})</span>
                  <RefreshCw
                    className="h-3.5 w-3.5 cursor-pointer text-slate-400"
                    onClick={() => void loadAll()}
                  />
                </div>
                {ragDocs.map((d) => (
                  <div
                    key={d.document_id}
                    className="flex justify-between rounded border border-slate-800 bg-[#070b12] px-2.5 py-1.5 text-[11px]"
                  >
                    <span className="text-slate-200">{d.title}</span>
                    <span className="text-slate-400">
                      {d.doc_type} • {d.chunk_count}c
                    </span>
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
