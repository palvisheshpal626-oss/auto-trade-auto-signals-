/** Central Semantic Color & Formatting Utilities for the Trading Terminal. */

export type SemanticKind =
  | "profit"
  | "loss"
  | "buy"
  | "sell"
  | "risk"
  | "warning"
  | "info"
  | "important"
  | "purple"
  | "bid"
  | "ask"
  | "neutral"
  | "secondary"
  | "muted"
  | "disabled";

export function isValidNumber(val: unknown): val is number {
  return typeof val === "number" && Number.isFinite(val);
}

export function getSemanticColor(kind: SemanticKind): string {
  switch (kind) {
    case "profit":
      return "text-sem-profit";
    case "loss":
      return "text-sem-loss";
    case "buy":
      return "text-sem-buy";
    case "sell":
      return "text-sem-sell";
    case "risk":
      return "text-sem-risk";
    case "warning":
      return "text-sem-warning";
    case "info":
      return "text-sem-info";
    case "important":
      return "text-sem-important";
    case "purple":
      return "text-sem-purple";
    case "bid":
      return "text-sem-bid";
    case "ask":
      return "text-sem-ask";
    case "neutral":
      return "text-sem-neutral";
    case "secondary":
      return "text-sem-secondary";
    case "muted":
      return "text-sem-muted";
    case "disabled":
      return "text-sem-disabled";
  }
}

export function getPnlColor(value: number | null | undefined): string {
  if (!isValidNumber(value)) return "text-sem-disabled";
  if (value > 0) return "text-sem-profit";
  if (value < 0) return "text-sem-loss";
  return "text-sem-muted";
}

export function formatPnl(
  value: number | null | undefined,
  opts?: { currency?: string; decimals?: number; isPercent?: boolean }
): string {
  if (!isValidNumber(value)) return "--";
  const dec = opts?.decimals ?? 2;
  const sign = value > 0 ? "+" : value < 0 ? "-" : "";
  const absStr = Math.abs(value).toFixed(dec);
  if (opts?.isPercent) return `${sign}${absStr}%`;
  const cur = opts?.currency ?? "$";
  if (cur === "$") return `${sign}$${absStr}`;
  return `${sign}${absStr} ${cur}`;
}

export function getDirectionColor(direction: string | null | undefined): string {
  const d = String(direction ?? "").toUpperCase();
  if (d.includes("BUY") || d === "LONG" || d === "BULLISH") return "text-sem-buy";
  if (d.includes("SELL") || d === "SHORT" || d === "BEARISH") return "text-sem-sell";
  if (d === "WAIT" || d === "NEUTRAL") return "text-sem-info";
  if (d.includes("REJECT")) return "text-sem-warning";
  return "text-sem-muted";
}

export function getDrawdownColor(
  ddPct: number | null | undefined,
  limitPct?: number | null
): string {
  if (!isValidNumber(ddPct)) return "text-sem-disabled";
  if (ddPct <= 0) return "text-sem-muted";
  if (isValidNumber(limitPct) && limitPct > 0) {
    if (ddPct >= limitPct) return "text-sem-loss";
    if (ddPct >= limitPct * 0.7) return "text-sem-warning";
  }
  return "text-sem-loss";
}

export function getRiskColor(
  riskAmount: number | null | undefined,
  limitAmount?: number | null
): string {
  if (!isValidNumber(riskAmount)) return "text-sem-disabled";
  if (riskAmount <= 0) return "text-sem-muted";
  if (isValidNumber(limitAmount) && limitAmount > 0 && riskAmount > limitAmount) {
    return "text-sem-loss";
  }
  return "text-sem-risk";
}

export function getCategoryBadgeClass(category: string | null | undefined): string {
  const c = String(category ?? "OTHER").toUpperCase();
  if (c === "FOREX") return "border-cyan-500/40 bg-cyan-500/15 text-cyan-300";
  if (c.includes("CRYPTO")) return "border-violet-500/40 bg-violet-500/15 text-violet-300";
  if (c.includes("EQUIT") || c.includes("STOCK") || c.includes("ETF")) {
    return "border-blue-500/40 bg-blue-500/15 text-blue-300";
  }
  if (c.includes("INDICE") || c.includes("INDEX")) {
    return "border-orange-500/40 bg-orange-500/15 text-orange-300";
  }
  if (c.includes("METAL") || c.includes("COMMODIT")) {
    return "border-amber-500/40 bg-amber-500/15 text-amber-300";
  }
  return "border-slate-600/50 bg-slate-800/70 text-slate-300";
}

export function getSpreadColor(spreadPoints: number | null | undefined, wideThreshold = 30): string {
  if (!isValidNumber(spreadPoints)) return "text-sem-disabled";
  if (spreadPoints >= wideThreshold * 2) return "text-sem-loss";
  if (spreadPoints >= wideThreshold) return "text-sem-warning";
  return "text-sem-profit";
}

export function getOrderStatusColor(status: string | null | undefined): string {
  const s = String(status ?? "UNKNOWN").toUpperCase();
  if (s.includes("FILLED") && !s.includes("PARTIAL")) return "text-sem-profit";
  if (s === "EXECUTED" || s === "TP_HIT" || s === "TP HIT" || s === "VERIFIED") return "text-sem-profit";
  if (s.includes("PENDING") || s.includes("PARTIAL")) return "text-sem-warning";
  if (s === "PLACED" || s === "OPEN") return "text-sem-info";
  if (s.includes("REJECT") || s.includes("FAIL") || s.includes("SL_HIT") || s.includes("SL HIT") || s === "UNVERIFIED") {
    return "text-sem-loss";
  }
  return "text-sem-muted";
}

export function getCostColor(value: number | null | undefined): string {
  if (!isValidNumber(value)) return "text-sem-disabled";
  if (value > 0) return "text-sem-profit";
  if (value < 0) return "text-sem-risk";
  return "text-sem-muted";
}
