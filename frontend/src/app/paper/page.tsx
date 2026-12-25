"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { GlobalMarketSelector } from "@/components/GlobalMarketSelector";
import {
  DrawdownValue,
  PnLValue,
  SemanticValue,
} from "@/components/SemanticValue";
import { TerminalShell } from "@/components/TerminalShell";
import { usePageMarketSelection } from "@/lib/marketRegistry";
import {
  formatPnl,
  getDirectionColor,
  getOrderStatusColor,
  getPnlColor,
} from "@/lib/semanticColors";
import type { SystemStatusResponse } from "@/lib/types";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000";

interface Account {
  label: string;
  currency: string;
  initial_balance: number;
  balance: number;
  equity: number;
  used_margin: number;
  free_margin: number;
  floating_pnl: number;
  realized_pnl: number;
  current_drawdown_pct: number;
  max_drawdown_pct: number;
  exposure_pct: number;
  settings: {
    initial_balance: number;
    currency: string;
    leverage: number;
    commission_per_lot: number;
    slippage_model: string;
    slippage_points: number;
    default_risk_pct: number;
    max_exposure_pct: number;
  };
}

interface Analytics {
  net_profit: number;
  win_rate: number;
  profit_factor: number;
  expectancy: number;
  sharpe_ratio: number;
  sortino_ratio: number;
  recovery_factor: number;
  total_trades: number;
  open_positions_count: number;
  commission_paid: number;
  slippage_cost: number;
  swap_paid: number;
  sample_warning?: string | null;
}

interface Position {
  position_id: string;
  symbol: string;
  strategy_id: string;
  direction: string;
  entry_price: number;
  current_price: number;
  volume: number;
  stop_loss?: number | null;
  take_profit?: number | null;
  floating_pnl: number;
  status: string;
  opened_at_utc: string;
}

interface Order {
  order_id: string;
  symbol: string;
  strategy_id: string;
  order_type: string;
  direction: string;
  requested_entry_price?: number | null;
  simulated_fill_price?: number | null;
  volume: number;
  commission_cost: number;
  status: string;
  execution_reason: string;
  created_at_utc: string;
}

interface Trade {
  trade_id: string;
  symbol: string;
  strategy_id: string;
  strategy_version: string;
  direction: string;
  entry_price: number;
  exit_price: number;
  volume: number;
  net_pnl: number;
  holding_seconds: number;
  entry_reason: string;
  exit_reason: string;
}

interface LeaderboardRow {
  strategy_id: string;
  strategy_name: string;
  category: string;
  source: string;
  total_trades: number;
  net_profit: number;
  win_rate: number;
  profit_factor: number;
  expectancy: number;
  max_drawdown_pct: number;
  sharpe_ratio: number;
  oos_stability: number;
  validation_status: string;
  sample_sufficient: boolean;
}

interface LogEntry {
  log_id: string;
  event_type: string;
  message: string;
  symbol?: string | null;
  timestamp_utc: string;
}

interface EquityPt {
  timestamp_utc: string;
  balance: number;
  equity: number;
  drawdown_pct: number;
}

export default function PaperTradingPage() {
  const [statusData, setStatusData] = useState<SystemStatusResponse | null>(null);
  const [backendError, setBackendError] = useState<string | null>(null);

  const [engineStatus, setEngineStatus] = useState("STOPPED");
  const [mode, setMode] = useState("MANUAL");
  const [account, setAccount] = useState<Account | null>(null);
  const [analytics, setAnalytics] = useState<Analytics | null>(null);
  const [positions, setPositions] = useState<Position[]>([]);
  const [orders, setOrders] = useState<Order[]>([]);
  const [trades, setTrades] = useState<Trade[]>([]);
  const [leaderboard, setLeaderboard] = useState<LeaderboardRow[]>([]);
  const [lbSource, setLbSource] = useState("COMBINED");
  const [logs, setLogs] = useState<LogEntry[]>([]);
  const [equityCurve, setEquityCurve] = useState<EquityPt[]>([]);
  const [tab, setTab] = useState<
    "positions" | "orders" | "trades" | "leaderboard" | "analytics" | "settings" | "logs"
  >("positions");

  // Manual order form
  const [symbol, setSymbol] = usePageMarketSelection("paper");
  const [direction, setDirection] = useState("BUY");
  const [orderType, setOrderType] = useState("MARKET_BUY");
  const [volume, setVolume] = useState(0.1);
  const [reqPrice, setReqPrice] = useState("");
  const [slPrice, setSlPrice] = useState("");
  const [tpPrice, setTpPrice] = useState("");
  const [msg, setMsg] = useState<string | null>(null);

  // Settings form
  const [initBal, setInitBal] = useState(10000);
  const [leverage, setLeverage] = useState(100);
  const [commPerLot, setCommPerLot] = useState(7.0);
  const [slipModel, setSlipModel] = useState("FIXED");

  const loadAll = useCallback(async () => {
    try {
      const [sysRes, ovRes, posRes, ordRes, trRes, lbRes, logRes, eqRes] = await Promise.all([
        fetch(`${API_BASE}/api/v1/system/status`),
        fetch(`${API_BASE}/api/v1/paper/overview`),
        fetch(`${API_BASE}/api/v1/paper/positions`),
        fetch(`${API_BASE}/api/v1/paper/orders`),
        fetch(`${API_BASE}/api/v1/paper/trades`),
        fetch(`${API_BASE}/api/v1/paper/leaderboard?source=${lbSource}`),
        fetch(`${API_BASE}/api/v1/paper/logs`),
        fetch(`${API_BASE}/api/v1/paper/equity-curve`),
      ]);
      if (sysRes.ok) {
        setStatusData(await sysRes.json());
        setBackendError(null);
      }
      if (ovRes.ok) {
        const ov = await ovRes.json();
        setEngineStatus(ov.engine_status);
        setMode(ov.mode);
        setAccount(ov.account);
        setAnalytics(ov.analytics);
        setInitBal(ov.account.settings.initial_balance);
        setLeverage(ov.account.settings.leverage);
        setCommPerLot(ov.account.settings.commission_per_lot);
        setSlipModel(ov.account.settings.slippage_model);
      }
      if (posRes.ok) setPositions(await posRes.json());
      if (ordRes.ok) setOrders(await ordRes.json());
      if (trRes.ok) setTrades(await trRes.json());
      if (lbRes.ok) setLeaderboard(await lbRes.json());
      if (logRes.ok) setLogs(await logRes.json());
      if (eqRes.ok) setEquityCurve(await eqRes.json());
    } catch (err) {
      setBackendError(err instanceof Error ? err.message : "Backend unreachable");
    }
  }, [lbSource]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const controlEngine = async (action: "start" | "pause" | "resume" | "stop") => {
    const res = await fetch(`${API_BASE}/api/v1/paper/${action}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: action === "start" ? JSON.stringify({ mode }) : undefined,
    });
    if (res.ok) {
      setMsg(`Paper engine ${action} executed.`);
      await loadAll();
    }
  };

  const handleReset = async () => {
    if (!window.confirm("Confirm virtual account reset? Historical trades remain preserved.")) return;
    const res = await fetch(`${API_BASE}/api/v1/paper/reset`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ confirm: true }),
    });
    if (res.ok) {
      setMsg("Virtual account reset.");
      await loadAll();
    }
  };

  const handleSubmitOrder = async () => {
    setMsg(null);
    const res = await fetch(`${API_BASE}/api/v1/paper/orders`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        symbol,
        direction,
        order_type: orderType,
        volume,
        requested_price: reqPrice ? Number(reqPrice) : null,
        stop_loss: slPrice ? Number(slPrice) : null,
        take_profit: tpPrice ? Number(tpPrice) : null,
        mode: "MANUAL",
      }),
    });
    const data = await res.json();
    setMsg(
      res.ok
        ? `Order ${data.order_id}: ${data.status} — ${data.execution_reason}`
        : `Order error: ${JSON.stringify(data)}`
    );
    await loadAll();
  };

  const handleClosePos = async (pid: string, partial: boolean) => {
    const url = partial
      ? `${API_BASE}/api/v1/paper/positions/${pid}/partial-close`
      : `${API_BASE}/api/v1/paper/positions/${pid}/close`;
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: partial ? JSON.stringify({ close_fraction: 0.5 }) : undefined,
    });
    if (res.ok) {
      setMsg(`Position ${pid} ${partial ? "50% closed" : "closed"}.`);
      await loadAll();
    } else {
      setMsg(`Close failed: ${await res.text()}`);
    }
  };

  const handleSaveSettings = async () => {
    const res = await fetch(`${API_BASE}/api/v1/paper/settings`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        initial_balance: initBal,
        leverage,
        commission_per_lot: commPerLot,
        slippage_model: slipModel,
      }),
    });
    if (res.ok) {
      setMsg("Virtual account settings saved.");
      await loadAll();
    }
  };

  const eqPath = useMemo(() => {
    if (equityCurve.length < 2) return "";
    const vals = equityCurve.map((p) => p.equity);
    const minV = Math.min(...vals);
    const maxV = Math.max(...vals);
    const span = Math.max(1e-6, maxV - minV);
    return equityCurve
      .map((p, i) => {
        const x = (i / (equityCurve.length - 1)) * 600;
        const y = 135 - ((p.equity - minV) / span) * 115;
        return `${i === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join(" ");
  }, [equityCurve]);

  return (
    <TerminalShell statusData={statusData} backendError={backendError}>
      <div className="space-y-5">
        {/* Top Banner */}
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-cyan-500/30 bg-cyan-950/20 p-3">
          <div>
            <h1 className="text-lg font-semibold text-slate-100">
              M17 Paper Trading Engine &amp; Virtual Broker
            </h1>
            <p className="font-mono text-xs text-cyan-200">
              PAPER TRADING — VIRTUAL MONEY ONLY • MT5 order_send() STRICTLY ISOLATED
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2 font-mono text-xs">
            {mode === "HISTORICAL_REPLAY" && (
              <span className="rounded border border-amber-500/50 bg-amber-500/20 px-2 py-1 text-amber-300">
                HISTORICAL REPLAY — NOT LIVE MARKET PAPER TRADING
              </span>
            )}
            <span className="rounded border border-slate-700 bg-slate-900 px-2.5 py-1 text-slate-200">
              ENGINE: {engineStatus}
            </span>
          </div>
        </div>

        {/* Overview KPIs */}
        {account && analytics && (
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-8">
            <div className="rounded border border-slate-800 bg-[#0b101b] p-2.5 font-mono">
              <div className="text-[11px] text-slate-400">Virtual Balance</div>
              <div className="mt-0.5 text-sm font-semibold text-slate-100">${account.balance.toFixed(2)}</div>
            </div>
            <div className="rounded border border-slate-800 bg-[#0b101b] p-2.5 font-mono">
              <div className="text-[11px] text-slate-400">Virtual Equity</div>
              <div className="mt-0.5 text-sm font-semibold text-slate-100">${account.equity.toFixed(2)}</div>
            </div>
            <div className="rounded border border-slate-800 bg-[#0b101b] p-2.5 font-mono">
              <div className="text-[11px] text-slate-400">Floating P&amp;L</div>
              <div className="mt-0.5 text-sm font-semibold"><PnLValue value={account.floating_pnl} currency="$" /></div>
            </div>
            <div className="rounded border border-slate-800 bg-[#0b101b] p-2.5 font-mono">
              <div className="text-[11px] text-slate-400">Realized P&amp;L</div>
              <div className="mt-0.5 text-sm font-semibold"><PnLValue value={account.realized_pnl} currency="$" /></div>
            </div>
            <div className="rounded border border-slate-800 bg-[#0b101b] p-2.5 font-mono">
              <div className="text-[11px] text-slate-400">Drawdown</div>
              <div className="mt-0.5 text-sm font-semibold"><DrawdownValue value={account.current_drawdown_pct} limit={5} /></div>
            </div>
            <div className="rounded border border-slate-800 bg-[#0b101b] p-2.5 font-mono">
              <div className="text-[11px] text-slate-400">Open Pos</div>
              <div className="mt-0.5 text-sm font-semibold text-slate-100">{analytics.open_positions_count}</div>
            </div>
            <div className="rounded border border-slate-800 bg-[#0b101b] p-2.5 font-mono">
              <div className="text-[11px] text-slate-400">Win Rate</div>
              <div className="mt-0.5 text-sm font-semibold"><SemanticValue kind="info">{analytics.win_rate.toFixed(1)}%</SemanticValue></div>
            </div>
            <div className="rounded border border-slate-800 bg-[#0b101b] p-2.5 font-mono">
              <div className="text-[11px] text-slate-400">Profit Factor</div>
              <div className="mt-0.5 text-sm font-semibold">
                <SemanticValue kind={analytics.profit_factor >= 1 ? "profit" : "loss"}>
                  {analytics.profit_factor.toFixed(2)}
                </SemanticValue>
              </div>
            </div>
          </div>
        )}

        {/* Control Center & Manual Ticket */}
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <section className="rounded-lg border border-slate-800 bg-[#0b101b] p-4 font-mono text-xs">
            <h2 className="mb-3 font-semibold uppercase text-cyan-300">
              Paper Trading Control Center
            </h2>
            <div className="flex flex-wrap items-center gap-2">
              <select
                value={mode}
                onChange={(e) => setMode(e.target.value)}
                className="rounded border border-slate-700 bg-slate-900 px-2 py-1.5 text-slate-100"
              >
                <option value="MANUAL">MANUAL</option>
                <option value="AUTOMATED">AUTOMATED</option>
                <option value="STRATEGY_SPECIFIC">STRATEGY_SPECIFIC</option>
                <option value="MULTI_STRATEGY">MULTI_STRATEGY</option>
                <option value="MULTI_SYMBOL">MULTI_SYMBOL</option>
                <option value="HISTORICAL_REPLAY">HISTORICAL_REPLAY</option>
              </select>
              <button
                onClick={() => controlEngine("start")}
                className="rounded bg-emerald-700 px-3 py-1.5 text-white hover:bg-emerald-600"
              >
                Start
              </button>
              <button
                onClick={() => controlEngine("pause")}
                className="rounded bg-amber-700 px-3 py-1.5 text-white hover:bg-amber-600"
              >
                Pause Entries
              </button>
              <button
                onClick={() => controlEngine("resume")}
                className="rounded bg-cyan-700 px-3 py-1.5 text-white hover:bg-cyan-600"
              >
                Resume
              </button>
              <button
                onClick={() => controlEngine("stop")}
                className="rounded bg-slate-700 px-3 py-1.5 text-white hover:bg-slate-600"
              >
                Stop
              </button>
              <button
                onClick={handleReset}
                className="rounded bg-rose-800 px-3 py-1.5 text-white hover:bg-rose-700"
              >
                Reset Account
              </button>
            </div>
          </section>

          <section className="rounded-lg border border-slate-800 bg-[#0b101b] p-4 font-mono text-xs">
            <div className="mb-2 flex items-center justify-between">
              <h2 className="font-semibold uppercase text-cyan-300">Manual Virtual Order</h2>
              <button
                onClick={handleSubmitOrder}
                className="rounded bg-cyan-600 px-3 py-1 font-semibold text-white hover:bg-cyan-500"
              >
                Submit Virtual Order
              </button>
            </div>
            <div className="grid grid-cols-3 gap-2 sm:grid-cols-6">
              <GlobalMarketSelector
                mode="single"
                value={symbol}
                onChange={(sym) => setSymbol(sym)}
                compact
                testId="paper-market-selector"
              />
              <select
                value={orderType}
                onChange={(e) => {
                  const ot = e.target.value;
                  setOrderType(ot);
                  setDirection(ot.includes("BUY") ? "BUY" : "SELL");
                }}
                className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
              >
                <option value="MARKET_BUY">MARKET_BUY</option>
                <option value="MARKET_SELL">MARKET_SELL</option>
                <option value="BUY_LIMIT">BUY_LIMIT</option>
                <option value="SELL_LIMIT">SELL_LIMIT</option>
                <option value="BUY_STOP">BUY_STOP</option>
                <option value="SELL_STOP">SELL_STOP</option>
              </select>
              <input
                type="number"
                step="0.01"
                value={volume}
                onChange={(e) => setVolume(Number(e.target.value))}
                placeholder="Lots"
                className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
              />
              <input
                value={reqPrice}
                onChange={(e) => setReqPrice(e.target.value)}
                placeholder="Limit/Stop Px"
                className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
              />
              <input
                value={slPrice}
                onChange={(e) => setSlPrice(e.target.value)}
                placeholder="SL Price"
                className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
              />
              <input
                value={tpPrice}
                onChange={(e) => setTpPrice(e.target.value)}
                placeholder="TP Price"
                className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
              />
            </div>
          </section>
        </div>

        {msg && (
          <p className="rounded border border-slate-700 bg-slate-900/70 px-3 py-2 font-mono text-xs text-cyan-200">
            {msg}
          </p>
        )}

        {/* Tabs */}
        <div className="flex flex-wrap gap-2 border-b border-slate-800 pb-2 font-mono text-xs">
          {(
            [
              ["positions", `Open Positions (${positions.length})`],
              ["orders", `Orders (${orders.length})`],
              ["trades", `Trades (${trades.length})`],
              ["leaderboard", "Strategy Leaderboard"],
              ["analytics", "Equity & Analytics"],
              ["settings", "Account Settings"],
              ["logs", `Logs (${logs.length})`],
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

        {tab === "positions" && (
          <div className="overflow-x-auto rounded-lg border border-slate-800 bg-[#0b101b] p-4 font-mono text-xs">
            {positions.length === 0 ? (
              <p className="text-slate-500">No open virtual positions.</p>
            ) : (
              <table className="w-full text-left">
                <thead>
                  <tr className="border-b border-slate-800 text-slate-400">
                    <th className="py-1">ID</th>
                    <th>Symbol</th>
                    <th>Dir</th>
                    <th>Vol</th>
                    <th>Entry</th>
                    <th>Current</th>
                    <th>SL / TP</th>
                    <th>Floating</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {positions.map((p) => (
                    <tr key={p.position_id} className="border-b border-slate-800/50">
                      <td className="py-1.5">{p.position_id}</td>
                      <td>{p.symbol}</td>
                      <td>{p.direction}</td>
                      <td>{p.volume}</td>
                      <td>{p.entry_price.toFixed(5)}</td>
                      <td>{p.current_price.toFixed(5)}</td>
                      <td>
                        {p.stop_loss ?? "-"} / {p.take_profit ?? "-"}
                      </td>
                      <td className={p.floating_pnl >= 0 ? "text-emerald-400" : "text-rose-400"}>
                        ${p.floating_pnl.toFixed(2)}
                      </td>
                      <td className="flex gap-1 py-1">
                        <button
                          onClick={() => handleClosePos(p.position_id, true)}
                          className="rounded bg-slate-700 px-2 py-0.5 text-slate-200 hover:bg-slate-600"
                        >
                          50% Close
                        </button>
                        <button
                          onClick={() => handleClosePos(p.position_id, false)}
                          className="rounded bg-rose-800 px-2 py-0.5 text-white hover:bg-rose-700"
                        >
                          Close
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        )}

        {tab === "orders" && (
          <div className="overflow-x-auto rounded-lg border border-slate-800 bg-[#0b101b] p-4 font-mono text-xs">
            <table className="w-full text-left">
              <thead>
                <tr className="border-b border-slate-800 text-slate-400">
                  <th className="py-1">Order ID</th>
                  <th>Symbol</th>
                  <th>Type</th>
                  <th>Vol</th>
                  <th>Fill</th>
                  <th>Status</th>
                  <th>Reason</th>
                </tr>
              </thead>
              <tbody>
                {orders.slice(0, 50).map((o) => (
                  <tr key={o.order_id} className="border-b border-slate-800/50 hover:bg-slate-900/40">
                    <td className="py-1 text-sem-muted">{o.order_id}</td>
                    <td className="font-semibold text-slate-100">{o.symbol}</td>
                    <td className={`font-semibold ${getDirectionColor(o.order_type)}`}>{o.order_type}</td>
                    <td className="text-sem-info">{o.volume}</td>
                    <td className="text-sem-info">{o.simulated_fill_price?.toFixed(5) ?? "-"}</td>
                    <td className={`font-semibold ${getOrderStatusColor(o.status)}`}>{o.status}</td>
                    <td className="text-sem-muted">{o.execution_reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {tab === "trades" && (
          <div className="overflow-x-auto rounded-lg border border-slate-800 bg-[#0b101b] p-4 font-mono text-xs">
            <table className="w-full text-left">
              <thead>
                <tr className="border-b border-slate-800 text-slate-400">
                  <th className="py-1">Trade ID</th>
                  <th>Symbol</th>
                  <th>Strategy</th>
                  <th>Dir</th>
                  <th>Entry</th>
                  <th>Exit</th>
                  <th>Net PnL</th>
                  <th>Exit Reason</th>
                </tr>
              </thead>
              <tbody>
                {trades.slice(0, 50).map((t) => (
                  <tr key={t.trade_id} className="border-b border-slate-800/50 hover:bg-slate-900/40">
                    <td className="py-1 text-sem-muted">{t.trade_id}</td>
                    <td className="font-semibold text-slate-100">{t.symbol}</td>
                    <td className="text-sem-info">{t.strategy_id} ({t.strategy_version})</td>
                    <td className={`font-semibold ${getDirectionColor(t.direction)}`}>{t.direction}</td>
                    <td className="text-sem-info">{t.entry_price.toFixed(5)}</td>
                    <td className="text-blue-400">{t.exit_price.toFixed(5)}</td>
                    <td className={`font-semibold ${getPnlColor(t.net_pnl)}`}>
                      {formatPnl(t.net_pnl, { currency: "$" })}
                    </td>
                    <td className={getOrderStatusColor(t.exit_reason)}>{t.exit_reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {tab === "leaderboard" && (
          <div className="space-y-3 rounded-lg border border-slate-800 bg-[#0b101b] p-4 font-mono text-xs">
            <div className="flex items-center justify-between">
              <h3 className="font-semibold uppercase text-slate-300">
                14-Metric Strategy Leaderboard
              </h3>
              <select
                value={lbSource}
                onChange={(e) => setLbSource(e.target.value)}
                className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
              >
                <option value="COMBINED">COMBINED</option>
                <option value="PAPER">PAPER</option>
                <option value="OOS">OOS</option>
                <option value="BACKTEST">BACKTEST</option>
              </select>
            </div>
            <table className="w-full text-left">
              <thead>
                <tr className="border-b border-slate-800 text-slate-400">
                  <th className="py-1">Strategy</th>
                  <th>Source</th>
                  <th>Trades</th>
                  <th>Net Profit</th>
                  <th>Win Rate</th>
                  <th>PF</th>
                  <th>Sharpe</th>
                  <th>OOS Score</th>
                </tr>
              </thead>
              <tbody>
                {leaderboard.slice(0, 30).map((r) => (
                  <tr key={`${r.strategy_id}_${r.source}`} className="border-b border-slate-800/50">
                    <td className="py-1">{r.strategy_id}</td>
                    <td>{r.source}</td>
                    <td>{r.total_trades}</td>
                    <td>${r.net_profit.toFixed(2)}</td>
                    <td>{r.win_rate.toFixed(1)}%</td>
                    <td>{r.profit_factor.toFixed(2)}</td>
                    <td>{r.sharpe_ratio.toFixed(2)}</td>
                    <td>{r.oos_stability.toFixed(1)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {tab === "analytics" && analytics && (
          <div className="space-y-4 rounded-lg border border-slate-800 bg-[#0b101b] p-4 font-mono text-xs">
            {eqPath ? (
              <svg viewBox="0 0 600 150" className="h-36 w-full rounded bg-slate-950/60">
                <path d={eqPath} fill="none" stroke="#34d399" strokeWidth="2" />
              </svg>
            ) : (
              <p className="text-slate-500">Equity curve will appear as virtual trades execute.</p>
            )}
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div>Expectancy: ${analytics.expectancy.toFixed(2)}</div>
              <div>Sharpe: {analytics.sharpe_ratio.toFixed(2)}</div>
              <div>Sortino: {analytics.sortino_ratio.toFixed(2)}</div>
              <div>Recovery: {analytics.recovery_factor.toFixed(2)}</div>
              <div>Commission Paid: ${analytics.commission_paid.toFixed(2)}</div>
              <div>Slippage Cost: ${analytics.slippage_cost.toFixed(2)}</div>
              <div>Swap Paid: ${analytics.swap_paid.toFixed(2)}</div>
              <div>Total Trades: {analytics.total_trades}</div>
            </div>
          </div>
        )}

        {tab === "settings" && (
          <div className="rounded-lg border border-slate-800 bg-[#0b101b] p-4 font-mono text-xs">
            <h3 className="mb-3 font-semibold uppercase text-slate-300">
              Virtual Account &amp; Execution Simulator Settings
            </h3>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <label className="space-y-1 text-slate-400">
                <span>Initial Balance ($)</span>
                <input
                  type="number"
                  value={initBal}
                  onChange={(e) => setInitBal(Number(e.target.value))}
                  className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
                />
              </label>
              <label className="space-y-1 text-slate-400">
                <span>Leverage (1:X)</span>
                <input
                  type="number"
                  value={leverage}
                  onChange={(e) => setLeverage(Number(e.target.value))}
                  className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
                />
              </label>
              <label className="space-y-1 text-slate-400">
                <span>Commission / Lot ($)</span>
                <input
                  type="number"
                  value={commPerLot}
                  onChange={(e) => setCommPerLot(Number(e.target.value))}
                  className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
                />
              </label>
              <label className="space-y-1 text-slate-400">
                <span>Slippage Model</span>
                <select
                  value={slipModel}
                  onChange={(e) => setSlipModel(e.target.value)}
                  className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
                >
                  <option value="FIXED">FIXED</option>
                  <option value="SPREAD_SENSITIVE">SPREAD_SENSITIVE</option>
                  <option value="VOLATILITY_SENSITIVE">VOLATILITY_SENSITIVE</option>
                </select>
              </label>
            </div>
            <button
              onClick={handleSaveSettings}
              className="mt-3 rounded bg-cyan-600 px-4 py-1.5 text-white hover:bg-cyan-500"
            >
              Save Settings
            </button>
          </div>
        )}

        {tab === "logs" && (
          <div className="max-h-80 overflow-y-auto rounded-lg border border-slate-800 bg-[#0b101b] p-4 font-mono text-xs">
            {logs.map((lg) => (
              <div key={lg.log_id} className="border-b border-slate-800/50 py-1">
                <span className="text-cyan-300">[{lg.event_type}]</span> {lg.message}{" "}
                <span className="text-slate-500">({lg.timestamp_utc})</span>
              </div>
            ))}
          </div>
        )}
      </div>
    </TerminalShell>
  );
}
