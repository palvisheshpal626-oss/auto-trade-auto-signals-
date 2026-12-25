"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { AllCommunityModule, ModuleRegistry, themeQuartz, type ColDef } from "ag-grid-community";
import { AgGridReact } from "ag-grid-react";
import Link from "next/link";
import { Play, Radio, RefreshCw, Search, X } from "lucide-react";
import { GlobalMarketSelector } from "@/components/GlobalMarketSelector";
import { TerminalShell } from "@/components/TerminalShell";
import type { MarketUniversePreset } from "@/lib/marketRegistry";
import {
  fetchScannerOverview,
  fetchScannerSymbols,
  fetchWatchlists,
  getApiBaseUrl,
  getWsBaseUrl,
  triggerManualScan,
} from "@/lib/api";
import type {
  ScannerOverview,
  ScannerProviderSummary,
  ScannerSnapshot,
  Watchlist,
} from "@/lib/types";
import { useSystemStatus } from "@/lib/useSystemStatus";

ModuleRegistry.registerModules([AllCommunityModule]);

const QUANT_GRID_THEME = themeQuartz.withParams({
  backgroundColor: "#0d1523",
  foregroundColor: "#f1f5f9",
  headerBackgroundColor: "#172438",
  headerTextColor: "#b0bdd0",
  oddRowBackgroundColor: "#0a111e",
  rowHoverColor: "rgba(34, 211, 238, 0.08)",
  borderColor: "#1e293b",
  fontFamily: "ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace",
  fontSize: 12,
});

interface SymbolDetailPayload {
  provider_id: string;
  symbol: string;
  market: string;
  category: string;
  data_state: string;
  scanner_status: string;
  bid?: number | null;
  ask?: number | null;
  mid_price?: number | null;
  spread?: number | null;
  volume_type?: string;
  last_tick_utc?: string | null;
  freshness_seconds?: number | null;
  candle_count?: number;
  latest_candle_utc?: string | null;
  timeframes_analyzed?: string[];
  indicator_status?: string;
  indicators_summary?: Record<string, unknown>;
  mtf_agreement?: string;
  mtf_conflicting?: boolean;
  market_regime?: string;
  patterns_count?: number;
  patterns?: Array<{
    pattern_name: string;
    timeframe?: string;
    direction?: string;
    confirmation_status?: string;
    strength?: number;
  }>;
  signal_id?: string | null;
  signal_direction?: string;
  signal_lifecycle?: string | null;
  rejection_reasons?: string[];
  ranking_score?: number;
  execution_eligible?: boolean;
  analyzed_at_utc?: string | null;
  analysis_error?: string | null;
}

interface PatternRow {
  pattern_id: string;
  instrument: string;
  market: string;
  provider: string;
  timeframe: string;
  pattern_name: string;
  pattern_category: string;
  direction: string;
  confirmation_status: string;
  strength: number;
  stale_data: boolean;
  detection_timestamp_utc?: string;
  end_candle_utc?: string;
  evidence: string;
}

function stateBadgeColor(state?: string): string {
  const s = String(state ?? "").toUpperCase();
  if (s === "LIVE" || s === "ACTIVE") return "text-emerald-400";
  if (s === "HISTORICAL" || s === "WATCH") return "text-cyan-300";
  if (s === "STALE" || s === "WIDE_SPREAD") return "text-amber-300";
  if (s === "MARKET_CLOSED") return "text-violet-300";
  return "text-rose-400";
}

export default function ScannerPage() {
  const { data: statusData, error: statusError } = useSystemStatus();
  const [overview, setOverview] = useState<ScannerOverview | null>(null);
  const [auditGroups, setAuditGroups] = useState<ScannerProviderSummary[]>([]);
  const [auditTotals, setAuditTotals] = useState<Record<string, number>>({});
  const [rows, setRows] = useState<ScannerSnapshot[]>([]);
  const [watchlists, setWatchlists] = useState<Watchlist[]>([]);
  const [selectedWatchlist, setSelectedWatchlist] = useState<string>("all-instruments");
  const [categoryFilter, setCategoryFilter] = useState<string>("");
  const [providerFilter, setProviderFilter] = useState<string>("");
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [searchFilter, setSearchFilter] = useState<string>("");
  const [wsConnected, setWsConnected] = useState<boolean>(false);
  const [scanning, setScanning] = useState<boolean>(false);
  const [scanLabel, setScanLabel] = useState<string>("");
  const [selectedDetail, setSelectedDetail] = useState<SymbolDetailPayload | null>(null);
  const [detailLoading, setDetailLoading] = useState<boolean>(false);

  // Pattern Scanner state
  const [patternRows, setPatternRows] = useState<PatternRow[]>([]);
  const [patternStats, setPatternStats] = useState<Record<string, number>>({});
  const [patScanning, setPatScanning] = useState(false);
  const [patMarket, setPatMarket] = useState("ALL");
  const [patDir, setPatDir] = useState("ALL");
  const [patConf, setPatConf] = useState("ALL");
  const [patTf, setPatTf] = useState("ALL");
  const [patSearch, setPatSearch] = useState("");

  const loadPatterns = useCallback(async () => {
    try {
      const qs = new URLSearchParams({ limit: "100" });
      if (patMarket !== "ALL") qs.set("market", patMarket);
      if (patDir !== "ALL") qs.set("direction", patDir);
      if (patConf !== "ALL") qs.set("confirmation", patConf);
      if (patTf !== "ALL") qs.set("timeframe", patTf);
      if (patSearch.trim()) qs.set("search", patSearch.trim());
      const r = await fetch(`${getApiBaseUrl()}/api/v1/scanner/patterns?${qs.toString()}`, {
        cache: "no-store",
      });
      if (r.ok) {
        const d = await r.json();
        setPatternRows(d.patterns ?? []);
        setPatternStats(d.stats ?? {});
      }
    } catch {
      // handled by status banner
    }
  }, [patMarket, patDir, patConf, patTf, patSearch]);

  useEffect(() => {
    void loadPatterns();
  }, [loadPatterns]);

  const loadScanner = useCallback(async () => {
    try {
      const [ov, syms, wls, audRes] = await Promise.all([
        fetchScannerOverview(),
        fetchScannerSymbols({
          category: categoryFilter || undefined,
          provider: providerFilter || undefined,
          status: statusFilter || undefined,
          search: searchFilter || undefined,
          watchlist_id: selectedWatchlist || undefined,
          limit: 300,
        }),
        fetchWatchlists(),
        fetch(`${getApiBaseUrl()}/api/v1/scanner/audit-summary`, { cache: "no-store" }),
      ]);
      setOverview(ov);
      setRows(syms.items);
      setWatchlists(wls.watchlists);
      if (audRes.ok) {
        const aud = await audRes.json();
        setAuditGroups(aud.multi_market_groups ?? []);
        setAuditTotals(aud.multi_market_totals ?? {});
        if (aud.pattern_scanner) setPatternStats(aud.pattern_scanner);
      }
    } catch {
      // handled by backendError banner
    }
  }, [categoryFilter, providerFilter, statusFilter, searchFilter, selectedWatchlist]);

  useEffect(() => {
    void loadScanner();
  }, [loadScanner]);

  useEffect(() => {
    const ws = new WebSocket(`${getWsBaseUrl()}/ws/scanner`);
    ws.onopen = () => setWsConnected(true);
    ws.onclose = () => setWsConnected(false);
    ws.onerror = () => setWsConnected(false);
    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data) as { type: string };
        if (msg.type === "scanner_cycle_completed") {
          void loadScanner();
        }
      } catch {
        // ignore malformed frames
      }
    };
    return () => ws.close();
  }, [loadScanner]);

  const openSymbolDetail = useCallback(async (sym: string, provider?: string) => {
    setDetailLoading(true);
    try {
      const qs = provider ? `?provider=${encodeURIComponent(provider)}` : "";
      const res = await fetch(
        `${getApiBaseUrl()}/api/v1/scanner/symbols/${encodeURIComponent(sym)}${qs}`,
        { cache: "no-store" }
      );
      if (res.ok) {
        const d = await res.json();
        setSelectedDetail((d.detail ?? null) as SymbolDetailPayload | null);
      }
    } finally {
      setDetailLoading(false);
    }
  }, []);

  const handleScan = async (label: string, opts?: { provider?: string; category?: string }) => {
    setScanning(true);
    setScanLabel(label);
    try {
      await triggerManualScan({
        provider: opts?.provider,
        category: opts?.category,
        analyze: true,
        max_per_provider: 6,
      });
      await Promise.all([loadScanner(), loadPatterns()]);
    } finally {
      setScanning(false);
      setScanLabel("");
    }
  };

  const handlePatternScan = async () => {
    setPatScanning(true);
    try {
      await fetch(`${getApiBaseUrl()}/api/v1/scanner/patterns/scan?timeframes=M15,H1,H4`, {
        method: "POST",
      });
      await Promise.all([loadPatterns(), loadScanner()]);
    } finally {
      setPatScanning(false);
    }
  };

  const columnDefs = useMemo<ColDef<ScannerSnapshot>[]>(
    () => [
      { field: "rank", headerName: "Rank", width: 65, pinned: "left", cellStyle: { color: "#8191a8", fontWeight: 500 } },
      { field: "broker_symbol", headerName: "Symbol", width: 120, pinned: "left", cellStyle: { color: "#f1f5f9", fontWeight: 700 } },
      {
        field: "provider",
        headerName: "Provider",
        width: 170,
        cellStyle: (p) => {
          const v = String(p.value ?? "");
          if (v === "binance_spot_public") return { color: "#22d3ee", fontWeight: 600 };
          if (v === "binance_futures_public") return { color: "#a78bfa", fontWeight: 600 };
          if (v === "biquote_market_data") return { color: "#60a5fa", fontWeight: 600 };
          return { color: "#fbbf24", fontWeight: 600 };
        },
      },
      { field: "market", headerName: "Market", width: 125, cellStyle: { color: "#cbd5e1", fontWeight: 500 } },
      {
        field: "data_state",
        headerName: "Data State",
        width: 140,
        cellStyle: (p) => {
          const v = String(p.value ?? "").toUpperCase();
          if (v === "LIVE") return { color: "#22c55e", fontWeight: 700 };
          if (v === "HISTORICAL") return { color: "#22d3ee", fontWeight: 600 };
          if (v === "MARKET_CLOSED") return { color: "#a78bfa", fontWeight: 600 };
          if (v === "STALE") return { color: "#fbbf24", fontWeight: 600 };
          return { color: "#ef4444", fontWeight: 600 };
        },
      },
      { field: "bid", headerName: "Bid", width: 100, type: "rightAligned", cellStyle: { color: "#22d3ee", fontWeight: 500 }, valueFormatter: (p) => (p.value != null ? String(p.value) : "--") },
      { field: "ask", headerName: "Ask", width: 100, type: "rightAligned", cellStyle: { color: "#60a5fa", fontWeight: 500 }, valueFormatter: (p) => (p.value != null ? String(p.value) : "--") },
      {
        field: "freshness_seconds",
        headerName: "Fresh (s)",
        width: 90,
        type: "rightAligned",
        cellStyle: (p) => {
          const v = p.value != null ? Number(p.value) : null;
          if (v == null) return { color: "#64748b", fontWeight: 500 };
          if (v > 45) return { color: "#fbbf24", fontWeight: 600 };
          return { color: "#22c55e", fontWeight: 500 };
        },
        valueFormatter: (p) => (p.value != null ? `${Number(p.value).toFixed(1)}s` : "--"),
      },
      { field: "candle_count", headerName: "Candles", width: 85, type: "rightAligned", valueFormatter: (p) => String(p.value ?? 0) },
      {
        field: "timeframes_analyzed",
        headerName: "TFs",
        width: 115,
        valueFormatter: (p) => (Array.isArray(p.value) && p.value.length > 0 ? p.value.join(",") : "--"),
      },
      {
        field: "indicator_status",
        headerName: "TA",
        width: 105,
        cellStyle: (p) => {
          const v = String(p.value ?? "");
          if (v === "COMPLETED") return { color: "#22c55e", fontWeight: 700 };
          if (v === "INSUFFICIENT_DATA") return { color: "#fbbf24", fontWeight: 600 };
          return { color: "#64748b", fontWeight: 500 };
        },
      },
      { field: "mtf_agreement", headerName: "MTF", width: 155, cellStyle: { color: "#cbd5e1", fontWeight: 500 } },
      { field: "market_regime", headerName: "Regime", width: 120, cellStyle: { color: "#94a3b8", fontWeight: 500 } },
      { field: "patterns_count", headerName: "Pats", width: 65, type: "rightAligned", valueFormatter: (p) => String(p.value ?? 0) },
      {
        field: "signal_direction",
        headerName: "Signal",
        width: 85,
        cellStyle: (p) => {
          const v = String(p.value ?? "WAIT").toUpperCase();
          if (v === "BUY") return { color: "#22c55e", fontWeight: 700 };
          if (v === "SELL") return { color: "#ef4444", fontWeight: 700 };
          return { color: "#fbbf24", fontWeight: 600 };
        },
      },
      { field: "ranking_score", headerName: "Score", width: 80, type: "rightAligned", cellStyle: { color: "#22d3ee", fontWeight: 700 }, valueFormatter: (p) => Number(p.value ?? 0).toFixed(1) },
      {
        headerName: "Chart",
        width: 98,
        sortable: false,
        filter: false,
        cellRenderer: (p: { data?: ScannerSnapshot }) => {
          const row = p.data;
          if (!row) return null;
          const prov = row.provider || "mt5_broker_terminal";
          const mkt = row.market || "MT5_BROKER";
          return (
            <Link
              href={`/charts?symbol=${encodeURIComponent(row.broker_symbol)}&provider=${encodeURIComponent(prov)}&market=${encodeURIComponent(mkt)}&timeframe=M15`}
              className="rounded border border-cyan-500/40 bg-cyan-500/10 px-2 py-0.5 text-[10px] text-cyan-300 hover:bg-cyan-500/20"
              onClick={(e) => e.stopPropagation()}
            >
              Open Chart
            </Link>
          );
        },
      },
    ],
    []
  );

  const defaultColDef = useMemo<ColDef<ScannerSnapshot>>(
    () => ({ sortable: true, resizable: true, filter: true }),
    []
  );

  const taTotal = auditTotals.ta_analyzed_total ?? overview?.ta_analyzed_count ?? 0;
  const mtfTotal = auditTotals.mtf_analyzed_total ?? overview?.mtf_analyzed_count ?? 0;
  const patTotal = auditTotals.patterns_persisted_total ?? overview?.patterns_detected_count ?? 0;
  const sigTotal = auditTotals.signals_persisted_total ?? overview?.signals_generated_count ?? 0;
  const sigRej = auditTotals.signals_rejected_total ?? overview?.signals_rejected_count ?? 0;
  const oppTotal = auditTotals.ranked_opportunities_total ?? overview?.ranked_opportunities_count ?? 0;

  return (
    <TerminalShell statusData={statusData} backendError={statusError}>
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800/80 pb-3">
          <div>
            <h1 className="text-lg font-semibold tracking-tight text-slate-100">
              Multi-Provider Market Intelligence Scanner (M02)
            </h1>
            <p className="text-xs text-slate-400">
              Binance Spot · Binance USD-M Futures · biquote.io Forex · MT5 Broker (Authoritative SQLite Persisted)
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 rounded border border-slate-800 bg-[#0d131f] px-2.5 py-1.5 font-mono text-[11px] text-slate-300">
              <Radio className={`h-3 w-3 ${wsConnected ? "text-emerald-400" : "text-slate-500"}`} />
              {wsConnected ? "WS LIVE" : "WS IDLE"}
            </span>
            <button
              type="button"
              onClick={() => void handleScan("All Providers")}
              disabled={scanning}
              className="inline-flex items-center gap-1.5 rounded border border-cyan-500/40 bg-cyan-500/10 px-2.5 py-1.5 font-mono text-[11px] text-cyan-200 hover:bg-cyan-500/20 disabled:opacity-50"
            >
              <Play className="h-3 w-3" />
              {scanning ? `Scanning ${scanLabel}...` : "Scan All"}
            </button>
            <button
              type="button"
              onClick={() => void handleScan("Spot", { provider: "binance_spot_public" })}
              disabled={scanning}
              className="rounded border border-cyan-500/30 bg-[#0d131f] px-2.5 py-1.5 font-mono text-[11px] text-cyan-300 hover:bg-cyan-500/10 disabled:opacity-50"
            >
              Scan Spot
            </button>
            <button
              type="button"
              onClick={() => void handleScan("Futures", { provider: "binance_futures_public" })}
              disabled={scanning}
              className="rounded border border-violet-500/30 bg-[#0d131f] px-2.5 py-1.5 font-mono text-[11px] text-violet-300 hover:bg-violet-500/10 disabled:opacity-50"
            >
              Scan Futures
            </button>
            <button
              type="button"
              onClick={() => void handleScan("Forex", { category: "FOREX" })}
              disabled={scanning}
              className="rounded border border-blue-500/30 bg-[#0d131f] px-2.5 py-1.5 font-mono text-[11px] text-blue-300 hover:bg-blue-500/10 disabled:opacity-50"
            >
              Scan FX
            </button>
            <button
              type="button"
              onClick={() => void loadScanner()}
              className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-900 px-2.5 py-1.5 font-mono text-[11px] text-slate-200 hover:border-cyan-500/50"
            >
              <RefreshCw className="h-3 w-3" />
              Refresh
            </button>
          </div>
        </div>

        {/* Summary KPI Strip (Discovery vs Actual Persisted Analysis) */}
        <div className="grid gap-3 font-mono text-xs sm:grid-cols-3 lg:grid-cols-6 tabular-nums">
          <div className="terminal-card border-t-2 border-t-cyan-400/70 p-3">
            <span className="text-[10px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">DISCOVERED / IN TABLE</span>
            <p className="mt-1 text-lg font-bold text-cyan-300">
              {overview?.total_discovered ?? 0} <span className="text-xs font-normal text-[var(--text-muted)]">/ {overview?.total_scanned ?? 0}</span>
            </p>
          </div>
          <div className="terminal-card border-t-2 border-t-emerald-400/70 p-3">
            <span className="text-[10px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">TA / MTF ANALYZED</span>
            <p className="mt-1 text-lg font-bold text-emerald-400">
              {taTotal} <span className="text-xs font-normal text-[var(--text-muted)]">/ {mtfTotal}</span>
            </p>
          </div>
          <div className="terminal-card border-t-2 border-t-violet-400/70 p-3">
            <span className="text-[10px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">PATTERNS PERSISTED</span>
            <p className="mt-1 text-lg font-bold text-violet-300">{patTotal}</p>
          </div>
          <div className="terminal-card border-t-2 border-t-amber-400/70 p-3">
            <span className="text-[10px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">SIGNALS (TOT / REJ)</span>
            <p className="mt-1 text-lg font-bold text-amber-300">
              {sigTotal} <span className="text-xs font-normal text-[var(--text-muted)]">/ {sigRej}</span>
            </p>
          </div>
          <div className="terminal-card border-t-2 border-t-blue-400/70 p-3">
            <span className="text-[10px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">RANKED OPPS</span>
            <p className="mt-1 text-lg font-bold text-blue-300">{oppTotal}</p>
          </div>
          <div className="terminal-card border-t-2 border-t-rose-400/70 p-3">
            <span className="text-[10px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">LIVE CRYPTO / FX</span>
            <p className="mt-1 text-lg font-bold text-emerald-300">
              {overview?.active_crypto ?? 0} <span className="text-xs font-normal text-[var(--text-muted)]">/ {overview?.active_forex ?? 0}</span>
            </p>
          </div>
        </div>

        {/* Authoritative SQLite Per-Provider Breakdown Cards */}
        {auditGroups.length > 0 && (
          <div className="grid gap-3 font-mono text-xs sm:grid-cols-2 lg:grid-cols-4">
            {auditGroups.map((g) => (
              <div
                key={g.provider}
                onClick={() => setProviderFilter(providerFilter === g.provider ? "" : g.provider)}
                className={`cursor-pointer rounded border p-3 transition ${
                  providerFilter === g.provider
                    ? "border-cyan-400 bg-cyan-950/20"
                    : "border-slate-800 bg-[#0d131f] hover:border-slate-700"
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-bold text-cyan-300">{g.group}</span>
                  <span className="truncate text-[10px] text-slate-400">{g.provider}</span>
                </div>
                <p className="mt-1.5 text-[11px] text-slate-300">
                  Disc: <strong className="text-slate-100">{g.total_available}</strong> · Scan: <strong className="text-cyan-300">{g.total_scanned}</strong> · OK: <strong className="text-emerald-400">{g.succeeded}</strong> · Fail: <strong className={g.failed > 0 ? "text-rose-400" : "text-slate-300"}>{g.failed}</strong>
                </p>
                <p className="mt-1 text-[10px] text-slate-300">
                  TA: <strong className="text-emerald-300">{g.persisted_ta_ok ?? g.ta_analyzed ?? 0}</strong> · MTF: <strong className="text-emerald-300">{g.persisted_mtf_ok ?? g.mtf_analyzed ?? 0}</strong> · Pats: <strong className="text-violet-300">{g.patterns_persisted ?? 0}</strong>
                </p>
                <p className="mt-0.5 text-[10px] text-slate-400">
                  Sigs: {g.signals_persisted_total ?? 0} (rej {g.signals_persisted_rejected ?? 0}) · Opps: {g.opportunity_count ?? 0} · Closed: {g.market_closed ?? 0}
                </p>
                <p className="mt-0.5 truncate text-[10px] text-slate-500">
                  {g.scan_id ? `${g.scan_id} · ${g.last_scan_end_utc ?? ""}` : "No persisted analysis cycle yet"}
                </p>
                {g.last_error ? <p className="mt-1 truncate text-[10px] text-rose-400">{g.last_error}</p> : null}
              </div>
            ))}
          </div>
        )}

        {/* Filter & Watchlist Toolbar */}
        <div className="flex flex-wrap items-center gap-2 rounded border border-slate-800 bg-[#0d131f] p-3">
          <GlobalMarketSelector
            mode="multi"
            values={searchFilter ? searchFilter.split(",").map((s) => s.trim()).filter(Boolean) : []}
            onChangeMultiple={(syms, preset?: MarketUniversePreset) => {
              if (preset === "ALL_MARKETS") {
                setCategoryFilter("");
                setProviderFilter("");
                setSearchFilter("");
              } else if (preset === "ALL_FOREX") {
                setCategoryFilter("FOREX");
                setProviderFilter("");
                setSearchFilter("");
              } else if (preset === "ALL_CRYPTO") {
                setCategoryFilter("CRYPTO");
                setProviderFilter("");
                setSearchFilter("");
              } else {
                setSearchFilter(syms.join(","));
              }
            }}
            showPresets
            allowClear
            placeholder="All Markets / Select..."
            compact
            className="w-56"
            testId="scanner-market-selector"
          />
          <div className="relative">
            <Search className="absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-500" />
            <input
              type="text"
              value={searchFilter}
              onChange={(e) => setSearchFilter(e.target.value)}
              placeholder="Filter symbol..."
              className="rounded border border-slate-700 bg-[#090d16] py-1.5 pl-8 pr-3 font-mono text-xs text-slate-200 placeholder:text-slate-600 focus:border-cyan-500 focus:outline-none"
            />
          </div>
          <select
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
            className="rounded border border-slate-700 bg-[#090d16] px-2.5 py-1.5 font-mono text-xs text-slate-200"
            data-testid="scanner-category-select"
          >
            <option value="">All Categories</option>
            <option value="CRYPTO">ALL CRYPTO</option>
            <option value="CRYPTO_SPOT">CRYPTO_SPOT (Binance)</option>
            <option value="CRYPTO_FUTURES">CRYPTO_FUTURES (Binance)</option>
            <option value="FOREX">FOREX</option>
            <option value="METALS">METALS</option>
            <option value="INDICES">INDICES</option>
          </select>
          <select
            value={providerFilter}
            onChange={(e) => setProviderFilter(e.target.value)}
            className="rounded border border-slate-700 bg-[#090d16] px-2.5 py-1.5 font-mono text-xs text-slate-200"
            data-testid="scanner-provider-select"
          >
            <option value="">All Providers</option>
            <option value="binance_spot_public">binance_spot_public</option>
            <option value="binance_futures_public">binance_futures_public</option>
            <option value="biquote_market_data">biquote_market_data</option>
            <option value="mt5_broker_terminal">mt5_broker_terminal</option>
          </select>
          <select
            value={selectedWatchlist}
            onChange={(e) => setSelectedWatchlist(e.target.value)}
            className="rounded border border-slate-700 bg-[#090d16] px-2.5 py-1.5 font-mono text-xs text-slate-200"
          >
            {watchlists.map((w) => (
              <option key={w.id} value={w.id}>{w.name}</option>
            ))}
          </select>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded border border-slate-700 bg-[#090d16] px-2.5 py-1.5 font-mono text-xs text-slate-200"
          >
            <option value="">All Statuses</option>
            <option value="ACTIVE">ACTIVE</option>
            <option value="WATCH">WATCH</option>
            <option value="STALE">STALE</option>
            <option value="MARKET_CLOSED">MARKET_CLOSED</option>
            <option value="DATA_UNAVAILABLE">DATA_UNAVAILABLE</option>
            <option value="UNTRADEABLE">UNTRADEABLE</option>
          </select>
          <span className="ml-auto font-mono text-[11px] text-slate-400">
            Showing {rows.length} row(s)
          </span>
        </div>

        {/* AG Grid + Optional Per-Symbol Analysis Detail Panel */}
        <div className="grid gap-3 lg:grid-cols-12">
          <div className={`${selectedDetail || detailLoading ? "lg:col-span-8" : "lg:col-span-12"} h-[460px] w-full overflow-hidden rounded border border-slate-800`}>
            <AgGridReact<ScannerSnapshot>
              theme={QUANT_GRID_THEME}
              rowData={rows}
              columnDefs={columnDefs}
              defaultColDef={defaultColDef}
              pagination={true}
              paginationPageSize={50}
              animateRows={false}
              onRowClicked={(e) => {
                const d = e.data;
                if (!d) return;
                void openSymbolDetail(d.broker_symbol, d.provider);
              }}
            />
          </div>

          {(selectedDetail || detailLoading) && (
            <div className="lg:col-span-4 h-[460px] overflow-auto rounded border border-cyan-500/30 bg-[#0d131f] p-3.5 font-mono text-[11px]">
              {detailLoading || !selectedDetail ? (
                <p className="py-6 text-center text-slate-400">Loading persisted analysis...</p>
              ) : (
                <div className="space-y-3">
                  <div className="flex items-start justify-between gap-2 border-b border-slate-800 pb-2">
                    <div>
                      <p className="text-sm font-bold text-slate-100">{selectedDetail.symbol}</p>
                      <p className="text-[10px] text-cyan-300">{selectedDetail.provider_id} · {selectedDetail.market}</p>
                    </div>
                    <div className="flex items-center gap-1.5">
                      <Link
                        href={`/charts?symbol=${encodeURIComponent(selectedDetail.symbol)}&provider=${encodeURIComponent(selectedDetail.provider_id)}&market=${encodeURIComponent(selectedDetail.market)}&timeframe=M15&loadPatterns=1`}
                        className="rounded border border-cyan-500/40 bg-cyan-500/15 px-2 py-0.5 text-[10px] text-cyan-200 hover:bg-cyan-500/25"
                      >
                        Open Chart
                      </Link>
                      <button type="button" onClick={() => setSelectedDetail(null)} className="text-slate-400 hover:text-slate-100">
                        <X className="h-4 w-4" />
                      </button>
                    </div>
                  </div>
                  <div className="grid grid-cols-2 gap-2 text-[10px]">
                    <div>State: <strong className={stateBadgeColor(selectedDetail.data_state)}>{selectedDetail.data_state}</strong></div>
                    <div>Fresh: <strong>{selectedDetail.freshness_seconds != null ? `${selectedDetail.freshness_seconds}s` : "--"}</strong></div>
                    <div>Last Tick: <strong>{selectedDetail.last_tick_utc ? selectedDetail.last_tick_utc.slice(11, 19) + "Z" : "--"}</strong></div>
                    <div>Candles: <strong>{selectedDetail.candle_count ?? 0}</strong></div>
                    <div>TFs: <strong>{(selectedDetail.timeframes_analyzed ?? []).join(",") || "--"}</strong></div>
                    <div>TA Status: <strong className={selectedDetail.indicator_status === "COMPLETED" ? "text-emerald-400" : "text-amber-300"}>{selectedDetail.indicator_status}</strong></div>
                    <div>MTF: <strong>{selectedDetail.mtf_agreement}</strong></div>
                    <div>Regime: <strong>{selectedDetail.market_regime}</strong></div>
                    <div>Signal: <strong className={selectedDetail.signal_direction === "BUY" ? "text-emerald-400" : selectedDetail.signal_direction === "SELL" ? "text-rose-400" : "text-amber-300"}>{selectedDetail.signal_direction} ({selectedDetail.signal_lifecycle ?? "N/A"})</strong></div>
                    <div>Score: <strong className="text-cyan-300">{selectedDetail.ranking_score ?? 0}</strong></div>
                  </div>
                  <div>
                    <p className="mb-1 text-[10px] font-semibold uppercase text-slate-400">Indicators</p>
                    <div className="grid grid-cols-2 gap-1 rounded bg-[#090d16] p-2 text-[10px] text-slate-300">
                      {Object.entries(selectedDetail.indicators_summary ?? {})
                        .filter(([k]) => !["analysis_timestamp_utc", "candle_timestamp_utc"].includes(k))
                        .slice(0, 12)
                        .map(([k, v]) => (
                          <div key={k} className="truncate">
                            <span className="text-slate-500">{k}:</span>{" "}
                            <span>{typeof v === "object" && v !== null ? JSON.stringify(v) : String(v ?? "N/A")}</span>
                          </div>
                        ))}
                    </div>
                  </div>
                  <div>
                    <p className="mb-1 text-[10px] font-semibold uppercase text-slate-400">
                      Patterns ({selectedDetail.patterns_count ?? 0})
                    </p>
                    {(selectedDetail.patterns ?? []).length === 0 ? (
                      <p className="text-[10px] text-slate-500">None persisted for this symbol.</p>
                    ) : (
                      <ul className="space-y-1 text-[10px] text-slate-300">
                        {(selectedDetail.patterns ?? []).slice(0, 8).map((p, i) => (
                          <li key={i} className="rounded bg-[#090d16] px-2 py-1">
                            {p.pattern_name} {p.timeframe ? `(${p.timeframe})` : ""} · {p.direction ?? ""} · {p.confirmation_status ?? ""}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                  {(selectedDetail.rejection_reasons ?? []).length > 0 && (
                    <div>
                      <p className="mb-1 text-[10px] font-semibold uppercase text-rose-400">Rejection Reasons</p>
                      <ul className="list-disc space-y-0.5 pl-4 text-[10px] text-rose-300/90">
                        {(selectedDetail.rejection_reasons ?? []).slice(0, 5).map((r, i) => (
                          <li key={i}>{r}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              )}
            </div>
          )}
        </div>

        {/* Automated Multi-Market Pattern Scanner (SQLite Persisted) */}
        <div className="space-y-3 rounded border border-slate-800 bg-[#0d131f] p-4 font-mono text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-bold text-cyan-300">Automated Pattern Scanner (Persisted · Spot/Futures Separated)</h2>
              <p className="text-[11px] text-slate-400">
                Supported: {patternStats.total_supported ?? 0} · Analyzed Pairs: {patternStats.instruments_scanned ?? 0} · Detected: {patternStats.patterns_detected ?? patternRows.length} · Bullish: {patternStats.bullish_patterns ?? 0} · Bearish: {patternStats.bearish_patterns ?? 0} · Confirmed: {patternStats.confirmed_patterns ?? 0} · Unconfirmed: {patternStats.unconfirmed_patterns ?? 0} · Invalidated: {patternStats.invalidated_patterns ?? 0}
              </p>
            </div>
            <button
              type="button"
              disabled={patScanning}
              onClick={() => void handlePatternScan()}
              className="flex items-center gap-1.5 rounded border border-cyan-500/40 bg-cyan-500/15 px-3 py-1.5 text-cyan-300 hover:bg-cyan-500/25 disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${patScanning ? "animate-spin" : ""}`} />
              {patScanning ? "Scanning Patterns..." : "Scan Patterns Now"}
            </button>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <select value={patMarket} onChange={(e) => setPatMarket(e.target.value)} data-testid="pattern-market-select" className="rounded border border-slate-700 bg-[#090d16] px-2 py-1 text-xs text-slate-200">
              <option value="ALL">All Markets</option>
              <option value="CRYPTO">All Crypto</option>
              <option value="CRYPTO_SPOT">CRYPTO_SPOT (Binance)</option>
              <option value="CRYPTO_FUTURES">CRYPTO_FUTURES (Binance)</option>
              <option value="FOREX">Forex</option>
              <option value="MT5_BROKER">MT5 Broker</option>
            </select>
            <select value={patDir} onChange={(e) => setPatDir(e.target.value)} className="rounded border border-slate-700 bg-[#090d16] px-2 py-1 text-xs text-slate-200">
              <option value="ALL">All Directions</option>
              <option value="BULLISH">Bullish</option>
              <option value="BEARISH">Bearish</option>
            </select>
            <select value={patTf} onChange={(e) => setPatTf(e.target.value)} className="rounded border border-slate-700 bg-[#090d16] px-2 py-1 text-xs text-slate-200">
              <option value="ALL">All Timeframes</option>
              <option value="M15">M15</option>
              <option value="H1">H1</option>
              <option value="H4">H4</option>
              <option value="D1">D1</option>
            </select>
            <select value={patConf} onChange={(e) => setPatConf(e.target.value)} className="rounded border border-slate-700 bg-[#090d16] px-2 py-1 text-xs text-slate-200">
              <option value="ALL">All Statuses</option>
              <option value="CONFIRMED">Confirmed</option>
              <option value="UNCONFIRMED">Unconfirmed</option>
              <option value="INVALIDATED">Invalidated</option>
            </select>
            <input
              value={patSearch}
              onChange={(e) => setPatSearch(e.target.value)}
              placeholder="Search symbol/pattern..."
              className="rounded border border-slate-700 bg-[#090d16] px-2 py-1 text-xs text-slate-200"
            />
          </div>
          <div className="max-h-72 overflow-auto">
            <table className="w-full text-left text-[11px]">
              <thead className="border-b border-slate-800 text-slate-500">
                <tr>
                  <th className="py-1">Instrument</th>
                  <th className="py-1">Market / Provider</th>
                  <th className="py-1">TF</th>
                  <th className="py-1">Pattern</th>
                  <th className="py-1">Direction</th>
                  <th className="py-1">Confirmation</th>
                  <th className="py-1">Strength</th>
                  <th className="py-1">Candle / Fresh</th>
                  <th className="py-1">Chart</th>
                </tr>
              </thead>
              <tbody>
                {patternRows.length === 0 ? (
                  <tr>
                    <td colSpan={9} className="py-4 text-center text-slate-500">
                      No patterns matched filters.
                    </td>
                  </tr>
                ) : (
                  patternRows.map((p) => (
                    <tr key={p.pattern_id} className="border-b border-slate-800/50 hover:bg-slate-900/60">
                      <td className="py-1.5 font-semibold text-slate-100">{p.instrument}</td>
                      <td className="py-1.5 text-slate-400">{p.market} ({p.provider})</td>
                      <td className="py-1.5 text-cyan-300">{p.timeframe}</td>
                      <td className="py-1.5 text-slate-200">{p.pattern_name}</td>
                      <td className={`py-1.5 font-bold ${p.direction === "BULLISH" ? "text-emerald-400" : p.direction === "BEARISH" ? "text-rose-400" : "text-slate-400"}`}>{p.direction}</td>
                      <td className="py-1.5">
                        <span className={`rounded px-1.5 py-0.5 text-[10px] ${p.confirmation_status === "CONFIRMED" ? "bg-emerald-500/20 text-emerald-300" : p.confirmation_status === "INVALIDATED" ? "bg-rose-500/20 text-rose-300" : "bg-amber-500/20 text-amber-300"}`}>
                          {p.confirmation_status}{p.stale_data ? " (STALE)" : ""}
                        </span>
                      </td>
                      <td className="py-1.5">{(p.strength * 100).toFixed(0)}%</td>
                      <td className="py-1.5 text-[10px] text-slate-400">
                        {p.end_candle_utc ? p.end_candle_utc.slice(5, 16).replace("T", " ") + "Z" : p.detection_timestamp_utc ? p.detection_timestamp_utc.slice(5, 16).replace("T", " ") + "Z" : "--"}
                        {p.stale_data ? <span className="ml-1 text-amber-300">STALE</span> : <span className="ml-1 text-emerald-400">FRESH</span>}
                      </td>
                      <td className="py-1.5">
                        <Link
                          href={`/charts?symbol=${encodeURIComponent(p.instrument)}&provider=${encodeURIComponent(p.provider)}&market=${encodeURIComponent(p.market)}&timeframe=${encodeURIComponent(p.timeframe)}&loadPatterns=1`}
                          className="rounded border border-cyan-500/40 bg-cyan-500/10 px-2 py-0.5 text-[10px] text-cyan-300 hover:bg-cyan-500/20"
                        >
                          Open Chart
                        </Link>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </TerminalShell>
  );
}
