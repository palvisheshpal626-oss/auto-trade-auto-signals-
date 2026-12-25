import type {
  CandleGap,
  MarketDataHealthResponse,
  NormalizedCandle,
  NormalizedSymbol,
  NormalizedTick,
  ScannerOverview,
  ScannerSnapshot,
  SystemSettingsResponse,
  SystemStatusResponse,
  TimeframeInfo,
  Watchlist,
} from "./types";

const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL?.replace(/\/+$/, "") || "http://127.0.0.1:8000";

async function fetchJson<T>(path: string): Promise<T> {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 15000);
  try {
    const res = await fetch(`${API_BASE_URL}${path}`, {
      cache: "no-store",
      signal: controller.signal,
    });
    if (!res.ok) {
      let detail = `HTTP ${res.status} from ${path}`;
      try {
        const body = (await res.json()) as { detail?: string };
        if (body.detail) detail = body.detail;
      } catch {
        // ignore JSON parse failure
      }
      throw new Error(detail);
    }
    return (await res.json()) as T;
  } finally {
    clearTimeout(timeout);
  }
}

export function getApiBaseUrl(): string {
  return API_BASE_URL;
}

export function getWsBaseUrl(): string {
  return API_BASE_URL.replace(/^http/, "ws");
}

export async function fetchSystemStatus(): Promise<SystemStatusResponse> {
  return fetchJson<SystemStatusResponse>("/api/v1/system/status");
}

export async function fetchSystemSettings(): Promise<SystemSettingsResponse> {
  return fetchJson<SystemSettingsResponse>("/api/v1/system/settings");
}

export async function fetchMarketDataHealth(): Promise<MarketDataHealthResponse> {
  return fetchJson<MarketDataHealthResponse>("/api/v1/market/data-health");
}

export async function fetchTimeframes(): Promise<{ count: number; timeframes: TimeframeInfo[] }> {
  return fetchJson("/api/v1/market/timeframes");
}

export async function fetchMarketSymbols(params?: {
  category?: string;
  search?: string;
  limit?: number;
}): Promise<{ total: number; symbols: NormalizedSymbol[] }> {
  const qs = new URLSearchParams();
  if (params?.category) qs.set("category", params.category);
  if (params?.search) qs.set("search", params.search);
  if (params?.limit) qs.set("limit", String(params.limit));
  const query = qs.toString();
  return fetchJson(`/api/v1/market/symbols${query ? `?${query}` : ""}`);
}

export async function fetchLatestTick(symbol: string): Promise<{ tick: NormalizedTick }> {
  return fetchJson(`/api/v1/market/tick/${encodeURIComponent(symbol)}`);
}

export async function fetchCandles(
  symbol: string,
  timeframe: string,
  count = 100
): Promise<{
  symbol: string;
  timeframe: string;
  valid_count: number;
  rejected_count: number;
  gaps: CandleGap[];
  candles: NormalizedCandle[];
}> {
  const qs = new URLSearchParams({ timeframe, count: String(count) });
  return fetchJson(`/api/v1/market/candles/${encodeURIComponent(symbol)}?${qs.toString()}`);
}

// --- Phase 3 M02 Scanner APIs ---

export async function fetchScannerOverview(): Promise<ScannerOverview> {
  return fetchJson<ScannerOverview>("/api/v1/scanner/overview");
}

export async function fetchScannerSymbols(params?: {
  category?: string;
  provider?: string;
  market?: string;
  data_state?: string;
  status?: string;
  search?: string;
  watchlist_id?: string;
  limit?: number;
}): Promise<{ total: number; items: ScannerSnapshot[] }> {
  const qs = new URLSearchParams();
  if (params?.category) qs.set("category", params.category);
  if (params?.provider) qs.set("provider", params.provider);
  if (params?.market) qs.set("market", params.market);
  if (params?.data_state) qs.set("data_state", params.data_state);
  if (params?.status) qs.set("status", params.status);
  if (params?.search) qs.set("search", params.search);
  if (params?.watchlist_id) qs.set("watchlist_id", params.watchlist_id);
  if (params?.limit) qs.set("limit", String(params.limit));
  const query = qs.toString();
  return fetchJson(`/api/v1/scanner/symbols${query ? `?${query}` : ""}`);
}

export async function fetchWatchlists(): Promise<{ watchlists: Watchlist[] }> {
  return fetchJson("/api/v1/scanner/watchlists");
}

export async function triggerManualScan(opts?: {
  provider?: string;
  category?: string;
  analyze?: boolean;
  max_per_provider?: number;
}): Promise<Record<string, unknown>> {
  const qs = new URLSearchParams();
  if (opts?.provider) qs.set("provider", opts.provider);
  if (opts?.category) qs.set("category", opts.category);
  if (opts?.analyze !== undefined) qs.set("analyze", String(opts.analyze));
  if (opts?.max_per_provider) qs.set("max_per_provider", String(opts.max_per_provider));
  const query = qs.toString();
  const res = await fetch(`${API_BASE_URL}/api/v1/scanner/scan${query ? `?${query}` : ""}`, {
    method: "POST",
    cache: "no-store",
  });
  if (!res.ok) throw new Error(`HTTP ${res.status} triggering scan`);
  return res.json();
}
