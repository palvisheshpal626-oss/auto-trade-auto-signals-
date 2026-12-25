"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  clearMarketRegistryCache,
  fetchMarketRegistry,
  type MarketRegistryItem,
  type MarketRegistryResponse,
  type MarketUniversePreset,
  type RegistryCategory,
  type TradingStatus,
} from "@/lib/marketRegistry";

export interface GlobalMarketSelectorProps {
  mode?: "single" | "multi";
  /** Single-select value (symbol or instrument_id). */
  value?: string;
  onChange?: (symbol: string, item?: MarketRegistryItem) => void;
  /** Multi-select values. */
  values?: string[];
  onChangeMultiple?: (symbols: string[], preset?: MarketUniversePreset) => void;
  preset?: MarketUniversePreset;
  onPresetChange?: (preset: MarketUniversePreset) => void;
  showPresets?: boolean;
  /** Filter to executable MT5 instruments only (e.g. live/demo order entry). */
  executableOnly?: boolean;
  /** Optional initial category filter ("ALL" | "FOREX" | "ALL_CRYPTO" | etc.). */
  defaultCategory?: string;
  allowClear?: boolean;
  placeholder?: string;
  label?: string;
  compact?: boolean;
  className?: string;
  disabled?: boolean;
  /** Optional callback to open/close or inspect context. */
  testId?: string;
}

const CATEGORY_TABS: { id: string; label: string }[] = [
  { id: "ALL", label: "All" },
  { id: "FOREX", label: "Forex" },
  { id: "ALL_CRYPTO", label: "Crypto" },
  { id: "COMMODITY_CFD", label: "Commodities" },
  { id: "INDEX_CFD", label: "Indices" },
  { id: "EQUITY_CFD", label: "Equities" },
  { id: "OTHER", label: "Other" },
];

const GROUP_LABELS: Record<RegistryCategory, string> = {
  FOREX: "FOREX",
  CRYPTO: "CRYPTO (BROKER CFD)",
  CRYPTO_SPOT: "CRYPTO SPOT",
  CRYPTO_PERPETUAL: "CRYPTO PERPETUAL",
  COMMODITY_CFD: "COMMODITIES",
  INDEX_CFD: "INDICES",
  EQUITY_CFD: "EQUITY CFDs",
  OTHER: "OTHER",
};

function statusBadgeClass(status: TradingStatus): string {
  switch (status) {
    case "DEMO_EXECUTABLE":
    case "TRADABLE":
      return "bg-emerald-500/15 text-emerald-300 border-emerald-500/30";
    case "LIVE_EXECUTABLE":
      return "bg-amber-500/20 text-amber-200 border-amber-400/50";
    case "DATA_ONLY":
      return "bg-cyan-500/15 text-cyan-300 border-cyan-500/30";
    case "PAPER_ONLY":
    case "TESTNET":
      return "bg-amber-500/15 text-amber-300 border-amber-500/30";
    case "UNSUPPORTED":
    case "UNAVAILABLE":
      return "bg-rose-500/15 text-rose-300 border-rose-500/30";
    case "DISABLED":
    default:
      return "bg-slate-700/60 text-slate-400 border-slate-600";
  }
}

export function GlobalMarketSelector({
  mode = "single",
  value = "",
  onChange,
  values = [],
  onChangeMultiple,
  preset = "SELECTED_MARKETS",
  onPresetChange,
  showPresets = false,
  executableOnly = false,
  defaultCategory = "ALL",
  allowClear = false,
  placeholder = "Select market...",
  label,
  compact = false,
  className = "",
  disabled = false,
  testId,
}: GlobalMarketSelectorProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const searchInputRef = useRef<HTMLInputElement>(null);

  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [category, setCategory] = useState(defaultCategory);
  const [brokerFilter, setBrokerFilter] = useState("ALL");
  const [exchangeFilter, setExchangeFilter] = useState("ALL");
  const [limit, setLimit] = useState(80);

  const [data, setData] = useState<MarketRegistryResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [highlightIdx, setHighlightIdx] = useState(0);

  // Debounce search query
  useEffect(() => {
    const t = setTimeout(() => {
      setDebouncedSearch(search.trim());
      setLimit(80);
    }, 180);
    return () => clearTimeout(t);
  }, [search]);

  const loadRegistry = useCallback(
    async (forceRefresh = false) => {
      setLoading(true);
      setError(null);
      try {
        const res = await fetchMarketRegistry({
          search: debouncedSearch || undefined,
          category: category !== "ALL" ? category : undefined,
          broker: brokerFilter !== "ALL" ? brokerFilter : undefined,
          exchange: exchangeFilter !== "ALL" ? exchangeFilter : undefined,
          executableOnly,
          refresh: forceRefresh,
          limit,
          offset: 0,
        });
        setData(res);
      } catch (e) {
        setError(e instanceof Error ? e.message : "Failed to load market registry");
      } finally {
        setLoading(false);
      }
    },
    [debouncedSearch, category, brokerFilter, exchangeFilter, executableOnly, limit]
  );

  // Load when opened or query changes
  useEffect(() => {
    if (open) {
      void loadRegistry(false);
    }
  }, [open, loadRegistry]);

  // Close on outside click
  useEffect(() => {
    if (!open) return;
    const onDocClick = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, [open]);

  // Focus search input when opening
  useEffect(() => {
    if (open) {
      setHighlightIdx(0);
      setTimeout(() => searchInputRef.current?.focus(), 20);
    }
  }, [open]);

  const instruments = useMemo(() => data?.instruments ?? [], [data]);

  // Group instruments by market_category preserving order
  const grouped = useMemo(() => {
    const groups: { category: RegistryCategory; label: string; items: MarketRegistryItem[] }[] = [];
    const byCat = new Map<RegistryCategory, MarketRegistryItem[]>();
    for (const item of instruments) {
      const list = byCat.get(item.market_category);
      if (list) list.push(item);
      else byCat.set(item.market_category, [item]);
    }
    for (const [cat, items] of byCat.entries()) {
      groups.push({ category: cat, label: GROUP_LABELS[cat] ?? cat, items });
    }
    return groups;
  }, [instruments]);

  const selectedSet = useMemo(() => new Set(values.map((v) => v.toUpperCase())), [values]);

  const handleSelectSingle = (item: MarketRegistryItem) => {
    if (executableOnly && !item.execution_available) return;
    onChange?.(item.symbol, item);
    setOpen(false);
  };

  const handleToggleMulti = (item: MarketRegistryItem) => {
    if (executableOnly && !item.execution_available) return;
    const sym = item.symbol;
    const exists = selectedSet.has(sym.toUpperCase());
    const next = exists
      ? values.filter((v) => v.toUpperCase() !== sym.toUpperCase())
      : [...values, sym];
    onPresetChange?.("SELECTED_MARKETS");
    onChangeMultiple?.(next, "SELECTED_MARKETS");
  };

  const handleQuickAction = async (action: "SELECT_ALL" | "CLEAR_ALL" | "SELECT_FOREX" | "SELECT_CRYPTO") => {
    if (action === "CLEAR_ALL") {
      onPresetChange?.("SELECTED_MARKETS");
      onChangeMultiple?.([], "SELECTED_MARKETS");
      return;
    }
    if (action === "SELECT_ALL") {
      const syms = Array.from(new Set(instruments.map((i) => i.symbol)));
      onPresetChange?.("SELECTED_MARKETS");
      onChangeMultiple?.(syms, "SELECTED_MARKETS");
      return;
    }
    const targetCat = action === "SELECT_FOREX" ? "FOREX" : "ALL_CRYPTO";
    const presetVal: MarketUniversePreset = action === "SELECT_FOREX" ? "ALL_FOREX" : "ALL_CRYPTO";
    setLoading(true);
    try {
      const res = await fetchMarketRegistry({
        category: targetCat,
        executableOnly,
        limit: 200,
      });
      const syms = Array.from(new Set(res.instruments.map((i) => i.symbol)));
      onPresetChange?.(presetVal);
      onChangeMultiple?.(syms, presetVal);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load category");
    } finally {
      setLoading(false);
    }
  };

  const handlePresetClick = (p: MarketUniversePreset) => {
    onPresetChange?.(p);
    if (p === "ALL_MARKETS") {
      onChangeMultiple?.([], "ALL_MARKETS");
    } else if (p === "ALL_FOREX") {
      void handleQuickAction("SELECT_FOREX");
    } else if (p === "ALL_CRYPTO") {
      void handleQuickAction("SELECT_CRYPTO");
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (!open) {
      if (e.key === "Enter" || e.key === " " || e.key === "ArrowDown") {
        e.preventDefault();
        if (!disabled) setOpen(true);
      }
      return;
    }
    if (e.key === "Escape") {
      e.preventDefault();
      setOpen(false);
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      setHighlightIdx((prev) => Math.min(prev + 1, Math.max(0, instruments.length - 1)));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setHighlightIdx((prev) => Math.max(0, prev - 1));
    } else if (e.key === "Enter" && instruments[highlightIdx]) {
      e.preventDefault();
      const target = instruments[highlightIdx];
      if (mode === "single") handleSelectSingle(target);
      else handleToggleMulti(target);
    }
  };

  const triggerText = useMemo(() => {
    if (mode === "multi") {
      if (showPresets && preset !== "SELECTED_MARKETS") {
        if (preset === "ALL_MARKETS") return "ALL MARKETS (Registry)";
        if (preset === "ALL_FOREX") return `ALL FOREX (${values.length || "All"})`;
        if (preset === "ALL_CRYPTO") return `ALL CRYPTO (${values.length || "All"})`;
      }
      if (values.length === 0) return placeholder;
      if (values.length <= 2) return values.join(", ");
      return `${values.length} markets selected`;
    }
    return value || placeholder;
  }, [mode, showPresets, preset, values, value, placeholder]);

  return (
    <div ref={containerRef} className={`relative ${className}`} data-testid={testId}>
      {label && (
        <label className="mb-1 block text-[11px] font-medium uppercase tracking-wider text-slate-400">
          {label}
        </label>
      )}

      <div className="flex items-center gap-1">
        <button
          type="button"
          disabled={disabled}
          onClick={() => !disabled && setOpen((o) => !o)}
          onKeyDown={handleKeyDown}
          aria-expanded={open}
          aria-haspopup="listbox"
          className={`flex w-full items-center justify-between gap-2 rounded-lg border border-slate-700 bg-slate-900/95 text-left font-mono text-slate-100 transition hover:border-cyan-500/60 focus:border-cyan-400 focus:outline-none disabled:cursor-not-allowed disabled:opacity-50 ${
            compact ? "px-2.5 py-1 text-xs" : "px-3 py-2 text-xs"
          }`}
        >
          <span className="truncate font-semibold">{triggerText}</span>
          <span className="flex items-center gap-1.5 text-[10px] text-slate-400">
            {data?.registry_total ? (
              <span className="hidden rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-cyan-300 sm:inline">
                {data.registry_total.toLocaleString()}
              </span>
            ) : null}
            <span>{open ? "▲" : "▼"}</span>
          </span>
        </button>

        {allowClear && ((mode === "single" && value) || (mode === "multi" && values.length > 0)) && (
          <button
            type="button"
            title="Clear selection"
            onClick={() => {
              if (mode === "single") onChange?.("");
              else {
                onPresetChange?.("SELECTED_MARKETS");
                onChangeMultiple?.([], "SELECTED_MARKETS");
              }
            }}
            className="rounded-lg border border-slate-700 bg-slate-900 px-2 py-1.5 text-xs text-slate-400 hover:border-rose-500/50 hover:text-rose-300"
          >
            ✕
          </button>
        )}
      </div>

      {/* Multi-select chips */}
      {mode === "multi" && values.length > 0 && (
        <div className="mt-1.5 flex flex-wrap gap-1">
          {values.slice(0, 12).map((sym) => (
            <span
              key={sym}
              className="inline-flex items-center gap-1 rounded border border-cyan-500/30 bg-cyan-500/10 px-1.5 py-0.5 font-mono text-[11px] text-cyan-200"
            >
              {sym}
              <button
                type="button"
                aria-label={`Remove ${sym}`}
                onClick={() => {
                  const next = values.filter((v) => v !== sym);
                  onPresetChange?.("SELECTED_MARKETS");
                  onChangeMultiple?.(next, "SELECTED_MARKETS");
                }}
                className="text-cyan-400 hover:text-rose-300"
              >
                ×
              </button>
            </span>
          ))}
          {values.length > 12 && (
            <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[11px] text-slate-400">
              +{values.length - 12} more
            </span>
          )}
        </div>
      )}

      {/* Dropdown Panel */}
      {open && (
        <div
          role="listbox"
          onKeyDown={handleKeyDown}
          className="absolute left-0 z-50 mt-1.5 w-[min(92vw,440px)] rounded-xl border border-slate-700 bg-slate-950/98 shadow-2xl backdrop-blur-md"
        >
          {/* Search + Refresh */}
          <div className="flex items-center gap-2 border-b border-slate-800 p-2.5">
            <input
              ref={searchInputRef}
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search symbol, name, base/quote currency, venue..."
              className="w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-100 placeholder:text-slate-500 focus:border-cyan-400 focus:outline-none"
            />
            <button
              type="button"
              title="Refresh market registry"
              onClick={() => {
                clearMarketRegistryCache();
                void loadRegistry(true);
              }}
              className="shrink-0 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-300 hover:border-cyan-500/60 hover:text-cyan-300"
            >
              {loading ? "..." : "↻"}
            </button>
          </div>

          {/* Presets in multi mode */}
          {mode === "multi" && showPresets && (
            <div className="flex flex-wrap gap-1 border-b border-slate-800 bg-slate-900/50 px-2.5 py-1.5">
              {(
                [
                  { id: "ALL_MARKETS", label: "ALL MARKETS" },
                  { id: "ALL_FOREX", label: "ALL FOREX" },
                  { id: "ALL_CRYPTO", label: "ALL CRYPTO" },
                  { id: "SELECTED_MARKETS", label: "SELECTED" },
                ] as const
              ).map((p) => (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => handlePresetClick(p.id)}
                  className={`rounded px-2 py-0.5 text-[10px] font-semibold transition ${
                    preset === p.id
                      ? "bg-cyan-500/20 text-cyan-200 border border-cyan-500/40"
                      : "bg-slate-800 text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {p.label}
                </button>
              ))}
            </div>
          )}

          {/* Multi-select quick actions */}
          {mode === "multi" && (
            <div className="flex flex-wrap items-center gap-1 border-b border-slate-800 px-2.5 py-1.5 text-[10px]">
              <button
                type="button"
                onClick={() => void handleQuickAction("SELECT_ALL")}
                className="rounded bg-slate-800 px-2 py-0.5 text-slate-200 hover:bg-slate-700"
              >
                Select All
              </button>
              <button
                type="button"
                onClick={() => void handleQuickAction("CLEAR_ALL")}
                className="rounded bg-slate-800 px-2 py-0.5 text-slate-300 hover:bg-slate-700"
              >
                Clear All
              </button>
              <button
                type="button"
                onClick={() => void handleQuickAction("SELECT_FOREX")}
                className="rounded bg-slate-800 px-2 py-0.5 text-emerald-300 hover:bg-slate-700"
              >
                Select Forex
              </button>
              <button
                type="button"
                onClick={() => void handleQuickAction("SELECT_CRYPTO")}
                className="rounded bg-slate-800 px-2 py-0.5 text-cyan-300 hover:bg-slate-700"
              >
                Select Crypto
              </button>
            </div>
          )}

          {/* Category filter pills */}
          <div className="flex flex-wrap gap-1 border-b border-slate-800 px-2.5 py-1.5">
            {CATEGORY_TABS.map((t) => (
              <button
                key={t.id}
                type="button"
                onClick={() => {
                  setCategory(t.id);
                  setLimit(80);
                }}
                className={`rounded px-2 py-0.5 text-[10px] font-medium transition ${
                  category === t.id
                    ? "bg-cyan-500/20 text-cyan-200 border border-cyan-500/40"
                    : "bg-slate-900 text-slate-400 hover:text-slate-200"
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>

          {/* Broker & Exchange filters */}
          {(data?.brokers?.length || data?.exchanges?.length) ? (
            <div className="flex items-center gap-2 border-b border-slate-800 px-2.5 py-1.5 text-[11px]">
              <select
                aria-label="Filter by broker"
                value={brokerFilter}
                onChange={(e) => setBrokerFilter(e.target.value)}
                className="w-1/2 rounded border border-slate-700 bg-slate-900 px-2 py-1 text-[11px] text-slate-200"
              >
                <option value="ALL">All Brokers</option>
                {(data?.brokers ?? []).map((b) => (
                  <option key={b} value={b}>
                    {b}
                  </option>
                ))}
              </select>
              <select
                aria-label="Filter by exchange"
                value={exchangeFilter}
                onChange={(e) => setExchangeFilter(e.target.value)}
                className="w-1/2 rounded border border-slate-700 bg-slate-900 px-2 py-1 text-[11px] text-slate-200"
              >
                <option value="ALL">All Exchanges</option>
                {(data?.exchanges ?? []).map((ex) => (
                  <option key={ex} value={ex}>
                    {ex}
                  </option>
                ))}
              </select>
            </div>
          ) : null}

          {/* Stale warning / Error */}
          {data?.stale_warning && (
            <div className="border-b border-amber-500/30 bg-amber-500/10 px-3 py-1.5 text-[11px] text-amber-300">
              {data.stale_warning}
            </div>
          )}
          {error && (
            <div className="border-b border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
              {error}
            </div>
          )}

          {/* List body */}
          <div className="max-h-72 overflow-y-auto p-1.5">
            {loading && instruments.length === 0 ? (
              <div className="py-8 text-center text-xs text-slate-400">
                Loading authoritative market registry...
              </div>
            ) : instruments.length === 0 ? (
              <div className="py-8 text-center text-xs text-slate-500">
                No matching instruments found in registry.
              </div>
            ) : (
              grouped.map((group) => (
                <div key={group.category} className="mb-2 last:mb-0">
                  <div className="sticky top-0 z-10 bg-slate-950/95 px-2 py-1 text-[10px] font-bold tracking-wider text-slate-400">
                    {group.label} ({group.items.length})
                  </div>
                  {group.items.map((item) => {
                    const isSelected =
                      mode === "single"
                        ? value.toUpperCase() === item.symbol.toUpperCase()
                        : selectedSet.has(item.symbol.toUpperCase());
                    const blocked = executableOnly && !item.execution_available;
                    return (
                      <button
                        key={item.instrument_id}
                        type="button"
                        disabled={blocked}
                        onClick={() =>
                          mode === "single" ? handleSelectSingle(item) : handleToggleMulti(item)
                        }
                        className={`flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left transition ${
                          blocked
                            ? "cursor-not-allowed opacity-45"
                            : isSelected
                            ? "bg-cyan-500/15 text-cyan-100 border border-cyan-500/40"
                            : "hover:bg-slate-800/80 text-slate-200"
                        }`}
                      >
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-2">
                            {mode === "multi" && (
                              <span
                                className={`inline-flex h-3.5 w-3.5 items-center justify-center rounded border text-[9px] ${
                                  isSelected
                                    ? "border-cyan-400 bg-cyan-500/30 text-cyan-200"
                                    : "border-slate-600 text-transparent"
                                }`}
                              >
                                ✓
                              </span>
                            )}
                            <span className="font-mono text-xs font-bold text-slate-100">
                              {item.symbol}
                            </span>
                            <span className="truncate text-[11px] text-slate-400">
                              {item.display_name}
                            </span>
                          </div>
                          <div className="mt-0.5 flex items-center gap-1.5 text-[10px] text-slate-400">
                            <span>{item.market_type}</span>
                            <span>·</span>
                            <span className="truncate">{item.venue}</span>
                          </div>
                        </div>
                        <span
                          className={`shrink-0 rounded border px-1.5 py-0.5 text-[9px] font-semibold ${statusBadgeClass(
                            item.trading_status
                          )}`}
                        >
                          {item.trading_status.replace("_", " ")}
                        </span>
                      </button>
                    );
                  })}
                </div>
              ))
            )}

            {data && instruments.length < data.total && (
              <button
                type="button"
                onClick={() => setLimit((prev) => prev + 80)}
                className="mt-1 w-full rounded-lg border border-slate-800 bg-slate-900 py-1.5 text-[11px] text-cyan-300 hover:bg-slate-800"
              >
                Load more ({instruments.length} of {data.total.toLocaleString()})
              </button>
            )}
          </div>

          {/* Footer metadata */}
          {data && (
            <div className="flex items-center justify-between border-t border-slate-800 px-3 py-1.5 text-[10px] text-slate-500">
              <span>
                Showing {instruments.length} / {data.total.toLocaleString()} (Total:{" "}
                {data.registry_total.toLocaleString()})
              </span>
              <span>
                {data.mt5_connected ? `MT5: ${data.broker_name}` : "MT5: Disconnected"}
              </span>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
