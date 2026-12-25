"use client";

import { useCallback, useEffect, useState } from "react";
import { GlobalMarketSelector } from "@/components/GlobalMarketSelector";
import {
  DrawdownValue,
  RiskValue,
  SemanticValue,
} from "@/components/SemanticValue";
import { TerminalShell } from "@/components/TerminalShell";
import { AuthoritativeRiskPanel } from "@/components/AuthoritativeRiskPanel";
import { usePageMarketSelection } from "@/lib/marketRegistry";
import type { SystemStatusResponse } from "@/lib/types";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000";

interface KillSwitchState {
  global_emergency_stop: boolean;
  global_trading_enabled: boolean;
  forex_enabled: boolean;
  crypto_enabled: boolean;
  paper_trading_enabled: boolean;
  disabled_strategies: string[];
  disabled_symbols: string[];
  activated_by?: string | null;
  activated_at_utc?: string | null;
  reason?: string | null;
}

interface RuleEval {
  rule_id: string;
  rule_name: string;
  purpose: string;
  status: string;
  current_value: string;
  threshold: string;
  audit_code: string;
  message: string;
}

interface DrawdownState {
  current_equity: number;
  current_balance: number;
  daily_drawdown_pct: number;
  weekly_drawdown_pct: number;
  total_drawdown_pct: number;
  consecutive_losses: number;
  daily_trades_count: number;
  auto_locked: boolean;
}

interface ExposureSummary {
  total_exposure_pct: number;
  forex_exposure_pct: number;
  crypto_exposure_pct: number;
  currency_net_exposure: Record<string, number>;
  currency_gross_exposure: Record<string, number>;
  crypto_asset_exposure: Record<string, number>;
  correlation_status: string;
}

interface RiskSettings {
  version: number;
  max_risk_per_trade_pct: number;
  max_daily_loss_pct: number;
  max_weekly_loss_pct: number;
  max_total_drawdown_pct: number;
  max_open_positions: number;
  max_spread_points_forex: number;
  news_blackout_enabled: boolean;
}

interface ApprovalItem {
  approval_id: string;
  trade_intent_id: string;
  symbol: string;
  direction: string;
  approved_volume: number;
  max_permitted_risk: number;
  approval_status: string;
  approved_at_utc: string;
}

interface MoneyManagementSettings {
  active_risk_mode: string;
  enable_money_tp: boolean;
  enable_money_sl: boolean;
  take_profit_amount: number;
  stop_loss_amount: number;
  account_currency: string;
  apply_to_all_strategies: boolean;
  selected_strategies: string[];
  apply_to_all_symbols: boolean;
  selected_symbols: string[];
  apply_to_new_trades: boolean;
  apply_to_existing_positions: boolean;
  reject_on_broker_mismatch: boolean;
  estimated_commission_per_lot: number;
}

interface MoneySLTPQuote {
  symbol: string;
  direction: string;
  volume: number;
  entry_price: number;
  account_currency: string;
  requested_tp_amount?: number | null;
  requested_sl_amount?: number | null;
  calculated_tp_price?: number | null;
  calculated_sl_price?: number | null;
  estimated_gross_tp_money?: number | null;
  estimated_gross_sl_money?: number | null;
  estimated_commission: number;
  estimated_net_tp_money?: number | null;
  estimated_net_sl_money?: number | null;
  tp_diff_amount?: number | null;
  sl_diff_amount?: number | null;
  calculation_method: string;
  broker_valid: boolean;
  validation_errors: string[];
  warnings: string[];
  disclaimer: string;
}

interface RejectionItem {
  rejection_id: string;
  trade_intent_id: string;
  symbol: string;
  direction: string;
  blocking_rule_id: string;
  audit_code: string;
  reason: string;
  rejected_at_utc: string;
}

export default function RiskPage() {
  const [statusData, setStatusData] = useState<SystemStatusResponse | null>(null);
  const [backendError, setBackendError] = useState<string | null>(null);

  const [engineStatus, setEngineStatus] = useState("ACTIVE");
  const [killSwitch, setKillSwitch] = useState<KillSwitchState | null>(null);
  const [drawdown, setDrawdown] = useState<DrawdownState | null>(null);
  const [exposure, setExposure] = useState<ExposureSummary | null>(null);
  const [rules, setRules] = useState<RuleEval[]>([]);
  const [approvals, setApprovals] = useState<ApprovalItem[]>([]);
  const [rejections, setRejections] = useState<RejectionItem[]>([]);
  const [settings, setSettings] = useState<RiskSettings | null>(null);
  const [moneySettings, setMoneySettings] = useState<MoneyManagementSettings | null>(null);
  const [previewSym, setPreviewSym] = usePageMarketSelection("risk");
  const [previewDir, setPreviewDir] = useState("BUY");
  const [previewVol, setPreviewVol] = useState(0.1);
  const [previewEntry, setPreviewEntry] = useState(1.1);
  const [previewQuote, setPreviewQuote] = useState<MoneySLTPQuote | null>(null);
  const [tab, setTab] = useState<"rules" | "money" | "exposure" | "history" | "settings">("rules");
  const [msg, setMsg] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    try {
      const [sysRes, ovRes, rulesRes, apvRes, rejRes] = await Promise.all([
        fetch(`${API_BASE}/api/v1/system/status`),
        fetch(`${API_BASE}/api/v1/risk/overview`),
        fetch(`${API_BASE}/api/v1/risk/rules`),
        fetch(`${API_BASE}/api/v1/risk/approvals?limit=50`),
        fetch(`${API_BASE}/api/v1/risk/rejections?limit=50`),
      ]);
      if (sysRes.ok) {
        setStatusData(await sysRes.json());
        setBackendError(null);
      }
      if (ovRes.ok) {
        const ov = await ovRes.json();
        setEngineStatus(ov.engine_status);
        setKillSwitch(ov.kill_switch);
        setDrawdown(ov.drawdown);
        setExposure(ov.exposure);
        setSettings(ov.settings);
        if (ov.money_management) setMoneySettings(ov.money_management);
      }
      if (rulesRes.ok) setRules(await rulesRes.json());
      if (apvRes.ok) setApprovals(await apvRes.json());
      if (rejRes.ok) setRejections(await rejRes.json());
    } catch (err) {
      setBackendError(err instanceof Error ? err.message : "Backend unreachable");
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const triggerKillSwitch = async (scope: string, activate: boolean) => {
    if (!activate && !window.confirm(`Confirm resetting ${scope} kill switch?`)) return;
    const url = activate
      ? `${API_BASE}/api/v1/risk/kill-switch/activate`
      : `${API_BASE}/api/v1/risk/kill-switch/reset`;
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        scope,
        confirm: !activate,
        reason: activate ? `Dashboard emergency stop (${scope})` : `Dashboard reset (${scope})`,
      }),
    });
    if (res.ok) {
      const d = await res.json();
      setMsg(
        activate
          ? `Kill switch ${scope} activated (${d.latency_ms ?? 0} ms).`
          : `Kill switch ${scope} reset.`
      );
      await loadAll();
    }
  };

  const saveMoneySettings = async () => {
    if (!moneySettings) return;
    if (
      moneySettings.apply_to_existing_positions &&
      !window.confirm(
        "You enabled Apply to Existing Open Positions. Existing positions will only be modified when you explicitly trigger apply. Save settings?"
      )
    ) {
      return;
    }
    const res = await fetch(`${API_BASE}/api/v1/risk/money-management`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(moneySettings),
    });
    if (res.ok) {
      setMoneySettings(await res.json());
      setMsg("Money Management SL/TP settings saved and queued for Supabase sync.");
    } else {
      setMsg(`Failed to save Money Management settings: ${await res.text()}`);
    }
  };

  const runMoneyPreview = async () => {
    if (!moneySettings) return;
    const res = await fetch(`${API_BASE}/api/v1/risk/money-management/preview`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        symbol: previewSym,
        direction: previewDir,
        volume: previewVol,
        entry_price: previewEntry > 0 ? previewEntry : null,
        take_profit_amount: moneySettings.enable_money_tp ? moneySettings.take_profit_amount : null,
        stop_loss_amount: moneySettings.enable_money_sl ? moneySettings.stop_loss_amount : null,
        estimated_commission_per_lot: moneySettings.estimated_commission_per_lot,
      }),
    });
    if (res.ok) {
      setPreviewQuote(await res.json());
    } else {
      setMsg(`Preview failed: ${await res.text()}`);
    }
  };

  const saveSettings = async () => {
    if (!settings) return;
    const res = await fetch(`${API_BASE}/api/v1/risk/settings`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(settings),
    });
    if (res.ok) {
      setMsg("Risk settings updated.");
      await loadAll();
    }
  };

  return (
    <TerminalShell statusData={statusData} backendError={backendError}>
      <div className="space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-rose-500/30 bg-rose-950/20 p-3">
          <div>
            <h1 className="text-lg font-semibold text-slate-100">
              M18 Independent Risk Management Firewall (25 Controls)
            </h1>
            <p className="font-mono text-xs text-rose-200">
              UNBYPASSABLE PRE-TRADE GATE • HMAC-SIGNED APPROVALS • EMERGENCY KILL SWITCH
            </p>
          </div>
          <span
            className={`rounded border px-3 py-1 font-mono text-xs font-semibold ${
              killSwitch?.global_emergency_stop
                ? "border-rose-500 bg-rose-600/30 text-rose-200"
                : "border-emerald-500/40 bg-emerald-500/10 text-emerald-300"
            }`}
          >
            FIREWALL: {engineStatus}
          </span>
        </div>

        {/* Emergency Control Center */}
        {killSwitch && (
          <section className="rounded-lg border border-slate-800 bg-[#0b101b] p-4 font-mono text-xs">
            <h2 className="mb-3 font-semibold uppercase text-rose-300">
              Emergency Control Center
            </h2>
            <div className="flex flex-wrap gap-2">
              {!killSwitch.global_emergency_stop ? (
                <button
                  onClick={() => triggerKillSwitch("GLOBAL", true)}
                  className="rounded bg-rose-700 px-4 py-1.5 font-semibold text-white hover:bg-rose-600"
                >
                  GLOBAL EMERGENCY STOP
                </button>
              ) : (
                <button
                  onClick={() => triggerKillSwitch("GLOBAL", false)}
                  className="rounded bg-emerald-700 px-4 py-1.5 font-semibold text-white hover:bg-emerald-600"
                >
                  Reset Global Emergency Stop
                </button>
              )}
              <button
                onClick={() => triggerKillSwitch("FOREX", killSwitch.forex_enabled)}
                className="rounded border border-slate-700 bg-slate-800 px-3 py-1.5 text-slate-200"
              >
                Forex: {killSwitch.forex_enabled ? "ENABLED" : "DISABLED"}
              </button>
              <button
                onClick={() => triggerKillSwitch("CRYPTO", killSwitch.crypto_enabled)}
                className="rounded border border-slate-700 bg-slate-800 px-3 py-1.5 text-slate-200"
              >
                Crypto: {killSwitch.crypto_enabled ? "ENABLED" : "DISABLED"}
              </button>
              <button
                onClick={() => triggerKillSwitch("PAPER", killSwitch.paper_trading_enabled)}
                className="rounded border border-slate-700 bg-slate-800 px-3 py-1.5 text-slate-200"
              >
                Paper: {killSwitch.paper_trading_enabled ? "ENABLED" : "DISABLED"}
              </button>
            </div>
          </section>
        )}

        {/* KPIs */}
        {drawdown && exposure && (
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-6">
            <div className="rounded border border-slate-800 bg-[#0b101b] p-2.5 font-mono">
              <div className="text-[11px] text-slate-400">Equity</div>
              <div className="mt-0.5 text-sm font-semibold text-slate-100">${drawdown.current_equity.toFixed(2)}</div>
            </div>
            <div className="rounded border border-slate-800 bg-[#0b101b] p-2.5 font-mono">
              <div className="text-[11px] text-slate-400">Daily DD</div>
              <div className="mt-0.5 text-sm font-semibold"><DrawdownValue value={drawdown.daily_drawdown_pct} limit={settings?.max_daily_loss_pct ?? 2} /></div>
            </div>
            <div className="rounded border border-slate-800 bg-[#0b101b] p-2.5 font-mono">
              <div className="text-[11px] text-slate-400">Weekly DD</div>
              <div className="mt-0.5 text-sm font-semibold"><DrawdownValue value={drawdown.weekly_drawdown_pct} limit={settings?.max_weekly_loss_pct ?? 5} /></div>
            </div>
            <div className="rounded border border-slate-800 bg-[#0b101b] p-2.5 font-mono">
              <div className="text-[11px] text-slate-400">Total DD</div>
              <div className="mt-0.5 text-sm font-semibold"><DrawdownValue value={drawdown.total_drawdown_pct} limit={settings?.max_total_drawdown_pct ?? 10} /></div>
            </div>
            <div className="rounded border border-slate-800 bg-[#0b101b] p-2.5 font-mono">
              <div className="text-[11px] text-slate-400">Total Exposure</div>
              <div className="mt-0.5 text-sm font-semibold"><RiskValue value={exposure.total_exposure_pct} isPercent /></div>
            </div>
            <div className="rounded border border-slate-800 bg-[#0b101b] p-2.5 font-mono">
              <div className="text-[11px] text-slate-400">Approvals / Rejects</div>
              <div className="mt-0.5 text-sm font-semibold">
                <SemanticValue kind="profit">{approvals.length}</SemanticValue> /{" "}
                <SemanticValue kind="loss">{rejections.length}</SemanticValue>
              </div>
            </div>
          </div>
        )}

        {msg && (
          <p className="rounded border border-slate-700 bg-slate-900/70 px-3 py-2 font-mono text-xs text-cyan-200">
            {msg}
          </p>
        )}

        <div className="flex flex-wrap gap-2 border-b border-slate-800 pb-2 font-mono text-xs">
          {(
            [
              ["rules", `25-Rule Monitor (${rules.length})`],
              ["money", "Money SL/TP"],
              ["exposure", "Exposure & Drawdown"],
              ["history", `Approvals & Rejections`],
              ["settings", "Risk Settings"],
            ] as const
          ).map(([k, lbl]) => (
            <button
              key={k}
              onClick={() => setTab(k)}
              className={`rounded px-3 py-1.5 ${
                tab === k
                  ? "border border-cyan-500/40 bg-cyan-500/20 text-cyan-300"
                  : "text-slate-400 hover:bg-slate-800/60"
              }`}
            >
              {lbl}
            </button>
          ))}
        </div>

        {tab === "money" && moneySettings && (
          <div className="space-y-4 rounded-lg border border-slate-800 bg-[#0b101b] p-4 font-mono text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
              <div>
                <h2 className="text-sm font-semibold text-slate-100">
                  Trade Money Management Settings (Custom Money-Based SL &amp; TP)
                </h2>
                <p className="text-[11px] text-slate-400">
                  Active Risk Mode governs M18 pre-trade validation and M19 execution/monitoring.
                </p>
              </div>
              <span className="rounded border border-cyan-500/40 bg-cyan-500/10 px-2.5 py-1 text-cyan-300">
                ACTIVE MODE: {moneySettings.active_risk_mode}
              </span>
            </div>

            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <label className="space-y-1 text-slate-400">
                <span>Active Risk Mode</span>
                <select
                  value={moneySettings.active_risk_mode}
                  onChange={(e) =>
                    setMoneySettings({ ...moneySettings, active_risk_mode: e.target.value })
                  }
                  className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1.5 text-slate-100"
                >
                  <option value="FIXED_MONEY_SL_TP">FIXED_MONEY_SL_TP</option>
                  <option value="PERCENTAGE_RISK">PERCENTAGE_RISK</option>
                  <option value="ATR_BASED">ATR_BASED</option>
                  <option value="STRATEGY_DEFINED">STRATEGY_DEFINED</option>
                  <option value="MANUAL">MANUAL</option>
                </select>
              </label>

              <label className="space-y-1 text-slate-400">
                <span>Account Currency</span>
                <input
                  type="text"
                  value={moneySettings.account_currency}
                  onChange={(e) =>
                    setMoneySettings({
                      ...moneySettings,
                      account_currency: e.target.value.toUpperCase(),
                    })
                  }
                  className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1.5 text-slate-100"
                />
              </label>

              <label className="space-y-1 text-slate-400">
                <span>Take Profit Amount ({moneySettings.account_currency})</span>
                <input
                  type="number"
                  min="1"
                  step="10"
                  value={moneySettings.take_profit_amount}
                  onChange={(e) =>
                    setMoneySettings({
                      ...moneySettings,
                      take_profit_amount: Number(e.target.value),
                    })
                  }
                  className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1.5 text-emerald-300"
                />
              </label>

              <label className="space-y-1 text-slate-400">
                <span>Stop Loss Amount ({moneySettings.account_currency})</span>
                <input
                  type="number"
                  min="1"
                  step="10"
                  value={moneySettings.stop_loss_amount}
                  onChange={(e) =>
                    setMoneySettings({
                      ...moneySettings,
                      stop_loss_amount: Number(e.target.value),
                    })
                  }
                  className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1.5 text-rose-300"
                />
              </label>

              <label className="flex items-center gap-2 pt-2 text-emerald-300">
                <input
                  type="checkbox"
                  checked={moneySettings.enable_money_tp}
                  onChange={(e) =>
                    setMoneySettings({ ...moneySettings, enable_money_tp: e.target.checked })
                  }
                />
                Enable Money-Based Take Profit
              </label>

              <label className="flex items-center gap-2 pt-2 text-rose-300">
                <input
                  type="checkbox"
                  checked={moneySettings.enable_money_sl}
                  onChange={(e) =>
                    setMoneySettings({ ...moneySettings, enable_money_sl: e.target.checked })
                  }
                />
                Enable Money-Based Stop Loss
              </label>

              <label className="flex items-center gap-2 pt-2 text-slate-200">
                <input
                  type="checkbox"
                  checked={moneySettings.apply_to_new_trades}
                  onChange={(e) =>
                    setMoneySettings({ ...moneySettings, apply_to_new_trades: e.target.checked })
                  }
                />
                Apply to New Trades
              </label>

              <label className="flex items-center gap-2 pt-2 text-amber-300">
                <input
                  type="checkbox"
                  checked={moneySettings.apply_to_existing_positions}
                  onChange={(e) =>
                    setMoneySettings({
                      ...moneySettings,
                      apply_to_existing_positions: e.target.checked,
                    })
                  }
                />
                Allow Existing Open Positions (Opt-in)
              </label>

              <label className="flex items-center gap-2 pt-2 text-slate-300">
                <input
                  type="checkbox"
                  checked={moneySettings.apply_to_all_strategies}
                  onChange={(e) =>
                    setMoneySettings({
                      ...moneySettings,
                      apply_to_all_strategies: e.target.checked,
                    })
                  }
                />
                Apply to All Strategies
              </label>

              <label className="flex items-center gap-2 pt-2 text-slate-300">
                <input
                  type="checkbox"
                  checked={moneySettings.apply_to_all_symbols}
                  onChange={(e) =>
                    setMoneySettings({
                      ...moneySettings,
                      apply_to_all_symbols: e.target.checked,
                    })
                  }
                />
                Apply to All Symbols
              </label>

              <label className="flex items-center gap-2 pt-2 text-slate-300">
                <input
                  type="checkbox"
                  checked={moneySettings.reject_on_broker_mismatch}
                  onChange={(e) =>
                    setMoneySettings({
                      ...moneySettings,
                      reject_on_broker_mismatch: e.target.checked,
                    })
                  }
                />
                Reject on Broker Constraint Mismatch
              </label>

              <label className="space-y-1 text-slate-400">
                <span>Est. Commission / Lot</span>
                <input
                  type="number"
                  min="0"
                  step="0.5"
                  value={moneySettings.estimated_commission_per_lot}
                  onChange={(e) =>
                    setMoneySettings({
                      ...moneySettings,
                      estimated_commission_per_lot: Number(e.target.value),
                    })
                  }
                  className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
                />
              </label>
            </div>

            {!moneySettings.apply_to_all_strategies && (
              <label className="block space-y-1 text-slate-400">
                <span>Selected Strategies (comma-separated IDs)</span>
                <input
                  type="text"
                  value={moneySettings.selected_strategies.join(",")}
                  onChange={(e) =>
                    setMoneySettings({
                      ...moneySettings,
                      selected_strategies: e.target.value
                        .split(",")
                        .map((s) => s.trim())
                        .filter(Boolean),
                    })
                  }
                  className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
                />
              </label>
            )}

            {!moneySettings.apply_to_all_symbols && (
              <div className="block space-y-1 text-slate-400">
                <span>Selected Symbols</span>
                <GlobalMarketSelector
                  mode="multi"
                  values={moneySettings.selected_symbols}
                  onChangeMultiple={(syms) =>
                    setMoneySettings({
                      ...moneySettings,
                      selected_symbols: syms,
                    })
                  }
                  compact
                  testId="risk-selected-symbols"
                />
              </div>
            )}

            <button
              onClick={saveMoneySettings}
              className="rounded bg-cyan-600 px-4 py-1.5 font-semibold text-white hover:bg-cyan-500"
            >
              Save Money Management Settings
            </button>

            <div className="mt-4 border-t border-slate-800 pt-4">
              <h3 className="mb-2 text-xs font-semibold uppercase text-slate-300">
                Broker Price &amp; Profit Preview Calculator
              </h3>
              <div className="grid gap-3 sm:grid-cols-5">
                <GlobalMarketSelector
                  mode="single"
                  value={previewSym}
                  onChange={(sym) => setPreviewSym(sym)}
                  executableOnly
                  compact
                  testId="risk-preview-market-selector"
                />
                <select
                  value={previewDir}
                  onChange={(e) => setPreviewDir(e.target.value)}
                  className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
                >
                  <option value="BUY">BUY</option>
                  <option value="SELL">SELL</option>
                </select>
                <input
                  type="number"
                  step="0.01"
                  value={previewVol}
                  onChange={(e) => setPreviewVol(Number(e.target.value))}
                  placeholder="Lots"
                  className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
                />
                <input
                  type="number"
                  step="0.0001"
                  value={previewEntry}
                  onChange={(e) => setPreviewEntry(Number(e.target.value))}
                  placeholder="Entry Price"
                  className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
                />
                <button
                  onClick={runMoneyPreview}
                  className="rounded border border-cyan-500/40 bg-cyan-500/20 px-3 py-1 text-cyan-200 hover:bg-cyan-500/30"
                >
                  Calculate Levels
                </button>
              </div>

              {previewQuote && (
                <div className="mt-3 space-y-2 rounded border border-slate-800 bg-[#090d16] p-3 text-[11px]">
                  <div className="flex flex-wrap gap-4">
                    <span>
                      Method: <strong className="text-cyan-300">{previewQuote.calculation_method}</strong>
                    </span>
                    <span>
                      Broker Valid:{" "}
                      <strong
                        className={previewQuote.broker_valid ? "text-emerald-300" : "text-rose-300"}
                      >
                        {previewQuote.broker_valid ? "VALID" : "REJECTED"}
                      </strong>
                    </span>
                    <span>
                      TP Price:{" "}
                      <strong className="text-emerald-300">
                        {previewQuote.calculated_tp_price ?? "--"}
                      </strong>{" "}
                      (Net: {previewQuote.estimated_net_tp_money ?? "--"}, Diff:{" "}
                      {previewQuote.tp_diff_amount ?? "--"})
                    </span>
                    <span>
                      SL Price:{" "}
                      <strong className="text-rose-300">
                        {previewQuote.calculated_sl_price ?? "--"}
                      </strong>{" "}
                      (Net: -{previewQuote.estimated_net_sl_money ?? "--"}, Diff:{" "}
                      {previewQuote.sl_diff_amount ?? "--"})
                    </span>
                  </div>
                  {previewQuote.validation_errors.length > 0 && (
                    <p className="text-rose-300">
                      Errors: {previewQuote.validation_errors.join(" | ")}
                    </p>
                  )}
                  {previewQuote.warnings.length > 0 && (
                    <p className="text-amber-300">
                      Warnings: {previewQuote.warnings.join(" | ")}
                    </p>
                  )}
                  <p className="text-slate-400">{previewQuote.disclaimer}</p>
                </div>
              )}
            </div>
          </div>
        )}

        {tab === "rules" && (
          <div className="overflow-x-auto rounded-lg border border-slate-800 bg-[#0b101b] p-4 font-mono text-xs">
            <table className="w-full text-left">
              <thead>
                <tr className="border-b border-slate-800 text-slate-400">
                  <th className="py-1">ID</th>
                  <th>Rule</th>
                  <th>Status</th>
                  <th>Current</th>
                  <th>Threshold</th>
                  <th>Audit Code</th>
                </tr>
              </thead>
              <tbody>
                {rules.map((r) => (
                  <tr key={r.rule_id} className="border-b border-slate-800/50">
                    <td className="py-1.5">{r.rule_id}</td>
                    <td>{r.rule_name}</td>
                    <td
                      className={
                        r.status === "PASS"
                          ? "text-emerald-400"
                          : r.status === "BLOCKED"
                            ? "text-rose-400"
                            : "text-amber-400"
                      }
                    >
                      {r.status}
                    </td>
                    <td>{r.current_value || "-"}</td>
                    <td>{r.threshold || "-"}</td>
                    <td className="text-slate-400">{r.audit_code}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {tab === "exposure" && exposure && (
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2 font-mono text-xs">
            <div className="rounded-lg border border-slate-800 bg-[#0b101b] p-4">
              <h3 className="mb-2 font-semibold uppercase text-slate-300">
                Forex Currency Exposure (Gross / Net)
              </h3>
              <p className="text-slate-400">
                Net: {JSON.stringify(exposure.currency_net_exposure)}
              </p>
              <p className="mt-1 text-slate-400">
                Gross: {JSON.stringify(exposure.currency_gross_exposure)}
              </p>
            </div>
            <div className="rounded-lg border border-slate-800 bg-[#0b101b] p-4">
              <h3 className="mb-2 font-semibold uppercase text-slate-300">
                Crypto Exposure &amp; Correlation
              </h3>
              <p className="text-slate-400">
                Crypto Assets: {JSON.stringify(exposure.crypto_asset_exposure)}
              </p>
              <p className="mt-1 text-amber-300">Correlation: {exposure.correlation_status}</p>
            </div>
          </div>
        )}

        {tab === "history" && (
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2 font-mono text-xs">
            <div className="rounded-lg border border-slate-800 bg-[#0b101b] p-4">
              <h3 className="mb-2 font-semibold uppercase text-emerald-300">
                Approved Orders ({approvals.length})
              </h3>
              {approvals.slice(0, 20).map((a) => (
                <div key={a.approval_id} className="border-b border-slate-800/50 py-1">
                  {a.symbol} {a.direction} {a.approved_volume} lots (risk ${a.max_permitted_risk}) —{" "}
                  {a.approval_status}
                </div>
              ))}
            </div>
            <div className="rounded-lg border border-slate-800 bg-[#0b101b] p-4">
              <h3 className="mb-2 font-semibold uppercase text-rose-300">
                Risk Rejections ({rejections.length})
              </h3>
              {rejections.slice(0, 20).map((r) => (
                <div key={r.rejection_id} className="border-b border-slate-800/50 py-1">
                  [{r.blocking_rule_id}] {r.symbol} {r.direction} — {r.reason}
                </div>
              ))}
            </div>
          </div>
        )}

        {tab === "settings" && settings && (
          <div className="rounded-lg border border-slate-800 bg-[#0b101b] p-4 font-mono text-xs">
            <h3 className="mb-3 font-semibold uppercase text-slate-300">
              Risk Firewall Limits (v{settings.version})
            </h3>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <label className="space-y-1 text-slate-400">
                <span>Max Risk / Trade (%)</span>
                <input
                  type="number"
                  step="0.1"
                  value={settings.max_risk_per_trade_pct}
                  onChange={(e) =>
                    setSettings({ ...settings, max_risk_per_trade_pct: Number(e.target.value) })
                  }
                  className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
                />
              </label>
              <label className="space-y-1 text-slate-400">
                <span>Daily Max Loss (%)</span>
                <input
                  type="number"
                  step="0.5"
                  value={settings.max_daily_loss_pct}
                  onChange={(e) =>
                    setSettings({ ...settings, max_daily_loss_pct: Number(e.target.value) })
                  }
                  className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
                />
              </label>
              <label className="space-y-1 text-slate-400">
                <span>Weekly Max Loss (%)</span>
                <input
                  type="number"
                  step="0.5"
                  value={settings.max_weekly_loss_pct}
                  onChange={(e) =>
                    setSettings({ ...settings, max_weekly_loss_pct: Number(e.target.value) })
                  }
                  className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
                />
              </label>
              <label className="space-y-1 text-slate-400">
                <span>Total Max DD (%)</span>
                <input
                  type="number"
                  step="0.5"
                  value={settings.max_total_drawdown_pct}
                  onChange={(e) =>
                    setSettings({ ...settings, max_total_drawdown_pct: Number(e.target.value) })
                  }
                  className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
                />
              </label>
            </div>
            <button
              onClick={saveSettings}
              className="mt-3 rounded bg-cyan-600 px-4 py-1.5 text-white hover:bg-cyan-500"
            >
              Save Risk Settings
            </button>
          </div>
        )}
        <AuthoritativeRiskPanel />
      </div>
    </TerminalShell>
  );
}
