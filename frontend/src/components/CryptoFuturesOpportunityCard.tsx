"use client";

import Link from "next/link";
import { LineChart, Lock } from "lucide-react";

export interface UnifiedOpportunityCardData {
  rank?: number | null;
  signal_id?: string | null;
  symbol: string;
  category: string;
  market?: string;
  provider?: string;
  provider_label?: string;
  exchange?: string;
  contract_type?: string | null;
  source_mode?: string;
  adapter_capability?: string;
  qualification_status?: string;
  qualification_reasons?: string[];
  execution_eligible?: boolean;
  direction: string;
  signal_class: string;
  timeframe: string;
  score: number;
  selected_strategy: string;
  strategy_version?: string | null;
  strategy_validation_status?: string | null;
  entry_price?: number | null;
  entry_zone_low?: number | null;
  entry_zone_high?: number | null;
  stop_loss?: number | null;
  take_profit_1?: number | null;
  take_profit_2?: number | null;
  take_profit_3?: number | null;
  risk_reward?: number | null;
  risk_reward_tp2?: number | null;
  estimated_fee_bps?: number | null;
  estimated_slippage_bps?: number | null;
  estimated_funding_bps?: number | null;
  estimated_total_cost_bps?: number | null;
  estimated_total_cost_r?: number | null;
  expected_net_value?: number | null;
  expected_net_value_r?: number | null;
  current_price?: number | null;
  mark_price?: number | null;
  bid?: number | null;
  ask?: number | null;
  spread_bps?: number | null;
  spread_points?: number | null;
  market_data_timestamp_utc?: string | null;
  data_state?: string | null;
  signal_freshness_sec?: number;
  analysis_age_sec?: number | null;
  account_currency?: string;
  regime?: string;
  trend_direction?: string;
  ta_confirmation?: string;
  mtf_alignment?: string[];
  mtf_consensus?: Record<string, unknown>;
  historical_observed_win_rate_pct?: number | null;
  resolved_sample_size?: number | null;
  win_rate_ci_95_low?: number | null;
  win_rate_ci_95_high?: number | null;
  calibrated_probability?: number | null;
  calibration_status?: string | null;
  calibration_reason?: string | null;
  calibration_model_version?: string | null;
  calibration_sample_size?: number | null;
  quant_intelligence?: {
    meta_decision?: string;
    meta_reason?: string;
    calibrated_probability?: number | null;
    calibration_status?: string;
    expected_net_value_r?: number | null;
  };
  lifecycle_state?: string | null;
  outcome?: string | null;
  expiry_timestamp_utc?: string | null;
  signal_timestamp_utc?: string;
  reasons?: string[];
  conflicts?: string[];
  rejection_reasons?: string[];
  data_source?: string;
  rejected?: boolean;
}

function fmtPx(n: number | null | undefined, digits = 4): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "UNAVAILABLE";
  return n.toLocaleString(undefined, {
    minimumFractionDigits: 0,
    maximumFractionDigits: Math.abs(n) < 1 ? 6 : digits,
  });
}

function fmtTs(ts: string | null | undefined): string {
  if (!ts) return "UNAVAILABLE";
  return ts.slice(0, 19).replace("T", " ") + " UTC";
}

function statusPillClasses(status: string): string {
  if (status === "QUALIFIED_OPPORTUNITY") {
    return "border-emerald-500/50 bg-emerald-500/15 text-emerald-300";
  }
  if (status === "SHADOW_SIGNAL") {
    return "border-cyan-500/40 bg-cyan-500/15 text-cyan-200";
  }
  if (status === "REJECTED_CANDIDATE") {
    return "border-rose-500/50 bg-rose-500/15 text-rose-300";
  }
  if (status === "EXPIRED_SIGNAL" || status === "RESOLVED_SIGNAL") {
    return "border-slate-600 bg-slate-800/80 text-slate-300";
  }
  return "border-amber-500/40 bg-amber-500/15 text-amber-200";
}

function dirClasses(dir: string): string {
  if (dir === "LONG" || dir === "BUY") return "border-emerald-500/50 bg-emerald-500/20 text-emerald-300";
  if (dir === "SHORT" || dir === "SELL") return "border-rose-500/50 bg-rose-500/20 text-rose-300";
  return "border-amber-500/40 bg-amber-500/15 text-amber-200";
}

export function CryptoFuturesOpportunityCard({
  item,
  compact = false,
}: {
  item: UnifiedOpportunityCardData;
  compact?: boolean;
}) {
  const qStatus = item.qualification_status || (item.rejected ? "REJECTED_CANDIDATE" : "SHADOW_SIGNAL");
  const isQualified = qStatus === "QUALIFIED_OPPORTUNITY";
  const isCalibrated = item.calibration_status === "CALIBRATED" && item.calibrated_probability != null;
  const mtfOverall = String((item.mtf_consensus ?? {}).overall_alignment ?? (item.mtf_alignment?.join(" + ") || "UNAVAILABLE"));
  const metaDecision = item.quant_intelligence?.meta_decision ?? "NOT APPLICABLE";
  const allReasons = Array.from(new Set([...(item.rejection_reasons ?? []), ...(item.qualification_reasons ?? [])]));

  return (
    <div
      className={`rounded-lg border bg-[#090d16] p-3.5 font-mono text-[11px] ${
        isQualified
          ? "border-emerald-500/45"
          : qStatus === "REJECTED_CANDIDATE"
            ? "border-rose-500/35"
            : "border-cyan-500/25"
      }`}
    >
      {/* Identity Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800/80 pb-2.5">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-base font-bold text-slate-100">{item.symbol}</span>
          <span className={`rounded border px-2 py-0.5 text-[10px] font-bold ${dirClasses(item.direction)}`}>
            {item.direction}
          </span>
          <span className={`rounded border px-2 py-0.5 text-[10px] font-semibold ${statusPillClasses(qStatus)}`}>
            {qStatus === "QUALIFIED_OPPORTUNITY" ? "QUALIFIED" : qStatus.replace(/_/g, " ")}
          </span>
          <span className="rounded border border-violet-500/40 bg-violet-500/15 px-1.5 py-0.5 text-[10px] font-semibold text-violet-200">
            {item.source_mode || "SHADOW"}
          </span>
          <span className="rounded border border-amber-500/40 bg-amber-500/10 px-1.5 py-0.5 text-[10px] font-semibold text-amber-300">
            {item.adapter_capability || "DATA_ONLY"}
          </span>
          <span className="rounded border border-slate-700 bg-slate-900 px-1.5 py-0.5 text-[10px] text-cyan-300">
            {item.provider_label || "BINANCE_FUTURES"}
          </span>
          <span className="rounded border border-slate-800 bg-slate-900 px-1.5 py-0.5 text-[10px] text-slate-300">
            {item.contract_type || "USDⓈ-M USDT PERPETUAL"}
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Link
            href={`/charts?symbol=${encodeURIComponent(item.symbol)}&provider=binance_futures_public&market=CRYPTO_FUTURES&timeframe=${encodeURIComponent(item.timeframe || "M15")}&loadPatterns=1`}
            className="flex items-center gap-1 rounded border border-cyan-500/40 bg-cyan-500/15 px-2 py-1 text-[10px] text-cyan-200 hover:bg-cyan-500/25"
          >
            <LineChart className="h-3 w-3" />
            Chart
          </Link>
          <button
            type="button"
            disabled
            className="flex cursor-not-allowed items-center gap-1 rounded border border-slate-700 bg-slate-900/90 px-2 py-1 text-[10px] text-slate-500"
            title="Execution is disabled: SHADOW / DATA_ONLY mode (MT5 routing blocked)"
          >
            <Lock className="h-3 w-3" />
            EXECUTION DISABLED ({item.adapter_capability || "DATA_ONLY"})
          </button>
        </div>
      </div>

      {/* 4 Structured Sections (§6) */}
      <div className={`mt-3 grid gap-3 ${compact ? "md:grid-cols-2" : "md:grid-cols-2 xl:grid-cols-4"}`}>
        {/* MARKET INFORMATION */}
        <div className="space-y-1 rounded border border-slate-800/80 bg-[#0b101b] p-2.5">
          <div className="mb-1 text-[10px] font-bold uppercase tracking-wider text-slate-400">Market Information</div>
          <div>Symbol: <span className="text-slate-100">{item.symbol}</span></div>
          <div>Exchange: <span className="text-slate-200">{item.exchange || "Binance"}</span></div>
          <div>Market Type: <span className="text-cyan-300">{item.market || "CRYPTO_FUTURES"}</span></div>
          <div>Contract: <span className="text-slate-200">{item.contract_type || "USDⓈ-M USDT PERPETUAL"}</span></div>
          <div>Current / Mark: <span className="tabular-nums text-slate-100">{fmtPx(item.current_price)}</span> / <span className="tabular-nums text-slate-300">{fmtPx(item.mark_price)}</span></div>
          <div>Bid / Ask: <span className="tabular-nums text-emerald-300">{fmtPx(item.bid)}</span> / <span className="tabular-nums text-rose-300">{fmtPx(item.ask)}</span></div>
          <div>Spread: <span className="tabular-nums text-slate-200">{item.spread_bps != null ? `${item.spread_bps.toFixed(2)} bps` : "UNAVAILABLE"}</span></div>
          <div>Data State: <span className={item.data_state === "LIVE" ? "font-semibold text-emerald-400" : "font-semibold text-amber-300"}>{item.data_state || "UNAVAILABLE"}</span></div>
          <div>Freshness: <span className="tabular-nums text-slate-200">{item.signal_freshness_sec != null ? `${item.signal_freshness_sec.toFixed(1)}s` : "UNAVAILABLE"}</span></div>
          <div className="text-[10px] text-slate-400">Quote TS: {fmtTs(item.market_data_timestamp_utc)}</div>
        </div>

        {/* SIGNAL INFORMATION */}
        <div className="space-y-1 rounded border border-slate-800/80 bg-[#0b101b] p-2.5">
          <div className="mb-1 text-[10px] font-bold uppercase tracking-wider text-slate-400">Signal Information</div>
          <div>Signal ID: <span className="select-all text-cyan-300">{item.signal_id || "UNAVAILABLE"}</span></div>
          <div>Direction: <span className="font-semibold text-slate-100">{item.direction}</span></div>
          <div>Strategy: <span className="text-slate-200">{item.selected_strategy}</span></div>
          <div>Version: <span className="text-slate-300">{item.strategy_version || "UNAVAILABLE"}</span></div>
          <div>Timeframe: <span className="text-slate-200">{item.timeframe}</span></div>
          <div>Lifecycle: <span className="text-cyan-200">{item.lifecycle_state || "UNAVAILABLE"}</span></div>
          <div>Outcome: <span className="text-slate-200">{item.outcome || "UNRESOLVED"}</span></div>
          <div className="text-[10px] text-slate-400">Generated: {fmtTs(item.signal_timestamp_utc)}</div>
          <div className="text-[10px] text-slate-400">Expires: {fmtTs(item.expiry_timestamp_utc)}</div>
        </div>

        {/* ENTRY & EXIT INFORMATION */}
        <div className="space-y-1 rounded border border-slate-800/80 bg-[#0b101b] p-2.5">
          <div className="mb-1 text-[10px] font-bold uppercase tracking-wider text-slate-400">Entry &amp; Exit / Costs</div>
          <div>Entry Price: <span className="tabular-nums font-semibold text-slate-100">{fmtPx(item.entry_price)}</span></div>
          <div>Entry Zone: <span className="tabular-nums text-slate-300">{item.entry_zone_low != null && item.entry_zone_high != null ? `${fmtPx(item.entry_zone_low)} – ${fmtPx(item.entry_zone_high)}` : "UNAVAILABLE"}</span></div>
          <div>Stop Loss: <span className="tabular-nums font-semibold text-rose-300">{fmtPx(item.stop_loss)}</span></div>
          <div>Take Profit 1: <span className="tabular-nums font-semibold text-emerald-300">{fmtPx(item.take_profit_1)}</span></div>
          <div>Take Profit 2: <span className="tabular-nums font-semibold text-emerald-300">{fmtPx(item.take_profit_2)}</span></div>
          <div>R:R (TP1 / TP2): <span className="tabular-nums text-cyan-300">{item.risk_reward != null ? `1:${item.risk_reward}` : "UNAVAILABLE"}</span> / <span className="tabular-nums text-slate-300">{item.risk_reward_tp2 != null ? `1:${item.risk_reward_tp2}` : "UNAVAILABLE"}</span></div>
          <div>Est. Fees / Slip: <span className="tabular-nums text-slate-300">{item.estimated_fee_bps != null ? `${item.estimated_fee_bps} bps` : "UNAVAILABLE"} / {item.estimated_slippage_bps != null ? `${item.estimated_slippage_bps} bps` : "UNAVAILABLE"}</span></div>
          <div>Est. Funding: <span className="tabular-nums text-slate-300">{item.estimated_funding_bps != null ? `${item.estimated_funding_bps} bps` : "UNAVAILABLE"}</span></div>
          <div>Total Cost: <span className="tabular-nums text-amber-200">{item.estimated_total_cost_bps != null ? `${item.estimated_total_cost_bps} bps` : "UNAVAILABLE"}{item.estimated_total_cost_r != null ? ` (${item.estimated_total_cost_r}R)` : ""}</span></div>
          <div>Expected Net Value: <span className={`tabular-nums font-semibold ${item.expected_net_value_r == null ? "text-amber-300" : item.expected_net_value_r > 0 ? "text-emerald-400" : "text-rose-400"}`}>{item.expected_net_value_r != null ? `${item.expected_net_value_r}R` : "UNAVAILABLE"}</span></div>
        </div>

        {/* INTELLIGENCE INFORMATION */}
        <div className="space-y-1 rounded border border-slate-800/80 bg-[#0b101b] p-2.5">
          <div className="mb-1 text-[10px] font-bold uppercase tracking-wider text-slate-400">Intelligence &amp; Calibration</div>
          <div>Regime: <span className="text-violet-300">{item.regime || "UNAVAILABLE"}</span> | Trend: <span className="text-slate-200">{item.trend_direction || "UNAVAILABLE"}</span></div>
          <div>TA Agreement: <span className="text-slate-300">{item.ta_confirmation || "UNAVAILABLE"}</span></div>
          <div>MTF Alignment: <span className="text-cyan-300">{mtfOverall}</span></div>
          <div>Validation: <span className={item.strategy_validation_status === "VALIDATED_OOS" ? "text-emerald-400" : "text-amber-300"}>{item.strategy_validation_status || "UNAVAILABLE"}</span></div>
          <div>Ranking Score: <span className="tabular-nums font-semibold text-cyan-200">{item.score.toFixed(2)}/100</span> <span className="text-[9px] text-slate-500">(not win prob)</span></div>
          <div>Hist. Obs. Win Rate: <span className="tabular-nums text-slate-200">{item.historical_observed_win_rate_pct != null ? `${item.historical_observed_win_rate_pct}%` : "UNAVAILABLE"}</span> (n={item.resolved_sample_size ?? 0})</div>
          <div className="rounded border border-slate-800 bg-slate-950/70 p-1.5">
            {isCalibrated ? (
              <div className="text-emerald-300">
                WIN PROBABILITY: <strong>{(Number(item.calibrated_probability) * 100).toFixed(1)}%</strong> ({item.calibration_model_version || "v?"}, n={item.calibration_sample_size ?? 0}, {item.calibration_status})
              </div>
            ) : (
              <div>
                <div className="font-semibold text-amber-300">WIN PROBABILITY: UNAVAILABLE</div>
                <div className="text-[10px] text-slate-400">{item.calibration_reason || `Calibration status: ${item.calibration_status || "UNAVAILABLE"}`}</div>
              </div>
            )}
          </div>
          <div>Meta-Label: <span className="text-slate-300">{metaDecision}</span></div>
        </div>
      </div>

      {/* Conflicts / Rejection Reasons */}
      {allReasons.length > 0 && (
        <div className={`mt-2.5 rounded border px-2.5 py-2 text-[10px] ${qStatus === "REJECTED_CANDIDATE" ? "border-rose-500/35 bg-rose-500/10 text-rose-200" : "border-amber-500/30 bg-amber-500/10 text-amber-200"}`}>
          <div className="font-semibold uppercase tracking-wider">
            {qStatus === "REJECTED_CANDIDATE" ? "Rejection Reasons" : "Qualification Blockers (Shadow-Only)"}
          </div>
          <ul className="mt-0.5 list-disc pl-4">
            {allReasons.slice(0, 6).map((r, i) => (
              <li key={i}>{r}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
