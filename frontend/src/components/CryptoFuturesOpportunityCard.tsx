"use client";

import { useState } from "react";
import Link from "next/link";
import { ArrowDownRight, ArrowUpRight, ChevronDown, ChevronUp, Clock, LineChart, Lock, PauseCircle, ShieldAlert } from "lucide-react";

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
  trade_probability?: {
    trade_win_prob_pct?: number | null;
    trade_loss_prob_pct?: number | null;
    breakeven_prob_pct?: number | null;
    experimental_win_prob_pct?: number | null;
    experimental_loss_prob_pct?: number | null;
    experimental_breakeven_prob_pct?: number | null;
    historical_strategy_win_rate_pct?: number | null;
    effective_sample_size?: number | null;
    uncertainty_low_pct?: number | null;
    uncertainty_high_pct?: number | null;
    validation_status?: string;
    is_validated?: boolean;
    display_label?: string;
    unavailable_reason?: string | null;
    validation_progress?: string | null;
  } | null;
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
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return n.toLocaleString(undefined, {
    minimumFractionDigits: 0,
    maximumFractionDigits: Math.abs(n) < 1 ? 6 : Math.abs(n) < 10 ? 4 : digits === 4 ? 2 : digits,
  });
}

function fmtTs(ts: string | null | undefined): string {
  if (!ts) return "Not available";
  return ts.slice(0, 16).replace("T", " ") + " UTC";
}

function fmtExpiryShort(ts: string | null | undefined): string {
  if (!ts) return "No expiry set";
  const ms = Date.parse(ts) - Date.now();
  if (!Number.isFinite(ms)) return fmtTs(ts);
  if (ms <= 0) return "Expired";
  const mins = Math.round(ms / 60000);
  if (mins < 60) return `Expires in ${mins}m`;
  const hrs = (mins / 60).toFixed(1);
  return `Expires in ${hrs}h`;
}

function buildPlainEnglishSummary(
  decision: "BUY" | "SELL" | "WAIT",
  rawDir: string,
  allReasons: string[],
  item: UnifiedOpportunityCardData,
): string {
  if (decision === "BUY") {
    return "Uptrend confirmed with sufficient liquidity and all required safety gates passed.";
  }
  if (decision === "SELL") {
    return "Downtrend confirmed with sufficient liquidity and all required safety gates passed.";
  }
  const outlook =
    rawDir === "LONG" || rawDir === "BUY"
      ? "Bullish"
      : rawDir === "SHORT" || rawDir === "SELL"
        ? "Bearish"
        : "Neutral";
  let reason = allReasons[0] ?? "";
  if (!reason) {
    if (item.data_state && item.data_state !== "LIVE") {
      reason = "Market data is outdated. Wait for fresh analysis.";
    } else if (item.strategy_validation_status !== "VALIDATED_OOS") {
      reason = "Strategy has not passed independent validation.";
    } else if (item.risk_reward != null && item.risk_reward < 1.8) {
      reason = `Reward-to-risk (${item.risk_reward.toFixed(2)}) is below the 1.80 minimum.`;
    } else {
      reason = "Waiting for all mandatory entry and validation gates to pass.";
    }
  }
  return `Market outlook: ${outlook}. Wait — ${reason}`;
}

export function CryptoFuturesOpportunityCard({
  item,
  compact = false,
}: {
  item: UnifiedOpportunityCardData;
  compact?: boolean;
}) {
  const [expanded, setExpanded] = useState(false);

  const qStatus = item.qualification_status || (item.rejected ? "REJECTED_CANDIDATE" : "SHADOW_SIGNAL");
  const isQualified = qStatus === "QUALIFIED_OPPORTUNITY";
  const rawDir = (item.direction || "WAIT").toUpperCase();
  const decision: "BUY" | "SELL" | "WAIT" = isQualified
    ? rawDir === "LONG" || rawDir === "BUY"
      ? "BUY"
      : rawDir === "SHORT" || rawDir === "SELL"
        ? "SELL"
        : "WAIT"
    : "WAIT";

  // Strictly refuse to show unverified/sample-only legacy calibration as a validated win probability
  const hasValidatedProb =
    item.calibration_status === "CALIBRATED_POSITIVE_SKILL" &&
    item.calibrated_probability != null;

  const allReasons = Array.from(
    new Set([...(item.rejection_reasons ?? []), ...(item.qualification_reasons ?? [])]),
  );
  const summary = buildPlainEnglishSummary(decision, rawDir, allReasons, item);

  const borderClass =
    decision === "BUY"
      ? "border-[#00e5a0]/50 shadow-[0_10px_30px_-14px_rgba(0,229,160,0.45)]"
      : decision === "SELL"
        ? "border-[#ff476f]/50 shadow-[0_10px_30px_-14px_rgba(255,71,111,0.45)]"
        : "border-[#293a55] hover:border-[#ffb020]/45";

  const badgeClass =
    decision === "BUY"
      ? "bg-[#00e5a0]/15 text-[#00e5a0] border-[#00e5a0]/50"
      : decision === "SELL"
        ? "bg-[#ff476f]/15 text-[#ff476f] border-[#ff476f]/50"
        : "bg-[#ffb020]/15 text-[#ffb020] border-[#ffb020]/45";

  const rrOk = item.risk_reward != null && item.risk_reward >= 1.8;
  const entryText =
    item.entry_zone_low != null && item.entry_zone_high != null && item.entry_zone_low !== item.entry_zone_high
      ? `${fmtPx(item.entry_zone_low)} – ${fmtPx(item.entry_zone_high)}`
      : fmtPx(item.entry_price);

  return (
    <div
      data-testid={`signal-card-${item.symbol}`}
      className={`rounded-2xl border bg-gradient-to-br from-[#141e32] to-[#0e1525] p-5 transition-all duration-150 ${borderClass}`}
    >
      {/* Row 1: Instrument + Final Decision Badge + Live Price */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div>
            <div className="flex items-center gap-2.5">
              <h3 className="text-[22px] font-bold tracking-tight text-[#f1f5ff]">{item.symbol}</h3>
              <span className="rounded-md border border-[#293a55] bg-[#19263d] px-2 py-0.5 text-xs font-semibold text-[#94a3b8]">
                {item.timeframe || "M15"}
              </span>
            </div>
            <div className="mt-0.5 flex items-center gap-2 text-xs text-[#94a3b8]">
              <span>{item.exchange || "Binance"} Perpetual</span>
              <span>•</span>
              <span className="inline-flex items-center gap-1">
                <Clock className="h-3 w-3" />
                {fmtExpiryShort(item.expiry_timestamp_utc)}
              </span>
            </div>
          </div>

          <span
            className={`inline-flex items-center gap-1.5 rounded-xl border px-3.5 py-1.5 text-base font-extrabold tracking-wide ${badgeClass}`}
          >
            {decision === "BUY" ? (
              <ArrowUpRight className="h-5 w-5" />
            ) : decision === "SELL" ? (
              <ArrowDownRight className="h-5 w-5" />
            ) : (
              <PauseCircle className="h-4 w-4" />
            )}
            {decision}
          </span>
        </div>

        <div className="flex items-center gap-3">
          <div className="text-right">
            <div className="text-xs font-medium text-[#94a3b8]">Market Price</div>
            <div className="font-mono text-[24px] font-bold leading-tight text-[#f1f5ff] tabular-nums">
              {fmtPx(item.current_price)}
            </div>
          </div>
          <Link
            href={`/charts?symbol=${encodeURIComponent(item.symbol)}&provider=binance_futures_public&market=CRYPTO_FUTURES&timeframe=${encodeURIComponent(item.timeframe || "M15")}&loadPatterns=1`}
            className="inline-flex items-center gap-1.5 rounded-xl border border-[#00e5ff]/40 bg-[#00e5ff]/10 px-3 py-2 text-xs font-semibold text-[#00e5ff] transition-colors hover:bg-[#00e5ff]/20"
          >
            <LineChart className="h-4 w-4" />
            Chart
          </Link>
        </div>
      </div>

      {/* Row 2: Essential Price Levels (4 clean readable tiles) */}
      <div className={`mt-4 grid grid-cols-2 gap-3 ${compact ? "md:grid-cols-2" : "md:grid-cols-4"}`}>
        <div className="rounded-xl border border-[#293a55] bg-[#19263d]/80 px-3.5 py-2.5">
          <div className="text-[13px] font-medium text-[#94a3b8]">Entry</div>
          <div className="mt-0.5 font-mono text-[17px] font-semibold text-[#f1f5ff] tabular-nums">
            {entryText}
          </div>
        </div>
        <div className="rounded-xl border border-[#293a55] bg-[#19263d]/80 px-3.5 py-2.5">
          <div className="text-[13px] font-medium text-[#94a3b8]">Stop Loss</div>
          <div className="mt-0.5 font-mono text-[17px] font-semibold text-[#ff476f] tabular-nums">
            {fmtPx(item.stop_loss)}
          </div>
        </div>
        <div className="rounded-xl border border-[#293a55] bg-[#19263d]/80 px-3.5 py-2.5">
          <div className="text-[13px] font-medium text-[#94a3b8]">
            Take Profit {item.take_profit_2 != null ? "(1 / 2)" : ""}
          </div>
          <div className="mt-0.5 font-mono text-[17px] font-semibold text-[#00e5a0] tabular-nums">
            {fmtPx(item.take_profit_1)}
            {item.take_profit_2 != null ? (
              <span className="text-[13px] font-normal text-[#94a3b8]"> / {fmtPx(item.take_profit_2)}</span>
            ) : null}
          </div>
        </div>
        <div className="rounded-xl border border-[#293a55] bg-[#19263d]/80 px-3.5 py-2.5">
          <div className="text-[13px] font-medium text-[#94a3b8]">Net Reward : Risk</div>
          <div
            className={`mt-0.5 font-mono text-[17px] font-semibold tabular-nums ${
              item.risk_reward == null ? "text-[#94a3b8]" : rrOk ? "text-[#00e5a0]" : "text-[#ffb020]"
            }`}
          >
            {item.risk_reward != null ? `1 : ${item.risk_reward.toFixed(2)}` : "—"}
          </div>
        </div>
      </div>

      {/* Row 3: Prominent Trade Win Probability Panel (Validated / Experimental / Unavailable) */}
      {(() => {
        const tp = item.trade_probability;
        const isValid = Boolean(tp?.is_validated && tp.trade_win_prob_pct != null) || hasValidatedProb;
        const winPct = isValid
          ? (tp?.trade_win_prob_pct ?? (item.calibrated_probability != null ? item.calibrated_probability * 100 : null))
          : (tp?.experimental_win_prob_pct ?? null);
        const lossPct = isValid
          ? (tp?.trade_loss_prob_pct ?? null)
          : (tp?.experimental_loss_prob_pct ?? null);
        const bePct = isValid
          ? (tp?.breakeven_prob_pct ?? null)
          : (tp?.experimental_breakeven_prob_pct ?? null);
        const histWr = tp?.historical_strategy_win_rate_pct ?? item.historical_observed_win_rate_pct ?? null;
        const nEff = tp?.effective_sample_size ?? item.resolved_sample_size ?? item.calibration_sample_size ?? null;
        const ciLo = tp?.uncertainty_low_pct ?? item.win_rate_ci_95_low ?? null;
        const ciHi = tp?.uncertainty_high_pct ?? item.win_rate_ci_95_high ?? null;
        const barWin = winPct != null ? Math.max(0, Math.min(100, winPct)) : 0;
        const barLoss = lossPct != null ? Math.max(0, Math.min(100 - barWin, lossPct)) : 0;
        const badgeText = isValid
          ? "VALIDATED"
          : winPct != null
            ? "Experimental probability — Not validated"
            : "Win Probability: Not Available";
        const badgeCls = isValid
          ? "border-[#00e5a0]/50 bg-[#00e5a0]/15 text-[#00e5a0]"
          : winPct != null
            ? "border-[#ffb020]/50 bg-[#ffb020]/15 text-[#ffb020]"
            : "border-[#293a55] bg-[#19263d] text-[#94a3b8]";
        const reasonText =
          tp?.unavailable_reason ||
          item.calibration_reason ||
          (!isValid ? "Independent validation pending" : null);

        return (
          <div
            data-testid={`prob-panel-${item.symbol}`}
            className="mt-3.5 rounded-xl border border-[#293a55] bg-[#0e1525] p-4"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2.5">
                <span className="text-xs font-bold uppercase tracking-wider text-[#94a3b8]">
                  Trade Win Probability
                </span>
                <span className={`rounded-md border px-2 py-0.5 text-[11px] font-semibold ${badgeCls}`}>
                  {badgeText}
                </span>
              </div>
              {reasonText && !isValid ? (
                <span className="text-[11px] text-[#94a3b8]">
                  Reason: {reasonText}
                  {tp?.validation_progress ? ` (${tp.validation_progress})` : ""}
                </span>
              ) : null}
            </div>

            <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div>
                <div className="text-[11px] font-medium text-[#94a3b8]">
                  {isValid ? "Win Probability" : winPct != null ? "Experimental Win Est." : "Win Probability"}
                </div>
                <div
                  className={`font-mono text-[26px] font-extrabold leading-tight tabular-nums ${
                    isValid ? "text-[#00e5a0]" : winPct != null ? "text-[#ffb020]" : "text-[#94a3b8]"
                  }`}
                >
                  {winPct != null ? `${winPct.toFixed(2)}%` : "N/A"}
                </div>
              </div>
              <div>
                <div className="text-[11px] font-medium text-[#94a3b8]">
                  {isValid ? "Loss Probability" : lossPct != null ? "Experimental Loss Est." : "Loss Probability"}
                </div>
                <div
                  className={`font-mono text-[26px] font-extrabold leading-tight tabular-nums ${
                    lossPct != null ? "text-[#ff476f]" : "text-[#94a3b8]"
                  }`}
                >
                  {lossPct != null ? `${lossPct.toFixed(2)}%` : "N/A"}
                </div>
              </div>
              <div>
                <div className="text-[11px] font-medium text-[#94a3b8]">Historical Strategy Win Rate</div>
                <div className="font-mono text-[26px] font-extrabold leading-tight text-[#f1f5ff] tabular-nums">
                  {histWr != null ? `${histWr.toFixed(2)}%` : "N/A"}
                </div>
              </div>
            </div>

            {/* Green / Red / Timeout Probability Bar */}
            <div className="mt-3 h-2.5 w-full overflow-hidden rounded-full border border-[#293a55] bg-[#19263d]">
              {winPct != null || lossPct != null ? (
                <div className="flex h-full w-full">
                  <div
                    className={`h-full transition-all ${isValid ? "bg-[#00e5a0]" : "bg-[#00e5a0]/55"}`}
                    style={{ width: `${barWin}%` }}
                  />
                  <div
                    className={`h-full transition-all ${isValid ? "bg-[#ff476f]" : "bg-[#ff476f]/55"}`}
                    style={{ width: `${barLoss}%` }}
                  />
                  {bePct != null && bePct > 0 ? (
                    <div className="h-full flex-1 bg-[#64748b]/40" title={`Flat/Timeout: ${bePct.toFixed(2)}%`} />
                  ) : null}
                </div>
              ) : null}
            </div>

            <div className="mt-2.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-[#94a3b8]">
              <span>
                Effective samples: <strong className="text-[#f1f5ff]">{nEff ?? "N/A"}</strong>
              </span>
              <span>
                Uncertainty range:{" "}
                <strong className="text-[#f1f5ff]">
                  {ciLo != null && ciHi != null ? `${ciLo.toFixed(1)}% – ${ciHi.toFixed(1)}%` : "N/A"}
                </strong>
              </span>
              {bePct != null ? (
                <span>
                  Flat/timeout: <strong className="text-[#f1f5ff]">{bePct.toFixed(2)}%</strong>
                </span>
              ) : null}
            </div>
          </div>
        );
      })()}

      {/* Row 4: Plain-English AI Explanation */}
      <div className="mt-3 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#293a55]/80 bg-[#0e1525]/90 px-4 py-3">
        <p className="max-w-3xl text-[14px] leading-snug text-[#f1f5ff]">
          <span className="mr-1.5 font-semibold text-[#00e5ff]">AI Summary:</span>
          {summary}
        </p>
      </div>

      {/* Row 5: Action Controls — MONITOR THIS MARKET, TRADE NOW, Full AI Analysis */}
      <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <MonitorAndTradeActions
            symbol={item.symbol}
            timeframe={item.timeframe || "H1"}
            direction={rawDir}
            entryPrice={item.entry_price ?? null}
            stopLoss={item.stop_loss ?? null}
            takeProfit1={item.take_profit_1 ?? null}
            strategyId={item.selected_strategy}
            isQualified={isQualified}
            blockingReason={allReasons[0] ?? "Strategy validation & probability calibration pending"}
          />
          <button
            type="button"
            onClick={() => setExpanded((v) => !v)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[#293a55] bg-[#19263d] px-3 py-1.5 text-xs font-semibold text-[#00e5ff] transition-colors hover:border-[#00e5ff]/45 hover:bg-[#19263d]/90"
          >
            {expanded ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
            {expanded ? "Hide Full AI Analysis" : "View Full AI Analysis"}
          </button>
        </div>

        <span className="inline-flex items-center gap-1.5 rounded-lg border border-[#293a55] bg-[#0e1525] px-2.5 py-1 text-[11px] font-medium text-[#94a3b8]">
          <Lock className="h-3 w-3 text-[#ffb020]" />
          Shadow Mode • Manual execution disabled
        </span>
      </div>

      {/* Collapsed-by-default Full Technical & Calibration Details (100% preserved) */}
      {expanded && (
        <div className="mt-4 grid gap-3 border-t border-[#293a55] pt-4 text-xs text-[#94a3b8] md:grid-cols-2 xl:grid-cols-3">
          <div className="space-y-1 rounded-xl border border-[#293a55] bg-[#0e1525] p-3">
            <div className="mb-1 text-[11px] font-bold uppercase tracking-wider text-[#00e5ff]">Signal Metadata</div>
            <div>Signal ID: <span className="select-all font-mono text-[#f1f5ff]">{item.signal_id || "—"}</span></div>
            <div>Strategy: <span className="text-[#f1f5ff]">{item.selected_strategy}</span> ({item.strategy_version || "v?"})</div>
            <div>Validation: <span className="text-[#ffb020]">{item.strategy_validation_status || "NOT_TESTED"}</span></div>
            <div>Lifecycle: <span className="text-[#f1f5ff]">{item.lifecycle_state || "—"}</span> | Outcome: <span className="text-[#f1f5ff]">{item.outcome || "UNRESOLVED"}</span></div>
            <div>Mode / Capability: <span className="text-[#a855f7]">{item.source_mode || "SHADOW"}</span> / <span className="text-[#ffb020]">{item.adapter_capability || "DATA_ONLY"}</span></div>
            <div>Generated: <span className="font-mono">{fmtTs(item.signal_timestamp_utc)}</span></div>
            <div>Expires: <span className="font-mono">{fmtTs(item.expiry_timestamp_utc)}</span></div>
          </div>

          <div className="space-y-1 rounded-xl border border-[#293a55] bg-[#0e1525] p-3">
            <div className="mb-1 text-[11px] font-bold uppercase tracking-wider text-[#3b82f6]">Market &amp; Costs</div>
            <div>Mark / Bid / Ask: <span className="font-mono text-[#f1f5ff]">{fmtPx(item.mark_price)} / {fmtPx(item.bid)} / {fmtPx(item.ask)}</span></div>
            <div>Spread: <span className="font-mono text-[#f1f5ff]">{item.spread_bps != null ? `${item.spread_bps.toFixed(2)} bps` : "—"}</span></div>
            <div>Data State: <span className={item.data_state === "LIVE" ? "text-[#00e5a0]" : "text-[#ffb020]"}>{item.data_state || "—"}</span> (age: {item.signal_freshness_sec != null ? `${item.signal_freshness_sec.toFixed(1)}s` : "—"})</div>
            <div>Fees / Slippage / Funding: <span className="font-mono text-[#f1f5ff]">{item.estimated_fee_bps ?? "—"} / {item.estimated_slippage_bps ?? "—"} / {item.estimated_funding_bps ?? "—"} bps</span></div>
            <div>Total Cost: <span className="font-mono text-[#ffb020]">{item.estimated_total_cost_bps != null ? `${item.estimated_total_cost_bps} bps` : "—"}</span></div>
            <div>Expected Net Value: <span className="font-mono text-[#f1f5ff]">{item.expected_net_value_r != null ? `${item.expected_net_value_r}R` : "Not available"}</span></div>
            <div>Quote TS: <span className="font-mono">{fmtTs(item.market_data_timestamp_utc)}</span></div>
          </div>

          <div className="space-y-1 rounded-xl border border-[#293a55] bg-[#0e1525] p-3">
            <div className="mb-1 text-[11px] font-bold uppercase tracking-wider text-[#a855f7]">Intelligence &amp; Calibration</div>
            <div>Regime / Trend: <span className="text-[#f1f5ff]">{item.regime || "—"}</span> / <span className="text-[#f1f5ff]">{item.trend_direction || "—"}</span></div>
            <div>MTF Alignment: <span className="text-[#00e5ff]">{String((item.mtf_consensus ?? {}).overall_alignment ?? (item.mtf_alignment?.join(" + ") || "—"))}</span></div>
            <div>Ranking Score: <span className="font-mono text-[#f1f5ff]">{item.score.toFixed(2)}/100</span> (not win prob)</div>
            <div>Hist. Observed WR: <span className="font-mono text-[#f1f5ff]">{item.historical_observed_win_rate_pct != null ? `${item.historical_observed_win_rate_pct}%` : "—"}</span> (n={item.resolved_sample_size ?? 0})</div>
            <div>Calibration Raw Status: <span className="text-[#ffb020]">{item.calibration_status || "UNAVAILABLE"}</span> ({item.calibration_model_version || "none"}, n={item.calibration_sample_size ?? 0})</div>
            <div>Meta-Label: <span className="text-[#f1f5ff]">{item.quant_intelligence?.meta_decision ?? "NOT APPLICABLE"}</span></div>
          </div>

          {allReasons.length > 0 && (
            <div className="space-y-1 rounded-xl border border-[#ff476f]/35 bg-[#ff476f]/10 p-3 text-[#fecdd3] md:col-span-2 xl:col-span-3">
              <div className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-[#ff476f]">
                <ShieldAlert className="h-3.5 w-3.5" />
                Qualification Blockers &amp; Rejection Details
              </div>
              <ul className="mt-1 list-disc space-y-0.5 pl-4">
                {allReasons.map((r, i) => (
                  <li key={i}>{r}</li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </div>
  );
}


const READINESS_API = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

function MonitorAndTradeActions({
  symbol,
  timeframe,
  direction,
  entryPrice,
  stopLoss,
  takeProfit1,
  strategyId,
  isQualified,
  blockingReason,
}: {
  symbol: string;
  timeframe: string;
  direction: string;
  entryPrice: number | null;
  stopLoss: number | null;
  takeProfit1: number | null;
  strategyId?: string;
  isQualified: boolean;
  blockingReason: string;
}) {
  const [monitoring, setMonitoring] = useState(false);
  const [statusText, setStatusText] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function toggleMonitor() {
    setBusy(true);
    try {
      if (monitoring) {
        const res = await fetch(`${READINESS_API}/api/v1/readiness/monitor/stop`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ symbol }),
        });
        if (res.ok) {
          setMonitoring(false);
          setStatusText("Monitoring stopped");
        }
      } else {
        const res = await fetch(`${READINESS_API}/api/v1/readiness/monitor/start`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            symbol,
            timeframe,
            direction,
            strategy_id: strategyId,
            entry_price: entryPrice,
            stop_loss: stopLoss,
            take_profit_1: takeProfit1,
            moti_alerts_enabled: true,
          }),
        });
        if (res.ok) {
          const data = await res.json();
          setMonitoring(true);
          setStatusText(data?.snapshot?.readiness_state || "MONITORING ACTIVE");
        }
      }
    } catch {
      setStatusText("Backend unreachable");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <button
        type="button"
        disabled={busy}
        onClick={toggleMonitor}
        className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-bold transition-colors ${
          monitoring
            ? "border-[#3b82f6]/60 bg-[#3b82f6]/20 text-[#00e5ff]"
            : "border-[#00e5ff]/45 bg-[#00e5ff]/10 text-[#00e5ff] hover:bg-[#00e5ff]/20"
        }`}
      >
        {monitoring ? "MONITORING ACTIVE" : "MONITOR THIS MARKET"}
      </button>
      <button
        type="button"
        disabled={!isQualified}
        title={isQualified ? "Open manual trading plan (non-executing)" : `Disabled: ${blockingReason}`}
        className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-extrabold ${
          isQualified
            ? "border-[#00e5a0]/60 bg-[#00e5a0]/20 text-[#00e5a0] hover:bg-[#00e5a0]/30"
            : "cursor-not-allowed border-[#293a55] bg-[#19263d]/50 text-[#64748b]"
        }`}
      >
        {isQualified ? (direction.toUpperCase() === "SHORT" || direction.toUpperCase() === "SELL" ? "TRADE NOW — SELL" : "TRADE NOW — BUY") : "SEARCHING FOR READY TRADE"}
      </button>
      {statusText ? (
        <Link href="/active-trades" className="text-[11px] font-medium text-[#00e5ff] underline-offset-2 hover:underline">
          {statusText}
        </Link>
      ) : null}
    </>
  );
}
