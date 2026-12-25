"use client";

import { getApiBaseUrl } from "@/lib/api";

export type VoiceLanguage = "HINGLISH" | "HINDI" | "ENGLISH";
export type VoiceCharacter = "FEMALE_AI_ANDROID" | "NEUTRAL_AI";
export type VoiceProvider =
  | "PIPER_LOCAL"
  | "OPTIONAL_NATIVE_WINDOWS_TTS"
  | "BROWSER_WEB_SPEECH";
export type AnnouncementFrequency = "IMPORTANT_ONLY" | "BALANCED" | "DETAILED";

export const VOICE_CATEGORIES = [
  "Startup and Shutdown",
  "Market Scanning",
  "Market Analysis",
  "Opportunity Found",
  "Trade Executed",
  "Position Monitoring",
  "Profit Alerts",
  "Loss Alerts",
  "Risk Warnings",
  "MT5 Connection",
  "System Errors",
] as const;

export interface VoiceSettings {
  enabled: boolean;
  muted: boolean;
  character: VoiceCharacter;
  language: VoiceLanguage;
  provider: VoiceProvider;
  fallbackProvider: VoiceProvider;
  voiceName: string;
  frequency: AnnouncementFrequency;
  speed: number;
  pitch: number;
  volume: number; // 0..1
  disabledCategories: Record<string, boolean>;
}

export const DEFAULT_VOICE_SETTINGS: VoiceSettings = {
  enabled: true,
  muted: false,
  character: "FEMALE_AI_ANDROID",
  language: "HINGLISH",
  provider: "PIPER_LOCAL",
  fallbackProvider: "BROWSER_WEB_SPEECH",
  voiceName: "",
  frequency: "BALANCED",
  speed: 1.0,
  pitch: 1.0,
  volume: 0.75,
  disabledCategories: {},
};

export type VisemeCode = "SIL" | "AA" | "EE" | "IH" | "OH" | "OU" | "PP" | "FF" | "TH" | "KK";

export type PlaybackLifecycleState =
  | "IDLE"
  | "SYNTHESIZING"
  | "AUDIO_READY"
  | "PLAYING"
  | "COMPLETED"
  | "FALLBACK_ACTIVE"
  | "PLAYBACK_BLOCKED"
  | "ERROR";

export interface PlaybackDiagnostics {
  provider: string;
  synthesisStatus: "IDLE" | "SYNTHESIZING" | "SUCCESS" | "FAILED" | "SKIPPED";
  audioGenerated: boolean;
  byteCount: number;
  durationMs: number;
  playbackStarted: boolean;
  playbackCompleted: boolean;
  failureReason: string | null;
  fallbackStatus: "STANDBY" | "ACTIVE" | "SUCCEEDED" | "FAILED" | "N/A";
  lipSyncStatus: "IDLE" | "SYNCED_TO_AUDIO" | "STOPPED";
}

export interface SpeechState {
  isSpeaking: boolean;
  playbackState: PlaybackLifecycleState;
  diagnostics: PlaybackDiagnostics;
  level: number; // 0..1 mouth openness
  viseme: VisemeCode;
  jawOpen: number;
  lipWide: number;
  lipRound: number;
  caption: string;
  activeProvider: string;
  lastError: string | null;
  unlocked: boolean;
}

function splitIntoSpeechChunks(text: string, maxLen = 320): string[] {
  const clean = text.replace(/\s+/g, " ").trim();
  if (!clean) return [];
  if (clean.length <= maxLen) return [clean];
  const sentences = clean.split(/(?<=[.!?])\s+/);
  const chunks: string[] = [];
  let current = "";
  for (const s of sentences) {
    if (!s) continue;
    if (s.length > maxLen) {
      if (current) {
        chunks.push(current);
        current = "";
      }
      const words = s.split(" ");
      let part = "";
      for (const w of words) {
        if ((part + " " + w).trim().length > maxLen) {
          if (part) chunks.push(part);
          part = w;
        } else {
          part = (part ? part + " " : "") + w;
        }
      }
      if (part) chunks.push(part);
    } else if ((current + " " + s).trim().length > maxLen) {
      if (current) chunks.push(current);
      current = s;
    } else {
      current = (current ? current + " " : "") + s;
    }
  }
  if (current) chunks.push(current);
  return chunks;
}

type SpeechListener = (state: SpeechState) => void;

function textToVisemeTimeline(text: string): VisemeCode[] {
  const clean = text.toLowerCase().replace(/[^a-z0-9\s]/g, " ");
  const out: VisemeCode[] = [];
  for (let i = 0; i < clean.length; i++) {
    const ch = clean[i];
    if (ch === " ") {
      out.push("SIL");
    } else if ("pbm".includes(ch)) {
      out.push("PP");
    } else if ("fv".includes(ch)) {
      out.push("FF");
    } else if (ch === "t" && clean[i + 1] === "h") {
      out.push("TH");
      i++;
    } else if ("tdnlsz".includes(ch)) {
      out.push("TH");
    } else if ("kgcqrx".includes(ch)) {
      out.push("KK");
    } else if ("a".includes(ch)) {
      out.push("AA");
    } else if ("e".includes(ch)) {
      out.push("EE");
    } else if ("iy".includes(ch)) {
      out.push("IH");
    } else if ("o".includes(ch)) {
      out.push("OH");
    } else if ("uw".includes(ch)) {
      out.push("OU");
    } else {
      out.push("AA");
    }
  }
  return out.length > 0 ? out : ["SIL"];
}

class RobotVoiceEngine {
  private listeners = new Set<SpeechListener>();
  private state: SpeechState = {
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
  };
  private audioCtx: AudioContext | null = null;
  private currentSource: AudioBufferSourceNode | null = null;
  private currentAudio: HTMLAudioElement | null = null;
  private rafId = 0;
  private currentPriority = 4;
  private stopGeneration = 0;
  private speakChain: Promise<void> = Promise.resolve();

  subscribe(fn: SpeechListener): () => void {
    this.listeners.add(fn);
    fn(this.state);
    return () => {
      this.listeners.delete(fn);
    };
  }

  private emit(patch: Partial<SpeechState>): void {
    this.state = { ...this.state, ...patch };
    for (const fn of this.listeners) {
      fn(this.state);
    }
  }

  async unlockAudio(settings?: VoiceSettings): Promise<boolean> {
    if (typeof window === "undefined") return false;
    try {
      const AudioCtx =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      if (!this.audioCtx) this.audioCtx = new AudioCtx();
      if (this.audioCtx.state === "suspended") {
        await this.audioCtx.resume();
      }
      const isRunning = this.audioCtx.state === "running";
      if (isRunning) {
        try {
          const silentBuf = this.audioCtx.createBuffer(1, 1, 22050);
          const silentSrc = this.audioCtx.createBufferSource();
          silentSrc.buffer = silentBuf;
          silentSrc.connect(this.audioCtx.destination);
          silentSrc.start(0);
        } catch {
          // ignore
        }
      }
      this.emit({ unlocked: isRunning, lastError: isRunning ? null : "AudioContext suspended" });
      if (isRunning && settings) {
        await this.speak(
          settings.language === "HINDI"
            ? "एआई वॉयस तैयार है।"
            : settings.language === "ENGLISH"
              ? "AI Voice enabled."
              : "AI Voice active hai.",
          settings,
          { priority: "HIGH" }
        );
      }
      return isRunning;
    } catch (err) {
      this.emit({ unlocked: false, lastError: err instanceof Error ? err.message : "Audio unlock failed" });
      return false;
    }
  }

  stop(): void {
    this.stopGeneration++;
    cancelAnimationFrame(this.rafId);
    if (this.currentAudio) {
      try {
        this.currentAudio.pause();
        this.currentAudio.currentTime = 0;
        if (this.currentAudio.src.startsWith("blob:")) {
          URL.revokeObjectURL(this.currentAudio.src);
        }
      } catch {
        // ignore
      }
      this.currentAudio = null;
    }
    if (this.currentSource) {
      try {
        this.currentSource.stop();
        this.currentSource.disconnect();
      } catch {
        // ignore
      }
      this.currentSource = null;
    }
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      try {
        window.speechSynthesis.cancel();
      } catch {
        // ignore
      }
    }
    this.currentPriority = 4;
    this.emit({
      isSpeaking: false,
      playbackState: "IDLE",
      level: 0,
      viseme: "SIL",
      jawOpen: 0,
      lipWide: 0,
      lipRound: 0,
      caption: "",
    });
  }

  private priorityRank(p: string): number {
    if (p === "CRITICAL") return 1;
    if (p === "HIGH") return 2;
    if (p === "NORMAL") return 3;
    return 4;
  }

  async speak(
    text: string,
    settings: VoiceSettings,
    opts?: { priority?: string; category?: string; onStart?: () => void }
  ): Promise<{
    ok: boolean;
    provider: string;
    error?: string;
    skipped?: boolean;
    playbackState?: PlaybackLifecycleState;
    ttsStatus?: "SUCCESS" | "FAILED" | "SKIPPED";
    playbackStatus?: "PLAYED" | "FAILED" | "SKIPPED";
  }> {
    if (!settings.enabled || settings.muted || !text.trim()) {
      return {
        ok: false,
        provider: settings.provider,
        error: "Muted or disabled",
        skipped: true,
        playbackState: "IDLE",
        ttsStatus: "SKIPPED",
        playbackStatus: "SKIPPED",
      };
    }

    const cat = opts?.category;
    if (cat && settings.disabledCategories?.[cat]) {
      return {
        ok: false,
        provider: settings.provider,
        error: "Category disabled",
        skipped: true,
        playbackState: "IDLE",
        ttsStatus: "SKIPPED",
        playbackStatus: "SKIPPED",
      };
    }

    const rank = this.priorityRank(opts?.priority ?? "NORMAL");
    if (settings.frequency === "IMPORTANT_ONLY" && rank > 2) {
      return {
        ok: false,
        provider: settings.provider,
        error: "Filtered by IMPORTANT_ONLY",
        skipped: true,
        playbackState: "IDLE",
        ttsStatus: "SKIPPED",
        playbackStatus: "SKIPPED",
      };
    }

    // Critical interrupts active lower-priority speech immediately; otherwise queue sequentially
    if (this.state.isSpeaking && rank < this.currentPriority) {
      this.stop();
    }

    const myGen = this.stopGeneration;
    const chunks = splitIntoSpeechChunks(text, 320);

    const run = async (): Promise<{
      ok: boolean;
      provider: string;
      error?: string;
      skipped?: boolean;
      playbackState?: PlaybackLifecycleState;
      ttsStatus?: "SUCCESS" | "FAILED" | "SKIPPED";
      playbackStatus?: "PLAYED" | "FAILED" | "SKIPPED";
    }> => {
      this.currentPriority = rank;
      let totalBytes = 0;
      let totalDurationMs = 0;
      let lastProvider: string = settings.provider;
      let startedNotified = false;
      const notifyStartOnce = () => {
        if (!startedNotified) {
          startedNotified = true;
          opts?.onStart?.();
        }
      };

      for (const chunk of chunks) {
        if (this.stopGeneration !== myGen) {
          return {
            ok: false,
            provider: lastProvider,
            error: "Interrupted",
            skipped: true,
            playbackState: "IDLE",
            ttsStatus: "SKIPPED",
            playbackStatus: "SKIPPED",
          };
        }

        let chunkPlayed = false;
        let ttsSucceeded = false;
        let blockReason: string | null = null;

        if (settings.provider !== "BROWSER_WEB_SPEECH") {
          try {
            this.emit({
              playbackState: "SYNTHESIZING",
              lastError: null,
              diagnostics: {
                provider: settings.provider,
                synthesisStatus: "SYNTHESIZING",
                audioGenerated: false,
                byteCount: totalBytes,
                durationMs: totalDurationMs,
                playbackStarted: startedNotified,
                playbackCompleted: false,
                failureReason: null,
                fallbackStatus: "STANDBY",
                lipSyncStatus: "IDLE",
              },
            });

            const res = await fetch(`${getApiBaseUrl()}/api/v1/voice/synthesize`, {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                text: chunk,
                language: settings.language,
                provider: settings.provider,
                voice_name: settings.voiceName || null,
                speed: settings.speed,
                normalize: true,
              }),
            });
            if (!res.ok) {
              throw new Error(`Synthesis HTTP ${res.status}`);
            }
            const data = (await res.json()) as {
              ok?: boolean;
              provider: string;
              spoken_text: string;
              audio_base64?: string | null;
              duration_ms?: number;
              amplitudes?: number[];
              fallback_reason?: string | null;
            };
            lastProvider = data.provider || settings.provider;
            if (data.audio_base64) {
              ttsSucceeded = true;
              const byteCount = Math.floor((data.audio_base64.length * 3) / 4);
              totalBytes += byteCount;
              totalDurationMs += Number(data.duration_ms ?? 0);
              this.emit({
                playbackState: "AUDIO_READY",
                activeProvider: lastProvider,
                diagnostics: {
                  provider: lastProvider,
                  synthesisStatus: "SUCCESS",
                  audioGenerated: true,
                  byteCount: totalBytes,
                  durationMs: totalDurationMs,
                  playbackStarted: startedNotified,
                  playbackCompleted: false,
                  failureReason: data.fallback_reason ?? null,
                  fallbackStatus: data.fallback_reason ? "ACTIVE" : "STANDBY",
                  lipSyncStatus: "IDLE",
                },
              });
              await this.playBase64Wav(
                data.audio_base64,
                data.spoken_text,
                lastProvider,
                settings.volume,
                data.amplitudes ?? [],
                Number(data.duration_ms ?? 0),
                notifyStartOnce
              );
              chunkPlayed = true;
            } else if (settings.fallbackProvider !== "BROWSER_WEB_SPEECH") {
              this.emit({
                playbackState: "ERROR",
                lastError: "Missing audio payload",
                diagnostics: {
                  provider: lastProvider,
                  synthesisStatus: "FAILED",
                  audioGenerated: false,
                  byteCount: totalBytes,
                  durationMs: totalDurationMs,
                  playbackStarted: startedNotified,
                  playbackCompleted: false,
                  failureReason: "Missing audio payload",
                  fallbackStatus: "N/A",
                  lipSyncStatus: "STOPPED",
                },
              });
              return {
                ok: false,
                provider: lastProvider,
                error: "Missing audio payload",
                playbackState: "ERROR",
                ttsStatus: "FAILED",
                playbackStatus: "FAILED",
              };
            }
          } catch (err) {
            const msg = err instanceof Error ? err.message : "Backend TTS failed";
            blockReason = msg;
            this.emit({
              lastError: msg,
              playbackState: msg.includes("AUDIO PLAYBACK BLOCKED") ? "PLAYBACK_BLOCKED" : "FALLBACK_ACTIVE",
              diagnostics: {
                provider: lastProvider,
                synthesisStatus: ttsSucceeded ? "SUCCESS" : "FAILED",
                audioGenerated: ttsSucceeded,
                byteCount: totalBytes,
                durationMs: totalDurationMs,
                playbackStarted: startedNotified,
                playbackCompleted: false,
                failureReason: msg,
                fallbackStatus: settings.fallbackProvider === "BROWSER_WEB_SPEECH" ? "ACTIVE" : "N/A",
                lipSyncStatus: "STOPPED",
              },
            });
          }
        }

        if (!chunkPlayed) {
          if (settings.provider !== "BROWSER_WEB_SPEECH" && settings.fallbackProvider !== "BROWSER_WEB_SPEECH") {
            const st = blockReason?.includes("AUDIO PLAYBACK BLOCKED") ? "PLAYBACK_BLOCKED" : "ERROR";
            this.emit({ playbackState: st });
            return {
              ok: false,
              provider: lastProvider,
              error: blockReason || "Audio playback failed",
              playbackState: st,
              ttsStatus: ttsSucceeded ? "SUCCESS" : "FAILED",
              playbackStatus: "FAILED",
            };
          }
          this.emit({
            playbackState: "FALLBACK_ACTIVE",
            activeProvider: "BROWSER_WEB_SPEECH",
            diagnostics: {
              ...this.state.diagnostics,
              provider: "BROWSER_WEB_SPEECH",
              fallbackStatus: "ACTIVE",
            },
          });
          const wsRes = await this.speakWebSpeech(chunk, settings, notifyStartOnce);
          lastProvider = wsRes.provider;
          if (!wsRes.ok) {
            const finalErr = blockReason || wsRes.error || "Web Speech playback failed";
            const finalState: PlaybackLifecycleState = finalErr.includes("AUDIO PLAYBACK BLOCKED")
              ? "PLAYBACK_BLOCKED"
              : "ERROR";
            this.emit({
              playbackState: finalState,
              lastError: finalErr,
              diagnostics: {
                provider: lastProvider,
                synthesisStatus: ttsSucceeded ? "SUCCESS" : "FAILED",
                audioGenerated: ttsSucceeded,
                byteCount: totalBytes,
                durationMs: totalDurationMs,
                playbackStarted: startedNotified,
                playbackCompleted: false,
                failureReason: finalErr,
                fallbackStatus: "FAILED",
                lipSyncStatus: "STOPPED",
              },
            });
            return {
              ok: false,
              provider: lastProvider,
              error: finalErr,
              playbackState: finalState,
              ttsStatus: ttsSucceeded ? "SUCCESS" : "FAILED",
              playbackStatus: "FAILED",
            };
          }
        }
      }

      if (!startedNotified) {
        const err = "Audio playback did not start";
        this.emit({
          isSpeaking: false,
          playbackState: "ERROR",
          lastError: err,
          diagnostics: {
            provider: lastProvider,
            synthesisStatus: totalBytes > 0 ? "SUCCESS" : "FAILED",
            audioGenerated: totalBytes > 0,
            byteCount: totalBytes,
            durationMs: totalDurationMs,
            playbackStarted: false,
            playbackCompleted: false,
            failureReason: err,
            fallbackStatus: lastProvider === "BROWSER_WEB_SPEECH" ? "FAILED" : "STANDBY",
            lipSyncStatus: "STOPPED",
          },
        });
        return {
          ok: false,
          provider: lastProvider,
          error: err,
          playbackState: "ERROR",
          ttsStatus: totalBytes > 0 ? "SUCCESS" : "FAILED",
          playbackStatus: "FAILED",
        };
      }

      const usedFallback = lastProvider === "BROWSER_WEB_SPEECH" && settings.provider !== "BROWSER_WEB_SPEECH";
      this.emit({
        isSpeaking: false,
        playbackState: "COMPLETED",
        lastError: null,
        diagnostics: {
          provider: lastProvider,
          synthesisStatus: "SUCCESS",
          audioGenerated: totalBytes > 0 || lastProvider === "BROWSER_WEB_SPEECH",
          byteCount: totalBytes,
          durationMs: totalDurationMs,
          playbackStarted: true,
          playbackCompleted: true,
          failureReason: null,
          fallbackStatus: usedFallback ? "SUCCEEDED" : "STANDBY",
          lipSyncStatus: "STOPPED",
        },
      });
      return {
        ok: true,
        provider: lastProvider,
        playbackState: "COMPLETED",
        ttsStatus: "SUCCESS",
        playbackStatus: "PLAYED",
      };
    };

    const next = this.speakChain.then(run, run);
    this.speakChain = next.then(
      () => undefined,
      () => undefined
    );
    return next;
  }

  private async playBase64Wav(
    b64: string,
    caption: string,
    provider: string,
    volume: number,
    amplitudes: number[],
    durationHintMs: number,
    onStart?: () => void
  ): Promise<void> {
    if (typeof window === "undefined") return;
    if (volume <= 0) {
      throw new Error("Audio volume is 0");
    }
    const bin = atob(b64);
    if (bin.length < 44) {
      throw new Error("Invalid WAV payload (< 44 bytes)");
    }
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);

    const AudioCtx =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    if (!this.audioCtx && AudioCtx) this.audioCtx = new AudioCtx();
    if (this.audioCtx && this.audioCtx.state === "suspended") {
      await Promise.race([
        this.audioCtx.resume().catch(() => undefined),
        new Promise<void>((resolve) => setTimeout(resolve, 450)),
      ]);
    }

    // Primary path: Web Audio API decodeAudioData -> AudioBufferSourceNode (avoids blob URL / MediaElement routing issues)
    if (this.audioCtx && this.audioCtx.state === "running") {
      if (!this.state.unlocked) this.emit({ unlocked: true });
      try {
        const audioBuf = await this.audioCtx.decodeAudioData(bytes.buffer.slice(0));
        const src = this.audioCtx.createBufferSource();
        src.buffer = audioBuf;
        const analyser = this.audioCtx.createAnalyser();
        analyser.fftSize = 128;
        const gain = this.audioCtx.createGain();
        gain.gain.value = Math.max(0, Math.min(1, volume));
        src.connect(analyser);
        analyser.connect(gain);
        gain.connect(this.audioCtx.destination);
        this.currentSource = src;

        const dataArray = new Uint8Array(analyser.frequencyBinCount);
        const freqArray = new Uint8Array(analyser.frequencyBinCount);
        const visemes = textToVisemeTimeline(caption);
        const startedAt = performance.now();
        const totalMs = Math.max(300, audioBuf.duration * 1000 || durationHintMs || 1500);

        const tick = () => {
          if (!this.state.isSpeaking) return;
          analyser.getByteTimeDomainData(dataArray);
          analyser.getByteFrequencyData(freqArray);
          let sum = 0;
          for (let i = 0; i < dataArray.length; i++) {
            const v = (dataArray[i] - 128) / 128;
            sum += v * v;
          }
          let lvl = Math.min(1, Math.sqrt(sum / Math.max(1, dataArray.length)) * 5.0);
          if (lvl < 0.04 && this.audioCtx?.state === "running" && gain.gain.value > 0 && amplitudes.length > 0) {
            const idx = Math.floor(((performance.now() - startedAt) / 1000) * 30);
            if (idx >= 0 && idx < amplitudes.length) lvl = amplitudes[idx];
          }
          const elapsedMs = performance.now() - startedAt;
          const vIdx = Math.min(visemes.length - 1, Math.floor((elapsedMs / totalMs) * visemes.length));
          const viseme: VisemeCode = lvl < 0.05 ? "SIL" : visemes[vIdx] ?? "AA";
          let lowE = 0;
          let highE = 0;
          for (let i = 1; i < 10 && i < freqArray.length; i++) lowE += freqArray[i];
          for (let i = 10; i < 28 && i < freqArray.length; i++) highE += freqArray[i];
          const roundBias = viseme === "OH" || viseme === "OU" ? 0.85 : lowE > highE * 1.3 ? 0.45 : 0.15;
          const wideBias = viseme === "EE" || viseme === "IH" ? 0.85 : highE > lowE ? 0.55 : 0.25;
          const jawOpen = viseme === "PP" || viseme === "SIL" ? lvl * 0.15 : lvl;
          this.emit({
            level: lvl,
            viseme,
            jawOpen,
            lipWide: wideBias * lvl,
            lipRound: roundBias * lvl,
          });
          this.rafId = requestAnimationFrame(tick);
        };

        return await new Promise<void>((resolve) => {
          let settled = false;
          const finish = () => {
            if (settled) return;
            settled = true;
            clearTimeout(watchdog);
            cancelAnimationFrame(this.rafId);
            if (this.currentSource === src) this.currentSource = null;
            this.currentPriority = 4;
            this.emit({
              isSpeaking: false,
              level: 0,
              viseme: "SIL",
              jawOpen: 0,
              lipWide: 0,
              lipRound: 0,
              caption: "",
            });
            resolve();
          };
          const watchdog = setTimeout(finish, totalMs + 4000);
          src.onended = finish;
          this.emit({
            isSpeaking: true,
            playbackState: "PLAYING",
            caption,
            activeProvider: provider,
            lastError: null,
            diagnostics: {
              ...this.state.diagnostics,
              playbackStarted: true,
              lipSyncStatus: "SYNCED_TO_AUDIO",
            },
          });
          onStart?.();
          this.rafId = requestAnimationFrame(tick);
          src.start(0);
          if (this.audioCtx?.state !== "running") {
            finish();
          }
        });
      } catch {
        // Fall through to HTMLAudioElement direct playback
      }
    }

    // Secondary path: Direct HTMLAudioElement playback (without MediaElementAudioSourceNode)
    const blob = new Blob([bytes], { type: "audio/wav" });
    const blobUrl = URL.createObjectURL(blob);
    const audio = new Audio(blobUrl);
    audio.preload = "auto";
    audio.muted = false;
    audio.volume = Math.max(0, Math.min(1, volume));
    this.currentAudio = audio;
    const visemes = textToVisemeTimeline(caption);
    const startedAt = performance.now();
    const totalMs = Math.max(300, durationHintMs || (amplitudes.length / 30) * 1000 || 1500);

    const tick = () => {
      if (!this.state.isSpeaking) return;
      let lvl = 0;
      if (amplitudes.length > 0) {
        const idx = Math.floor(((performance.now() - startedAt) / 1000) * 30);
        if (idx >= 0 && idx < amplitudes.length) lvl = amplitudes[idx];
      } else {
        lvl = 0.25 + 0.35 * Math.abs(Math.sin((performance.now() - startedAt) / 110));
      }
      const elapsedMs = performance.now() - startedAt;
      const vIdx = Math.min(visemes.length - 1, Math.floor((elapsedMs / totalMs) * visemes.length));
      const viseme: VisemeCode = lvl < 0.05 ? "SIL" : visemes[vIdx] ?? "AA";
      this.emit({
        level: lvl,
        viseme,
        jawOpen: viseme === "PP" || viseme === "SIL" ? lvl * 0.15 : lvl,
        lipWide: viseme === "EE" || viseme === "IH" ? lvl * 0.8 : lvl * 0.25,
        lipRound: viseme === "OH" || viseme === "OU" ? lvl * 0.8 : lvl * 0.15,
      });
      this.rafId = requestAnimationFrame(tick);
    };

    return new Promise<void>((resolve, reject) => {
      let settled = false;
      const cleanup = () => {
        clearTimeout(watchdog);
        cancelAnimationFrame(this.rafId);
        if (this.currentAudio === audio) this.currentAudio = null;
        URL.revokeObjectURL(blobUrl);
        this.currentPriority = 4;
        this.emit({
          isSpeaking: false,
          level: 0,
          viseme: "SIL",
          jawOpen: 0,
          lipWide: 0,
          lipRound: 0,
          caption: "",
        });
      };
      const watchdog = setTimeout(() => {
        if (settled) return;
        settled = true;
        cleanup();
        resolve();
      }, totalMs + 5000);

      audio.onplaying = () => {
        if (audio.paused || audio.muted || audio.volume <= 0) {
          return;
        }
        this.emit({
          isSpeaking: true,
          playbackState: "PLAYING",
          caption,
          activeProvider: provider,
          lastError: null,
          diagnostics: {
            ...this.state.diagnostics,
            playbackStarted: true,
            lipSyncStatus: "SYNCED_TO_AUDIO",
          },
        });
        onStart?.();
        this.rafId = requestAnimationFrame(tick);
      };

      audio.onended = () => {
        if (settled) return;
        settled = true;
        cleanup();
        resolve();
      };

      audio.onerror = () => {
        if (settled) return;
        settled = true;
        cleanup();
        reject(new Error("Browser HTMLAudioElement playback failed"));
      };

      audio.play().catch((err) => {
        if (settled) return;
        settled = true;
        cleanup();
        const msg =
          err instanceof Error && err.name === "NotAllowedError"
            ? "AUDIO PLAYBACK BLOCKED — CLICK ENABLE FEMALE AI VOICE"
            : err instanceof Error
              ? err.message
              : "Audio playback rejected";
        this.emit({ unlocked: false, playbackState: "PLAYBACK_BLOCKED", lastError: msg });
        reject(new Error(msg));
      });
    });
  }

  private async speakWebSpeech(
    text: string,
    settings: VoiceSettings,
    onStart?: () => void
  ): Promise<{ ok: boolean; provider: string; error?: string }> {
    if (typeof window === "undefined" || !("speechSynthesis" in window)) {
      return { ok: false, provider: "BROWSER_WEB_SPEECH", error: "SpeechSynthesis unsupported" };
    }
    if (settings.volume <= 0) {
      return { ok: false, provider: "BROWSER_WEB_SPEECH", error: "Volume is 0" };
    }
    if (window.speechSynthesis.getVoices().length === 0) {
      await new Promise<void>((resolve) => {
        const timer = setTimeout(resolve, 350);
        const onVoices = () => {
          clearTimeout(timer);
          window.speechSynthesis.removeEventListener?.("voiceschanged", onVoices);
          resolve();
        };
        window.speechSynthesis.addEventListener?.("voiceschanged", onVoices, { once: true });
      });
    }
    return new Promise((resolve) => {
      const utter = new SpeechSynthesisUtterance(text);
      utter.rate = settings.speed;
      utter.pitch = settings.pitch;
      utter.volume = settings.volume;
      const voices = window.speechSynthesis.getVoices();
      const targetLang = settings.language === "HINDI" ? "hi-IN" : "en-IN";
      const match =
        voices.find((v) => v.name === settings.voiceName) ||
        voices.find((v) => v.lang.toLowerCase().startsWith(targetLang.toLowerCase())) ||
        voices.find((v) => v.lang.toLowerCase().startsWith("en"));
      if (match) utter.voice = match;

      const visemes = textToVisemeTimeline(text);
      let vCursor = 0;
      let started = false;
      let settled = false;
      let pulseTimer: ReturnType<typeof setInterval> | null = null;
      const finish = (res: { ok: boolean; provider: string; error?: string }) => {
        if (settled) return;
        settled = true;
        clearTimeout(watchdog);
        clearTimeout(startWatchdog);
        if (pulseTimer) clearInterval(pulseTimer);
        this.currentPriority = 4;
        this.emit({
          isSpeaking: false,
          level: 0,
          viseme: "SIL",
          jawOpen: 0,
          lipWide: 0,
          lipRound: 0,
          caption: "",
          lastError: res.ok ? null : res.error ?? "Speech error",
        });
        resolve(res);
      };
      const startWatchdog = setTimeout(() => {
        if (!started) {
          finish({ ok: false, provider: "BROWSER_WEB_SPEECH", error: "SpeechSynthesis did not start" });
        }
      }, 2500);
      const watchdog = setTimeout(() => {
        finish({ ok: false, provider: "BROWSER_WEB_SPEECH", error: "SpeechSynthesis timeout" });
      }, Math.max(7000, text.length * 140));

      utter.onstart = () => {
        started = true;
        clearTimeout(startWatchdog);
        onStart?.();
        this.emit({
          isSpeaking: true,
          playbackState: "PLAYING",
          caption: text,
          activeProvider: "BROWSER_WEB_SPEECH",
          lastError: null,
          diagnostics: {
            ...this.state.diagnostics,
            provider: "BROWSER_WEB_SPEECH",
            playbackStarted: true,
            fallbackStatus: "ACTIVE",
            lipSyncStatus: "SYNCED_TO_AUDIO",
          },
        });
        pulseTimer = setInterval(() => {
          const lvl = 0.28 + Math.random() * 0.62;
          const v = visemes[vCursor % visemes.length] ?? "AA";
          vCursor++;
          this.emit({
            level: lvl,
            viseme: v,
            jawOpen: v === "PP" ? lvl * 0.15 : lvl,
            lipWide: v === "EE" || v === "IH" ? lvl * 0.8 : lvl * 0.25,
            lipRound: v === "OH" || v === "OU" ? lvl * 0.8 : lvl * 0.15,
          });
        }, 85);
      };
      utter.onend = () => finish({ ok: true, provider: "BROWSER_WEB_SPEECH" });
      utter.onerror = (ev) => {
        const errCode = String(ev.error || "Speech error");
        const msg =
          errCode === "not-allowed"
            ? "AUDIO PLAYBACK BLOCKED — CLICK ENABLE FEMALE AI VOICE"
            : errCode;
        finish({ ok: false, provider: "BROWSER_WEB_SPEECH", error: msg });
      };
      if (window.speechSynthesis.paused) {
        window.speechSynthesis.resume();
      }
      window.speechSynthesis.speak(utter);
    });
  }

  /** Visual-only lip sync test for 2.2 seconds without needing audio output. */
  testLipSync(): void {
    this.stop();
    this.emit({ isSpeaking: true, caption: "Testing robot lip synchronization...", activeProvider: "LIP_SYNC_TEST" });
    const start = performance.now();
    const step = () => {
      const elapsed = (performance.now() - start) / 1000;
      if (elapsed >= 2.2) {
        this.emit({ isSpeaking: false, level: 0, caption: "" });
        return;
      }
      const lvl = Math.abs(Math.sin(elapsed * 14)) * 0.85;
      this.emit({ level: lvl });
      this.rafId = requestAnimationFrame(step);
    };
    this.rafId = requestAnimationFrame(step);
  }
}

export const voiceEngine = new RobotVoiceEngine();
