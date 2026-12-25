"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { getApiBaseUrl } from "@/lib/api";
import { useTerminalPreferences } from "@/lib/preferences";

export type RegistryCategory =
  | "FOREX"
  | "CRYPTO"
  | "CRYPTO_SPOT"
  | "CRYPTO_PERPETUAL"
  | "EQUITY_CFD"
  | "INDEX_CFD"
  | "COMMODITY_CFD"
  | "OTHER";

export type TradingStatus =
  | "DEMO_EXECUTABLE"
  | "LIVE_EXECUTABLE"
  | "TRADABLE"
  | "DATA_ONLY"
  | "PAPER_ONLY"
  | "TESTNET"
  | "DISABLED"
  | "UNSUPPORTED"
  | "UNAVAILABLE";

export type MarketUniversePreset =
  | "ALL_MARKETS"
  | "ALL_FOREX"
  | "ALL_CRYPTO"
  | "SELECTED_MARKETS";

export interface MarketRegistryItem {
  instrument_id: string;
  symbol: string;
  display_name: string;
  market_category: RegistryCategory;
  market_type: string;
  provider?: string;
  original_symbol?: string;
  broker: string;
  exchange: string;
  venue: string;
  base_currency: string;
  quote_currency: string;
  trading_status: TradingStatus;
  data_available: boolean;
  historical_available?: boolean;
  live_available?: boolean;
  execution_available: boolean;
  supported_timeframes?: string[];
  last_updated_utc: string;
  price_precision: number;
  volume_precision: number;
  contract_type: string;
  spread: number;
}

export interface MarketRegistryResponse {
  total: number;
  registry_total: number;
  limit: number;
  offset: number;
  freshness_utc: string;
  mt5_connected: boolean;
  broker_name: string;
  stale_warning: string | null;
  added_count: number;
  removed_count: number;
  categories: Record<string, number>;
  brokers: string[];
  exchanges: string[];
  instruments: MarketRegistryItem[];
}

export interface FetchRegistryParams {
  search?: string;
  category?: string;
  broker?: string;
  exchange?: string;
  executableOnly?: boolean;
  refresh?: boolean;
  limit?: number;
  offset?: number;
}

const REGISTRY_CACHE_TTL_MS = 15_000;
const registryCache = new Map<string, { ts: number; data: MarketRegistryResponse }>();

function cacheKey(params: FetchRegistryParams): string {
  return JSON.stringify({
    s: params.search || "",
    c: params.category || "",
    b: params.broker || "",
    e: params.exchange || "",
    x: Boolean(params.executableOnly),
    l: params.limit ?? 80,
    o: params.offset ?? 0,
  });
}

export function clearMarketRegistryCache(): void {
  registryCache.clear();
}

export async function fetchMarketRegistry(
  params: FetchRegistryParams = {}
): Promise<MarketRegistryResponse> {
  const key = cacheKey(params);
  if (!params.refresh) {
    const cached = registryCache.get(key);
    if (cached && Date.now() - cached.ts < REGISTRY_CACHE_TTL_MS) {
      return cached.data;
    }
  } else {
    registryCache.clear();
  }

  const qs = new URLSearchParams();
  if (params.search) qs.set("search", params.search);
  if (params.category && params.category !== "ALL") qs.set("category", params.category);
  if (params.broker && params.broker !== "ALL") qs.set("broker", params.broker);
  if (params.exchange && params.exchange !== "ALL") qs.set("exchange", params.exchange);
  if (params.executableOnly) qs.set("executable_only", "true");
  if (params.refresh) qs.set("refresh", "true");
  qs.set("limit", String(params.limit ?? 80));
  qs.set("offset", String(params.offset ?? 0));

  const res = await fetch(`${getApiBaseUrl()}/api/v1/market/registry?${qs.toString()}`, {
    cache: "no-store",
  });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = (await res.json()) as { detail?: string };
      if (body.detail) detail = body.detail;
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  const data = (await res.json()) as MarketRegistryResponse;
  registryCache.set(key, { ts: Date.now(), data });
  return data;
}

const CONTEXT_STORAGE_KEY = "ai_trading_market_contexts_v1";

function readContextStore(): Record<string, string> {
  if (typeof window === "undefined") return {};
  try {
    const raw = window.localStorage.getItem(CONTEXT_STORAGE_KEY);
    return raw ? (JSON.parse(raw) as Record<string, string>) : {};
  } catch {
    return {};
  }
}

function writeContextStore(store: Record<string, string>): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(CONTEXT_STORAGE_KEY, JSON.stringify(store));
  } catch {
    // ignore storage quota errors
  }
}

/**
 * Isolated per-page market selection hook.
 * Changing a symbol in one context (e.g., "charts") never overwrites other contexts ("backtesting", "scanner", etc.).
 */
export function usePageMarketSelection(
  contextKey: string,
  initialFallback?: string
): [string, (symbol: string) => void] {
  const { prefs } = useTerminalPreferences();
  const fallback = initialFallback ?? prefs.defaultMarket ?? "EURUSD";
  const [symbol, setSymbolState] = useState<string>(fallback);
  const hydrated = useRef(false);

  useEffect(() => {
    if (hydrated.current) return;
    hydrated.current = true;
    const store = readContextStore();
    if (store[contextKey]) {
      setSymbolState(store[contextKey]);
    } else if (prefs.defaultMarket && !initialFallback) {
      setSymbolState(prefs.defaultMarket);
    }
  }, [contextKey, initialFallback, prefs.defaultMarket]);

  const setSymbol = useCallback(
    (next: string) => {
      const normalized = next.trim().toUpperCase();
      setSymbolState(normalized);
      const store = readContextStore();
      if (normalized) {
        store[contextKey] = normalized;
      } else {
        delete store[contextKey];
      }
      writeContextStore(store);
    },
    [contextKey]
  );

  return [symbol, setSymbol];
}
