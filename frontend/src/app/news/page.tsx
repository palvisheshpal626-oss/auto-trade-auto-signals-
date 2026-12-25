"use client";

import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  Calendar,
  CheckCircle2,
  Clock,
  Globe,
  RefreshCw,
  Search,
  ShieldAlert,
} from "lucide-react";
import { StatusBadge } from "@/components/StatusBadge";
import { TerminalShell } from "@/components/TerminalShell";
import { getApiBaseUrl } from "@/lib/api";
import { useSystemStatus } from "@/lib/useSystemStatus";

interface SentimentResult {
  positive_prob: number;
  negative_prob: number;
  neutral_prob: number;
  dominant_sentiment: "POSITIVE" | "NEGATIVE" | "NEUTRAL";
  confidence: number;
  inference_mode: string;
}

interface BilingualSummary {
  summary_en: string;
  summary_hi: string;
}

interface ExtractedEntity {
  text: string;
  entity_type: string;
  confidence: number;
  evidence: string;
}

interface SymbolMapping {
  entity: string;
  broker_symbol: string;
  internal_symbol: string;
  market_category: string;
  relationship_type: string;
  confidence: number;
  reason: string;
}

interface NewsArticle {
  article_id: string;
  headline: string;
  description: string;
  article_url: string;
  source_name: string;
  author: string | null;
  published_at_utc: string | null;
  retrieved_at_utc: string;
  category: string;
  credibility_tier: string;
  credibility_score: number;
  verification_status: string;
  verification_evidence: string;
  market_impact: string;
  impact_reasoning: string;
  affected_currencies: string[];
  symbols_mapped: string[];
  entities: ExtractedEntity[];
  symbol_mappings: SymbolMapping[];
  sentiment: SentimentResult | null;
  summary: BilingualSummary | null;
  duplicate_group_id: string | null;
  related_sources: string[];
}

interface SourceHealth {
  source_id: string;
  name: string;
  source_type: string;
  enabled: boolean;
  status: string;
  last_success_utc: string | null;
  last_error: string | null;
  articles_fetched: number;
}

interface EconomicEvent {
  event_id: string;
  event_name: string;
  country: string;
  currency: string;
  category: string;
  impact_level: "HIGH" | "MEDIUM" | "LOW";
  impact_reason: string;
  scheduled_at_utc: string;
  actual_value: string | null;
  forecast_value: string | null;
  previous_value: string | null;
  revised_previous_value?: string | null;
  unit?: string | null;
  multiplier?: string | null;
  time_mode?: string | null;
  source: string;
  status: string;
  countdown_seconds: number | null;
}

interface MacroLockoutFlag {
  lockout_id: string;
  event_id: string;
  event_name: string;
  currency: string;
  impact_level: string;
  affected_symbols: string[];
  active: boolean;
  restriction_start_utc: string;
  restriction_end_utc: string;
  reason: string;
}

export default function NewsMacroPage() {
  const { data: statusData, error: backendError } = useSystemStatus();
  const [activeTab, setActiveTab] = useState<"feed" | "calendar" | "overview">("feed");
  const [articles, setArticles] = useState<NewsArticle[]>([]);
  const [selectedArticle, setSelectedArticle] = useState<NewsArticle | null>(null);
  const [sources, setSources] = useState<SourceHealth[]>([]);
  const [events, setEvents] = useState<EconomicEvent[]>([]);
  const [selectedEvent, setSelectedEvent] = useState<EconomicEvent | null>(null);
  const [lockouts, setLockouts] = useState<MacroLockoutFlag[]>([]);
  const [calRange, setCalRange] = useState<"today" | "week" | "month" | "all">("week");
  const [searchQuery, setSearchQuery] = useState("");
  const [currencyFilter, setCurrencyFilter] = useState("");
  const [sentimentFilter, setSentimentFilter] = useState("");
  const [loading, setLoading] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [lastSyncUtc, setLastSyncUtc] = useState<string | null>(null);

  const apiBase = getApiBaseUrl();

  const loadData = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const params = new URLSearchParams({ limit: "50" });
      if (currencyFilter) params.set("currency", currencyFilter);
      if (sentimentFilter) params.set("sentiment", sentimentFilter);

      const newsEndpoint = searchQuery.trim()
        ? `${apiBase}/api/v1/news/search?q=${encodeURIComponent(searchQuery.trim())}`
        : `${apiBase}/api/v1/news?${params.toString()}`;

      const calEndpoint =
        calRange === "all"
          ? `${apiBase}/api/v1/calendar/events`
          : `${apiBase}/api/v1/calendar/${calRange}`;

      const [newsRes, healthRes, calRes, lockRes] = await Promise.all([
        fetch(newsEndpoint, { cache: "no-store" }),
        fetch(`${apiBase}/api/v1/news/source-health`, { cache: "no-store" }),
        fetch(calEndpoint, { cache: "no-store" }),
        fetch(`${apiBase}/api/v1/calendar/restrictions`, { cache: "no-store" }),
      ]);

      if (newsRes.ok) {
        const nd = (await newsRes.json()) as { articles?: NewsArticle[] };
        const list = nd.articles ?? [];
        setArticles(list);
        if (list.length > 0 && !selectedArticle) {
          setSelectedArticle(list[0]);
        }
      }
      if (healthRes.ok) {
        const hd = (await healthRes.json()) as {
          last_sync_utc?: string | null;
          sources?: SourceHealth[];
        };
        setSources(hd.sources ?? []);
        setLastSyncUtc(hd.last_sync_utc ?? null);
      }
      if (calRes.ok) {
        const cd = (await calRes.json()) as { events?: EconomicEvent[] };
        const evList = cd.events ?? [];
        setEvents(evList);
        if (evList.length > 0 && !selectedEvent) {
          setSelectedEvent(evList[0]);
        }
      }
      if (lockRes.ok) {
        const ld = (await lockRes.json()) as { restrictions?: MacroLockoutFlag[] };
        setLockouts(ld.restrictions ?? []);
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to load news & macro data.");
    } finally {
      setLoading(false);
    }
  }, [apiBase, calRange, currencyFilter, searchQuery, sentimentFilter, selectedArticle, selectedEvent]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleSyncNow = async () => {
    setSyncing(true);
    setErrorMsg(null);
    try {
      const [res, calRes] = await Promise.all([
        fetch(`${apiBase}/api/v1/news/sync`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({}),
        }),
        fetch(`${apiBase}/api/v1/calendar/sync`, { method: "POST" }),
      ]);
      if (!res.ok && !calRes.ok) {
        throw new Error(`Sync failed (news HTTP ${res.status}, calendar HTTP ${calRes.status})`);
      }
      await loadData();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Sync failed.");
    } finally {
      setSyncing(false);
    }
  };

  const posCount = articles.filter((a) => a.sentiment?.dominant_sentiment === "POSITIVE").length;
  const negCount = articles.filter((a) => a.sentiment?.dominant_sentiment === "NEGATIVE").length;
  const neuCount = articles.filter((a) => a.sentiment?.dominant_sentiment === "NEUTRAL").length;
  const activeLockouts = lockouts.filter((l) => l.active);
  const nextHighEvent = events.find(
    (e) => e.impact_level === "HIGH" && (e.countdown_seconds ?? -1) > 0,
  );

  const formatCountdown = (seconds: number | null) => {
    if (seconds === null) return "N/A";
    if (seconds < 0) return `${Math.abs(Math.floor(seconds / 60))}m ago`;
    const h = Math.floor(seconds / 3600);
    const m = Math.floor((seconds % 3600) / 60);
    return h > 0 ? `T-${h}h ${m}m` : `T-${m}m`;
  };

  return (
    <TerminalShell statusData={statusData} backendError={backendError}>
      <div className="space-y-4">
        {/* Header Bar */}
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-800 bg-[#0d131f] p-4">
          <div>
            <div className="flex items-center gap-2">
              <Globe className="h-5 w-5 text-cyan-400" />
              <h1 className="text-lg font-semibold text-slate-100">
                Global News Intelligence & Economic Calendar (M09 + M10)
              </h1>
            </div>
            <p className="mt-0.5 font-mono text-xs text-slate-400">
              Multi-Source News • RapidFuzz Dedup • FinBERT / Lexicon Sentiment • EN + HI Summaries • UTC Macro Lockout Guard
            </p>
          </div>
          <div className="flex items-center gap-2">
            {lastSyncUtc && (
              <span className="font-mono text-[11px] text-slate-400">
                Last sync: {new Date(lastSyncUtc).toUTCString()}
              </span>
            )}
            <button
              onClick={() => void handleSyncNow()}
              disabled={syncing}
              className="flex items-center gap-1.5 rounded border border-cyan-500/40 bg-cyan-500/10 px-3 py-1.5 font-mono text-xs font-medium text-cyan-300 hover:bg-cyan-500/20 disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${syncing ? "animate-spin" : ""}`} />
              {syncing ? "Syncing..." : "Sync Feeds Now"}
            </button>
          </div>
        </div>

        {/* Active Macro Lockout Banner */}
        {activeLockouts.length > 0 && (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-500/40 bg-amber-500/10 px-4 py-2.5">
            <div className="flex items-center gap-2 text-amber-300">
              <ShieldAlert className="h-4 w-4 shrink-0" />
              <span className="font-mono text-xs font-semibold">
                MACRO RESTRICTION ACTIVE ({activeLockouts.length}):
              </span>
              <span className="text-xs text-amber-200">
                {activeLockouts.map((l) => `${l.currency} (${l.event_name})`).join(" | ")}
              </span>
            </div>
          </div>
        )}

        {errorMsg && (
          <div className="rounded border border-rose-500/40 bg-rose-500/10 px-3 py-2 font-mono text-xs text-rose-300">
            {errorMsg}
          </div>
        )}

        {/* Navigation Tabs */}
        <div className="flex flex-wrap gap-2 border-b border-slate-800 pb-2">
          {[
            { id: "feed" as const, label: `Global News Feed (${articles.length})` },
            { id: "calendar" as const, label: `Economic Calendar (${events.length})` },
            { id: "overview" as const, label: `Overview & Source Health (${sources.length})` },
          ].map((tab) => (
            <button
              key={tab.id}
              onClick={() => setActiveTab(tab.id)}
              className={`rounded px-3 py-1.5 font-mono text-xs font-medium transition-colors ${
                activeTab === tab.id
                  ? "border border-cyan-500/40 bg-cyan-500/15 text-cyan-300"
                  : "border border-slate-800 bg-[#0d131f] text-slate-400 hover:text-slate-200"
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        {/* TAB 1: GLOBAL NEWS FEED & DETAILS */}
        {activeTab === "feed" && (
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
            {/* Left: Filters + Feed */}
            <div className="space-y-3 lg:col-span-7">
              <div className="flex flex-wrap gap-2 rounded-lg border border-slate-800 bg-[#0d131f] p-3">
                <div className="relative flex-1 min-w-[180px]">
                  <Search className="absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-500" />
                  <input
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    placeholder="Search headlines, central banks, crypto..."
                    className="w-full rounded border border-slate-700 bg-[#070b12] py-1.5 pl-8 pr-3 font-mono text-xs text-slate-200 placeholder:text-slate-500 focus:border-cyan-500 focus:outline-none"
                  />
                </div>
                <select
                  value={currencyFilter}
                  onChange={(e) => setCurrencyFilter(e.target.value)}
                  className="rounded border border-slate-700 bg-[#070b12] px-2.5 py-1.5 font-mono text-xs text-slate-200"
                >
                  <option value="">All Currencies</option>
                  {["USD", "EUR", "GBP", "JPY", "INR", "BTC", "ETH"].map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </select>
                <select
                  value={sentimentFilter}
                  onChange={(e) => setSentimentFilter(e.target.value)}
                  className="rounded border border-slate-700 bg-[#070b12] px-2.5 py-1.5 font-mono text-xs text-slate-200"
                >
                  <option value="">All Sentiments</option>
                  <option value="POSITIVE">POSITIVE</option>
                  <option value="NEUTRAL">NEUTRAL</option>
                  <option value="NEGATIVE">NEGATIVE</option>
                </select>
              </div>

              <div className="space-y-2">
                {loading && articles.length === 0 ? (
                  <div className="rounded-lg border border-slate-800 bg-[#0d131f] p-6 text-center font-mono text-xs text-slate-400">
                    Loading news intelligence...
                  </div>
                ) : articles.length === 0 ? (
                  <div className="rounded-lg border border-slate-800 bg-[#0d131f] p-6 text-center font-mono text-xs text-slate-400">
                    No news articles ingested yet. Click &quot;Sync Feeds Now&quot; to fetch live RSS &amp; GDELT feeds.
                  </div>
                ) : (
                  articles.map((art) => {
                    const isSelected = selectedArticle?.article_id === art.article_id;
                    const sent = art.sentiment?.dominant_sentiment ?? "NEUTRAL";
                    const sentColor =
                      sent === "POSITIVE"
                        ? "text-emerald-300 border-emerald-500/40 bg-emerald-500/10"
                        : sent === "NEGATIVE"
                          ? "text-rose-300 border-rose-500/40 bg-rose-500/10"
                          : "text-slate-300 border-slate-700 bg-slate-800/50";
                    return (
                      <button
                        key={art.article_id}
                        onClick={() => setSelectedArticle(art)}
                        className={`w-full rounded-lg border p-3 text-left transition-colors ${
                          isSelected
                            ? "border-cyan-500/60 bg-cyan-500/10"
                            : "border-slate-800 bg-[#0d131f] hover:border-slate-700"
                        }`}
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-mono text-[11px] font-semibold text-cyan-300">
                            {art.source_name}
                          </span>
                          <div className="flex items-center gap-1.5 font-mono text-[10px]">
                            <span className={`rounded border px-1.5 py-0.5 ${sentColor}`}>
                              {sent}
                            </span>
                            <span className="rounded border border-slate-700 bg-slate-800 px-1.5 py-0.5 text-slate-300">
                              {art.verification_status}
                            </span>
                            <span className="rounded border border-slate-700 bg-slate-800 px-1.5 py-0.5 text-slate-400">
                              {art.market_impact}
                            </span>
                          </div>
                        </div>
                        <h3 className="mt-1.5 text-sm font-medium text-slate-100">{art.headline}</h3>
                        <div className="mt-2 flex flex-wrap items-center justify-between gap-2 font-mono text-[10px] text-slate-400">
                          <span>
                            {art.affected_currencies.length > 0
                              ? `Currencies: ${art.affected_currencies.join(", ")}`
                              : "General Macro"}
                          </span>
                          <span>
                            {art.published_at_utc
                              ? new Date(art.published_at_utc).toUTCString()
                              : "Published time N/A"}
                          </span>
                        </div>
                      </button>
                    );
                  })
                )}
              </div>
            </div>

            {/* Right: News Details Panel */}
            <div className="lg:col-span-5">
              {selectedArticle ? (
                <div className="sticky top-16 space-y-4 rounded-lg border border-slate-800 bg-[#0d131f] p-4">
                  <div className="flex items-start justify-between gap-2 border-b border-slate-800 pb-3">
                    <div>
                      <span className="font-mono text-[11px] text-cyan-300">
                        {selectedArticle.source_name} • {selectedArticle.credibility_tier} (
                        {(selectedArticle.credibility_score * 100).toFixed(0)}%)
                      </span>
                      <h2 className="mt-1 text-base font-semibold text-slate-100">
                        {selectedArticle.headline}
                      </h2>
                    </div>
                  </div>

                  {/* Bilingual Summaries */}
                  {selectedArticle.summary && (
                    <div className="space-y-2 rounded border border-slate-800 bg-[#070b12] p-3">
                      <div className="font-mono text-[11px] font-semibold text-slate-300">
                        ENGLISH SUMMARY
                      </div>
                      <p className="text-xs leading-relaxed text-slate-300">
                        {selectedArticle.summary.summary_en}
                      </p>
                      <div className="pt-2 font-mono text-[11px] font-semibold text-cyan-300">
                        हिन्दी सारांश (HINDI SUMMARY)
                      </div>
                      <p className="text-xs leading-relaxed text-slate-200">
                        {selectedArticle.summary.summary_hi}
                      </p>
                    </div>
                  )}

                  {/* Sentiment Breakdown */}
                  {selectedArticle.sentiment && (
                    <div className="rounded border border-slate-800 bg-[#070b12] p-3">
                      <div className="flex items-center justify-between font-mono text-[11px]">
                        <span className="font-semibold text-slate-300">SENTIMENT ANALYSIS</span>
                        <span className="text-slate-400">
                          {selectedArticle.sentiment.inference_mode}
                        </span>
                      </div>
                      <div className="mt-2 grid grid-cols-3 gap-2 font-mono text-xs">
                        <div className="rounded bg-emerald-500/10 p-2 text-emerald-300">
                          POS: {(selectedArticle.sentiment.positive_prob * 100).toFixed(1)}%
                        </div>
                        <div className="rounded bg-slate-800 p-2 text-slate-300">
                          NEU: {(selectedArticle.sentiment.neutral_prob * 100).toFixed(1)}%
                        </div>
                        <div className="rounded bg-rose-500/10 p-2 text-rose-300">
                          NEG: {(selectedArticle.sentiment.negative_prob * 100).toFixed(1)}%
                        </div>
                      </div>
                    </div>
                  )}

                  {/* Entities & M01 Symbol Mappings */}
                  <div className="space-y-2">
                    <div className="font-mono text-[11px] font-semibold text-slate-300">
                      EXTRACTED ENTITIES &amp; M01 SYMBOL MAPPINGS
                    </div>
                    {selectedArticle.entities.length === 0 ? (
                      <p className="font-mono text-xs text-slate-500">No specific entities extracted.</p>
                    ) : (
                      <div className="flex flex-wrap gap-1.5">
                        {selectedArticle.entities.map((ent, idx) => (
                          <span
                            key={`${ent.text}-${idx}`}
                            className="rounded border border-slate-700 bg-slate-800/70 px-2 py-0.5 font-mono text-[11px] text-slate-200"
                          >
                            {ent.text} <span className="text-slate-400">({ent.entity_type})</span>
                          </span>
                        ))}
                      </div>
                    )}
                    {selectedArticle.symbol_mappings.length > 0 && (
                      <div className="mt-2 space-y-1">
                        {selectedArticle.symbol_mappings.slice(0, 8).map((m, idx) => (
                          <div
                            key={`${m.broker_symbol}-${idx}`}
                            className="flex items-center justify-between rounded border border-slate-800 bg-[#070b12] px-2.5 py-1 font-mono text-[11px]"
                          >
                            <span className="text-cyan-300">{m.broker_symbol}</span>
                            <span className="text-slate-400">
                              {m.relationship_type} • {m.entity}
                            </span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>

                  {/* Verification Evidence */}
                  <div className="rounded border border-slate-800 bg-[#070b12] p-3 font-mono text-[11px] text-slate-400">
                    <div>
                      <span className="text-slate-300">Verification:</span>{" "}
                      {selectedArticle.verification_evidence}
                    </div>
                    <div className="mt-1">
                      <span className="text-slate-300">Impact Reasoning:</span>{" "}
                      {selectedArticle.impact_reasoning}
                    </div>
                    <a
                      href={selectedArticle.article_url}
                      target="_blank"
                      rel="noreferrer"
                      className="mt-2 inline-block text-cyan-400 hover:underline"
                    >
                      Open Original Source →
                    </a>
                  </div>
                </div>
              ) : (
                <div className="rounded-lg border border-slate-800 bg-[#0d131f] p-6 text-center font-mono text-xs text-slate-500">
                  Select a news article to inspect entities, FinBERT sentiment, and Hindi/English summaries.
                </div>
              )}
            </div>
          </div>
        )}

        {/* TAB 2: ECONOMIC CALENDAR & LOCKOUTS */}
        {activeTab === "calendar" && (
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
            <div className="space-y-3 lg:col-span-8">
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800 bg-[#0d131f] p-3">
                <div className="flex gap-1.5">
                  {(["today", "week", "month", "all"] as const).map((r) => (
                    <button
                      key={r}
                      onClick={() => setCalRange(r)}
                      className={`rounded px-2.5 py-1 font-mono text-xs uppercase ${
                        calRange === r
                          ? "border border-cyan-500/40 bg-cyan-500/15 text-cyan-300"
                          : "border border-slate-700 bg-[#070b12] text-slate-400"
                      }`}
                    >
                      {r}
                    </button>
                  ))}
                </div>
                {nextHighEvent && (
                  <div className="flex items-center gap-1.5 font-mono text-xs text-amber-300">
                    <Clock className="h-3.5 w-3.5" />
                    Next High-Impact: {nextHighEvent.currency} {nextHighEvent.event_name} (
                    {formatCountdown(nextHighEvent.countdown_seconds)})
                  </div>
                )}
              </div>

              <div className="overflow-x-auto rounded-lg border border-slate-800 bg-[#0d131f]">
                <table className="w-full text-left font-mono text-xs">
                  <thead className="border-b border-slate-800 bg-[#070b12] text-[11px] text-slate-400">
                    <tr>
                      <th className="px-3 py-2">UTC Time</th>
                      <th className="px-3 py-2">CCY</th>
                      <th className="px-3 py-2">Impact</th>
                      <th className="px-3 py-2">Event</th>
                      <th className="px-3 py-2">Forecast / Prev</th>
                      <th className="px-3 py-2">Countdown</th>
                      <th className="px-3 py-2">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {events.length === 0 ? (
                      <tr>
                        <td colSpan={7} className="px-3 py-6 text-center text-slate-400">
                          No economic calendar events loaded for this range.
                        </td>
                      </tr>
                    ) : (
                      events.map((ev) => {
                        const evLockout = lockouts.find((l) => l.event_id === ev.event_id && l.active);
                        return (
                        <tr
                          key={ev.event_id}
                          onClick={() => setSelectedEvent(ev)}
                          className={`cursor-pointer hover:bg-slate-800/40 ${
                            selectedEvent?.event_id === ev.event_id ? "bg-cyan-500/10" : ""
                          }`}
                        >
                          <td className="px-3 py-2 text-slate-300">
                            {ev.time_mode && ev.time_mode !== "exact"
                              ? `${new Date(ev.scheduled_at_utc).toISOString().slice(0, 10)} (date)`
                              : new Date(ev.scheduled_at_utc).toISOString().slice(0, 16).replace("T", " ")}
                          </td>
                          <td className="px-3 py-2 font-semibold text-cyan-300">
                            {ev.country ? `${ev.country}/` : ""}{ev.currency}
                          </td>
                          <td className="px-3 py-2">
                            <span
                              className={`rounded px-1.5 py-0.5 text-[10px] ${
                                ev.impact_level === "HIGH"
                                  ? "bg-rose-500/20 text-rose-300"
                                  : ev.impact_level === "MEDIUM"
                                    ? "bg-amber-500/20 text-amber-300"
                                    : "bg-slate-800 text-slate-300"
                              }`}
                            >
                              {ev.impact_level}
                            </span>
                          </td>
                          <td className="px-3 py-2 text-slate-100">{ev.event_name}</td>
                          <td className="px-3 py-2 text-slate-400">
                            {ev.forecast_value ?? "—"} / {ev.previous_value ?? "—"}
                            {ev.revised_previous_value ? ` (rev ${ev.revised_previous_value})` : ""}
                            {ev.multiplier ? ` [${ev.multiplier}]` : ""}
                          </td>
                          <td className="px-3 py-2 text-slate-300">
                            {formatCountdown(ev.countdown_seconds)}
                          </td>
                          <td className="px-3 py-2">
                            <span
                              className={`rounded px-1.5 py-0.5 text-[10px] ${
                                evLockout
                                  ? "bg-rose-500/20 text-rose-300"
                                  : "bg-emerald-500/15 text-emerald-300"
                              }`}
                            >
                              {evLockout ? "LOCKED" : ev.status}
                            </span>
                          </td>
                        </tr>
                        );
                      })
                    )}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Event Details Drawer */}
            <div className="lg:col-span-4">
              {selectedEvent ? (
                <div className="space-y-3 rounded-lg border border-slate-800 bg-[#0d131f] p-4">
                  <div className="flex items-center gap-2 font-mono text-xs text-cyan-300">
                    <Calendar className="h-4 w-4" />
                    <span>
                      {selectedEvent.currency} • {selectedEvent.impact_level} IMPACT
                    </span>
                  </div>
                  <h3 className="text-base font-semibold text-slate-100">{selectedEvent.event_name}</h3>
                  <div className="space-y-1.5 rounded border border-slate-800 bg-[#070b12] p-3 font-mono text-xs">
                    <div className="flex justify-between">
                      <span className="text-slate-400">Scheduled (UTC):</span>
                      <span className="text-slate-200">
                        {new Date(selectedEvent.scheduled_at_utc).toUTCString()}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-slate-400">Actual:</span>
                      <span className="text-slate-200">{selectedEvent.actual_value ?? "Pending"}</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-slate-400">Forecast:</span>
                      <span className="text-slate-200">{selectedEvent.forecast_value ?? "N/A"}</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-slate-400">Previous:</span>
                      <span className="text-slate-200">{selectedEvent.previous_value ?? "N/A"}</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-slate-400">Impact Reason:</span>
                      <span className="text-amber-300">{selectedEvent.impact_reason}</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-slate-400">Status:</span>
                      <span className="text-cyan-300">{selectedEvent.status}</span>
                    </div>
                  </div>
                </div>
              ) : (
                <div className="rounded-lg border border-slate-800 bg-[#0d131f] p-6 text-center font-mono text-xs text-slate-500">
                  Select an economic event to inspect its UTC schedule and lockout window.
                </div>
              )}
            </div>
          </div>
        )}

        {/* TAB 3: OVERVIEW & SOURCE HEALTH */}
        {activeTab === "overview" && (
          <div className="space-y-4">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
              <div className="rounded-lg border border-slate-800 bg-[#0d131f] p-3">
                <div className="font-mono text-[11px] text-slate-400">INGESTED ARTICLES</div>
                <div className="mt-1 font-mono text-2xl font-semibold text-slate-100">
                  {articles.length}
                </div>
              </div>
              <div className="rounded-lg border border-slate-800 bg-[#0d131f] p-3">
                <div className="font-mono text-[11px] text-slate-400">SENTIMENT (POS / NEU / NEG)</div>
                <div className="mt-1 font-mono text-lg font-semibold text-cyan-300">
                  {posCount} / {neuCount} / {negCount}
                </div>
              </div>
              <div className="rounded-lg border border-slate-800 bg-[#0d131f] p-3">
                <div className="font-mono text-[11px] text-slate-400">ACTIVE MACRO LOCKOUTS</div>
                <div className="mt-1 font-mono text-2xl font-semibold text-amber-300">
                  {activeLockouts.length}
                </div>
              </div>
              <div className="rounded-lg border border-slate-800 bg-[#0d131f] p-3">
                <div className="font-mono text-[11px] text-slate-400">CONFIGURED SOURCES</div>
                <div className="mt-1 font-mono text-2xl font-semibold text-emerald-300">
                  {sources.length}
                </div>
              </div>
            </div>

            <div className="overflow-x-auto rounded-lg border border-slate-800 bg-[#0d131f]">
              <table className="w-full text-left font-mono text-xs">
                <thead className="border-b border-slate-800 bg-[#070b12] text-[11px] text-slate-400">
                  <tr>
                    <th className="px-3 py-2">Source</th>
                    <th className="px-3 py-2">ID</th>
                    <th className="px-3 py-2">Type</th>
                    <th className="px-3 py-2">Status</th>
                    <th className="px-3 py-2">Fetched</th>
                    <th className="px-3 py-2">Notes</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {sources.map((s) => (
                    <tr key={s.source_id}>
                      <td className="px-3 py-2 font-medium text-slate-100">{s.name}</td>
                      <td className="px-3 py-2 text-slate-300">{s.source_id}</td>
                      <td className="px-3 py-2 text-slate-400">{s.source_type}</td>
                      <td className="px-3 py-2">
                        <StatusBadge status={s.status} />
                      </td>
                      <td className="px-3 py-2 text-slate-300">{s.articles_fetched}</td>
                      <td className="px-3 py-2 text-slate-400">
                        {s.last_error ? (
                          <span className="flex items-center gap-1 text-amber-300">
                            <AlertTriangle className="h-3 w-3" /> {s.last_error}
                          </span>
                        ) : (
                          <span className="flex items-center gap-1 text-emerald-300">
                            <CheckCircle2 className="h-3 w-3" /> Ready
                          </span>
                        )}
                      </td>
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
