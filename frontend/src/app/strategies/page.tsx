"use client";

import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  Cpu,
  Filter,
  GitBranch,
  Layers,
  Play,
  Search,
  Trophy,
} from "lucide-react";
import { GlobalMarketSelector } from "@/components/GlobalMarketSelector";
import {
  SemanticValue,
  TradeDirectionBadge,
} from "@/components/SemanticValue";
import { StatusBadge } from "@/components/StatusBadge";
import { TerminalShell } from "@/components/TerminalShell";
import { getApiBaseUrl } from "@/lib/api";
import { usePageMarketSelection } from "@/lib/marketRegistry";
import { useSystemStatus } from "@/lib/useSystemStatus";

interface StrategyOverview {
  total_registered: number;
  total_categories: number;
  enabled_count: number;
  disabled_count: number;
  untested_count: number;
  validated_count: number;
  live_approved_count: number;
  category_counts: Record<string, number>;
}

interface StrategyMetadata {
  strategy_id: string;
  strategy_name: string;
  category: string;
  description: string;
  strategy_version: string;
  hypothesis: string;
  entry_conditions: string;
  exit_conditions: string;
  supported_market_regimes: string[];
  supported_timeframes: string[];
  enabled: boolean;
  validation_status: string;
  live_eligible: boolean;
  config_version: number;
}

interface VotingResult {
  voting_id: string;
  symbol: string;
  timeframe: string;
  direction: string;
  buy_score: number;
  sell_score: number;
  hold_score: number;
  eligible_strategy_count: number;
  buy_count: number;
  sell_count: number;
  hold_count: number;
  regime: string;
  correlation_adjusted_consensus: number;
  correlation_status: string;
  decision_explanation: string;
  no_trade_reasons: string[];
  contributions: Array<{
    strategy_id: string;
    category: string;
    direction: string;
    correlation_penalty: number;
    effective_weight: number;
    weighted_contribution: number;
    explanation: string;
  }>;
}

interface TradeIntent {
  intent_id: string;
  symbol: string;
  direction: string;
  validation_status: string;
  entry_reference: number | null;
  stop_loss_reference: number | null;
  take_profit_reference: number | null;
  strategy_ids: string[];
  requires_m18_risk_approval: boolean;
  decision_explanation: string;
}

export default function StrategiesPage() {
  const { data: statusData, error: backendError } = useSystemStatus();
  const [tab, setTab] = useState<"library" | "voting" | "leaderboard">("library");
  const [overview, setOverview] = useState<StrategyOverview | null>(null);
  const [strategies, setStrategies] = useState<StrategyMetadata[]>([]);
  const [selected, setSelected] = useState<StrategyMetadata | null>(null);
  const [category, setCategory] = useState("");
  const [search, setSearch] = useState("");
  const [symbol, setSymbol] = usePageMarketSelection("strategies");
  const [marketScope, setMarketScope] = useState<"ALL_MARKETS" | "ALL_FOREX" | "ALL_CRYPTO" | "MT5_BROKER" | "INDIVIDUAL">("ALL_MARKETS");
  const [timeframe, setTimeframe] = useState("M15");
  const [multiResults, setMultiResults] = useState<Array<{
    symbol: string;
    timeframe: string;
    direction: string;
    confidence: number;
    buy_score: number;
    sell_score: number;
    eligible_strategy_count: number;
    contributing_strategies: string[];
    validation_status: string;
  }>>([]);
  const [voting, setVoting] = useState<VotingResult | null>(null);
  const [intent, setIntent] = useState<TradeIntent | null>(null);
  const [running, setRunning] = useState(false);
  const [errMsg, setErrMsg] = useState<string | null>(null);

  const apiBase = getApiBaseUrl();

  const loadLibrary = useCallback(async () => {
    try {
      const params = new URLSearchParams({ limit: "250" });
      if (category) params.set("category", category);
      if (search.trim()) params.set("search", search.trim());
      const [ovRes, listRes] = await Promise.all([
        fetch(`${apiBase}/api/v1/strategies/overview`, { cache: "no-store" }),
        fetch(`${apiBase}/api/v1/strategies?${params.toString()}`, { cache: "no-store" }),
      ]);
      if (ovRes.ok) setOverview((await ovRes.json()) as StrategyOverview);
      if (listRes.ok) {
        const d = (await listRes.json()) as { strategies?: StrategyMetadata[] };
        const arr = d.strategies ?? [];
        setStrategies(arr);
        if (arr.length > 0 && !selected) setSelected(arr[0]);
      }
    } catch (e) {
      setErrMsg(e instanceof Error ? e.message : "Failed to load strategies.");
    }
  }, [apiBase, category, search, selected]);

  useEffect(() => {
    void loadLibrary();
  }, [loadLibrary]);

  const handleToggle = async (s: StrategyMetadata) => {
    const action = s.enabled ? "disable" : "enable";
    await fetch(`${apiBase}/api/v1/strategies/${encodeURIComponent(s.strategy_id)}/${action}`, {
      method: "POST",
    });
    await loadLibrary();
  };

  const handleEvaluateVoting = async () => {
    setRunning(true);
    setErrMsg(null);
    try {
      if (marketScope === "INDIVIDUAL") {
        const res = await fetch(`${apiBase}/api/v1/voting/evaluate`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ symbol, timeframe }),
        });
        if (!res.ok) {
          const body = (await res.json().catch(() => ({}))) as { detail?: string };
          throw new Error(body.detail || `HTTP ${res.status}`);
        }
        const d = (await res.json()) as { voting_result: VotingResult; trade_intent: TradeIntent };
        setVoting(d.voting_result);
        setIntent(d.trade_intent);
        setMultiResults([]);
      } else {
        const res = await fetch(`${apiBase}/api/v1/strategies/evaluate-multi`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ market_scope: marketScope, timeframe, limit: 12 }),
        });
        if (!res.ok) {
          const body = (await res.json().catch(() => ({}))) as { detail?: string };
          throw new Error(body.detail || `HTTP ${res.status}`);
        }
        const d = (await res.json()) as { results?: typeof multiResults };
        setMultiResults(d.results ?? []);
      }
      setTab("voting");
    } catch (e) {
      setErrMsg(e instanceof Error ? e.message : "Voting evaluation failed.");
    } finally {
      setRunning(false);
    }
  };

  return (
    <TerminalShell statusData={statusData} backendError={backendError}>
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-800 bg-[#0d131f] p-4">
          <div>
            <div className="flex items-center gap-2">
              <Cpu className="h-5 w-5 text-cyan-400" />
              <h1 className="text-lg font-semibold text-slate-100">
                Strategy Library, Regime Selector &amp; Weighted Voting (M12–M14)
              </h1>
            </div>
            <p className="mt-0.5 font-mono text-xs text-slate-400">
              14 Categories • BaseStrategy Contract • M13 Regime Routing • M14 Correlation-Adjusted TradeIntent
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={marketScope}
              onChange={(e) => setMarketScope(e.target.value as typeof marketScope)}
              className="rounded border border-slate-700 bg-[#070b12] px-2.5 py-1.5 font-mono text-xs text-cyan-200"
            >
              <option value="ALL_MARKETS">ALL MARKETS</option>
              <option value="ALL_FOREX">ALL FOREX</option>
              <option value="ALL_CRYPTO">ALL CRYPTO</option>
              <option value="MT5_BROKER">MT5 BROKER INSTRUMENTS</option>
              <option value="INDIVIDUAL">INDIVIDUAL SYMBOL</option>
            </select>
            {marketScope === "INDIVIDUAL" && (
              <GlobalMarketSelector
                mode="single"
                value={symbol}
                onChange={(sym) => setSymbol(sym)}
                compact
                className="w-44"
                testId="strategies-market-selector"
              />
            )}
            <select
              value={timeframe}
              onChange={(e) => setTimeframe(e.target.value)}
              className="rounded border border-slate-700 bg-[#070b12] px-2 py-1.5 font-mono text-xs text-slate-200"
            >
              {["M5", "M15", "H1", "H4", "D1"].map((tf) => (
                <option key={tf} value={tf}>
                  {tf}
                </option>
              ))}
            </select>
            <button
              onClick={() => void handleEvaluateVoting()}
              disabled={running}
              className="flex items-center gap-1.5 rounded border border-cyan-500/40 bg-cyan-500/15 px-3 py-1.5 font-mono text-xs font-medium text-cyan-300 hover:bg-cyan-500/25 disabled:opacity-50"
            >
              <Play className="h-3.5 w-3.5" />
              {running ? "Evaluating..." : "Run Selector + Voting"}
            </button>
          </div>
        </div>

        {overview && (
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-5 font-mono">
            <div className="rounded-lg border border-slate-800 bg-[#0d131f] p-3">
              <div className="text-[11px] text-slate-400">REGISTERED</div>
              <div className="mt-1 text-2xl font-semibold text-slate-100">
                {overview.total_registered}
              </div>
            </div>
            <div className="rounded-lg border border-slate-800 bg-[#0d131f] p-3">
              <div className="text-[11px] text-slate-400">CATEGORIES</div>
              <div className="mt-1 text-2xl font-semibold text-cyan-300">
                {overview.total_categories}
              </div>
            </div>
            <div className="rounded-lg border border-slate-800 bg-[#0d131f] p-3">
              <div className="text-[11px] text-slate-400">CONFIG ENABLED (NOT VALIDATED)</div>
              <div className="mt-1 text-2xl font-semibold text-cyan-300">
                {overview.enabled_count}
              </div>
            </div>
            <div className="rounded-lg border border-slate-800 bg-[#0d131f] p-3">
              <div className="text-[11px] text-slate-400">UNTESTED (PRE-M15)</div>
              <div className="mt-1 text-2xl font-semibold text-amber-300">
                {overview.untested_count}
              </div>
            </div>
            <div className="rounded-lg border border-slate-800 bg-[#0d131f] p-3">
              <div className="text-[11px] text-slate-400">LIVE APPROVED</div>
              <div className="mt-1 text-2xl font-semibold text-slate-400">
                {overview.live_approved_count}
              </div>
            </div>
          </div>
        )}

        {errMsg && (
          <div className="rounded border border-rose-500/40 bg-rose-500/10 px-3 py-2 font-mono text-xs text-rose-300">
            {errMsg}
          </div>
        )}

        <div className="flex flex-wrap gap-2 border-b border-slate-800 pb-2 font-mono text-xs">
          {[
            { id: "library" as const, label: `Strategy Library (${strategies.length})`, icon: Layers },
            { id: "voting" as const, label: "Regime Selector & Weighted Voting", icon: GitBranch },
            { id: "leaderboard" as const, label: "Leaderboard & Status", icon: Trophy },
          ].map((t) => {
            const Icon = t.icon;
            return (
              <button
                key={t.id}
                onClick={() => setTab(t.id)}
                className={`flex items-center gap-1.5 rounded px-3 py-1.5 ${
                  tab === t.id
                    ? "border border-cyan-500/40 bg-cyan-500/15 text-cyan-300"
                    : "border border-slate-800 bg-[#0d131f] text-slate-400"
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                {t.label}
              </button>
            );
          })}
        </div>

        {tab === "library" && (
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
            <div className="space-y-3 lg:col-span-7">
              <div className="flex flex-wrap gap-2 rounded-lg border border-slate-800 bg-[#0d131f] p-3">
                <div className="relative flex-1 min-w-[180px]">
                  <Search className="absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-500" />
                  <input
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    placeholder="Search strategies by name or ID..."
                    className="w-full rounded border border-slate-700 bg-[#070b12] py-1.5 pl-8 pr-3 font-mono text-xs text-slate-200"
                  />
                </div>
                <select
                  value={category}
                  onChange={(e) => setCategory(e.target.value)}
                  className="rounded border border-slate-700 bg-[#070b12] px-2.5 py-1.5 font-mono text-xs text-slate-200"
                >
                  <option value="">All 14 Categories</option>
                  {overview &&
                    Object.keys(overview.category_counts).map((c) => (
                      <option key={c} value={c}>
                        {c} ({overview.category_counts[c]})
                      </option>
                    ))}
                </select>
              </div>

              <div className="max-h-[540px] space-y-1.5 overflow-y-auto pr-1">
                {strategies.map((s) => (
                  <div
                    key={s.strategy_id}
                    onClick={() => setSelected(s)}
                    className={`flex cursor-pointer items-center justify-between rounded-lg border p-2.5 font-mono text-xs ${
                      selected?.strategy_id === s.strategy_id
                        ? "border-cyan-500/60 bg-cyan-500/10"
                        : "border-slate-800 bg-[#0d131f] hover:border-slate-700"
                    }`}
                  >
                    <div>
                      <div className="font-semibold text-slate-100">
                        <span className="text-cyan-300">{s.strategy_id}</span> • {s.strategy_name}
                      </div>
                      <div className="text-[11px] text-slate-400">
                        {s.category} • {s.validation_status}
                      </div>
                    </div>
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        void handleToggle(s);
                      }}
                      className={`rounded border px-2 py-0.5 text-[10px] ${
                        s.enabled
                          ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-300"
                          : "border-slate-700 bg-slate-800 text-slate-400"
                      }`}
                    >
                      {s.enabled ? "ENABLED" : "DISABLED"}
                    </button>
                  </div>
                ))}
              </div>
            </div>

            <div className="lg:col-span-5">
              {selected && (
                <div className="space-y-3 rounded-lg border border-slate-800 bg-[#0d131f] p-4 font-mono text-xs">
                  <div className="text-cyan-300">
                    {selected.strategy_id} • v{selected.strategy_version} (cfg v{selected.config_version})
                  </div>
                  <h2 className="text-base font-semibold text-slate-100">{selected.strategy_name}</h2>
                  <p className="text-slate-300">{selected.description}</p>
                  <div className="space-y-1.5 rounded border border-slate-800 bg-[#070b12] p-3 text-[11px]">
                    <div>
                      <span className="text-slate-400">Hypothesis:</span> {selected.hypothesis}
                    </div>
                    <div>
                      <span className="text-slate-400">Entry:</span> {selected.entry_conditions}
                    </div>
                    <div>
                      <span className="text-slate-400">Exit:</span> {selected.exit_conditions}
                    </div>
                    <div>
                      <span className="text-slate-400">Regimes:</span>{" "}
                      {selected.supported_market_regimes.join(", ")}
                    </div>
                    <div>
                      <span className="text-slate-400">Validation:</span>{" "}
                      <StatusBadge status={selected.validation_status} /> (Live Eligible: {String(selected.live_eligible)})
                    </div>
                  </div>
                </div>
              )}
            </div>
          </div>
        )}

        {tab === "voting" && (
          <div className="space-y-4 font-mono text-xs">
            {multiResults.length > 0 ? (
              <div className="rounded-lg border border-slate-800 bg-[#0d131f] p-4">
                <div className="mb-2 font-semibold text-cyan-300">
                  MULTI-MARKET INDEPENDENT EVALUATION ({marketScope} · {timeframe} · {multiResults.length} symbols)
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-left">
                    <thead className="border-b border-slate-800 text-slate-400">
                      <tr><th className="py-1">Symbol</th><th>Dir</th><th>Conf</th><th>BUY</th><th>SELL</th><th>Eligible Strats</th><th>Status</th></tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/60">
                      {multiResults.map((r) => (
                        <tr key={r.symbol}>
                          <td className="py-1 font-semibold text-slate-100">{r.symbol}</td>
                          <td className="py-1"><TradeDirectionBadge direction={r.direction} /></td>
                          <td className="py-1 text-cyan-300">{(r.confidence * 100).toFixed(1)}%</td>
                          <td className="py-1 text-emerald-300">{(r.buy_score * 100).toFixed(1)}%</td>
                          <td className="py-1 text-rose-300">{(r.sell_score * 100).toFixed(1)}%</td>
                          <td className="py-1">{r.eligible_strategy_count}</td>
                          <td className="py-1"><StatusBadge status={r.validation_status} /></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            ) : voting && intent ? (
              <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                <div className="space-y-2 rounded-lg border border-slate-800 bg-[#0d131f] p-4">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-cyan-300">
                      M14 CORRELATION-AWARE VOTING
                    </span>
                    <span className="rounded border border-slate-700 bg-slate-800 px-2 py-0.5 text-slate-200">
                      {voting.direction}
                    </span>
                  </div>
                  <div className="grid grid-cols-3 gap-2 pt-2">
                    <div className="rounded bg-emerald-500/10 p-2 text-emerald-300">
                      BUY: {(voting.buy_score * 100).toFixed(1)}% ({voting.buy_count})
                    </div>
                    <div className="rounded bg-rose-500/10 p-2 text-rose-300">
                      SELL: {(voting.sell_score * 100).toFixed(1)}% ({voting.sell_count})
                    </div>
                    <div className="rounded bg-slate-800 p-2 text-slate-300">
                      HOLD: {(voting.hold_score * 100).toFixed(1)}% ({voting.hold_count})
                    </div>
                  </div>
                  <p className="text-slate-300">{voting.decision_explanation}</p>
                  <p className="text-[11px] text-slate-400">
                    Correlation: {voting.correlation_status} • Eligible: {voting.eligible_strategy_count}
                  </p>
                </div>

                <div className="space-y-2 rounded-lg border border-slate-800 bg-[#0d131f] p-4">
                  <div className="font-semibold text-amber-300">
                    TRADE INTENT ({intent.intent_id}) — REQUIRES M18 RISK APPROVAL
                  </div>
                  <div className="space-y-1 rounded border border-slate-800 bg-[#070b12] p-3">
                    <div className="flex items-center gap-2">
                      Direction: <TradeDirectionBadge direction={intent.direction} />{" "}
                      <StatusBadge status={intent.validation_status} />
                    </div>
                    <div>Entry Ref: <SemanticValue kind="neutral">{intent.entry_reference ?? "N/A"}</SemanticValue></div>
                    <div>SL Ref: <SemanticValue kind="loss">{intent.stop_loss_reference ?? "N/A"}</SemanticValue></div>
                    <div>TP Ref: <SemanticValue kind="profit">{intent.take_profit_reference ?? "N/A"}</SemanticValue></div>
                    <div>Supporting Strategies: {intent.strategy_ids.length}</div>
                  </div>
                </div>
              </div>
            ) : (
              <div className="rounded-lg border border-slate-800 bg-[#0d131f] p-6 text-center text-slate-400">
                Click &quot;Run Selector + Voting&quot; above to evaluate M13 regime routing and M14 correlation-adjusted TradeIntent.
              </div>
            )}
          </div>
        )}

        {tab === "leaderboard" && (
          <div className="rounded-lg border border-slate-800 bg-[#0d131f] p-4 font-mono text-xs text-slate-300">
            <div className="flex items-center gap-2 font-semibold text-amber-300">
              <Filter className="h-4 w-4" />
              Authentic Validation Gate: All {overview?.total_registered ?? 240} strategies remain UNTESTED (Live Eligible: False) until M15 Backtest &amp; Out-of-Sample validation runs. No synthetic win rates or profit factors are fabricated.
            </div>
          </div>
        )}
      </div>
    </TerminalShell>
  );
}
