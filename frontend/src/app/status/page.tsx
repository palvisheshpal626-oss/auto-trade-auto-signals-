"use client";

import { RefreshCw } from "lucide-react";
import { FuturisticAIRobot } from "@/components/FuturisticAIRobot";
import { StatusBadge } from "@/components/StatusBadge";
import { TerminalShell } from "@/components/TerminalShell";
import { deriveRobotState } from "@/lib/robotState";
import { useSystemStatus } from "@/lib/useSystemStatus";

export default function SystemStatusPage() {
  const { data, error, loading, refresh } = useSystemStatus();
  const apiFreshSec = data?.timestamp_utc
    ? Math.max(0, Math.round((Date.now() - new Date(data.timestamp_utc).getTime()) / 1000))
    : null;
  const overallHealth = error
    ? "DISCONNECTED"
    : !data
      ? "CHECKING"
      : apiFreshSec != null && apiFreshSec > 60
        ? "DATA_STALE"
        : data.services.mt5.status !== "connected"
          ? "DEGRADED"
          : "HEALTHY";

  const serviceEntries: Array<{
    name: string;
    info: {
      status: string;
      path?: string;
      journal_mode?: string;
      integrity_check?: string;
      version?: string;
      latency_ms?: number;
      error?: string;
      note?: string;
    };
  }> = data
    ? [
        { name: "Frontend Workstation (Next.js)", info: { status: "healthy", note: "127.0.0.1:3000 active" } },
        { name: "Backend API (FastAPI)", info: { status: error ? "disconnected" : data.status, note: apiFreshSec != null ? `Snapshot age: ${apiFreshSec}s` : undefined } },
        { name: "SQLite (Tier 3 WAL)", info: data.services.sqlite },
        { name: "DuckDB (Tier 2 Analytical)", info: data.services.duckdb },
        { name: "Redis (Tier 1 Cache)", info: data.services.redis },
        { name: "Supabase (Tier 4 Cloud)", info: data.services.supabase },
        { name: "MetaTrader 5 (IPC Bridge)", info: data.services.mt5 },
      ]
    : [];

  return (
    <TerminalShell statusData={data} backendError={error}>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-800/80 pb-4">
          <div>
            <h1 className="text-lg font-semibold tracking-tight text-slate-100">
              System Status & Diagnostics
            </h1>
            <p className="text-xs text-slate-400">
              Verified infrastructure probes and 24-module blueprint readiness
            </p>
          </div>
          <div className="flex items-center gap-3">
            <FuturisticAIRobot
              telemetry={deriveRobotState({ systemStatus: data, backendError: error })}
              variant="avatar"
              showHudPanels={false}
              testId="status-ai-robot"
            />
            <StatusBadge status={overallHealth} />
            <button
              type="button"
              onClick={() => void refresh()}
              className="inline-flex items-center gap-2 rounded border border-slate-700 bg-slate-900 px-3 py-1.5 font-mono text-xs text-slate-200 hover:border-cyan-500/50 hover:text-cyan-300"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
              Run Probes
            </button>
          </div>
        </div>

        {/* Service Diagnostics */}
        <div className="space-y-3">
          <h2 className="font-mono text-xs font-semibold uppercase tracking-wider text-slate-400">
            Infrastructure Health Probes
          </h2>
          <div className="grid gap-3 md:grid-cols-2">
            {serviceEntries.map(({ name, info }) => (
              <div key={name} className="rounded border border-slate-800 bg-[#0d131f] p-4">
                <div className="flex items-center justify-between">
                  <span className="text-sm font-medium text-slate-100">{name}</span>
                  <StatusBadge status={info.status} />
                </div>
                <dl className="mt-3 space-y-1 font-mono text-[11px] text-slate-400">
                  {info.path && (
                    <div className="flex justify-between gap-2">
                      <dt>Path:</dt>
                      <dd className="truncate text-slate-300">{info.path}</dd>
                    </div>
                  )}
                  {info.journal_mode && (
                    <div className="flex justify-between gap-2">
                      <dt>Journal / Integrity:</dt>
                      <dd className="text-slate-300">
                        {info.journal_mode.toUpperCase()} / {info.integrity_check}
                      </dd>
                    </div>
                  )}
                  {info.version && (
                    <div className="flex justify-between gap-2">
                      <dt>Version:</dt>
                      <dd className="text-slate-300">{info.version}</dd>
                    </div>
                  )}
                  {info.latency_ms != null && (
                    <div className="flex justify-between gap-2">
                      <dt>Latency:</dt>
                      <dd className="text-slate-300 tabular-nums">{info.latency_ms} ms</dd>
                    </div>
                  )}
                  {info.error && (
                    <div className="mt-2 rounded bg-rose-500/10 p-2 text-rose-300">
                      {info.error}
                    </div>
                  )}
                  {info.note && !info.error && (
                    <div className="mt-2 rounded bg-slate-900 p-2 text-slate-300">{info.note}</div>
                  )}
                </dl>
              </div>
            ))}
          </div>
        </div>

        {/* 24-Module Blueprint Registry */}
        {data?.modules && (
          <div className="space-y-3">
            <h2 className="font-mono text-xs font-semibold uppercase tracking-wider text-slate-400">
              Master Blueprint Module Boundaries (M01–M24)
            </h2>
            <div className="overflow-x-auto rounded border border-slate-800 bg-[#0d131f]">
              <table className="w-full text-left font-mono text-xs">
                <thead className="border-b border-slate-800 bg-[#090d16] text-[11px] uppercase text-slate-400">
                  <tr>
                    <th className="px-4 py-2.5">Module</th>
                    <th className="px-4 py-2.5">Subsystem</th>
                    <th className="px-4 py-2.5">Layer</th>
                    <th className="px-4 py-2.5">Phase 1 State</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {data.modules.map((mod) => (
                    <tr key={mod.id} className="hover:bg-slate-800/30">
                      <td className="px-4 py-2 font-semibold text-cyan-300">{mod.id}</td>
                      <td className="px-4 py-2 text-slate-200">{mod.name}</td>
                      <td className="px-4 py-2 text-slate-400">{mod.layer}</td>
                      <td className="px-4 py-2">
                        <StatusBadge status={mod.status} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
    </TerminalShell>
  );
}
