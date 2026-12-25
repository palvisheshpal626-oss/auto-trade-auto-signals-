"use client";

import { useCallback, useEffect, useState } from "react";
import { PnLValue } from "@/components/SemanticValue";
import { TerminalShell } from "@/components/TerminalShell";
import type { SystemStatusResponse } from "@/lib/types";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000";

interface AutonomousStatus {
  state: string;
  effective_state?: string;
  display_state: string;
  worker_status?: {
    worker_running: boolean;
    supervisor_running: boolean;
    label: string;
    cooldown_reason?: string | null;
    cooldown_remaining_sec?: number | null;
  };
  workflow_stages?: Array<{ stage: string; status: string }>;
  session_id: string | null;
  session_started_utc: string | null;
  last_health_check_utc: string | null;
  last_heartbeat_utc: string | null;
  last_news_sync_utc: string | null;
  recovery_count: number;
  last_error: string | null;
  preflight: {
    passed: boolean;
    blockers: string[];
    checks: Record<string, unknown>;
  };
  market_intelligence: {
    total_discovered: number;
    unique_scanned: number;
    remaining_in_universe: number;
    batch_number: number;
    news_articles_count: number;
    hunter_state?: string;
    min_calibrated_probability: number;
  };
  fund_manager: {
    state: string;
    auto_enabled: boolean;
    cycles_completed: number;
    scans_completed: number;
    last_scan_utc?: string | null;
    current_symbol?: string | null;
    current_timeframe?: string | null;
    signals_generated: number;
    signals_rejected: number;
    buy_signals?: number;
    sell_signals?: number;
    wait_signals?: number;
    orders_requested?: number;
    orders_accepted?: number;
    orders_rejected?: number;
    pre_m18_rejections?: number;
    m18_approvals?: number;
    m18_rejections?: number;
    top_rejection_reason?: string | null;
    current_pipeline_blocker?: string | null;
    next_scan_utc?: string | null;
    open_positions_count: number;
    closed_trades_count: number;
    realized_net_pnl: number;
    floating_pnl: number;
    win_rate_pct: number;
    profit_factor: number;
  };
  risk: {
    global_emergency_stop: boolean;
    rules_count: number;
    mt5_live_disabled: boolean;
  };
  learning: {
    verified_training_trades: number;
    river_samples: number;
    shadow_observations: number;
    losses_analyzed: number;
    avoidable_losses: number;
    drift_status: string;
    champion?: { model_name?: string; version?: string } | null;
  };
  events: {
    event_id: string;
    event_type: string;
    severity: string;
    message: string;
    timestamp_utc: string;
  }[];
}

export default function FullAutonomousPage() {
  const [sysStatus, setSysStatus] = useState<SystemStatusResponse | null>(null);
  const [backendError, setBackendError] = useState<string | null>(null);
  const [autoStatus, setAutoStatus] = useState<AutonomousStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [emergencyOpen, setEmergencyOpen] = useState(false);

  const fmtIST = (iso: string | null | undefined) => {
    if (!iso) return "--";
    try {
      return new Date(iso).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" }) + " IST";
    } catch {
      return iso;
    }
  };

  const refreshAll = useCallback(async () => {
    try {
      const [sRes, aRes] = await Promise.all([
        fetch(`${API_BASE}/api/v1/system/status`),
        fetch(`${API_BASE}/api/v1/autonomous/status`),
      ]);
      if (sRes.ok) {
        setSysStatus(await sRes.json());
        setBackendError(null);
      }
      if (aRes.ok) {
        setAutoStatus(await aRes.json());
      }
    } catch (err) {
      setBackendError(err instanceof Error ? err.message : "Backend unreachable");
    }
  }, []);

  useEffect(() => {
    void refreshAll();
    const timer = setInterval(() => void refreshAll(), 5000);
    return () => clearInterval(timer);
  }, [refreshAll]);

  const sendAction = async (action: string, confirm = false) => {
    setBusy(true);
    setMsg(`Button clicked: ${action.toUpperCase()} — sending request to backend...`);
    try {
      const res = await fetch(`${API_BASE}/api/v1/autonomous/control`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action, confirm }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        const errTxt = String(data.detail ?? `Action '${action}' failed.`);
        setMsg(errTxt);
        void fetch(`${API_BASE}/api/v1/voice/interaction-event`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ action: action.toUpperCase(), stage: "ERROR", summary: errTxt }),
        }).catch(() => {});
      } else {
        setMsg(`API accepted '${action.toUpperCase()}' (controller state=${String(data.state ?? "--")}). Verifying worker...`);
      }
      await refreshAll();
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Control request failed");
    } finally {
      setBusy(false);
    }
  };

  const st = autoStatus?.display_state ?? "CHECKING";

  return (
    <TerminalShell statusData={sysStatus} backendError={backendError}>
      <div className="space-y-4 font-mono text-xs">
        {/* Main Control Panel */}
        <section className="space-y-3 rounded-lg border border-slate-800 bg-[#0b101b] p-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h1 className="text-base font-semibold tracking-wide text-cyan-200">
                FULL AUTONOMOUS MODE — MASTER CONTROLLER
              </h1>
              <p className="text-[11px] text-slate-400">
                Unified M01–M24 Orchestrator • MT5_DEMO Only (MT5_LIVE Disabled) • 80%+ Calibrated Probability Gate
              </p>
            </div>
            <span
              className={`rounded border px-3 py-1 font-semibold ${
                autoStatus?.state === "RUNNING"
                  ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-300"
                  : autoStatus?.state === "PAUSED" || autoStatus?.state === "RECOVERING"
                    ? "border-amber-500/40 bg-amber-500/15 text-amber-300"
                    : autoStatus?.state === "EMERGENCY_STOP" || autoStatus?.state === "ERROR"
                      ? "border-rose-500/40 bg-rose-500/15 text-rose-300"
                      : "border-cyan-500/40 bg-cyan-500/10 text-cyan-200"
              }`}
            >
              {st}
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={() => void sendAction("start")}
              className="rounded border border-emerald-500/50 bg-emerald-500/20 px-4 py-1.5 font-semibold text-emerald-200 hover:bg-emerald-500/30 disabled:opacity-50"
            >
              START AUTONOMOUS
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => void sendAction("pause")}
              className="rounded border border-amber-500/40 bg-amber-500/15 px-3 py-1.5 text-amber-200 hover:bg-amber-500/25 disabled:opacity-50"
            >
              PAUSE
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => void sendAction("resume")}
              className="rounded border border-cyan-500/40 bg-cyan-500/15 px-3 py-1.5 text-cyan-200 hover:bg-cyan-500/25 disabled:opacity-50"
            >
              RESUME
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => void sendAction("stop")}
              className="rounded border border-slate-600 bg-slate-800 px-3 py-1.5 text-slate-200 hover:bg-slate-700 disabled:opacity-50"
            >
              STOP
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => setEmergencyOpen(true)}
              className="rounded border border-rose-500/50 bg-rose-500/20 px-3 py-1.5 font-semibold text-rose-200 hover:bg-rose-500/30 disabled:opacity-50"
            >
              EMERGENCY STOP
            </button>
          </div>

          {msg && (
            <div className="rounded border border-slate-700 bg-slate-900/70 px-3 py-1.5 text-cyan-200">
              {msg}
            </div>
          )}

          {autoStatus && !autoStatus.preflight.passed && (
            <div className="rounded border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-rose-200">
              Preflight Blockers: {autoStatus.preflight.blockers.join(" | ")}
            </div>
          )}

          {autoStatus && (
            <div className="grid gap-2 rounded border border-slate-800 bg-slate-900/50 p-2.5 text-[11px] md:grid-cols-4">
              <div>
                <div className="text-[10px] text-slate-400">Truthful Effective State</div>
                <div className="font-semibold text-cyan-300">
                  {autoStatus.effective_state ?? autoStatus.state}
                </div>
              </div>
              <div>
                <div className="text-[10px] text-slate-400">Worker Status</div>
                <div
                  className={
                    autoStatus.worker_status?.worker_running
                      ? "font-semibold text-emerald-300"
                      : "font-semibold text-rose-300"
                  }
                >
                  {autoStatus.worker_status?.label ?? "CHECKING"}
                </div>
              </div>
              <div>
                <div className="text-[10px] text-slate-400">Current Symbol / TF / Last Scan</div>
                <div className="text-slate-200">
                  {autoStatus.fund_manager.current_symbol ?? "MULTI"} /{" "}
                  {autoStatus.fund_manager.current_timeframe ?? "H1"} •{" "}
                  {fmtIST(autoStatus.fund_manager.last_scan_utc)}
                </div>
              </div>
              <div>
                <div className="text-[10px] text-slate-400">Signals (BUY/SELL/WAIT/REJ) • Orders (OK/FAIL)</div>
                <div className="text-slate-200">
                  {autoStatus.fund_manager.buy_signals ?? 0}/{autoStatus.fund_manager.sell_signals ?? 0}/
                  {autoStatus.fund_manager.wait_signals ?? 0}/{autoStatus.fund_manager.signals_rejected} •{" "}
                  {autoStatus.fund_manager.orders_accepted ?? 0}/{autoStatus.fund_manager.orders_rejected ?? 0}
                </div>
              </div>
              {autoStatus.worker_status?.cooldown_reason && (
                <div className="md:col-span-4 text-amber-300">
                  Cooldown Reason: {autoStatus.worker_status.cooldown_reason}
                  {autoStatus.worker_status.cooldown_remaining_sec != null
                    ? ` (Remaining: ${autoStatus.worker_status.cooldown_remaining_sec}s)`
                    : ""}
                  {autoStatus.fund_manager.next_scan_utc
                    ? ` • Next Scan: ${fmtIST(autoStatus.fund_manager.next_scan_utc)}`
                    : ""}
                </div>
              )}
              <div className="md:col-span-4 flex flex-wrap gap-4 border-t border-slate-800 pt-1 text-[10px] text-slate-300">
                <span>
                  Scan Coverage:{" "}
                  {autoStatus.market_intelligence.total_discovered > 0
                    ? (
                        (autoStatus.market_intelligence.unique_scanned /
                          autoStatus.market_intelligence.total_discovered) *
                        100
                      ).toFixed(1)
                    : "0.0"}
                  % ({autoStatus.market_intelligence.unique_scanned}/
                  {autoStatus.market_intelligence.total_discovered})
                </span>
                <span>Pre-M18 Rejections: {autoStatus.fund_manager.pre_m18_rejections ?? 0}</span>
                <span>
                  M18 Approvals/Rejections: {autoStatus.fund_manager.m18_approvals ?? 0}/
                  {autoStatus.fund_manager.m18_rejections ?? 0}
                </span>
                <span>
                  Current Blocker:{" "}
                  <span className="text-amber-300">
                    {autoStatus.fund_manager.current_pipeline_blocker ?? "NONE"}
                  </span>
                </span>
              </div>
            </div>
          )}

          {autoStatus?.workflow_stages && (
            <div className="grid grid-cols-2 gap-1.5 text-[10px] md:grid-cols-4 lg:grid-cols-5">
              {autoStatus.workflow_stages.map((ws) => (
                <div
                  key={ws.stage}
                  className="flex items-center justify-between rounded border border-slate-800 bg-slate-950/60 px-2 py-1"
                >
                  <span className="truncate text-slate-300">{ws.stage}</span>
                  <span
                    className={
                      ws.status === "COMPLETED" || ws.status === "ACTIVE"
                        ? "ml-1 font-semibold text-emerald-300"
                        : ws.status === "BLOCKED"
                        ? "ml-1 font-semibold text-rose-300"
                        : "ml-1 text-slate-400"
                    }
                  >
                    {ws.status}
                  </span>
                </div>
              ))}
            </div>
          )}
        </section>

        {autoStatus && (
          <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
            {/* Session Information */}
            <section className="space-y-1.5 rounded-lg border border-slate-800 bg-[#0b101b] p-3">
              <div className="font-semibold text-cyan-300">SESSION &amp; WORKER HEALTH</div>
              <div className="text-slate-300">Session ID: {autoStatus.session_id ?? "--"}</div>
              <div className="text-slate-400">Started: {fmtIST(autoStatus.session_started_utc)}</div>
              <div className="text-slate-400">Heartbeat: {fmtIST(autoStatus.last_heartbeat_utc)}</div>
              <div className="text-slate-400">Health Check: {fmtIST(autoStatus.last_health_check_utc)}</div>
              <div className="text-slate-300">
                Worker: {autoStatus.fund_manager.state} | Recoveries: {autoStatus.recovery_count}
              </div>
            </section>

            {/* Market Intelligence & Strategy */}
            <section className="space-y-1.5 rounded-lg border border-slate-800 bg-[#0b101b] p-3">
              <div className="font-semibold text-cyan-300">MARKET &amp; STRATEGY INTELLIGENCE</div>
              <div className="text-slate-300">
                Universe: {autoStatus.market_intelligence.unique_scanned}/{autoStatus.market_intelligence.total_discovered} (Batch #{autoStatus.market_intelligence.batch_number})
              </div>
              <div className="text-slate-300">
                Hunter: {autoStatus.market_intelligence.hunter_state ?? "--"} (Gate {Math.round(autoStatus.market_intelligence.min_calibrated_probability * 100)}%+)
              </div>
              <div className="text-slate-400">
                News Articles: {autoStatus.market_intelligence.news_articles_count} | Cycles: {autoStatus.fund_manager.cycles_completed}
              </div>
              <div className="text-slate-400">
                Signals Gen/Rej: {autoStatus.fund_manager.signals_generated} / {autoStatus.fund_manager.signals_rejected}
              </div>
            </section>

            {/* Trading (DEMO) & Risk */}
            <section className="space-y-1.5 rounded-lg border border-slate-800 bg-[#0b101b] p-3">
              <div className="font-semibold text-cyan-300">DEMO TRADING &amp; M18 RISK FIREWALL</div>
              <div className="text-slate-300">
                Open Pos: {autoStatus.fund_manager.open_positions_count} | Closed: {autoStatus.fund_manager.closed_trades_count}
              </div>
              <div className="text-slate-300">
                Realized Net: <PnLValue value={autoStatus.fund_manager.realized_net_pnl} currency="$" /> | Float:{" "}
                <PnLValue value={autoStatus.fund_manager.floating_pnl} currency="$" />
              </div>
              <div className="text-slate-400">
                Win Rate: {autoStatus.fund_manager.win_rate_pct.toFixed(1)}% | PF: {autoStatus.fund_manager.profit_factor.toFixed(2)}
              </div>
              <div className="text-emerald-300">
                M18 Rules: {autoStatus.risk.rules_count} | MT5 LIVE: {autoStatus.risk.mt5_live_disabled ? "DISABLED" : "ENABLED"}
              </div>
            </section>
          </div>
        )}

        {/* Self-Learning & Live Activity Log */}
        {autoStatus && (
          <div className="grid gap-4 md:grid-cols-2">
            <section className="space-y-1.5 rounded-lg border border-slate-800 bg-[#0b101b] p-3">
              <div className="font-semibold text-cyan-300">M21 SELF-LEARNING SUMMARY</div>
              <div className="text-slate-300">
                Verified Trades: {autoStatus.learning.verified_training_trades} | River Samples: {autoStatus.learning.river_samples}
              </div>
              <div className="text-slate-300">
                Shadow Observations: {autoStatus.learning.shadow_observations} | Drift: {autoStatus.learning.drift_status}
              </div>
              <div className="text-slate-300">
                Losses Analyzed: {autoStatus.learning.losses_analyzed} (Avoidable: {autoStatus.learning.avoidable_losses})
              </div>
              <div className="text-slate-400">
                Champion: {autoStatus.learning.champion?.model_name ?? "Baseline"} (v{autoStatus.learning.champion?.version ?? "1.0.0"})
              </div>
            </section>

            <section className="space-y-1.5 rounded-lg border border-slate-800 bg-[#0b101b] p-3">
              <div className="font-semibold text-cyan-300">LIVE AUTONOMOUS ACTIVITY LOG</div>
              <div className="max-h-36 overflow-auto space-y-1 text-[11px]">
                {autoStatus.events.length === 0 ? (
                  <div className="text-slate-500">No autonomous session events recorded yet.</div>
                ) : (
                  autoStatus.events.map((ev) => (
                    <div key={ev.event_id} className="border-b border-slate-800/50 pb-1 text-slate-300">
                      <span className="text-cyan-300">[{ev.event_type}]</span> {ev.message}{" "}
                      <span className="text-[10px] text-slate-500">{fmtIST(ev.timestamp_utc)}</span>
                    </div>
                  ))
                )}
              </div>
            </section>
          </div>
        )}

        {emergencyOpen && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4">
            <div className="max-w-md space-y-3 rounded border border-rose-500/50 bg-[#0b101b] p-4 text-xs text-slate-200 shadow-xl">
              <div className="font-semibold text-rose-300">Confirm EMERGENCY STOP</div>
              <p className="text-slate-300">
                This will immediately block all new autonomous order submissions and activate the M18 Global Emergency Kill Switch.
              </p>
              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setEmergencyOpen(false)}
                  className="rounded border border-slate-700 bg-slate-900 px-3 py-1 text-slate-300"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={async () => {
                    setEmergencyOpen(false);
                    await sendAction("emergency_stop", true);
                  }}
                  className="rounded border border-rose-500/50 bg-rose-500/25 px-3 py-1 font-semibold text-rose-200"
                >
                  Confirm EMERGENCY STOP
                </button>
              </div>
            </div>
          </div>
        )}
      </div>
    </TerminalShell>
  );
}
