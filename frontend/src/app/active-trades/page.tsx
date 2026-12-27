"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Activity, Bell, CheckCircle2, LineChart, ShieldAlert, XCircle } from "lucide-react";
import { ReadyOpportunitySearchBar } from "@/components/ReadyOpportunitySearchBar";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

interface MonitoredMarket {
  symbol: string;
  timeframe: string;
  readiness_state: string;
  direction?: string | null;
  current_price?: number | null;
  entry_zone_low?: number | null;
  distance_to_entry_pct?: number | null;
  trade_win_prob_pct?: number | null;
  experimental_win_prob_pct?: number | null;
  net_rr?: number | null;
  blocking_reason?: string | null;
  last_eval_at_utc?: string | null;
}

interface ManualPosition {
  position_id: string;
  symbol: string;
  direction: string;
  entry_price: number;
  remaining_qty: number;
  leverage: number;
  stop_loss?: number | null;
  take_profit_1?: number | null;
  last_mark_price?: number | null;
  estimated_floating_pnl_usdt?: number | null;
  realized_net_pnl_usdt?: number | null;
  status: string;
  source: string;
  entry_time_utc: string;
}

interface ReadinessNotif {
  event_id: string;
  symbol: string;
  event_type: string;
  priority: string;
  message_text: string;
  acknowledged: number;
  created_at_utc: string;
}

export default function ActiveTradesPage() {
  const [monitors, setMonitors] = useState<MonitoredMarket[]>([]);
  const [positions, setPositions] = useState<ManualPosition[]>([]);
  const [notifs, setNotifs] = useState<ReadinessNotif[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [confirmForm, setConfirmForm] = useState({
    symbol: "BTCUSDT",
    direction: "LONG",
    entry_price: "",
    quantity: "",
    leverage: "5",
    stop_loss: "",
    take_profit_1: "",
  });

  const refresh = useCallback(async () => {
    try {
      const [mR, pR, nR] = await Promise.all([
        fetch(`${API_BASE}/api/v1/readiness/monitors`),
        fetch(`${API_BASE}/api/v1/readiness/positions`),
        fetch(`${API_BASE}/api/v1/readiness/notifications?limit=20`),
      ]);
      if (mR.ok) setMonitors((await mR.json()).monitors ?? []);
      if (pR.ok) setPositions((await pR.json()).positions ?? []);
      if (nR.ok) setNotifs((await nR.json()).notifications ?? []);
      setErr(null);
    } catch (e) {
      setErr(String(e));
    }
  }, []);

  useEffect(() => {
    refresh();
    const id = setInterval(refresh, 15000);
    return () => clearInterval(id);
  }, [refresh]);

  async function stopMon(symbol: string) {
    await fetch(`${API_BASE}/api/v1/readiness/monitor/stop`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ symbol }),
    });
    refresh();
  }

  async function confirmTrade(e: React.FormEvent) {
    e.preventDefault();
    const res = await fetch(`${API_BASE}/api/v1/readiness/positions/confirm`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        symbol: confirmForm.symbol.toUpperCase(),
        direction: confirmForm.direction,
        entry_price: Number(confirmForm.entry_price),
        quantity: Number(confirmForm.quantity),
        leverage: Number(confirmForm.leverage || "1"),
        stop_loss: confirmForm.stop_loss ? Number(confirmForm.stop_loss) : null,
        take_profit_1: confirmForm.take_profit_1 ? Number(confirmForm.take_profit_1) : null,
      }),
    });
    if (res.ok) {
      setConfirmForm({ ...confirmForm, entry_price: "", quantity: "", stop_loss: "", take_profit_1: "" });
      refresh();
    } else {
      setErr("Please enter valid positive entry price and quantity.");
    }
  }

  async function closePos(pos: ManualPosition) {
    const px = pos.last_mark_price ?? pos.entry_price;
    await fetch(`${API_BASE}/api/v1/readiness/positions/${pos.position_id}/close`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ exit_price: px, exit_reason: "USER_CONFIRMED_CLOSE" }),
    });
    refresh();
  }

  async function ackNotif(eventId: string) {
    await fetch(`${API_BASE}/api/v1/readiness/notifications/${eventId}/ack`, { method: "POST" });
    refresh();
  }

  return (
    <div className="space-y-6 p-6 text-[#f1f5ff]">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">My Active Trades &amp; Monitored Markets</h1>
          <p className="text-sm text-[#94a3b8]">
            Persistent readiness monitoring, manually confirmed positions (estimated P&amp;L), and MOTI alerts. No auto execution.
          </p>
        </div>
        <button
          onClick={refresh}
          className="rounded-lg border border-[#00e5ff]/40 bg-[#00e5ff]/10 px-3.5 py-2 text-xs font-semibold text-[#00e5ff] hover:bg-[#00e5ff]/20"
        >
          Refresh Live State
        </button>
      </div>

      {err ? (
        <div className="rounded-xl border border-[#ff476f]/40 bg-[#ff476f]/10 p-3 text-xs text-[#ff476f]">{err}</div>
      ) : null}

      <ReadyOpportunitySearchBar />

      {/* Monitored Markets */}
      <section className="rounded-2xl border border-[#293a55] bg-[#141e32] p-5">
        <h2 className="flex items-center gap-2 text-base font-bold">
          <Activity className="h-4 w-4 text-[#00e5ff]" />
          Monitored Markets ({monitors.length})
        </h2>
        {monitors.length === 0 ? (
          <p className="mt-3 text-sm text-[#94a3b8]">
            No markets monitored yet. Click <strong>MONITOR THIS MARKET</strong> on any signal card or chart.
          </p>
        ) : (
          <div className="mt-3 grid gap-3 md:grid-cols-2">
            {monitors.map((m) => (
              <div key={m.symbol} className="rounded-xl border border-[#293a55] bg-[#0e1525] p-4">
                <div className="flex items-center justify-between">
                  <span className="text-lg font-bold">{m.symbol} <span className="text-xs text-[#94a3b8]">{m.timeframe}</span></span>
                  <span className="rounded-md border border-[#3b82f6]/50 bg-[#3b82f6]/15 px-2 py-0.5 text-[11px] font-semibold text-[#00e5ff]">
                    {m.readiness_state}
                  </span>
                </div>
                <div className="mt-2 grid grid-cols-3 gap-2 text-xs text-[#94a3b8]">
                  <div>Price: <strong className="text-[#f1f5ff]">{m.current_price ?? "—"}</strong></div>
                  <div>Dist: <strong className="text-[#f1f5ff]">{m.distance_to_entry_pct != null ? `${m.distance_to_entry_pct}%` : "—"}</strong></div>
                  <div>Net R:R: <strong className="text-[#f1f5ff]">{m.net_rr != null ? `1:${m.net_rr}` : "—"}</strong></div>
                </div>
                <p className="mt-2 text-xs text-[#ffb020]">{m.blocking_reason}</p>
                <div className="mt-3 flex gap-2">
                  <Link href={`/charts?symbol=${encodeURIComponent(m.symbol)}`} className="inline-flex items-center gap-1 rounded-lg border border-[#293a55] bg-[#19263d] px-2.5 py-1 text-xs text-[#00e5ff]">
                    <LineChart className="h-3.5 w-3.5" /> View Chart
                  </Link>
                  <button onClick={() => stopMon(m.symbol)} className="inline-flex items-center gap-1 rounded-lg border border-[#ff476f]/40 bg-[#ff476f]/10 px-2.5 py-1 text-xs text-[#ff476f]">
                    <XCircle className="h-3.5 w-3.5" /> Stop Monitoring
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Confirm External Trade Form */}
      <section className="rounded-2xl border border-[#293a55] bg-[#141e32] p-5">
        <h2 className="text-base font-bold">I Have Taken This Trade (Record Manual Execution)</h2>
        <p className="mt-0.5 text-xs text-[#94a3b8]">
          Recorded as <code className="text-[#00e5ff]">MANUAL_USER_CONFIRMED</code>. Never assumes a proposed order filled.
        </p>
        <form onSubmit={confirmTrade} className="mt-3 grid grid-cols-2 gap-3 md:grid-cols-4">
          <input value={confirmForm.symbol} onChange={(e) => setConfirmForm({ ...confirmForm, symbol: e.target.value })} placeholder="Symbol" className="rounded-lg border border-[#293a55] bg-[#0e1525] px-3 py-2 text-xs" />
          <select value={confirmForm.direction} onChange={(e) => setConfirmForm({ ...confirmForm, direction: e.target.value })} className="rounded-lg border border-[#293a55] bg-[#0e1525] px-3 py-2 text-xs">
            <option value="LONG">LONG</option>
            <option value="SHORT">SHORT</option>
          </select>
          <input value={confirmForm.entry_price} onChange={(e) => setConfirmForm({ ...confirmForm, entry_price: e.target.value })} placeholder="Actual Entry Price" type="number" step="any" required className="rounded-lg border border-[#293a55] bg-[#0e1525] px-3 py-2 text-xs" />
          <input value={confirmForm.quantity} onChange={(e) => setConfirmForm({ ...confirmForm, quantity: e.target.value })} placeholder="Filled Quantity" type="number" step="any" required className="rounded-lg border border-[#293a55] bg-[#0e1525] px-3 py-2 text-xs" />
          <input value={confirmForm.leverage} onChange={(e) => setConfirmForm({ ...confirmForm, leverage: e.target.value })} placeholder="Leverage" type="number" step="any" className="rounded-lg border border-[#293a55] bg-[#0e1525] px-3 py-2 text-xs" />
          <input value={confirmForm.stop_loss} onChange={(e) => setConfirmForm({ ...confirmForm, stop_loss: e.target.value })} placeholder="Stop Loss" type="number" step="any" className="rounded-lg border border-[#293a55] bg-[#0e1525] px-3 py-2 text-xs" />
          <input value={confirmForm.take_profit_1} onChange={(e) => setConfirmForm({ ...confirmForm, take_profit_1: e.target.value })} placeholder="Take Profit" type="number" step="any" className="rounded-lg border border-[#293a55] bg-[#0e1525] px-3 py-2 text-xs" />
          <button type="submit" className="rounded-lg border border-[#00e5a0]/50 bg-[#00e5a0]/15 px-3 py-2 text-xs font-bold text-[#00e5a0] hover:bg-[#00e5a0]/25">
            Confirm Trade Taken
          </button>
        </form>
      </section>

      {/* Open & Closed Positions */}
      <section className="rounded-2xl border border-[#293a55] bg-[#141e32] p-5">
        <h2 className="text-base font-bold">Confirmed Positions ({positions.length})</h2>
        {positions.length === 0 ? (
          <p className="mt-2 text-sm text-[#94a3b8]">No manually confirmed positions recorded yet.</p>
        ) : (
          <div className="mt-3 space-y-2.5">
            {positions.map((p) => (
              <div key={p.position_id} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#293a55] bg-[#0e1525] p-3.5 text-xs">
                <div>
                  <span className="text-sm font-bold">{p.symbol} {p.direction}</span>{" "}
                  <span className="rounded border border-[#293a55] bg-[#19263d] px-1.5 py-0.5 text-[10px] text-[#94a3b8]">{p.source}</span>{" "}
                  <span className="rounded border border-[#293a55] px-1.5 py-0.5 text-[10px]">{p.status}</span>
                  <div className="mt-1 text-[#94a3b8]">
                    Entry: <strong className="text-[#f1f5ff]">{p.entry_price}</strong> | Qty: <strong className="text-[#f1f5ff]">{p.remaining_qty}</strong> | Mark: <strong className="text-[#f1f5ff]">{p.last_mark_price ?? "—"}</strong>
                  </div>
                </div>
                <div className="flex items-center gap-3">
                  <div className="text-right">
                    <div className="text-[10px] text-[#94a3b8]">{p.status === "OPEN" ? "Est. Floating P&L" : "Realized Net P&L"}</div>
                    <div className={`font-mono text-sm font-bold ${(p.status === "OPEN" ? (p.estimated_floating_pnl_usdt ?? 0) : (p.realized_net_pnl_usdt ?? 0)) >= 0 ? "text-[#00e5a0]" : "text-[#ff476f]"}`}>
                      {p.status === "OPEN"
                        ? (p.estimated_floating_pnl_usdt != null ? `${p.estimated_floating_pnl_usdt >= 0 ? "+" : ""}${p.estimated_floating_pnl_usdt.toFixed(4)} USDT` : "—")
                        : `${(p.realized_net_pnl_usdt ?? 0) >= 0 ? "+" : ""}${(p.realized_net_pnl_usdt ?? 0).toFixed(4)} USDT`}
                    </div>
                  </div>
                  {p.status === "OPEN" ? (
                    <button onClick={() => closePos(p)} className="rounded-lg border border-[#ffb020]/40 bg-[#ffb020]/10 px-2.5 py-1.5 font-semibold text-[#ffb020]">
                      Confirm Trade Closed
                    </button>
                  ) : null}
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Notifications */}
      <section className="rounded-2xl border border-[#293a55] bg-[#141e32] p-5">
        <h2 className="flex items-center gap-2 text-base font-bold">
          <Bell className="h-4 w-4 text-[#ffb020]" />
          Readiness &amp; MOTI Notifications ({notifs.length})
        </h2>
        <div className="mt-3 space-y-2">
          {notifs.length === 0 ? (
            <p className="text-sm text-[#94a3b8]">No notifications recorded yet.</p>
          ) : (
            notifs.map((n) => (
              <div key={n.event_id} className="flex items-center justify-between gap-3 rounded-xl border border-[#293a55] bg-[#0e1525] p-3 text-xs">
                <div>
                  <span className="font-bold text-[#00e5ff]">{n.symbol}</span> · <span className="text-[#94a3b8]">{n.event_type}</span>
                  <div className="mt-0.5 text-[#f1f5ff]">{n.message_text}</div>
                </div>
                {n.acknowledged ? (
                  <span className="inline-flex items-center gap-1 text-[#00e5a0]"><CheckCircle2 className="h-3.5 w-3.5" /> Ack</span>
                ) : (
                  <button onClick={() => ackNotif(n.event_id)} className="rounded border border-[#293a55] bg-[#19263d] px-2.5 py-1 text-[#00e5ff]">Ack</button>
                )}
              </div>
            ))
          )}
        </div>
      </section>

      <div className="flex items-center gap-2 text-[11px] text-[#94a3b8]">
        <ShieldAlert className="h-3.5 w-3.5 text-[#ffb020]" />
        Read-only shadow safety locks active: no automatic real-money execution (`execution_allowed=false`).
      </div>
    </div>
  );
}
