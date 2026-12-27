"use client";

import React, { useCallback, useEffect, useState } from "react";
import { RefreshCw, TrendingUp, TrendingDown, ShieldAlert, Activity } from "lucide-react";

interface StageBSignal {
  venue_key: string;
  exchange: string;
  symbol: string;
  timeframe: string;
  candle_count: number;
  last_close: number;
  winning_strategy: string;
  direction: "BUY" | "SELL" | "WAIT";
  entry_price: number | null;
  stop_loss: number | null;
  take_profit_1: number | null;
  take_profit_2: number | null;
  planned_net_rr: number | null;
  score: number;
  rsi14: number | null;
  adx14: number | null;
  rvol20: number | null;
  trend_structure: string | null;
  qualification_status: string;
  blocking_reason: string;
  analyzed_at_utc: string;
  quote_ms: number;
  expiry_ms: number;
  cost_bps: number;
  last_candle_ts_ms: number;
}

interface StageBPayload {
  analyzer_version: string;
  timeframe: string;
  crypto_only: boolean;
  summary: {
    markets_analyzed: number;
    buy_research_signals: number;
    sell_research_signals: number;
    wait_decisions: number;
    qualified_manual_opportunities: number;
    rejection_breakdown: Record<string, number>;
  };
  top_buy: StageBSignal[];
  top_sell: StageBSignal[];
}

interface FullScanStatus {
  category?: string;
  status?: string;
  current_batch?: number;
  total_batches?: number;
  total_eligible?: number;
  cursor_index?: number;
  progress_pct?: number;
  markets_per_sec?: number;
}

function fmtPrice(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return "--";
  return String(v);
}

export function MultiExchangeStageBPanel({ baseUrl }: { baseUrl: string }) {
  const [data, setData] = useState<StageBPayload | null>(null);
  const [scanStatus, setScanStatus] = useState<FullScanStatus | null>(null);
  const [loading, setLoading] = useState(false);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [lastRunMsg, setLastRunMsg] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [sigRes, fsRes] = await Promise.all([
        fetch(`${baseUrl}/api/v1/universal/stage-b/signals?limit=20&crypto_only=true&timeframe=H1`),
        fetch(`${baseUrl}/api/v1/universal/full-scan/status`),
      ]);
      if (!sigRes.ok) throw new Error(`stage-b/signals HTTP ${sigRes.status}`);
      setData(await sigRes.json());
      if (fsRes.ok) setScanStatus(await fsRes.json());
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load Stage B signals");
    } finally {
      setLoading(false);
    }
  }, [baseUrl]);

  useEffect(() => {
    void loadData();
    const id = window.setInterval(() => void loadData(), 30000);
    const expiry = window.setInterval(() => {
      const active = (row: StageBSignal) => row.expiry_ms > Date.now();
      setData(old => old && [...old.top_buy, ...old.top_sell].some(row => !active(row)) ? null : old);
    }, 1000);
    return () => { window.clearInterval(id); window.clearInterval(expiry); };
  }, [loadData]);

  const runStageBScan = async () => {
    setRunning(true);
    setError(null);
    setLastRunMsg(null);
    try {
      const res = await fetch(`${baseUrl}/api/v1/universal/stage-b/run?timeframe=H1`, {
        method: "POST",
      });
      if (!res.ok) throw new Error(`stage-b/run HTTP ${res.status}`);
      const r = await res.json();
      setLastRunMsg(
        `Analyzed ${r.markets_analyzed} contracts in ${r.elapsed_ms} ms (${r.buy_research_signals} BUY, ${r.sell_research_signals} SELL, ${r.wait_decisions} WAIT).`
      );
      await loadData();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Stage B scan failed");
    } finally {
      setRunning(false);
    }
  };

  const s = data?.summary;

  return (
    <div
      className="rounded border border-emerald-500/35 bg-[#0b101b] p-3"
      data-testid="multi-exchange-stage-b-panel"
    >
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-2">
        <div className="flex items-center gap-2">
          <Activity className="h-4 w-4 text-emerald-400" />
          <span className="text-xs font-bold uppercase tracking-wider text-emerald-300">
            Canonical Multi-Exchange Crypto F&amp;O Stage B Scanner (H1 • TradFi Excluded)
          </span>
          <span className="rounded border border-amber-500/40 bg-amber-500/10 px-1.5 py-0.5 text-[10px] font-semibold text-amber-300">
            RESEARCH_ONLY • SHADOW
          </span>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => void runStageBScan()}
            disabled={running}
            className="flex items-center gap-1 rounded border border-emerald-500/50 bg-emerald-500/20 px-2.5 py-1 text-[11px] font-semibold text-emerald-200 hover:bg-emerald-500/30 disabled:opacity-50"
          >
            <RefreshCw className={`h-3 w-3 ${running ? "animate-spin" : ""}`} />
            {running ? "Analyzing..." : "Scan & Analyze Multi-Exchange"}
          </button>
        </div>
      </div>

      {lastRunMsg && (
        <div className="mb-2 rounded border border-emerald-500/30 bg-emerald-500/10 px-2 py-1 text-[11px] text-emerald-200">
          {lastRunMsg}
        </div>
      )}
      {error && (
        <div className="mb-2 rounded border border-rose-500/40 bg-rose-500/10 px-2 py-1 text-[11px] text-rose-200">
          {error}
        </div>
      )}

      {/* Live authoritative counters */}
      <div className="mb-3 grid grid-cols-2 gap-2 md:grid-cols-6">
        <div className="rounded border border-slate-800 bg-slate-950/60 p-2">
          <div className="text-[10px] text-slate-400">Markets Analyzed</div>
          <div className="text-sm font-bold text-slate-100">{s?.markets_analyzed ?? 0}</div>
        </div>
        <div className="rounded border border-emerald-900/60 bg-emerald-950/20 p-2">
          <div className="text-[10px] text-emerald-400">BUY Research</div>
          <div className="text-sm font-bold text-emerald-300">{s?.buy_research_signals ?? 0}</div>
        </div>
        <div className="rounded border border-rose-900/60 bg-rose-950/20 p-2">
          <div className="text-[10px] text-rose-400">SELL Research</div>
          <div className="text-sm font-bold text-rose-300">{s?.sell_research_signals ?? 0}</div>
        </div>
        <div className="rounded border border-slate-800 bg-slate-950/60 p-2">
          <div className="text-[10px] text-slate-400">WAIT</div>
          <div className="text-sm font-bold text-slate-300">{s?.wait_decisions ?? 0}</div>
        </div>
        <div className="rounded border border-amber-900/60 bg-amber-950/20 p-2">
          <div className="text-[10px] text-amber-400">Qualified Manual</div>
          <div className="text-sm font-bold text-amber-300">
            {s?.qualified_manual_opportunities ?? 0}
          </div>
        </div>
        <div className="rounded border border-slate-800 bg-slate-950/60 p-2">
          <div className="text-[10px] text-slate-400">Availability checks</div>
          <div className="text-sm font-bold text-cyan-300">
            {scanStatus?.cursor_index ?? 0} / {scanStatus?.total_eligible ?? 0}
          </div>
        </div>
      </div>

      {/* Top Crypto BUY & SELL Tables */}
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
        <div>
          <div className="mb-1 flex items-center gap-1 text-[11px] font-bold text-emerald-300">
            <TrendingUp className="h-3.5 w-3.5" /> Top Pure Crypto BUY Setups (Research-Only • Net R:R &ge; 1.80)
          </div>
          <div className="max-h-56 overflow-auto rounded border border-slate-800">
            <table className="w-full text-left text-[10px]">
              <thead className="bg-slate-900 text-slate-400">
                <tr>
                  <th className="p-1.5">Contract</th>
                  <th className="p-1.5">Strategy</th>
                  <th className="p-1.5">Entry</th>
                  <th className="p-1.5">SL / TP1 / TP2</th>
                  <th className="p-1.5">Net R:R</th>
                  <th className="p-1.5">Score (points)</th>
                </tr>
              </thead>
              <tbody>
                {(data?.top_buy ?? []).slice(0, 8).map((r) => (
                  <tr key={r.venue_key} className="border-t border-slate-800/60 text-slate-200">
                    <td className="p-1.5 font-semibold text-emerald-200">
                      {r.venue_key} {r.timeframe}
                      <details className="font-normal text-slate-300">
                        <summary>Research only</summary>
                        <div>Bar open {new Date(r.last_candle_ts_ms).toISOString()}</div>
                        <div>Quote {new Date(r.quote_ms).toISOString()}</div>
                        <div>Analysis {r.analyzed_at_utc}</div>
                        <div>Expires {new Date(r.expiry_ms).toISOString()}</div>
                        <div>Estimated cost {r.cost_bps.toFixed(2)} bps</div>
                        <div>Probability unavailable. Independent calibration pending.</div>
                        <div>{r.blocking_reason}</div>
                      </details>
                    </td>
                    <td className="p-1.5 text-slate-400">{r.winning_strategy}</td>
                    <td className="p-1.5">{fmtPrice(r.entry_price)}</td>
                    <td className="p-1.5">
                      {fmtPrice(r.stop_loss)} / {fmtPrice(r.take_profit_1)} / {fmtPrice(r.take_profit_2)}
                    </td>
                    <td className="p-1.5 font-semibold text-emerald-300">
                      {r.planned_net_rr?.toFixed(2) ?? "--"}
                    </td>
                    <td className="p-1.5">{r.score.toFixed(1)}</td>
                  </tr>
                ))}
                {!loading && (data?.top_buy?.length ?? 0) === 0 && (
                  <tr>
                    <td colSpan={6} className="p-2 text-center text-slate-500">
                      No pure Crypto BUY research signals triggered.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>

        <div>
          <div className="mb-1 flex items-center gap-1 text-[11px] font-bold text-rose-300">
            <TrendingDown className="h-3.5 w-3.5" /> Top Pure Crypto SELL Setups (Research-Only • Net R:R &ge; 1.80)
          </div>
          <div className="max-h-56 overflow-auto rounded border border-slate-800">
            <table className="w-full text-left text-[10px]">
              <thead className="bg-slate-900 text-slate-400">
                <tr>
                  <th className="p-1.5">Contract</th>
                  <th className="p-1.5">Strategy</th>
                  <th className="p-1.5">Entry</th>
                  <th className="p-1.5">SL / TP1 / TP2</th>
                  <th className="p-1.5">Net R:R</th>
                  <th className="p-1.5">Score (points)</th>
                </tr>
              </thead>
              <tbody>
                {(data?.top_sell ?? []).slice(0, 8).map((r) => (
                  <tr key={r.venue_key} className="border-t border-slate-800/60 text-slate-200">
                    <td className="p-1.5 font-semibold text-rose-200">
                      {r.venue_key} {r.timeframe}
                      <details className="font-normal text-slate-300">
                        <summary>Research only</summary>
                        <div>Bar open {new Date(r.last_candle_ts_ms).toISOString()}</div>
                        <div>Quote {new Date(r.quote_ms).toISOString()}</div>
                        <div>Analysis {r.analyzed_at_utc}</div>
                        <div>Expires {new Date(r.expiry_ms).toISOString()}</div>
                        <div>Estimated cost {r.cost_bps.toFixed(2)} bps</div>
                        <div>Probability unavailable. Independent calibration pending.</div>
                        <div>{r.blocking_reason}</div>
                      </details>
                    </td>
                    <td className="p-1.5 text-slate-400">{r.winning_strategy}</td>
                    <td className="p-1.5">{fmtPrice(r.entry_price)}</td>
                    <td className="p-1.5">
                      {fmtPrice(r.stop_loss)} / {fmtPrice(r.take_profit_1)} / {fmtPrice(r.take_profit_2)}
                    </td>
                    <td className="p-1.5 font-semibold text-rose-300">
                      {r.planned_net_rr?.toFixed(2) ?? "--"}
                    </td>
                    <td className="p-1.5">{r.score.toFixed(1)}</td>
                  </tr>
                ))}
                {!loading && (data?.top_sell?.length ?? 0) === 0 && (
                  <tr>
                    <td colSpan={6} className="p-2 text-center text-slate-500">
                      No pure Crypto SELL research signals triggered.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {/* Blocking reason transparency */}
      {s?.rejection_breakdown && Object.keys(s.rejection_breakdown).length > 0 && (
        <div className="mt-2 flex flex-wrap items-center gap-2 text-[10px] text-slate-400">
          <ShieldAlert className="h-3 w-3 text-amber-400" />
          <span>Blocking / Status Breakdown:</span>
          {Object.entries(s.rejection_breakdown).map(([k, v]) => (
            <span
              key={k}
              className="rounded border border-slate-700 bg-slate-900 px-1.5 py-0.5 text-slate-300"
            >
              {k}: <strong>{v}</strong>
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
