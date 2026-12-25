"use client";

import { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { GlobalMarketSelector } from "@/components/GlobalMarketSelector";
import { StatusBadge } from "@/components/StatusBadge";
import { TerminalShell } from "@/components/TerminalShell";
import { getApiBaseUrl } from "@/lib/api";
import { usePageMarketSelection } from "@/lib/marketRegistry";
import { useSystemStatus } from "@/lib/useSystemStatus";

interface OrderFlowResponse {
  summary: {
    symbol: string;
    timeframe: string;
    data_provenance: string;
    missing_information: string[];
    aggressor_flow: {
      aggressive_buy_volume: number;
      aggressive_sell_volume: number;
      unclassified_volume: number;
      total_classified_volume: number;
      buy_sell_ratio: number | null;
      pressure_state: string;
      data_provenance: string;
    };
    volume_delta: {
      net_delta: number;
      delta_pct: number;
      volume_unit: string;
    };
    cvd: {
      current_cvd: number;
      cvd_slope: number;
      price_cvd_relationship: string;
      series: Array<{ timestamp_utc: string; delta: number; cvd: number; close: number }>;
    };
    volume_profile: {
      poc: number | null;
      vah: number | null;
      val: number | null;
      total_volume: number;
      data_provenance: string;
      levels: Array<{
        price_level: number;
        total_volume: number;
        delta: number;
        in_value_area: boolean;
      }>;
    } | null;
    dom_imbalance: {
      available: boolean;
      total_bid_depth: number;
      total_ask_depth: number;
      bid_ask_ratio: number | null;
      imbalance_pct: number;
      data_provenance: string;
      note: string;
    };
  };
  footprints: Array<{
    event_timestamp_utc: string;
    net_delta: number;
    total_volume: number;
    stacked_imbalance_count: number;
    data_provenance: string;
    levels: Array<{
      price_level: number;
      buy_volume: number;
      sell_volume: number;
      delta: number;
    }>;
  }>;
  absorption: Array<{ price_level: number; direction: string; status: string; evidence: string }>;
  divergence: Array<{ divergence_type: string; price_swing_1: number; price_swing_2: number }>;
  liquidity_walls: Array<{ side: string; price_level: number; size: number }>;
  spoofing_heuristics: Array<{ price_level: number; heuristic_score: number; evidence: string }>;
}

export default function OrderFlowPage() {
  const { data: statusData, error: statusError } = useSystemStatus();
  const [symbol, setSymbol] = usePageMarketSelection("order_flow");
  const [timeframe, setTimeframe] = useState<string>("M15");
  const [data, setData] = useState<OrderFlowResponse | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  const loadOrderFlow = useCallback(async () => {
    try {
      setLoadError(null);
      const res = await fetch(
        `${getApiBaseUrl()}/api/v1/order-flow/overview/${encodeURIComponent(symbol)}?timeframe=${timeframe}&count=120`,
        { cache: "no-store" }
      );
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      setData((await res.json()) as OrderFlowResponse);
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : "Failed to load order flow");
    }
  }, [symbol, timeframe]);

  useEffect(() => {
    void loadOrderFlow();
  }, [loadOrderFlow]);

  const s = data?.summary;

  return (
    <TerminalShell statusData={statusData} backendError={statusError}>
      <div className="space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-800/80 pb-4">
          <div>
            <h1 className="text-lg font-semibold tracking-tight text-slate-100">
              Buyer/Seller Intelligence & Order Flow (M07 + M08)
            </h1>
            <p className="text-xs text-slate-400">
              Aggressor Flow • Volume Delta & CVD • Volume Profile (POC/VAH/VAL) • Footprint •
              Absorption • Broker DOM
            </p>
          </div>
          <div className="flex items-center gap-2">
            <GlobalMarketSelector
              mode="single"
              value={symbol}
              onChange={(sym) => setSymbol(sym)}
              compact
              className="w-44"
              testId="orderflow-market-selector"
            />
            <select
              value={timeframe}
              onChange={(e) => setTimeframe(e.target.value)}
              className="rounded border border-slate-700 bg-[#090d16] px-2.5 py-1.5 font-mono text-xs text-slate-200"
            >
              {["M1", "M5", "M15", "M30", "H1", "H4", "D1"].map((tf) => (
                <option key={tf} value={tf}>
                  {tf}
                </option>
              ))}
            </select>
            <button
              type="button"
              onClick={() => void loadOrderFlow()}
              className="inline-flex items-center gap-1.5 rounded border border-slate-700 bg-slate-900 px-3 py-1.5 font-mono text-xs text-slate-200"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </button>
          </div>
        </div>

        {loadError && (
          <div className="rounded border border-rose-500/40 bg-rose-500/10 p-3 font-mono text-xs text-rose-200">
            {loadError}
          </div>
        )}

        {/* A. Buyer/Seller + G. Data Provenance */}
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4 font-mono text-xs tabular-nums">
          <div className="rounded border border-slate-800 bg-[#0d131f] p-4">
            <div className="flex items-center justify-between">
              <span className="text-[11px] text-slate-400">BUY / SELL PRESSURE</span>
              <StatusBadge status={s?.aggressor_flow.pressure_state ?? "UNAVAILABLE"} />
            </div>
            <p className="mt-2 text-lg font-semibold text-slate-100">
              {s?.aggressor_flow.aggressive_buy_volume ?? 0} /{" "}
              {s?.aggressor_flow.aggressive_sell_volume ?? 0}
            </p>
            <p className="mt-1 text-[11px] text-slate-400">
              Ratio: {s?.aggressor_flow.buy_sell_ratio ?? "--"} • Unclassified:{" "}
              {s?.aggressor_flow.unclassified_volume ?? 0}
            </p>
          </div>

          <div className="rounded border border-slate-800 bg-[#0d131f] p-4">
            <span className="text-[11px] text-slate-400">DELTA & CVD</span>
            <p className="mt-2 text-lg font-semibold text-cyan-300">
              {s?.volume_delta.net_delta ?? 0} / {s?.cvd.current_cvd ?? 0}
            </p>
            <p className="mt-1 text-[11px] text-slate-400">
              {s?.cvd.price_cvd_relationship ?? "NEUTRAL"}
            </p>
          </div>

          <div className="rounded border border-slate-800 bg-[#0d131f] p-4">
            <span className="text-[11px] text-slate-400">POC / VAH / VAL</span>
            <p className="mt-2 text-sm font-semibold text-slate-100">
              {s?.volume_profile?.poc ?? "--"}
            </p>
            <p className="mt-1 text-[11px] text-slate-400">
              VAH: {s?.volume_profile?.vah ?? "--"} • VAL: {s?.volume_profile?.val ?? "--"}
            </p>
          </div>

          <div className="rounded border border-slate-800 bg-[#0d131f] p-4">
            <div className="flex items-center justify-between">
              <span className="text-[11px] text-slate-400">PROVENANCE & DOM</span>
              <StatusBadge status={s?.data_provenance ?? "UNAVAILABLE"} />
            </div>
            <p className="mt-2 text-sm font-semibold text-slate-100">
              DOM: {s?.dom_imbalance.available ? "BROKER_DOM" : "UNAVAILABLE"}
            </p>
            <p className="mt-1 truncate text-[11px] text-amber-300">
              {s?.missing_information[0] ?? "Estimated tick flow active"}
            </p>
          </div>
        </div>

        {/* Footprint, Absorption/Divergence & DOM */}
        <div className="grid gap-4 lg:grid-cols-3 font-mono text-xs">
          <div className="rounded border border-slate-800 bg-[#0d131f] p-4">
            <h2 className="font-semibold uppercase text-slate-300">
              Footprint Bars (ESTIMATED)
            </h2>
            <div className="mt-3 max-h-56 space-y-2 overflow-auto">
              {(data?.footprints ?? []).slice(-6).map((fp) => (
                <div key={fp.event_timestamp_utc} className="rounded bg-[#090d16] p-2.5">
                  <div className="flex justify-between text-slate-300">
                    <span>{fp.event_timestamp_utc}</span>
                    <span>Delta: {fp.net_delta}</span>
                  </div>
                  <p className="mt-1 text-[11px] text-slate-400">
                    Vol: {fp.total_volume} • Stacked Imb: {fp.stacked_imbalance_count} •{" "}
                    {fp.data_provenance}
                  </p>
                </div>
              ))}
              {(data?.footprints.length ?? 0) === 0 && (
                <p className="text-slate-500">No footprint bars available.</p>
              )}
            </div>
          </div>

          <div className="rounded border border-slate-800 bg-[#0d131f] p-4">
            <h2 className="font-semibold uppercase text-slate-300">
              Absorption & Delta Divergence
            </h2>
            <div className="mt-3 space-y-2">
              <p className="text-[11px] text-slate-400">
                Absorption events: {data?.absorption.length ?? 0} • Divergences:{" "}
                {data?.divergence.length ?? 0}
              </p>
              {(data?.absorption ?? []).slice(-3).map((a, idx) => (
                <div key={idx} className="rounded bg-[#090d16] p-2 text-[11px] text-slate-300">
                  {a.status} ({a.direction}) @ {a.price_level}
                </div>
              ))}
              {(data?.divergence ?? []).slice(-3).map((d, idx) => (
                <div key={idx} className="rounded bg-[#090d16] p-2 text-[11px] text-cyan-300">
                  {d.divergence_type}: {d.price_swing_1} → {d.price_swing_2}
                </div>
              ))}
            </div>
          </div>

          <div className="rounded border border-slate-800 bg-[#0d131f] p-4">
            <h2 className="font-semibold uppercase text-slate-300">Broker DOM & Walls</h2>
            <div className="mt-3 space-y-2 text-[11px]">
              {s?.dom_imbalance.available ? (
                <>
                  <p className="text-slate-200">
                    Bid Depth: {s.dom_imbalance.total_bid_depth} • Ask Depth:{" "}
                    {s.dom_imbalance.total_ask_depth}
                  </p>
                  <p className="text-cyan-300">
                    Imbalance: {s.dom_imbalance.imbalance_pct}% • Walls:{" "}
                    {data?.liquidity_walls.length ?? 0}
                  </p>
                </>
              ) : (
                <p className="rounded bg-[#090d16] p-2.5 text-amber-300">
                  {s?.dom_imbalance.note || "DOM unavailable for this symbol."}
                </p>
              )}
            </div>
          </div>
        </div>
      </div>
    </TerminalShell>
  );
}
