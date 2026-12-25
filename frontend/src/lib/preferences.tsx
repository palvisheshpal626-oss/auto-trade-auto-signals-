"use client";

import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import {
  DEFAULT_SOUND_SETTINGS,
  soundEngine,
  type SoundEventType,
  type SoundSettings,
} from "@/lib/soundEngine";
import { getApiBaseUrl } from "@/lib/api";
import {
  DEFAULT_VOICE_SETTINGS,
  voiceEngine,
  type VoiceSettings,
} from "@/lib/voiceEngine";

export type TerminalTheme = "obsidian" | "midnight" | "slate";
export type AnimationIntensity = "subtle" | "normal" | "rich";
export type TableDensity = "compact" | "comfortable";

export interface TerminalPreferences {
  theme: TerminalTheme;
  animationsEnabled: boolean;
  animationIntensity: AnimationIntensity;
  defaultTimeframe: string;
  defaultMarket: string;
  allowedMarkets: string[];
  excludedMarkets: string[];
  robotEnabled: boolean;
  robotFloatingEnabled: boolean;
  robotEyeTracking: boolean;
  holographicBgEnabled: boolean;
  tableDensity: TableDensity;
  numberFormat: "standard" | "compact";
  sound: SoundSettings;
  voice: VoiceSettings;
}

export interface InAppEventItem {
  id: string;
  timestamp_utc: string;
  category: "Trading" | "Signals" | "Execution" | "Risk" | "System" | "Connection";
  severity: "info" | "success" | "warning" | "error";
  title: string;
  detail: string;
  read: boolean;
  soundType?: SoundEventType;
}

const DEFAULT_PREFS: TerminalPreferences = {
  theme: "obsidian",
  animationsEnabled: true,
  animationIntensity: "normal",
  defaultTimeframe: "M15",
  defaultMarket: "EURUSD",
  allowedMarkets: [],
  excludedMarkets: [],
  robotEnabled: true,
  robotFloatingEnabled: true,
  robotEyeTracking: true,
  holographicBgEnabled: true,
  tableDensity: "compact",
  numberFormat: "standard",
  sound: DEFAULT_SOUND_SETTINGS,
  voice: DEFAULT_VOICE_SETTINGS,
};

const STORAGE_KEY = "ai_trading_terminal_prefs_v1";

interface TerminalPreferencesContextValue {
  prefs: TerminalPreferences;
  updatePrefs: (patch: Partial<TerminalPreferences>) => void;
  updateSound: (patch: Partial<SoundSettings>) => void;
  updateVoice: (patch: Partial<VoiceSettings>) => void;
  audioPermission: "uninitialized" | "ready" | "blocked";
  enableSounds: () => Promise<void>;
  previewSound: (type: SoundEventType) => void;
  voiceUnlocked: boolean;
  enableVoice: () => Promise<boolean>;
  events: InAppEventItem[];
  unreadCount: number;
  pushEvent: (ev: Omit<InAppEventItem, "id" | "timestamp_utc" | "read"> & { eventId?: string }) => void;
  markAllRead: () => void;
  clearEvents: () => void;
}

const TerminalPreferencesContext = createContext<TerminalPreferencesContextValue | null>(null);

export function TerminalPreferencesProvider({ children }: { children: React.ReactNode }) {
  const [prefs, setPrefs] = useState<TerminalPreferences>(DEFAULT_PREFS);
  const [audioPermission, setAudioPermission] = useState<"uninitialized" | "ready" | "blocked">("uninitialized");
  const [voiceUnlocked, setVoiceUnlocked] = useState(false);
  const [events, setEvents] = useState<InAppEventItem[]>([]);

  useEffect(() => {
    try {
      const raw = window.localStorage.getItem(STORAGE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw) as Partial<TerminalPreferences>;
        setPrefs({
          ...DEFAULT_PREFS,
          ...parsed,
          sound: { ...DEFAULT_SOUND_SETTINGS, ...(parsed.sound ?? {}) },
          voice: { ...DEFAULT_VOICE_SETTINGS, ...(parsed.voice ?? {}) },
        });
      }
    } catch {
      // ignore invalid storage
    }
  }, []);

  const persist = useCallback((next: TerminalPreferences) => {
    setPrefs(next);
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
    } catch {
      // ignore storage quota
    }
  }, []);

  const updatePrefs = useCallback(
    (patch: Partial<TerminalPreferences>) => {
      persist({ ...prefs, ...patch });
    },
    [prefs, persist]
  );

  const updateSound = useCallback(
    (patch: Partial<SoundSettings>) => {
      persist({ ...prefs, sound: { ...prefs.sound, ...patch } });
    },
    [prefs, persist]
  );

  const updateVoice = useCallback(
    (patch: Partial<VoiceSettings>) => {
      persist({ ...prefs, voice: { ...(prefs.voice ?? DEFAULT_VOICE_SETTINGS), ...patch } });
    },
    [prefs, persist]
  );

  const enableVoice = useCallback(async () => {
    const ok = await voiceEngine.unlockAudio(prefs.voice ?? DEFAULT_VOICE_SETTINGS);
    setVoiceUnlocked(ok);
    return ok;
  }, [prefs.voice]);

  // Silently unlock AudioContext on first user interaction anywhere in the app
  useEffect(() => {
    const voiceCfg = prefs.voice ?? DEFAULT_VOICE_SETTINGS;
    if (voiceUnlocked || !voiceCfg.enabled || voiceCfg.muted) return;
    const onGesture = async () => {
      const ok = await voiceEngine.unlockAudio();
      if (ok) {
        setVoiceUnlocked(true);
        window.removeEventListener("pointerdown", onGesture);
        window.removeEventListener("keydown", onGesture);
      }
    };
    window.addEventListener("pointerdown", onGesture, { passive: true });
    window.addEventListener("keydown", onGesture, { passive: true });
    return () => {
      window.removeEventListener("pointerdown", onGesture);
      window.removeEventListener("keydown", onGesture);
    };
  }, [voiceUnlocked, prefs.voice]);

  const voiceCfgRef = useRef<VoiceSettings>(prefs.voice ?? DEFAULT_VOICE_SETTINGS);
  const spokenEventIdsRef = useRef<Set<string>>(new Set());
  useEffect(() => {
    voiceCfgRef.current = prefs.voice ?? DEFAULT_VOICE_SETTINGS;
  }, [prefs.voice]);

  // Poll deduplicated smart speech announcements whenever Voice Assistant is enabled and unmuted
  const voiceEnabledFlag = Boolean((prefs.voice ?? DEFAULT_VOICE_SETTINGS).enabled);
  const voiceMutedFlag = Boolean((prefs.voice ?? DEFAULT_VOICE_SETTINGS).muted);
  const voiceLangFlag = (prefs.voice ?? DEFAULT_VOICE_SETTINGS).language;

  useEffect(() => {
    if (!voiceEnabledFlag || voiceMutedFlag) return;
    let active = true;
    let polling = false;
    const poll = async () => {
      if (polling) return;
      polling = true;
      try {
        const voiceCfg = voiceCfgRef.current;
        const res = await fetch(
          `${getApiBaseUrl()}/api/v1/voice/events?language=${encodeURIComponent(voiceCfg.language)}`,
          { cache: "no-store" }
        );
        if (!res.ok || !active) return;
        const data = (await res.json()) as {
          announcements?: Array<{ event_id: string; raw_text: string; priority: string; category: string }>;
        };
        for (const a of data.announcements ?? []) {
          if (!active) break;
          if (spokenEventIdsRef.current.has(a.event_id)) continue;
          spokenEventIdsRef.current.add(a.event_id);
          if (spokenEventIdsRef.current.size > 500) {
            const oldest = spokenEventIdsRef.current.values().next().value;
            if (oldest) spokenEventIdsRef.current.delete(oldest);
          }
          const spRes = await voiceEngine.speak(a.raw_text, voiceCfgRef.current, {
            priority: a.priority,
            category: a.category,
            onStart: () => {
              void fetch(`${getApiBaseUrl()}/api/v1/voice/ack`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                  event_id: a.event_id,
                  status: "PLAYING",
                  error: null,
                  tts_status: "SUCCESS",
                  delivery_status: "DELIVERED",
                  playback_status: "PLAYING",
                }),
              }).catch(() => {});
            },
          });
          const blocked =
            spRes.playbackState === "PLAYBACK_BLOCKED" ||
            Boolean(spRes.error?.includes("AUDIO PLAYBACK BLOCKED"));
          if (blocked) {
            // Keep in queue for automatic replay as soon as user clicks or unlocks audio
            spokenEventIdsRef.current.delete(a.event_id);
            setVoiceUnlocked(false);
            continue;
          }
          if (spRes.ok && !voiceUnlocked) {
            setVoiceUnlocked(true);
          }
          const ackStatus = spRes.skipped ? "SKIPPED" : spRes.ok ? "PLAYED" : "FAILED";
          await fetch(`${getApiBaseUrl()}/api/v1/voice/ack`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              event_id: a.event_id,
              status: ackStatus,
              error: spRes.error ?? null,
              tts_status: spRes.ttsStatus ?? (spRes.ok ? "SUCCESS" : spRes.skipped ? "SKIPPED" : "FAILED"),
              delivery_status: spRes.skipped ? "FILTERED" : "DELIVERED",
              playback_status: spRes.playbackStatus ?? (spRes.ok ? "PLAYED" : spRes.skipped ? "SKIPPED" : "FAILED"),
            }),
          }).catch(() => {});
        }
      } catch {
        // Non-blocking: voice errors never interrupt trading
      } finally {
        polling = false;
      }
    };
    void poll();
    const timer = setInterval(() => void poll(), 1000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [voiceUnlocked, voiceEnabledFlag, voiceMutedFlag, voiceLangFlag]);

  const enableSounds = useCallback(async () => {
    const status = await soundEngine.initAudio();
    setAudioPermission(status);
    if (status === "ready") {
      soundEngine.play("AUTO_STARTED", prefs.sound, { preview: true });
    }
  }, [prefs.sound]);

  const previewSound = useCallback(
    (type: SoundEventType) => {
      void soundEngine.initAudio().then((st) => {
        setAudioPermission(st);
        soundEngine.play(type, prefs.sound, { preview: true });
      });
    },
    [prefs.sound]
  );

  const pushEvent = useCallback(
    (ev: Omit<InAppEventItem, "id" | "timestamp_utc" | "read"> & { eventId?: string }) => {
      const eid = ev.eventId ?? `${ev.category}-${ev.title}-${Date.now()}`;
      setEvents((prev) => {
        if (ev.eventId && prev.some((p) => p.id === ev.eventId)) return prev;
        const item: InAppEventItem = {
          id: eid,
          timestamp_utc: new Date().toISOString(),
          category: ev.category,
          severity: ev.severity,
          title: ev.title,
          detail: ev.detail,
          read: false,
          soundType: ev.soundType,
        };
        return [item, ...prev].slice(0, 100);
      });
      if (ev.soundType) {
        soundEngine.play(ev.soundType, prefs.sound, { eventId: eid });
        setAudioPermission(soundEngine.permissionStatus);
      }
    },
    [prefs.sound]
  );

  const markAllRead = useCallback(() => {
    setEvents((prev) => prev.map((e) => ({ ...e, read: true })));
  }, []);

  const clearEvents = useCallback(() => {
    setEvents([]);
  }, []);

  const unreadCount = events.filter((e) => !e.read).length;

  return (
    <TerminalPreferencesContext.Provider
      value={{
        prefs,
        updatePrefs,
        updateSound,
        updateVoice,
        audioPermission,
        enableSounds,
        previewSound,
        voiceUnlocked,
        enableVoice,
        events,
        unreadCount,
        pushEvent,
        markAllRead,
        clearEvents,
      }}
    >
      <div
        data-theme={prefs.theme}
        data-anim={prefs.animationsEnabled ? prefs.animationIntensity : "off"}
        data-density={prefs.tableDensity}
      >
        {children}
      </div>
    </TerminalPreferencesContext.Provider>
  );
}

export function useTerminalPreferences(): TerminalPreferencesContextValue {
  const ctx = useContext(TerminalPreferencesContext);
  if (!ctx) {
    return {
      prefs: DEFAULT_PREFS,
      updatePrefs: () => {},
      updateSound: () => {},
      updateVoice: () => {},
      audioPermission: "uninitialized",
      enableSounds: async () => {},
      previewSound: () => {},
      voiceUnlocked: false,
      enableVoice: async () => false,
      events: [],
      unreadCount: 0,
      pushEvent: () => {},
      markAllRead: () => {},
      clearEvents: () => {},
    };
  }
  return ctx;
}
