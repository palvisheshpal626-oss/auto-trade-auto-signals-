"use client";

import { useCallback, useEffect, useState } from "react";
import { RefreshCw, ShieldCheck } from "lucide-react";
import {
  MT5TerminalChart,
  type ChartPriceOverlayLine,
  type ChartSignalOverlay,
  type MT5ChartType,
} from "@/components/charts/MT5TerminalChart";
import { GlobalMarketSelector } from "@/components/GlobalMarketSelector";
import {
  PnLValue,
  SemanticValue,
  TradeDirectionBadge,
} from "@/components/SemanticValue";
import { StatusBadge } from "@/components/StatusBadge";
import { TerminalShell } from "@/components/TerminalShell";
import { getApiBaseUrl, getWsBaseUrl } from "@/lib/api";
import { usePageMarketSelection } from "@/lib/marketRegistry";
import { useSystemStatus } from "@/lib/useSystemStatus";

interface CandleItem {
  timestamp_utc: string;
  open: number;
  high: number;
  low: number;
  close: number;
  tick_volume?: number;
}

interface WatchSymbol {
  broker_symbol: string;
  category: string;
  digits?: number;
  bid?: number | null;
  ask?: number | null;
  spread?: number;
  availability_status: string;
}

interface MT5Pos {
  position_ticket: number;
  symbol: string;
  direction: string;
  volume: number;
  entry_price: number;
  current_price: number;
  sl?: number | null;
  tp?: number | null;
  floating_pnl: number;
  swap?: number;
  commission?: number;
  opened_at_utc?: string;
  estimated_net_pnl?: number;
  remaining_to_tp_money?: number | null;
  remaining_to_sl_money?: number | null;
  status: string;
}

interface MT5PendingOrd {
  ticket: number;
  symbol: string;
  type: number;
  volume_current: number;
  price_open: number;
  sl: number;
  tp: number;
  state: number;
  time_setup?: number;
}

interface MT5Ord {
  internal_order_id: string;
  broker_order_ticket?: number | null;
  symbol: string;
  direction: string;
  order_type: string;
  requested_volume: number;
  actual_fill_price?: number | null;
  status: string;
  broker_comment: string;
}

function maskId(val: unknown): string {
  if (val == null) return "--";
  const s = String(val);
  if (s.length <= 4) return "****";
  return `${"*".repeat(s.length - 4)}${s.slice(-4)}`;
}

export default function TradingWorkspacePage() {
  const { data: statusData, error: backendError, refresh: refreshStatus } = useSystemStatus();
  const baseUrl = getApiBaseUrl();

  const [symbol, setSymbol] = usePageMarketSelection("trading");
  const [selectedProvider, setSelectedProvider] = useState<string>("mt5_broker_terminal");
  const [selectedMarket, setSelectedMarket] = useState<string>("MT5_BROKER");
  const [isExecutionEnabled, setIsExecutionEnabled] = useState<boolean>(true);
  const [chartMeta, setChartMeta] = useState<{
    provider?: string;
    dataState?: string;
    volumeType?: string;
    latestTs?: string | null;
    loadedCount?: number;
  }>({});
  const [showPatternsOverlay, setShowPatternsOverlay] = useState(false);
  const [patternCount, setPatternCount] = useState<number>(0);
  const [timeframe, setTimeframe] = useState("M15");
  const [signalOverlay, setSignalOverlay] = useState<ChartSignalOverlay | null>(null);
  const [extraPriceLines, setExtraPriceLines] = useState<ChartPriceOverlayLine[]>([]);
  const [showSmcOverlays, setShowSmcOverlays] = useState(false);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const sp = new URLSearchParams(window.location.search);
    const qsSym = sp.get("symbol");
    const qsTf = sp.get("timeframe");
    const qsProv = sp.get("provider");
    const qsMkt = sp.get("market");
    const qsLoadPat = sp.get("loadPatterns");
    if (qsSym) setSymbol(qsSym.toUpperCase());
    if (qsTf) setTimeframe(qsTf.toUpperCase());
    if (qsProv) {
      setSelectedProvider(qsProv);
      setIsExecutionEnabled(qsProv === "mt5_broker_terminal");
    }
    if (qsMkt) setSelectedMarket(qsMkt.toUpperCase());
    if (qsLoadPat === "1") setShowPatternsOverlay(true);
    const qsDir = sp.get("direction");
    const qsEntry = sp.get("entry");
    const qsSl = sp.get("sl");
    const qsTp1 = sp.get("tp1");
    const qsTp2 = sp.get("tp2");
    const qsTp3 = sp.get("tp3");
    const qsInv = sp.get("invalidation");
    const qsStrat = sp.get("strategy");
    const qsRr = sp.get("rr");
    const qsScore = sp.get("score");
    if (qsDir && (qsEntry || qsSl || qsTp1)) {
      setSignalOverlay({
        direction: qsDir.toUpperCase(),
        entry: qsEntry ? Number(qsEntry) : null,
        sl: qsSl ? Number(qsSl) : null,
        tp1: qsTp1 ? Number(qsTp1) : null,
        tp2: qsTp2 ? Number(qsTp2) : null,
        tp3: qsTp3 ? Number(qsTp3) : null,
        invalidation: qsInv ? Number(qsInv) : null,
        strategy: qsStrat,
        rr: qsRr ? Number(qsRr) : null,
        score: qsScore ? Number(qsScore) : null,
      });
      if (qsSl) setSlPrice(qsSl);
      if (qsTp1) setTpPrice(qsTp1);
    }
  }, []);
  const [chartType, setChartType] = useState<MT5ChartType>("CANDLESTICK");
  const [candles, setCandles] = useState<CandleItem[]>([]);
  const [chartError, setChartError] = useState<string | null>(null);
  const [loadingMoreHistory, setLoadingMoreHistory] = useState(false);
  const [hasMoreHistory, setHasMoreHistory] = useState(true);
  const [hLines, setHLines] = useState<number[]>([]);

  const [symbols, setSymbols] = useState<WatchSymbol[]>([]);
  const [liveTick, setLiveTick] = useState<{
    bid?: number;
    ask?: number;
    spread?: number;
    ts?: string;
  } | null>(null);
  const [wsStatus, setWsStatus] = useState<"connecting" | "live" | "disconnected">("disconnected");

  const [orderType, setOrderType] = useState<"MARKET" | "LIMIT" | "STOP">("MARKET");
  const [entryPrice, setEntryPrice] = useState("");
  const [slPrice, setSlPrice] = useState("");
  const [tpPrice, setTpPrice] = useState("");
  const [useMoneyTp, setUseMoneyTp] = useState(true);
  const [useMoneySl, setUseMoneySl] = useState(true);
  const [moneyTpAmt, setMoneyTpAmt] = useState(100);
  const [moneySlAmt, setMoneySlAmt] = useState(200);
  const [previewMsg, setPreviewMsg] = useState<string | null>(null);
  const [tradeMsg, setTradeMsg] = useState<string | null>(null);

  const [positions, setPositions] = useState<MT5Pos[]>([]);
  const [selectedTickets, setSelectedTickets] = useState<number[]>([]);
  const [orders, setOrders] = useState<MT5Ord[]>([]);
  const [pendingOrders, setPendingOrders] = useState<MT5PendingOrd[]>([]);
  const [bottomTab, setBottomTab] = useState<"positions" | "pending" | "orders">("positions");

  const [bulkCmd, setBulkCmd] = useState("10 BUY EURUSD 0.01 LOT");
  const [bulkCount, setBulkCount] = useState(10);
  const [bulkLot, setBulkLot] = useState(0.01);
  const [bulkDir, setBulkDir] = useState<"BUY" | "SELL">("BUY");
  const [bulkPreview, setBulkPreview] = useState<Record<string, unknown> | null>(null);
  const [bulkBatch, setBulkBatch] = useState<Record<string, unknown> | null>(null);
  const [autoMode, setAutoMode] = useState<"MANUAL" | "SIGNAL_APPROVAL" | "AUTONOMOUS_DEMO">(
    "MANUAL"
  );
  const [autoStatusMsg, setAutoStatusMsg] = useState<string | null>(null);

  useEffect(() => {
    setLiveTick(null);
    setEntryPrice("");
    setPreviewMsg(null);
  }, [symbol]);

  const mt5 = statusData?.services.mt5;
  const acct = mt5?.account;
  const isMt5Connected = mt5?.status === "connected";

  const loadWorkspaceData = useCallback(async () => {
    try {
      const provQs = selectedProvider ? `provider=${encodeURIComponent(selectedProvider)}&market=${encodeURIComponent(selectedMarket)}` : "";
      const [symRes, posRes, ordRes, pendRes, mmRes, tickRes, atRes] = await Promise.all([
        fetch(`${baseUrl}/api/v1/market/symbols?limit=50`),
        fetch(`${baseUrl}/api/v1/mt5/positions`),
        fetch(`${baseUrl}/api/v1/mt5/orders`),
        fetch(`${baseUrl}/api/v1/mt5/pending-orders`),
        fetch(`${baseUrl}/api/v1/risk/money-management`),
        fetch(`${baseUrl}/api/v1/market/tick/${encodeURIComponent(symbol)}${provQs ? `?${provQs}` : ""}`),
        fetch(`${baseUrl}/api/v1/auto-trader/status`),
      ]);
      if (symRes.ok) {
        const s = await symRes.json();
        setSymbols(s.symbols ?? []);
      }
      if (posRes.ok) setPositions(await posRes.json());
      if (ordRes.ok) setOrders(await ordRes.json());
      if (pendRes.ok) setPendingOrders(await pendRes.json());
      if (atRes.ok) {
        const at = await atRes.json();
        if (at.config?.mode) setAutoMode(at.config.mode);
      }
      if (tickRes.ok) {
        const tk = await tickRes.json();
        if (tk.tick?.bid != null && tk.tick?.ask != null) {
          setLiveTick({
            bid: tk.tick.bid,
            ask: tk.tick.ask,
            spread: tk.tick.spread ?? tk.tick.spread_points,
            ts: tk.tick.broker_timestamp_utc ?? tk.tick.local_receipt_utc,
          });
        }
      }
      if (mmRes.ok) {
        const mm = await mmRes.json();
        setUseMoneyTp(Boolean(mm.enable_money_tp));
        setUseMoneySl(Boolean(mm.enable_money_sl));
        setMoneyTpAmt(Number(mm.take_profit_amount ?? 100));
        setMoneySlAmt(Number(mm.stop_loss_amount ?? 200));
      }
    } catch {
      // Handled by backendError banner
    }
  }, [baseUrl, symbol, selectedProvider, selectedMarket]);

  const loadChartBars = useCallback(async () => {
    setChartError(null);
    setHasMoreHistory(true);
    try {
      const provQs = selectedProvider
        ? `&provider=${encodeURIComponent(selectedProvider)}&market=${encodeURIComponent(selectedMarket)}`
        : "";
      const res = await fetch(
        `${baseUrl}/api/v1/market/candles/${encodeURIComponent(symbol)}?timeframe=${timeframe}&count=300&start_pos=0${provQs}`
      );
      if (!res.ok) {
        const txt = await res.text();
        setCandles([]);
        setChartError(`Chart data unavailable: ${txt}`);
        return;
      }
      const d = await res.json();
      const series = (d.candles ?? d.bars ?? []) as CandleItem[];
      setCandles(series);
      setHasMoreHistory(selectedProvider === "mt5_broker_terminal" && series.length >= 50);
      setChartMeta({
        provider: String(d.provider ?? selectedProvider ?? "mt5_broker_terminal"),
        dataState: String(d.data_state ?? "HISTORICAL"),
        volumeType: String(d.volume_type ?? "TICK_VOLUME"),
        latestTs: (d.latest_timestamp_utc as string | null) ?? null,
        loadedCount: series.length,
      });
      if (series.length === 0) {
        setChartError(
          `No live or historical bars available for ${symbol} (${timeframe}, ${selectedProvider}).`
        );
      }
    } catch (err) {
      setCandles([]);
      setChartError(err instanceof Error ? err.message : "Failed to load chart bars");
    }
  }, [baseUrl, symbol, timeframe, selectedProvider, selectedMarket]);

  const loadMoreHistory = useCallback(async () => {
    if (loadingMoreHistory || !hasMoreHistory || candles.length === 0) return;
    setLoadingMoreHistory(true);
    try {
      const res = await fetch(
        `${baseUrl}/api/v1/market/candles/${encodeURIComponent(symbol)}?timeframe=${timeframe}&count=200&start_pos=${candles.length}`
      );
      if (!res.ok) {
        setHasMoreHistory(false);
        return;
      }
      const d = await res.json();
      const older = (d.candles ?? d.bars ?? []) as CandleItem[];
      if (older.length === 0) {
        setHasMoreHistory(false);
        return;
      }
      setCandles((prev) => {
        const seen = new Set(prev.map((c) => c.timestamp_utc));
        const uniqueOlder = older.filter((c) => !seen.has(c.timestamp_utc));
        if (uniqueOlder.length === 0) {
          setHasMoreHistory(false);
          return prev;
        }
        return [...uniqueOlder, ...prev];
      });
    } catch {
      // keep existing bars
    } finally {
      setLoadingMoreHistory(false);
    }
  }, [baseUrl, symbol, timeframe, candles.length, loadingMoreHistory, hasMoreHistory]);

  useEffect(() => {
    void loadWorkspaceData();
    void loadChartBars();
  }, [loadWorkspaceData, loadChartBars]);

  // WebSocket live tick subscription with heartbeat & stale-state handling
  useEffect(() => {
    let ws: WebSocket | null = null;
    try {
      setWsStatus("connecting");
      ws = new WebSocket(`${getWsBaseUrl()}/ws/market-data?symbols=${encodeURIComponent(symbol)}&provider=${encodeURIComponent(selectedProvider)}`);
      ws.onopen = () => setWsStatus("live");
      ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data) as {
            type?: string;
            bid?: number;
            ask?: number;
            spread_points?: number;
            timestamp_utc?: string;
            data?: {
              bid?: number;
              ask?: number;
              spread_points?: number;
              broker_timestamp_utc?: string;
            };
          };
          const bid = msg.data?.bid ?? msg.bid;
          const ask = msg.data?.ask ?? msg.ask;
          if (bid != null && ask != null) {
            const rawSpread =
              (msg.data as { spread?: number } | undefined)?.spread ??
              msg.data?.spread_points ??
              msg.spread_points;
            setLiveTick({
              bid,
              ask,
              spread: rawSpread,
              ts: msg.data?.broker_timestamp_utc ?? msg.timestamp_utc,
            });
          }
        } catch {
          // ignore malformed frame
        }
      };
      ws.onerror = () => setWsStatus("disconnected");
      ws.onclose = () => setWsStatus("disconnected");
    } catch {
      setWsStatus("disconnected");
    }
    return () => {
      if (ws) ws.close();
    };
  }, [symbol]);

  async function handleMt5Connect(connect: boolean) {
    const res = await fetch(`${baseUrl}/api/v1/mt5/${connect ? "connect" : "disconnect"}`, {
      method: "POST",
    });
    const d = await res.json();
    setTradeMsg(
      connect
        ? `MT5 Connect: connected=${String(d.connected)}${d.error ? ` — ${d.error}` : ""}`
        : "MT5 Disconnected."
    );
    await refreshStatus();
    await loadWorkspaceData();
    await loadChartBars();
  }

  async function previewMoneyTargets(direction: "BUY" | "SELL") {
    const px = Number(entryPrice) || (direction === "BUY" ? liveTick?.ask : liveTick?.bid) || 0;
    if (px <= 0) {
      setPreviewMsg("No live MT5 tick or Entry Price entered to preview SL/TP.");
      return;
    }
    const res = await fetch(`${baseUrl}/api/v1/risk/money-management/preview`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        symbol,
        direction,
        volume: 0.1,
        entry_price: px,
        take_profit_amount: useMoneyTp ? moneyTpAmt : null,
        stop_loss_amount: useMoneySl ? moneySlAmt : null,
      }),
    });
    if (!res.ok) {
      setPreviewMsg(`Preview failed: ${await res.text()}`);
      return;
    }
    const q = await res.json();
    if (q.calculated_sl_price) setSlPrice(String(q.calculated_sl_price));
    if (q.calculated_tp_price) setTpPrice(String(q.calculated_tp_price));
    setPreviewMsg(
      `[${q.calculation_method}] TP=${q.calculated_tp_price ?? "--"} (Net: +${q.estimated_net_tp_money ?? "--"}) | SL=${q.calculated_sl_price ?? "--"} (Net: -${q.estimated_net_sl_money ?? "--"}) | Valid=${String(q.broker_valid)}`
    );
  }

  useEffect(() => {
    if (!showPatternsOverlay) return;
    void (async () => {
      try {
        const r = await fetch(
          `${baseUrl}/api/v1/scanner/patterns/${encodeURIComponent(symbol)}?timeframe=${encodeURIComponent(timeframe)}&provider=${encodeURIComponent(selectedProvider)}`,
          { cache: "no-store" }
        );
        if (r.ok) {
          const pd = await r.json();
          setPatternCount(Number(pd.total ?? 0));
          const patLines = (pd.overlay_lines ?? []) as ChartPriceOverlayLine[];
          if (patLines.length > 0) {
            setExtraPriceLines((prev) => {
              const seen = new Set(prev.map((x) => `${x.title}:${x.price}`));
              const merged = [...prev];
              for (const ln of patLines) {
                const k = `${ln.title}:${ln.price}`;
                if (!seen.has(k)) {
                  seen.add(k);
                  merged.push(ln);
                }
              }
              return merged.slice(0, 24);
            });
          }
        }
      } catch {
        // ignore pattern overlay fetch errors
      }
    })();
  }, [baseUrl, symbol, timeframe, selectedProvider, showPatternsOverlay]);

  async function submitOrder(direction: "BUY" | "SELL") {
    if (!isExecutionEnabled) {
      setTradeMsg(
        `BLOCKED: ${symbol} (${selectedProvider}) is DATA_ONLY. Only authorized MT5 broker symbols can be submitted for DEMO execution.`
      );
      return;
    }
    if (!isMt5Connected) {
      setTradeMsg("BLOCKED: MT5 is DISCONNECTED. Authorize MT5 Demo session before trading.");
      return;
    }
    if (
      !window.confirm(
        `Submit ${orderType} ${direction} on ${symbol} through M18 Risk Firewall -> M19 MT5?`
      )
    ) {
      return;
    }
    const res = await fetch(`${baseUrl}/api/v1/trading/order`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        symbol,
        direction,
        order_type: orderType,
        entry_price: entryPrice ? Number(entryPrice) : null,
        stop_loss: slPrice ? Number(slPrice) : null,
        take_profit: tpPrice ? Number(tpPrice) : null,
        timeframe,
        confirm: true,
      }),
    });
    const d = await res.json();
    setTradeMsg(
      res.ok
        ? `${d.executed ? "EXECUTED" : "REJECTED"}: ${d.message}`
        : `Order blocked (${res.status}): ${d.detail ?? JSON.stringify(d)}`
    );
    await loadWorkspaceData();
  }

  return (
    <TerminalShell statusData={statusData} backendError={backendError}>
      <div className="space-y-4">
        {/* Top MT5 Connection Panel */}
        <div className="flex flex-wrap items-center justify-between gap-3 rounded border border-slate-800 bg-[#0b101b] p-3 font-mono text-xs">
          <div className="flex flex-wrap items-center gap-4">
            <div className="flex items-center gap-2">
              <span className="text-slate-400">MT5:</span>
              <StatusBadge status={mt5?.status ?? "disconnected"} />
            </div>
            <span>
              ID: <strong className="text-slate-200">{maskId(acct?.login)}</strong>
            </span>
            <span>
              Broker: <strong className="text-slate-200">{acct?.server ?? "--"}</strong>
            </span>
            <span>
              Type: <strong className="text-cyan-300">{acct?.trade_mode ?? "DISCONNECTED"}</strong>
            </span>
            <span>
              Bal:{" "}
              <strong className="text-slate-200">
                {acct?.balance != null ? `${acct.balance.toFixed(2)} ${acct.currency ?? ""}` : "--"}
              </strong>
            </span>
            <span>
              Eq:{" "}
              <strong className="text-slate-200">
                {acct?.equity != null ? `${acct.equity.toFixed(2)} ${acct.currency ?? ""}` : "--"}
              </strong>
            </span>
            <span>
              Lev: <strong className="text-slate-200">{acct?.leverage ? `1:${acct.leverage}` : "--"}</strong>
            </span>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => void handleMt5Connect(true)}
              className="rounded border border-emerald-500/40 bg-emerald-500/15 px-2.5 py-1 text-emerald-300 hover:bg-emerald-500/25"
            >
              Connect MT5
            </button>
            <button
              type="button"
              onClick={() => void handleMt5Connect(false)}
              className="rounded border border-slate-700 bg-slate-900 px-2.5 py-1 text-slate-300"
            >
              Disconnect
            </button>
            <button
              type="button"
              onClick={() => {
                void refreshStatus();
                void loadWorkspaceData();
                void loadChartBars();
              }}
              className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-900 px-2.5 py-1 text-slate-200"
            >
              <RefreshCw className="h-3 w-3" />
              Refresh
            </button>
          </div>
        </div>

        {tradeMsg && (
          <p className="rounded border border-cyan-500/30 bg-cyan-500/10 px-3 py-2 font-mono text-xs text-cyan-200">
            {tradeMsg}
          </p>
        )}

        {/* Main 3-Column Trading Workspace */}
        <div className="grid gap-4 lg:grid-cols-12">
          {/* Market Watch (Left) */}
          <div className="rounded border border-slate-800 bg-[#0b101b] p-3 font-mono text-xs lg:col-span-3">
            <div className="mb-2 flex items-center justify-between border-b border-slate-800 pb-2">
              <span className="font-semibold text-slate-200">Market Watch</span>
              <span
                className={
                  wsStatus === "live" && isMt5Connected ? "text-emerald-300" : "text-amber-300"
                }
              >
                WS: {wsStatus.toUpperCase()}
              </span>
            </div>
            {symbols.length === 0 ? (
              <p className="text-[11px] text-slate-500">
                UNAVAILABLE — Connect MT5 to discover broker symbols.
              </p>
            ) : (
              <div className="max-h-[430px] space-y-1 overflow-y-auto">
                {symbols.map((s) => (
                  <button
                    key={s.broker_symbol}
                    type="button"
                    onClick={() => setSymbol(s.broker_symbol)}
                    className={`flex w-full items-center justify-between rounded px-2 py-1 text-left ${
                      symbol === s.broker_symbol
                        ? "bg-cyan-500/20 text-cyan-200"
                        : "hover:bg-slate-800/60 text-slate-300"
                    }`}
                  >
                    <span>{s.broker_symbol}</span>
                    <span className="text-[11px] tabular-nums">
                      {s.bid != null
                        ? s.bid.toFixed(s.digits ?? (s.broker_symbol.includes("JPY") ? 3 : 5))
                        : "UNAVAILABLE"}
                    </span>
                  </button>
                ))}
              </div>
            )}
          </div>

          {/* Interactive Chart (Center) */}
          <div className="space-y-2 rounded border border-slate-800 bg-[#0b101b] p-3 font-mono text-xs lg:col-span-6">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="text-[11px] text-slate-400">Symbol:</span>
                <GlobalMarketSelector
                  mode="single"
                  value={symbol}
                  onChange={(sym, item) => {
                    setSymbol(sym);
                    const prov = item?.provider || (sym.endsWith("USDT") ? "binance_spot_public" : "mt5_broker_terminal");
                    setSelectedProvider(prov);
                    setSelectedMarket(item?.market_category || (prov === "mt5_broker_terminal" ? "MT5_BROKER" : "CRYPTO_SPOT"));
                    setIsExecutionEnabled(Boolean(item ? item.execution_available : prov === "mt5_broker_terminal"));
                    setExtraPriceLines([]);
                    setPatternCount(0);
                  }}
                  compact
                  className="w-52"
                  testId="trading-market-selector"
                />
                {!isExecutionEnabled && (
                  <span className="rounded border border-amber-500/40 bg-amber-500/15 px-1.5 py-0.5 text-[10px] font-semibold text-amber-300">
                    DATA_ONLY ({selectedProvider})
                  </span>
                )}
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => {
                    setShowPatternsOverlay((prev) => {
                      if (prev) setExtraPriceLines([]);
                      return !prev;
                    });
                  }}
                  className={`rounded border px-2 py-1 text-[11px] ${
                    showPatternsOverlay
                      ? "border-emerald-500/50 bg-emerald-500/15 text-emerald-200"
                      : "border-slate-700 bg-slate-900 text-slate-300 hover:bg-slate-800"
                  }`}
                >
                  {showPatternsOverlay ? `Patterns: ON (${patternCount})` : "Patterns: OFF"}
                </button>
                <button
                  type="button"
                  onClick={async () => {
                    if (showSmcOverlays) {
                      setShowSmcOverlays(false);
                      setExtraPriceLines([]);
                      return;
                    }
                    setShowSmcOverlays(true);
                    try {
                      const [smcR, srR] = await Promise.all([
                        fetch(`${baseUrl}/api/v1/smc/overview/${encodeURIComponent(symbol)}?timeframe=${timeframe}`),
                        fetch(`${baseUrl}/api/v1/analysis/support-resistance/${encodeURIComponent(symbol)}?timeframe=${timeframe}`),
                      ]);
                      const lines: ChartPriceOverlayLine[] = [];
                      if (smcR.ok) {
                        const smcD = await smcR.json();
                        for (const ob of (smcD.order_blocks ?? []).slice(0, 4)) {
                          lines.push({
                            price: Number(ob.midpoint),
                            color: ob.direction === "BULLISH" ? "#10b981" : "#f43f5e",
                            title: `${ob.direction === "BULLISH" ? "Bull" : "Bear"} OB`,
                            style: "dashed",
                          });
                        }
                        for (const fv of (smcD.fvg ?? []).slice(0, 4)) {
                          lines.push({
                            price: Number(fv.midpoint),
                            color: "#a855f7",
                            title: `${fv.direction === "BULLISH" ? "Bull" : "Bear"} FVG`,
                            style: "dotted",
                          });
                        }
                      }
                      if (srR.ok) {
                        const srD = await srR.json();
                        for (const z of (srD.zones ?? []).slice(0, 4)) {
                          lines.push({
                            price: Number(z.level),
                            color: z.zone_type === "SUPPORT" ? "#22c55e" : "#f59e0b",
                            title: z.zone_type === "SUPPORT" ? "Support" : "Resistance",
                            style: "dotted",
                          });
                        }
                      }
                      setExtraPriceLines(lines);
                    } catch {
                      // ignore
                    }
                  }}
                  className={`rounded border px-2 py-1 text-[11px] ${
                    showSmcOverlays
                      ? "border-purple-500/50 bg-purple-500/15 text-purple-200"
                      : "border-slate-700 bg-slate-900 text-slate-300 hover:bg-slate-800"
                  }`}
                >
                  {showSmcOverlays ? "SMC/S&R: ON" : "SMC/S&R: OFF"}
                </button>
                <button
                  type="button"
                  onClick={() => void loadChartBars()}
                  className="flex items-center gap-1 rounded border border-slate-700 bg-slate-900 px-2 py-1 text-[11px] text-slate-300 hover:bg-slate-800"
                >
                  <RefreshCw className="h-3 w-3" />
                  Reload Bars
                </button>
              </div>
            </div>

            {chartMeta.loadedCount != null && (
              <div className="flex flex-wrap items-center gap-3 text-[10px] text-slate-400">
                <span>Provider: <strong className="text-cyan-300">{chartMeta.provider}</strong></span>
                <span>State: <strong className={chartMeta.dataState === "LIVE" ? "text-emerald-400" : "text-amber-300"}>{chartMeta.dataState}</strong></span>
                <span>Bars Loaded: <strong className="text-slate-200">{chartMeta.loadedCount}</strong></span>
                <span>Vol Type: <strong className="text-slate-200">{chartMeta.volumeType}</strong></span>
                {chartMeta.latestTs && <span>Latest Bar: <strong className="text-slate-200">{chartMeta.latestTs.slice(0, 19).replace("T", " ")} UTC</strong></span>}
              </div>
            )}

            {signalOverlay && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded border border-cyan-500/30 bg-cyan-500/10 px-2.5 py-1.5 text-[11px] text-cyan-100">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-semibold text-cyan-300">
                    AUTO FIND SIGNAL: {symbol} {signalOverlay.direction} ({timeframe})
                  </span>
                  {signalOverlay.strategy && <span>Strategy: {signalOverlay.strategy}</span>}
                  {signalOverlay.score != null && <span>Score: {signalOverlay.score}/100</span>}
                  {signalOverlay.rr != null && <span>R:R 1:{signalOverlay.rr}</span>}
                </div>
                <button
                  type="button"
                  onClick={() => setSignalOverlay(null)}
                  className="rounded border border-slate-700 bg-slate-900 px-2 py-0.5 text-[10px] text-slate-300 hover:bg-slate-800"
                >
                  Clear Overlay
                </button>
              </div>
            )}

            <MT5TerminalChart
              symbol={symbol}
              timeframe={timeframe}
              chartType={chartType}
              candles={candles}
              liveTick={
                liveTick?.bid != null && liveTick?.ask != null
                  ? {
                      symbol,
                      bid: liveTick.bid,
                      ask: liveTick.ask,
                      spread: liveTick.spread,
                      ts: liveTick.ts,
                      provider: chartMeta.provider || selectedProvider,
                    }
                  : null
              }
              wsStatus={wsStatus}
              provider={chartMeta.provider || selectedProvider}
              market={selectedMarket}
              volumeType={chartMeta.volumeType}
              lastCandleTs={chartMeta.latestTs}
              positions={positions}
              pendingOrders={pendingOrders}
              hLines={hLines}
              draftSl={slPrice ? Number(slPrice) : null}
              draftTp={tpPrice ? Number(tpPrice) : null}
              signalOverlay={signalOverlay}
              extraPriceLines={extraPriceLines}
              chartError={chartError}
              loadingMore={loadingMoreHistory}
              hasMoreHistory={hasMoreHistory}
              onLoadMoreHistory={() => void loadMoreHistory()}
              onTimeframeChange={(tf) => setTimeframe(tf)}
              onChartTypeChange={(ct) => setChartType(ct)}
              onAddHLine={(p) => setHLines((prev) => [...prev, p])}
              onClearHLines={() => setHLines([])}
            />
          </div>

          {/* Guarded Order Ticket (Right) */}
          <div className="space-y-3 rounded border border-slate-800 bg-[#0b101b] p-3 font-mono text-xs lg:col-span-3">
            <div className="flex items-center justify-between border-b border-slate-800 pb-2">
              <span className="font-semibold text-slate-200">Order Ticket (M18→M19)</span>
              <ShieldCheck className="h-4 w-4 text-emerald-400" />
            </div>

            <div className="grid grid-cols-3 gap-1">
              {(["MARKET", "LIMIT", "STOP"] as const).map((ot) => (
                <button
                  key={ot}
                  type="button"
                  onClick={() => setOrderType(ot)}
                  className={`rounded py-1 ${
                    orderType === ot
                      ? "bg-cyan-500/20 text-cyan-300 border border-cyan-500/40"
                      : "bg-slate-900 text-slate-400"
                  }`}
                >
                  {ot}
                </button>
              ))}
            </div>

            {orderType !== "MARKET" && (
              <label className="block space-y-1 text-slate-400">
                <span>Entry Price</span>
                <input
                  type="number"
                  step="0.0001"
                  value={entryPrice}
                  onChange={(e) => setEntryPrice(e.target.value)}
                  className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
                />
              </label>
            )}

            <div className="grid grid-cols-2 gap-2">
              <label className="space-y-1 text-slate-400">
                <span>SL Price</span>
                <input
                  type="number"
                  step="0.0001"
                  value={slPrice}
                  onChange={(e) => setSlPrice(e.target.value)}
                  className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-rose-300"
                />
              </label>
              <label className="space-y-1 text-slate-400">
                <span>TP Price</span>
                <input
                  type="number"
                  step="0.0001"
                  value={tpPrice}
                  onChange={(e) => setTpPrice(e.target.value)}
                  className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-emerald-300"
                />
              </label>
            </div>

            <div className="space-y-2 rounded border border-slate-800 bg-[#090d16] p-2.5">
              <div className="text-[11px] font-semibold text-slate-300">Money-Based SL / TP</div>
              <div className="grid grid-cols-2 gap-2">
                <label className="flex items-center gap-1 text-emerald-300">
                  <input
                    type="checkbox"
                    checked={useMoneyTp}
                    onChange={(e) => setUseMoneyTp(e.target.checked)}
                  />
                  TP ($)
                </label>
                <input
                  type="number"
                  value={moneyTpAmt}
                  onChange={(e) => setMoneyTpAmt(Number(e.target.value))}
                  className="rounded border border-slate-700 bg-slate-900 px-2 py-0.5 text-emerald-300"
                />
                <label className="flex items-center gap-1 text-rose-300">
                  <input
                    type="checkbox"
                    checked={useMoneySl}
                    onChange={(e) => setUseMoneySl(e.target.checked)}
                  />
                  SL ($)
                </label>
                <input
                  type="number"
                  value={moneySlAmt}
                  onChange={(e) => setMoneySlAmt(Number(e.target.value))}
                  className="rounded border border-slate-700 bg-slate-900 px-2 py-0.5 text-rose-300"
                />
              </div>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => void previewMoneyTargets("BUY")}
                  className="flex-1 rounded border border-slate-700 bg-slate-800 py-1 text-[11px] text-slate-200"
                >
                  Calc BUY
                </button>
                <button
                  type="button"
                  onClick={() => void previewMoneyTargets("SELL")}
                  className="flex-1 rounded border border-slate-700 bg-slate-800 py-1 text-[11px] text-slate-200"
                >
                  Calc SELL
                </button>
              </div>
              {previewMsg && <p className="text-[10px] text-cyan-200">{previewMsg}</p>}
            </div>

            <div className="grid grid-cols-2 gap-2 pt-1">
              <button
                type="button"
                disabled={orderType === "MARKET" && liveTick?.ask == null}
                onClick={() => void submitOrder("BUY")}
                className="rounded bg-emerald-600 py-2 font-semibold text-white hover:bg-emerald-500 disabled:cursor-not-allowed disabled:opacity-50"
              >
                BUY {symbol}
                {orderType === "MARKET" && liveTick?.ask != null ? ` @ ${liveTick.ask}` : ""}
              </button>
              <button
                type="button"
                disabled={orderType === "MARKET" && liveTick?.bid == null}
                onClick={() => void submitOrder("SELL")}
                className="rounded bg-rose-600 py-2 font-semibold text-white hover:bg-rose-500 disabled:cursor-not-allowed disabled:opacity-50"
              >
                SELL {symbol}
                {orderType === "MARKET" && liveTick?.bid != null ? ` @ ${liveTick.bid}` : ""}
              </button>
            </div>
            {orderType === "MARKET" && (liveTick?.bid == null || liveTick?.ask == null) && (
              <p className="text-[10px] text-amber-300">
                Live quote unavailable/stale for {symbol}; market order submission disabled.
              </p>
            )}
            <p className="text-[10px] text-slate-500">
              Lot size &amp; approval enforced by M18 Risk Engine. Live execution stays locked until
              explicitly enabled.
            </p>
          </div>
        </div>

        {/* Bulk Trade Console & Auto Trader */}
        <div className="grid gap-4 lg:grid-cols-12">
          <div className="space-y-3 rounded border border-slate-800 bg-[#0b101b] p-3 font-mono text-xs lg:col-span-8">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-2">
              <span className="font-semibold text-slate-200">
                High-Speed Bulk Trade Console (Separate Orders × Lot Size)
              </span>
              {bulkBatch && String(bulkBatch.state) === "RUNNING" && (
                <button
                  type="button"
                  onClick={async () => {
                    const r = await fetch(
                      `${baseUrl}/api/v1/execution/bulk/${String(bulkBatch.batch_id)}/stop`,
                      { method: "POST" }
                    );
                    if (r.ok) setBulkBatch(await r.json());
                  }}
                  className="rounded border border-rose-500 bg-rose-600/30 px-2.5 py-0.5 font-semibold text-rose-200"
                >
                  EMERGENCY STOP BATCH
                </button>
              )}
            </div>

            <div className="flex flex-wrap gap-2">
              <input
                type="text"
                value={bulkCmd}
                onChange={(e) => setBulkCmd(e.target.value)}
                placeholder="e.g. 50 BUY EURUSD 0.01 LOT or CLOSE ALL BUY"
                className="min-w-[240px] flex-1 rounded border border-slate-700 bg-slate-900 px-2.5 py-1 text-slate-100"
              />
              <button
                type="button"
                onClick={async () => {
                  const r = await fetch(`${baseUrl}/api/v1/execution/bulk/parse`, {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ command: bulkCmd }),
                  });
                  if (!r.ok) return;
                  const p = await r.json();
                  if (p.action === "CLOSE") {
                    if (p.ambiguous) {
                      setTradeMsg(`Bulk Parse: ${p.confirmation_prompt}`);
                      return;
                    }
                    if (!window.confirm(p.confirmation_prompt)) return;
                    const cr = await fetch(`${baseUrl}/api/v1/execution/positions/bulk-close`, {
                      method: "POST",
                      headers: { "Content-Type": "application/json" },
                      body: JSON.stringify({
                        mode: p.symbol ? "SYMBOL" : p.direction || "ALL",
                        symbol: p.symbol,
                        count: p.order_count,
                        close_pct: p.close_pct,
                        confirm: true,
                      }),
                    });
                    setTradeMsg(cr.ok ? JSON.stringify(await cr.json()) : await cr.text());
                    await loadWorkspaceData();
                    return;
                  }
                  if (p.symbol) setSymbol(p.symbol);
                  if (p.direction === "BUY" || p.direction === "SELL") setBulkDir(p.direction);
                  if (p.order_count) setBulkCount(p.order_count);
                  if (p.lot_size) setBulkLot(p.lot_size);
                  if (p.sl) setSlPrice(String(p.sl));
                  if (p.tp) setTpPrice(String(p.tp));
                  setTradeMsg(p.confirmation_prompt);
                }}
                className="rounded border border-slate-700 bg-slate-800 px-3 py-1 text-slate-200"
              >
                Parse Command
              </button>
            </div>

            <div className="grid gap-2 sm:grid-cols-5">
              <label className="space-y-1 text-slate-400">
                <span>Orders (Qty)</span>
                <input
                  type="number"
                  min="1"
                  max="500"
                  value={bulkCount}
                  onChange={(e) => setBulkCount(Number(e.target.value))}
                  className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
                />
              </label>
              <label className="space-y-1 text-slate-400">
                <span>Lot / Order</span>
                <input
                  type="number"
                  step="0.01"
                  min="0.01"
                  value={bulkLot}
                  onChange={(e) => setBulkLot(Number(e.target.value))}
                  className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
                />
              </label>
              <label className="space-y-1 text-slate-400">
                <span>Direction</span>
                <select
                  value={bulkDir}
                  onChange={(e) => setBulkDir(e.target.value as "BUY" | "SELL")}
                  className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
                >
                  <option value="BUY">BUY</option>
                  <option value="SELL">SELL</option>
                </select>
              </label>
              <div className="flex items-end">
                <button
                  type="button"
                  onClick={async () => {
                    const r = await fetch(`${baseUrl}/api/v1/execution/bulk/preview`, {
                      method: "POST",
                      headers: { "Content-Type": "application/json" },
                      body: JSON.stringify({
                        symbol,
                        direction: bulkDir,
                        order_count: bulkCount,
                        lot_size: bulkLot,
                        sl: slPrice ? Number(slPrice) : null,
                        tp: tpPrice ? Number(tpPrice) : null,
                      }),
                    });
                    if (r.ok) setBulkPreview(await r.json());
                  }}
                  className="w-full rounded border border-cyan-500/40 bg-cyan-500/15 py-1 text-cyan-200"
                >
                  Preview Batch
                </button>
              </div>
              <div className="flex items-end">
                <button
                  type="button"
                  onClick={async () => {
                    if (
                      !window.confirm(
                        `Execute ${bulkCount} separate ${bulkDir} ${symbol} orders @ ${bulkLot} lots each (Total ${(bulkCount * bulkLot).toFixed(2)} lots)?`
                      )
                    )
                      return;
                    const r = await fetch(`${baseUrl}/api/v1/execution/bulk/execute`, {
                      method: "POST",
                      headers: { "Content-Type": "application/json" },
                      body: JSON.stringify({
                        symbol,
                        direction: bulkDir,
                        order_count: bulkCount,
                        lot_size: bulkLot,
                        sl: slPrice ? Number(slPrice) : null,
                        tp: tpPrice ? Number(tpPrice) : null,
                        confirm: true,
                      }),
                    });
                    if (!r.ok) {
                      setTradeMsg(`Bulk rejected: ${await r.text()}`);
                      return;
                    }
                    const b = await r.json();
                    setBulkBatch(b);
                    setTimeout(async () => {
                      const sr = await fetch(
                        `${baseUrl}/api/v1/execution/bulk/${String(b.batch_id)}`
                      );
                      if (sr.ok) setBulkBatch(await sr.json());
                      await loadWorkspaceData();
                    }, 1500);
                  }}
                  className="w-full rounded bg-emerald-600 py-1 font-semibold text-white hover:bg-emerald-500"
                >
                  Execute Batch
                </button>
              </div>
            </div>

            {bulkPreview && (
              <div className="rounded border border-slate-800 bg-[#090d16] p-2.5 text-[11px]">
                <div className="flex flex-wrap gap-4">
                  <span>
                    Total Vol: <strong>{String(bulkPreview.total_volume)}</strong>
                  </span>
                  <span>
                    Est Margin: <strong>{String(bulkPreview.estimated_margin ?? "--")}</strong>
                  </span>
                  <span>
                    Free Margin: <strong>{String(bulkPreview.free_margin ?? "--")}</strong>
                  </span>
                  <span>
                    Spread: <strong>{String(bulkPreview.current_spread_points ?? "--")}</strong>
                  </span>
                  <span>
                    M18:{" "}
                    <strong
                      className={
                        bulkPreview.risk_approved ? "text-emerald-300" : "text-rose-300"
                      }
                    >
                      {bulkPreview.risk_approved
                        ? "APPROVED"
                        : `BLOCKED (Safe max: ${String(bulkPreview.safe_max_orders)})`}
                    </strong>
                  </span>
                </div>
                {Array.isArray(bulkPreview.blocking_reasons) &&
                  bulkPreview.blocking_reasons.length > 0 && (
                    <p className="mt-1 text-rose-300">
                      {(bulkPreview.blocking_reasons as string[]).join(" | ")}
                    </p>
                  )}
                {Array.isArray(bulkPreview.warnings) && bulkPreview.warnings.length > 0 && (
                  <p className="mt-1 text-amber-300">
                    {(bulkPreview.warnings as string[]).join(" | ")}
                  </p>
                )}
              </div>
            )}

            {bulkBatch && (
              <div className="space-y-2 rounded border border-slate-800 bg-[#090d16] p-2.5 text-[11px]">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    Batch <strong>{String(bulkBatch.batch_id)}</strong> [{String(bulkBatch.state)}] —{" "}
                    Requested: {String(bulkBatch.requested)} | Submitted:{" "}
                    {String(bulkBatch.submitted)} | Confirmed:{" "}
                    <span className="text-emerald-300">{String(bulkBatch.confirmed)}</span> | Rejected:{" "}
                    <span className="text-rose-300">{String(bulkBatch.rejected)}</span> | Failed:{" "}
                    {String(bulkBatch.failed ?? bulkBatch.rejected)} | Pending:{" "}
                    {String(bulkBatch.pending)} | Remaining: {String(bulkBatch.remaining ?? 0)} | Exec Vol:{" "}
                    <strong>{String(bulkBatch.total_executed_volume ?? 0)}</strong>
                  </div>
                  {String(bulkBatch.state) === "RUNNING" && (
                    <button
                      type="button"
                      onClick={async () => {
                        const r = await fetch(
                          `${baseUrl}/api/v1/execution/bulk/${String(bulkBatch.batch_id)}/stop`,
                          { method: "POST" }
                        );
                        if (r.ok) setBulkBatch(await r.json());
                      }}
                      className="rounded border border-rose-500/40 bg-rose-500/20 px-2 py-0.5 text-rose-200"
                    >
                      Cancel Remaining
                    </button>
                  )}
                </div>
                {Array.isArray(bulkBatch.results) && bulkBatch.results.length > 0 && (
                  <div className="max-h-28 overflow-auto border-t border-slate-800 pt-1 text-[10px] text-slate-400">
                    {(bulkBatch.results as Array<Record<string, unknown>>).slice(0, 20).map((it) => (
                      <div key={String(it.index)}>
                        #{String(it.index)} [{String(it.status)}]{" "}
                        {it.fill_price ? `@ ${String(it.fill_price)}` : ""}{" "}
                        {it.retcode ? `(retcode=${String(it.retcode)})` : ""} — {String(it.comment ?? "")}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Auto Trader Panel */}
          <div className="space-y-2 rounded border border-slate-800 bg-[#0b101b] p-3 font-mono text-xs lg:col-span-4">
            <div className="border-b border-slate-800 pb-2 font-semibold text-slate-200">
              Auto Find &amp; Auto Trader (DEMO Only)
            </div>
            <select
              value={autoMode}
              onChange={async (e) => {
                const next = e.target.value as "MANUAL" | "SIGNAL_APPROVAL" | "AUTONOMOUS_DEMO";
                const confirmAuto =
                  next === "AUTONOMOUS_DEMO"
                    ? window.confirm("Enable AUTONOMOUS_DEMO mode (M18-guarded MT5 Demo orders)?")
                    : false;
                if (next === "AUTONOMOUS_DEMO" && !confirmAuto) return;
                const r = await fetch(`${baseUrl}/api/v1/auto-trader/mode`, {
                  method: "PUT",
                  headers: { "Content-Type": "application/json" },
                  body: JSON.stringify({
                    mode: next,
                    timeframe,
                    confirm_autonomous_demo: confirmAuto,
                  }),
                });
                if (r.ok) {
                  setAutoMode(next);
                  setAutoStatusMsg(`Mode set to ${next}`);
                }
              }}
              className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1.5 text-slate-100"
            >
              <option value="MANUAL">MANUAL</option>
              <option value="SIGNAL_APPROVAL">SIGNAL_APPROVAL</option>
              <option value="AUTONOMOUS_DEMO">AUTONOMOUS_DEMO</option>
            </select>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={async () => {
                  setAutoStatusMsg("Scanning universe & evaluating strategies...");
                  const r = await fetch(`${baseUrl}/api/v1/auto-trader/run-cycle`, {
                    method: "POST",
                  });
                  if (r.ok) {
                    const d = await r.json();
                    setAutoStatusMsg(
                      d.status === "NO_TRADE"
                        ? String(d.reason ?? "NO TRADE: No eligible opportunity")
                        : `Evaluated ${d.evaluated_symbols ?? 0} symbols | Candidates: ${d.candidates_found ?? 0} | Executed: ${d.executed_count ?? 0}`
                    );
                  }
                }}
                className="flex-1 rounded border border-cyan-500/40 bg-cyan-500/15 py-1.5 text-cyan-200"
              >
                Auto Find Cycle
              </button>
              <button
                type="button"
                onClick={async () => {
                  setAutoStatusMsg("Running SCAN ALL MARKETS...");
                  const r = await fetch(
                    `${baseUrl}/api/v1/scanner/scan-all-signals?timeframe=${timeframe}&max_symbols=120`,
                    { method: "POST" }
                  );
                  if (r.ok) {
                    const d = await r.json();
                    setAutoStatusMsg(
                      `Scanned ${d.scanned_count} | Signals: ${d.signals_count} (BUY:${d.buy_count} SELL:${d.sell_count} WAIT:${d.wait_count})`
                    );
                  }
                }}
                className="flex-1 rounded border border-slate-700 bg-slate-800 py-1.5 text-slate-200"
              >
                Scan All Markets
              </button>
            </div>
            {autoStatusMsg && <p className="text-[11px] text-cyan-200">{autoStatusMsg}</p>}
          </div>
        </div>

        {/* Bottom Positions, Pending & Orders Panel */}
        <div className="rounded border border-slate-800 bg-[#0b101b] p-3 font-mono text-xs">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-2">
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => setBottomTab("positions")}
                className={`rounded px-3 py-1 ${
                  bottomTab === "positions" ? "bg-cyan-500/20 text-cyan-300" : "text-slate-400"
                }`}
              >
                Open Positions ({positions.length})
              </button>
              <button
                type="button"
                onClick={() => setBottomTab("pending")}
                className={`rounded px-3 py-1 ${
                  bottomTab === "pending" ? "bg-cyan-500/20 text-cyan-300" : "text-slate-400"
                }`}
              >
                Pending Orders ({pendingOrders.length})
              </button>
              <button
                type="button"
                onClick={() => setBottomTab("orders")}
                className={`rounded px-3 py-1 ${
                  bottomTab === "orders" ? "bg-cyan-500/20 text-cyan-300" : "text-slate-400"
                }`}
              >
                Order History ({orders.length})
              </button>
            </div>
            {bottomTab === "positions" && positions.length > 0 && (
              <div className="flex flex-wrap gap-1.5 text-[11px]">
                {(["ALL", "BUY", "SELL", "SYMBOL"] as const).map((mode) => (
                  <button
                    key={mode}
                    type="button"
                    onClick={async () => {
                      if (!window.confirm(`Confirm bulk close (${mode}${mode === "SYMBOL" ? ` ${symbol}` : ""})?`)) return;
                      const r = await fetch(`${baseUrl}/api/v1/execution/positions/bulk-close`, {
                        method: "POST",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({ mode, symbol, confirm: true }),
                      });
                      setTradeMsg(r.ok ? `Bulk close ${mode}: ${JSON.stringify(await r.json())}` : await r.text());
                      await loadWorkspaceData();
                    }}
                    className="rounded border border-rose-500/40 bg-rose-500/10 px-2 py-0.5 text-rose-300 hover:bg-rose-500/20"
                  >
                    Close {mode === "SYMBOL" ? symbol : mode}
                  </button>
                ))}
                {selectedTickets.length > 0 && (
                  <button
                    type="button"
                    onClick={async () => {
                      if (!window.confirm(`Close ${selectedTickets.length} selected positions?`)) return;
                      const r = await fetch(`${baseUrl}/api/v1/execution/positions/bulk-close`, {
                        method: "POST",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({
                          mode: "SELECTED",
                          position_tickets: selectedTickets,
                          confirm: true,
                        }),
                      });
                      setTradeMsg(r.ok ? `Bulk close SELECTED: ${JSON.stringify(await r.json())}` : await r.text());
                      setSelectedTickets([]);
                      await loadWorkspaceData();
                    }}
                    className="rounded border border-amber-500/40 bg-amber-500/15 px-2 py-0.5 text-amber-200"
                  >
                    Close Selected ({selectedTickets.length})
                  </button>
                )}
              </div>
            )}
          </div>

          {bottomTab === "positions" ? (
            positions.length === 0 ? (
              <p className="text-slate-500">No open MT5 positions.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left">
                  <thead>
                    <tr className="border-b border-slate-800 text-slate-400">
                      <th className="py-1 pr-2">Sel</th>
                      <th className="py-1">Ticket</th>
                      <th>Symbol</th>
                      <th>Dir</th>
                      <th>Vol</th>
                      <th>Entry</th>
                      <th>Current</th>
                      <th>SL / TP</th>
                      <th>Swap/Comm</th>
                      <th>Net PnL</th>
                      <th>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {positions.map((p) => (
                      <tr key={p.position_ticket} className="border-b border-slate-800/50">
                        <td className="py-1 pr-2">
                          <input
                            type="checkbox"
                            checked={selectedTickets.includes(p.position_ticket)}
                            onChange={(e) => {
                              setSelectedTickets((prev) =>
                                e.target.checked
                                  ? [...prev, p.position_ticket]
                                  : prev.filter((id) => id !== p.position_ticket)
                              );
                            }}
                          />
                        </td>
                        <td className="py-1">{p.position_ticket}</td>
                        <td>{p.symbol}</td>
                        <td><TradeDirectionBadge direction={p.direction} /></td>
                        <td>{p.volume}</td>
                        <td>{p.entry_price}</td>
                        <td>{p.current_price}</td>
                        <td>
                          <SemanticValue kind="loss">{p.sl ?? "--"}</SemanticValue> /{" "}
                          <SemanticValue kind="profit">{p.tp ?? "--"}</SemanticValue>
                        </td>
                        <td className="text-slate-400">
                          {(p.swap ?? 0).toFixed(2)} / {(p.commission ?? 0).toFixed(2)}
                        </td>
                        <td>
                          <PnLValue value={p.estimated_net_pnl ?? p.floating_pnl} currency="" />
                        </td>
                        <td className="flex flex-wrap gap-1 py-1">
                          <button
                            type="button"
                            onClick={async () => {
                              const val = window.prompt(`New SL for #${p.position_ticket}:`, String(p.sl ?? ""));
                              if (!val) return;
                              const r = await fetch(`${baseUrl}/api/v1/execution/positions/${p.position_ticket}/modify-sl`, {
                                method: "POST",
                                headers: { "Content-Type": "application/json" },
                                body: JSON.stringify({ sl: Number(val), confirm: true }),
                              });
                              setTradeMsg(r.ok ? `Modified SL #${p.position_ticket}` : await r.text());
                              await loadWorkspaceData();
                            }}
                            className="rounded bg-slate-800 px-1.5 py-0.5 text-[11px] text-slate-200"
                          >
                            Mod SL
                          </button>
                          <button
                            type="button"
                            onClick={async () => {
                              const val = window.prompt(`New TP for #${p.position_ticket}:`, String(p.tp ?? ""));
                              if (!val) return;
                              const r = await fetch(`${baseUrl}/api/v1/execution/positions/${p.position_ticket}/modify-tp`, {
                                method: "POST",
                                headers: { "Content-Type": "application/json" },
                                body: JSON.stringify({ tp: Number(val), confirm: true }),
                              });
                              setTradeMsg(r.ok ? `Modified TP #${p.position_ticket}` : await r.text());
                              await loadWorkspaceData();
                            }}
                            className="rounded bg-slate-800 px-1.5 py-0.5 text-[11px] text-slate-200"
                          >
                            Mod TP
                          </button>
                          <button
                            type="button"
                            onClick={async () => {
                              if (!window.confirm(`Partial close 50% of #${p.position_ticket}?`)) return;
                              const r = await fetch(`${baseUrl}/api/v1/execution/positions/${p.position_ticket}/partial-close`, {
                                method: "POST",
                                headers: { "Content-Type": "application/json" },
                                body: JSON.stringify({ fraction: 0.5, confirm: true }),
                              });
                              setTradeMsg(r.ok ? `Partial closed #${p.position_ticket}` : await r.text());
                              await loadWorkspaceData();
                            }}
                            className="rounded bg-slate-700 px-1.5 py-0.5 text-[11px] text-slate-200"
                          >
                            50%
                          </button>
                          <button
                            type="button"
                            onClick={async () => {
                              if (!window.confirm(`Close position #${p.position_ticket}?`)) return;
                              const r = await fetch(`${baseUrl}/api/v1/execution/positions/${p.position_ticket}/close`, {
                                method: "POST",
                                headers: { "Content-Type": "application/json" },
                                body: JSON.stringify({ confirm: true }),
                              });
                              setTradeMsg(r.ok ? `Closed #${p.position_ticket}` : await r.text());
                              await loadWorkspaceData();
                            }}
                            className="rounded bg-rose-700 px-1.5 py-0.5 text-[11px] text-white"
                          >
                            Close
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )
          ) : bottomTab === "pending" ? (
            pendingOrders.length === 0 ? (
              <p className="text-slate-500">No pending MT5 orders.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left">
                  <thead>
                    <tr className="border-b border-slate-800 text-slate-400">
                      <th className="py-1">Ticket</th>
                      <th>Symbol</th>
                      <th>Vol</th>
                      <th>Entry</th>
                      <th>SL / TP</th>
                      <th>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {pendingOrders.map((po) => (
                      <tr key={po.ticket} className="border-b border-slate-800/50">
                        <td className="py-1">{po.ticket}</td>
                        <td>{po.symbol}</td>
                        <td>{po.volume_current}</td>
                        <td>{po.price_open}</td>
                        <td>
                          {po.sl || "--"} / {po.tp || "--"}
                        </td>
                        <td className="flex gap-1 py-1">
                          <button
                            type="button"
                            onClick={async () => {
                              const px = window.prompt(`New entry price for #${po.ticket}:`, String(po.price_open));
                              if (!px) return;
                              const r = await fetch(`${baseUrl}/api/v1/execution/pending/${po.ticket}/modify`, {
                                method: "POST",
                                headers: { "Content-Type": "application/json" },
                                body: JSON.stringify({ price: Number(px), confirm: true }),
                              });
                              setTradeMsg(r.ok ? `Modified pending #${po.ticket}` : await r.text());
                              await loadWorkspaceData();
                            }}
                            className="rounded bg-slate-800 px-2 py-0.5 text-[11px] text-slate-200"
                          >
                            Modify
                          </button>
                          <button
                            type="button"
                            onClick={async () => {
                              if (!window.confirm(`Cancel pending order #${po.ticket}?`)) return;
                              const r = await fetch(`${baseUrl}/api/v1/execution/cancel-pending`, {
                                method: "POST",
                                headers: { "Content-Type": "application/json" },
                                body: JSON.stringify({ ticket: po.ticket }),
                              });
                              setTradeMsg(r.ok ? `Cancelled pending #${po.ticket}` : await r.text());
                              await loadWorkspaceData();
                            }}
                            className="rounded bg-rose-700 px-2 py-0.5 text-[11px] text-white"
                          >
                            Cancel
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )
          ) : orders.length === 0 ? (
            <p className="text-slate-500">No MT5 execution orders recorded.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left">
                <thead>
                  <tr className="border-b border-slate-800 text-slate-400">
                    <th className="py-1">Order ID</th>
                    <th>Ticket</th>
                    <th>Symbol</th>
                    <th>Type</th>
                    <th>Vol</th>
                    <th>Fill</th>
                    <th>Status</th>
                    <th>Comment</th>
                  </tr>
                </thead>
                <tbody>
                  {orders.map((o) => (
                    <tr key={o.internal_order_id} className="border-b border-slate-800/50">
                      <td className="py-1">{o.internal_order_id}</td>
                      <td>{o.broker_order_ticket ?? "--"}</td>
                      <td>{o.symbol}</td>
                      <td>
                        {o.order_type} {o.direction}
                      </td>
                      <td>{o.requested_volume}</td>
                      <td>{o.actual_fill_price ?? "--"}</td>
                      <td>{o.status}</td>
                      <td className="text-slate-400">{o.broker_comment}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </TerminalShell>
  );
}
