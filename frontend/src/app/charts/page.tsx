"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Camera, RefreshCw } from "lucide-react";
import {
  MT5TerminalChart,
  MT5_TIMEFRAMES,
  type ChartLiveTick,
  type ChartPriceOverlayLine,
  type ChartUIState,
  type MT5ChartType,
} from "@/components/charts/MT5TerminalChart";
import { GlobalMarketSelector } from "@/components/GlobalMarketSelector";
import { StatusBadge } from "@/components/StatusBadge";
import { TerminalShell } from "@/components/TerminalShell";
import { getApiBaseUrl, getWsBaseUrl } from "@/lib/api";
import type { MarketRegistryItem } from "@/lib/marketRegistry";
import { useSystemStatus } from "@/lib/useSystemStatus";

interface ChartBar {
  timestamp_utc: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume?: number;
  tick_volume?: number;
  real_volume?: number | null;
}

interface IndicatorItem {
  name: string;
  category: string;
  latest_value: number | null;
  interpretation: string;
  valid: boolean;
}

interface OverviewReport {
  what_chart_shows: string;
  supporting_data: string[];
  detected_patterns: string[];
  conflicting_conditions: string[];
  unavailable_information: string[];
  confirmed: boolean;
}

interface SMCZoneItem {
  zone_id: string;
  zone_type: string;
  direction: string;
  tier: string;
  upper_price: number;
  lower_price: number;
  midpoint: number;
  mitigation_state: string;
  confirmation_state: string;
  created_at_utc: string;
  timeframe: string;
  source_event_id: string | null;
  invalidation_level: number | null;
}

interface SMCOverviewData {
  external_trend: string;
  internal_trend: string;
  bos: Array<{ event_id: string; direction: string; broken_level: number }>;
  choch: Array<{ event_id: string; direction: string; broken_level: number }>;
  mss: Array<{ event_id: string; direction: string; broken_level: number }>;
  order_blocks: SMCZoneItem[];
  fvg: SMCZoneItem[];
  liquidity_pools: Array<{ pool_id: string; side: string; price_level: number; status: string }>;
  sweeps: Array<{ sweep_id: string; side: string; sweep_status: string }>;
  premium_discount: { current_zone: string; equilibrium: number; range_high: number; range_low: number } | null;
  session_ranges: Array<{ session_name: string; high: number; low: number; breakout_status: string }>;
  zones: SMCZoneItem[];
}

interface DetectedPatternRow {
  pattern_id: string;
  pattern_name: string;
  pattern_category: string;
  direction: string;
  confirmation_status: string;
  strength: number;
  provider: string;
  timeframe: string;
  overlay_lines?: Array<{ price: number; color: string; title: string; style?: "solid" | "dashed" | "dotted" }>;
}

interface ActiveSignalRow {
  signal_id: string;
  instrument: string;
  provider: string;
  timeframe: string;
  strategy: string;
  direction: string;
  lifecycle_state: string;
  final_decision: string;
  raw_score: number;
  entry_price?: number | null;
  stop_loss?: number | null;
  take_profit?: number | null;
}

interface SRLevel {
  level: number;
  zone_type: string;
  strength?: number;
}

const VALID_PROVIDER_LABELS: Record<string, string> = {
  binance_spot_public: "Binance Spot (Public REST/WS)",
  binance_futures_public: "Binance USD-M Futures (Public REST)",
  biquote_market_data: "biquote.io Market Data",
  mt5_broker_terminal: "MT5 Broker Terminal",
};

function parseApiErrorDetail(rawText: string, statusCode: number): { message: string; state: ChartUIState } {
  try {
    const parsed = JSON.parse(rawText) as { detail?: string | { error?: string; data_state?: string } };
    if (typeof parsed.detail === "object" && parsed.detail !== null) {
      const ds = String(parsed.detail.data_state ?? "");
      const st: ChartUIState =
        ds === "SYMBOL_UNSUPPORTED"
          ? "SYMBOL_UNSUPPORTED"
          : ds === "PROVIDER_DISCONNECTED"
            ? "PROVIDER_DISCONNECTED"
            : ds === "NO_HISTORICAL_DATA"
              ? "NO_HISTORICAL_DATA"
              : "API_ERROR";
      return {
        message: parsed.detail.error ?? `HTTP ${statusCode}`,
        state: st,
      };
    }
    if (typeof parsed.detail === "string") {
      return {
        message: parsed.detail,
        state: statusCode === 404 ? "SYMBOL_UNSUPPORTED" : statusCode === 503 ? "PROVIDER_DISCONNECTED" : "API_ERROR",
      };
    }
  } catch {
    // plain text fallback
  }
  return {
    message: rawText.slice(0, 260) || `HTTP ${statusCode}`,
    state: statusCode === 404 ? "SYMBOL_UNSUPPORTED" : statusCode === 503 ? "PROVIDER_DISCONNECTED" : "API_ERROR",
  };
}

export default function AdvancedChartsPage() {
  const { data: statusData, error: statusError } = useSystemStatus();

  const [symbol, setSymbol] = useState<string>("BTCUSDT");
  const [provider, setProvider] = useState<string>(""); // empty = authoritative backend auto-resolve
  const [providerLabel, setProviderLabel] = useState<string>("");
  const [market, setMarket] = useState<string>("");
  const [volumeType, setVolumeType] = useState<string>("");
  const [executionEligible, setExecutionEligible] = useState<boolean>(false);
  const [hydrated, setHydrated] = useState<boolean>(false);

  const [timeframe, setTimeframe] = useState<string>("M15");
  const [chartType, setChartType] = useState<string>("CANDLESTICK");
  const [bars, setBars] = useState<ChartBar[]>([]);
  const [chartState, setChartState] = useState<ChartUIState>("LOADING_HISTORICAL_DATA");
  const [lastCandleTs, setLastCandleTs] = useState<string | null>(null);
  const [freshnessSeconds, setFreshnessSeconds] = useState<number | null>(null);
  const [liveTick, setLiveTick] = useState<ChartLiveTick | null>(null);
  const [wsStatus, setWsStatus] = useState<string>("connecting");
  const [liveTransport, setLiveTransport] = useState<string>("NONE");

  const [indicators, setIndicators] = useState<IndicatorItem[]>([]);
  const [confluenceSummary, setConfluenceSummary] = useState<string>("");
  const [overview, setOverview] = useState<OverviewReport | null>(null);
  const [mtfAgreement, setMtfAgreement] = useState<string>("");
  const [smcData, setSmcData] = useState<SMCOverviewData | null>(null);
  const [smcMtf, setSmcMtf] = useState<string>("");
  const [selectedZone, setSelectedZone] = useState<SMCZoneItem | null>(null);
  const [showOBs, setShowOBs] = useState<boolean>(true);
  const [showFVGs, setShowFVGs] = useState<boolean>(true);
  const [showLiquidity, setShowLiquidity] = useState<boolean>(true);
  const [showSR, setShowSR] = useState<boolean>(true);
  const [showFib, setShowFib] = useState<boolean>(true);
  const [showPatterns, setShowPatterns] = useState<boolean>(true);
  const [srLevels, setSrLevels] = useState<SRLevel[]>([]);
  const [fibLevels, setFibLevels] = useState<Record<string, number>>({});
  const [candlePatterns, setCandlePatterns] = useState<Array<{ pattern_name: string; direction: string }>>([]);
  const [chartPatterns, setChartPatterns] = useState<Array<{ formation_name: string; direction: string }>>([]);
  const [detectedScannerPatterns, setDetectedScannerPatterns] = useState<DetectedPatternRow[]>([]);
  const [activeSignals, setActiveSignals] = useState<ActiveSignalRow[]>([]);
  const [orderFlowSummary, setOrderFlowSummary] = useState<Record<string, unknown> | null>(null);
  const [cfDerivatives, setCfDerivatives] = useState<Record<string, unknown> | null>(null);
  const [cfSignals, setCfSignals] = useState<Array<Record<string, unknown>>>([]);
  const [chartTypes, setChartTypes] = useState<Array<{ type: string; is_transformed: boolean }>>([]);
  const [snapshotStatus, setSnapshotStatus] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  const reqSeqRef = useRef(0);
  const baseUrl = getApiBaseUrl();

  // Hydrate from URL params FIRST (never clobbered by localStorage), else saved charts selection
  useEffect(() => {
    if (typeof window === "undefined") return;
    const sp = new URLSearchParams(window.location.search);
    const qsSym = sp.get("symbol");
    const qsProv = sp.get("provider");
    const qsMkt = sp.get("market");
    const qsTf = sp.get("timeframe");
    const qsLoadPat = sp.get("loadPatterns");

    if (qsSym) {
      setSymbol(qsSym.trim().toUpperCase());
      setProvider(qsProv ? qsProv.trim().toLowerCase() : "");
      setMarket(qsMkt ? qsMkt.trim().toUpperCase() : "");
      if (qsTf) setTimeframe(qsTf.trim().toUpperCase());
      if (qsLoadPat === "1") setShowPatterns(true);
    } else {
      try {
        const raw = window.localStorage.getItem("ai_trading_market_contexts_v1");
        const store = raw ? (JSON.parse(raw) as Record<string, string>) : {};
        if (store.charts) {
          setSymbol(store.charts.trim().toUpperCase());
        }
        const rawMeta = window.localStorage.getItem("ai_trading_charts_meta_v1");
        if (rawMeta) {
          const meta = JSON.parse(rawMeta) as { provider?: string; market?: string };
          if (meta.provider) setProvider(meta.provider);
          if (meta.market) setMarket(meta.market);
        }
      } catch {
        // ignore storage parse error
      }
    }
    setHydrated(true);
  }, []);

  useEffect(() => {
    if (!hydrated || !symbol) return;
    if (provider !== "binance_futures_public") {
      setCfDerivatives(null);
      setCfSignals([]);
      return;
    }
    let cancelled = false;
    const loadFut = async () => {
      try {
        const [dRes, sRes] = await Promise.all([
          fetch(`${baseUrl}/api/v1/crypto-futures/derivatives/${encodeURIComponent(symbol)}?period=15m`, { cache: "no-store" }),
          fetch(`${baseUrl}/api/v1/crypto-futures/signals?symbol=${encodeURIComponent(symbol)}&limit=5`, { cache: "no-store" }),
        ]);
        if (!cancelled && dRes.ok) setCfDerivatives((await dRes.json()) as Record<string, unknown>);
        if (!cancelled && sRes.ok) setCfSignals(((await sRes.json()) as { signals?: Array<Record<string, unknown>> }).signals ?? []);
      } catch {
        // non-blocking telemetry
      }
    };
    void loadFut();
    return () => {
      cancelled = true;
    };
  }, [baseUrl, hydrated, provider, symbol]);

  const persistSelection = useCallback((nextSym: string, nextProv: string, nextMkt: string) => {
    if (typeof window === "undefined") return;
    try {
      const raw = window.localStorage.getItem("ai_trading_market_contexts_v1");
      const store = raw ? (JSON.parse(raw) as Record<string, string>) : {};
      store.charts = nextSym;
      window.localStorage.setItem("ai_trading_market_contexts_v1", JSON.stringify(store));
      window.localStorage.setItem(
        "ai_trading_charts_meta_v1",
        JSON.stringify({ provider: nextProv, market: nextMkt })
      );
    } catch {
      // ignore storage errors
    }
  }, []);

  const handleMarketSelect = useCallback(
    (sym: string, item?: MarketRegistryItem) => {
      const nextSym = (item?.original_symbol || sym).trim().toUpperCase();
      const nextProv = item?.provider ? item.provider.trim().toLowerCase() : "";
      const nextMkt = item?.market_category ? item.market_category.trim().toUpperCase() : "";
      setLiveTick(null);
      setBars([]);
      setLoadError(null);
      setChartState("LOADING_HISTORICAL_DATA");
      setSymbol(nextSym);
      setProvider(nextProv);
      setProviderLabel(nextProv ? VALID_PROVIDER_LABELS[nextProv] ?? nextProv : "");
      setMarket(nextMkt);
      setExecutionEligible(Boolean(item?.execution_available));
      persistSelection(nextSym, nextProv, nextMkt);
    },
    [persistSelection]
  );

  const provQueryString = useMemo(() => {
    const qs = new URLSearchParams();
    if (provider) qs.set("provider", provider);
    if (market) qs.set("market", market);
    return qs.toString();
  }, [provider, market]);

  const loadAnalysis = useCallback(async () => {
    if (!hydrated || !symbol) return;
    const mySeq = ++reqSeqRef.current;
    setLoadError(null);
    setChartState("LOADING_HISTORICAL_DATA");
    setLiveTick(null);
    setIndicators([]);
    setOverview(null);
    setSmcData(null);
    setSrLevels([]);
    setFibLevels({});
    setCandlePatterns([]);
    setChartPatterns([]);
    setDetectedScannerPatterns([]);
    setActiveSignals([]);
    setOrderFlowSummary(null);

    const qsSuffix = provQueryString ? `&${provQueryString}` : "";
    const qsOnly = provQueryString ? `?${provQueryString}` : "";

    const fetchJsonOrThrow = async (url: string) => {
      const r = await fetch(url, { cache: "no-store" });
      if (!r.ok) {
        const txt = await r.text();
        const parsed = parseApiErrorDetail(txt, r.status);
        const err = new Error(parsed.message) as Error & { uiState?: ChartUIState };
        err.uiState = parsed.state;
        throw err;
      }
      return r.json();
    };

    try {
      const [ctRes, cdRes] = await Promise.all([
        fetchJsonOrThrow(`${baseUrl}/api/v1/analysis/chart-types`),
        fetchJsonOrThrow(
          `${baseUrl}/api/v1/analysis/chart-data/${encodeURIComponent(symbol)}?timeframe=${timeframe}&chart_type=${chartType}&count=200${qsSuffix}`
        ),
      ]);
      if (mySeq !== reqSeqRef.current) return;

      const resolvedProv = String(cdRes.provider ?? provider ?? "");
      const resolvedProvLabel = String(
        cdRes.provider_label ?? VALID_PROVIDER_LABELS[resolvedProv] ?? resolvedProv
      );
      const resolvedMkt = String(cdRes.market ?? market ?? "");
      const loadedBars = (cdRes.bars ?? cdRes.candles ?? []) as ChartBar[];

      setChartTypes(ctRes.chart_types ?? []);
      setBars(loadedBars);
      setProviderLabel(resolvedProvLabel);
      setVolumeType(String(cdRes.volume_type ?? ""));
      setExecutionEligible(Boolean(cdRes.execution_eligible));
      setLastCandleTs(cdRes.latest_timestamp_utc ?? null);
      setFreshnessSeconds(typeof cdRes.freshness_seconds === "number" ? cdRes.freshness_seconds : null);

      if (!provider && resolvedProv) {
        setProvider(resolvedProv);
      }
      if (!market && resolvedMkt) {
        setMarket(resolvedMkt);
      }

      const rawState = String(cdRes.data_state ?? "HISTORICAL_DATA_READY") as ChartUIState;
      if (loadedBars.length === 0) {
        setChartState(
          rawState === "PROVIDER_DISCONNECTED" || rawState === "SYMBOL_UNSUPPORTED"
            ? rawState
            : "NO_HISTORICAL_DATA"
        );
        setLoadError(
          cdRes.error ??
            `No historical bars available for ${symbol} (${timeframe}) from ${resolvedProvLabel || "resolved provider"}.`
        );
      } else {
        setChartState(
          (["MARKET_CLOSED", "STALE_DATA", "HISTORICAL_DATA_READY", "LIVE_UPDATING"].includes(rawState)
            ? rawState
            : "HISTORICAL_DATA_READY") as ChartUIState
        );
      }

      const resolvedSuffix = resolvedProv
        ? `&provider=${encodeURIComponent(resolvedProv)}${resolvedMkt ? `&market=${encodeURIComponent(resolvedMkt)}` : ""}`
        : qsSuffix;
      const resolvedOnly = resolvedProv
        ? `?provider=${encodeURIComponent(resolvedProv)}${resolvedMkt ? `&market=${encodeURIComponent(resolvedMkt)}` : ""}`
        : qsOnly;

      // Secondary indicators/overview/SMC/orderflow/tick/patterns/signals (never mask primary bars)
      void Promise.allSettled([
        fetchJsonOrThrow(
          `${baseUrl}/api/v1/analysis/indicators/${encodeURIComponent(symbol)}?timeframe=${timeframe}&count=200${resolvedSuffix}`
        ).then((indRes) => {
          if (mySeq !== reqSeqRef.current) return;
          setIndicators(indRes.indicators ?? []);
          setConfluenceSummary(indRes.confluence?.summary ?? "");
        }),
        fetchJsonOrThrow(
          `${baseUrl}/api/v1/analysis/overview/${encodeURIComponent(symbol)}?timeframe=${timeframe}&count=200${resolvedSuffix}`
        ).then((ovRes) => {
          if (mySeq !== reqSeqRef.current) return;
          setOverview(ovRes.overview ?? null);
        }),
        fetchJsonOrThrow(`${baseUrl}/api/v1/market/tick/${encodeURIComponent(symbol)}${resolvedOnly}`).then(
          (tk) => {
            if (mySeq !== reqSeqRef.current) return;
            if (tk.tick?.bid != null && tk.tick?.ask != null) {
              setLiveTick({
                symbol: String(tk.tick.broker_symbol ?? symbol),
                bid: Number(tk.tick.bid),
                ask: Number(tk.tick.ask),
                spread: tk.tick.spread ?? tk.tick.spread_points,
                ts: tk.tick.broker_timestamp_utc ?? tk.tick.local_receipt_utc,
                provider: String(tk.provider ?? resolvedProv),
                transport: String(tk.transport ?? "REST"),
              });
              if (typeof tk.tick.freshness_seconds === "number") {
                setFreshnessSeconds(tk.tick.freshness_seconds);
              }
              if (tk.data_state === "LIVE_UPDATING" && loadedBars.length > 0) {
                setChartState("LIVE_UPDATING");
              } else if (tk.data_state === "MARKET_CLOSED" && loadedBars.length > 0) {
                setChartState("MARKET_CLOSED");
              } else if (tk.data_state === "STALE_DATA" && loadedBars.length > 0) {
                setChartState("STALE_DATA");
              }
            }
          }
        ),
        fetchJsonOrThrow(
          `${baseUrl}/api/v1/analysis/multi-timeframe/${encodeURIComponent(symbol)}?timeframes=D1,H4,H1,M15${resolvedSuffix}`
        ).then((mtfRes) => {
          if (mySeq !== reqSeqRef.current) return;
          setMtfAgreement(
            mtfRes.overall_agreement
              ? `${mtfRes.overall_agreement}${mtfRes.conflicting_timeframes ? " (CONFLICTING)" : ""}`
              : ""
          );
        }),
        fetchJsonOrThrow(
          `${baseUrl}/api/v1/smc/overview/${encodeURIComponent(symbol)}?timeframe=${timeframe}&count=250${resolvedSuffix}`
        ).then((smcRes) => {
          if (mySeq !== reqSeqRef.current) return;
          setSmcData(smcRes ?? null);
        }),
        fetchJsonOrThrow(
          `${baseUrl}/api/v1/smc/multi-timeframe/${encodeURIComponent(symbol)}?timeframes=D1,H4,H1,M15${resolvedSuffix}`
        ).then((smcMtfRes) => {
          if (mySeq !== reqSeqRef.current) return;
          setSmcMtf(
            smcMtfRes.dominant_structure
              ? `${smcMtfRes.dominant_structure}${smcMtfRes.conflicting ? " (CONFLICTING)" : ""}`
              : ""
          );
        }),
        fetchJsonOrThrow(
          `${baseUrl}/api/v1/analysis/support-resistance/${encodeURIComponent(symbol)}?timeframe=${timeframe}${resolvedSuffix}`
        ).then((sr) => {
          if (mySeq !== reqSeqRef.current) return;
          const merged: SRLevel[] = [
            ...((sr.support ?? []) as Array<{ price_level?: number; level?: number; strength?: number }>).map(
              (z) => ({ level: Number(z.level ?? z.price_level ?? 0), zone_type: "SUPPORT", strength: z.strength })
            ),
            ...((sr.resistance ?? []) as Array<{ price_level?: number; level?: number; strength?: number }>).map(
              (z) => ({ level: Number(z.level ?? z.price_level ?? 0), zone_type: "RESISTANCE", strength: z.strength })
            ),
          ].filter((z) => Number.isFinite(z.level) && z.level > 0);
          setSrLevels(merged.length ? merged : (sr.zones ?? []));
        }),
        fetchJsonOrThrow(
          `${baseUrl}/api/v1/analysis/fibonacci/${encodeURIComponent(symbol)}?timeframe=${timeframe}${resolvedSuffix}`
        ).then((fb) => {
          if (mySeq !== reqSeqRef.current) return;
          const levels = fb.fibonacci?.retracement_levels ?? fb.retracement_levels ?? {};
          setFibLevels(levels);
        }),
        fetchJsonOrThrow(
          `${baseUrl}/api/v1/analysis/candlestick-patterns/${encodeURIComponent(symbol)}?timeframe=${timeframe}${resolvedSuffix}`
        ).then((cp) => {
          if (mySeq !== reqSeqRef.current) return;
          setCandlePatterns(cp.patterns ?? []);
        }),
        fetchJsonOrThrow(
          `${baseUrl}/api/v1/analysis/chart-patterns/${encodeURIComponent(symbol)}?timeframe=${timeframe}${resolvedSuffix}`
        ).then((fp) => {
          if (mySeq !== reqSeqRef.current) return;
          setChartPatterns(fp.formations ?? []);
        }),
        fetchJsonOrThrow(
          `${baseUrl}/api/v1/order-flow/overview/${encodeURIComponent(symbol)}?timeframe=${timeframe}${resolvedSuffix}`
        ).then((of) => {
          if (mySeq !== reqSeqRef.current) return;
          setOrderFlowSummary(of.summary ?? null);
        }),
        fetchJsonOrThrow(
          `${baseUrl}/api/v1/scanner/patterns/${encodeURIComponent(symbol)}?timeframe=${timeframe}${resolvedProv ? `&provider=${encodeURIComponent(resolvedProv)}` : ""}`
        ).then((pat) => {
          if (mySeq !== reqSeqRef.current) return;
          setDetectedScannerPatterns(pat.patterns ?? []);
        }),
        fetchJsonOrThrow(`${baseUrl}/api/v1/opportunities/unified-signals?limit=100`).then((sigRes) => {
          if (mySeq !== reqSeqRef.current) return;
          const all = (sigRes.signals ?? sigRes.items ?? []) as ActiveSignalRow[];
          setActiveSignals(
            all.filter(
              (s) =>
                s.instrument.toUpperCase() === symbol.toUpperCase() &&
                (!resolvedProv || !s.provider || s.provider === resolvedProv)
            )
          );
        }),
      ]);
    } catch (err) {
      if (mySeq !== reqSeqRef.current) return;
      const e = err as Error & { uiState?: ChartUIState };
      setBars([]);
      setChartState(e.uiState ?? "API_ERROR");
      setLoadError(e.message || "Failed to load chart data");
    }
  }, [hydrated, baseUrl, symbol, timeframe, chartType, provQueryString, provider, market]);

  useEffect(() => {
    void loadAnalysis();
  }, [loadAnalysis]);

  // Instrument-specific live WebSocket stream with automatic REST fallback polling
  useEffect(() => {
    if (!hydrated || !symbol || !provider) return;
    let active = true;
    let ws: WebSocket | null = null;
    let pollTimer: ReturnType<typeof setInterval> | null = null;

    const startRestFallback = (label: string) => {
      if (pollTimer || !active) return;
      setLiveTransport(label);
      const pollMs = provider === "biquote_market_data" ? 15_000 : 5_000;
      const runPoll = async () => {
        if (!active) return;
        try {
          const qs = `?provider=${encodeURIComponent(provider)}${market ? `&market=${encodeURIComponent(market)}` : ""}`;
          const r = await fetch(`${baseUrl}/api/v1/market/tick/${encodeURIComponent(symbol)}${qs}`, {
            cache: "no-store",
          });
          if (!r.ok || !active) return;
          const tk = await r.json();
          if (tk.tick?.bid != null && tk.tick?.ask != null) {
            setLiveTick({
              symbol: String(tk.tick.broker_symbol ?? symbol),
              bid: Number(tk.tick.bid),
              ask: Number(tk.tick.ask),
              spread: tk.tick.spread ?? tk.tick.spread_points,
              ts: tk.tick.broker_timestamp_utc ?? tk.tick.local_receipt_utc,
              provider,
              transport: label,
            });
            setFreshnessSeconds(typeof tk.tick.freshness_seconds === "number" ? tk.tick.freshness_seconds : 0);
            if (tk.data_state === "LIVE_UPDATING") {
              setWsStatus("polling_live");
              setChartState((prev) => (prev === "LOADING_HISTORICAL_DATA" ? prev : "LIVE_UPDATING"));
            } else if (tk.data_state === "MARKET_CLOSED") {
              setWsStatus("closed");
              setChartState((prev) => (prev === "NO_HISTORICAL_DATA" ? prev : "MARKET_CLOSED"));
            } else {
              setWsStatus("stale");
              setChartState((prev) => (prev === "NO_HISTORICAL_DATA" ? prev : "STALE_DATA"));
            }
          }
        } catch {
          if (active) setWsStatus("disconnected");
        }
      };
      pollTimer = setInterval(() => void runPoll(), pollMs);
    };

    try {
      setWsStatus("connecting");
      setLiveTransport("WS");
      ws = new WebSocket(
        `${getWsBaseUrl()}/ws/market-data?symbols=${encodeURIComponent(symbol)}&provider=${encodeURIComponent(provider)}`
      );
      ws.onmessage = (ev) => {
        if (!active) return;
        try {
          const msg = JSON.parse(ev.data) as {
            type?: string;
            provider?: string;
            transport?: string;
            upstream_ws_status?: string;
            symbol?: string;
            bid?: number;
            ask?: number;
            last?: number;
            spread_points?: number;
            timestamp_utc?: string;
            data?: { symbol?: string; bid?: number; ask?: number; spread_points?: number; broker_timestamp_utc?: string };
          };
          if (msg.type === "subscribed") {
            if (msg.transport === "REST_FALLBACK") {
              setWsStatus("rest_fallback");
              startRestFallback("REST_FALLBACK");
            } else {
              // Socket opened, still awaiting first tick for THIS exact instrument
              setWsStatus("awaiting_tick");
            }
            return;
          }
          if (msg.type === "heartbeat") {
            if (msg.upstream_ws_status === "REST_FALLBACK") {
              startRestFallback("REST_FALLBACK");
            }
            return;
          }
          const tSym = (msg.symbol ?? msg.data?.symbol ?? "").toUpperCase();
          if (tSym && tSym !== symbol.toUpperCase()) return;
          const bid = msg.bid ?? msg.data?.bid ?? msg.last;
          const ask = msg.ask ?? msg.data?.ask ?? msg.last;
          if (msg.type === "tick" && bid != null && ask != null) {
            const ts = msg.data?.broker_timestamp_utc ?? msg.timestamp_utc ?? new Date().toISOString();
            const tickAgeSec = Math.max(0, Math.round((Date.now() - new Date(ts).getTime()) / 1000));
            setLiveTick({
              symbol: symbol.toUpperCase(),
              bid: Number(bid),
              ask: Number(ask),
              spread: msg.spread_points ?? msg.data?.spread_points ?? Number((Number(ask) - Number(bid)).toFixed(6)),
              ts,
              provider: msg.provider ?? provider,
              transport: "WS",
            });
            setFreshnessSeconds(tickAgeSec);
            if (tickAgeSec <= 90) {
              setWsStatus("live");
              setLiveTransport("WS");
              setChartState((prev) =>
                prev === "LOADING_HISTORICAL_DATA" || prev === "NO_HISTORICAL_DATA" ? prev : "LIVE_UPDATING"
              );
            } else {
              setWsStatus("stale");
              setLiveTransport("WS");
              setChartState((prev) =>
                prev === "MARKET_CLOSED" || prev === "LOADING_HISTORICAL_DATA" || prev === "NO_HISTORICAL_DATA"
                  ? prev
                  : "STALE_DATA"
              );
            }
          }
        } catch {
          // ignore malformed frame
        }
      };
      ws.onerror = () => {
        if (!active) return;
        setWsStatus("disconnected");
        startRestFallback("REST_FALLBACK");
      };
      ws.onclose = () => {
        if (!active) return;
        startRestFallback("REST_FALLBACK");
      };
    } catch {
      startRestFallback("REST_FALLBACK");
    }

    return () => {
      active = false;
      if (ws) ws.close();
      if (pollTimer) clearInterval(pollTimer);
    };
  }, [hydrated, baseUrl, symbol, provider, market]);

  const canvasOverlayLines = useMemo<ChartPriceOverlayLine[]>(() => {
    const out: ChartPriceOverlayLine[] = [];
    if (smcData) {
      if (showOBs) {
        for (const ob of (smcData.order_blocks ?? []).slice(0, 4)) {
          out.push({
            price: ob.midpoint,
            color: ob.direction === "BULLISH" ? "#10b981" : "#f43f5e",
            title: `${ob.direction === "BULLISH" ? "Bull" : "Bear"} OB (${ob.mitigation_state})`,
            style: "dashed",
          });
        }
      }
      if (showFVGs) {
        for (const fv of (smcData.fvg ?? []).slice(0, 4)) {
          out.push({
            price: fv.midpoint,
            color: "#a855f7",
            title: `${fv.direction === "BULLISH" ? "Bull" : "Bear"} FVG`,
            style: "dotted",
          });
        }
      }
      if (showLiquidity) {
        for (const lp of (smcData.liquidity_pools ?? []).slice(0, 3)) {
          out.push({
            price: lp.price_level,
            color: "#eab308",
            title: `Liq ${lp.side}`,
            style: "dotted",
          });
        }
      }
    }
    if (showSR) {
      for (const z of srLevels.slice(0, 4)) {
        out.push({
          price: z.level,
          color: z.zone_type === "SUPPORT" ? "#22c55e" : "#f59e0b",
          title: z.zone_type === "SUPPORT" ? "Support" : "Resistance",
          style: "solid",
        });
      }
    }
    if (showFib) {
      for (const [k, v] of Object.entries(fibLevels).slice(0, 4)) {
        if (typeof v === "number" && v > 0) {
          out.push({
            price: v,
            color: "#38bdf8",
            title: `Fib ${k}`,
            style: "dotted",
          });
        }
      }
    }
    if (showPatterns) {
      for (const p of detectedScannerPatterns.slice(0, 3)) {
        for (const l of (p.overlay_lines ?? []).slice(0, 2)) {
          if (l.price > 0) {
            out.push({
              price: l.price,
              color: l.color || "#22d3ee",
              title: l.title,
              style: l.style ?? "dashed",
            });
          }
        }
      }
    }
    return out;
  }, [smcData, showOBs, showFVGs, showLiquidity, showSR, showFib, showPatterns, srLevels, fibLevels, detectedScannerPatterns]);

  const handleSnapshot = async () => {
    setSnapshotStatus("Rendering...");
    try {
      const res = await fetch(`${baseUrl}/api/v1/analysis/snapshot/${encodeURIComponent(symbol)}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          timeframe,
          chart_type: chartType,
          count: 120,
          provider: provider || undefined,
          market: market || undefined,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail));
      setSnapshotStatus(`Saved: ${data.snapshot.local_path}`);
    } catch (err) {
      setSnapshotStatus(err instanceof Error ? err.message : "Snapshot unavailable");
    }
  };

  return (
    <TerminalShell statusData={statusData} backendError={statusError}>
      <div className="space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-800/80 pb-4">
          <div>
            <h1 className="text-lg font-semibold tracking-tight text-slate-100">
              Advanced Chart Intelligence & TA Workstation (M03 + M04)
            </h1>
            <p className="text-xs text-slate-400">
              42 Indicators • 21 Candlestick Patterns • 14 Chart Formations • 12 Chart Types •
              22 Chart Understanding Skills
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <GlobalMarketSelector
              mode="single"
              value={symbol}
              onChange={handleMarketSelect}
              compact
              className="w-48"
              testId="charts-market-selector"
            />
            <select
              value={timeframe}
              onChange={(e) => setTimeframe(e.target.value)}
              className="rounded border border-slate-700 bg-[#090d16] px-2.5 py-1.5 font-mono text-xs text-slate-200"
            >
              {MT5_TIMEFRAMES.map((tf) => (
                <option key={tf} value={tf}>
                  {tf}
                </option>
              ))}
            </select>
            <select
              value={chartType}
              onChange={(e) => setChartType(e.target.value)}
              className="rounded border border-slate-700 bg-[#090d16] px-2.5 py-1.5 font-mono text-xs text-slate-200"
            >
              {(chartTypes.length ? chartTypes : [{ type: "CANDLESTICK", is_transformed: false }]).map(
                (ct) => (
                  <option key={ct.type} value={ct.type}>
                    {ct.type}
                    {ct.is_transformed ? " (Transformed)" : ""}
                  </option>
                )
              )}
            </select>
            <button
              type="button"
              onClick={() => void handleSnapshot()}
              className="inline-flex items-center gap-1.5 rounded border border-cyan-500/40 bg-cyan-500/10 px-3 py-1.5 font-mono text-xs text-cyan-200 hover:bg-cyan-500/20"
            >
              <Camera className="h-3.5 w-3.5" />
              PNG Snapshot
            </button>
            <button
              type="button"
              onClick={() => void loadAnalysis()}
              className="inline-flex items-center gap-1.5 rounded border border-slate-700 bg-slate-900 px-3 py-1.5 font-mono text-xs text-slate-200"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Analyze
            </button>
          </div>
        </div>

        {/* Authoritative Provenance & State Banner */}
        <div className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-800 bg-[#0d131f] px-3 py-2 font-mono text-[11px]">
          <div className="flex flex-wrap items-center gap-3">
            <span className="font-bold text-slate-100">{symbol} ({timeframe})</span>
            <span className="text-cyan-300">Provider: {providerLabel || provider || "RESOLVING..."}</span>
            {market ? <span className="text-slate-400">Market: {market}</span> : null}
            <span className={executionEligible ? "rounded bg-emerald-500/15 px-1.5 py-0.5 text-emerald-300" : "rounded bg-cyan-500/15 px-1.5 py-0.5 text-cyan-300"}>
              {executionEligible ? "EXECUTION_ELIGIBLE (MT5_DEMO)" : "DATA_ONLY"}
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <StatusBadge status={chartState} />
            <span className="text-slate-400">Bars: <strong className="text-slate-100">{bars.length}</strong></span>
            {freshnessSeconds != null ? <span className="text-slate-400">Fresh: <strong className="text-slate-200">{freshnessSeconds}s</strong></span> : null}
          </div>
        </div>

        {loadError && (
          <div className="rounded border border-rose-500/40 bg-rose-500/10 p-3 font-mono text-xs text-rose-200">
            <strong>[{chartState}]</strong> {loadError}
          </div>
        )}
        {snapshotStatus && (
          <div className="rounded border border-slate-700 bg-[#0d131f] p-2.5 font-mono text-xs text-cyan-300">
            {snapshotStatus}
          </div>
        )}

        {/* Interactive Workstation Chart (M03/M04 + M05/M06 SMC + S/R + Fib + Pattern Overlays) */}
        <div className="rounded border border-slate-800 bg-[#0b101b] p-3">
          <div className="mb-2 flex flex-wrap items-center gap-3 font-mono text-[11px] text-slate-300">
            <span className="text-slate-400">Canvas Overlays:</span>
            <label className="flex items-center gap-1">
              <input type="checkbox" checked={showOBs} onChange={(e) => setShowOBs(e.target.checked)} />
              Order Blocks
            </label>
            <label className="flex items-center gap-1">
              <input type="checkbox" checked={showFVGs} onChange={(e) => setShowFVGs(e.target.checked)} />
              FVGs
            </label>
            <label className="flex items-center gap-1">
              <input type="checkbox" checked={showLiquidity} onChange={(e) => setShowLiquidity(e.target.checked)} />
              Liquidity
            </label>
            <label className="flex items-center gap-1">
              <input type="checkbox" checked={showSR} onChange={(e) => setShowSR(e.target.checked)} />
              Support/Resistance
            </label>
            <label className="flex items-center gap-1">
              <input type="checkbox" checked={showFib} onChange={(e) => setShowFib(e.target.checked)} />
              Fibonacci
            </label>
            <label className="flex items-center gap-1">
              <input type="checkbox" checked={showPatterns} onChange={(e) => setShowPatterns(e.target.checked)} />
              Scanner Patterns ({detectedScannerPatterns.length})
            </label>
          </div>
          <MT5TerminalChart
            symbol={symbol}
            timeframe={timeframe}
            chartType={
              (["CANDLESTICK", "OHLC_BAR", "LINE", "HEIKIN_ASHI"].includes(chartType)
                ? chartType
                : "CANDLESTICK") as MT5ChartType
            }
            candles={bars.map((b) => ({
              ...b,
              tick_volume: b.tick_volume ?? b.volume ?? 0,
              real_volume: b.real_volume ?? undefined,
            }))}
            liveTick={liveTick}
            wsStatus={wsStatus}
            liveTransport={liveTransport}
            provider={provider || undefined}
            providerLabel={providerLabel || undefined}
            market={market || undefined}
            volumeType={volumeType || undefined}
            chartState={chartState}
            lastCandleTs={lastCandleTs}
            freshnessSeconds={freshnessSeconds}
            positions={[]}
            pendingOrders={[]}
            hLines={[]}
            extraPriceLines={canvasOverlayLines}
            onTimeframeChange={(tf) => setTimeframe(tf)}
            onChartTypeChange={(ct) => setChartType(ct)}
            onAddHLine={() => {}}
            onClearHLines={() => {}}
          />
          {bars.length === 0 && (
            <p className="p-3 text-center font-mono text-xs text-slate-400">
              [{chartState}] {loadError ?? `No historical bars available for ${symbol} (${timeframe}) from ${providerLabel || provider || "provider"}.`}
            </p>
          )}
        </div>

        {/* Active Scanner Patterns & Signals for Selected Instrument */}
        {(detectedScannerPatterns.length > 0 || activeSignals.length > 0) && (
          <div className="grid gap-4 lg:grid-cols-2">
            <div className="rounded border border-slate-800 bg-[#0d131f] p-4 font-mono text-xs">
              <h2 className="font-semibold uppercase tracking-wider text-cyan-300">
                Detected Scanner Patterns ({detectedScannerPatterns.length})
              </h2>
              <div className="mt-2 max-h-40 space-y-1 overflow-auto">
                {detectedScannerPatterns.slice(0, 10).map((p) => (
                  <div key={p.pattern_id} className="flex items-center justify-between rounded bg-[#090d16] px-2 py-1">
                    <span className="text-slate-200">{p.pattern_name} ({p.timeframe})</span>
                    <div className="flex items-center gap-2">
                      <StatusBadge status={p.direction} />
                      <StatusBadge status={p.confirmation_status} />
                    </div>
                  </div>
                ))}
              </div>
            </div>
            <div className="rounded border border-slate-800 bg-[#0d131f] p-4 font-mono text-xs">
              <h2 className="font-semibold uppercase tracking-wider text-violet-300">
                Unified Signals ({activeSignals.length})
              </h2>
              <div className="mt-2 max-h-40 space-y-1 overflow-auto">
                {activeSignals.length === 0 ? (
                  <p className="text-slate-500">No signals generated for {symbol} ({provider || "auto"}).</p>
                ) : (
                  activeSignals.slice(0, 8).map((s) => (
                    <div key={s.signal_id} className="flex items-center justify-between rounded bg-[#090d16] px-2 py-1">
                      <span className="text-slate-200">{s.strategy} ({s.timeframe})</span>
                      <div className="flex items-center gap-2">
                        <StatusBadge status={s.direction} />
                        <StatusBadge status={s.lifecycle_state} />
                      </div>
                    </div>
                  ))
                )}
              </div>
            </div>
          </div>
        )}

        {/* Candlestick Patterns, Chart Formations & Order Flow Provenance */}
        <div className="grid gap-4 lg:grid-cols-3">
          <div className="rounded border border-slate-800 bg-[#0d131f] p-4 font-mono text-xs">
            <h2 className="font-semibold uppercase tracking-wider text-slate-300">
              Candlestick Patterns (21)
            </h2>
            <div className="mt-2 space-y-1">
              {candlePatterns.length === 0 ? (
                <p className="text-slate-500">No active candlestick pattern detected.</p>
              ) : (
                candlePatterns.slice(0, 6).map((p, idx) => (
                  <div key={`${p.pattern_name}-${idx}`} className="flex justify-between rounded bg-[#090d16] px-2 py-1">
                    <span className="text-slate-200">{p.pattern_name}</span>
                    <StatusBadge status={p.direction ?? "NEUTRAL"} />
                  </div>
                ))
              )}
            </div>
          </div>
          <div className="rounded border border-slate-800 bg-[#0d131f] p-4 font-mono text-xs">
            <h2 className="font-semibold uppercase tracking-wider text-slate-300">
              Chart Formations (14)
            </h2>
            <div className="mt-2 space-y-1">
              {chartPatterns.length === 0 ? (
                <p className="text-slate-500">No active chart formation detected.</p>
              ) : (
                chartPatterns.slice(0, 6).map((f, idx) => (
                  <div key={`${f.formation_name}-${idx}`} className="flex justify-between rounded bg-[#090d16] px-2 py-1">
                    <span className="text-slate-200">{f.formation_name}</span>
                    <StatusBadge status={f.direction ?? "NEUTRAL"} />
                  </div>
                ))
              )}
            </div>
          </div>
          <div className="rounded border border-slate-800 bg-[#0d131f] p-4 font-mono text-xs">
            <h2 className="font-semibold uppercase tracking-wider text-slate-300">
              Order Flow Summary (M07/M08)
            </h2>
            {orderFlowSummary ? (
              <div className="mt-2 space-y-1.5 text-slate-300">
                <div className="flex justify-between">
                  <span className="text-slate-400">Provenance:</span>
                  <StatusBadge status={String(orderFlowSummary.data_provenance ?? "ESTIMATED_TICK_FLOW")} />
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Volume Type:</span>
                  <span>{String(orderFlowSummary.volume_type ?? (volumeType || "UNAVAILABLE"))}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Net Delta:</span>
                  <span>{String((orderFlowSummary.volume_delta as { net_delta?: number } | undefined)?.net_delta ?? "--")}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">CVD Slope:</span>
                  <span>{String((orderFlowSummary.cvd as { cvd_slope?: number } | undefined)?.cvd_slope ?? "--")}</span>
                </div>
                <p className="text-[10px] text-slate-500">
                  {provider === "mt5_broker_terminal"
                    ? "MT5 tick volume is an aggressor-flow estimate, not centralized exchange DOM."
                    : `Candle-level flow computed strictly from ${providerLabel || provider || "external"} OHLCV bars (no MT5 tick contamination).`}
                </p>
              </div>
            ) : (
              <p className="mt-2 text-slate-500">Order flow summary unavailable.</p>
            )}
          </div>
        </div>

        {/* Binance USD-M Futures Derivatives Telemetry (only for binance_futures_public) */}
        {provider === "binance_futures_public" && cfDerivatives && (
          <section className="rounded border border-cyan-500/30 bg-[#0d131f] p-4 font-mono text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-2">
              <h2 className="font-semibold uppercase tracking-wider text-cyan-200">
                USDⓈ-M Futures Derivatives Telemetry — {symbol}
              </h2>
              <StatusBadge status={String(cfDerivatives.derivatives_bias ?? "NEUTRAL")} />
            </div>
            <div className="mt-3 grid grid-cols-2 gap-2 md:grid-cols-4 lg:grid-cols-6 text-[11px]">
              <div className="rounded bg-[#090d16] p-2"><span className="text-slate-400 block">Open Interest</span><span className="text-slate-100 tabular-nums">{cfDerivatives.open_interest_usd != null ? `$${(Number(cfDerivatives.open_interest_usd) / 1e6).toFixed(2)}M` : "—"}</span></div>
              <div className="rounded bg-[#090d16] p-2"><span className="text-slate-400 block">OI 4h / Div</span><span className="text-slate-100 tabular-nums">{cfDerivatives.oi_change_4h_pct != null ? `${Number(cfDerivatives.oi_change_4h_pct).toFixed(2)}%` : "—"} • {String(cfDerivatives.price_oi_divergence ?? "—")}</span></div>
              <div className="rounded bg-[#090d16] p-2"><span className="text-slate-400 block">Funding (bps / z)</span><span className="text-amber-300 tabular-nums">{cfDerivatives.current_funding_bps != null ? `${Number(cfDerivatives.current_funding_bps).toFixed(3)}` : "—"} / {cfDerivatives.funding_z_score != null ? Number(cfDerivatives.funding_z_score).toFixed(2) : "—"}</span></div>
              <div className="rounded bg-[#090d16] p-2"><span className="text-slate-400 block">Basis (bps)</span><span className="text-cyan-300 tabular-nums">{cfDerivatives.basis_bps != null ? `${Number(cfDerivatives.basis_bps).toFixed(2)}` : "—"} ({String(cfDerivatives.premium_state ?? "—")})</span></div>
              <div className="rounded bg-[#090d16] p-2"><span className="text-slate-400 block">OB / Agg Imb</span><span className="text-slate-100 tabular-nums">{String(cfDerivatives.orderbook_imbalance ?? "—")} / {String(cfDerivatives.agg_trade_imbalance ?? "—")}</span></div>
              <div className="rounded bg-[#090d16] p-2"><span className="text-slate-400 block">Liquidations</span><span className="text-slate-300">{String(cfDerivatives.liquidation_pressure ?? "UNAVAILABLE")}</span></div>
            </div>
            {cfSignals.length > 0 && (
              <div className="mt-2 flex flex-wrap gap-2 text-[10px]">
                {cfSignals.slice(0, 3).map((s) => (
                  <span key={String(s.signal_id)} className="rounded border border-slate-700 bg-[#090d16] px-2 py-1 text-slate-300">
                    {String(s.strategy_id)} {String(s.direction)} ({String(s.lifecycle_state)}) • Entry {String(s.entry_ref ?? "—")} • SL {String(s.stop_loss ?? "—")} • TP1 {String(s.tp1 ?? "—")}
                  </span>
                ))}
              </div>
            )}
            <p className="mt-2 text-[10px] text-slate-500">{String(cfDerivatives.positioning_caveat ?? "")}</p>
          </section>
        )}

        {/* Indicator Confluence + Chart Understanding + MTF */}
        <div className="grid gap-4 lg:grid-cols-3">
          <div className="rounded border border-slate-800 bg-[#0d131f] p-4">
            <h2 className="font-mono text-xs font-semibold uppercase tracking-wider text-slate-300">
              Indicator Confluence
            </h2>
            <p className="mt-2 font-mono text-xs text-cyan-300">
              {confluenceSummary || "Awaiting candle data"}
            </p>
            <div className="mt-3 max-h-56 space-y-1.5 overflow-auto font-mono text-xs">
              {indicators.map((ind) => (
                <div
                  key={ind.name}
                  className="flex items-center justify-between rounded bg-[#090d16] px-2.5 py-1.5"
                >
                  <span className="text-slate-300">{ind.name}</span>
                  <div className="flex items-center gap-2">
                    <span className="text-slate-200 tabular-nums">
                      {ind.latest_value != null ? ind.latest_value.toFixed(4) : "--"}
                    </span>
                    <StatusBadge status={ind.interpretation ?? "NEUTRAL"} />
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="rounded border border-slate-800 bg-[#0d131f] p-4 lg:col-span-2">
            <div className="flex items-center justify-between">
              <h2 className="font-mono text-xs font-semibold uppercase tracking-wider text-slate-300">
                Deterministic Chart Understanding (22 Skills)
              </h2>
              <span className="font-mono text-xs text-slate-400">
                MTF: {mtfAgreement || "UNAVAILABLE"}
              </span>
            </div>
            {overview ? (
              <div className="mt-3 space-y-2.5 text-xs text-slate-300">
                <p className="rounded bg-[#090d16] p-3 font-medium text-slate-100">
                  {overview.what_chart_shows}
                </p>
                {overview.supporting_data.length > 0 && (
                  <ul className="space-y-1 font-mono text-[11px] text-slate-400">
                    {overview.supporting_data.map((s) => (
                      <li key={s}>• {s}</li>
                    ))}
                  </ul>
                )}
                {overview.unavailable_information.length > 0 && (
                  <p className="font-mono text-[11px] text-amber-300">
                    Unavailable: {overview.unavailable_information.join("; ")}
                  </p>
                )}
              </div>
            ) : (
              <p className="mt-3 font-mono text-xs text-slate-400">No analysis loaded.</p>
            )}
          </div>
        </div>

        {/* SMC Analysis Layer (M05 + M06) */}
        <section className="rounded border border-slate-800 bg-[#0d131f] p-4">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-3">
            <div>
              <h2 className="font-mono text-xs font-semibold uppercase tracking-wider text-slate-300">
                Smart Money Concepts & Price Action Layer (M05 + M06)
              </h2>
              <p className="font-mono text-[11px] text-slate-400">
                MTF SMC: {smcMtf || "UNAVAILABLE"} • Dealing Zone:{" "}
                {smcData?.premium_discount?.current_zone ?? "UNKNOWN"}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-3 font-mono text-[11px] text-slate-300">
              <label className="inline-flex items-center gap-1.5">
                <input type="checkbox" checked={showOBs} onChange={(e) => setShowOBs(e.target.checked)} />
                Order Blocks
              </label>
              <label className="inline-flex items-center gap-1.5">
                <input type="checkbox" checked={showFVGs} onChange={(e) => setShowFVGs(e.target.checked)} />
                FVGs
              </label>
              <label className="inline-flex items-center gap-1.5">
                <input type="checkbox" checked={showLiquidity} onChange={(e) => setShowLiquidity(e.target.checked)} />
                Liquidity
              </label>
            </div>
          </div>

          <div className="mt-3 grid gap-3 font-mono text-xs sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded bg-[#090d16] p-2.5">
              <span className="text-slate-500">External / Internal</span>
              <p className="mt-0.5 text-slate-100">
                {smcData?.external_trend ?? "NEUTRAL"} / {smcData?.internal_trend ?? "NEUTRAL"}
              </p>
            </div>
            <div className="rounded bg-[#090d16] p-2.5">
              <span className="text-slate-500">BOS / CHoCH / MSS</span>
              <p className="mt-0.5 text-slate-200 tabular-nums">
                {smcData?.bos.length ?? 0} / {smcData?.choch.length ?? 0} / {smcData?.mss.length ?? 0}
              </p>
            </div>
            <div className="rounded bg-[#090d16] p-2.5">
              <span className="text-slate-500">Active OBs / FVGs</span>
              <p className="mt-0.5 text-slate-200 tabular-nums">
                {smcData?.order_blocks.filter((z) => z.mitigation_state !== "INVALIDATED").length ?? 0} /{" "}
                {smcData?.fvg.filter((z) => z.mitigation_state !== "INVALIDATED").length ?? 0}
              </p>
            </div>
            <div className="rounded bg-[#090d16] p-2.5">
              <span className="text-slate-500">Liquidity Pools / Sweeps</span>
              <p className="mt-0.5 text-slate-200 tabular-nums">
                {smcData?.liquidity_pools.length ?? 0} / {smcData?.sweeps.length ?? 0}
              </p>
            </div>
          </div>

          <div className="mt-4 grid gap-4 lg:grid-cols-2">
            <div className="max-h-48 overflow-auto rounded border border-slate-800 bg-[#090d16] p-2 font-mono text-xs">
              {(smcData?.zones ?? [])
                .filter((z) => (showOBs || z.zone_type !== "ORDER_BLOCK") && (showFVGs || z.zone_type !== "FVG"))
                .slice(-15)
                .map((z) => (
                  <button
                    key={z.zone_id}
                    type="button"
                    onClick={() => setSelectedZone(z)}
                    className={`flex w-full items-center justify-between rounded px-2 py-1.5 text-left hover:bg-slate-800/60 ${
                      selectedZone?.zone_id === z.zone_id ? "bg-cyan-500/15" : ""
                    }`}
                  >
                    <span className="text-cyan-300">
                      {z.zone_type} ({z.direction})
                    </span>
                    <span className="text-slate-300 tabular-nums">
                      {z.lower_price.toFixed(5)} – {z.upper_price.toFixed(5)}
                    </span>
                    <span className="text-slate-400">{z.mitigation_state}</span>
                  </button>
                ))}
              {(smcData?.zones.length ?? 0) === 0 && (
                <p className="p-2 text-slate-500">No SMC zones detected yet.</p>
              )}
            </div>

            <div className="rounded border border-slate-800 bg-[#090d16] p-3 font-mono text-xs">
              <p className="font-semibold uppercase text-slate-400">Zone Details</p>
              {selectedZone ? (
                <dl className="mt-2 space-y-1 text-[11px]">
                  <div className="flex justify-between">
                    <dt className="text-slate-500">Type / Tier</dt>
                    <dd className="text-slate-200">
                      {selectedZone.zone_type} ({selectedZone.tier})
                    </dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-slate-500">Direction</dt>
                    <dd className="text-slate-200">{selectedZone.direction}</dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-slate-500">Bounds</dt>
                    <dd className="text-slate-200 tabular-nums">
                      {selectedZone.lower_price} – {selectedZone.upper_price}
                    </dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-slate-500">Mitigation / Confirmation</dt>
                    <dd className="text-slate-200">
                      {selectedZone.mitigation_state} / {selectedZone.confirmation_state}
                    </dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-slate-500">Invalidation Level</dt>
                    <dd className="text-rose-300 tabular-nums">
                      {selectedZone.invalidation_level ?? "--"}
                    </dd>
                  </div>
                </dl>
              ) : (
                <p className="mt-2 text-slate-500">
                  Select an Order Block, FVG, IFVG, Breaker, or Mitigation Block to inspect.
                </p>
              )}
            </div>
          </div>
        </section>
      </div>
    </TerminalShell>
  );
}
