"use client";

import { useCallback, useEffect, useState } from "react";
import { RefreshCw, ShieldCheck, Trash2, KeyRound } from "lucide-react";
import { StatusBadge } from "@/components/StatusBadge";
import { getApiBaseUrl } from "@/lib/api";

interface ProviderRow {
  provider_id: string;
  name: string;
  market_data: boolean;
  historical_candles: boolean;
  live_ticks: boolean;
  execution_capability: string;
  execution_available: boolean;
  live_trading_enabled: boolean;
  environment: string;
  configured?: boolean;
  verified?: boolean;
  credential_source?: string;
  note?: string;
}

interface VenueStatus {
  venue: string;
  provider_id: string;
  environment: string;
  capability: string;
  credential_source: string;
  api_key_masked: string;
  base_url: string;
  real_trading_authorized: boolean;
  order_validation_passed: boolean;
  supported_trading_symbols_count: number;
  last_sync_utc?: string | null;
  last_error?: string | null;
  permissions: {
    configured: boolean;
    connected: boolean;
    verified: boolean;
    can_read: boolean;
    can_trade: boolean;
    withdrawals_enabled?: boolean | null;
    account_type: string;
    verification_error?: string | null;
  };
}

interface VenueAccount {
  venue: string;
  environment: string;
  configured: boolean;
  connected: boolean;
  account_label: string;
  currency: string;
  total_balance?: number | null;
  available_balance?: number | null;
  margin_balance?: number | null;
  used_margin?: number | null;
  unrealized_pnl?: number | null;
  position_mode?: string | null;
  realized_pnl_total?: number | null;
  fees_total?: number | null;
  funding_fees_total?: number | null;
  open_positions_count: number;
  open_orders_count: number;
  trades_count: number;
  balances: Array<{
    asset: string;
    free: number;
    locked: number;
    total: number;
    unrealized_pnl?: number | null;
    available_balance?: number | null;
  }>;
  synced_at_utc?: string | null;
  error?: string | null;
}

interface VenueOrder {
  internal_order_id: string;
  exchange_order_id?: string | null;
  symbol: string;
  side: string;
  order_type: string;
  quantity: number;
  executed_qty: number;
  price?: number | null;
  status: string;
  test_only: boolean;
}

interface VenuePosition {
  symbol: string;
  position_side: string;
  direction: string;
  quantity: number;
  entry_price: number;
  mark_price: number;
  liquidation_price?: number | null;
  leverage: number;
  margin_type: string;
  unrealized_pnl: number;
}

interface VenueTrade {
  trade_id: string;
  symbol: string;
  side: string;
  price: number;
  quantity: number;
  commission: number;
  commission_asset: string;
  realized_pnl: number;
  executed_at_utc: string;
}

export function ProviderCapabilityMatrix() {
  const [rows, setRows] = useState<ProviderRow[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const base = getApiBaseUrl();

  const load = useCallback(async () => {
    try {
      setErr(null);
      const r = await fetch(`${base}/api/v1/exchange/providers`, { cache: "no-store" });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const d = await r.json();
      setRows(d.providers ?? []);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to load provider capabilities");
    }
  }, [base]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div className="space-y-3 rounded border border-slate-800 bg-[#0d131f] p-4 font-mono text-xs">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-sm font-bold text-cyan-300">Provider Data & Execution Capability Matrix</h2>
          <p className="text-[11px] text-slate-400">
            Balances and execution are strictly separated per venue. No instrument is marked executable without verified connectivity, permissions, and order validation.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          className="inline-flex items-center gap-1.5 rounded border border-slate-700 bg-slate-900 px-2.5 py-1 text-xs text-slate-200 hover:border-cyan-500/50"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh
        </button>
      </div>
      {err && <p className="text-rose-400">{err}</p>}
      <div className="overflow-auto">
        <table className="w-full text-left text-[11px]">
          <thead className="border-b border-slate-800 text-slate-400">
            <tr>
              <th className="py-1.5 pr-3">Provider</th>
              <th className="py-1.5 pr-3">Env</th>
              <th className="py-1.5 pr-3">Market Data</th>
              <th className="py-1.5 pr-3">Historical</th>
              <th className="py-1.5 pr-3">Live</th>
              <th className="py-1.5 pr-3">Execution Capability</th>
              <th className="py-1.5 pr-3">Verified</th>
              <th className="py-1.5">Notes</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.provider_id} className="border-b border-slate-800/50">
                <td className="py-2 pr-3 font-semibold text-slate-100">{r.name}</td>
                <td className="py-2 pr-3 text-slate-300">{r.environment}</td>
                <td className="py-2 pr-3">{r.market_data ? <span className="text-emerald-400">YES</span> : <span className="text-rose-400">NO</span>}</td>
                <td className="py-2 pr-3">{r.historical_candles ? <span className="text-emerald-400">YES</span> : <span className="text-rose-400">NO</span>}</td>
                <td className="py-2 pr-3">{r.live_ticks ? <span className="text-emerald-400">YES</span> : <span className="text-rose-400">NO</span>}</td>
                <td className="py-2 pr-3"><StatusBadge status={r.execution_capability} /></td>
                <td className="py-2 pr-3">{r.verified ? <span className="text-emerald-400">YES</span> : <span className="text-slate-500">NO</span>}</td>
                <td className="py-2 text-slate-400">{r.note ?? "--"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export function IsolatedExchangePanel({ venueSlug, title }: { venueSlug: "binance-spot" | "binance-futures"; title: string }) {
  const base = getApiBaseUrl();
  const isFutures = venueSlug === "binance-futures";

  const [status, setStatus] = useState<VenueStatus | null>(null);
  const [account, setAccount] = useState<VenueAccount | null>(null);
  const [orders, setOrders] = useState<VenueOrder[]>([]);
  const [positions, setPositions] = useState<VenuePosition[]>([]);
  const [trades, setTrades] = useState<VenueTrade[]>([]);
  const [apiKey, setApiKey] = useState("");
  const [apiSecret, setApiSecret] = useState("");
  const [env, setEnv] = useState<"DISABLED" | "TESTNET" | "LIVE">("TESTNET");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    try {
      const [stR, acR, orR, trR, poR] = await Promise.all([
        fetch(`${base}/api/v1/exchange/${venueSlug}/status`, { cache: "no-store" }),
        fetch(`${base}/api/v1/exchange/${venueSlug}/account`, { cache: "no-store" }),
        fetch(`${base}/api/v1/exchange/${venueSlug}/orders?limit=50`, { cache: "no-store" }),
        fetch(`${base}/api/v1/exchange/${venueSlug}/trades?limit=50`, { cache: "no-store" }),
        isFutures ? fetch(`${base}/api/v1/exchange/${venueSlug}/positions`, { cache: "no-store" }) : Promise.resolve(null),
      ]);
      if (stR.ok) setStatus(await stR.json());
      if (acR.ok) setAccount(await acR.json());
      if (orR.ok) {
        const d = await orR.json();
        setOrders(d.orders ?? []);
      }
      if (trR.ok) {
        const d = await trR.json();
        setTrades(d.trades ?? []);
      }
      if (poR && poR.ok) {
        const d = await poR.json();
        setPositions(d.positions ?? []);
      }
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "Failed loading exchange account");
    }
  }, [base, venueSlug, isFutures]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleSave = async () => {
    if (!apiKey.trim() || !apiSecret.trim()) {
      setNotice("Enter both API key and secret.");
      return;
    }
    setBusy(true);
    try {
      const r = await fetch(`${base}/api/v1/exchange/${venueSlug}/credentials`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ api_key: apiKey.trim(), api_secret: apiSecret.trim(), environment: env }),
      });
      const d = await r.json();
      setApiKey("");
      setApiSecret("");
      if (!r.ok) throw new Error(d.detail || `HTTP ${r.status}`);
      setNotice(`Saved encrypted credentials (${d.source}, key ${d.api_key_masked}). Click Verify before execution.`);
      await loadAll();
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "Save failed");
    } finally {
      setBusy(false);
    }
  };

  const handleVerify = async () => {
    setBusy(true);
    try {
      const r = await fetch(`${base}/api/v1/exchange/${venueSlug}/verify`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ test_symbol: "BTCUSDT" }),
      });
      const d = await r.json();
      setNotice(`Verification complete: capability=${d.capability}, connected=${d.permissions?.connected}, order_test=${d.order_validation_passed}. ${d.last_error ?? ""}`);
      await loadAll();
    } finally {
      setBusy(false);
    }
  };

  const handleSync = async () => {
    setBusy(true);
    try {
      const r = await fetch(`${base}/api/v1/exchange/${venueSlug}/sync`, { method: "POST" });
      const d = await r.json();
      setNotice(`Synced: open_orders=${d.open_orders_count}, positions=${d.positions_count}, trades=${d.trades_synced}.`);
      await loadAll();
    } finally {
      setBusy(false);
    }
  };

  const handleReconcile = async () => {
    setBusy(true);
    try {
      const r = await fetch(`${base}/api/v1/exchange/${venueSlug}/reconcile`, { method: "POST" });
      const d = await r.json();
      setNotice(`Reconciliation: status=${d.status}, discrepancies=${(d.discrepancies ?? []).length}. ${d.error ?? ""}`);
      await loadAll();
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async () => {
    setBusy(true);
    try {
      await fetch(`${base}/api/v1/exchange/${venueSlug}/credentials`, { method: "DELETE" });
      setNotice("Credentials removed from encrypted local vault.");
      await loadAll();
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4 font-mono text-xs">
      {/* Header & Isolated Account Status */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded border border-slate-800 bg-[#0d131f] p-4">
        <div>
          <h2 className="text-sm font-bold text-cyan-300">{title} (Isolated Account)</h2>
          <p className="mt-1 text-[11px] text-slate-400">
            Env: <strong className="text-slate-200">{status?.environment ?? "DISABLED"}</strong> · Source:{" "}
            <strong className="text-slate-200">{status?.credential_source ?? "NONE"}</strong> · Key:{" "}
            <strong className="text-slate-200">{status?.api_key_masked || "Not Configured"}</strong> · Order Test:{" "}
            <strong className={status?.order_validation_passed ? "text-emerald-400" : "text-slate-500"}>
              {status?.order_validation_passed ? "PASSED" : "PENDING"}
            </strong>
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <StatusBadge status={status?.capability ?? "DATA_ONLY"} />
          <button type="button" disabled={busy} onClick={() => void handleVerify()} className="inline-flex items-center gap-1 rounded border border-cyan-500/40 bg-cyan-500/10 px-2.5 py-1 text-cyan-200 hover:bg-cyan-500/20 disabled:opacity-50">
            <ShieldCheck className="h-3.5 w-3.5" /> Verify
          </button>
          <button type="button" disabled={busy} onClick={() => void handleSync()} className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-900 px-2.5 py-1 text-slate-200 hover:border-cyan-500/50 disabled:opacity-50">
            <RefreshCw className="h-3.5 w-3.5" /> Sync
          </button>
          <button type="button" disabled={busy} onClick={() => void handleReconcile()} className="rounded border border-slate-700 bg-slate-900 px-2.5 py-1 text-slate-200 hover:border-cyan-500/50 disabled:opacity-50">
            Reconcile
          </button>
        </div>
      </div>

      {notice && (
        <div className="rounded border border-cyan-500/30 bg-cyan-500/10 px-3 py-2 text-[11px] text-cyan-100">
          {notice}
        </div>
      )}

      {/* Account Metrics (Never combined with MT5 or other Binance venue) */}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5 tabular-nums">
        <div className="rounded border border-slate-800 bg-[#0d131f] p-3">
          <span className="text-[10px] text-slate-400">{isFutures ? "WALLET BALANCE" : "TOTAL BALANCE"}</span>
          <p className="mt-1 text-lg font-bold text-slate-100">
            {account?.total_balance != null ? `${account.total_balance.toFixed(4)} ${account.currency}` : "NOT CONFIGURED"}
          </p>
        </div>
        <div className="rounded border border-slate-800 bg-[#0d131f] p-3">
          <span className="text-[10px] text-slate-400">{isFutures ? "AVAILABLE MARGIN" : "AVAILABLE BALANCE"}</span>
          <p className="mt-1 text-lg font-bold text-emerald-400">
            {account?.available_balance != null ? `${account.available_balance.toFixed(4)} ${account.currency}` : "--"}
          </p>
        </div>
        <div className="rounded border border-slate-800 bg-[#0d131f] p-3">
          <span className="text-[10px] text-slate-400">{isFutures ? "UNREALIZED / REALIZED P&L" : "FIFO REALIZED P&L"}</span>
          <p className="mt-1 text-sm font-bold text-cyan-300">
            {isFutures
              ? `${account?.unrealized_pnl != null ? account.unrealized_pnl.toFixed(4) : "--"} / ${account?.realized_pnl_total != null ? account.realized_pnl_total.toFixed(4) : "--"}`
              : `${account?.realized_pnl_total != null ? account.realized_pnl_total.toFixed(4) : "--"}`}
          </p>
        </div>
        <div className="rounded border border-slate-800 bg-[#0d131f] p-3">
          <span className="text-[10px] text-slate-400">{isFutures ? "COMMISSION / FUNDING" : "FEES"}</span>
          <p className="mt-1 text-sm font-bold text-amber-300">
            {isFutures
              ? `${account?.fees_total != null ? account.fees_total.toFixed(4) : "--"} / ${account?.funding_fees_total != null ? account.funding_fees_total.toFixed(4) : "--"}`
              : `${account?.fees_total != null ? account.fees_total.toFixed(4) : "--"}`}
          </p>
        </div>
        <div className="rounded border border-slate-800 bg-[#0d131f] p-3">
          <span className="text-[10px] text-slate-400">{isFutures ? "POSITION MODE / OPEN" : "OPEN ORDERS / TRADES"}</span>
          <p className="mt-1 text-sm font-bold text-slate-200">
            {isFutures
              ? `${account?.position_mode ?? "--"} / ${positions.length} pos`
              : `${orders.length} ord / ${trades.length} trd`}
          </p>
        </div>
      </div>

      {/* Secure Local Credential Form (DPAPI Encrypted, Secrets Never Returned) */}
      <div className="rounded border border-slate-800 bg-[#0d131f] p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="flex items-center gap-1.5 font-semibold text-slate-200">
            <KeyRound className="h-3.5 w-3.5 text-cyan-400" /> Local Encrypted API Credentials (DPAPI Vault)
          </h3>
          {status?.permissions.configured && status.credential_source !== "ENV" && (
            <button type="button" disabled={busy} onClick={() => void handleDelete()} className="inline-flex items-center gap-1 rounded border border-rose-500/40 bg-rose-500/10 px-2 py-0.5 text-[10px] text-rose-300 hover:bg-rose-500/20">
              <Trash2 className="h-3 w-3" /> Remove Keys
            </button>
          )}
        </div>
        <p className="mt-1 text-[10px] text-amber-300">
          Security: Never grant withdrawal permissions. Start with TESTNET or read-only LIVE keys. Secrets are stored encrypted locally (Windows DPAPI) and are never echoed back or logged.
        </p>
        <div className="mt-3 grid gap-2 sm:grid-cols-4">
          <input
            type="password"
            value={apiKey}
            onChange={(e) => setApiKey(e.target.value)}
            placeholder="API Key (stored encrypted)"
            className="rounded border border-slate-700 bg-[#090d16] px-2.5 py-1.5 text-xs text-slate-100"
          />
          <input
            type="password"
            value={apiSecret}
            onChange={(e) => setApiSecret(e.target.value)}
            placeholder="API Secret (never returned)"
            className="rounded border border-slate-700 bg-[#090d16] px-2.5 py-1.5 text-xs text-slate-100"
          />
          <select
            value={env}
            onChange={(e) => setEnv(e.target.value as "DISABLED" | "TESTNET" | "LIVE")}
            className="rounded border border-slate-700 bg-[#090d16] px-2.5 py-1.5 text-xs text-slate-200"
          >
            <option value="TESTNET">TESTNET (Recommended)</option>
            <option value="DISABLED">DISABLED</option>
            <option value="LIVE">LIVE (Locked Until Authorized)</option>
          </select>
          <button
            type="button"
            disabled={busy}
            onClick={() => void handleSave()}
            className="rounded border border-cyan-500/40 bg-cyan-500/15 px-3 py-1.5 text-xs font-semibold text-cyan-200 hover:bg-cyan-500/25 disabled:opacity-50"
          >
            Save Encrypted
          </button>
        </div>
      </div>

      {/* Balances & Positions */}
      {isFutures ? (
        <div className="rounded border border-slate-800 bg-[#0d131f] p-4">
          <h3 className="font-semibold text-slate-200">Open Futures Positions ({positions.length})</h3>
          {positions.length === 0 ? (
            <p className="mt-2 text-slate-500">No open Futures positions synced.</p>
          ) : (
            <table className="mt-2 w-full text-left text-[11px]">
              <thead className="border-b border-slate-800 text-slate-400">
                <tr><th>Symbol</th><th>Dir</th><th>Qty</th><th>Entry</th><th>Mark</th><th>Lev</th><th>Liq</th><th>uPnL</th></tr>
              </thead>
              <tbody>
                {positions.map((p) => (
                  <tr key={`${p.symbol}-${p.position_side}`} className="border-b border-slate-800/40">
                    <td className="py-1 font-bold text-slate-100">{p.symbol}</td>
                    <td className="py-1">{p.direction}</td>
                    <td className="py-1">{p.quantity}</td>
                    <td className="py-1">{p.entry_price}</td>
                    <td className="py-1">{p.mark_price}</td>
                    <td className="py-1">{p.leverage}x</td>
                    <td className="py-1">{p.liquidation_price ?? "--"}</td>
                    <td className={`py-1 ${p.unrealized_pnl >= 0 ? "text-emerald-400" : "text-rose-400"}`}>{p.unrealized_pnl.toFixed(4)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      ) : (
        <div className="rounded border border-slate-800 bg-[#0d131f] p-4">
          <h3 className="font-semibold text-slate-200">Spot Asset Balances ({account?.balances?.length ?? 0})</h3>
          {(account?.balances?.length ?? 0) === 0 ? (
            <p className="mt-2 text-slate-500">{account?.error ?? "No Spot balances synced (configure credentials above)."}</p>
          ) : (
            <table className="mt-2 w-full text-left text-[11px]">
              <thead className="border-b border-slate-800 text-slate-400">
                <tr><th>Asset</th><th>Free</th><th>Locked</th><th>Total</th></tr>
              </thead>
              <tbody>
                {account?.balances.map((b) => (
                  <tr key={b.asset} className="border-b border-slate-800/40">
                    <td className="py-1 font-bold text-slate-100">{b.asset}</td>
                    <td className="py-1">{b.free}</td>
                    <td className="py-1">{b.locked}</td>
                    <td className="py-1">{b.total}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}

      {/* Orders & Executed Trades */}
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="rounded border border-slate-800 bg-[#0d131f] p-4">
          <h3 className="font-semibold text-slate-200">Orders ({orders.length})</h3>
          {orders.length === 0 ? (
            <p className="mt-2 text-slate-500">No orders recorded for {title}.</p>
          ) : (
            <div className="mt-2 max-h-48 overflow-auto space-y-1">
              {orders.map((o) => (
                <div key={o.internal_order_id} className="flex items-center justify-between rounded bg-[#090d16] px-2 py-1">
                  <span className="text-slate-100">{o.symbol} {o.side} {o.quantity} ({o.order_type})</span>
                  <StatusBadge status={o.status} />
                </div>
              ))}
            </div>
          )}
        </div>
        <div className="rounded border border-slate-800 bg-[#0d131f] p-4">
          <h3 className="font-semibold text-slate-200">Executed Trades ({trades.length})</h3>
          {trades.length === 0 ? (
            <p className="mt-2 text-slate-500">No executed trades synced for {title}.</p>
          ) : (
            <div className="mt-2 max-h-48 overflow-auto space-y-1">
              {trades.map((t) => (
                <div key={t.trade_id} className="flex items-center justify-between rounded bg-[#090d16] px-2 py-1 text-[11px]">
                  <span className="text-slate-200">{t.symbol} {t.side} {t.quantity} @ {t.price}</span>
                  <span className="text-slate-400">fee {t.commission} {t.commission_asset}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
