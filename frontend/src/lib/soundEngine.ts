/**
 * Original Web Audio API Trading Sound Synthesizer.
 * Zero external audio files; respects browser autoplay rules, event-ID deduplication,
 * cooldowns, and never blocks or affects trading execution.
 */

export type SoundCategory =
  | "Trading"
  | "Signals"
  | "Execution"
  | "Risk and Safety"
  | "System"
  | "Connection";

export type SoundEventType =
  | "BUY_SIGNAL"
  | "SELL_SIGNAL"
  | "TRADE_EXECUTED"
  | "POSITION_OPENED"
  | "POSITION_CLOSED"
  | "TAKE_PROFIT"
  | "STOP_LOSS"
  | "PARTIAL_PROFIT"
  | "ORDER_REJECTED"
  | "MT5_DISCONNECTED"
  | "MT5_RECONNECTED"
  | "DATA_UNAVAILABLE"
  | "RISK_LIMIT"
  | "AUTO_STARTED"
  | "AUTO_PAUSED"
  | "AUTO_STOPPED"
  | "EMERGENCY_STOP"
  | "DAILY_PROFIT_TARGET"
  | "DAILY_LOSS_LIMIT";

export type SoundMode = "ALL" | "TRADING_ONLY" | "CRITICAL_ONLY";

export interface SoundEventMeta {
  type: SoundEventType;
  label: string;
  category: SoundCategory;
  critical: boolean;
}

export const SOUND_EVENTS: SoundEventMeta[] = [
  { type: "BUY_SIGNAL", label: "BUY Signal Detected", category: "Signals", critical: false },
  { type: "SELL_SIGNAL", label: "SELL Signal Detected", category: "Signals", critical: false },
  { type: "TRADE_EXECUTED", label: "Trade Executed", category: "Execution", critical: true },
  { type: "POSITION_OPENED", label: "Position Opened", category: "Trading", critical: false },
  { type: "POSITION_CLOSED", label: "Position Closed", category: "Trading", critical: false },
  { type: "TAKE_PROFIT", label: "Take Profit Reached", category: "Trading", critical: true },
  { type: "STOP_LOSS", label: "Stop Loss Reached", category: "Trading", critical: true },
  { type: "PARTIAL_PROFIT", label: "Partial Profit Taken", category: "Trading", critical: false },
  { type: "ORDER_REJECTED", label: "Order Rejected", category: "Execution", critical: true },
  { type: "MT5_DISCONNECTED", label: "MT5 Disconnected", category: "Connection", critical: true },
  { type: "MT5_RECONNECTED", label: "MT5 Reconnected", category: "Connection", critical: false },
  { type: "DATA_UNAVAILABLE", label: "Market Data Unavailable", category: "System", critical: true },
  { type: "RISK_LIMIT", label: "Risk Limit Reached", category: "Risk and Safety", critical: true },
  { type: "AUTO_STARTED", label: "Auto Trading Started", category: "System", critical: false },
  { type: "AUTO_PAUSED", label: "Auto Trading Paused", category: "System", critical: false },
  { type: "AUTO_STOPPED", label: "Auto Trading Stopped", category: "System", critical: false },
  { type: "EMERGENCY_STOP", label: "Emergency Stop Activated", category: "Risk and Safety", critical: true },
  { type: "DAILY_PROFIT_TARGET", label: "Daily Profit Target Reached", category: "Trading", critical: true },
  { type: "DAILY_LOSS_LIMIT", label: "Daily Loss Limit Reached", category: "Risk and Safety", critical: true },
];

export interface SoundSettings {
  masterEnabled: boolean;
  muted: boolean;
  volume: number; // 0..1
  mode: SoundMode;
  disabledEvents: Record<string, boolean>;
}

export const DEFAULT_SOUND_SETTINGS: SoundSettings = {
  masterEnabled: true,
  muted: false,
  volume: 0.45,
  mode: "ALL",
  disabledEvents: {},
};

const TONE_RECIPES: Record<SoundEventType, Array<{ freq: number; dur: number; type?: OscillatorType; delay?: number }>> = {
  BUY_SIGNAL: [{ freq: 523.25, dur: 0.08, type: "sine" }, { freq: 659.25, dur: 0.11, type: "sine", delay: 0.07 }],
  SELL_SIGNAL: [{ freq: 523.25, dur: 0.08, type: "sine" }, { freq: 392.0, dur: 0.11, type: "sine", delay: 0.07 }],
  TRADE_EXECUTED: [{ freq: 587.33, dur: 0.07, type: "triangle" }, { freq: 880.0, dur: 0.12, type: "triangle", delay: 0.06 }],
  POSITION_OPENED: [{ freq: 440, dur: 0.09, type: "sine" }, { freq: 554.37, dur: 0.1, type: "sine", delay: 0.06 }],
  POSITION_CLOSED: [{ freq: 554.37, dur: 0.08, type: "sine" }, { freq: 440, dur: 0.1, type: "sine", delay: 0.06 }],
  TAKE_PROFIT: [{ freq: 523.25, dur: 0.07 }, { freq: 659.25, dur: 0.07, delay: 0.06 }, { freq: 783.99, dur: 0.14, delay: 0.12 }],
  STOP_LOSS: [{ freq: 330, dur: 0.1, type: "sawtooth" }, { freq: 246.94, dur: 0.16, type: "sawtooth", delay: 0.09 }],
  PARTIAL_PROFIT: [{ freq: 659.25, dur: 0.08 }, { freq: 783.99, dur: 0.1, delay: 0.07 }],
  ORDER_REJECTED: [{ freq: 220, dur: 0.11, type: "square" }, { freq: 196, dur: 0.14, type: "square", delay: 0.1 }],
  MT5_DISCONNECTED: [{ freq: 293.66, dur: 0.12, type: "triangle" }, { freq: 220, dur: 0.18, type: "triangle", delay: 0.11 }],
  MT5_RECONNECTED: [{ freq: 440, dur: 0.08 }, { freq: 587.33, dur: 0.12, delay: 0.07 }],
  DATA_UNAVAILABLE: [{ freq: 261.63, dur: 0.12, type: "triangle" }],
  RISK_LIMIT: [{ freq: 349.23, dur: 0.1, type: "sawtooth" }, { freq: 349.23, dur: 0.12, type: "sawtooth", delay: 0.12 }],
  AUTO_STARTED: [{ freq: 440, dur: 0.07 }, { freq: 554.37, dur: 0.07, delay: 0.06 }, { freq: 659.25, dur: 0.1, delay: 0.12 }],
  AUTO_PAUSED: [{ freq: 440, dur: 0.09 }, { freq: 440, dur: 0.09, delay: 0.11 }],
  AUTO_STOPPED: [{ freq: 493.88, dur: 0.08 }, { freq: 329.63, dur: 0.13, delay: 0.08 }],
  EMERGENCY_STOP: [
    { freq: 440, dur: 0.1, type: "sawtooth" },
    { freq: 293.66, dur: 0.1, type: "sawtooth", delay: 0.11 },
    { freq: 220, dur: 0.2, type: "sawtooth", delay: 0.22 },
  ],
  DAILY_PROFIT_TARGET: [{ freq: 587.33, dur: 0.08 }, { freq: 783.99, dur: 0.08, delay: 0.07 }, { freq: 1046.5, dur: 0.16, delay: 0.14 }],
  DAILY_LOSS_LIMIT: [{ freq: 261.63, dur: 0.12, type: "sawtooth" }, { freq: 196, dur: 0.2, type: "sawtooth", delay: 0.12 }],
};

class TradingSoundEngine {
  private ctx: AudioContext | null = null;
  private playedEventIds = new Set<string>();
  private lastPlayedAt: Record<string, number> = {};
  public permissionStatus: "uninitialized" | "ready" | "blocked" = "uninitialized";

  async initAudio(): Promise<"ready" | "blocked"> {
    if (typeof window === "undefined") return "blocked";
    try {
      const AudioCtx =
        window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      if (!AudioCtx) {
        this.permissionStatus = "blocked";
        return "blocked";
      }
      if (!this.ctx) {
        this.ctx = new AudioCtx();
      }
      if (this.ctx.state === "suspended") {
        await this.ctx.resume();
      }
      this.permissionStatus = this.ctx.state === "running" ? "ready" : "blocked";
      return this.permissionStatus;
    } catch {
      this.permissionStatus = "blocked";
      return "blocked";
    }
  }

  play(
    type: SoundEventType,
    settings: SoundSettings,
    options?: { eventId?: string; preview?: boolean }
  ): boolean {
    if (typeof window === "undefined") return false;
    if (!options?.preview) {
      if (!settings.masterEnabled || settings.muted || settings.volume <= 0) return false;
      if (settings.disabledEvents[type]) return false;
      const meta = SOUND_EVENTS.find((e) => e.type === type);
      if (settings.mode === "CRITICAL_ONLY" && !meta?.critical) return false;
      if (
        settings.mode === "TRADING_ONLY" &&
        meta &&
        !["Trading", "Signals", "Execution"].includes(meta.category)
      ) {
        return false;
      }
      if (options?.eventId) {
        if (this.playedEventIds.has(options.eventId)) return false;
        this.playedEventIds.add(options.eventId);
        if (this.playedEventIds.size > 500) {
          const first = this.playedEventIds.values().next().value;
          if (first) this.playedEventIds.delete(first);
        }
      }
      const nowMs = Date.now();
      if (nowMs - (this.lastPlayedAt[type] ?? 0) < 1500) return false;
      this.lastPlayedAt[type] = nowMs;
    }

    try {
      if (!this.ctx) {
        const AudioCtx =
          window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
        if (!AudioCtx) return false;
        this.ctx = new AudioCtx();
      }
      if (this.ctx.state === "suspended") {
        void this.ctx.resume().catch(() => {});
      }
      if (this.ctx.state !== "running") {
        this.permissionStatus = "blocked";
        return false;
      }
      this.permissionStatus = "ready";
      const recipe = TONE_RECIPES[type] ?? TONE_RECIPES.BUY_SIGNAL;
      const start = this.ctx.currentTime;
      const vol = Math.min(0.4, Math.max(0.02, settings.volume * 0.25));

      for (const note of recipe) {
        const osc = this.ctx.createOscillator();
        const gain = this.ctx.createGain();
        osc.type = note.type ?? "sine";
        osc.frequency.setValueAtTime(note.freq, start + (note.delay ?? 0));
        gain.gain.setValueAtTime(0.0001, start + (note.delay ?? 0));
        gain.gain.exponentialRampToValueAtTime(vol, start + (note.delay ?? 0) + 0.015);
        gain.gain.exponentialRampToValueAtTime(0.0001, start + (note.delay ?? 0) + note.dur);
        osc.connect(gain);
        gain.connect(this.ctx.destination);
        osc.start(start + (note.delay ?? 0));
        osc.stop(start + (note.delay ?? 0) + note.dur + 0.02);
      }
      return true;
    } catch {
      return false;
    }
  }
}

export const soundEngine = new TradingSoundEngine();
