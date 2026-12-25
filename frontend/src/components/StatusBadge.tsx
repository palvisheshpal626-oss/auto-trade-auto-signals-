"use client";

interface StatusBadgeProps {
  status?: string | null;
}

const STYLE_MAP: Record<string, string> = {
  connected: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  healthy: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  active: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  bullish: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  approved: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  completed: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  valid: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  broker_dom: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  profit: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  buy: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  strong_buy: "bg-emerald-500/20 text-emerald-300 border-emerald-500/40",
  running: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  executed: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  filled: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  reconciled: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  validated_for_demo: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  demo_validated: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  demo_executable: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  live_executable: "bg-amber-500/20 text-amber-200 border-amber-400/50",
  live_updating: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  historical_data_ready: "bg-cyan-500/15 text-cyan-300 border-cyan-500/30",
  data_only: "bg-cyan-500/15 text-cyan-300 border-cyan-500/30",
  market_closed: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  stale_data: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  unsupported: "bg-rose-500/15 text-rose-300 border-rose-500/30",
  symbol_unsupported: "bg-rose-500/15 text-rose-300 border-rose-500/30",
  provider_disconnected: "bg-rose-500/15 text-rose-300 border-rose-500/30",
  no_historical_data: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  api_error: "bg-rose-500/15 text-rose-300 border-rose-500/30",
  checking: "bg-cyan-500/15 text-cyan-300 border-cyan-500/30",
  ready: "bg-cyan-500/15 text-cyan-300 border-cyan-500/30",
  scanning: "bg-cyan-500/15 text-cyan-300 border-cyan-500/30",
  analyzing: "bg-cyan-500/15 text-cyan-300 border-cyan-500/30",
  shadow_only: "bg-sky-500/15 text-sky-300 border-sky-500/30",
  estimated_tick_flow: "bg-cyan-500/15 text-cyan-300 border-cyan-500/30",
  neutral: "bg-slate-500/15 text-slate-300 border-slate-500/30",
  breakeven: "bg-slate-500/15 text-slate-300 border-slate-500/30",
  stopped: "bg-slate-500/15 text-slate-300 border-slate-500/30",
  cancelled: "bg-slate-500/15 text-slate-300 border-slate-500/30",
  insufficient_data: "bg-slate-500/15 text-slate-300 border-slate-500/30",
  terminal_open_no_session: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  not_configured: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  unavailable: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  warning: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  paused: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  unreconciled: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  degraded: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  disabled: "bg-slate-500/15 text-slate-300 border-slate-500/30",
  bearish: "bg-rose-500/15 text-rose-300 border-rose-500/30",
  loss: "bg-rose-500/15 text-rose-300 border-rose-500/30",
  sell: "bg-rose-500/15 text-rose-300 border-rose-500/30",
  strong_sell: "bg-rose-500/20 text-rose-300 border-rose-500/40",
  rejected: "bg-rose-500/15 text-rose-300 border-rose-500/30",
  failed: "bg-rose-500/15 text-rose-300 border-rose-500/30",
  negative_expectancy: "bg-rose-500/15 text-rose-300 border-rose-500/30",
  safety_halt: "bg-rose-500/20 text-rose-300 border-rose-500/40",
  "safety halt": "bg-rose-500/20 text-rose-300 border-rose-500/40",
  disconnected: "bg-rose-500/15 text-rose-300 border-rose-500/30",
  not_installed: "bg-rose-500/15 text-rose-300 border-rose-500/30",
  error: "bg-rose-500/15 text-rose-300 border-rose-500/30",
  unreachable: "bg-rose-500/15 text-rose-300 border-rose-500/30",
};

export function StatusBadge({ status }: StatusBadgeProps) {
  const safeStatus = String(status ?? "unknown");
  const normalized = safeStatus.toLowerCase();
  const classes =
    STYLE_MAP[normalized] ?? "bg-slate-500/15 text-slate-300 border-slate-500/30";

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded border px-2 py-0.5 font-mono text-[11px] uppercase tracking-wider ${classes}`}
    >
      <span className="h-1.5 w-1.5 rounded-full bg-current" />
      {safeStatus.replaceAll("_", " ")}
    </span>
  );
}
