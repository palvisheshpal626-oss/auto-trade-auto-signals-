"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Activity,
  BarChart3,
  Bell,
  Brain,
  CandlestickChart,
  Cpu,
  LayoutDashboard,
  Menu,
  Mic,
  OctagonAlert,
  Settings,
  ShieldAlert,
  Volume2,
  VolumeX,
  X,
  Sliders,
} from "lucide-react";
import { getApiBaseUrl } from "@/lib/api";
import { useTerminalPreferences } from "@/lib/preferences";
import { deriveRobotState } from "@/lib/robotState";
import type { SystemStatusResponse } from "@/lib/types";
import { FuturisticAIRobot } from "./FuturisticAIRobot";
import { StatusBadge } from "./StatusBadge";

interface TerminalShellProps {
  statusData: SystemStatusResponse | null;
  backendError: string | null;
  children: React.ReactNode;
}

const NAV_GROUPS = [
  {
    label: "Command & Markets",
    items: [
      { href: "/", title: "Overview", icon: LayoutDashboard, active: true },
      { href: "/autonomous", title: "Full Autonomous Mode", icon: Cpu, active: true },
      { href: "/fund-manager", title: "AI Fund Manager", icon: Brain, active: true },
      { href: "/trading", title: "Trading Workspace (MT5)", icon: CandlestickChart, active: true },
      { href: "/opportunities", title: "Best Trade Opportunity", icon: Activity, active: true },
      { href: "/active-trades", title: "My Active Trades & Monitors", icon: Bell, active: true },
      { href: "/crypto-futures", title: "Crypto Futures Intelligence", icon: Activity, active: true },
      { href: "/scanner", title: "Market Scanner (M02)", icon: BarChart3, active: true },
      { href: "/market", title: "Market Data (M01)", icon: BarChart3, active: true },
      { href: "/data-intelligence", title: "Data Intelligence", icon: Activity, active: true },
      { href: "/status", title: "System Status", icon: Activity, active: true },
    ],
  },
  {
    label: "Chart & Microstructure",
    items: [
      { href: "/charts", title: "Advanced Charts (M03-M04)", icon: CandlestickChart, active: true },
      { href: "/order-flow", title: "Order Flow (M07-M08)", icon: Activity, active: true },
    ],
  },
  {
    label: "Intelligence & AI",
    items: [
      { href: "/news", title: "News & Macro (M09-M10)", icon: Brain, active: true },
      { href: "/ai", title: "AI Research & 15 Agents (M11)", icon: Cpu, active: true },
    ],
  },
  {
    label: "Strategy & Lab",
    items: [
      { href: "/quant-research", title: "Quant Research Lab", icon: BarChart3, active: true },
      { href: "/strategies", title: "Strategy Lab (M12-M14)", icon: Cpu, active: true },
      { href: "/backtesting", title: "Backtesting Lab (M15)", icon: BarChart3, active: true },
      { href: "/optimizer", title: "Parameter Optimizer (M16)", icon: Sliders, active: true },
      { href: "/paper", title: "Paper Trading (M17)", icon: Activity, active: true },
    ],
  },
  {
    label: "Execution & Risk",
    items: [
      { href: "/capital", title: "My Trading Account & Capital", icon: Sliders, active: true },
      { href: "/risk", title: "Risk Firewall (M18)", icon: ShieldAlert, active: true },
      { href: "/execution", title: "MT5 Execution (M19)", icon: Cpu, active: true },
    ],
  },
  {
    label: "System & Ops",
    items: [
      { href: "/portfolio", title: "Portfolio & Learning (M20-M21)", icon: BarChart3, active: true },
      { href: "/logs", title: "Audit Logs & Sync (M23-M24)", icon: Sliders, active: true },
      { href: "/settings", title: "Settings Foundation", icon: Settings, active: true },
    ],
  },
];

export function TerminalShell({ statusData, backendError, children }: TerminalShellProps) {
  const pathname = usePathname();
  const mt5 = statusData?.services.mt5;
  const acct = mt5?.account;
  const [killBusy, setKillBusy] = useState(false);
  const [killActive, setKillActive] = useState(false);
  const [fmSummary, setFmSummary] = useState<{
    state: string;
    auto_enabled: boolean;
    cycles_completed: number;
    hunter_state?: string;
  } | null>(null);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [eventOpen, setEventOpen] = useState(false);
  const [eventFilter, setEventFilter] = useState<string>("ALL");
  const {
    prefs,
    updateSound,
    audioPermission,
    enableSounds,
    voiceUnlocked,
    enableVoice,
    events,
    unreadCount,
    pushEvent,
    markAllRead,
    clearEvents,
  } = useTerminalPreferences();
  const prevMt5Ref = useRef<string | null>(null);
  const [floatingCollapsed, setFloatingCollapsed] = useState(false);
  const [aiSidePanelOpen, setAiSidePanelOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [liveTelemetry, setLiveTelemetry] = useState<{
    hbCycle?: number;
    hbId?: number;
    wsPersisted?: number;
    wsRaw?: number;
    wsReconnects?: number;
    l2Rows?: number;
    l2Symbols?: number;
    l2Gaps?: number;
  }>({});
  const showFloatingRobot =
    prefs.robotEnabled &&
    prefs.robotFloatingEnabled &&
    !aiSidePanelOpen &&
    !["/", "/fund-manager", "/opportunities", "/status"].includes(pathname);

  useEffect(() => {
    const cur = mt5?.status ?? null;
    if (cur && prevMt5Ref.current && prevMt5Ref.current !== cur) {
      if (cur === "connected") {
        pushEvent({
          category: "Connection",
          severity: "success",
          title: "MT5 Connected",
          detail: `Connected to ${acct?.server ?? "MT5"} (${acct?.login ?? ""})`,
          soundType: "MT5_RECONNECTED",
          eventId: `mt5-conn-${Date.now()}`,
        });
      } else if (cur === "disconnected" || cur === "unavailable") {
        pushEvent({
          category: "Connection",
          severity: "error",
          title: "MT5 Disconnected",
          detail: `Terminal status changed to ${cur}`,
          soundType: "MT5_DISCONNECTED",
          eventId: `mt5-disc-${Date.now()}`,
        });
      }
    }
    if (cur) prevMt5Ref.current = cur;
  }, [mt5?.status, acct?.server, acct?.login, pushEvent]);

  useEffect(() => {
    let active = true;
    const pollGlobal = () => {
      fetch(`${getApiBaseUrl()}/api/v1/risk/kill-switch`)
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => {
          if (active && d) {
            setKillActive(Boolean(d.global_emergency_stop));
          }
        })
        .catch(() => {});
      fetch(`${getApiBaseUrl()}/api/v1/fund-manager/overview`)
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => {
          if (active && d) {
            setFmSummary({
              state: String(d.state ?? "STOPPED"),
              auto_enabled: Boolean(d.auto_enabled),
              cycles_completed: Number(d.cycles_completed ?? 0),
              hunter_state: d.hunter_state ? String(d.hunter_state) : undefined,
            });
          }
        })
        .catch(() => {});
      fetch(`${getApiBaseUrl()}/api/v1/shadow-live/status`)
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => {
          if (active && d?.worker_latest_heartbeat) {
            setLiveTelemetry((prev) => ({
              ...prev,
              hbCycle: Number(d.worker_latest_heartbeat.cycle_number ?? 0),
              hbId: Number(d.worker_latest_heartbeat.heartbeat_id ?? 0),
            }));
          }
        })
        .catch(() => {});
      fetch(`${getApiBaseUrl()}/api/v1/shadow-live/ws-status`)
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => {
          if (active && d?.latest) {
            setLiveTelemetry((prev) => ({
              ...prev,
              wsPersisted: Number(d.latest.persisted_events ?? d.latest.events_persisted ?? 0),
              wsRaw: Number(d.latest.raw_events ?? d.latest.events_received ?? 0),
              wsReconnects: Number(d.latest.reconnect_count ?? 0),
            }));
          }
        })
        .catch(() => {});
      fetch(`${getApiBaseUrl()}/api/v1/shadow-live/l2-depth`)
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => {
          if (active && d) {
            const syms = Array.isArray(d.symbols) ? d.symbols : [];
            setLiveTelemetry((prev) => ({
              ...prev,
              l2Rows: Number(d.total_rows ?? 0),
              l2Symbols: syms.length,
              l2Gaps: syms.reduce((acc: number, s: { total_gaps?: number }) => acc + Number(s.total_gaps ?? 0), 0),
            }));
          }
        })
        .catch(() => {});
    };
    pollGlobal();
    const timer = setInterval(pollGlobal, 8000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [pathname]);

  async function triggerKillSwitch() {
    setKillBusy(true);
    try {
      const res = await fetch(`${getApiBaseUrl()}/api/v1/risk/kill-switch/activate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          scope: "GLOBAL",
          reason: "Operator clicked header Emergency Kill Switch",
          confirm: true,
        }),
      });
      if (res.ok) setKillActive(true);
    } catch {
      // Ignore if backend unreachable
    } finally {
      setKillBusy(false);
    }
  }

  return (
    <div className={`flex min-h-screen flex-col bg-[var(--bg-canvas)] text-[var(--text-primary)] ${prefs.holographicBgEnabled ? "terminal-holo-grid" : ""}`}>
      {/* Persistent Top Command Bar — UI v2.0 */}
      <header className="sticky top-0 z-30 flex flex-wrap items-center justify-between gap-3 border-b border-[#00e5ff]/25 bg-gradient-to-r from-[#0e1525]/95 via-[#111b30]/95 to-[#0e1525]/95 px-4 py-3 shadow-[0_6px_24px_-12px_rgba(0,229,255,0.35)] backdrop-blur-md">
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={() => setMobileNavOpen((prev) => !prev)}
            className="rounded-lg border border-[#293a55] bg-[#141e32] p-1.5 text-[#94a3b8] md:hidden"
            aria-label="Toggle navigation"
          >
            {mobileNavOpen ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
          </button>
          <div className="flex h-9 w-9 items-center justify-center rounded-xl border border-[#00e5ff]/50 bg-gradient-to-br from-[#00e5ff]/25 via-[#3b82f6]/25 to-[#a855f7]/30 text-xs font-extrabold tracking-tight text-[#f1f5ff] shadow-[0_0_18px_-4px_rgba(0,229,255,0.55)]">
            AI
          </div>
          <div>
            <div className="flex items-center gap-2">
              <span className="bg-gradient-to-r from-[#f1f5ff] via-[#00e5ff] to-[#a855f7] bg-clip-text text-[15px] font-bold tracking-tight text-transparent">
                AI Autonomous Trading Terminal
              </span>
              <span
                data-testid="ui-revision-badge"
                className="rounded-md border border-[#00e5ff]/45 bg-[#00e5ff]/15 px-2 py-0.5 text-[10px] font-bold tracking-wider text-[#00e5ff]"
              >
                UI v2.0
              </span>
              <span className="rounded-md border border-[#a855f7]/40 bg-[#a855f7]/15 px-1.5 py-0.5 text-[10px] font-semibold text-[#d8b4fe]">
                M01–M24
              </span>
            </div>
            <p className="text-[11px] font-medium text-[#94a3b8]">
              Institutional Command Center • Electric Cyan Edition • 127.0.0.1
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-4 font-mono text-xs">
          <div className="flex items-center gap-2">
            <span className="text-slate-400">BACKEND:</span>
            {backendError ? (
              <StatusBadge status="disconnected" />
            ) : statusData ? (
              <StatusBadge status={statusData.status} />
            ) : (
              <StatusBadge status="checking" />
            )}
          </div>

          <div className="flex items-center gap-2">
            <span className="text-slate-400">MT5:</span>
            <StatusBadge status={mt5?.status ?? (backendError ? "unavailable" : "checking")} />
          </div>

          <div className="hidden items-center gap-3 border-l border-slate-800 pl-4 md:flex tabular-nums">
            <div>
              <span className="text-slate-500">BAL: </span>
              <span className="text-slate-200">
                {acct?.balance != null ? `${acct.balance.toFixed(2)} ${acct.currency ?? ""}` : "--"}
              </span>
            </div>
            <div>
              <span className="text-slate-500">EQ: </span>
              <span className="text-slate-200">
                {acct?.equity != null ? `${acct.equity.toFixed(2)} ${acct.currency ?? ""}` : "--"}
              </span>
            </div>
          </div>

          <div className="relative flex items-center gap-2 border-l border-slate-800 pl-4">
            <Link
              href="/fund-manager"
              title="MT5 FundManager Auto-Trader (separate from Crypto Futures Shadow Scanner)"
              className={`rounded border px-2 py-0.5 text-[11px] transition-colors ${
                fmSummary?.auto_enabled
                  ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-300"
                  : "border-slate-700 bg-slate-900 text-slate-400"
              }`}
            >
              MT5 AUTO: {fmSummary?.auto_enabled ? `${fmSummary.state} • #${fmSummary.cycles_completed}` : "STOPPED"}
            </Link>
            <span className="rounded border border-cyan-500/30 bg-cyan-500/10 px-2 py-0.5 text-[11px] text-cyan-300">
              MODE: {acct?.trade_mode ?? statusData?.trading_mode ?? "PAPER"}
            </span>
            <button
              type="button"
              onClick={() => {
                if (audioPermission !== "ready") {
                  void enableSounds();
                } else {
                  updateSound({ muted: !prefs.sound.muted });
                }
              }}
              title={
                audioPermission !== "ready"
                  ? "Enable Browser Trading Sounds"
                  : prefs.sound.muted
                    ? "Unmute Sounds"
                    : "Mute Sounds"
              }
              className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 text-[11px] transition-colors ${
                audioPermission === "ready" && !prefs.sound.muted && prefs.sound.masterEnabled
                  ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-300"
                  : "border-slate-700 bg-slate-900 text-slate-400 hover:text-slate-200"
              }`}
            >
              {prefs.sound.muted || !prefs.sound.masterEnabled ? (
                <VolumeX className="h-3.5 w-3.5" />
              ) : (
                <Volume2 className="h-3.5 w-3.5" />
              )}
              <span className="hidden sm:inline">
                {audioPermission !== "ready"
                  ? "Enable Sound"
                  : prefs.sound.muted
                    ? "Muted"
                    : "Sound ON"}
              </span>
            </button>
            <button
              type="button"
              data-testid="enable-ai-voice-btn"
              onClick={() => void enableVoice()}
              title={voiceUnlocked ? "AI Voice Ready" : "Click to unlock browser AudioContext for AI Robot Voice"}
              className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 text-[11px] transition-colors ${
                voiceUnlocked
                  ? "border-cyan-500/40 bg-cyan-500/15 text-cyan-200"
                  : "border-amber-500/40 bg-amber-500/15 text-amber-200 hover:bg-amber-500/25"
              }`}
            >
              <Mic className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">
                {voiceUnlocked ? "VOICE READY" : "ENABLE FEMALE AI VOICE"}
              </span>
            </button>
            <button
              type="button"
              data-testid="toggle-ai-side-panel-btn"
              onClick={() => setAiSidePanelOpen((v) => !v)}
              title="Toggle Large Female AI Android Side Panel"
              className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 text-[11px] transition-colors ${
                aiSidePanelOpen
                  ? "border-purple-400/60 bg-purple-500/25 text-purple-100"
                  : "border-purple-500/40 bg-purple-500/10 text-purple-200 hover:bg-purple-500/20"
              }`}
            >
              <span className="hidden sm:inline">{aiSidePanelOpen ? "HIDE AI PANEL" : "EXPAND AI"}</span>
              <span className="sm:hidden">AI</span>
            </button>
            <button
              type="button"
              onClick={() => {
                setEventOpen((p) => !p);
                markAllRead();
              }}
              title="In-App Event Center"
              className="relative inline-flex items-center rounded border border-slate-700 bg-slate-900 p-1 text-slate-300 hover:border-cyan-500/40 hover:text-cyan-200"
            >
              <Bell className="h-3.5 w-3.5" />
              {unreadCount > 0 && (
                <span className="ml-1 rounded-full bg-cyan-500 px-1.5 text-[10px] font-bold text-slate-950">
                  {unreadCount}
                </span>
              )}
            </button>
            <button
              type="button"
              disabled={killBusy}
              onClick={() => void triggerKillSwitch()}
              title="Activate Global Emergency Kill Switch (M18)"
              className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 text-[11px] font-semibold transition-colors ${
                killActive
                  ? "border-rose-500 bg-rose-600/30 text-rose-200"
                  : "border-rose-500/40 bg-rose-500/10 text-rose-300 hover:bg-rose-500/20"
              }`}
            >
              <OctagonAlert className="h-3 w-3" />
              {killActive ? "KILL SWITCH ACTIVE" : killBusy ? "HALTING..." : "KILL SWITCH"}
            </button>
            {eventOpen && (
              <div className="terminal-enter absolute right-0 top-9 z-50 w-80 rounded border border-slate-700 bg-[#0b101b] p-3 shadow-2xl">
                <div className="mb-2 flex items-center justify-between border-b border-slate-800 pb-2">
                  <strong className="text-slate-100">In-App Event Center ({events.length})</strong>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => {
                        if (window.confirm("Clear in-app event history?")) clearEvents();
                      }}
                      className="text-[10px] text-rose-300 hover:underline"
                    >
                      Clear
                    </button>
                    <button
                      type="button"
                      onClick={() => setEventOpen(false)}
                      className="text-[10px] text-slate-400 hover:text-slate-200"
                    >
                      Close
                    </button>
                  </div>
                </div>
                <div className="mb-2 flex flex-wrap gap-1">
                  {["ALL", "Trading", "Signals", "Execution", "Risk", "Connection"].map((c) => (
                    <button
                      key={c}
                      type="button"
                      onClick={() => setEventFilter(c)}
                      className={`rounded px-1.5 py-0.5 text-[10px] ${
                        eventFilter === c
                          ? "bg-cyan-500/20 text-cyan-200"
                          : "bg-slate-900 text-slate-400"
                      }`}
                    >
                      {c}
                    </button>
                  ))}
                </div>
                <div className="max-h-64 space-y-1.5 overflow-y-auto text-[11px]">
                  {events.filter((e) => eventFilter === "ALL" || e.category === eventFilter).length === 0 ? (
                    <p className="py-4 text-center text-slate-500">No recorded terminal events yet.</p>
                  ) : (
                    events
                      .filter((e) => eventFilter === "ALL" || e.category === eventFilter)
                      .map((ev) => (
                        <div key={ev.id} className="rounded border border-slate-800 bg-[#090d16] p-2">
                          <div className="flex items-center justify-between text-[10px] text-slate-400">
                            <span>{ev.category}</span>
                            <span>{ev.timestamp_utc.slice(11, 19)}</span>
                          </div>
                          <div className="font-semibold text-slate-200">{ev.title}</div>
                          <div className="text-[10px] text-slate-400">{ev.detail}</div>
                        </div>
                      ))
                  )}
                </div>
              </div>
            )}
          </div>
        </div>
      </header>

      {/* Main Layout: Sidebar + Content */}
      <div className="flex flex-1 flex-col md:flex-row">
        <aside
          className={`${
            mobileNavOpen ? "block" : "hidden"
          } w-full border-b border-[var(--border-subtle)] bg-[#080d17] p-3 md:block md:shrink-0 md:border-b-0 md:border-r transition-all duration-150 ${
            sidebarCollapsed ? "md:w-16" : "md:w-60"
          }`}
        >
          <div className="mb-3 hidden items-center justify-between md:flex">
            {!sidebarCollapsed && (
              <span className="font-mono text-[10px] font-semibold uppercase tracking-widest text-[#00d9ff]/80">
                Navigation
              </span>
            )}
            <button
              type="button"
              onClick={() => setSidebarCollapsed((v) => !v)}
              title={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-1.5 py-0.5 font-mono text-[10px] text-[var(--text-secondary)] hover:border-[#00d9ff]/40 hover:text-[#00d9ff]"
            >
              {sidebarCollapsed ? "»" : "«"}
            </button>
          </div>
          <nav className="space-y-4">
            {NAV_GROUPS.map((group) => (
              <div key={group.label}>
                {!sidebarCollapsed && (
                  <p className="mb-1.5 px-2 font-mono text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                    {group.label}
                  </p>
                )}
                <div className="space-y-0.5">
                  {group.items.map((item) => {
                    const Icon = item.icon;
                    const isCurrent = item.active && pathname === item.href;
                    if (!item.active) {
                      return (
                        <div
                          key={item.title}
                          className="flex cursor-not-allowed items-center gap-2.5 rounded px-2.5 py-1.5 text-xs text-slate-600"
                        >
                          <Icon className="h-3.5 w-3.5 shrink-0" />
                          {!sidebarCollapsed && <span>{item.title}</span>}
                        </div>
                      );
                    }
                    return (
                      <Link
                        key={item.href}
                        href={item.href}
                        title={sidebarCollapsed ? item.title : undefined}
                        className={`flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-xs font-medium transition-all ${
                          isCurrent
                            ? "border-l-2 border-[#00e5ff] bg-gradient-to-r from-[#00e5ff]/20 via-[#3b82f6]/15 to-[#a855f7]/10 text-[#f1f5ff] shadow-[0_0_16px_-8px_rgba(0,229,255,0.65)]"
                            : "text-[#94a3b8] hover:bg-[#19263d] hover:text-[#f1f5ff]"
                        }`}
                      >
                        <Icon className="h-3.5 w-3.5 shrink-0" />
                        {!sidebarCollapsed && <span className="truncate">{item.title}</span>}
                      </Link>
                    );
                  })}
                </div>
              </div>
            ))}
          </nav>
        </aside>

        <main className="flex-1 p-4 md:p-6">{children}</main>

        {aiSidePanelOpen && (
          <aside
            data-testid="ai-android-side-panel"
            className="w-full shrink-0 border-t border-purple-500/30 bg-[var(--bg-surface)] p-3 lg:w-[520px] lg:border-l lg:border-t-0"
          >
            <div className="w-full">
              <FuturisticAIRobot
                telemetry={deriveRobotState({ systemStatus: statusData, backendError })}
                variant="panel"
                showHudPanels={true}
                isSidePanel={true}
                onCloseSidePanel={() => setAiSidePanelOpen(false)}
                testId="side-panel-ai-robot"
              />
            </div>
          </aside>
        )}
      </div>

      {showFloatingRobot && (
        <div className="fixed bottom-4 right-4 z-40">
          {floatingCollapsed ? (
            <button
              type="button"
              onClick={() => setFloatingCollapsed(false)}
              className="rounded-full border border-cyan-500/40 bg-[var(--bg-surface)]/95 px-3 py-1.5 font-mono text-[11px] font-semibold text-cyan-300 shadow-lg backdrop-blur hover:border-cyan-400"
            >
              AI Core ▲
            </button>
          ) : (
            <div className="relative">
              <button
                type="button"
                title="Collapse AI Assistant"
                onClick={() => setFloatingCollapsed(true)}
                className="absolute -right-1.5 -top-1.5 z-50 rounded-full border border-slate-700 bg-slate-900 px-1.5 py-0.5 text-[10px] text-slate-400 hover:text-slate-100"
              >
                ×
              </button>
              <FuturisticAIRobot
                telemetry={deriveRobotState({ systemStatus: statusData, backendError })}
                variant="avatar"
                showHudPanels={false}
                onOpenSidePanel={() => setAiSidePanelOpen(true)}
                testId="floating-ai-robot"
              />
            </div>
          )}
        </div>
      )}
      {/* Live Institutional Bottom Status Bar */}
      <footer
        data-testid="terminal-bottom-status-bar"
        className="sticky bottom-0 z-20 flex flex-wrap items-center justify-between gap-3 border-t border-[var(--border-subtle)] bg-[#070c16]/95 px-4 py-1.5 font-mono text-[10px] text-[var(--text-secondary)] backdrop-blur tabular-nums"
      >
        <div className="flex flex-wrap items-center gap-4">
          <span>
            API:{" "}
            <strong className={backendError ? "text-[#ff5263]" : "text-[#00d68f]"}>
              {backendError ? "OFFLINE" : statusData ? String(statusData.status).toUpperCase() : "CHECKING"}
            </strong>
          </span>
          <span>
            SHADOW HB:{" "}
            <strong className="text-[#00d9ff]">
              {liveTelemetry.hbCycle != null ? `C${liveTelemetry.hbCycle} / #${liveTelemetry.hbId}` : "--"}
            </strong>
          </span>
          <span>
            WS:{" "}
            <strong className="text-[#eaf2ff]">
              {liveTelemetry.wsRaw != null ? `${liveTelemetry.wsPersisted}/${liveTelemetry.wsRaw} (R${liveTelemetry.wsReconnects ?? 0})` : "--"}
            </strong>
          </span>
          <span>
            L2:{" "}
            <strong className="text-[#8b5cf6]">
              {liveTelemetry.l2Symbols != null ? `${liveTelemetry.l2Symbols} SYM • ${liveTelemetry.l2Rows} ROWS • ${liveTelemetry.l2Gaps ?? 0} GAPS` : "--"}
            </strong>
          </span>
        </div>
        <div className="flex items-center gap-3">
          <span className="rounded border border-[#ffb547]/40 bg-[#ffb547]/10 px-1.5 py-0.5 text-[#ffb547]">
            DATA_ONLY • SHADOW • WAIT
          </span>
        </div>
      </footer>
    </div>
  );
}
