"use client";

import {
  formatPnl,
  getCategoryBadgeClass,
  getDirectionColor,
  getDrawdownColor,
  getPnlColor,
  getRiskColor,
  getSemanticColor,
  getSpreadColor,
  isValidNumber,
  type SemanticKind,
} from "@/lib/semanticColors";

export function PnLValue({
  value,
  currency = "$",
  decimals = 2,
  isPercent = false,
  className = "",
}: {
  value: number | null | undefined;
  currency?: string;
  decimals?: number;
  isPercent?: boolean;
  className?: string;
}) {
  return (
    <span className={`tabular-nums font-semibold ${getPnlColor(value)} ${className}`}>
      {formatPnl(value, { currency, decimals, isPercent })}
    </span>
  );
}

export const ProfitLossText = PnLValue;

export function TradeDirectionBadge({
  direction,
  className = "",
}: {
  direction: string | null | undefined;
  className?: string;
}) {
  const d = String(direction ?? "UNKNOWN").toUpperCase();
  const isBuy = d.includes("BUY") || d === "LONG" || d === "BULLISH";
  const isSell = d.includes("SELL") || d === "SHORT" || d === "BEARISH";
  const boxCls = isBuy
    ? "border-emerald-500/40 bg-emerald-500/15"
    : isSell
      ? "border-rose-500/40 bg-rose-500/15"
      : "border-slate-600/40 bg-slate-800/60";
  return (
    <span
      className={`inline-flex items-center rounded border px-1.5 py-0.5 text-[10px] font-semibold uppercase ${boxCls} ${getDirectionColor(d)} ${className}`}
    >
      {d}
    </span>
  );
}

export function RiskValue({
  value,
  limit,
  currency = "$",
  isPercent = false,
  className = "",
}: {
  value: number | null | undefined;
  limit?: number | null;
  currency?: string;
  isPercent?: boolean;
  className?: string;
}) {
  const formatted = !isValidNumber(value)
    ? "--"
    : isPercent
      ? `${value.toFixed(2)}%`
      : currency === "$"
        ? `$${value.toFixed(2)}`
        : `${value.toFixed(2)} ${currency}`;
  return (
    <span className={`tabular-nums font-semibold ${getRiskColor(value, limit)} ${className}`}>
      {formatted}
    </span>
  );
}

export function DrawdownValue({
  value,
  limit,
  className = "",
}: {
  value: number | null | undefined;
  limit?: number | null;
  className?: string;
}) {
  const formatted = isValidNumber(value) ? `${value.toFixed(2)}%` : "--";
  return (
    <span className={`tabular-nums font-semibold ${getDrawdownColor(value, limit)} ${className}`}>
      {formatted}
    </span>
  );
}

export function SemanticValue({
  kind,
  children,
  className = "",
}: {
  kind: SemanticKind;
  children: React.ReactNode;
  className?: string;
}) {
  return <span className={`tabular-nums ${getSemanticColor(kind)} ${className}`}>{children}</span>;
}

export const MetricValue = SemanticValue;

export function CategoryBadge({
  category,
  className = "",
}: {
  category: string | null | undefined;
  className?: string;
}) {
  const c = String(category ?? "OTHER").toUpperCase();
  return (
    <span
      className={`inline-flex items-center rounded border px-1.5 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-wide ${getCategoryBadgeClass(c)} ${className}`}
    >
      {c.replace("_", " ")}
    </span>
  );
}

export type PriceRole = "bid" | "ask" | "mid" | "entry" | "sl" | "tp" | "last";

export function PriceValue({
  value,
  role = "last",
  digits,
  className = "",
}: {
  value: number | null | undefined;
  role?: PriceRole;
  digits?: number;
  className?: string;
}) {
  const colorCls =
    role === "bid"
      ? "text-sem-bid"
      : role === "ask"
        ? "text-sem-ask"
        : role === "sl"
          ? "text-sem-loss"
          : role === "tp"
            ? "text-sem-profit"
            : role === "entry"
              ? "text-sem-info"
              : "text-sem-neutral";
  const text = !isValidNumber(value)
    ? "--"
    : typeof digits === "number"
      ? value.toFixed(digits)
      : String(value);
  return <span className={`tabular-nums font-medium ${colorCls} ${className}`}>{text}</span>;
}

export function SpreadValue({
  value,
  wideThreshold = 30,
  unit = "",
  className = "",
}: {
  value: number | null | undefined;
  wideThreshold?: number;
  unit?: string;
  className?: string;
}) {
  const text = !isValidNumber(value) ? "--" : `${value}${unit ? ` ${unit}` : ""}`;
  return (
    <span className={`tabular-nums font-medium ${getSpreadColor(value, wideThreshold)} ${className}`}>
      {text}
    </span>
  );
}

export function MovementValue({
  value,
  decimals = 2,
  className = "",
}: {
  value: number | null | undefined;
  decimals?: number;
  className?: string;
}) {
  return (
    <span className={`tabular-nums font-semibold ${getPnlColor(value)} ${className}`}>
      {formatPnl(value, { decimals, isPercent: true })}
    </span>
  );
}
