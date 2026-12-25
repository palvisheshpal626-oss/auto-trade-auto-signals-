"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  BarSeries,
  CandlestickSeries,
  CrosshairMode,
  HistogramSeries,
  LineSeries,
  LineStyle,
  createChart,
  type IChartApi,
  type IPriceLine,
  type ISeriesApi,
  type UTCTimestamp,
} from "lightweight-charts";
import { ArrowRightToLine, Maximize2, RotateCcw, SlidersHorizontal } from "lucide-react";

export const MT5_TIMEFRAMES = [
  "M1",
  "M2",
  "M3",
  "M4",
  "M5",
  "M6",
  "M10",
  "M12",
  "M15",
  "M20",
  "M30",
  "H1",
  "H2",
  "H3",
  "H4",
  "H6",
  "H8",
  "H12",
  "D1",
  "W1",
  "MN1",
] as const;

export type MT5Timeframe = (typeof MT5_TIMEFRAMES)[number];

export const MT5_CHART_TYPES = [
  "CANDLESTICK",
  "OHLC_BAR",
  "LINE",
  "HEIKIN_ASHI",
] as const;

export type MT5ChartType = (typeof MT5_CHART_TYPES)[number];

const TIMEFRAME_SECONDS: Record<string, number> = {
  M1: 60,
  M2: 120,
  M3: 180,
  M4: 240,
  M5: 300,
  M6: 360,
  M10: 600,
  M12: 720,
  M15: 900,
  M20: 1200,
  M30: 1800,
  H1: 3600,
  H2: 7200,
  H3: 10800,
  H4: 14400,
  H6: 21600,
  H8: 28800,
  H12: 43200,
  D1: 86400,
  W1: 604800,
  MN1: 2592000,
};

export interface ChartCandleBar {
  timestamp_utc: string;
  open: number;
  high: number;
  low: number;
  close: number;
  tick_volume?: number;
  real_volume?: number;
}

export interface ChartLiveTick {
  symbol?: string;
  bid: number;
  ask: number;
  spread?: number;
  ts?: string;
  provider?: string;
  transport?: string;
}

export type ChartUIState =
  | "LOADING_HISTORICAL_DATA"
  | "HISTORICAL_DATA_READY"
  | "LIVE_UPDATING"
  | "MARKET_CLOSED"
  | "STALE_DATA"
  | "PROVIDER_DISCONNECTED"
  | "NO_HISTORICAL_DATA"
  | "SYMBOL_UNSUPPORTED"
  | "API_ERROR";

export interface ChartPositionLine {
  position_ticket: number;
  symbol: string;
  direction: string;
  volume: number;
  entry_price: number;
  sl?: number | null;
  tp?: number | null;
}

export interface ChartPendingOrderLine {
  ticket: number;
  symbol: string;
  volume_current: number;
  price_open: number;
  sl?: number;
  tp?: number;
}

export interface IndicatorConfig {
  sma: { enabled: boolean; period: number };
  ema: { enabled: boolean; period: number };
  bb: { enabled: boolean; period: number; stdDev: number };
  vwap: { enabled: boolean };
  volume: { enabled: boolean };
  rsi: { enabled: boolean; period: number };
  macd: { enabled: boolean; fast: number; slow: number; signal: number };
  atr: { enabled: boolean; period: number };
  stoch: { enabled: boolean; kPeriod: number; dPeriod: number };
}

const DEFAULT_INDICATORS: IndicatorConfig = {
  sma: { enabled: true, period: 20 },
  ema: { enabled: false, period: 50 },
  bb: { enabled: false, period: 20, stdDev: 2 },
  vwap: { enabled: false },
  volume: { enabled: true },
  rsi: { enabled: true, period: 14 },
  macd: { enabled: false, fast: 12, slow: 26, signal: 9 },
  atr: { enabled: false, period: 14 },
  stoch: { enabled: false, kPeriod: 14, dPeriod: 3 },
};

export interface ChartSignalOverlay {
  direction: string;
  entry?: number | null;
  sl?: number | null;
  tp1?: number | null;
  tp2?: number | null;
  tp3?: number | null;
  invalidation?: number | null;
  strategy?: string | null;
  rr?: number | null;
  score?: number | null;
}

export interface ChartPriceOverlayLine {
  price: number;
  color: string;
  title: string;
  style?: "solid" | "dashed" | "dotted";
}

interface MT5TerminalChartProps {
  symbol: string;
  timeframe: string;
  chartType: MT5ChartType;
  candles: ChartCandleBar[];
  liveTick: ChartLiveTick | null;
  wsStatus: string;
  positions: ChartPositionLine[];
  pendingOrders: ChartPendingOrderLine[];
  hLines: number[];
  draftSl?: number | null;
  draftTp?: number | null;
  signalOverlay?: ChartSignalOverlay | null;
  extraPriceLines?: ChartPriceOverlayLine[];
  chartError?: string | null;
  provider?: string;
  providerLabel?: string;
  market?: string;
  volumeType?: string;
  chartState?: ChartUIState;
  lastCandleTs?: string | null;
  freshnessSeconds?: number | null;
  liveTransport?: string;
  loadingMore?: boolean;
  hasMoreHistory?: boolean;
  onLoadMoreHistory?: () => void;
  onTimeframeChange: (tf: string) => void;
  onChartTypeChange: (ct: MT5ChartType) => void;
  onAddHLine: (price: number) => void;
  onClearHLines: () => void;
}

interface NormalizedBar {
  time: UTCTimestamp;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

function normalizeBars(candles: ChartCandleBar[]): NormalizedBar[] {
  const byTime = new Map<number, NormalizedBar>();
  for (const c of candles) {
    const ms = new Date(c.timestamp_utc).getTime();
    if (!Number.isFinite(ms)) continue;
    const t = Math.floor(ms / 1000);
    byTime.set(t, {
      time: t as UTCTimestamp,
      open: c.open,
      high: c.high,
      low: c.low,
      close: c.close,
      volume: Number(c.real_volume != null && c.real_volume > 0 ? c.real_volume : (c.tick_volume ?? 0)),
    });
  }
  return Array.from(byTime.values()).sort((a, b) => Number(a.time) - Number(b.time));
}

function toHeikinAshi(bars: NormalizedBar[]): NormalizedBar[] {
  const out: NormalizedBar[] = [];
  for (let i = 0; i < bars.length; i++) {
    const b = bars[i];
    const haClose = (b.open + b.high + b.low + b.close) / 4;
    const haOpen = i === 0 ? (b.open + b.close) / 2 : (out[i - 1].open + out[i - 1].close) / 2;
    const haHigh = Math.max(b.high, haOpen, haClose);
    const haLow = Math.min(b.low, haOpen, haClose);
    out.push({
      time: b.time,
      open: haOpen,
      high: haHigh,
      low: haLow,
      close: haClose,
      volume: b.volume,
    });
  }
  return out;
}

function calcSma(bars: NormalizedBar[], period: number) {
  if (period < 2 || bars.length < period) return [];
  const res: { time: UTCTimestamp; value: number }[] = [];
  let sum = 0;
  for (let i = 0; i < bars.length; i++) {
    sum += bars[i].close;
    if (i >= period) sum -= bars[i - period].close;
    if (i >= period - 1) {
      res.push({ time: bars[i].time, value: sum / period });
    }
  }
  return res;
}

function calcEmaValues(values: number[], period: number): (number | null)[] {
  const out: (number | null)[] = new Array(values.length).fill(null);
  if (period < 1 || values.length < period) return out;
  let sum = 0;
  for (let i = 0; i < period; i++) sum += values[i];
  let ema = sum / period;
  out[period - 1] = ema;
  const k = 2 / (period + 1);
  for (let i = period; i < values.length; i++) {
    ema = values[i] * k + ema * (1 - k);
    out[i] = ema;
  }
  return out;
}

function calcEma(bars: NormalizedBar[], period: number) {
  const vals = calcEmaValues(
    bars.map((b) => b.close),
    period
  );
  const res: { time: UTCTimestamp; value: number }[] = [];
  for (let i = 0; i < bars.length; i++) {
    const v = vals[i];
    if (v != null) res.push({ time: bars[i].time, value: v });
  }
  return res;
}

function calcBollinger(bars: NormalizedBar[], period: number, stdDev: number) {
  if (period < 2 || bars.length < period) return { upper: [], mid: [], lower: [] };
  const upper: { time: UTCTimestamp; value: number }[] = [];
  const mid: { time: UTCTimestamp; value: number }[] = [];
  const lower: { time: UTCTimestamp; value: number }[] = [];
  for (let i = period - 1; i < bars.length; i++) {
    let sum = 0;
    for (let j = i - period + 1; j <= i; j++) sum += bars[j].close;
    const mean = sum / period;
    let sq = 0;
    for (let j = i - period + 1; j <= i; j++) {
      const d = bars[j].close - mean;
      sq += d * d;
    }
    const sd = Math.sqrt(sq / period);
    const t = bars[i].time;
    mid.push({ time: t, value: mean });
    upper.push({ time: t, value: mean + stdDev * sd });
    lower.push({ time: t, value: mean - stdDev * sd });
  }
  return { upper, mid, lower };
}

function calcVwap(bars: NormalizedBar[]) {
  const res: { time: UTCTimestamp; value: number }[] = [];
  let cumPv = 0;
  let cumVol = 0;
  for (const b of bars) {
    const vol = b.volume > 0 ? b.volume : 1;
    const typical = (b.high + b.low + b.close) / 3;
    cumPv += typical * vol;
    cumVol += vol;
    if (cumVol > 0) {
      res.push({ time: b.time, value: cumPv / cumVol });
    }
  }
  return res;
}

function calcRsiSeries(bars: NormalizedBar[], period: number) {
  const out: { time: UTCTimestamp; value: number }[] = [];
  if (bars.length <= period) return out;
  let gains = 0;
  let losses = 0;
  for (let i = 1; i <= period; i++) {
    const diff = bars[i].close - bars[i - 1].close;
    if (diff >= 0) gains += diff;
    else losses -= diff;
  }
  let avgGain = gains / period;
  let avgLoss = losses / period;
  out.push({
    time: bars[period].time,
    value: avgLoss === 0 ? 100 : 100 - 100 / (1 + avgGain / avgLoss),
  });
  for (let i = period + 1; i < bars.length; i++) {
    const diff = bars[i].close - bars[i - 1].close;
    avgGain = (avgGain * (period - 1) + (diff > 0 ? diff : 0)) / period;
    avgLoss = (avgLoss * (period - 1) + (diff < 0 ? -diff : 0)) / period;
    out.push({
      time: bars[i].time,
      value: avgLoss === 0 ? 100 : 100 - 100 / (1 + avgGain / avgLoss),
    });
  }
  return out;
}

function calcMacdSeries(bars: NormalizedBar[], fast: number, slow: number, signal: number) {
  if (bars.length < slow + signal) return { macd: [], signalLine: [], hist: [] };
  const closes = bars.map((b) => b.close);
  const emaFast = calcEmaValues(closes, fast);
  const emaSlow = calcEmaValues(closes, slow);
  const macdRaw: (number | null)[] = closes.map((_, i) =>
    emaFast[i] != null && emaSlow[i] != null ? (emaFast[i] as number) - (emaSlow[i] as number) : null
  );
  const validStart = macdRaw.findIndex((v) => v != null);
  if (validStart < 0) return { macd: [], signalLine: [], hist: [] };
  const macdClean = macdRaw.slice(validStart).map((v) => v as number);
  const sigClean = calcEmaValues(macdClean, signal);
  const macd: { time: UTCTimestamp; value: number }[] = [];
  const signalLine: { time: UTCTimestamp; value: number }[] = [];
  const hist: { time: UTCTimestamp; value: number; color: string }[] = [];
  for (let i = 0; i < macdClean.length; i++) {
    const t = bars[validStart + i].time;
    macd.push({ time: t, value: macdClean[i] });
    if (sigClean[i] != null) {
      const sv = sigClean[i] as number;
      const hv = macdClean[i] - sv;
      signalLine.push({ time: t, value: sv });
      hist.push({ time: t, value: hv, color: hv >= 0 ? "rgba(16,185,129,0.6)" : "rgba(239,68,68,0.6)" });
    }
  }
  return { macd, signalLine, hist };
}

function calcAtrSeries(bars: NormalizedBar[], period: number) {
  const out: { time: UTCTimestamp; value: number }[] = [];
  if (bars.length <= period) return out;
  const trs: number[] = [0];
  for (let i = 1; i < bars.length; i++) {
    const tr = Math.max(
      bars[i].high - bars[i].low,
      Math.abs(bars[i].high - bars[i - 1].close),
      Math.abs(bars[i].low - bars[i - 1].close)
    );
    trs.push(tr);
  }
  let atr = trs.slice(1, period + 1).reduce((a, b) => a + b, 0) / period;
  out.push({ time: bars[period].time, value: atr });
  for (let i = period + 1; i < bars.length; i++) {
    atr = (atr * (period - 1) + trs[i]) / period;
    out.push({ time: bars[i].time, value: atr });
  }
  return out;
}

function calcLatestRsi(bars: NormalizedBar[], period: number): number | null {
  if (bars.length <= period) return null;
  let gains = 0;
  let losses = 0;
  for (let i = 1; i <= period; i++) {
    const diff = bars[i].close - bars[i - 1].close;
    if (diff >= 0) gains += diff;
    else losses -= diff;
  }
  let avgGain = gains / period;
  let avgLoss = losses / period;
  for (let i = period + 1; i < bars.length; i++) {
    const diff = bars[i].close - bars[i - 1].close;
    avgGain = (avgGain * (period - 1) + (diff > 0 ? diff : 0)) / period;
    avgLoss = (avgLoss * (period - 1) + (diff < 0 ? -diff : 0)) / period;
  }
  if (avgLoss === 0) return 100;
  const rs = avgGain / avgLoss;
  return 100 - 100 / (1 + rs);
}

function calcLatestMacd(bars: NormalizedBar[], fast: number, slow: number, signal: number) {
  if (bars.length < slow + signal) return null;
  const closes = bars.map((b) => b.close);
  const emaFast = calcEmaValues(closes, fast);
  const emaSlow = calcEmaValues(closes, slow);
  const macdLine: number[] = [];
  for (let i = 0; i < closes.length; i++) {
    const f = emaFast[i];
    const s = emaSlow[i];
    if (f != null && s != null) macdLine.push(f - s);
  }
  const sigVals = calcEmaValues(macdLine, signal);
  const lastMacd = macdLine[macdLine.length - 1];
  const lastSig = sigVals[sigVals.length - 1];
  if (lastMacd == null || lastSig == null) return null;
  return { macd: lastMacd, signal: lastSig, hist: lastMacd - lastSig };
}

function calcLatestAtr(bars: NormalizedBar[], period: number): number | null {
  if (bars.length <= period) return null;
  const trs: number[] = [];
  for (let i = 1; i < bars.length; i++) {
    const h = bars[i].high;
    const l = bars[i].low;
    const pc = bars[i - 1].close;
    trs.push(Math.max(h - l, Math.abs(h - pc), Math.abs(l - pc)));
  }
  let atr = trs.slice(0, period).reduce((a, b) => a + b, 0) / period;
  for (let i = period; i < trs.length; i++) {
    atr = (atr * (period - 1) + trs[i]) / period;
  }
  return atr;
}

function calcLatestStoch(bars: NormalizedBar[], kPeriod: number, dPeriod: number) {
  if (bars.length < kPeriod + dPeriod) return null;
  const ks: number[] = [];
  for (let i = kPeriod - 1; i < bars.length; i++) {
    let hh = -Infinity;
    let ll = Infinity;
    for (let j = i - kPeriod + 1; j <= i; j++) {
      if (bars[j].high > hh) hh = bars[j].high;
      if (bars[j].low < ll) ll = bars[j].low;
    }
    const denom = hh - ll;
    ks.push(denom > 0 ? ((bars[i].close - ll) / denom) * 100 : 50);
  }
  const k = ks[ks.length - 1];
  const dSlice = ks.slice(-dPeriod);
  const d = dSlice.reduce((a, b) => a + b, 0) / dSlice.length;
  return { k, d };
}

export function MT5TerminalChart({
  symbol,
  timeframe,
  chartType,
  candles,
  liveTick,
  wsStatus,
  positions,
  pendingOrders,
  hLines,
  draftSl,
  draftTp,
  signalOverlay,
  extraPriceLines,
  chartError,
  provider,
  providerLabel,
  market,
  volumeType,
  chartState,
  lastCandleTs,
  freshnessSeconds,
  liveTransport,
  loadingMore = false,
  hasMoreHistory = true,
  onLoadMoreHistory,
  onTimeframeChange,
  onChartTypeChange,
  onAddHLine,
  onClearHLines,
}: MT5TerminalChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const mainSeriesRef = useRef<ISeriesApi<any> | null>(null);
  const bidLineRef = useRef<IPriceLine | null>(null);
  const askLineRef = useRef<IPriceLine | null>(null);
  const overlayLinesRef = useRef<IPriceLine[]>([]);
  const lastRenderedBarRef = useRef<NormalizedBar | null>(null);
  const lastTickKeyRef = useRef<string>("");
  const prevBarCountRef = useRef<number>(0);
  const prevSymbolTfRef = useRef<string>("");
  const loadingMoreRef = useRef<boolean>(loadingMore);
  const hasMoreRef = useRef<boolean>(hasMoreHistory);
  const onLoadMoreRef = useRef(onLoadMoreHistory);

  loadingMoreRef.current = loadingMore;
  hasMoreRef.current = hasMoreHistory;
  onLoadMoreRef.current = onLoadMoreHistory;

  const [indicators, setIndicators] = useState<IndicatorConfig>(DEFAULT_INDICATORS);
  const [showIndMenu, setShowIndMenu] = useState(false);
  const [newHLine, setNewHLine] = useState("");
  const [autoScale, setAutoScale] = useState(true);
  const [hoverBar, setHoverBar] = useState<NormalizedBar | null>(null);

  const normalized = useMemo(() => normalizeBars(candles), [candles]);
  const displayBars = useMemo(
    () => (chartType === "HEIKIN_ASHI" ? toHeikinAshi(normalized) : normalized),
    [normalized, chartType]
  );

  // Price precision inferred from real broker prices
  const priceDecimals = useMemo(() => {
    const sample = liveTick?.bid ?? normalized[normalized.length - 1]?.close ?? 1.0;
    if (sample >= 1000) return 2;
    if (sample >= 10) return 3;
    return 5;
  }, [liveTick?.bid, normalized]);

  const formatPx = useCallback(
    (v: number | null | undefined) => (v != null && Number.isFinite(v) ? v.toFixed(priceDecimals) : "--"),
    [priceDecimals]
  );

  // Indicator oscillator readouts computed on real bars
  const oscillatorStats = useMemo(() => {
    return {
      rsi: indicators.rsi.enabled ? calcLatestRsi(normalized, indicators.rsi.period) : null,
      macd: indicators.macd.enabled
        ? calcLatestMacd(normalized, indicators.macd.fast, indicators.macd.slow, indicators.macd.signal)
        : null,
      atr: indicators.atr.enabled ? calcLatestAtr(normalized, indicators.atr.period) : null,
      stoch: indicators.stoch.enabled
        ? calcLatestStoch(normalized, indicators.stoch.kPeriod, indicators.stoch.dPeriod)
        : null,
    };
  }, [normalized, indicators]);

  // Create chart once & resize via ResizeObserver
  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const chart = createChart(el, {
      width: el.clientWidth || 720,
      height: 460,
      layout: {
        background: { color: "#090d16" },
        textColor: "#94a3b8",
        fontFamily: "ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace",
      },
      grid: {
        vertLines: { color: "#151e30" },
        horzLines: { color: "#151e30" },
      },
      crosshair: {
        mode: CrosshairMode.Normal,
        vertLine: { color: "#475569", width: 1, style: LineStyle.Dashed, labelBackgroundColor: "#1e293b" },
        horzLine: { color: "#475569", width: 1, style: LineStyle.Dashed, labelBackgroundColor: "#1e293b" },
      },
      rightPriceScale: {
        borderColor: "#1e293b",
        autoScale: true,
        scaleMargins: { top: 0.08, bottom: 0.2 },
      },
      timeScale: {
        borderColor: "#1e293b",
        timeVisible: true,
        secondsVisible: timeframe === "M1",
        rightOffset: 6,
        barSpacing: 8,
      },
      handleScroll: {
        mouseWheel: true,
        pressedMouseMove: true,
        horzTouchDrag: true,
        vertTouchDrag: true,
      },
      handleScale: {
        axisPressedMouseMove: true,
        mouseWheel: true,
        pinch: true,
      },
    });
    chartRef.current = chart;

    const ro = new ResizeObserver((entries) => {
      for (const entry of entries) {
        if (entry.contentRect.width > 0) {
          chart.applyOptions({ width: Math.floor(entry.contentRect.width) });
        }
      }
    });
    ro.observe(el);

    chart.timeScale().subscribeVisibleLogicalRangeChange((range) => {
      if (!range) return;
      if (
        range.from < 8 &&
        !loadingMoreRef.current &&
        hasMoreRef.current &&
        onLoadMoreRef.current
      ) {
        onLoadMoreRef.current();
      }
    });

    return () => {
      ro.disconnect();
      chart.remove();
      chartRef.current = null;
      mainSeriesRef.current = null;
      bidLineRef.current = null;
      askLineRef.current = null;
      overlayLinesRef.current = [];
    };
  }, [timeframe]);

  // Populate main series, overlay indicators & volume whenever bars / chartType / indicator config changes
  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;

    // Preserve logical range when prepending historical bars for the same symbol+timeframe
    const symTfKey = `${symbol}:${timeframe}`;
    const isSameSymTf = prevSymbolTfRef.current === symTfKey;
    const prevCount = prevBarCountRef.current;
    const addedLeftCount = isSameSymTf && displayBars.length > prevCount ? displayBars.length - prevCount : 0;
    const prevLogicalRange = isSameSymTf && addedLeftCount > 0 ? chart.timeScale().getVisibleLogicalRange() : null;

    // Clear existing series before rebuilding overlays
    if (mainSeriesRef.current) {
      // Rebuild cleanly via chart panes: remove old series tracked in local refs
    }
    // Lightweight Charts v5: cleanest way to swap series/overlays without stale series is recreating series tracked in a local array
    // We store created series on the chart instance via a closure-scoped cleanup!
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const createdSeries: ISeriesApi<any>[] = [];

    if (displayBars.length === 0) {
      mainSeriesRef.current = null;
      lastRenderedBarRef.current = null;
      prevBarCountRef.current = 0;
      prevSymbolTfRef.current = symTfKey;
      return;
    }

    const priceFormat = {
      type: "price" as const,
      precision: priceDecimals,
      minMove: Number((1 / Math.pow(10, priceDecimals)).toFixed(priceDecimals)),
    };

    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    let mainSeries: ISeriesApi<any>;
    if (chartType === "OHLC_BAR") {
      mainSeries = chart.addSeries(BarSeries, {
        upColor: "#22c55e",
        downColor: "#ef4444",
        thinBars: false,
        priceFormat,
      });
      mainSeries.setData(displayBars);
    } else if (chartType === "LINE") {
      mainSeries = chart.addSeries(LineSeries, {
        color: "#22d3ee",
        lineWidth: 2,
        priceFormat,
      });
      mainSeries.setData(displayBars.map((b) => ({ time: b.time, value: b.close })));
    } else {
      mainSeries = chart.addSeries(CandlestickSeries, {
        upColor: "#22c55e",
        downColor: "#ef4444",
        borderUpColor: "#22c55e",
        borderDownColor: "#ef4444",
        wickUpColor: "#22c55e",
        wickDownColor: "#ef4444",
        priceFormat,
      });
      mainSeries.setData(displayBars);
    }
    createdSeries.push(mainSeries);
    mainSeriesRef.current = mainSeries;
    lastRenderedBarRef.current = displayBars[displayBars.length - 1];

    // Volume histogram at bottom 18%
    if (indicators.volume.enabled) {
      const volSeries = chart.addSeries(HistogramSeries, {
        priceFormat: { type: "volume" },
        priceScaleId: "volume",
      });
      chart.priceScale("volume").applyOptions({
        scaleMargins: { top: 0.82, bottom: 0 },
      });
      volSeries.setData(
        normalized.map((b) => ({
          time: b.time,
          value: b.volume,
          color: b.close >= b.open ? "rgba(16, 185, 129, 0.32)" : "rgba(239, 68, 68, 0.32)",
        }))
      );
      createdSeries.push(volSeries);
    }

    // Overlays (SMA, EMA, Bollinger Bands, VWAP) computed on real bars
    if (indicators.sma.enabled) {
      const smaData = calcSma(normalized, indicators.sma.period);
      if (smaData.length > 0) {
        const s = chart.addSeries(LineSeries, {
          color: "#38bdf8",
          lineWidth: 1,
          priceLineVisible: false,
          lastValueVisible: false,
        });
        s.setData(smaData);
        createdSeries.push(s);
      }
    }

    if (indicators.ema.enabled) {
      const emaData = calcEma(normalized, indicators.ema.period);
      if (emaData.length > 0) {
        const s = chart.addSeries(LineSeries, {
          color: "#f59e0b",
          lineWidth: 1,
          priceLineVisible: false,
          lastValueVisible: false,
        });
        s.setData(emaData);
        createdSeries.push(s);
      }
    }

    if (indicators.bb.enabled) {
      const bb = calcBollinger(normalized, indicators.bb.period, indicators.bb.stdDev);
      if (bb.mid.length > 0) {
        const sUpper = chart.addSeries(LineSeries, {
          color: "rgba(168, 85, 247, 0.7)",
          lineWidth: 1,
          lineStyle: LineStyle.Dashed,
          priceLineVisible: false,
          lastValueVisible: false,
        });
        const sMid = chart.addSeries(LineSeries, {
          color: "rgba(168, 85, 247, 0.45)",
          lineWidth: 1,
          priceLineVisible: false,
          lastValueVisible: false,
        });
        const sLower = chart.addSeries(LineSeries, {
          color: "rgba(168, 85, 247, 0.7)",
          lineWidth: 1,
          lineStyle: LineStyle.Dashed,
          priceLineVisible: false,
          lastValueVisible: false,
        });
        sUpper.setData(bb.upper);
        sMid.setData(bb.mid);
        sLower.setData(bb.lower);
        createdSeries.push(sUpper, sMid, sLower);
      }
    }

    if (indicators.vwap.enabled) {
      const vwapData = calcVwap(normalized);
      if (vwapData.length > 0) {
        const s = chart.addSeries(LineSeries, {
          color: "#ec4899",
          lineWidth: 1,
          lineStyle: LineStyle.Dotted,
          priceLineVisible: false,
          lastValueVisible: false,
        });
        s.setData(vwapData);
        createdSeries.push(s);
      }
    }

    // Oscillator sub-pane removed from main chart to prevent Lightweight Charts v5 pane-collapse;
    // main chart remains single-pane and rock-solid.

    // Crosshair hover legend subscription
    const barByTime = new Map<number, NormalizedBar>();
    for (const b of normalized) barByTime.set(Number(b.time), b);
    const onCrosshair = (param: { time?: unknown }) => {
      if (typeof param.time === "number") {
        const match = barByTime.get(param.time);
        if (match) {
          setHoverBar(match);
          return;
        }
      }
      setHoverBar(null);
    };
    chart.subscribeCrosshairMove(onCrosshair);

    // Preserve scroll when prepending older history, else fit content on initial/symbol/tf load
    if (prevLogicalRange && addedLeftCount > 0) {
      chart.timeScale().setVisibleLogicalRange({
        from: prevLogicalRange.from + addedLeftCount,
        to: prevLogicalRange.to + addedLeftCount,
      });
    } else if (!isSameSymTf || prevCount === 0) {
      chart.timeScale().fitContent();
    }

    prevBarCountRef.current = displayBars.length;
    prevSymbolTfRef.current = symTfKey;

    return () => {
      chart.unsubscribeCrosshairMove(onCrosshair);
      bidLineRef.current = null;
      askLineRef.current = null;
      overlayLinesRef.current = [];
      mainSeriesRef.current = null;
      for (const s of createdSeries) {
        try {
          chart.removeSeries(s);
        } catch {
          // chart may already be disposed
        }
      }
    };
  }, [symbol, timeframe, chartType, displayBars, normalized, indicators, priceDecimals]);

  // Price lines for Open Positions, Pending Orders, Draft SL/TP & User H-Lines
  useEffect(() => {
    const series = mainSeriesRef.current;
    if (!series) return;

    for (const pl of overlayLinesRef.current) {
      try {
        series.removePriceLine(pl);
      } catch {
        // ignore
      }
    }
    overlayLinesRef.current = [];

    const created: IPriceLine[] = [];
    for (const pos of positions) {
      if (pos.symbol !== symbol) continue;
      created.push(
        series.createPriceLine({
          price: pos.entry_price,
          color: pos.direction === "BUY" ? "#22c55e" : "#ef4444",
          lineWidth: 1,
          lineStyle: LineStyle.Solid,
          axisLabelVisible: true,
          title: `#${pos.position_ticket} ${pos.direction} ${pos.volume}`,
        })
      );
      if (pos.sl && pos.sl > 0) {
        created.push(
          series.createPriceLine({
            price: pos.sl,
            color: "#ef4444",
            lineWidth: 1,
            lineStyle: LineStyle.Dashed,
            axisLabelVisible: true,
            title: `#${pos.position_ticket} SL`,
          })
        );
      }
      if (pos.tp && pos.tp > 0) {
        created.push(
          series.createPriceLine({
            price: pos.tp,
            color: "#10b981",
            lineWidth: 1,
            lineStyle: LineStyle.Dashed,
            axisLabelVisible: true,
            title: `#${pos.position_ticket} TP`,
          })
        );
      }
    }

    for (const po of pendingOrders) {
      if (po.symbol !== symbol) continue;
      created.push(
        series.createPriceLine({
          price: po.price_open,
          color: "#a855f7",
          lineWidth: 1,
          lineStyle: LineStyle.Dotted,
          axisLabelVisible: true,
          title: `Pend #${po.ticket} (${po.volume_current})`,
        })
      );
    }

    for (const lv of hLines) {
      created.push(
        series.createPriceLine({
          price: lv,
          color: "#f59e0b",
          lineWidth: 1,
          lineStyle: LineStyle.Solid,
          axisLabelVisible: true,
          title: "Line",
        })
      );
    }

    if (draftSl && draftSl > 0) {
      created.push(
        series.createPriceLine({
          price: draftSl,
          color: "#ef4444",
          lineWidth: 1,
          lineStyle: LineStyle.Dotted,
          axisLabelVisible: true,
          title: "Draft SL",
        })
      );
    }
    if (draftTp && draftTp > 0) {
      created.push(
        series.createPriceLine({
          price: draftTp,
          color: "#10b981",
          lineWidth: 1,
          lineStyle: LineStyle.Dotted,
          axisLabelVisible: true,
          title: "Draft TP",
        })
      );
    }

    if (signalOverlay) {
      if (signalOverlay.entry && signalOverlay.entry > 0) {
        created.push(
          series.createPriceLine({
            price: signalOverlay.entry,
            color: "#38bdf8",
            lineWidth: 2,
            lineStyle: LineStyle.Solid,
            axisLabelVisible: true,
            title: `${signalOverlay.direction} Entry`,
          })
        );
      }
      if (signalOverlay.sl && signalOverlay.sl > 0) {
        created.push(
          series.createPriceLine({
            price: signalOverlay.sl,
            color: "#ef4444",
            lineWidth: 2,
            lineStyle: LineStyle.Dashed,
            axisLabelVisible: true,
            title: "Signal SL",
          })
        );
      }
      if (signalOverlay.tp1 && signalOverlay.tp1 > 0) {
        created.push(
          series.createPriceLine({
            price: signalOverlay.tp1,
            color: "#10b981",
            lineWidth: 2,
            lineStyle: LineStyle.Dashed,
            axisLabelVisible: true,
            title: "TP1",
          })
        );
      }
      if (signalOverlay.tp2 && signalOverlay.tp2 > 0) {
        created.push(
          series.createPriceLine({
            price: signalOverlay.tp2,
            color: "#34d399",
            lineWidth: 1,
            lineStyle: LineStyle.Dotted,
            axisLabelVisible: true,
            title: "TP2",
          })
        );
      }
      if (signalOverlay.tp3 && signalOverlay.tp3 > 0) {
        created.push(
          series.createPriceLine({
            price: signalOverlay.tp3,
            color: "#6ee7b7",
            lineWidth: 1,
            lineStyle: LineStyle.Dotted,
            axisLabelVisible: true,
            title: "TP3",
          })
        );
      }
      if (signalOverlay.invalidation && signalOverlay.invalidation > 0 && signalOverlay.invalidation !== signalOverlay.sl) {
        created.push(
          series.createPriceLine({
            price: signalOverlay.invalidation,
            color: "#f97316",
            lineWidth: 1,
            lineStyle: LineStyle.Dotted,
            axisLabelVisible: true,
            title: "Invalidation",
          })
        );
      }
    }

    if (extraPriceLines && extraPriceLines.length > 0) {
      for (const pl of extraPriceLines.slice(0, 24)) {
        if (!pl.price || pl.price <= 0) continue;
        created.push(
          series.createPriceLine({
            price: pl.price,
            color: pl.color,
            lineWidth: 1,
            lineStyle:
              pl.style === "solid"
                ? LineStyle.Solid
                : pl.style === "dotted"
                  ? LineStyle.Dotted
                  : LineStyle.Dashed,
            axisLabelVisible: true,
            title: pl.title,
          })
        );
      }
    }

    overlayLinesRef.current = created;
  }, [symbol, positions, pendingOrders, hLines, draftSl, draftTp, signalOverlay, extraPriceLines, displayBars, chartType]);

  // Live Bid/Ask price lines + real-time candle update without full chart reload
  useEffect(() => {
    const series = mainSeriesRef.current;
    if (!series) return;

    if (bidLineRef.current) {
      try {
        series.removePriceLine(bidLineRef.current);
      } catch {
        // ignore
      }
      bidLineRef.current = null;
    }
    if (askLineRef.current) {
      try {
        series.removePriceLine(askLineRef.current);
      } catch {
        // ignore
      }
      askLineRef.current = null;
    }

    if (!liveTick) {
      lastTickKeyRef.current = "";
      return;
    }
    // Reject cross-instrument tick contamination
    if (liveTick.symbol && liveTick.symbol.toUpperCase() !== symbol.toUpperCase()) {
      return;
    }

    bidLineRef.current = series.createPriceLine({
      price: liveTick.bid,
      color: "#ef4444",
      lineWidth: 1,
      lineStyle: LineStyle.Solid,
      axisLabelVisible: true,
      title: "Bid",
    });
    askLineRef.current = series.createPriceLine({
      price: liveTick.ask,
      color: "#38bdf8",
      lineWidth: 1,
      lineStyle: LineStyle.Dotted,
      axisLabelVisible: true,
      title: "Ask",
    });

    // Duplicate tick prevention
    const tickKey = `${symbol}|${timeframe}|${liveTick.ts ?? ""}|${liveTick.bid}|${liveTick.ask}`;
    if (tickKey === lastTickKeyRef.current) return;
    lastTickKeyRef.current = tickKey;

    // Update current candle or start a new candle at timeframe bucket boundary
    const lastBar = lastRenderedBarRef.current;
    if (lastBar && chartType !== "HEIKIN_ASHI") {
      const tfSec = TIMEFRAME_SECONDS[timeframe] ?? 900;
      const tickMs = liveTick.ts ? new Date(liveTick.ts).getTime() : Date.now();
      const tickSec = Math.floor((Number.isFinite(tickMs) ? tickMs : Date.now()) / 1000);
      const bucket = (Math.floor(tickSec / tfSec) * tfSec) as UTCTimestamp;
      const px = liveTick.bid;

      if (Number(bucket) > Number(lastBar.time)) {
        const nextBar: NormalizedBar = {
          time: bucket,
          open: px,
          high: px,
          low: px,
          close: px,
          volume: 1,
        };
        lastRenderedBarRef.current = nextBar;
        if (chartType === "LINE") {
          series.update({ time: nextBar.time, value: nextBar.close });
        } else {
          series.update(nextBar);
        }
      } else if (Number(bucket) === Number(lastBar.time)) {
        const updated: NormalizedBar = {
          ...lastBar,
          high: Math.max(lastBar.high, px),
          low: Math.min(lastBar.low, px),
          close: px,
        };
        lastRenderedBarRef.current = updated;
        if (chartType === "LINE") {
          series.update({ time: updated.time, value: updated.close });
        } else {
          series.update(updated);
        }
      }
    }
  }, [liveTick, symbol, timeframe, chartType]);

  const activeBar = hoverBar ?? normalized[normalized.length - 1] ?? null;

  return (
    <div className="space-y-2">
      {/* Top MT5 Toolbar: Timeframes, Chart Type, Indicators, Drawing, Navigation */}
      <div className="flex flex-wrap items-center gap-1.5 border-b border-slate-800 pb-2">
        <div className="flex flex-wrap items-center gap-0.5">
          {MT5_TIMEFRAMES.map((tf) => (
            <button
              key={tf}
              type="button"
              onClick={() => onTimeframeChange(tf)}
              className={`rounded px-1.5 py-0.5 text-[10px] font-semibold transition ${
                timeframe === tf
                  ? "bg-cyan-500/25 text-cyan-300 ring-1 ring-cyan-500/50"
                  : "text-slate-400 hover:bg-slate-800 hover:text-slate-200"
              }`}
            >
              {tf}
            </button>
          ))}
        </div>

        <div className="ml-auto flex flex-wrap items-center gap-1.5">
          <select
            aria-label="Chart Type"
            value={chartType}
            onChange={(e) => onChartTypeChange(e.target.value as MT5ChartType)}
            className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-[11px] text-slate-100"
          >
            <option value="CANDLESTICK">Candles</option>
            <option value="OHLC_BAR">OHLC Bars</option>
            <option value="LINE">Line</option>
            <option value="HEIKIN_ASHI">Heikin Ashi</option>
          </select>

          <button
            type="button"
            onClick={() => setShowIndMenu((v) => !v)}
            className={`flex items-center gap-1 rounded border px-2 py-1 text-[11px] ${
              showIndMenu
                ? "border-cyan-500/50 bg-cyan-500/15 text-cyan-300"
                : "border-slate-700 bg-slate-900 text-slate-300 hover:bg-slate-800"
            }`}
          >
            <SlidersHorizontal className="h-3 w-3" />
            Indicators
          </button>

          <button
            type="button"
            title="Fit Chart to Loaded Data"
            onClick={() => chartRef.current?.timeScale().fitContent()}
            className="flex items-center gap-1 rounded border border-slate-700 bg-slate-900 px-2 py-1 text-[11px] text-slate-300 hover:bg-slate-800"
          >
            <Maximize2 className="h-3 w-3" />
            Fit
          </button>

          <button
            type="button"
            title="Jump to Latest Candle"
            onClick={() => chartRef.current?.timeScale().scrollToRealTime()}
            className="flex items-center gap-1 rounded border border-slate-700 bg-slate-900 px-2 py-1 text-[11px] text-slate-300 hover:bg-slate-800"
          >
            <ArrowRightToLine className="h-3 w-3" />
            Latest
          </button>

          <button
            type="button"
            title="Toggle Auto Price Scale"
            onClick={() => {
              const next = !autoScale;
              setAutoScale(next);
              chartRef.current?.priceScale("right").applyOptions({ autoScale: next });
            }}
            className={`flex items-center gap-1 rounded border px-2 py-1 text-[11px] ${
              autoScale
                ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-300"
                : "border-slate-700 bg-slate-900 text-slate-400"
            }`}
          >
            <RotateCcw className="h-3 w-3" />
            {autoScale ? "AutoScale" : "Manual"}
          </button>
        </div>
      </div>

      {/* Configurable Indicators Panel */}
      {showIndMenu && (
        <div className="flex flex-wrap items-center gap-3 rounded border border-slate-800 bg-slate-950/90 p-2 text-[11px]">
          <label className="flex items-center gap-1 text-sky-300">
            <input
              type="checkbox"
              checked={indicators.sma.enabled}
              onChange={(e) =>
                setIndicators((p) => ({ ...p, sma: { ...p.sma, enabled: e.target.checked } }))
              }
            />
            SMA
            <input
              type="number"
              min={2}
              max={200}
              value={indicators.sma.period}
              onChange={(e) =>
                setIndicators((p) => ({
                  ...p,
                  sma: { ...p.sma, period: Math.max(2, Number(e.target.value) || 20) },
                }))
              }
              className="w-11 rounded border border-slate-700 bg-slate-900 px-1 text-center text-slate-100"
            />
          </label>

          <label className="flex items-center gap-1 text-amber-300">
            <input
              type="checkbox"
              checked={indicators.ema.enabled}
              onChange={(e) =>
                setIndicators((p) => ({ ...p, ema: { ...p.ema, enabled: e.target.checked } }))
              }
            />
            EMA
            <input
              type="number"
              min={2}
              max={200}
              value={indicators.ema.period}
              onChange={(e) =>
                setIndicators((p) => ({
                  ...p,
                  ema: { ...p.ema, period: Math.max(2, Number(e.target.value) || 50) },
                }))
              }
              className="w-11 rounded border border-slate-700 bg-slate-900 px-1 text-center text-slate-100"
            />
          </label>

          <label className="flex items-center gap-1 text-purple-300">
            <input
              type="checkbox"
              checked={indicators.bb.enabled}
              onChange={(e) =>
                setIndicators((p) => ({ ...p, bb: { ...p.bb, enabled: e.target.checked } }))
              }
            />
            BB({indicators.bb.period},{indicators.bb.stdDev})
          </label>

          <label className="flex items-center gap-1 text-pink-300">
            <input
              type="checkbox"
              checked={indicators.vwap.enabled}
              onChange={(e) => setIndicators((p) => ({ ...p, vwap: { enabled: e.target.checked } }))}
            />
            VWAP
          </label>

          <label className="flex items-center gap-1 text-emerald-300">
            <input
              type="checkbox"
              checked={indicators.volume.enabled}
              onChange={(e) =>
                setIndicators((p) => ({ ...p, volume: { enabled: e.target.checked } }))
              }
            />
            Volume
          </label>

          <label className="flex items-center gap-1 text-cyan-300">
            <input
              type="checkbox"
              checked={indicators.rsi.enabled}
              onChange={(e) =>
                setIndicators((p) => ({ ...p, rsi: { ...p.rsi, enabled: e.target.checked } }))
              }
            />
            RSI({indicators.rsi.period})
          </label>

          <label className="flex items-center gap-1 text-slate-300">
            <input
              type="checkbox"
              checked={indicators.macd.enabled}
              onChange={(e) =>
                setIndicators((p) => ({ ...p, macd: { ...p.macd, enabled: e.target.checked } }))
              }
            />
            MACD
          </label>

          <label className="flex items-center gap-1 text-slate-300">
            <input
              type="checkbox"
              checked={indicators.atr.enabled}
              onChange={(e) =>
                setIndicators((p) => ({ ...p, atr: { ...p.atr, enabled: e.target.checked } }))
              }
            />
            ATR({indicators.atr.period})
          </label>

          <label className="flex items-center gap-1 text-slate-300">
            <input
              type="checkbox"
              checked={indicators.stoch.enabled}
              onChange={(e) =>
                setIndicators((p) => ({ ...p, stoch: { ...p.stoch, enabled: e.target.checked } }))
              }
            />
            Stoch({indicators.stoch.kPeriod},{indicators.stoch.dPeriod})
          </label>

          <div className="ml-auto flex items-center gap-1">
            <input
              type="number"
              step="0.0001"
              value={newHLine}
              onChange={(e) => setNewHLine(e.target.value)}
              placeholder="H-Line price"
              className="w-24 rounded border border-slate-700 bg-slate-900 px-1.5 py-0.5 text-slate-100"
            />
            <button
              type="button"
              onClick={() => {
                const v = Number(newHLine);
                if (v > 0) onAddHLine(v);
                setNewHLine("");
              }}
              className="rounded border border-slate-700 bg-slate-800 px-2 py-0.5 text-slate-200"
            >
              +Line
            </button>
            {hLines.length > 0 && (
              <button
                type="button"
                onClick={onClearHLines}
                className="rounded border border-slate-700 bg-slate-900 px-2 py-0.5 text-slate-400"
              >
                Clear
              </button>
            )}
          </div>
        </div>
      )}

      {/* OHLC + Indicator HUD */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-800/80 bg-[#090d16] px-2.5 py-1.5 text-[11px]">
        <div className="flex flex-wrap items-center gap-3">
          <span className="font-bold text-slate-100">
            {symbol} · {timeframe}
          </span>
          {activeBar ? (
            <>
              <span className="text-slate-400">
                O <span className="text-slate-200">{formatPx(activeBar.open)}</span>
              </span>
              <span className="text-slate-400">
                H <span className="text-emerald-400">{formatPx(activeBar.high)}</span>
              </span>
              <span className="text-slate-400">
                L <span className="text-rose-400">{formatPx(activeBar.low)}</span>
              </span>
              <span className="text-slate-400">
                C{" "}
                <span
                  className={
                    activeBar.close >= activeBar.open ? "text-emerald-400" : "text-rose-400"
                  }
                >
                  {formatPx(activeBar.close)}
                </span>
              </span>
              <span className="text-slate-400">
                Vol <span className="text-slate-200">{activeBar.volume}</span>
              </span>
            </>
          ) : (
            <span className="text-slate-500">No bar data loaded</span>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-3 text-[10px] text-slate-400">
          {oscillatorStats.rsi != null && (
            <span>
              RSI({indicators.rsi.period}):{" "}
              <strong className="text-cyan-300">{oscillatorStats.rsi.toFixed(1)}</strong>
            </span>
          )}
          {oscillatorStats.macd != null && (
            <span>
              MACD:{" "}
              <strong className="text-sky-300">
                {oscillatorStats.macd.macd.toFixed(priceDecimals)}
              </strong>
            </span>
          )}
          {oscillatorStats.atr != null && (
            <span>
              ATR({indicators.atr.period}):{" "}
              <strong className="text-amber-300">
                {oscillatorStats.atr.toFixed(priceDecimals)}
              </strong>
            </span>
          )}
          {oscillatorStats.stoch != null && (
            <span>
              Stoch:{" "}
              <strong className="text-purple-300">
                {oscillatorStats.stoch.k.toFixed(1)}/{oscillatorStats.stoch.d.toFixed(1)}
              </strong>
            </span>
          )}
          <span>Bars: {normalized.length}</span>
          {loadingMore && <span className="text-cyan-400">Loading history…</span>}
        </div>
      </div>

      {chartError && (
        <div className="rounded border border-amber-500/30 bg-amber-500/10 p-3 text-[11px] text-amber-200">
          {chartError}
        </div>
      )}

      {/* Lightweight Charts Canvas */}
      <div
        ref={containerRef}
        className="w-full overflow-hidden rounded border border-slate-800 bg-[#090d16]"
      />

      {/* Footer: Live Bid/Ask, Spread, Data Provenance & WS Status */}
      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400">
        <div className="flex flex-wrap items-center gap-3">
          <span>
            Bid:{" "}
            <strong className="text-rose-400">
              {liveTick?.bid != null ? formatPx(liveTick.bid) : "UNAVAILABLE"}
            </strong>
          </span>
          <span>
            Ask:{" "}
            <strong className="text-sky-400">
              {liveTick?.ask != null ? formatPx(liveTick.ask) : "UNAVAILABLE"}
            </strong>
          </span>
          <span>
            Spread:{" "}
            <strong className="text-slate-200">
              {liveTick?.spread != null ? liveTick.spread : "--"}
              {(!provider || provider === "mt5_broker_terminal") && liveTick?.spread != null ? " pts" : ""}
            </strong>
          </span>
          <span className="text-slate-400">
            Source:{" "}
            <strong className="text-cyan-300">
              {providerLabel ?? provider ?? "UNRESOLVED"}
            </strong>
            {market ? <span className="ml-1 text-slate-500">[{market}]</span> : null}
            {volumeType ? <span className="ml-1 text-slate-500">• Vol: {volumeType}</span> : null}
          </span>
          <span>
            Bars: <strong className="text-slate-100 tabular-nums">{normalized.length}</strong>
          </span>
          <span>
            State:{" "}
            <span
              className={
                chartState === "LIVE_UPDATING" && liveTick
                  ? "font-semibold text-emerald-400"
                  : chartState === "HISTORICAL_DATA_READY"
                    ? "font-semibold text-cyan-300"
                    : chartState === "LOADING_HISTORICAL_DATA"
                      ? "font-semibold text-amber-300"
                      : chartState === "MARKET_CLOSED" || chartState === "STALE_DATA"
                        ? "font-semibold text-amber-400"
                        : "font-semibold text-rose-400"
              }
            >
              {chartState ?? (wsStatus === "live" && liveTick && normalized.length > 0 ? "LIVE_UPDATING" : normalized.length > 0 ? "HISTORICAL_DATA_READY" : "NO_HISTORICAL_DATA")}
            </span>
            {liveTransport ? (
              <span className="ml-1 text-slate-500">({liveTransport}: {wsStatus})</span>
            ) : (
              <span className="ml-1 text-slate-500">(WS: {wsStatus === "live" && !liveTick ? "awaiting_tick" : wsStatus})</span>
            )}
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <span>
            Last Candle: <strong className="text-slate-300">{lastCandleTs ?? (normalized.length ? new Date(Number(normalized[normalized.length - 1].time) * 1000).toISOString() : "--")}</strong>
          </span>
          <span>
            Last Tick: <strong className="text-slate-300">{liveTick?.ts ?? "--"}</strong>
            {freshnessSeconds != null ? (
              <span className="ml-1 text-slate-500">({freshnessSeconds}s)</span>
            ) : null}
            {chartState === "STALE_DATA" || chartState === "MARKET_CLOSED" || (liveTick?.ts && Date.now() - new Date(liveTick.ts).getTime() > 90_000) ? (
              <span className="ml-2 rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] text-amber-300">
                {chartState === "MARKET_CLOSED" ? "MARKET_CLOSED" : "STALE"}
              </span>
            ) : null}
          </span>
        </div>
      </div>
    </div>
  );
}
