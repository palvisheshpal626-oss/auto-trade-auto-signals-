"use client";

import { useCallback, useEffect, useState } from "react";
import { GlobalMarketSelector } from "@/components/GlobalMarketSelector";
import { getApiBaseUrl } from "@/lib/api";
import { usePageMarketSelection } from "@/lib/marketRegistry";
import {
  DrawdownValue,
  PnLValue,
  RiskValue,
  SemanticValue,
  TradeDirectionBadge,
} from "@/components/SemanticValue";
import { StatusBadge } from "@/components/StatusBadge";

interface AuthConfig {
  config_version: number;
  max_risk_per_trade_pct: number;
  max_daily_risk_budget_pct: number;
  max_open_risk_pct: number;
  max_daily_loss_pct: number;
  max_overall_drawdown_pct: number;
  max_consecutive_losses: number;
  max_trades_per_day: number;
  max_open_positions: number;
  max_lot_size: number;
  min_opportunity_score: number;
  min_reward_risk: number;
  daily_profit_target_enabled: boolean;
  daily_profit_target_mode: string;
  daily_profit_target_pct: number;
  daily_profit_target_currency: number;
  daily_profit_trigger_method: string;
  on_profit_target_behavior: string;
  timezone: string;
}

interface DailyLedger {
  trading_day_key: string;
  timezone: string;
  start_of_day_equity: number;
  high_water_mark_equity: number;
  current_equity: number;
  current_balance: number;
  realized_net_pnl_today: number;
  floating_pnl: number;
  total_daily_pnl: number;
  daily_loss_used_usd: number;
  daily_loss_limit_usd: number;
  remaining_daily_loss_usd: number;
  daily_risk_budget_usd: number;
  open_position_risk_usd: number;
  remaining_daily_risk_usd: number;
  daily_profit_target_usd: number;
  remaining_profit_target_usd: number;
  profit_target_progress_pct: number;
  daily_drawdown_pct: number;
  overall_drawdown_pct: number;
  consecutive_losses: number;
  executed_trades_today: number;
  lock_state: string;
  lock_reason?: string | null;
  limitation_note?: string;
}

interface LossReport {
  total_closed_trades: number;
  total_losing_trades: number;
  total_loss_usd: number;
  avoidable_losses_usd: number;
  unavoidable_market_losses_usd: number;
  main_loss_causes: Array<{ cause: string; count: number; loss_usd: number }>;
  loss_per_strategy: Array<{ strategy_id: string; trades: number; losses: number; net_pnl: number }>;
  strategies_requiring_suspension: string[];
  losing_trades: Array<{
    trade_id: string;
    symbol: string;
    direction: string;
    strategy_id: string;
    actual_lot_size: number;
    entry_price: number;
    exit_price: number;
    actual_net_pnl_usd: number;
    exit_reason: string;
    loss_categories: string[];
    explanation: string;
  }>;
}

interface GateSummary {
  total: number;
  validated_count: number;
  strategies: Array<{
    strategy_id: string;
    strategy_name: string;
    status: string;
    trade_count: number;
    oos_expectancy: number;
    oos_profit_factor: number;
    max_drawdown_pct: number;
    reason: string;
  }>;
}

export function AuthoritativeRiskPanel() {
  const baseUrl = getApiBaseUrl();
  const [cfg, setCfg] = useState<AuthConfig | null>(null);
  const [ledger, setLedger] = useState<DailyLedger | null>(null);
  const [lossRep, setLossRep] = useState<LossReport | null>(null);
  const [gate, setGate] = useState<GateSummary | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [validationSymbol, setValidationSymbol] = usePageMarketSelection("authoritative_risk");

  const loadAll = useCallback(async () => {
    try {
      const [rAuth, rLoss, rGate] = await Promise.all([
        fetch(`${baseUrl}/api/v1/risk/authority`),
        fetch(`${baseUrl}/api/v1/quant/loss-analysis`),
        fetch(`${baseUrl}/api/v1/strategies/validation-gate`),
      ]);
      if (rAuth.ok) {
        const d = await rAuth.json();
        setCfg(d.config);
        setLedger(d.daily_ledger);
      }
      if (rLoss.ok) setLossRep(await rLoss.json());
      if (rGate.ok) setGate(await rGate.json());
    } catch {
      /* ignore transient */
    }
  }, [baseUrl]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  async function saveConfig() {
    if (!cfg) return;
    setBusy(true);
    try {
      const r = await fetch(`${baseUrl}/api/v1/risk/authority`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(cfg),
      });
      const d = await r.json();
      if (r.ok) {
        setMsg(`Saved authoritative config v${d.config.config_version} and synced all modules.`);
        await loadAll();
      } else {
        setMsg(`Save failed: ${d.detail ?? "Error"}`);
      }
    } finally {
      setBusy(false);
    }
  }

  async function runValidation() {
    setBusy(true);
    setMsg("Running out-of-sample validation across all 240 strategies...");
    try {
      const r = await fetch(`${baseUrl}/api/v1/strategies/validate-all?symbol=${encodeURIComponent(validationSymbol || "EURUSD")}&timeframe=M15`, {
        method: "POST",
      });
      const d = await r.json();
      if (r.ok) {
        setMsg(`Validated ${d.tested} strategies: ${JSON.stringify(d.summary)}`);
        await loadAll();
      } else {
        setMsg(`Validation failed: ${d.detail ?? "Error"}`);
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4 font-mono text-xs">
      {msg && (
        <div className="rounded border border-cyan-500/40 bg-cyan-500/10 px-3 py-2 text-cyan-200">
          {msg}
        </div>
      )}

      {/* Daily Performance Monitor */}
      {ledger && (
        <div className="rounded border border-slate-800 bg-[#0d131f] p-3">
          <div className="mb-2 flex items-center justify-between">
            <span className="font-semibold text-slate-100">
              Daily Performance Monitor ({ledger.trading_day_key} • {ledger.timezone})
            </span>
            <span
              className={`rounded px-2 py-0.5 text-[11px] font-semibold ${
                ledger.lock_state === "UNLOCKED"
                  ? "bg-emerald-500/20 text-emerald-300"
                  : "bg-rose-500/20 text-rose-300"
              }`}
            >
              {ledger.lock_state}
            </span>
          </div>
          {ledger.lock_reason && (
            <div className="mb-2 rounded border border-rose-500/40 bg-rose-950/50 px-2.5 py-1.5 text-rose-200">
              <strong>Lock Reason:</strong> {ledger.lock_reason}
            </div>
          )}
          <div className="grid grid-cols-2 gap-2 text-[11px] text-slate-300 md:grid-cols-4">
            <div>Start-of-Day Equity: <strong className="text-sem-neutral">${ledger.start_of_day_equity.toFixed(2)}</strong></div>
            <div>Current Equity: <strong className="text-sem-neutral">${ledger.current_equity.toFixed(2)}</strong></div>
            <div>Realized Daily P&amp;L: <PnLValue value={ledger.realized_net_pnl_today} /></div>
            <div>Floating P&amp;L: <PnLValue value={ledger.floating_pnl} /></div>
            <div>Daily Total P&amp;L: <PnLValue value={ledger.total_daily_pnl} /></div>
            <div>Daily Loss Used / Limit: <RiskValue value={ledger.daily_loss_used_usd} limit={ledger.daily_loss_limit_usd} /> / <span className="text-sem-muted">${ledger.daily_loss_limit_usd.toFixed(2)}</span></div>
            <div>Remaining Daily Loss: <SemanticValue kind="info" className="font-semibold">${ledger.remaining_daily_loss_usd.toFixed(2)}</SemanticValue></div>
            <div>Daily Profit Target: <SemanticValue kind="profit" className="font-semibold">${ledger.daily_profit_target_usd.toFixed(2)} ({ledger.profit_target_progress_pct}%)</SemanticValue></div>
            <div>Daily Risk Budget Rem: <RiskValue value={ledger.remaining_daily_risk_usd} /></div>
            <div>Overall Drawdown: <DrawdownValue value={ledger.overall_drawdown_pct} limit={cfg?.max_overall_drawdown_pct} /></div>
            <div>Consecutive Losses: <SemanticValue kind={ledger.consecutive_losses > 0 ? "warning" : "muted"} className="font-semibold">{ledger.consecutive_losses}</SemanticValue></div>
            <div>Executed Today: <SemanticValue kind="important" className="font-semibold">{ledger.executed_trades_today}</SemanticValue></div>
          </div>
          {ledger.limitation_note && (
            <p className="mt-2 text-[10px] text-amber-300/90">{ledger.limitation_note}</p>
          )}
        </div>
      )}

      {/* Authoritative Risk & Profit Configuration */}
      {cfg && (
        <div className="rounded border border-slate-800 bg-[#0d131f] p-3">
          <div className="mb-2 flex items-center justify-between">
            <span className="font-semibold text-slate-100">
              Authoritative Risk &amp; Daily Profit Target (Config v{cfg.config_version})
            </span>
            <button
              type="button"
              disabled={busy}
              onClick={() => void saveConfig()}
              className="rounded border border-emerald-500/40 bg-emerald-500/20 px-3 py-1 font-semibold text-emerald-200 hover:bg-emerald-500/30"
            >
              Save &amp; Sync All Modules
            </button>
          </div>
          <div className="grid grid-cols-2 gap-2.5 text-[11px] md:grid-cols-4">
            <label className="space-y-1 text-slate-300">
              <span>Max Risk / Trade (%)</span>
              <input
                type="number"
                step="0.05"
                value={cfg.max_risk_per_trade_pct}
                onChange={(e) => setCfg({ ...cfg, max_risk_per_trade_pct: Number(e.target.value) })}
                className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
              />
            </label>
            <label className="space-y-1 text-slate-300">
              <span>Daily Risk Budget (%)</span>
              <input
                type="number"
                step="0.1"
                value={cfg.max_daily_risk_budget_pct}
                onChange={(e) => setCfg({ ...cfg, max_daily_risk_budget_pct: Number(e.target.value) })}
                className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
              />
            </label>
            <label className="space-y-1 text-slate-300">
              <span>Max Open Risk (%)</span>
              <input
                type="number"
                step="0.1"
                value={cfg.max_open_risk_pct}
                onChange={(e) => setCfg({ ...cfg, max_open_risk_pct: Number(e.target.value) })}
                className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
              />
            </label>
            <label className="space-y-1 text-slate-300">
              <span>Max Daily Loss (%)</span>
              <input
                type="number"
                step="0.1"
                value={cfg.max_daily_loss_pct}
                onChange={(e) => setCfg({ ...cfg, max_daily_loss_pct: Number(e.target.value) })}
                className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
              />
            </label>
            <label className="space-y-1 text-slate-300">
              <span>Max Overall DD (%)</span>
              <input
                type="number"
                step="0.5"
                value={cfg.max_overall_drawdown_pct}
                onChange={(e) => setCfg({ ...cfg, max_overall_drawdown_pct: Number(e.target.value) })}
                className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
              />
            </label>
            <label className="space-y-1 text-slate-300">
              <span>Max Consecutive Losses</span>
              <input
                type="number"
                value={cfg.max_consecutive_losses}
                onChange={(e) => setCfg({ ...cfg, max_consecutive_losses: Number(e.target.value) })}
                className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
              />
            </label>
            <label className="space-y-1 text-slate-300">
              <span>Max Trades / Day</span>
              <input
                type="number"
                value={cfg.max_trades_per_day}
                onChange={(e) => setCfg({ ...cfg, max_trades_per_day: Number(e.target.value) })}
                className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
              />
            </label>
            <label className="space-y-1 text-slate-300">
              <span>Max Open Positions</span>
              <input
                type="number"
                value={cfg.max_open_positions}
                onChange={(e) => setCfg({ ...cfg, max_open_positions: Number(e.target.value) })}
                className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
              />
            </label>
            <label className="space-y-1 text-slate-300">
              <span>Profit Target Mode</span>
              <select
                value={cfg.daily_profit_target_mode}
                onChange={(e) => setCfg({ ...cfg, daily_profit_target_mode: e.target.value })}
                className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
              >
                <option value="PERCENTAGE">PERCENTAGE</option>
                <option value="CURRENCY">CURRENCY</option>
              </select>
            </label>
            <label className="space-y-1 text-slate-300">
              <span>Daily Profit Target ({cfg.daily_profit_target_mode === "CURRENCY" ? "USD" : "%"})</span>
              <input
                type="number"
                step="0.1"
                value={
                  cfg.daily_profit_target_mode === "CURRENCY"
                    ? cfg.daily_profit_target_currency
                    : cfg.daily_profit_target_pct
                }
                onChange={(e) =>
                  cfg.daily_profit_target_mode === "CURRENCY"
                    ? setCfg({ ...cfg, daily_profit_target_currency: Number(e.target.value) })
                    : setCfg({ ...cfg, daily_profit_target_pct: Number(e.target.value) })
                }
                className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
              />
            </label>
            <label className="space-y-1 text-slate-300">
              <span>Profit Trigger Method</span>
              <select
                value={cfg.daily_profit_trigger_method}
                onChange={(e) => setCfg({ ...cfg, daily_profit_trigger_method: e.target.value })}
                className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
              >
                <option value="TOTAL_EQUITY_PROFIT_INCLUDING_FLOATING">TOTAL_EQUITY_INCLUDING_FLOATING</option>
                <option value="REALIZED_NET_PROFIT_ONLY">REALIZED_NET_PROFIT_ONLY</option>
              </select>
            </label>
            <label className="space-y-1 text-slate-300">
              <span>Trading-Day Timezone</span>
              <input
                type="text"
                value={cfg.timezone}
                onChange={(e) => setCfg({ ...cfg, timezone: e.target.value })}
                className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
              />
            </label>
          </div>
        </div>
      )}

      {/* Strategy Health Center */}
      <div className="rounded border border-slate-800 bg-[#0d131f] p-3">
        <div className="mb-2 flex items-center justify-between">
          <span className="font-semibold text-slate-100">
            Strategy Health Center ({gate?.validated_count ?? 0} / {gate?.total ?? 0} Validated for DEMO)
          </span>
          <div className="flex flex-wrap items-center gap-2">
            <GlobalMarketSelector
              mode="single"
              value={validationSymbol}
              onChange={(sym) => setValidationSymbol(sym)}
              compact
              className="w-36"
              testId="auth-risk-market-selector"
            />
            <button
              type="button"
              disabled={busy}
              onClick={() => void runValidation()}
              className="rounded border border-cyan-500/40 bg-cyan-500/15 px-3 py-1 text-cyan-200 hover:bg-cyan-500/25"
            >
              Validate All Strategies (OOS)
            </button>
          </div>
        </div>
        <div className="max-h-48 overflow-y-auto">
          <table className="w-full text-left text-[11px]">
            <thead className="border-b border-slate-800 text-slate-400">
              <tr>
                <th className="py-1">Strategy</th>
                <th className="py-1">Status</th>
                <th className="py-1">Trades</th>
                <th className="py-1">OOS Exp</th>
                <th className="py-1">OOS PF</th>
                <th className="py-1">Max DD</th>
                <th className="py-1">Reason</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60 text-slate-300">
              {(gate?.strategies ?? []).slice(0, 20).map((s) => (
                <tr key={s.strategy_id}>
                  <td className="py-1 font-semibold text-sem-neutral">{s.strategy_id}</td>
                  <td className="py-1"><StatusBadge status={s.status} /></td>
                  <td className="py-1 tabular-nums text-sem-neutral">{s.trade_count}</td>
                  <td className="py-1"><PnLValue value={s.oos_expectancy} /></td>
                  <td className="py-1 tabular-nums text-sem-info">{s.oos_profit_factor}</td>
                  <td className="py-1"><DrawdownValue value={s.max_drawdown_pct} /></td>
                  <td className="py-1 text-sem-muted">{s.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Loss Analysis Center */}
      {lossRep && (
        <div className="rounded border border-slate-800 bg-[#0d131f] p-3">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <span className="font-semibold text-slate-100">
              Loss Analysis Center ({lossRep.total_losing_trades} Losing / {lossRep.total_closed_trades} Closed)
            </span>
            <span className="text-[11px] text-rose-300">
              Total Loss: ${lossRep.total_loss_usd.toFixed(2)} (Avoidable: ${lossRep.avoidable_losses_usd.toFixed(2)})
            </span>
          </div>
          <div className="mb-2 flex flex-wrap gap-2 text-[11px]">
            {lossRep.main_loss_causes.map((c) => (
              <span key={c.cause} className="rounded border border-slate-700 bg-slate-900 px-2 py-0.5 text-slate-200">
                {c.cause}: {c.count} (${c.loss_usd.toFixed(2)})
              </span>
            ))}
          </div>
          <div className="max-h-56 overflow-y-auto">
            <table className="w-full text-left text-[11px]">
              <thead className="border-b border-slate-800 text-slate-400">
                <tr>
                  <th className="py-1">Symbol</th>
                  <th className="py-1">Dir</th>
                  <th className="py-1">Strat</th>
                  <th className="py-1">Lots</th>
                  <th className="py-1">Net P&amp;L</th>
                  <th className="py-1">Exit</th>
                  <th className="py-1">Root Causes</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60 text-slate-300">
                {lossRep.losing_trades.map((lt) => (
                  <tr key={lt.trade_id}>
                    <td className="py-1 font-semibold text-sem-neutral">{lt.symbol}</td>
                    <td className="py-1"><TradeDirectionBadge direction={lt.direction} /></td>
                    <td className="py-1 text-sem-info">{lt.strategy_id}</td>
                    <td className="py-1 tabular-nums text-sem-neutral">{lt.actual_lot_size}</td>
                    <td className="py-1"><PnLValue value={lt.actual_net_pnl_usd} /></td>
                    <td className="py-1 text-sem-muted">{lt.exit_reason}</td>
                    <td className="py-1 text-sem-warning">{lt.loss_categories.join(", ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
