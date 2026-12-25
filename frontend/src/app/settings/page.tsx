"use client";

import { useEffect, useState } from "react";
import { Mic, Play, Volume2 } from "lucide-react";
import { GlobalMarketSelector } from "@/components/GlobalMarketSelector";
import { TerminalShell } from "@/components/TerminalShell";
import { fetchSystemSettings, getApiBaseUrl } from "@/lib/api";
import { useTerminalPreferences } from "@/lib/preferences";
import { SOUND_EVENTS, type SoundCategory, type SoundMode } from "@/lib/soundEngine";
import {
  DEFAULT_VOICE_SETTINGS,
  VOICE_CATEGORIES,
  voiceEngine,
  type AnnouncementFrequency,
  type VoiceLanguage,
  type VoiceProvider,
} from "@/lib/voiceEngine";
import type { SystemSettingsResponse } from "@/lib/types";
import { useSystemStatus } from "@/lib/useSystemStatus";

export default function SettingsPage() {
  const { data: statusData, error: statusError } = useSystemStatus();
  const [settingsData, setSettingsData] = useState<SystemSettingsResponse | null>(null);
  const [settingsError, setSettingsError] = useState<string | null>(null);
  const { prefs, updatePrefs, updateSound, updateVoice, audioPermission, enableSounds, previewSound } =
    useTerminalPreferences();
  const [voiceStatus, setVoiceStatus] = useState<{
    providers?: Record<string, string>;
    notes?: Record<string, string>;
    piper_models?: string[];
  } | null>(null);
  const [voiceTestMsg, setVoiceTestMsg] = useState<string | null>(null);
  const voiceCfg = prefs.voice ?? DEFAULT_VOICE_SETTINGS;

  useEffect(() => {
    fetch(`${getApiBaseUrl()}/api/v1/voice/status`, { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => { if (d) setVoiceStatus(d); })
      .catch(() => {});
  }, []);

  useEffect(() => {
    fetchSystemSettings()
      .then(setSettingsData)
      .catch((err) =>
        setSettingsError(err instanceof Error ? err.message : "Failed to load settings")
      );
  }, []);

  const cfg = settingsData?.settings;

  return (
    <TerminalShell statusData={statusData} backendError={statusError}>
      <div className="space-y-6">
        <div className="border-b border-slate-800/80 pb-4">
          <h1 className="text-lg font-semibold tracking-tight text-slate-100">
            Settings Foundation
          </h1>
          <p className="text-xs text-slate-400">
            Secret-safe runtime configuration loaded from local backend `.env` (secrets are masked
            and never sent to the browser)
          </p>
        </div>

        {settingsError && (
          <div className="rounded border border-rose-500/40 bg-rose-500/10 p-3 font-mono text-xs text-rose-200">
            {settingsError}
          </div>
        )}

        {cfg && (
          <div className="grid gap-4 md:grid-cols-2">
            <div className="rounded border border-slate-800 bg-[#0d131f] p-4">
              <h2 className="font-mono text-xs font-semibold uppercase tracking-wider text-slate-300">
                MetaTrader 5 Configuration
              </h2>
              <dl className="mt-3 space-y-2 font-mono text-xs">
                <div className="flex justify-between gap-2">
                  <dt className="text-slate-500">Terminal Path</dt>
                  <dd className="truncate text-slate-200">{cfg.mt5.terminal_path}</dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-slate-500">Login ID</dt>
                  <dd className="text-slate-200">
                    {cfg.mt5.login_configured ? "Configured (Masked)" : "Not Set (Active Session)"}
                  </dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-slate-500">Password</dt>
                  <dd className="text-slate-200">
                    {cfg.mt5.password_configured ? "Configured (Masked)" : "Not Set"}
                  </dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt>Server</dt>
                  <dd className="text-slate-200">{cfg.mt5.server ?? "Not Set"}</dd>
                </div>
              </dl>
            </div>

            <div className="rounded border border-slate-800 bg-[#0d131f] p-4">
              <h2 className="font-mono text-xs font-semibold uppercase tracking-wider text-slate-300">
                Supabase Cloud Persistence (Backend-Only)
              </h2>
              <dl className="mt-3 space-y-2 font-mono text-xs">
                <div className="flex justify-between gap-2">
                  <dt className="text-slate-500">SUPABASE_URL</dt>
                  <dd className="text-slate-200">
                    {cfg.supabase.url_configured ? "Configured" : "Pending in .env"}
                  </dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-slate-500">SUPABASE_SERVICE_ROLE_KEY</dt>
                  <dd className="text-slate-200">
                    {cfg.supabase.service_role_key_configured
                      ? "Configured (Backend Masked)"
                      : "Pending in .env"}
                  </dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-slate-500">Supabase Auth</dt>
                  <dd className="text-slate-400">Excluded (Personal Single-Operator)</dd>
                </div>
              </dl>
            </div>

            <div className="rounded border border-slate-800 bg-[#0d131f] p-4 md:col-span-2">
              <h2 className="font-mono text-xs font-semibold uppercase tracking-wider text-slate-300">
                Local Storage & Server Paths
              </h2>
              <dl className="mt-3 space-y-2 font-mono text-xs">
                <div className="flex justify-between gap-2">
                  <dt className="text-slate-500">SQLite WAL DB</dt>
                  <dd className="truncate text-slate-200">{cfg.storage.sqlite_path}</dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-slate-500">DuckDB Analytical DB</dt>
                  <dd className="truncate text-slate-200">{cfg.storage.duckdb_path}</dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-slate-500">Parquet Research Dir</dt>
                  <dd className="truncate text-slate-200">{cfg.storage.parquet_dir}</dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-slate-500">Redis URL</dt>
                  <dd className="text-slate-200">
                    {cfg.storage.redis_url} ({cfg.storage.redis_enabled ? "Enabled" : "Disabled"})
                  </dd>
                </div>
              </dl>
            </div>
          </div>
        )}

        {/* User Experience, Theme & Animation Settings */}
        <div className="rounded border border-slate-800 bg-[#0d131f] p-4 font-mono text-xs">
          <h2 className="mb-3 font-semibold uppercase tracking-wider text-slate-200">
            Terminal UX, Theme &amp; Animation Preferences
          </h2>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
            <label className="space-y-1 text-slate-400">
              <span>Theme</span>
              <select
                value={prefs.theme}
                onChange={(e) => updatePrefs({ theme: e.target.value as "obsidian" | "midnight" | "slate" })}
                className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1.5 text-slate-100"
              >
                <option value="obsidian">Obsidian Dark</option>
                <option value="midnight">Midnight Quant</option>
                <option value="slate">Slate Charcoal</option>
              </select>
            </label>
            <label className="space-y-1 text-slate-400">
              <span>Animations</span>
              <select
                value={prefs.animationsEnabled ? "on" : "off"}
                onChange={(e) => updatePrefs({ animationsEnabled: e.target.value === "on" })}
                className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1.5 text-slate-100"
              >
                <option value="on">Enabled (GPU Smooth)</option>
                <option value="off">Disabled (Reduced Motion)</option>
              </select>
            </label>
            <label className="space-y-1 text-slate-400">
              <span>Animation Intensity</span>
              <select
                value={prefs.animationIntensity}
                onChange={(e) =>
                  updatePrefs({ animationIntensity: e.target.value as "subtle" | "normal" | "rich" })
                }
                className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1.5 text-slate-100"
              >
                <option value="subtle">Subtle</option>
                <option value="normal">Normal</option>
                <option value="rich">Rich</option>
              </select>
            </label>
            <label className="space-y-1 text-slate-400">
              <span>Default Timeframe</span>
              <select
                value={prefs.defaultTimeframe}
                onChange={(e) => updatePrefs({ defaultTimeframe: e.target.value })}
                className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1.5 text-slate-100"
              >
                {["M1", "M5", "M15", "M30", "H1", "H4", "D1"].map((tf) => (
                  <option key={tf} value={tf}>{tf}</option>
                ))}
              </select>
            </label>
            <label className="space-y-1 text-slate-400">
              <span>Table Density</span>
              <select
                value={prefs.tableDensity}
                onChange={(e) => updatePrefs({ tableDensity: e.target.value as "compact" | "comfortable" })}
                className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1.5 text-slate-100"
              >
                <option value="compact">Compact</option>
                <option value="comfortable">Comfortable</option>
              </select>
            </label>
          </div>

          <div className="mt-4 grid gap-4 border-t border-slate-800 pt-4 sm:grid-cols-3">
            <div className="space-y-1 text-slate-400">
              <span>Default Selected Market</span>
              <GlobalMarketSelector
                mode="single"
                value={prefs.defaultMarket}
                onChange={(sym) => updatePrefs({ defaultMarket: sym || "EURUSD" })}
                compact
                testId="settings-default-market"
              />
            </div>
            <div className="space-y-1 text-slate-400">
              <span>Allowed Markets</span>
              <GlobalMarketSelector
                mode="multi"
                values={prefs.allowedMarkets ?? []}
                onChangeMultiple={(syms) => updatePrefs({ allowedMarkets: syms })}
                placeholder="All discovered markets"
                compact
                testId="settings-allowed-markets"
              />
            </div>
            <div className="space-y-1 text-slate-400">
              <span>Excluded Markets</span>
              <GlobalMarketSelector
                mode="multi"
                values={prefs.excludedMarkets ?? []}
                onChangeMultiple={(syms) => updatePrefs({ excludedMarkets: syms })}
                placeholder="No exclusions"
                compact
                testId="settings-excluded-markets"
              />
            </div>
          </div>

          <div className="mt-4 grid gap-3 border-t border-slate-800 pt-4 sm:grid-cols-2 lg:grid-cols-4">
            <label className="flex items-center gap-2 text-slate-200">
              <input
                type="checkbox"
                checked={prefs.robotEnabled ?? true}
                onChange={(e) => updatePrefs({ robotEnabled: e.target.checked })}
              />
              AI Robot Centerpiece
            </label>
            <label className="flex items-center gap-2 text-slate-200">
              <input
                type="checkbox"
                checked={prefs.robotFloatingEnabled ?? true}
                onChange={(e) => updatePrefs({ robotFloatingEnabled: e.target.checked })}
              />
              Floating AI Assistant Avatar
            </label>
            <label className="flex items-center gap-2 text-slate-200">
              <input
                type="checkbox"
                checked={prefs.robotEyeTracking ?? true}
                onChange={(e) => updatePrefs({ robotEyeTracking: e.target.checked })}
              />
              Mouse-Responsive Eye Tracking
            </label>
            <label className="flex items-center gap-2 text-slate-200">
              <input
                type="checkbox"
                checked={prefs.holographicBgEnabled ?? true}
                onChange={(e) => updatePrefs({ holographicBgEnabled: e.target.checked })}
              />
              Holographic Grid Background
            </label>
          </div>
        </div>

        {/* Complete Trading Sound System Settings */}
        <div className="rounded border border-slate-800 bg-[#0d131f] p-4 font-mono text-xs">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
            <div className="flex items-center gap-2">
              <Mic className="h-4 w-4 text-cyan-300" />
              <h2 className="font-semibold uppercase tracking-wider text-slate-200">
                Female AI Android Voice &amp; Lip Sync (Hinglish / Hindi / English)
              </h2>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={async () => {
                  const phrase =
                    voiceCfg.language === "HINDI"
                      ? "नमस्ते, एआई ट्रेडिंग सिस्टम तैयार है।"
                      : voiceCfg.language === "ENGLISH"
                        ? "AI Autonomous Trading Terminal ready. EURUSD BUY 0.01 lots."
                        : "Namaste, AI trading system ready hai. EURUSD par nayi BUY position execute hui hai.";
                  setVoiceTestMsg("Generating & playing sample...");
                  const res = await voiceEngine.speak(phrase, voiceCfg, { priority: "CRITICAL" });
                  setVoiceTestMsg(
                    res.ok
                      ? `Played via ${res.provider}`
                      : `Voice output note: ${res.error ?? "Fallback"}`
                  );
                }}
                className="inline-flex items-center gap-1 rounded bg-cyan-600 px-3 py-1 font-semibold text-white hover:bg-cyan-500"
              >
                <Play className="h-3 w-3" /> Test Female Voice
              </button>
              <button
                type="button"
                onClick={() => {
                  voiceEngine.testLipSync();
                  setVoiceTestMsg("Robot lip-sync test active (2.2s).");
                }}
                className="rounded border border-cyan-500/40 bg-cyan-500/15 px-3 py-1 text-cyan-200 hover:bg-cyan-500/25"
              >
                Test Robot Lip Sync
              </button>
            </div>
          </div>

          {voiceTestMsg && (
            <div className="mb-3 rounded border border-cyan-500/30 bg-cyan-500/10 px-3 py-1.5 text-[11px] text-cyan-200">
              {voiceTestMsg}
            </div>
          )}

          <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <label className="flex items-center gap-2 text-slate-200">
              <input
                type="checkbox"
                checked={voiceCfg.enabled}
                onChange={(e) => updateVoice({ enabled: e.target.checked })}
              />
              Voice Assistant Enabled
            </label>
            <label className="flex items-center gap-2 text-slate-200">
              <input
                type="checkbox"
                checked={voiceCfg.muted}
                onChange={(e) => updateVoice({ muted: e.target.checked })}
              />
              Mute Speech
            </label>
            <label className="space-y-1 text-slate-400">
              <span>Language</span>
              <select
                value={voiceCfg.language}
                onChange={(e) => updateVoice({ language: e.target.value as VoiceLanguage })}
                className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
              >
                <option value="HINGLISH">Hinglish (Default)</option>
                <option value="HINDI">Hindi (Devanagari)</option>
                <option value="ENGLISH">English</option>
              </select>
            </label>
            <label className="space-y-1 text-slate-400">
              <span>Announcement Frequency</span>
              <select
                value={voiceCfg.frequency}
                onChange={(e) => updateVoice({ frequency: e.target.value as AnnouncementFrequency })}
                className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
              >
                <option value="IMPORTANT_ONLY">Important Events Only</option>
                <option value="BALANCED">Balanced (Default)</option>
                <option value="DETAILED">Detailed</option>
              </select>
            </label>
            <label className="space-y-1 text-slate-400">
              <span>Primary TTS Provider</span>
              <select
                value={voiceCfg.provider}
                onChange={(e) => updateVoice({ provider: e.target.value as VoiceProvider })}
                className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
              >
                <option value="PIPER_LOCAL">Piper Local Offline (GPL-3.0)</option>
                <option value="OPTIONAL_NATIVE_WINDOWS_TTS">Windows SAPI (Offline)</option>
                <option value="BROWSER_WEB_SPEECH">Browser Web Speech API</option>
              </select>
            </label>
            <label className="space-y-1 text-slate-400">
              <span>Fallback Provider</span>
              <select
                value={voiceCfg.fallbackProvider}
                onChange={(e) => updateVoice({ fallbackProvider: e.target.value as VoiceProvider })}
                className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
              >
                <option value="BROWSER_WEB_SPEECH">Browser Web Speech API</option>
                <option value="OPTIONAL_NATIVE_WINDOWS_TTS">Windows SAPI</option>
                <option value="PIPER_LOCAL">Piper Local</option>
              </select>
            </label>
            <label className="space-y-1 text-slate-400">
              <span>Speech Speed ({voiceCfg.speed.toFixed(1)}x)</span>
              <input
                type="range"
                min={0.7}
                max={1.5}
                step={0.1}
                value={voiceCfg.speed}
                onChange={(e) => updateVoice({ speed: Number(e.target.value) })}
                className="w-full accent-cyan-400"
              />
            </label>
            <label className="space-y-1 text-slate-400">
              <span>Voice Volume ({Math.round(voiceCfg.volume * 100)}%)</span>
              <input
                type="range"
                min={0}
                max={1}
                step={0.05}
                value={voiceCfg.volume}
                onChange={(e) => updateVoice({ volume: Number(e.target.value) })}
                className="w-full accent-cyan-400"
              />
            </label>
          </div>

          <div className="mb-3 grid gap-2 sm:grid-cols-3 lg:grid-cols-4">
            {VOICE_CATEGORIES.map((cat) => {
              const enabled = !voiceCfg.disabledCategories?.[cat];
              return (
                <label key={cat} className="flex items-center gap-2 rounded border border-slate-800 bg-[#090d16] px-2.5 py-1.5 text-[11px] text-slate-300">
                  <input
                    type="checkbox"
                    checked={enabled}
                    onChange={(e) =>
                      updateVoice({
                        disabledCategories: {
                          ...voiceCfg.disabledCategories,
                          [cat]: !e.target.checked,
                        },
                      })
                    }
                  />
                  {cat}
                </label>
              );
            })}
          </div>

          {voiceStatus?.providers && (
            <div className="grid gap-2 border-t border-slate-800 pt-3 sm:grid-cols-2 lg:grid-cols-4 text-[11px]">
              {Object.entries(voiceStatus.providers).map(([pid, st]) => (
                <div key={pid} className="rounded border border-slate-800 bg-[#090d16] p-2">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-slate-200">{pid}</span>
                    <span className={st === "READY" ? "text-emerald-300 font-semibold" : "text-amber-300 font-semibold"}>
                      {st}
                    </span>
                  </div>
                  <div className="mt-0.5 text-[10px] text-slate-400">
                    {voiceStatus.notes?.[pid] ?? ""}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Complete Trading Sound System Settings */}
        <div className="rounded border border-slate-800 bg-[#0d131f] p-4 font-mono text-xs">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
            <div className="flex items-center gap-2">
              <Volume2 className="h-4 w-4 text-cyan-300" />
              <h2 className="font-semibold uppercase tracking-wider text-slate-200">
                Trading Sound System ({SOUND_EVENTS.length} Events)
              </h2>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-[11px] text-slate-300">
                Audio Permission: <strong className={audioPermission === "ready" ? "text-emerald-300" : "text-amber-300"}>{audioPermission.toUpperCase()}</strong>
              </span>
              <button
                type="button"
                onClick={() => void enableSounds()}
                className="rounded bg-cyan-600 px-3 py-1 font-semibold text-white hover:bg-cyan-500"
              >
                Enable Sounds
              </button>
            </div>
          </div>

          <div className="mb-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <label className="flex items-center gap-2 text-slate-200">
              <input
                type="checkbox"
                checked={prefs.sound.masterEnabled}
                onChange={(e) => updateSound({ masterEnabled: e.target.checked })}
              />
              Master Sound ON/OFF
            </label>
            <label className="flex items-center gap-2 text-slate-200">
              <input
                type="checkbox"
                checked={prefs.sound.muted}
                onChange={(e) => updateSound({ muted: e.target.checked })}
              />
              Mute Mode
            </label>
            <label className="space-y-1 text-slate-400">
              <span>Sound Mode</span>
              <select
                value={prefs.sound.mode}
                onChange={(e) => updateSound({ mode: e.target.value as SoundMode })}
                className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
              >
                <option value="ALL">All Events</option>
                <option value="TRADING_ONLY">Trading Only</option>
                <option value="CRITICAL_ONLY">Critical Alerts Only</option>
              </select>
            </label>
            <label className="space-y-1 text-slate-400">
              <span>Volume ({Math.round(prefs.sound.volume * 100)}%)</span>
              <input
                type="range"
                min={0}
                max={1}
                step={0.05}
                value={prefs.sound.volume}
                onChange={(e) => updateSound({ volume: Number(e.target.value) })}
                className="w-full accent-cyan-400"
              />
            </label>
          </div>

          <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
            {(["Trading", "Signals", "Execution", "Risk and Safety", "System", "Connection"] as SoundCategory[]).map(
              (cat) => (
                <div key={cat} className="rounded border border-slate-800 bg-[#090d16] p-3">
                  <div className="mb-2 text-[11px] font-semibold uppercase text-cyan-300">{cat}</div>
                  <div className="space-y-1.5">
                    {SOUND_EVENTS.filter((ev) => ev.category === cat).map((ev) => {
                      const enabled = !prefs.sound.disabledEvents[ev.type];
                      return (
                        <div key={ev.type} className="flex items-center justify-between gap-2 text-[11px]">
                          <label className="flex items-center gap-1.5 text-slate-300">
                            <input
                              type="checkbox"
                              checked={enabled}
                              onChange={(e) =>
                                updateSound({
                                  disabledEvents: {
                                    ...prefs.sound.disabledEvents,
                                    [ev.type]: !e.target.checked,
                                  },
                                })
                              }
                            />
                            <span>{ev.label}</span>
                          </label>
                          <button
                            type="button"
                            onClick={() => previewSound(ev.type)}
                            title={`Preview ${ev.label}`}
                            className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-900 px-1.5 py-0.5 text-[10px] text-cyan-300 hover:bg-slate-800"
                          >
                            <Play className="h-2.5 w-2.5" />
                            Test
                          </button>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )
            )}
          </div>
        </div>
      </div>
    </TerminalShell>
  );
}
