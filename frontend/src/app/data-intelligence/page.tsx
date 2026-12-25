"use client";

import { useCallback, useEffect, useState } from "react";
import { Activity, Database, GitBranch, Globe, RefreshCw, Search, ShieldAlert } from "lucide-react";
import { TerminalShell } from "@/components/TerminalShell";
import { getApiBaseUrl } from "@/lib/api";
import { useSystemStatus } from "@/lib/useSystemStatus";

interface ProviderRow {
  id: string;
  name: string;
  category: string;
  api_url: string;
  docs_url: string;
  data_types: string[];
  is_realtime: boolean;
  historical_available: boolean;
  auth_required: boolean;
  api_key_status: string;
  rate_limit_desc: string;
  classification: string;
  status: string;
  reliability_score: number;
  avg_latency_ms: number;
  quota_used_today: number;
  rate_limit_remaining?: number | null;
  rate_limit_limit?: number | null;
  used_weight_1m?: number | null;
  discovered_symbols_count?: number;
  websocket_status?: string;
  last_success_utc?: string | null;
  last_data_timestamp_utc?: string | null;
  last_error?: string | null;
}

interface ScannerGroupRow {
  group: string;
  provider: string;
  scan_id?: string | null;
  total_available: number;
  total_scanned: number;
  currently_scanning?: string | null;
  succeeded: number;
  skipped: number;
  failed: number;
  stale: number;
  opportunity_count: number;
  duration_ms: number;
  last_scan_end_utc?: string | null;
  next_scan_utc?: string | null;
  last_error?: string | null;
}

interface ScannerItem {
  provider: string;
  market: string;
  original_symbol: string;
  bid?: number | null;
  ask?: number | null;
  mid?: number | null;
  last_price?: number | null;
  spread?: number | null;
  change_24h_pct?: number | null;
  volume?: number | null;
  volume_type: string;
  freshness_seconds?: number | null;
  market_state: string;
  data_quality: string;
}

interface OpportunityItem {
  opp_id: string;
  symbol: string;
  market: string;
  provider: string;
  direction: string;
  regime: string;
  mtf_alignment: string;
  strategy: string;
  timeframe: string;
  rank_score: number;
  entry_ref?: number | null;
  sl_ref?: number | null;
  tp_ref?: number | null;
  rr_ref?: number | null;
  reference_levels_type: string;
  calibration_status: string;
  expected_net_value?: number | null;
  event_risk_flags: string[];
  explanation: string;
  rejection_reasons: string[];
  execution_eligible: boolean;
}

interface CurrencyStrengthRow {
  currency: string;
  strength_score: number | null;
  pairs_sampled: number;
}

interface MultiMarketOverview {
  totals: {
    total_supported_instruments: number;
    crypto_spot_instruments: number;
    crypto_futures_instruments: number;
    biquote_active_7d_instruments: number;
    biquote_forex_instruments: number;
    mt5_broker_instruments: number;
    sampled_open_markets: number;
    sampled_closed_markets: number;
    sampled_stale_markets: number;
    live_providers: number;
    disconnected_providers: number;
  };
  websocket: {
    binance_spot_status: string;
    binance_spot_symbols_streaming: number;
    binance_spot_last_msg_utc?: string | null;
    binance_futures_status: string;
    biquote_signalr_available: boolean;
  };
  scanner_groups: ScannerGroupRow[];
  forex_intelligence?: {
    session?: { label: string; market_closed_weekend: boolean };
    data_mode?: string;
    usd_strength?: { score: number | null; label: string };
    currency_strength?: CurrencyStrengthRow[];
    upcoming_calendar_events_count?: number;
  };
  btc_crypto_intel?: {
    spot?: { mid_price?: number | null; orderbook_imbalance?: number | null; trade_aggressor_imbalance?: number | null };
    futures?: {
      mid_price?: number | null;
      mark_price?: number | null;
      basis_pct_vs_spot?: number | null;
      last_funding_rate?: number | null;
      annualized_funding_pct?: number | null;
      open_interest?: number | null;
      long_short_account_ratio?: number | null;
    };
    detections?: string[];
  } | null;
  top_opportunities: OpportunityItem[];
}

interface GitHubRepo {
  full_name: string;
  url: string;
  category: string;
  stars: number;
  language?: string | null;
  license?: string | null;
  recommendation: string;
  security_review: string;
}

interface ReviewItem {
  id: string;
  name: string;
  why_useful: string;
  license: string;
  cost: string;
  status: string;
}

interface OverviewPayload {
  total_discovered_providers: number;
  connected_providers: number;
  healthy_providers: number;
  failed_providers: number;
  rate_limited_providers: number;
  active_data_streams: number;
  available_forex_instruments: number;
  available_crypto_instruments: number;
  historical_data_providers: number;
  realtime_sources: number;
  delayed_sources: number;
  last_sync_utc?: string | null;
  fallback_events_count: number;
  discovered_github_repos: number;
  pending_integration_reviews: number;
  providers: ProviderRow[];
  github_repos: GitHubRepo[];
  review_queue: ReviewItem[];
  multi_market?: MultiMarketOverview;
}

export default function DataIntelligencePage() {
  const { data: statusData, error: backendError } = useSystemStatus();
  const baseUrl = getApiBaseUrl();

  const [overview, setOverview] = useState<OverviewPayload | null>(null);
  const [scannerItems, setScannerItems] = useState<ScannerItem[]>([]);
  const [groupFilter, setGroupFilter] = useState<string>("");
  const [searchFilter, setSearchFilter] = useState<string>("");
  const [selectedAnalysis, setSelectedAnalysis] = useState<Record<string, unknown> | null>(null);
  const [analyzingSym, setAnalyzingSym] = useState<string | null>(null);
  const [probing, setProbing] = useState(false);
  const [refreshingMM, setRefreshingMM] = useState(false);
  const [researching, setResearching] = useState(false);
  const [fusionQuote, setFusionQuote] = useState<Record<string, unknown> | null>(null);
  const [actionMsg, setActionMsg] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    try {
      const qs = new URLSearchParams({ limit: "60" });
      if (groupFilter) qs.set("group", groupFilter);
      if (searchFilter.trim()) qs.set("search", searchFilter.trim());
      const [ovRes, fqRes, scRes] = await Promise.all([
        fetch(`${baseUrl}/api/v1/data-intelligence/overview`, { cache: "no-store" }),
        fetch(`${baseUrl}/api/v1/data-intelligence/fusion/crypto-quote?symbol=BTCUSDT`, { cache: "no-store" }),
        fetch(`${baseUrl}/api/v1/data-intelligence/multi-market/scanner?${qs.toString()}`, { cache: "no-store" }),
      ]);
      if (ovRes.ok) setOverview(await ovRes.json());
      if (fqRes.ok) setFusionQuote(await fqRes.json());
      if (scRes.ok) {
        const sd = await scRes.json();
        setScannerItems(sd.items ?? []);
      }
    } catch {
      // handled by status banner
    }
  }, [baseUrl, groupFilter, searchFilter]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  async function handleProbeAll() {
    setProbing(true);
    setActionMsg(null);
    try {
      const r = await fetch(`${baseUrl}/api/v1/data-intelligence/probe-all`, { method: "POST" });
      if (r.ok) {
        setActionMsg("Live health probes completed across all registered providers.");
        await loadData();
      }
    } finally {
      setProbing(false);
    }
  }

  async function handleRefreshMultiMarket() {
    setRefreshingMM(true);
    setActionMsg(null);
    try {
      const r = await fetch(`${baseUrl}/api/v1/data-intelligence/multi-market/refresh`, { method: "POST" });
      if (r.ok) {
        const d = await r.json();
        setActionMsg(
          `Multi-market refresh finished: Spot ${d.discovered?.CRYPTO_SPOT ?? 0}, Futures ${d.discovered?.CRYPTO_FUTURES ?? 0}, biquote ${d.discovered?.FOREX_BIQUOTE ?? 0}, MT5 ${d.discovered?.MT5_BROKER ?? 0}, ${d.opportunities_count ?? 0} ranked opportunities.`,
        );
        await loadData();
      }
    } finally {
      setRefreshingMM(false);
    }
  }

  async function handleAnalyzeSymbol(sym: string, market: string) {
    setAnalyzingSym(sym);
    try {
      const r = await fetch(
        `${baseUrl}/api/v1/data-intelligence/multi-market/analyze/${encodeURIComponent(sym)}?market=${encodeURIComponent(market)}`,
        { cache: "no-store" },
      );
      if (r.ok) {
        setSelectedAnalysis(await r.json());
      }
    } finally {
      setAnalyzingSym(null);
    }
  }

  async function handleGitHubResearch() {
    setResearching(true);
    setActionMsg(null);
    try {
      const r = await fetch(`${baseUrl}/api/v1/data-intelligence/research/github`, { method: "POST" });
      if (r.ok) {
        const d = await r.json();
        setActionMsg(`GitHub discovery finished: ${d.discovered_count} candidates inspected.`);
        await loadData();
      }
    } finally {
      setResearching(false);
    }
  }

  async function handleReviewDecision(id: string, decision: "APPROVED" | "REJECTED") {
    const r = await fetch(`${baseUrl}/api/v1/data-intelligence/reviews/${id}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ decision }),
    });
    if (r.ok) {
      setActionMsg(`Review ${id} marked ${decision}.`);
      await loadData();
    }
  }

  const mm = overview?.multi_market;
  const totals = mm?.totals;
  const fx = mm?.forex_intelligence;
  const btc = mm?.btc_crypto_intel;

  return (
    <TerminalShell statusData={statusData} backendError={backendError}>
      <div className="space-y-4 font-mono text-xs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h1 className="flex items-center gap-2 text-lg font-bold text-slate-100">
              <Database className="h-5 w-5 text-cyan-400" />
              Multi-Market AI Intelligence & Provider Registry
            </h1>
            <p className="text-[11px] text-slate-400">
              Binance Spot, Binance USD-M Futures, biquote.io Forex/Calendar (57 countries), and authoritative MT5 DEMO IPC. Read-only analytics — MT5 LIVE disabled.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={refreshingMM}
              onClick={() => void handleRefreshMultiMarket()}
              className="flex items-center gap-1 rounded border border-indigo-500/40 bg-indigo-500/15 px-3 py-1.5 text-indigo-300 hover:bg-indigo-500/25 disabled:opacity-50"
            >
              <Globe className={`h-3.5 w-3.5 ${refreshingMM ? "animate-spin" : ""}`} />
              {refreshingMM ? "Refreshing..." : "Refresh Multi-Market"}
            </button>
            <button
              type="button"
              disabled={probing}
              onClick={() => void handleProbeAll()}
              className="flex items-center gap-1 rounded border border-cyan-500/40 bg-cyan-500/15 px-3 py-1.5 text-cyan-300 hover:bg-cyan-500/25 disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${probing ? "animate-spin" : ""}`} />
              {probing ? "Probing..." : "Probe All Providers"}
            </button>
            <button
              type="button"
              disabled={researching}
              onClick={() => void handleGitHubResearch()}
              className="flex items-center gap-1 rounded border border-emerald-500/40 bg-emerald-500/15 px-3 py-1.5 text-emerald-300 hover:bg-emerald-500/25 disabled:opacity-50"
            >
              <GitBranch className="h-3.5 w-3.5" />
              {researching ? "Researching..." : "Run GitHub Discovery"}
            </button>
          </div>
        </div>

        {actionMsg && (
          <div className="rounded border border-cyan-500/30 bg-cyan-500/10 p-2 text-cyan-200">
            {actionMsg}
          </div>
        )}

        {/* Multi-Market Universe KPI Strip */}
        <div className="grid grid-cols-2 gap-2 md:grid-cols-4 lg:grid-cols-8">
          {[
            ["Total Supported", totals?.total_supported_instruments ?? 0, "text-cyan-300"],
            ["Crypto Spot", totals?.crypto_spot_instruments ?? 0, "text-emerald-300"],
            ["Crypto Futures", totals?.crypto_futures_instruments ?? 0, "text-amber-300"],
            ["biquote 7d Active", totals?.biquote_active_7d_instruments ?? 0, "text-slate-100"],
            ["biquote Forex", totals?.biquote_forex_instruments ?? 0, "text-sky-300"],
            ["MT5 Broker", totals?.mt5_broker_instruments ?? 0, "text-indigo-300"],
            ["Open / Closed", `${totals?.sampled_open_markets ?? 0} / ${totals?.sampled_closed_markets ?? 0}`, "text-slate-100"],
            ["Live / Disc. Prov.", `${totals?.live_providers ?? 0} / ${totals?.disconnected_providers ?? 0}`, "text-slate-100"],
          ].map(([label, val, cls]) => (
            <div key={String(label)} className="rounded border border-slate-800 bg-[#0b101b] p-2">
              <div className="text-[10px] text-slate-500">{label}</div>
              <div className={`mt-0.5 text-sm font-bold ${cls}`}>{val}</div>
            </div>
          ))}
        </div>

        {/* Scanner Groups & WebSocket Telemetry */}
        <div className="overflow-x-auto rounded border border-slate-800 bg-[#0b101b] p-3">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <span className="flex items-center gap-1.5 font-semibold text-slate-200">
              <Activity className="h-4 w-4 text-cyan-400" />
              Multi-Market Scanner Groups
            </span>
            <span className="text-[11px] text-slate-400">
              Spot WS:{" "}
              <span className={mm?.websocket.binance_spot_status === "CONNECTED" ? "text-emerald-400" : "text-amber-400"}>
                {mm?.websocket.binance_spot_status ?? "IDLE"} ({mm?.websocket.binance_spot_symbols_streaming ?? 0} syms)
              </span>{" "}
              · Futures WS: <span className="text-amber-300">{mm?.websocket.binance_futures_status ?? "REST_FALLBACK"}</span>
            </span>
          </div>
          <table className="w-full text-left text-[11px]">
            <thead className="border-b border-slate-800 text-slate-500">
              <tr>
                <th className="py-1">Group</th>
                <th className="py-1">Provider</th>
                <th className="py-1">Available</th>
                <th className="py-1">Scanned</th>
                <th className="py-1">OK</th>
                <th className="py-1">Skipped</th>
                <th className="py-1">Failed</th>
                <th className="py-1">Stale</th>
                <th className="py-1">Duration</th>
                <th className="py-1">Next Scan (UTC)</th>
              </tr>
            </thead>
            <tbody>
              {(mm?.scanner_groups ?? []).map((g) => (
                <tr key={g.group} className="border-b border-slate-800/60">
                  <td className="py-1.5 font-semibold text-cyan-300">{g.group}</td>
                  <td className="py-1.5 text-slate-300">{g.provider}</td>
                  <td className="py-1.5">{g.total_available}</td>
                  <td className="py-1.5">{g.total_scanned}</td>
                  <td className="py-1.5 text-emerald-400">{g.succeeded}</td>
                  <td className="py-1.5 text-slate-400">{g.skipped}</td>
                  <td className="py-1.5 text-rose-400">{g.failed}</td>
                  <td className="py-1.5 text-amber-400">{g.stale}</td>
                  <td className="py-1.5">{g.duration_ms} ms</td>
                  <td className="py-1.5 text-slate-400">{g.next_scan_utc ? g.next_scan_utc.slice(11, 19) : "--"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {/* Crypto BTC Spot vs Futures + Forex Session/USD Strength */}
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <div className="rounded border border-slate-800 bg-[#0b101b] p-3">
            <div className="mb-2 font-semibold text-emerald-300">Crypto Intelligence (BTCUSDT Spot vs USD-M Futures)</div>
            <div className="grid grid-cols-2 gap-2 text-[11px]">
              <div>Spot Mid: <span className="text-slate-100">{btc?.spot?.mid_price ?? "—"}</span></div>
              <div>Futures Mark: <span className="text-slate-100">{btc?.futures?.mark_price ?? "—"}</span></div>
              <div>Basis vs Spot: <span className="text-cyan-300">{btc?.futures?.basis_pct_vs_spot != null ? `${btc.futures.basis_pct_vs_spot}%` : "—"}</span></div>
              <div>Funding (8h): <span className="text-amber-300">{btc?.futures?.last_funding_rate ?? "—"}</span></div>
              <div>Open Interest: <span className="text-slate-100">{btc?.futures?.open_interest ?? "—"}</span></div>
              <div>L/S Account Ratio: <span className="text-slate-100">{btc?.futures?.long_short_account_ratio ?? "—"}</span></div>
              <div>OB Imbalance (L2): <span className="text-slate-100">{btc?.spot?.orderbook_imbalance ?? "—"}</span></div>
              <div>Trade Delta: <span className="text-slate-100">{btc?.spot?.trade_aggressor_imbalance ?? "—"}</span></div>
            </div>
            {(btc?.detections?.length ?? 0) > 0 && (
              <div className="mt-2 flex flex-wrap gap-1">
                {btc?.detections?.map((d) => (
                  <span key={d} className="rounded bg-amber-500/15 px-1.5 py-0.5 text-[10px] text-amber-300">{d}</span>
                ))}
              </div>
            )}
          </div>

          <div className="rounded border border-slate-800 bg-[#0b101b] p-3">
            <div className="mb-2 flex items-center justify-between">
              <span className="font-semibold text-sky-300">Forex Intelligence & Calendar Exposure</span>
              <span className="text-[10px] text-slate-400">
                Session: {fx?.session?.label ?? "--"} · Mode: {fx?.data_mode ?? "--"} · Events: {fx?.upcoming_calendar_events_count ?? 0}
              </span>
            </div>
            <div className="mb-2 text-[11px]">
              USD Strength:{" "}
              <span className="font-semibold text-cyan-300">
                {fx?.usd_strength?.label ?? "UNAVAILABLE"} ({fx?.usd_strength?.score ?? "—"})
              </span>
            </div>
            <div className="grid grid-cols-4 gap-1.5 text-[10px]">
              {(fx?.currency_strength ?? []).map((cs) => (
                <div key={cs.currency} className="rounded border border-slate-800 bg-slate-950/60 px-2 py-1">
                  <span className="font-bold text-slate-200">{cs.currency}</span>{" "}
                  <span className={cs.strength_score == null ? "text-slate-500" : cs.strength_score >= 0 ? "text-emerald-400" : "text-rose-400"}>
                    {cs.strength_score != null ? `${cs.strength_score >= 0 ? "+" : ""}${cs.strength_score}%` : "—"}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* Ranked Multi-Market Opportunity Feed */}
        <div className="overflow-x-auto rounded border border-slate-800 bg-[#0b101b] p-3">
          <div className="mb-2 flex items-center justify-between">
            <span className="font-semibold text-slate-200">
              Ranked Opportunity Feed (Analytical Reference Only — Non-Executable)
            </span>
            <span className="text-[10px] text-amber-300">M18 validation required before any DEMO order</span>
          </div>
          <table className="w-full text-left text-[11px]">
            <thead className="border-b border-slate-800 text-slate-500">
              <tr>
                <th className="py-1">Symbol</th>
                <th className="py-1">Market</th>
                <th className="py-1">Decision</th>
                <th className="py-1">Regime</th>
                <th className="py-1">Rank</th>
                <th className="py-1">Ref Entry / SL / TP</th>
                <th className="py-1">RR</th>
                <th className="py-1">Cal. Prob</th>
                <th className="py-1">Reason / Notes</th>
              </tr>
            </thead>
            <tbody>
              {(mm?.top_opportunities ?? []).map((o) => (
                <tr key={o.opp_id} className="border-b border-slate-800/60">
                  <td className="py-1.5 font-semibold text-slate-100">{o.symbol}</td>
                  <td className="py-1.5 text-slate-300">{o.market}</td>
                  <td className={`py-1.5 font-bold ${o.direction === "BUY" ? "text-emerald-400" : o.direction === "SELL" ? "text-rose-400" : "text-amber-300"}`}>
                    {o.direction}
                  </td>
                  <td className="py-1.5 text-cyan-300">{o.regime}</td>
                  <td className="py-1.5">{o.rank_score}</td>
                  <td className="py-1.5 text-slate-300">
                    {o.entry_ref ?? "—"} / {o.sl_ref ?? "—"} / {o.tp_ref ?? "—"}
                  </td>
                  <td className="py-1.5">{o.rr_ref ?? "—"}</td>
                  <td className="py-1.5 text-slate-500">{o.calibration_status}</td>
                  <td className="py-1.5 text-slate-400">{o.explanation}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {/* Live Multi-Market Scanner Items + Inline AI Inspector */}
        <div className="overflow-x-auto rounded border border-slate-800 bg-[#0b101b] p-3">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <span className="font-semibold text-slate-200">Normalized Multi-Market Scanner Snapshots ({scannerItems.length})</span>
            <div className="flex items-center gap-2">
              <select
                value={groupFilter}
                onChange={(e) => setGroupFilter(e.target.value)}
                className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-[11px] text-slate-200"
              >
                <option value="">All External Groups</option>
                <option value="CRYPTO_SPOT">CRYPTO_SPOT</option>
                <option value="CRYPTO_FUTURES">CRYPTO_FUTURES</option>
                <option value="FOREX_BIQUOTE">FOREX_BIQUOTE</option>
              </select>
              <div className="flex items-center rounded border border-slate-700 bg-slate-950 px-2 py-1">
                <Search className="mr-1 h-3 w-3 text-slate-500" />
                <input
                  value={searchFilter}
                  onChange={(e) => setSearchFilter(e.target.value)}
                  placeholder="Filter symbol..."
                  className="bg-transparent text-[11px] text-slate-200 outline-none"
                />
              </div>
            </div>
          </div>
          <table className="w-full text-left text-[11px]">
            <thead className="border-b border-slate-800 text-slate-500">
              <tr>
                <th className="py-1">Symbol</th>
                <th className="py-1">Market</th>
                <th className="py-1">Provider</th>
                <th className="py-1">Bid / Ask / Mid</th>
                <th className="py-1">24h %</th>
                <th className="py-1">Volume (Type)</th>
                <th className="py-1">State / Quality</th>
                <th className="py-1">Action</th>
              </tr>
            </thead>
            <tbody>
              {scannerItems.slice(0, 30).map((it) => (
                <tr key={`${it.provider}-${it.market}-${it.original_symbol}`} className="border-b border-slate-800/60">
                  <td className="py-1.5 font-semibold text-slate-100">{it.original_symbol}</td>
                  <td className="py-1.5 text-slate-300">{it.market}</td>
                  <td className="py-1.5 text-slate-400">{it.provider}</td>
                  <td className="py-1.5 text-slate-200">
                    {it.bid ?? "—"} / {it.ask ?? "—"} / {it.mid ?? it.last_price ?? "—"}
                  </td>
                  <td className={`py-1.5 ${it.change_24h_pct == null ? "text-slate-500" : it.change_24h_pct >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                    {it.change_24h_pct != null ? `${it.change_24h_pct >= 0 ? "+" : ""}${it.change_24h_pct.toFixed(2)}%` : "—"}
                  </td>
                  <td className="py-1.5 text-slate-400">
                    {it.volume != null ? `${it.volume.toFixed(2)} (${it.volume_type})` : `N/A (${it.volume_type})`}
                  </td>
                  <td className="py-1.5">
                    <span className={it.data_quality === "VALID" ? "text-emerald-400" : "text-amber-400"}>
                      {it.market_state} / {it.data_quality}
                    </span>
                  </td>
                  <td className="py-1.5">
                    <button
                      type="button"
                      onClick={() => void handleAnalyzeSymbol(it.original_symbol, it.market)}
                      className="rounded border border-cyan-500/40 bg-cyan-500/10 px-2 py-0.5 text-[10px] text-cyan-300 hover:bg-cyan-500/20"
                    >
                      {analyzingSym === it.original_symbol ? "..." : "Analyze"}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>

          {selectedAnalysis && (
            <div className="mt-3 rounded border border-cyan-500/30 bg-slate-950/70 p-3">
              <div className="mb-1 flex items-center justify-between">
                <span className="font-bold text-cyan-300">
                  AI MTF Analysis: {String(selectedAnalysis.symbol)} ({String(selectedAnalysis.market)}) — {String(selectedAnalysis.decision)}
                </span>
                <span className="text-[10px] text-amber-300">{String(selectedAnalysis.reference_levels_type)}</span>
              </div>
              <div className="text-[11px] text-slate-300">{String(selectedAnalysis.explanation)}</div>
              <div className="mt-1 text-[10px] text-slate-400">
                Regime: {String(selectedAnalysis.regime)} · Scope: {String(selectedAnalysis.strategy_scope)} · Provider: {String(selectedAnalysis.provider)}
              </div>
            </div>
          )}
        </div>

        {/* Data Fusion Sample Provenance */}
        {fusionQuote && (
          <div className="rounded border border-slate-800 bg-[#0b101b] p-3">
            <div className="mb-1 flex items-center justify-between">
              <span className="font-semibold text-slate-200">
                Data Fusion Live Provenance Check (BTCUSDT)
              </span>
              <span className="text-[11px] text-emerald-400">
                Selected: {String(fusionQuote.selected_provider ?? "NONE")} (
                {String(fusionQuote.selected_classification ?? "--")})
              </span>
            </div>
            <div className="text-[11px] text-slate-400">
              Divergence: {String(fusionQuote.divergence_pct ?? 0)}% | Divergent:{" "}
              {String(fusionQuote.divergent ?? false)} | MT5 remains authoritative for MT5 execution prices.
            </div>
          </div>
        )}

        {/* Provider Registry Table */}
        <div className="overflow-x-auto rounded border border-slate-800 bg-[#0b101b] p-3">
          <div className="mb-2 font-semibold text-slate-200">Centralized Data Source Registry & Rate-Limit Status</div>
          <table className="w-full text-left text-[11px]">
            <thead className="border-b border-slate-800 text-slate-500">
              <tr>
                <th className="py-1">Provider</th>
                <th className="py-1">Category</th>
                <th className="py-1">Status</th>
                <th className="py-1">Latency</th>
                <th className="py-1">Weight/1m / Limit</th>
                <th className="py-1">Symbols</th>
                <th className="py-1">WS</th>
                <th className="py-1">Auth</th>
                <th className="py-1">Last Error</th>
              </tr>
            </thead>
            <tbody>
              {(overview?.providers ?? []).map((p) => (
                <tr key={p.id} className="border-b border-slate-800/60">
                  <td className="py-1.5 font-semibold text-slate-200">{p.name}</td>
                  <td className="py-1.5 text-slate-300">{p.category}</td>
                  <td className="py-1.5">
                    <span
                      className={`rounded px-1.5 py-0.5 text-[10px] ${
                        p.status === "HEALTHY" || p.status === "CONNECTED"
                          ? "bg-emerald-500/20 text-emerald-300"
                          : p.status === "RATE_LIMITED"
                          ? "bg-amber-500/20 text-amber-300"
                          : "bg-rose-500/20 text-rose-300"
                      }`}
                    >
                      {p.status}
                    </span>
                  </td>
                  <td className="py-1.5">{p.avg_latency_ms} ms</td>
                  <td className="py-1.5 text-slate-400">
                    {p.used_weight_1m ?? "--"} / {p.rate_limit_limit ?? "--"}
                  </td>
                  <td className="py-1.5">{p.discovered_symbols_count ?? 0}</td>
                  <td className="py-1.5 text-cyan-300">{p.websocket_status ?? "--"}</td>
                  <td className="py-1.5">{p.api_key_status}</td>
                  <td className="max-w-[200px] truncate py-1.5 text-rose-300">{p.last_error ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {/* GitHub Discoveries & Pending Review Queue */}
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <div className="rounded border border-slate-800 bg-[#0b101b] p-3">
            <div className="mb-2 font-semibold text-slate-200">
              Inspected GitHub Repositories ({overview?.github_repos.length ?? 0})
            </div>
            <div className="space-y-2">
              {(overview?.github_repos ?? []).map((g) => (
                <div key={g.full_name} className="rounded border border-slate-800/80 bg-slate-950/60 p-2">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-cyan-300">{g.full_name}</span>
                    <span className="text-slate-400">
                      ★ {g.stars} | {g.license ?? "NONE"} | {g.recommendation}
                    </span>
                  </div>
                  <div className="mt-1 text-[10px] text-slate-400">{g.security_review}</div>
                </div>
              ))}
            </div>
          </div>

          <div className="rounded border border-slate-800 bg-[#0b101b] p-3">
            <div className="mb-2 flex items-center gap-1.5 font-semibold text-slate-200">
              <ShieldAlert className="h-4 w-4 text-amber-400" />
              Free Resource Discovery Review Queue
            </div>
            <div className="space-y-2">
              {(overview?.review_queue ?? []).map((rv) => (
                <div key={rv.id} className="rounded border border-slate-800/80 bg-slate-950/60 p-2">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-slate-200">{rv.name}</span>
                    <span className="text-[10px] text-amber-300">{rv.status}</span>
                  </div>
                  <div className="mt-0.5 text-[10px] text-slate-400">
                    {rv.why_useful} ({rv.cost} · {rv.license})
                  </div>
                  {rv.status === "PENDING" && (
                    <div className="mt-1.5 flex gap-2">
                      <button
                        type="button"
                        onClick={() => void handleReviewDecision(rv.id, "APPROVED")}
                        className="rounded border border-emerald-500/40 bg-emerald-500/15 px-2 py-0.5 text-[10px] text-emerald-300"
                      >
                        Approve
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleReviewDecision(rv.id, "REJECTED")}
                        className="rounded border border-rose-500/40 bg-rose-500/15 px-2 py-0.5 text-[10px] text-rose-300"
                      >
                        Reject
                      </button>
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </TerminalShell>
  );
}
