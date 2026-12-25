"use client";

import { useEffect, useState } from "react";
import { getApiBaseUrl } from "@/lib/api";
import type { SystemStatusResponse } from "@/lib/types";

export type RobotExpressionState =
  | "IDLE"
  | "INITIALIZING"
  | "CONNECTING"
  | "SCANNING"
  | "ANALYZING"
  | "WAITING_FOR_OPPORTUNITY"
  | "QUALIFIED_OPPORTUNITY"
  | "EXECUTING"
  | "POSITION_MONITORING"
  | "PROFIT"
  | "LOSS"
  | "RISK_WARNING"
  | "SAFETY_HALT"
  | "DISCONNECTED"
  | "STOPPED"
  | "UNKNOWN";

export type ExecutionStage =
  | "RISK VALIDATION"
  | "MT5 ORDER CHECK"
  | "ORDER SUBMITTED"
  | "BROKER CONFIRMATION"
  | "FILL RECONCILIATION";

export interface RobotVisualConfig {
  state: RobotExpressionState;
  label: string;
  primaryColor: string;
  secondaryColor: string;
  eyeColor: string;
  ringSpeed: number;
  eyeIntensity: number;
  alertLevel: "normal" | "active" | "success" | "warning" | "critical" | "dim";
}

export interface RobotHUDTelemetry {
  currentMarket: string;
  scanningSymbol: string;
  marketRegime: string;
  aiProcessingState: string;
  scannerProgress: string;
  eligibleOpportunities: number;
  currentStrategy: string;
  calibrationStatus: string;
  calibratedProbabilityPct: number | null;
  expectedNetValueR: number | null;
  mt5Connection: string;
  disconnectedService?: string;
  safetyReason?: string;
  executionStage?: ExecutionStage;
  lastPnl?: number | null;
  lastStrategy?: string;
  candidateDirection?: string;
}

export interface RobotDerivedOutput {
  config: RobotVisualConfig;
  hud: RobotHUDTelemetry;
}

export interface RobotTelemetryInput {
  systemStatus: SystemStatusResponse | null;
  backendError: string | null;
  fundManager?: {
    state?: string;
    open_positions_count?: number;
    today_pnl?: number;
    realized_pnl?: number;
    active_strategies_count?: number;
    best_opportunity?: {
      symbol?: string;
      direction?: string;
      selected_strategy?: string;
      market_regime?: string;
      hunter_status?: string;
      quant_intelligence?: {
        calibration_status?: string;
        calibrated_probability?: number | null;
        expected_net_value_r?: number | null;
      };
    } | null;
    diagnostics?: {
      worker_active?: boolean;
      safety_halt_reason?: string | null;
      critical_risk_warnings?: string[];
      symbols_scanned?: number;
      symbols_discovered?: number;
      eligible_opportunities_count?: number;
      daily_ledger?: {
        lock_reason?: string | null;
      };
    };
  } | null;
  hunter?: {
    hunter_state?: string;
    config?: {
      hunter_enabled?: boolean;
      min_calibrated_win_probability?: number;
    };
    best_qualified?: {
      symbol?: string;
      direction?: string;
      selected_strategy?: string;
      market_regime?: string;
      hunter_status?: string;
      quant_intelligence?: {
        calibration_status?: string;
        calibrated_probability?: number | null;
        expected_net_value_r?: number | null;
      };
    } | null;
    last_scan_stats?: {
      total_scanned?: number;
      eligible?: number;
    };
  } | null;
  executingStage?: ExecutionStage | null;
  recentClosedPnl?: { net_pnl: number; strategy?: string; symbol?: string } | null;
}

const STATE_CONFIGS: Record<RobotExpressionState, RobotVisualConfig> = {
  IDLE: {
    state: "IDLE",
    label: "AI SYSTEM IDLE",
    primaryColor: "#22d3ee",
    secondaryColor: "#60a5fa",
    eyeColor: "#22d3ee",
    ringSpeed: 0.4,
    eyeIntensity: 0.85,
    alertLevel: "normal",
  },
  INITIALIZING: {
    state: "INITIALIZING",
    label: "INITIALIZING AI CORE",
    primaryColor: "#38bdf8",
    secondaryColor: "#a78bfa",
    eyeColor: "#38bdf8",
    ringSpeed: 0.9,
    eyeIntensity: 0.65,
    alertLevel: "active",
  },
  CONNECTING: {
    state: "CONNECTING",
    label: "CONNECTING TO MARKET DATA",
    primaryColor: "#60a5fa",
    secondaryColor: "#22d3ee",
    eyeColor: "#60a5fa",
    ringSpeed: 1.1,
    eyeIntensity: 0.9,
    alertLevel: "active",
  },
  SCANNING: {
    state: "SCANNING",
    label: "SCANNING GLOBAL MARKETS",
    primaryColor: "#22d3ee",
    secondaryColor: "#a78bfa",
    eyeColor: "#22d3ee",
    ringSpeed: 1.6,
    eyeIntensity: 1.15,
    alertLevel: "active",
  },
  ANALYZING: {
    state: "ANALYZING",
    label: "ANALYZING MARKET CONDITIONS",
    primaryColor: "#a78bfa",
    secondaryColor: "#22d3ee",
    eyeColor: "#c084fc",
    ringSpeed: 1.3,
    eyeIntensity: 1.2,
    alertLevel: "active",
  },
  WAITING_FOR_OPPORTUNITY: {
    state: "WAITING_FOR_OPPORTUNITY",
    label: "SEARCHING FOR HIGH-CONFIDENCE SETUPS",
    primaryColor: "#38bdf8",
    secondaryColor: "#818cf8",
    eyeColor: "#38bdf8",
    ringSpeed: 0.85,
    eyeIntensity: 0.95,
    alertLevel: "normal",
  },
  QUALIFIED_OPPORTUNITY: {
    state: "QUALIFIED_OPPORTUNITY",
    label: "VALIDATED OPPORTUNITY FOUND",
    primaryColor: "#22c55e",
    secondaryColor: "#4ade80",
    eyeColor: "#4ade80",
    ringSpeed: 1.4,
    eyeIntensity: 1.35,
    alertLevel: "success",
  },
  EXECUTING: {
    state: "EXECUTING",
    label: "EXECUTING DEMO ORDER",
    primaryColor: "#22c55e",
    secondaryColor: "#22d3ee",
    eyeColor: "#22d3ee",
    ringSpeed: 2.0,
    eyeIntensity: 1.4,
    alertLevel: "active",
  },
  POSITION_MONITORING: {
    state: "POSITION_MONITORING",
    label: "MONITORING OPEN POSITIONS",
    primaryColor: "#60a5fa",
    secondaryColor: "#22d3ee",
    eyeColor: "#22d3ee",
    ringSpeed: 0.75,
    eyeIntensity: 1.0,
    alertLevel: "normal",
  },
  PROFIT: {
    state: "PROFIT",
    label: "PROFITABLE TRADE CLOSED",
    primaryColor: "#22c55e",
    secondaryColor: "#4ade80",
    eyeColor: "#22c55e",
    ringSpeed: 0.9,
    eyeIntensity: 1.25,
    alertLevel: "success",
  },
  LOSS: {
    state: "LOSS",
    label: "LOSS ALERT — RE-ANALYZING",
    primaryColor: "#ef4444",
    secondaryColor: "#f59e0b",
    eyeColor: "#ef4444",
    ringSpeed: 1.1,
    eyeIntensity: 1.15,
    alertLevel: "critical",
  },
  RISK_WARNING: {
    state: "RISK_WARNING",
    label: "RISK WARNING ACTIVE",
    primaryColor: "#f59e0b",
    secondaryColor: "#fbbf24",
    eyeColor: "#fbbf24",
    ringSpeed: 1.2,
    eyeIntensity: 1.2,
    alertLevel: "warning",
  },
  SAFETY_HALT: {
    state: "SAFETY_HALT",
    label: "SAFETY HALT ACTIVE",
    primaryColor: "#ef4444",
    secondaryColor: "#dc2626",
    eyeColor: "#ef4444",
    ringSpeed: 0.5,
    eyeIntensity: 1.3,
    alertLevel: "critical",
  },
  DISCONNECTED: {
    state: "DISCONNECTED",
    label: "SERVICE DISCONNECTED",
    primaryColor: "#ef4444",
    secondaryColor: "#64748b",
    eyeColor: "#ef4444",
    ringSpeed: 0.15,
    eyeIntensity: 0.35,
    alertLevel: "dim",
  },
  STOPPED: {
    state: "STOPPED",
    label: "TRADING STOPPED",
    primaryColor: "#64748b",
    secondaryColor: "#22d3ee",
    eyeColor: "#38bdf8",
    ringSpeed: 0.25,
    eyeIntensity: 0.6,
    alertLevel: "dim",
  },
  UNKNOWN: {
    state: "UNKNOWN",
    label: "TELEMETRY UNKNOWN",
    primaryColor: "#94a3b8",
    secondaryColor: "#64748b",
    eyeColor: "#94a3b8",
    ringSpeed: 0.2,
    eyeIntensity: 0.4,
    alertLevel: "dim",
  },
};

export function deriveRobotState(input: RobotTelemetryInput): RobotDerivedOutput {
  const { systemStatus, backendError, fundManager, hunter, executingStage, recentClosedPnl } = input;

  const mt5Status = systemStatus?.services?.mt5?.status;
  const mt5Connected = mt5Status === "connected";
  const fmState = String(fundManager?.state ?? "").toUpperCase();
  const safetyReason = fundManager?.diagnostics?.safety_halt_reason ?? undefined;
  const riskWarnings = fundManager?.diagnostics?.critical_risk_warnings ?? [];
  const lockReason = fundManager?.diagnostics?.daily_ledger?.lock_reason ?? undefined;

  const best = hunter?.best_qualified ?? fundManager?.best_opportunity ?? null;
  const qi = best?.quant_intelligence;
  const minProb = hunter?.config?.min_calibrated_win_probability ?? 0.8;
  const isQualified =
    best?.hunter_status === "HUNTER_QUALIFIED" &&
    qi?.calibration_status === "CALIBRATED" &&
    typeof qi?.calibrated_probability === "number" &&
    qi.calibrated_probability >= minProb &&
    typeof qi?.expected_net_value_r === "number" &&
    qi.expected_net_value_r > 0;

  let state: RobotExpressionState = "IDLE";
  let disconnectedService: string | undefined;

  if (backendError) {
    state = "DISCONNECTED";
    disconnectedService = "FastAPI Backend";
  } else if (!systemStatus) {
    state = "INITIALIZING";
  } else if (!mt5Connected) {
    state = mt5Status === "connecting" ? "CONNECTING" : "DISCONNECTED";
    if (state === "DISCONNECTED") disconnectedService = "MetaTrader 5 IPC";
  } else if (safetyReason || fmState === "SAFETY_HALT") {
    state = "SAFETY_HALT";
  } else if (executingStage) {
    state = "EXECUTING";
  } else if (riskWarnings.length > 0 || Boolean(lockReason)) {
    state = "RISK_WARNING";
  } else if (recentClosedPnl) {
    state = recentClosedPnl.net_pnl >= 0 ? "PROFIT" : "LOSS";
  } else if (isQualified) {
    state = "QUALIFIED_OPPORTUNITY";
  } else if (fmState === "SCANNING" || hunter?.hunter_state === "SCANNING") {
    state = "SCANNING";
  } else if (fmState === "ANALYZING" || hunter?.hunter_state === "ANALYZING") {
    state = "ANALYZING";
  } else if (
    fmState === "WAITING_FOR_ELIGIBILITY" ||
    hunter?.hunter_state === "HUNTING_FOR_80_PERCENT_SETUP"
  ) {
    state = "WAITING_FOR_OPPORTUNITY";
  } else if ((fundManager?.open_positions_count ?? 0) > 0) {
    state = "POSITION_MONITORING";
  } else if (fmState === "STOPPED" && !fundManager?.diagnostics?.worker_active) {
    state = "STOPPED";
  } else if (!fundManager && !hunter) {
    state = "UNKNOWN";
  } else {
    state = "IDLE";
  }

  const scanned = fundManager?.diagnostics?.symbols_scanned ?? hunter?.last_scan_stats?.total_scanned ?? 0;
  const discovered = fundManager?.diagnostics?.symbols_discovered ?? 0;
  const eligible =
    fundManager?.diagnostics?.eligible_opportunities_count ?? hunter?.last_scan_stats?.eligible ?? 0;

  const hud: RobotHUDTelemetry = {
    currentMarket: best?.symbol ?? "MULTI-MARKET",
    scanningSymbol: best?.symbol ?? (scanned > 0 ? `${scanned} Symbols` : "--"),
    marketRegime: best?.market_regime ?? "STANDBY",
    aiProcessingState: STATE_CONFIGS[state].label,
    scannerProgress: discovered > 0 ? `${scanned} / ${discovered}` : `${scanned} scanned`,
    eligibleOpportunities: eligible,
    currentStrategy: best?.selected_strategy ?? "--",
    calibrationStatus: qi?.calibration_status ?? "INSUFFICIENT_DATA",
    calibratedProbabilityPct:
      typeof qi?.calibrated_probability === "number"
        ? Number((qi.calibrated_probability * 100).toFixed(2))
        : null,
    expectedNetValueR:
      typeof qi?.expected_net_value_r === "number"
        ? Number(qi.expected_net_value_r.toFixed(4))
        : null,
    mt5Connection: mt5Connected
      ? `CONNECTED (${systemStatus?.services?.mt5?.account?.server ?? "MT5"})`
      : "DISCONNECTED",
    disconnectedService,
    safetyReason: safetyReason ?? lockReason ?? (riskWarnings[0] || undefined),
    executionStage: executingStage ?? undefined,
    lastPnl: recentClosedPnl?.net_pnl ?? null,
    lastStrategy: recentClosedPnl?.strategy ?? best?.selected_strategy,
    candidateDirection: best?.direction,
  };

  return {
    config: STATE_CONFIGS[state],
    hud,
  };
}

export function useRobotTelemetry(
  systemStatus: SystemStatusResponse | null,
  backendError: string | null,
  pollMs = 10000
): RobotDerivedOutput {
  const [fm, setFm] = useState<RobotTelemetryInput["fundManager"]>(null);
  const [hunter, setHunter] = useState<RobotTelemetryInput["hunter"]>(null);

  useEffect(() => {
    let active = true;
    const base = getApiBaseUrl();

    const load = async () => {
      try {
        const [fmRes, huntRes] = await Promise.allSettled([
          fetch(`${base}/api/v1/fund-manager/overview`, { cache: "no-store" }),
          fetch(`${base}/api/v1/opportunities/hunter/status`, { cache: "no-store" }),
        ]);
        if (!active) return;
        if (fmRes.status === "fulfilled" && fmRes.value.ok) {
          setFm(await fmRes.value.json());
        }
        if (huntRes.status === "fulfilled" && huntRes.value.ok) {
          setHunter(await huntRes.value.json());
        }
      } catch {
        // Non-blocking: robot rendering never interrupts trading workers
      }
    };

    void load();
    const timer = setInterval(() => void load(), pollMs);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [pollMs]);

  return deriveRobotState({
    systemStatus,
    backendError,
    fundManager: fm,
    hunter,
  });
}
