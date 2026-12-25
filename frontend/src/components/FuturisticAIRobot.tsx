"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import Link from "next/link";
import {
  RotateCcw,
  Maximize2,
  Minimize2,
  Cpu,
  Volume2,
  VolumeX,
  Expand,
  PanelRightOpen,
  Play,
  Trash2,
  Settings,
  X,
  Mic,
  MicOff,
  Send,
} from "lucide-react";
import { useTerminalPreferences } from "@/lib/preferences";
import type { RobotDerivedOutput, RobotExpressionState } from "@/lib/robotState";
import {
  voiceEngine,
  type PlaybackDiagnostics,
  type PlaybackLifecycleState,
  type SpeechState,
} from "@/lib/voiceEngine";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL || "http://127.0.0.1:8000";

type MicPermissionState =
  | "NOT_REQUESTED"
  | "REQUESTING"
  | "GRANTED"
  | "DENIED"
  | "DEVICE_NOT_FOUND"
  | "DEVICE_BUSY"
  | "ERROR";

function downsampleTo16k(input: Float32Array, inputSampleRate: number): Float32Array {
  if (inputSampleRate === 16000 || inputSampleRate <= 0) return input;
  const ratio = inputSampleRate / 16000;
  const outLength = Math.max(1, Math.floor(input.length / ratio));
  const out = new Float32Array(outLength);
  for (let i = 0; i < outLength; i++) {
    const start = Math.floor(i * ratio);
    const end = Math.min(input.length, Math.floor((i + 1) * ratio));
    let sum = 0;
    let count = 0;
    for (let j = start; j < end; j++) {
      sum += input[j];
      count++;
    }
    out[i] = count > 0 ? sum / count : input[Math.min(start, input.length - 1)];
  }
  return out;
}

export interface TaskActivityItem {
  task_id: string;
  task_type: string;
  source_module: string;
  action_name: string;
  symbol?: string | null;
  timeframe?: string | null;
  started_at_utc: string;
  completed_at_utc?: string | null;
  duration_ms?: number | null;
  stage: string;
  status: string;
  result_summary: string;
  error_reason?: string | null;
  priority: string;
  speech_event_id?: string | null;
  speech_status: string;
}

export interface FuturisticAIRobotProps {
  telemetry: RobotDerivedOutput;
  variant?: "hero" | "panel" | "compact" | "avatar";
  showHudPanels?: boolean;
  isSidePanel?: boolean;
  onOpenSidePanel?: () => void;
  onCloseSidePanel?: () => void;
  className?: string;
  testId?: string;
}

const EXECUTION_STAGES = [
  "RISK VALIDATION",
  "MT5 ORDER CHECK",
  "ORDER SUBMITTED",
  "BROKER CONFIRMATION",
  "FILL RECONCILIATION",
] as const;

function RobotSVGFallback({
  color,
  eyeColor,
  state,
  sizePx,
  mouthLevel = 0,
}: {
  color: string;
  eyeColor: string;
  state: RobotExpressionState;
  sizePx: number;
  mouthLevel?: number;
}) {
  const isAlert = state === "SAFETY_HALT" || state === "LOSS" || state === "DISCONNECTED";
  return (
    <svg
      width={sizePx}
      height={sizePx}
      viewBox="0 0 180 180"
      className="mx-auto select-none"
      aria-label={`AI Robot (${state})`}
    >
      <defs>
        <radialGradient id="robotGlow" cx="50%" cy="45%" r="52%">
          <stop offset="0%" stopColor="#a855f7" stopOpacity="0.28" />
          <stop offset="65%" stopColor={color} stopOpacity="0.12" />
          <stop offset="100%" stopColor="#080d18" stopOpacity="0" />
        </radialGradient>
        <linearGradient id="pearlArmor" x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stopColor="#f1f5f9" />
          <stop offset="55%" stopColor="#cbd5e1" />
          <stop offset="100%" stopColor="#475569" />
        </linearGradient>
        <linearGradient id="androidSkin" x1="0%" y1="0%" x2="0%" y2="100%">
          <stop offset="0%" stopColor="#cbd5e1" />
          <stop offset="100%" stopColor="#64748b" />
        </linearGradient>
      </defs>
      <circle cx="90" cy="90" r="82" fill="url(#robotGlow)" />
      <circle cx="90" cy="90" r="70" fill="none" stroke="#a855f7" strokeWidth="1.4" opacity="0.65" />
      <circle cx="90" cy="90" r="64" fill="none" stroke={color} strokeWidth="0.7" strokeDasharray="5 4" opacity="0.45" />
      {/* Swept-back cybernetic ear-fins */}
      <path d="M46 82 L30 34 L48 58 Z" fill="url(#pearlArmor)" stroke={color} strokeWidth="1" />
      <path d="M134 82 L150 34 L132 58 Z" fill="url(#pearlArmor)" stroke={color} strokeWidth="1" />
      {/* Helmet Crown */}
      <path d="M50 66 C50 28, 130 28, 130 66 L124 88 L56 88 Z" fill="url(#pearlArmor)" stroke="#94a3b8" strokeWidth="1" />
      {/* Violet Forehead Crest & Cyan V-Jewel */}
      <path d="M82 32 L98 32 L94 62 L90 68 L86 62 Z" fill="#8b5cf6" stroke="#c084fc" strokeWidth="0.8" />
      <polygon points="86,62 94,62 90,71" fill={color} />
      {/* Tapered Feminine Face & Jaw */}
      <path
        d="M57 70 Q90 64 123 70 L120 98 Q116 122 90 138 Q64 122 60 98 Z"
        fill="url(#androidSkin)"
        stroke="#475569"
        strokeWidth="1"
      />
      {/* Cybernetic Ear Pods */}
      <circle cx="48" cy="86" r="10" fill="#1e293b" stroke={color} strokeWidth="1.6" />
      <circle cx="48" cy="86" r="5" fill={color} opacity="0.85" />
      <circle cx="132" cy="86" r="10" fill="#1e293b" stroke={color} strokeWidth="1.6" />
      <circle cx="132" cy="86" r="5" fill={color} opacity="0.85" />
      {/* Feminine Arched Brows & Almond Cyan Eyes */}
      <path d="M62 77 Q73 72 82 77" fill="none" stroke="#334155" strokeWidth="1.4" />
      <path d="M98 77 Q107 72 118 77" fill="none" stroke="#334155" strokeWidth="1.4" />
      <ellipse cx="73" cy="84" rx="8.5" ry={isAlert ? 3.8 : 4.8} fill="#090d16" stroke="#1e293b" strokeWidth="1" />
      <ellipse cx="107" cy="84" rx="8.5" ry={isAlert ? 3.8 : 4.8} fill="#090d16" stroke="#1e293b" strokeWidth="1" />
      <circle cx="73" cy="84" r="3.8" fill={eyeColor} />
      <circle cx="107" cy="84" r="3.8" fill={eyeColor} />
      <circle cx="73" cy="84" r="1.6" fill="#f8fafc" />
      <circle cx="107" cy="84" r="1.6" fill="#f8fafc" />
      {/* Refined Nose */}
      <path d="M90 86 L88 102 L92 102" fill="none" stroke="#475569" strokeWidth="1" />
      {/* Feminine Synchronized Lips */}
      <path
        d={`M79 116 Q85 113 90 115 Q95 113 101 116 Q90 ${118 + mouthLevel * 9} 79 116 Z`}
        fill={mouthLevel > 0.05 ? eyeColor : "#475569"}
        stroke="#334155"
        strokeWidth="1"
      />
    </svg>
  );
}

export function FuturisticAIRobot({
  telemetry,
  variant = "hero",
  showHudPanels = true,
  isSidePanel = false,
  onOpenSidePanel,
  onCloseSidePanel,
  className = "",
  testId = "futuristic-ai-robot",
}: FuturisticAIRobotProps) {
  const { prefs, updateVoice } = useTerminalPreferences();
  const mountRef = useRef<HTMLDivElement>(null);
  const rootRef = useRef<HTMLDivElement>(null);
  const pointerRef = useRef({ x: 0, y: 0 });
  const resetFlagRef = useRef(false);
  const stateRef = useRef(telemetry.config);
  const speechRef = useRef<SpeechState>({
    isSpeaking: false,
    playbackState: "IDLE",
    diagnostics: {
      provider: "PIPER_LOCAL",
      synthesisStatus: "IDLE",
      audioGenerated: false,
      byteCount: 0,
      durationMs: 0,
      playbackStarted: false,
      playbackCompleted: false,
      failureReason: null,
      fallbackStatus: "STANDBY",
      lipSyncStatus: "IDLE",
    },
    level: 0,
    viseme: "SIL",
    jawOpen: 0,
    lipWide: 0,
    lipRound: 0,
    caption: "",
    activeProvider: "PIPER_LOCAL",
    lastError: null,
    unlocked: false,
  });

  const [webglFailed, setWebglFailed] = useState(false);
  const [expanded, setExpanded] = useState(variant === "hero" || variant === "panel");
  const [compactView, setCompactView] = useState(variant === "compact" || variant === "avatar");
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [cameraMode, setCameraMode] = useState<"normal" | "closeup">("normal");
  const cameraModeRef = useRef<"normal" | "closeup">("normal");
  const [viewportH, setViewportH] = useState(900);
  const [showActivity, setShowActivity] = useState(variant === "panel");
  const [tasks, setTasks] = useState<TaskActivityItem[]>([]);
  const [showDiagnostics, setShowDiagnostics] = useState(false);
  const [isVisible, setIsVisible] = useState(true);
  const [speechHud, setSpeechHud] = useState<{
    isSpeaking: boolean;
    playbackState: PlaybackLifecycleState;
    diagnostics: PlaybackDiagnostics;
    caption: string;
    level: number;
    viseme: string;
    lastError: string | null;
  }>({
    isSpeaking: false,
    playbackState: "IDLE",
    diagnostics: {
      provider: "PIPER_LOCAL",
      synthesisStatus: "IDLE",
      audioGenerated: false,
      byteCount: 0,
      durationMs: 0,
      playbackStarted: false,
      playbackCompleted: false,
      failureReason: null,
      fallbackStatus: "STANDBY",
      lipSyncStatus: "IDLE",
    },
    caption: "",
    level: 0,
    viseme: "SIL",
    lastError: null,
  });
  const [qaInput, setQaInput] = useState("");
  const [qaBusy, setQaBusy] = useState(false);
  const [qaAnswer, setQaAnswer] = useState<string | null>(null);
  const [qaNeedsConfirm, setQaNeedsConfirm] = useState(false);
  const [listening, setListening] = useState(false);
  const [micPermission, setMicPermission] = useState<MicPermissionState>("NOT_REQUESTED");
  const [micDevices, setMicDevices] = useState<MediaDeviceInfo[]>([]);
  const [selectedDeviceId, setSelectedDeviceId] = useState<string>("");
  const [wsFramesSent, setWsFramesSent] = useState(0);
  const [wsConnected, setWsConnected] = useState(false);
  const [micDetailError, setMicDetailError] = useState<string | null>(null);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const procNodeRef = useRef<ScriptProcessorNode | null>(null);
  const [motiStatus, setMotiStatus] = useState<{
    state: string;
    enabled: boolean;
    muted: boolean;
    mic_connected: boolean;
    device_name?: string | null;
    audio_source?: string;
    frames_received?: number;
    last_transcript?: string;
    last_question?: string;
    last_answer?: string;
    last_error?: string | null;
  } | null>(null);

  const refreshMicDevices = useCallback(async () => {
    if (typeof navigator === "undefined" || !navigator.mediaDevices?.enumerateDevices) return;
    try {
      const devices = await navigator.mediaDevices.enumerateDevices();
      const inputs = devices.filter((d) => d.kind === "audioinput");
      setMicDevices(inputs);
      if (inputs.length > 0 && !selectedDeviceId) {
        setSelectedDeviceId(inputs[0].deviceId);
      }
    } catch {
      // ignore enumeration error before permission
    }
  }, [selectedDeviceId]);

  const fetchMotiStatus = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/api/v1/voice/moti/status`, { cache: "no-store" });
      if (res.ok) setMotiStatus(await res.json());
    } catch {
      // ignore transient error
    }
  }, []);

  const teardownBrowserMic = useCallback(() => {
    if (procNodeRef.current) {
      try {
        procNodeRef.current.disconnect();
      } catch {
        // ignore
      }
      procNodeRef.current = null;
    }
    if (audioCtxRef.current) {
      try {
        void audioCtxRef.current.close();
      } catch {
        // ignore
      }
      audioCtxRef.current = null;
    }
    if (mediaStreamRef.current) {
      for (const track of mediaStreamRef.current.getTracks()) {
        try {
          track.stop();
        } catch {
          // ignore
        }
      }
      mediaStreamRef.current = null;
    }
    if (wsRef.current) {
      try {
        wsRef.current.close();
      } catch {
        // ignore
      }
      wsRef.current = null;
    }
    setWsConnected(false);
  }, []);

  const stopBrowserMicAndMoti = useCallback(async () => {
    teardownBrowserMic();
    setMicPermission((prev) => (prev === "DENIED" ? "DENIED" : "NOT_REQUESTED"));
    try {
      const res = await fetch(`${API_BASE}/api/v1/voice/moti/control`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "stop", language: prefs.voice.language, source: "BROWSER_WS" }),
      });
      if (res.ok) setMotiStatus(await res.json());
    } catch {
      // ignore
    }
  }, [prefs.voice.language, teardownBrowserMic]);

  const startBrowserMicAndMoti = useCallback(async () => {
    if (typeof window === "undefined" || !navigator.mediaDevices?.getUserMedia) {
      setMicPermission("ERROR");
      setMicDetailError("Browser does not support navigator.mediaDevices.getUserMedia.");
      return;
    }
    teardownBrowserMic();
    setMicPermission("REQUESTING");
    setMicDetailError(null);
    setWsFramesSent(0);
    void voiceEngine.unlockAudio();

    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: selectedDeviceId
          ? {
              deviceId: { exact: selectedDeviceId },
              echoCancellation: true,
              noiseSuppression: true,
              autoGainControl: true,
            }
          : {
              echoCancellation: true,
              noiseSuppression: true,
              autoGainControl: true,
            },
      });
    } catch (err) {
      const name = err instanceof DOMException ? err.name : "";
      const msg = err instanceof Error ? err.message : String(err);
      if (name === "NotAllowedError" || name === "PermissionDeniedError" || name === "SecurityError") {
        setMicPermission("DENIED");
        setMicDetailError("Microphone permission denied in browser.");
      } else if (name === "NotFoundError" || name === "DevicesNotFoundError") {
        setMicPermission("DEVICE_NOT_FOUND");
        setMicDetailError("No microphone device found on this system.");
      } else if (name === "NotReadableError" || name === "TrackStartError") {
        setMicPermission("DEVICE_BUSY");
        setMicDetailError("Microphone is busy or used by another application.");
      } else {
        setMicPermission("ERROR");
        setMicDetailError(msg || "Unable to open microphone.");
      }
      return;
    }

    mediaStreamRef.current = stream;
    setMicPermission("GRANTED");
    void refreshMicDevices();

    const activeTrack = stream.getAudioTracks()[0];
    const deviceLabel = activeTrack?.label || "Browser Microphone";
    if (activeTrack) {
      activeTrack.onended = () => {
        setMicPermission("ERROR");
        setMicDetailError("Microphone track disconnected.");
        teardownBrowserMic();
      };
    }

    try {
      const res = await fetch(`${API_BASE}/api/v1/voice/moti/control`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          action: "start",
          language: prefs.voice.language,
          source: "BROWSER_WS",
          device_name: deviceLabel,
        }),
      });
      if (res.ok) setMotiStatus(await res.json());
    } catch {
      // continue to open WS even if status poll catches up
    }

    const wsBase = API_BASE.replace(/^http/i, "ws").replace(/\/$/, "");
    const ws = new WebSocket(`${wsBase}/api/v1/voice/moti/ws`);
    ws.binaryType = "arraybuffer";
    wsRef.current = ws;

    ws.onopen = () => {
      setWsConnected(true);
    };
    ws.onclose = () => {
      setWsConnected(false);
    };
    ws.onmessage = (ev) => {
      try {
        const data = JSON.parse(String(ev.data));
        if (data && typeof data === "object") {
          setMotiStatus((prev) => ({ ...(prev ?? {}), ...data }));
        }
      } catch {
        // ignore malformed status frame
      }
    };
    ws.onerror = () => {
      setWsConnected(false);
      setMicDetailError("WebSocket audio stream error.");
    };

    const AudioCtx =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    const ctx = new AudioCtx();
    audioCtxRef.current = ctx;
    if (ctx.state === "suspended") {
      await ctx.resume();
    }
    const sourceNode = ctx.createMediaStreamSource(stream);
    const procNode = ctx.createScriptProcessor(4096, 1, 1);
    procNodeRef.current = procNode;

    procNode.onaudioprocess = (event) => {
      const sock = wsRef.current;
      if (!sock || sock.readyState !== WebSocket.OPEN) return;
      const input = event.inputBuffer.getChannelData(0);
      const downsampled = downsampleTo16k(input, ctx.sampleRate);
      sock.send(downsampled.buffer.slice(0));
      setWsFramesSent((c) => c + 1);
    };

    sourceNode.connect(procNode);
    procNode.connect(ctx.destination);
  }, [prefs.voice.language, refreshMicDevices, selectedDeviceId, teardownBrowserMic]);

  useEffect(() => {
    void refreshMicDevices();
    if (typeof navigator !== "undefined" && navigator.mediaDevices?.addEventListener) {
      const handler = () => void refreshMicDevices();
      navigator.mediaDevices.addEventListener("devicechange", handler);
      return () => {
        navigator.mediaDevices.removeEventListener("devicechange", handler);
        teardownBrowserMic();
      };
    }
    return () => {
      teardownBrowserMic();
    };
  }, [refreshMicDevices, teardownBrowserMic]);

  const controlMoti = useCallback(
    async (action: "start" | "stop" | "mute" | "unmute" | "interrupt") => {
      if (action === "start") {
        await startBrowserMicAndMoti();
        return;
      }
      if (action === "stop") {
        await stopBrowserMicAndMoti();
        return;
      }
      if (action === "interrupt") {
        voiceEngine.stop();
      }
      try {
        const res = await fetch(`${API_BASE}/api/v1/voice/moti/control`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ action, language: prefs.voice.language, source: "BROWSER_WS" }),
        });
        if (res.ok) setMotiStatus(await res.json());
      } catch {
        // ignore
      }
    },
    [prefs.voice.language, startBrowserMicAndMoti, stopBrowserMicAndMoti]
  );

  const submitVoiceQuery = useCallback(
    async (text: string, confirm = false) => {
      const q = text.trim();
      if (!q) return;
      void voiceEngine.unlockAudio();
      setQaBusy(true);
      try {
        const res = await fetch(`${API_BASE}/api/v1/voice/query`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            query: q,
            session_id: "terminal_hud",
            language: prefs.voice.language,
            confirm,
            speak: true,
          }),
        });
        const data = (await res.json()) as {
          answer?: string;
          needs_confirmation?: boolean;
        };
        if (data.answer) setQaAnswer(data.answer);
        setQaNeedsConfirm(Boolean(data.needs_confirmation));
        setQaInput("");
      } catch {
        setQaAnswer("Voice Intelligence endpoint unavailable.");
      } finally {
        setQaBusy(false);
      }
    },
    [prefs.voice.language]
  );

  const toggleMic = useCallback(() => {
    if (typeof window === "undefined") return;
    void voiceEngine.unlockAudio();
    const SpeechRec =
      (window as unknown as { SpeechRecognition?: new () => unknown; webkitSpeechRecognition?: new () => unknown })
        .SpeechRecognition ||
      (window as unknown as { webkitSpeechRecognition?: new () => unknown }).webkitSpeechRecognition;
    if (!SpeechRec) {
      setQaAnswer("Browser SpeechRecognition unavailable; type your question below.");
      return;
    }
    if (listening) {
      setListening(false);
      return;
    }
    try {
      const rec = new SpeechRec() as {
        lang: string;
        interimResults: boolean;
        onresult: (ev: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void;
        onerror: () => void;
        onend: () => void;
        start: () => void;
      };
      rec.lang = prefs.voice.language === "HINDI" ? "hi-IN" : "en-IN";
      rec.interimResults = false;
      rec.onresult = (ev) => {
        const transcript = ev.results?.[0]?.[0]?.transcript ?? "";
        if (transcript) {
          setQaInput(transcript);
          void submitVoiceQuery(transcript, false);
        }
      };
      rec.onerror = () => setListening(false);
      rec.onend = () => setListening(false);
      setListening(true);
      rec.start();
    } catch {
      setListening(false);
    }
  }, [listening, prefs.voice.language, submitVoiceQuery]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const onResize = () => setViewportH(window.innerHeight || 900);
    onResize();
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);

  const fetchTasks = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/api/v1/voice/tasks?limit=25`, { cache: "no-store" });
      if (res.ok) {
        const data = await res.json();
        if (Array.isArray(data?.tasks)) setTasks(data.tasks);
      }
    } catch {
      // keep existing tasks
    }
  }, []);

  useEffect(() => {
    if (variant === "avatar" && !isFullscreen) return;
    fetchTasks();
    void fetchMotiStatus();
    const id = window.setInterval(() => {
      fetchTasks();
      void fetchMotiStatus();
    }, 2800);
    return () => window.clearInterval(id);
  }, [variant, isFullscreen, fetchTasks, fetchMotiStatus]);

  useEffect(() => {
    const onFsChange = () => {
      if (!document.fullscreenElement && isFullscreen) {
        setIsFullscreen(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && isFullscreen) {
        if (document.fullscreenElement) {
          document.exitFullscreen().catch(() => {});
        }
        setIsFullscreen(false);
      }
    };
    document.addEventListener("fullscreenchange", onFsChange);
    window.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("fullscreenchange", onFsChange);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [isFullscreen]);

  const enterFullscreen = async () => {
    setIsFullscreen(true);
    setShowActivity(true);
    try {
      if (rootRef.current?.requestFullscreen) {
        await rootRef.current.requestFullscreen();
      }
    } catch {
      // CSS fixed overlay fallback remains active
    }
  };

  const exitFullscreen = async () => {
    if (document.fullscreenElement) {
      try {
        await document.exitFullscreen();
      } catch {
        // ignore
      }
    }
    setIsFullscreen(false);
  };

  const handleReplay = async (eventId?: string | null) => {
    if (!eventId) return;
    try {
      await fetch(`${API_BASE}/api/v1/voice/replay/${encodeURIComponent(eventId)}`, { method: "POST" });
      await fetchTasks();
    } catch {
      // ignore
    }
  };

  const handleClearTasks = async () => {
    try {
      await fetch(`${API_BASE}/api/v1/voice/tasks/clear`, { method: "POST" });
      setTasks([]);
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    return voiceEngine.subscribe((st) => {
      speechRef.current = st;
      setSpeechHud((prev) =>
        prev.isSpeaking !== st.isSpeaking ||
        prev.playbackState !== st.playbackState ||
        prev.caption !== st.caption ||
        prev.lastError !== st.lastError ||
        prev.diagnostics.byteCount !== st.diagnostics.byteCount ||
        prev.diagnostics.playbackCompleted !== st.diagnostics.playbackCompleted ||
        Math.abs(prev.level - st.level) > 0.08
          ? {
              isSpeaking: st.isSpeaking,
              playbackState: st.playbackState,
              diagnostics: st.diagnostics,
              caption: st.caption,
              level: st.level,
              viseme: st.viseme,
              lastError: st.lastError,
            }
          : prev
      );
    });
  }, []);

  useEffect(() => {
    stateRef.current = telemetry.config;
  }, [telemetry.config]);

  const sizePx = isFullscreen
    ? Math.max(420, Math.min(Math.round(viewportH * 0.68), 660))
    : variant === "avatar"
      ? 72
      : variant === "panel"
        ? 420
        : compactView
          ? 160
          : 260;

  // Pause 3D loop when off-screen
  useEffect(() => {
    const el = mountRef.current;
    if (!el || typeof IntersectionObserver === "undefined") return;
    const obs = new IntersectionObserver(
      (entries) => {
        if (entries[0]) setIsVisible(entries[0].isIntersecting);
      },
      { threshold: 0.05 }
    );
    obs.observe(el);
    return () => obs.disconnect();
  }, []);

  // Three.js procedural 3D robotic head + eyes + HUD rings + neural particles
  useEffect(() => {
    const container = mountRef.current;
    if (!container || webglFailed) return;

    let renderer: THREE.WebGLRenderer | null = null;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "high-performance" });
    } catch {
      setWebglFailed(true);
      return;
    }

    const dpr = Math.min(window.devicePixelRatio || 1, 1.75);
    renderer.setPixelRatio(dpr);
    renderer.setSize(sizePx, sizePx);
    renderer.setClearColor(0x000000, 0);
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.08;

    container.innerHTML = "";
    container.appendChild(renderer.domElement);

    const handleContextLost = (e: Event) => {
      e.preventDefault();
      setWebglFailed(true);
    };
    renderer.domElement.addEventListener("webglcontextlost", handleContextLost);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(30, 1, 0.1, 100);
    camera.position.set(0, 0.02, 3.20);

    // Natural Portrait Studio Lighting + Subtle Cybernetic Rim
    const ambient = new THREE.AmbientLight(0xfff5eb, 0.95);
    scene.add(ambient);

    const hemi = new THREE.HemisphereLight(0xfffaf0, 0x1e293b, 0.85);
    scene.add(hemi);

    const keyLight = new THREE.DirectionalLight(0xfff8f0, 1.9);
    keyLight.position.set(1.8, 2.2, 4.0);
    scene.add(keyLight);

    const fillLight = new THREE.DirectionalLight(0xe0e7ff, 0.75);
    fillLight.position.set(-2.2, 0.5, 2.8);
    scene.add(fillLight);

    const rimLight = new THREE.PointLight(0x22d3ee, 1.1, 10);
    rimLight.position.set(-2.0, 1.0, 1.2);
    scene.add(rimLight);

    const accentLight = new THREE.PointLight(0xa78bfa, 0.8, 10);
    accentLight.position.set(2.0, -0.8, 1.2);
    scene.add(accentLight);

    // Head Root
    const headGroup = new THREE.Group();
    headGroup.position.set(0, 0, 0);
    scene.add(headGroup);

    // Load MIT-licensed Natural Female 3D Head Model (met4citizen/TalkingHead brunette.glb)
    // Show HEAD / FACE / HAIR / EYES / TEETH ONLY (hide body/outfit/glasses) + 10% subtle cybernetic ear/temple accents
    const morphMeshes: THREE.Mesh[] = [];
    let glbLeftEye: THREE.Object3D | null = null;
    let glbRightEye: THREE.Object3D | null = null;

    const circuitMat = new THREE.MeshStandardMaterial({
      color: 0x00e5ff,
      emissive: 0x00b8ff,
      emissiveIntensity: 1.35,
      metalness: 0.4,
      roughness: 0.2,
    });
    const darkTrimMat = new THREE.MeshStandardMaterial({
      color: 0x1e293b,
      metalness: 0.8,
      roughness: 0.25,
    });

    const loader = new GLTFLoader();
    loader.load(
      "/models/female_natural_android.glb",
      (gltf) => {
        const modelRoot = gltf.scene;
        let headMeshForBounds: THREE.Mesh | null = null;
        let headBone: THREE.Object3D | null = null;

        modelRoot.traverse((obj) => {
          if (obj.name === "Head") headBone = obj;
          if (obj.name === "LeftEye") glbLeftEye = obj;
          if (obj.name === "RightEye") glbRightEye = obj;

          if (obj instanceof THREE.Mesh) {
            const keep =
              obj.name === "Wolf3D_Head" ||
              obj.name === "Wolf3D_Teeth" ||
              obj.name === "Wolf3D_Hair" ||
              obj.name === "EyeLeft" ||
              obj.name === "EyeRight";
            obj.visible = keep;
            if (keep && obj.morphTargetInfluences && obj.morphTargetDictionary) {
              morphMeshes.push(obj);
            }
            if (obj.name === "Wolf3D_Head") {
              headMeshForBounds = obj;
            }
          }
        });

        // Attach subtle 10% futuristic AI android micro-details to Head bone (temple nodes + ear-cuff LEDs)
        if (headBone) {
          const hb = headBone as THREE.Object3D;
          for (const side of [-1, 1] as const) {
            const templePod = new THREE.Mesh(
              new THREE.CylinderGeometry(0.011, 0.011, 0.008, 16),
              darkTrimMat
            );
            templePod.rotation.z = Math.PI / 2;
            templePod.position.set(side * 0.076, 0.095, 0.055);
            hb.add(templePod);

            const templeLed = new THREE.Mesh(
              new THREE.TorusGeometry(0.008, 0.0022, 8, 20),
              circuitMat
            );
            templeLed.rotation.y = Math.PI / 2;
            templeLed.position.set(side * 0.080, 0.095, 0.055);
            hb.add(templeLed);

            const earCuff = new THREE.Mesh(
              new THREE.TorusGeometry(0.016, 0.0025, 8, 24),
              circuitMat
            );
            earCuff.rotation.y = Math.PI / 2;
            earCuff.position.set(side * 0.086, 0.045, -0.005);
            hb.add(earCuff);
          }
        }

        // Frame tightly on HEAD ONLY: scale & center around Wolf3D_Head bounding box
        modelRoot.updateMatrixWorld(true);
        const targetBox = new THREE.Box3();
        if (headMeshForBounds) {
          targetBox.setFromObject(headMeshForBounds);
        } else {
          targetBox.setFromObject(modelRoot);
        }
        const size = new THREE.Vector3();
        const center = new THREE.Vector3();
        targetBox.getSize(size);
        targetBox.getCenter(center);

        const maxDim = Math.max(size.x, size.y, size.z) || 0.3;
        const scale = 1.55 / maxDim;
        modelRoot.scale.setScalar(scale);
        modelRoot.position.set(
          -center.x * scale,
          -center.y * scale - 0.04,
          -center.z * scale
        );

        headGroup.add(modelRoot);
      },
      undefined,
      () => {
        setWebglFailed(true);
      }
    );

    // Subtle Holographic Background Ring (non-intrusive)
    const ringMat1 = new THREE.MeshBasicMaterial({
      color: 0x22d3ee,
      transparent: true,
      opacity: 0.25,
    });
    const ringMat2 = new THREE.MeshBasicMaterial({
      color: 0xa78bfa,
      transparent: true,
      opacity: 0.18,
      wireframe: true,
    });

    const hudRing1 = new THREE.Mesh(new THREE.TorusGeometry(1.38, 0.009, 8, 84), ringMat1);
    hudRing1.position.set(0, 0, -0.65);
    scene.add(hudRing1);

    const hudRing2 = new THREE.Mesh(new THREE.TorusGeometry(1.56, 0.007, 8, 72), ringMat2);
    hudRing2.position.set(0, 0, -0.75);
    hudRing2.rotation.y = 0.20;
    scene.add(hudRing2);

    // Neural Particles
    const reducedMotion =
      typeof window !== "undefined" &&
      window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    const animOff = !prefs.animationsEnabled || reducedMotion;
    const particleCount = animOff
      ? 0
      : prefs.animationIntensity === "rich"
        ? 110
        : prefs.animationIntensity === "subtle"
          ? 28
          : 64;

    let particles: THREE.Points | null = null;
    let pGeo: THREE.BufferGeometry | null = null;
    let pMat: THREE.PointsMaterial | null = null;

    if (particleCount > 0) {
      pGeo = new THREE.BufferGeometry();
      const positions = new Float32Array(particleCount * 3);
      for (let i = 0; i < particleCount; i++) {
        const theta = Math.random() * Math.PI * 2;
        const phi = Math.acos(2 * Math.random() - 1);
        const r = 1.45 + Math.random() * 0.75;
        positions[i * 3] = r * Math.sin(phi) * Math.cos(theta);
        positions[i * 3 + 1] = r * Math.sin(phi) * Math.sin(theta);
        positions[i * 3 + 2] = r * Math.cos(phi) - 0.3;
      }
      pGeo.setAttribute("position", new THREE.BufferAttribute(positions, 3));
      pMat = new THREE.PointsMaterial({
        color: 0x22d3ee,
        size: 0.03,
        transparent: true,
        opacity: 0.65,
      });
      particles = new THREE.Points(pGeo, pMat);
      scene.add(particles);
    }

    // Animation loop with non-uniform blinking, expression transitions, and viseme lip-sync
    let rafId = 0;
    const clock = new THREE.Clock();
    let nextBlinkAt = 2.4;
    let blinkProgress = -1;
    let smoothJaw = 0;
    let smoothWide = 0;
    let smoothRound = 0;

    const renderFrame = () => {
      const dt = Math.min(0.05, clock.getDelta());
      const elapsed = clock.getElapsedTime();
      const cfg = stateRef.current;
      const sp = speechRef.current;

      const pri = new THREE.Color(cfg.primaryColor);
      const sec = new THREE.Color(cfg.secondaryColor);
      const eyeC = new THREE.Color(cfg.eyeColor);

      circuitMat.color.lerp(pri, 0.12);
      circuitMat.emissive.lerp(pri, 0.12);
      ringMat1.color.lerp(sec, 0.1);
      ringMat2.color.lerp(pri, 0.1);
      rimLight.color.lerp(pri, 0.1);
      accentLight.color.lerp(sec, 0.1);
      if (pMat) pMat.color.lerp(pri, 0.1);

      if (resetFlagRef.current) {
        pointerRef.current = { x: 0, y: 0 };
        headGroup.rotation.set(0, 0, 0);
        resetFlagRef.current = false;
      }

      if (!animOff) {
        const speakNod = sp.isSpeaking ? Math.sin(elapsed * 4.2) * 0.03 * sp.level : 0;
        const speakTilt = sp.isSpeaking ? Math.sin(elapsed * 2.1) * 0.025 : 0;
        const thinkTilt = cfg.state === "ANALYZING" || cfg.state === "SCANNING" ? 0.045 : 0;
        const targetRotY = prefs.robotEyeTracking
          ? pointerRef.current.x * 0.22
          : Math.sin(elapsed * 0.45) * 0.06;
        const targetRotX =
          (prefs.robotEyeTracking ? -pointerRef.current.y * 0.14 : Math.cos(elapsed * 0.35) * 0.03) +
          speakNod;
        const targetRotZ = speakTilt + thinkTilt;

        headGroup.rotation.y += (targetRotY - headGroup.rotation.y) * 0.06;
        headGroup.rotation.x += (targetRotX - headGroup.rotation.x) * 0.06;
        headGroup.rotation.z += (targetRotZ - headGroup.rotation.z) * 0.05;
        headGroup.position.y = 0.04 + Math.sin(elapsed * 1.25) * 0.025;

        // Eye tracking / scanning motion on GLB eyeballs
        const scanOffsetX =
          cfg.state === "SCANNING" || cfg.state === "ANALYZING" ? Math.sin(elapsed * 3.1) * 0.06 : 0;
        const eyeRotY = (prefs.robotEyeTracking ? pointerRef.current.x * 0.18 : 0) + scanOffsetX;
        const eyeRotX = prefs.robotEyeTracking ? -pointerRef.current.y * 0.12 : 0;
        if (glbLeftEye) {
          glbLeftEye.rotation.y = eyeRotY;
          glbLeftEye.rotation.x = eyeRotX;
        }
        if (glbRightEye) {
          glbRightEye.rotation.y = eyeRotY;
          glbRightEye.rotation.x = eyeRotX;
        }

        // Non-uniform natural blinking
        if (elapsed >= nextBlinkAt && blinkProgress < 0) {
          blinkProgress = 0;
        }
        let blinkClose = 0;
        if (blinkProgress >= 0) {
          blinkProgress += dt * 7.2;
          if (blinkProgress >= 1) {
            blinkProgress = -1;
            nextBlinkAt = elapsed + 2.4 + Math.random() * 3.4;
          } else {
            blinkClose = Math.sin(blinkProgress * Math.PI);
          }
        }

        const targetJaw = sp.isSpeaking ? Math.max(0.05, sp.jawOpen) : 0;
        const smileAmt =
          cfg.state === "QUALIFIED_OPPORTUNITY" || cfg.state === "PROFIT" ? 0.45 : 0;
        const targetWide = sp.isSpeaking ? sp.lipWide : smileAmt;
        const targetRound = sp.isSpeaking ? sp.lipRound : 0;

        smoothJaw += (targetJaw - smoothJaw) * 0.38;
        smoothWide += (targetWide - smoothWide) * 0.28;
        smoothRound += (targetRound - smoothRound) * 0.28;

        // Drive ARKit + Oculus Viseme Morph Targets across Wolf3D_Head, Wolf3D_Teeth, EyeLeft, EyeRight
        const visemeMap: Record<string, string> = {
          SIL: "viseme_sil",
          AA: "viseme_aa",
          EE: "viseme_E",
          IH: "viseme_I",
          OH: "viseme_O",
          OU: "viseme_U",
          PP: "viseme_PP",
          FF: "viseme_FF",
          TH: "viseme_TH",
          KK: "viseme_kk",
        };
        const activeVisemeTarget = sp.isSpeaking ? visemeMap[sp.viseme] ?? "viseme_aa" : "viseme_sil";
        const browUpAmt =
          cfg.state === "QUALIFIED_OPPORTUNITY"
            ? 0.45
            : sp.isSpeaking
              ? sp.level * 0.28
              : 0;
        const browDownAmt =
          cfg.state === "RISK_WARNING" || cfg.state === "SAFETY_HALT" ? 0.55 : 0;

        for (const m of morphMeshes) {
          const inf = m.morphTargetInfluences;
          const dict = m.morphTargetDictionary;
          if (!inf || !dict) continue;
          const setM = (name: string, val: number) => {
            const idx = dict[name];
            if (idx !== undefined) inf[idx] = Math.max(0, Math.min(1, val));
          };
          for (const vt of Object.values(visemeMap)) {
            setM(vt, vt === activeVisemeTarget && sp.isSpeaking ? Math.min(0.85, 0.3 + sp.level * 0.65) : 0);
          }
          setM("jawOpen", smoothJaw * 0.72);
          setM("mouthOpen", smoothJaw * 0.55);
          setM("mouthSmile", smileAmt);
          setM("eyeBlinkLeft", blinkClose);
          setM("eyeBlinkRight", blinkClose);
          setM("browInnerUp", browUpAmt);
          setM("browDownLeft", browDownAmt);
          setM("browDownRight", browDownAmt);
        }

        hudRing1.rotation.z += dt * 0.35 * cfg.ringSpeed;
        hudRing2.rotation.z -= dt * 0.25 * cfg.ringSpeed;
        if (particles) {
          particles.rotation.y += dt * 0.1 * Math.max(0.3, cfg.ringSpeed);
        }
      }

      const targetZ = cameraModeRef.current === "closeup" ? 2.15 : 3.10;
      camera.position.z += (targetZ - camera.position.z) * 0.12;
      renderer?.render(scene, camera);

      if (!animOff && isVisible && !document.hidden) {
        rafId = requestAnimationFrame(renderFrame);
      }
    };

    renderFrame();

    const onVisChange = () => {
      if (!document.hidden && !animOff && isVisible) {
        cancelAnimationFrame(rafId);
        rafId = requestAnimationFrame(renderFrame);
      }
    };
    document.addEventListener("visibilitychange", onVisChange);

    return () => {
      cancelAnimationFrame(rafId);
      document.removeEventListener("visibilitychange", onVisChange);
      if (renderer) {
        renderer.domElement.removeEventListener("webglcontextlost", handleContextLost);
        renderer.dispose();
      }
      scene.traverse((obj) => {
        if (obj instanceof THREE.Mesh || obj instanceof THREE.Points) {
          obj.geometry?.dispose();
          if (Array.isArray(obj.material)) {
            obj.material.forEach((m) => m.dispose());
          } else {
            obj.material?.dispose();
          }
        }
      });
    };
  }, [sizePx, prefs.animationsEnabled, prefs.animationIntensity, prefs.robotEyeTracking, isVisible, webglFailed]);

  if (!prefs.robotEnabled) return null;

  const { config, hud } = telemetry;

  const handleMouseMove = (e: React.MouseEvent<HTMLDivElement>) => {
    if (!prefs.robotEyeTracking) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const nx = ((e.clientX - rect.left) / rect.width) * 2 - 1;
    const ny = -(((e.clientY - rect.top) / rect.height) * 2 - 1);
    pointerRef.current = {
      x: Math.max(-1, Math.min(1, nx)),
      y: Math.max(-1, Math.min(1, ny)),
    };
  };

  if (variant === "avatar" && !isFullscreen) {
    const avatarActive = Boolean(motiStatus?.enabled && !motiStatus?.muted && motiStatus?.mic_connected);
    return (
      <div
        data-testid={testId}
        onClick={() => onOpenSidePanel?.()}
        title={onOpenSidePanel ? "Click to open Large Female AI Android Panel" : undefined}
        className={`inline-flex items-center gap-2 rounded-xl border px-2.5 py-1.5 backdrop-blur-md ${
          onOpenSidePanel ? "cursor-pointer hover:brightness-110" : ""
        } ${className}`}
        style={{
          borderColor: `${config.primaryColor}55`,
          backgroundColor: "rgba(13, 21, 35, 0.88)",
        }}
      >
        <div ref={mountRef} style={{ width: sizePx, height: sizePx }} className="shrink-0">
          {webglFailed && (
            <RobotSVGFallback
              color={config.primaryColor}
              eyeColor={config.eyeColor}
              state={config.state}
              sizePx={sizePx}
              mouthLevel={speechHud.isSpeaking ? 0.55 : 0}
            />
          )}
        </div>
        <div className="min-w-0 font-mono text-[11px]">
          <div className="font-bold tracking-wider" style={{ color: config.primaryColor }}>
            {speechHud.isSpeaking ? "SPEAKING" : config.label}
          </div>
          <div className="truncate text-[10px] text-[var(--text-muted)]">
            {hud.mt5Connection}
          </div>
        </div>
        <span
          data-testid={`${testId}-moti-state`}
          className={`rounded border px-1.5 py-0.5 font-mono text-[10px] font-semibold ${
            avatarActive
              ? "border-emerald-400/60 bg-emerald-500/20 text-emerald-200"
              : "border-amber-500/40 bg-amber-500/15 text-amber-200"
          }`}
        >
          MOTI: {motiStatus?.state ?? "INITIALIZING"}
        </span>
      </div>
    );
  }

  const waveformBars = Array.from({ length: 16 }, (_, idx) => {
    const wave = speechHud.isSpeaking
      ? Math.max(0.2, Math.min(1, speechHud.level * (0.65 + 0.55 * Math.sin(idx * 0.9))))
      : 0.12;
    return Math.round(wave * 100);
  });

  const backendMicActive = Boolean(
    motiStatus?.enabled &&
      !motiStatus?.muted &&
      motiStatus?.mic_connected &&
      ((motiStatus?.frames_received ?? 0) > 0 || wsFramesSent > 0)
  );
  const audioStreamConnected = Boolean(
    (motiStatus?.mic_connected && (motiStatus?.frames_received ?? 0) > 0) ||
      (wsConnected && wsFramesSent > 0)
  );
  const wakeListenerActive = Boolean(backendMicActive || (wsConnected && wsFramesSent > 0 && !motiStatus?.muted));
  const selectedDeviceLabel =
    motiStatus?.device_name ||
    micDevices.find((d) => d.deviceId === selectedDeviceId)?.label ||
    "Detecting Windows Mic...";
  const motiStateText = motiStatus?.state ?? "INITIALIZING";

  const motiControlBar = (
    <div
      data-testid={`${testId}-moti-hud`}
      className="mt-2.5 space-y-1.5 rounded-lg border border-cyan-500/35 bg-[var(--bg-canvas)]/85 p-2.5 font-mono text-[10px]"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span
            data-testid={`${testId}-moti-state`}
            className={`inline-flex items-center gap-1.5 rounded border px-2.5 py-1 text-[11px] font-bold tracking-wide ${
              motiStatus?.enabled && !motiStatus?.muted && motiStatus?.mic_connected
                ? "border-emerald-400/70 bg-emerald-500/20 text-emerald-200"
                : motiStateText === "ERROR"
                  ? "border-rose-400/70 bg-rose-500/20 text-rose-200"
                  : "border-amber-400/60 bg-amber-500/15 text-amber-200"
            }`}
          >
            {motiStatus?.muted ? <MicOff className="h-3.5 w-3.5" /> : <Mic className="h-3.5 w-3.5" />}
            HEY MOTI: {motiStateText}
          </span>
          <span className="text-slate-300">
            Wake Listener:{" "}
            <span className={wakeListenerActive ? "font-semibold text-emerald-300" : "text-slate-400"}>
              {wakeListenerActive ? "ACTIVE" : "INACTIVE"}
            </span>
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {motiStatus?.enabled && (
            <button
              type="button"
              onClick={() => void controlMoti(motiStatus.muted ? "unmute" : "mute")}
              className="rounded border border-slate-700 bg-slate-900 px-2 py-0.5 text-slate-200 hover:border-cyan-500/40"
            >
              {motiStatus.muted ? "Unmute" : "Mute"}
            </button>
          )}
          {(speechHud.isSpeaking || motiStatus?.state === "SPEAKING") && (
            <button
              type="button"
              onClick={() => void controlMoti("interrupt")}
              className="rounded border border-amber-500/40 bg-amber-500/15 px-2 py-0.5 text-amber-200"
            >
              Interrupt
            </button>
          )}
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[10px] text-slate-300">
        <span>
          Mic:{" "}
          <span className={motiStatus?.mic_connected ? "font-semibold text-emerald-300" : "text-amber-300"}>
            {motiStatus?.mic_connected ? "CONNECTED" : "DISCONNECTED"}
          </span>
        </span>
        <span>
          Audio Stream:{" "}
          <span className={audioStreamConnected ? "font-semibold text-emerald-300" : "text-slate-400"}>
            {audioStreamConnected ? "CONNECTED" : "DISCONNECTED"}
          </span>{" "}
          ({motiStatus?.frames_received ?? 0} frames)
        </span>
        <span className="truncate max-w-[260px]" title={selectedDeviceLabel}>
          Device: <span className="text-cyan-200">{selectedDeviceLabel}</span>
        </span>
      </div>

      {(micDetailError || motiStatus?.last_error) && (
        <div className="text-[10px] text-rose-300">
          Mic Error: {micDetailError || motiStatus?.last_error}
        </div>
      )}
      {motiStatus?.last_question && (
        <div className="text-[10px] text-slate-400">
          Heard: &quot;{motiStatus.last_question}&quot;
        </div>
      )}
    </div>
  );

  const activityPanel = (
    <div
      data-testid={`${testId}-activity`}
      className="terminal-subcard mt-3 flex flex-col gap-2 p-2.5 font-mono text-[11px]"
    >
      <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-1.5">
        <span className="font-semibold tracking-wider text-cyan-300">
          {showDiagnostics ? `DEV DIAGNOSTICS (${tasks.length})` : `VOICE TRANSCRIPT (${tasks.length})`}
        </span>
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => setShowDiagnostics((v) => !v)}
            className="rounded border border-[var(--border-subtle)] px-1.5 py-0.5 text-[9px] text-cyan-300 hover:bg-slate-800"
          >
            {showDiagnostics ? "User Transcript" : "Diagnostics"}
          </button>
          <button
            type="button"
            onClick={handleClearTasks}
            className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-1.5 py-0.5 text-[10px] text-[var(--text-muted)] hover:text-rose-300"
          >
            <Trash2 className="h-3 w-3" /> Clear
          </button>
        </div>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)]/60 px-2 py-1 text-[10px]">
        <span className="text-slate-300">
          Voice: <span className="text-cyan-300">{speechHud.diagnostics.provider || "en_US-amy-medium"}</span>
        </span>
        <span className="text-slate-300">
          Status:{" "}
          <span
            data-testid="voice-playback-state"
            className={
              speechHud.playbackState === "PLAYING" || speechHud.isSpeaking
                ? "font-semibold text-cyan-300"
                : speechHud.playbackState === "PLAYBACK_BLOCKED" || speechHud.playbackState === "ERROR"
                  ? "font-semibold text-rose-300"
                  : speechHud.playbackState === "FALLBACK_ACTIVE" || !prefs.voice.enabled || prefs.voice.muted
                    ? "text-sem-warning"
                    : "text-sem-profit"
            }
          >
            {!prefs.voice.enabled || prefs.voice.muted
              ? "MUTED"
              : speechHud.playbackState !== "IDLE"
                ? speechHud.playbackState
                : "READY"}
          </span>
        </span>
      </div>
      {(speechHud.playbackState === "PLAYBACK_BLOCKED" || speechHud.lastError?.includes("AUDIO PLAYBACK BLOCKED")) && (
        <div className="flex items-center justify-between gap-2 rounded border border-amber-500/50 bg-amber-500/15 px-2 py-1 text-[10px] text-amber-200">
          <span>Audio playback blocked by browser autoplay policy.</span>
          <button
            type="button"
            onClick={() => void voiceEngine.unlockAudio(prefs.voice)}
            className="rounded border border-amber-400/60 bg-amber-500/25 px-1.5 py-0.5 font-semibold text-amber-100 hover:bg-amber-500/35"
          >
            Unlock Audio
          </button>
        </div>
      )}
      {showDiagnostics && (
        <div
          data-testid="voice-audio-diagnostics"
          className="rounded border border-[var(--border-subtle)] bg-slate-950/70 px-2 py-1 text-[9px] text-slate-300"
        >
          TTS Provider: <span className="text-cyan-300">{speechHud.diagnostics.provider}</span> | Synthesis:{" "}
          <span className="text-cyan-300">{speechHud.diagnostics.synthesisStatus}</span> | Audio Generated:{" "}
          <span className="text-cyan-300">{speechHud.diagnostics.audioGenerated ? "YES" : "NO"}</span> | Bytes:{" "}
          <span className="text-cyan-300">{speechHud.diagnostics.byteCount}</span> | Duration:{" "}
          <span className="text-cyan-300">{Math.round(speechHud.diagnostics.durationMs)}ms</span> | Playback:{" "}
          <span className="text-cyan-300">{speechHud.playbackState}</span> | Started:{" "}
          <span className="text-cyan-300">{speechHud.diagnostics.playbackStarted ? "YES" : "NO"}</span> | Completed:{" "}
          <span className="text-cyan-300">{speechHud.diagnostics.playbackCompleted ? "YES" : "NO"}</span> | Fallback:{" "}
          <span className="text-cyan-300">{speechHud.diagnostics.fallbackStatus}</span> | Lip-Sync:{" "}
          <span className="text-cyan-300">{speechHud.diagnostics.lipSyncStatus}</span>
          {speechHud.diagnostics.failureReason ? (
            <span className="text-rose-300"> | Error: {speechHud.diagnostics.failureReason}</span>
          ) : null}
        </div>
      )}
      {/* Quick Push-to-Talk & Text Q&A */}
      <div className="space-y-1.5 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)]/70 p-2">
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={toggleMic}
            title={listening ? "Listening..." : "Push-to-Talk Voice Command / Question"}
            className={`inline-flex items-center gap-1 rounded border px-2 py-1 text-[10px] ${
              listening
                ? "border-rose-500/50 bg-rose-500/20 text-rose-200"
                : "border-cyan-500/40 bg-cyan-500/15 text-cyan-200"
            }`}
          >
            {listening ? <MicOff className="h-3 w-3" /> : <Mic className="h-3 w-3" />}
            {listening ? "Listening" : "Ask Mic"}
          </button>
          <input
            type="text"
            value={qaInput}
            onChange={(e) => setQaInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !qaBusy) void submitVoiceQuery(qaInput, false);
            }}
            placeholder="Ask live MT5 trades, P&L, losses, or commands..."
            className="min-w-0 flex-1 rounded border border-slate-700 bg-slate-900 px-2 py-1 text-[10px] text-slate-100"
          />
          <button
            type="button"
            disabled={qaBusy || !qaInput.trim()}
            onClick={() => void submitVoiceQuery(qaInput, false)}
            className="inline-flex items-center gap-1 rounded border border-emerald-500/40 bg-emerald-500/15 px-2 py-1 text-[10px] text-emerald-200 disabled:opacity-40"
          >
            <Send className="h-3 w-3" />
          </button>
        </div>
        {qaAnswer && (
          <div className="flex flex-wrap items-center justify-between gap-2 text-[10px] text-cyan-100">
            <span>{qaAnswer}</span>
            {qaNeedsConfirm && (
              <button
                type="button"
                onClick={() => void submitVoiceQuery("confirm", true)}
                className="rounded border border-amber-500/50 bg-amber-500/20 px-2 py-0.5 font-semibold text-amber-200"
              >
                Confirm Command
              </button>
            )}
          </div>
        )}
      </div>
      {tasks.length === 0 ? (
        <div className="py-3 text-center text-[10px] text-[var(--text-muted)]">
          No backend tasks recorded yet. Trigger a Market Scan, Chart Analysis, Strategy Vote, Backtest, or Fund Manager action to hear live voice results.
        </div>
      ) : (
        <div className="max-h-56 space-y-1.5 overflow-y-auto pr-1">
          {tasks.map((t) => {
            const stColor =
              t.status === "COMPLETED"
                ? "text-emerald-300 border-emerald-500/35 bg-emerald-500/10"
                : t.status === "REJECTED"
                  ? "text-amber-300 border-amber-500/35 bg-amber-500/10"
                  : t.status === "FAILED"
                    ? "text-rose-300 border-rose-500/35 bg-rose-500/10"
                    : "text-cyan-300 border-cyan-500/35 bg-cyan-500/10";
            return (
              <div
                key={t.task_id}
                className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)]/70 p-2"
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex min-w-0 items-center gap-1.5">
                    {showDiagnostics && (
                      <>
                        <span className={`rounded border px-1 py-0.5 text-[9px] font-bold ${stColor}`}>
                          {t.status}
                        </span>
                        <span className="rounded bg-slate-800 px-1 py-0.5 text-[9px] text-purple-300">
                          {t.source_module}
                        </span>
                      </>
                    )}
                    <span className="truncate font-semibold text-slate-100">
                      {showDiagnostics ? t.action_name : "MOTI"}
                    </span>
                  </div>
                  <div className="flex shrink-0 items-center gap-1">
                    {showDiagnostics && (
                      <span className="text-[9px] text-[var(--text-muted)]">{t.speech_status}</span>
                    )}
                    {t.speech_event_id && (
                      <button
                        type="button"
                        title="Replay voice announcement"
                        onClick={() => handleReplay(t.speech_event_id)}
                        className="rounded border border-cyan-500/30 bg-cyan-500/10 p-1 text-cyan-300 hover:bg-cyan-500/20"
                      >
                        <Play className="h-2.5 w-2.5" />
                      </button>
                    )}
                  </div>
                </div>
                {t.result_summary && (
                  <div className="mt-1 text-[10px] text-slate-300">{t.result_summary}</div>
                )}
                {showDiagnostics && t.error_reason && (
                  <div className="mt-0.5 text-[9px] text-rose-300">{t.error_reason}</div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );

  return (
    <div
      ref={rootRef}
      data-testid={testId}
      onMouseMove={handleMouseMove}
      onMouseLeave={() => {
        pointerRef.current = { x: 0, y: 0 };
      }}
      className={
        isFullscreen
          ? `fixed inset-0 z-[100] flex flex-col overflow-y-auto bg-[#040710]/98 p-5 backdrop-blur-xl ${className}`
          : `terminal-card relative overflow-hidden p-4 ${className}`
      }
      style={{
        borderColor: `${config.primaryColor}45`,
        boxShadow: `0 0 32px -14px ${config.primaryColor}55`,
      }}
    >
      {/* Subtle HUD Corner Brackets */}
      <div className="pointer-events-none absolute inset-0 opacity-35">
        <div className="absolute left-2 top-2 h-3 w-3 border-l-2 border-t-2" style={{ borderColor: config.primaryColor }} />
        <div className="absolute right-2 top-2 h-3 w-3 border-r-2 border-t-2" style={{ borderColor: config.primaryColor }} />
        <div className="absolute bottom-2 left-2 h-3 w-3 border-b-2 border-l-2" style={{ borderColor: config.primaryColor }} />
        <div className="absolute bottom-2 right-2 h-3 w-3 border-b-2 border-r-2" style={{ borderColor: config.primaryColor }} />
      </div>

      {/* Top Status Bar */}
      <div className="relative z-10 flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-subtle)] pb-2.5">
        <div className="flex items-center gap-2">
          <Cpu className="h-4 w-4" style={{ color: config.primaryColor }} />
          <span className="font-mono text-xs font-bold tracking-wider" style={{ color: config.primaryColor }}>
            {speechHud.isSpeaking ? "SPEAKING" : config.label}
          </span>
          {speechHud.isSpeaking && (
            <span className="inline-flex items-center gap-1 rounded border border-cyan-500/40 bg-cyan-500/15 px-1.5 py-0.5 font-mono text-[10px] text-cyan-200">
              <Volume2 className="h-3 w-3 animate-pulse" /> LIVE VOICE
            </span>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            title={prefs.voice.enabled ? "Mute AI Voice" : "Unmute AI Voice"}
            onClick={() => {
              const next = !prefs.voice.enabled;
              if (!next) voiceEngine.stop();
              updateVoice({ enabled: next });
            }}
            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-1 text-[var(--text-muted)] hover:text-cyan-300"
          >
            {!prefs.voice.enabled ? <VolumeX className="h-3 w-3 text-rose-400" /> : <Volume2 className="h-3 w-3" />}
          </button>
          <button
            type="button"
            title="Reset visual orientation"
            onClick={() => {
              resetFlagRef.current = true;
            }}
            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-1 text-[var(--text-muted)] hover:text-cyan-300"
          >
            <RotateCcw className="h-3 w-3" />
          </button>
          {!isFullscreen && variant !== "panel" && (
            <button
              type="button"
              title={compactView ? "Large 3D view" : "Compact view"}
              onClick={() => setCompactView((v) => !v)}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-1 text-[var(--text-muted)] hover:text-cyan-300"
            >
              {compactView ? <Maximize2 className="h-3 w-3" /> : <Minimize2 className="h-3 w-3" />}
            </button>
          )}
          <button
            type="button"
            data-testid="toggle-camera-mode-btn"
            onClick={() => {
              const next = cameraMode === "normal" ? "closeup" : "normal";
              cameraModeRef.current = next;
              setCameraMode(next);
            }}
            className={`rounded border px-2 py-0.5 font-mono text-[10px] font-semibold ${
              cameraMode === "closeup"
                ? "border-purple-400/60 bg-purple-500/20 text-purple-200"
                : "border-[var(--border-subtle)] bg-[var(--bg-canvas)] text-[var(--text-secondary)] hover:border-cyan-500/40"
            }`}
          >
            {cameraMode === "closeup" ? "NORMAL VIEW" : "FACE CLOSE-UP"}
          </button>
          {!isFullscreen && onOpenSidePanel && !isSidePanel && (
            <button
              type="button"
              data-testid="expand-ai-panel-btn"
              onClick={onOpenSidePanel}
              className="inline-flex items-center gap-1 rounded border border-purple-500/40 bg-purple-500/15 px-2 py-0.5 font-mono text-[10px] font-semibold text-purple-200 hover:bg-purple-500/25"
            >
              <PanelRightOpen className="h-3 w-3" /> EXPAND AI
            </button>
          )}
          {!isFullscreen ? (
            <button
              type="button"
              data-testid="open-ai-fullscreen-btn"
              onClick={enterFullscreen}
              className="inline-flex items-center gap-1 rounded border border-cyan-500/40 bg-cyan-500/15 px-2 py-0.5 font-mono text-[10px] font-semibold text-cyan-200 hover:bg-cyan-500/25"
            >
              <Expand className="h-3 w-3" /> FULLSCREEN
            </button>
          ) : (
            <>
              <Link
                href="/settings"
                onClick={exitFullscreen}
                className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-0.5 font-mono text-[10px] text-[var(--text-secondary)] hover:text-cyan-300"
              >
                <Settings className="h-3 w-3" /> Voice Settings
              </Link>
              <button
                type="button"
                data-testid="exit-ai-fullscreen-btn"
                onClick={exitFullscreen}
                className="inline-flex items-center gap-1 rounded border border-rose-500/40 bg-rose-500/15 px-2.5 py-0.5 font-mono text-[10px] font-semibold text-rose-200 hover:bg-rose-500/25"
              >
                <Minimize2 className="h-3 w-3" /> EXIT FULLSCREEN (ESC)
              </button>
            </>
          )}
          {showHudPanels && !isFullscreen && (
            <button
              type="button"
              onClick={() => setExpanded((e) => !e)}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-0.5 font-mono text-[10px] text-[var(--text-secondary)] hover:border-cyan-500/50"
            >
              {expanded ? "Hide HUD" : "Expand HUD"}
            </button>
          )}
          {!isFullscreen && (
            <button
              type="button"
              onClick={() => setShowActivity((a) => !a)}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-0.5 font-mono text-[10px] text-[var(--text-secondary)] hover:border-purple-500/50"
            >
              {showActivity ? "Hide Log" : `Activity (${tasks.length})`}
            </button>
          )}
          {isSidePanel && onCloseSidePanel && !isFullscreen && (
            <button
              type="button"
              data-testid="close-ai-panel-btn"
              title="Minimize AI Side Panel"
              onClick={onCloseSidePanel}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-1 text-[var(--text-muted)] hover:text-rose-300"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          )}
        </div>
      </div>

      {/* Main 3D Robot + Optional Holographic HUD */}
      <div
        className={`relative z-10 mt-3 flex flex-col items-center gap-4 ${
          isFullscreen
            ? "mx-auto w-full max-w-7xl flex-1 justify-between lg:flex-row lg:items-center"
            : isSidePanel
              ? ""
              : "lg:flex-row"
        }`}
      >
        <div
          className={`flex flex-col items-center ${
            isFullscreen ? "lg:flex-[1.35] justify-center" : ""
          }`}
        >
          <div
            className="relative flex shrink-0 cursor-pointer items-center justify-center rounded-full"
            style={{ width: sizePx, height: sizePx }}
            onClick={() => !isFullscreen && showHudPanels && setExpanded((e) => !e)}
            title="Click to toggle holographic HUD"
          >
            <div ref={mountRef} style={{ width: sizePx, height: sizePx }}>
              {webglFailed && (
                <RobotSVGFallback
                  color={config.primaryColor}
                  eyeColor={config.eyeColor}
                  state={config.state}
                  sizePx={sizePx}
                  mouthLevel={speechHud.isSpeaking ? 0.55 : 0}
                />
              )}
            </div>
          </div>

          {!isFullscreen && (
            <>
              {/* Live Voice Waveform Visualizer */}
              <div className="mt-2 flex h-5 items-end justify-center gap-1">
                {waveformBars.map((h, idx) => (
                  <span
                    key={idx}
                    className="w-1 rounded-full transition-all duration-100"
                    style={{
                      height: `${Math.max(15, h)}%`,
                      backgroundColor: speechHud.isSpeaking ? config.primaryColor : "#334155",
                      opacity: speechHud.isSpeaking ? 0.9 : 0.45,
                    }}
                  />
                ))}
              </div>

              {speechHud.caption && (
                <div className="mt-2 w-full max-w-md rounded border border-cyan-500/30 bg-cyan-500/10 px-3 py-1.5 text-center font-mono text-[11px] text-cyan-100">
                  <span className="text-[9px] uppercase tracking-wider text-cyan-300">
                    {speechHud.isSpeaking ? "Speaking:" : "Last Spoken:"}
                  </span>{" "}
                  {speechHud.caption}
                </div>
              )}
              {speechHud.lastError?.includes("AUDIO PLAYBACK BLOCKED") && (
                <div className="mt-1.5 rounded border border-amber-500/40 bg-amber-500/15 px-2.5 py-1 text-center font-mono text-[10px] font-semibold text-amber-200">
                  AUDIO PLAYBACK BLOCKED — CLICK ENABLE FEMALE AI VOICE
                </div>
              )}
            </>
          )}
        </div>

        <div className={`w-full ${isFullscreen ? "lg:w-[460px] lg:shrink-0" : "flex-1"}`}>
          {isFullscreen && tasks[0] && (
            <div className="terminal-subcard mb-2.5 border border-cyan-500/35 bg-cyan-500/5 p-2.5 font-mono text-[11px]">
              <div className="flex items-center justify-between text-[10px] uppercase text-cyan-300">
                <span>Current Task ({tasks[0].source_module})</span>
                <span>{tasks[0].status}</span>
              </div>
              <div className="mt-1 font-semibold text-slate-100">{tasks[0].action_name}</div>
              {tasks[0].result_summary && (
                <div className="mt-1 text-[11px] text-slate-300">{tasks[0].result_summary}</div>
              )}
            </div>
          )}

          {showHudPanels && (expanded || isFullscreen) && (
            <div className="grid w-full gap-2 font-mono text-[11px] sm:grid-cols-2 lg:grid-cols-3">
              <div className="terminal-subcard p-2">
                <div className="text-[10px] uppercase text-[var(--text-muted)]">Current Market</div>
                <div className="mt-0.5 font-semibold text-slate-100">
                  {hud.currentMarket}
                  {hud.candidateDirection ? ` (${hud.candidateDirection})` : ""}
                </div>
              </div>
              <div className="terminal-subcard p-2">
                <div className="text-[10px] uppercase text-[var(--text-muted)]">Market Regime</div>
                <div className="mt-0.5 font-semibold text-sem-purple">{hud.marketRegime}</div>
              </div>
              <div className="terminal-subcard p-2">
                <div className="text-[10px] uppercase text-[var(--text-muted)]">Scanner Progress</div>
                <div className="mt-0.5 font-semibold text-sem-info">{hud.scannerProgress}</div>
              </div>
              <div className="terminal-subcard p-2">
                <div className="text-[10px] uppercase text-[var(--text-muted)]">Eligible Setups</div>
                <div className="mt-0.5 font-semibold text-sem-profit">{hud.eligibleOpportunities}</div>
              </div>
              <div className="terminal-subcard p-2">
                <div className="text-[10px] uppercase text-[var(--text-muted)]">Calibration &amp; Prob</div>
                <div className="mt-0.5 font-semibold text-sem-purple">
                  {hud.calibrationStatus}
                  {hud.calibratedProbabilityPct != null ? ` (${hud.calibratedProbabilityPct}%)` : ""}
                </div>
              </div>
              <div className="terminal-subcard p-2">
                <div className="text-[10px] uppercase text-[var(--text-muted)]">MT5 Connection</div>
                <div
                  className={`mt-0.5 font-semibold ${
                    hud.mt5Connection.startsWith("CONNECTED") ? "text-sem-profit" : "text-sem-loss"
                  }`}
                >
                  {hud.mt5Connection}
                </div>
              </div>
            </div>
          )}

          {motiControlBar}
          {(showActivity || isFullscreen) && activityPanel}
        </div>
      </div>

      {/* Fullscreen Bottom Voice Waveform & Highlighted Caption Bar */}
      {isFullscreen && (
        <div className="relative z-10 mx-auto mt-3 flex w-full max-w-7xl flex-wrap items-center justify-between gap-3 rounded-xl border border-cyan-500/30 bg-slate-950/80 px-4 py-2.5 font-mono text-xs backdrop-blur">
          <div className="flex items-center gap-2">
            <div className="flex h-6 items-end gap-1">
              {waveformBars.map((h, idx) => (
                <span
                  key={idx}
                  className="w-1 rounded-full transition-all duration-100"
                  style={{
                    height: `${Math.max(18, h)}%`,
                    backgroundColor: speechHud.isSpeaking ? config.primaryColor : "#334155",
                    opacity: speechHud.isSpeaking ? 0.95 : 0.45,
                  }}
                />
              ))}
            </div>
            <span className="rounded border border-cyan-500/35 bg-cyan-500/10 px-2 py-0.5 text-[10px] font-bold text-cyan-200">
              {speechHud.isSpeaking ? `LIVE SPEAKING (${speechHud.viseme})` : prefs.voice.enabled ? "VOICE READY" : "MUTED"}
            </span>
          </div>
          <div className="min-w-0 flex-1 truncate text-center text-cyan-100">
            {speechHud.lastError?.includes("AUDIO PLAYBACK BLOCKED")
              ? "AUDIO PLAYBACK BLOCKED — CLICK ENABLE FEMALE AI VOICE"
              : speechHud.caption || "Waiting for next trading intelligence announcement..."}
          </div>
          <button
            type="button"
            onClick={() => {
              const next = !prefs.voice.enabled;
              if (!next) voiceEngine.stop();
              updateVoice({ enabled: next });
            }}
            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 text-[10px] text-slate-200 hover:border-cyan-500/40"
          >
            {prefs.voice.enabled ? "Mute Voice" : "Unmute Voice"}
          </button>
        </div>
      )}

      {/* Conditional State Overlays (Safety Halt / Disconnected / Execution Stages) */}
      {hud.safetyReason && (config.state === "SAFETY_HALT" || config.state === "RISK_WARNING") && (
        <div className="relative z-10 mt-2.5 rounded border border-amber-500/40 bg-amber-500/10 px-3 py-1.5 font-mono text-[11px] text-amber-200">
          <strong>{config.state === "SAFETY_HALT" ? "SAFETY LOCK:" : "RISK NOTICE:"}</strong> {hud.safetyReason}
        </div>
      )}

      {hud.disconnectedService && config.state === "DISCONNECTED" && (
        <div className="relative z-10 mt-2.5 rounded border border-rose-500/40 bg-rose-500/10 px-3 py-1.5 font-mono text-[11px] text-rose-200">
          <strong>DISCONNECTED:</strong> {hud.disconnectedService}
        </div>
      )}

      {config.state === "EXECUTING" && hud.executionStage && (
        <div className="relative z-10 mt-2.5 flex flex-wrap gap-1.5 font-mono text-[10px]">
          {EXECUTION_STAGES.map((st) => {
            const active = st === hud.executionStage;
            return (
              <span
                key={st}
                className={`rounded border px-2 py-0.5 ${
                  active
                    ? "border-emerald-400 bg-emerald-500/20 text-emerald-200 font-semibold"
                    : "border-slate-700 bg-slate-900 text-slate-500"
                }`}
              >
                {st}
              </span>
            );
          })}
        </div>
      )}
    </div>
  );
}
