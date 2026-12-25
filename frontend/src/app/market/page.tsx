"use client";

import { useCallback, useEffect, useState } from "react";
import { RefreshCw, Radio, Search } from "lucide-react";
import { GlobalMarketSelector } from "@/components/GlobalMarketSelector";
import {
  CategoryBadge,
  PriceValue,
  SemanticValue,
  SpreadValue,
} from "@/components/SemanticValue";
import { StatusBadge } from "@/components/StatusBadge";
import { TerminalShell } from "@/components/TerminalShell";
import {
  fetchCandles,
  fetchLatestTick,
  fetchMarketDataHealth,
  fetchMarketSymbols,
  fetchTimeframes,
  getWsBaseUrl,
} from "@/lib/api";
import type {
  CandleGap,
  MarketDataHealthResponse,
  NormalizedCandle,
  NormalizedSymbol,
  NormalizedTick,
  TimeframeInfo,
} from "@/lib/types";
import { useSystemStatus } from "@/lib/useSystemStatus";

export default function MarketDataPage() {
  const { data: statusData, error: statusError } = useSystemStatus();
  const [health, setHealth] = useState<MarketDataHealthResponse | null>(null);
  const [symbols, setSymbols] = useState<NormalizedSymbol[]>([]);
  const [symbolsTotal, setSymbolsTotal] = useState<number>(0);
  const [categoryFilter, setCategoryFilter] = useState<string>("");
  const [searchFilter, setSearchFilter] = useState<string>("");

  const [selectedSymbol, setSelectedSymbol] = useState<string>("");
  const [latestTick, setLatestTick] = useState<NormalizedTick | null>(null);
  const [tickError, setTickError] = useState<string | null>(null);
  const [wsConnected, setWsConnected] = useState<boolean>(false);

  const [timeframes, setTimeframes] = useState<TimeframeInfo[]>([]);
  const [selectedTf, setSelectedTf] = useState<string>("M15");
  const [candles, setCandles] = useState<NormalizedCandle[]>([]);
  const [gaps, setGaps] = useState<CandleGap[]>([]);
  const [candleError, setCandleError] = useState<string | null>(null);

  const loadHealthAndTimeframes = useCallback(async () => {
    try {
      const [h, tfs] = await Promise.all([fetchMarketDataHealth(), fetchTimeframes()]);
      setHealth(h);
      setTimeframes(tfs.timeframes);
    } catch {
      // handled by statusError banner
    }
  }, []);

  const loadSymbols = useCallback(async () => {
    try {
      const res = await fetchMarketSymbols({
        category: categoryFilter || undefined,
        search: searchFilter || undefined,
        limit: 100,
      });
      setSymbols(res.symbols);
      setSymbolsTotal(res.total);
      if (!selectedSymbol && res.symbols.length > 0) {
        setSelectedSymbol(res.symbols[0].broker_symbol);
      }
    } catch {
      setSymbols([]);
      setSymbolsTotal(0);
    }
  }, [categoryFilter, searchFilter, selectedSymbol]);

  const loadSymbolData = useCallback(async () => {
    if (!selectedSymbol) return;
    try {
      const t = await fetchLatestTick(selectedSymbol);
      setLatestTick(t.tick);
      setTickError(null);
    } catch (err) {
      setLatestTick(null);
      setTickError(err instanceof Error ? err.message : "Tick unavailable");
    }

    try {
      const c = await fetchCandles(selectedSymbol, selectedTf, 50);
      setCandles(c.candles);
      setGaps(c.gaps);
      setCandleError(null);
    } catch (err) {
      setCandles([]);
      setGaps([]);
      setCandleError(err instanceof Error ? err.message : "Candles unavailable");
    }
  }, [selectedSymbol, selectedTf]);

  useEffect(() => {
    void loadHealthAndTimeframes();
  }, [loadHealthAndTimeframes]);

  useEffect(() => {
    void loadSymbols();
  }, [loadSymbols]);

  useEffect(() => {
    void loadSymbolData();
  }, [loadSymbolData]);

  // Real-time WebSocket tick listener for selectedSymbol
  useEffect(() => {
    if (!selectedSymbol) return;
    const ws = new WebSocket(
      `${getWsBaseUrl()}/ws/market-data?symbols=${encodeURIComponent(selectedSymbol)}`
    );
    ws.onopen = () => setWsConnected(true);
    ws.onclose = () => setWsConnected(false);
    ws.onerror = () => setWsConnected(false);
    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data) as { type: string; data?: NormalizedTick };
        if (msg.type === "tick" && msg.data) {
          setLatestTick(msg.data);
          setTickError(null);
        }
      } catch {
        // ignore malformed frames
      }
    };
    return () => {
      ws.close();
    };
  }, [selectedSymbol]);

  const mt5 = health?.mt5 ?? statusData?.services.mt5;

  return (
    <TerminalShell statusData={statusData} backendError={statusError}>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-800/80 pb-4">
          <div>
            <h1 className="text-lg font-semibold tracking-tight text-slate-100">
              Market Data Engine (M01)
            </h1>
            <p className="text-xs text-slate-400">
              MT5 Connection, Broker Symbol Discovery, Live Tick Stream & Historical OHLC Viewer
            </p>
          </div>
          <button
            type="button"
            onClick={() => {
              void loadHealthAndTimeframes();
              void loadSymbols();
              void loadSymbolData();
            }}
            className="inline-flex items-center gap-2 rounded border border-slate-700 bg-slate-900 px-3 py-1.5 font-mono text-xs text-slate-200 hover:border-cyan-500/50 hover:text-cyan-300"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh M01
          </button>
        </div>

        {/* A. MT5 Connection Status */}
        <section className="terminal-card p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="font-mono text-xs font-semibold uppercase tracking-wider text-cyan-300">
              A. MT5 Connection Status
            </h2>
            <StatusBadge status={mt5?.status ?? "checking"} />
          </div>
          <div className="mt-3 grid gap-3 font-mono text-xs sm:grid-cols-2 lg:grid-cols-4">
            <div className="terminal-subcard p-3">
              <span className="text-[11px] uppercase tracking-wider text-[var(--text-muted)]">Terminal Installed</span>
              <p className="mt-1 text-sm font-semibold">
                <SemanticValue kind={mt5?.terminal_installed ? "profit" : "loss"}>
                  {mt5?.terminal_installed ? "YES (Win64)" : "NO"}
                </SemanticValue>
              </p>
            </div>
            <div className="terminal-subcard p-3">
              <span className="text-[11px] uppercase tracking-wider text-[var(--text-muted)]">Broker Connected</span>
              <p className="mt-1 text-sm font-semibold">
                <SemanticValue kind={mt5?.terminal?.connected ? "profit" : "loss"}>
                  {mt5?.terminal?.connected ? "CONNECTED" : "DISCONNECTED"}
                </SemanticValue>
              </p>
            </div>
            <div className="terminal-subcard p-3">
              <span className="text-[11px] uppercase tracking-wider text-[var(--text-muted)]">Account Session</span>
              <p className="mt-1 text-sm font-semibold">
                <SemanticValue kind={mt5?.account?.login ? "info" : "disabled"}>
                  {mt5?.account?.login
                    ? `#${mt5.account.login} (${mt5.account.trade_mode})`
                    : "UNAVAILABLE"}
                </SemanticValue>
              </p>
            </div>
            <div className="terminal-subcard p-3">
              <span className="text-[11px] uppercase tracking-wider text-[var(--text-muted)]">Discovered Symbols / Latency</span>
              <p className="mt-1 text-sm font-semibold tabular-nums">
                <SemanticValue kind="info">{health?.metrics.symbols_discovered ?? 0}</SemanticValue>
                <span className="mx-1.5 text-[var(--text-muted)]">•</span>
                <SemanticValue
                  kind={
                    (health?.metrics.last_processing_latency_ms ?? 0) > 500
                      ? "warning"
                      : "important"
                  }
                >
                  {health?.metrics.last_processing_latency_ms ?? 0} ms
                </SemanticValue>
              </p>
            </div>
          </div>
          {mt5?.error && (
            <p className="mt-3 rounded border border-rose-500/30 bg-rose-500/10 p-2.5 font-mono text-xs text-rose-300">
              {mt5.error}
            </p>
          )}
        </section>

        {/* B. Symbol Explorer */}
        <section className="terminal-card p-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="font-mono text-xs font-semibold uppercase tracking-wider text-cyan-300">
                B. Broker Symbol Explorer (<SemanticValue kind="info">{symbolsTotal}</SemanticValue> discovered)
              </h2>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <GlobalMarketSelector
                mode="single"
                value={selectedSymbol}
                onChange={(sym) => {
                  setSelectedSymbol(sym);
                  setSearchFilter(sym);
                }}
                allowClear
                placeholder="Jump to registry symbol..."
                compact
                className="w-48"
                testId="market-page-selector"
              />
              <div className="relative">
                <Search className="absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-500" />
                <input
                  type="text"
                  value={searchFilter}
                  onChange={(e) => setSearchFilter(e.target.value)}
                  placeholder="Search symbol..."
                  className="rounded border border-slate-700 bg-[#090d16] py-1.5 pl-8 pr-3 font-mono text-xs text-slate-200 placeholder:text-slate-600 focus:border-cyan-500 focus:outline-none"
                />
              </div>
              <select
                value={categoryFilter}
                onChange={(e) => setCategoryFilter(e.target.value)}
                className="rounded border border-slate-700 bg-[#090d16] px-2.5 py-1.5 font-mono text-xs text-slate-200 focus:border-cyan-500 focus:outline-none"
              >
                <option value="">All Categories</option>
                <option value="FOREX">FOREX</option>
                <option value="CRYPTO">CRYPTO</option>
                <option value="METALS">METALS</option>
                <option value="INDICES">INDICES</option>
                <option value="OTHER">OTHER</option>
              </select>
            </div>
          </div>

          {symbols.length === 0 ? (
            <p className="mt-3 rounded bg-[#090d16] p-3 font-mono text-xs text-slate-400">
              No broker symbols available. Log into an active MetaTrader 5 broker session to
              discover instruments.
            </p>
          ) : (
            <div className="mt-3 max-h-64 overflow-auto rounded-lg border border-[var(--border-subtle)]">
              <table className="terminal-table text-left font-mono text-xs">
                <thead className="sticky top-0">
                  <tr>
                    <th className="px-3 py-2">#</th>
                    <th className="px-3 py-2">Broker Symbol</th>
                    <th className="px-3 py-2">Category</th>
                    <th className="px-3 py-2 text-right">Bid</th>
                    <th className="px-3 py-2 text-right">Ask</th>
                    <th className="px-3 py-2 text-right">Spread</th>
                    <th className="px-3 py-2 text-right">Digits</th>
                    <th className="px-3 py-2 text-right">Min Vol</th>
                    <th className="px-3 py-2">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {symbols.map((s, idx) => (
                    <tr
                      key={s.broker_symbol}
                      onClick={() => setSelectedSymbol(s.broker_symbol)}
                      className={`cursor-pointer ${
                        selectedSymbol === s.broker_symbol ? "!bg-cyan-500/15" : ""
                      }`}
                    >
                      <td className="px-3 py-1.5 text-[var(--text-muted)]">{idx + 1}</td>
                      <td className="px-3 py-1.5 font-semibold text-slate-100">
                        {s.broker_symbol}
                      </td>
                      <td className="px-3 py-1.5">
                        <CategoryBadge category={s.category} />
                      </td>
                      <td className="px-3 py-1.5 text-right">
                        <PriceValue value={s.bid} role="bid" digits={s.digits} />
                      </td>
                      <td className="px-3 py-1.5 text-right">
                        <PriceValue value={s.ask} role="ask" digits={s.digits} />
                      </td>
                      <td className="px-3 py-1.5 text-right">
                        <SpreadValue value={s.spread} wideThreshold={35} />
                      </td>
                      <td className="px-3 py-1.5 text-right text-[var(--text-muted)]">{s.digits}</td>
                      <td className="px-3 py-1.5 text-right text-[var(--text-secondary)]">{s.volume_min}</td>
                      <td className="px-3 py-1.5">
                        <StatusBadge status={s.availability_status} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        {/* C. Live Market Data Viewer & D. Historical Data Viewer */}
        <div className="grid gap-4 lg:grid-cols-3">
          <section className="terminal-card p-4">
            <div className="flex items-center justify-between">
              <h2 className="font-mono text-xs font-semibold uppercase tracking-wider text-cyan-300">
                C. Live Tick Viewer
              </h2>
              <span className="inline-flex items-center gap-1.5 font-mono text-[11px] text-[var(--text-muted)]">
                <Radio
                  className={`h-3 w-3 ${wsConnected ? "text-emerald-400" : "text-slate-600"}`}
                />
                <SemanticValue kind={wsConnected ? "profit" : "muted"}>
                  {wsConnected ? "WS LIVE" : "WS IDLE"}
                </SemanticValue>
              </span>
            </div>
            <div className="mt-3 space-y-2 font-mono text-xs tabular-nums">
              <div className="terminal-subcard p-2.5">
                <span className="text-[11px] uppercase tracking-wider text-[var(--text-muted)]">Selected Symbol</span>
                <p className="mt-0.5 text-sm font-semibold text-slate-100">
                  {selectedSymbol || "None Selected"}
                </p>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div className="terminal-subcard p-2.5">
                  <span className="text-[11px] uppercase tracking-wider text-[var(--text-muted)]">Bid</span>
                  <p className="mt-0.5 text-sm font-semibold">
                    <PriceValue value={latestTick?.bid} role="bid" />
                  </p>
                </div>
                <div className="terminal-subcard p-2.5">
                  <span className="text-[11px] uppercase tracking-wider text-[var(--text-muted)]">Ask</span>
                  <p className="mt-0.5 text-sm font-semibold">
                    <PriceValue value={latestTick?.ask} role="ask" />
                  </p>
                </div>
                <div className="terminal-subcard p-2.5">
                  <span className="text-[11px] uppercase tracking-wider text-[var(--text-muted)]">Spread</span>
                  <p className="mt-0.5 text-sm font-semibold">
                    <SpreadValue value={latestTick?.spread} wideThreshold={0.0005} />
                  </p>
                </div>
                <div className="terminal-subcard p-2.5">
                  <span className="text-[11px] uppercase tracking-wider text-[var(--text-muted)]">Freshness</span>
                  <p className="mt-0.5 text-sm font-semibold">
                    <SemanticValue
                      kind={
                        latestTick?.freshness_seconds == null
                          ? "disabled"
                          : latestTick.freshness_seconds > 5
                            ? "warning"
                            : "profit"
                      }
                    >
                      {latestTick?.freshness_seconds != null
                        ? `${latestTick.freshness_seconds}s`
                        : "--"}
                    </SemanticValue>
                  </p>
                </div>
              </div>
              <div className="terminal-subcard flex items-center justify-between p-2.5">
                <span className="text-[11px] uppercase tracking-wider text-[var(--text-muted)]">Quality</span>
                <StatusBadge status={latestTick?.validity_status ?? "unavailable"} />
              </div>
              {tickError && <p className="text-[11px] text-amber-300">{tickError}</p>}
            </div>
          </section>

          <section className="terminal-card p-4 lg:col-span-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="font-mono text-xs font-semibold uppercase tracking-wider text-cyan-300">
                D. Historical OHLC Viewer (<SemanticValue kind="info">{candles.length}</SemanticValue> bars)
              </h2>
              <select
                value={selectedTf}
                onChange={(e) => setSelectedTf(e.target.value)}
                className="rounded border border-slate-700 bg-[#090d16] px-2.5 py-1 font-mono text-xs text-slate-200 focus:border-cyan-500 focus:outline-none"
              >
                {timeframes.map((tf) => (
                  <option key={tf.code} value={tf.code}>
                    {tf.code} — {tf.description}
                  </option>
                ))}
              </select>
            </div>

            {gaps.length > 0 && (
              <p className="mt-2 rounded bg-amber-500/10 p-2 font-mono text-[11px] text-amber-300">
                Detected {gaps.length} interval gap(s) in retrieved history.
              </p>
            )}

            {candleError ? (
              <p className="mt-3 rounded bg-[#090d16] p-3 font-mono text-xs text-slate-400">
                {candleError}
              </p>
            ) : candles.length === 0 ? (
              <p className="mt-3 rounded bg-[#090d16] p-3 font-mono text-xs text-slate-400">
                No historical OHLC bars loaded. Select an active symbol with an authorized MT5
                session.
              </p>
            ) : (
              <div className="mt-3 max-h-64 overflow-auto rounded-lg border border-[var(--border-subtle)]">
                <table className="terminal-table text-left font-mono text-xs">
                  <thead className="sticky top-0">
                    <tr>
                      <th className="px-3 py-1.5">Timestamp (UTC)</th>
                      <th className="px-3 py-1.5 text-right">Open</th>
                      <th className="px-3 py-1.5 text-right">High</th>
                      <th className="px-3 py-1.5 text-right">Low</th>
                      <th className="px-3 py-1.5 text-right">Close</th>
                      <th className="px-3 py-1.5 text-right">Tick Vol</th>
                    </tr>
                  </thead>
                  <tbody>
                    {candles.slice(-30).reverse().map((c) => {
                      const bullish = c.close >= c.open;
                      return (
                        <tr key={c.timestamp_utc}>
                          <td className="px-3 py-1 text-[var(--text-muted)]">{c.timestamp_utc}</td>
                          <td className="px-3 py-1 text-right text-[var(--text-secondary)]">{c.open}</td>
                          <td className="px-3 py-1 text-right text-sem-profit">{c.high}</td>
                          <td className="px-3 py-1 text-right text-sem-loss">{c.low}</td>
                          <td className={`px-3 py-1 text-right font-semibold ${bullish ? "text-sem-profit" : "text-sem-loss"}`}>
                            {c.close}
                          </td>
                          <td className="px-3 py-1 text-right text-sem-ask">{c.tick_volume}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </div>
      </div>
    </TerminalShell>
  );
}
