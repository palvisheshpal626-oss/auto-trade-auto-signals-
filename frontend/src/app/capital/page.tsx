"use client";

import { useEffect, useState } from "react";
import { TerminalShell } from "@/components/TerminalShell";
import { getApiBaseUrl } from "@/lib/api";
import { useSystemStatus } from "@/lib/useSystemStatus";

const fields = [
  ["currency", "Account currency", "text"],
  ["balance", "Account balance", "number"],
  ["equity", "Current equity", "number"],
  ["available_margin", "Available margin", "number"],
  ["risk_per_trade_pct", "Maximum risk per trade (%)", "number"],
  ["daily_loss_pct", "Daily loss limit (%)", "number"],
  ["weekly_loss_pct", "Weekly loss limit (%)", "number"],
  ["portfolio_risk_pct", "Portfolio risk limit (%)", "number"],
  ["max_open_positions", "Maximum open positions", "number"],
  ["max_leverage", "Maximum leverage", "number"],
  ["daily_profit_target_pct", "Daily profit target (%) — optional", "number"],
] as const;

type Venue = "BINANCE_FUTURES" | "MT5";
type Form = Record<string, string>;
type ProfileView = {
  venue: Venue;
  profile: Record<string, string | number | null> | null;
  updated_at_utc: string | null;
  status: string;
  risk_budget: string | null;
  effective_limits: Record<string, string> | null;
};
type Broker = { status: string; balance?: number; equity?: number; available_margin?: number; currency?: string; environment?: string; observed_at_utc?: string };
type SizingResult = {
  qualification_status: string;
  quantity: string;
  position_notional: string;
  estimated_initial_margin: string;
  estimated_loss_at_sl: string;
  estimated_profit_at_tp: string;
  minimum_required_capital: string;
  net_reward_risk: number;
  effective_risk_budget: string;
  drawdown_throttle: string;
  rejection_reasons: string[];
  execution_allowed: boolean;
};

const BALANCE_PRESETS = ["10", "25", "50", "100", "250", "500", "1000", "5000", "10000"] as const;

function SizingCalculator({ venue }: { venue: Venue }) {
  const [balance, setBalance] = useState("100");
  const [riskPct, setRiskPct] = useState("1");
  const [direction, setDirection] = useState<"LONG" | "SHORT">("LONG");
  const [symbol, setSymbol] = useState(venue === "MT5" ? "EURUSD" : "BTCUSDT");
  const [entry, setEntry] = useState(venue === "MT5" ? "1.1000" : "90000");
  const [sl, setSl] = useState(venue === "MT5" ? "1.0980" : "89000");
  const [tp1, setTp1] = useState(venue === "MT5" ? "1.1040" : "92200");
  const [leverage, setLeverage] = useState(venue === "MT5" ? "10" : "5");
  const [result, setResult] = useState<SizingResult | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  async function calculate() {
    setBusy(true);
    setErr("");
    try {
      const resp = await fetch(`${getApiBaseUrl()}/api/v1/capital/size-preview`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          venue,
          account_currency: venue === "MT5" ? "USD" : "USDT",
          balance,
          equity: balance,
          available_margin: balance,
          risk_per_trade_pct: riskPct,
          symbol,
          direction,
          entry_price: entry,
          stop_loss: sl,
          take_profit_1: tp1,
          max_leverage: Number(leverage) || 1,
          step_size: venue === "MT5" ? "0.01" : "0.001",
          min_qty: venue === "MT5" ? "0.01" : "0.001",
          min_notional: venue === "MT5" ? "0" : "50",
          contract_multiplier: venue === "MT5" ? "100000" : "1",
        }),
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(String(data.detail ?? `HTTP ${resp.status}`));
      setResult(data);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Sizing preview failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="rounded border border-slate-800 bg-[#0d131f] p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-semibold text-cyan-300">Personalized Position Sizing Calculator · Non-Executing</h2>
        <span className="text-[11px] font-mono text-amber-300">PLANNING ONLY · NO ORDER</span>
      </div>
      <div className="flex flex-wrap gap-1.5">
        {BALANCE_PRESETS.map(p => (
          <button key={p} type="button" onClick={() => setBalance(p)} className={`rounded border px-2 py-1 font-mono text-[11px] ${balance === p ? "border-cyan-600 bg-cyan-950 text-cyan-200" : "border-slate-700 text-slate-400"}`}>
            {p} {venue === "MT5" ? "USD" : "USDT"}
          </button>
        ))}
      </div>
      <div className="grid gap-3 sm:grid-cols-4">
        <label className="text-xs text-slate-400">Balance<input value={balance} onChange={e => setBalance(e.target.value)} className="mt-1 block w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5 font-mono text-sm text-slate-100" /></label>
        <label className="text-xs text-slate-400">Risk %<input value={riskPct} onChange={e => setRiskPct(e.target.value)} className="mt-1 block w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5 font-mono text-sm text-slate-100" /></label>
        <label className="text-xs text-slate-400">Symbol<input value={symbol} onChange={e => setSymbol(e.target.value.toUpperCase())} className="mt-1 block w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5 font-mono text-sm text-slate-100" /></label>
        <label className="text-xs text-slate-400">Direction<select value={direction} onChange={e => setDirection(e.target.value as "LONG" | "SHORT")} className="mt-1 block w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5 font-mono text-sm text-slate-100"><option value="LONG">LONG</option><option value="SHORT">SHORT</option></select></label>
        <label className="text-xs text-slate-400">Entry<input value={entry} onChange={e => setEntry(e.target.value)} className="mt-1 block w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5 font-mono text-sm text-slate-100" /></label>
        <label className="text-xs text-slate-400">Stop Loss<input value={sl} onChange={e => setSl(e.target.value)} className="mt-1 block w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5 font-mono text-sm text-slate-100" /></label>
        <label className="text-xs text-slate-400">Take Profit 1<input value={tp1} onChange={e => setTp1(e.target.value)} className="mt-1 block w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5 font-mono text-sm text-slate-100" /></label>
        <label className="text-xs text-slate-400">Max Leverage<input value={leverage} onChange={e => setLeverage(e.target.value)} className="mt-1 block w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5 font-mono text-sm text-slate-100" /></label>
      </div>
      <button type="button" disabled={busy} onClick={calculate} className="rounded border border-cyan-800 bg-cyan-950 px-4 py-2 text-xs text-cyan-200 disabled:opacity-50">{busy ? "Calculating…" : "Calculate safe position size"}</button>
      {err && <p className="text-xs text-rose-300">{err}</p>}
      {result && (
        <div className="rounded border border-slate-700 bg-slate-950/60 p-3 text-xs font-mono space-y-1">
          <p className={result.qualification_status === "PLANNING_ONLY_SIZED" ? "text-emerald-300" : "text-amber-300"}>Status: {result.qualification_status} | Execution Allowed: {String(result.execution_allowed)}</p>
          <p className="text-slate-200">Qty: {result.quantity} | Notional: {result.position_notional} | Initial Margin: {result.estimated_initial_margin}</p>
          <p className="text-slate-200">Est. SL Loss: {result.estimated_loss_at_sl} | Est. TP Profit: {result.estimated_profit_at_tp} | Net R:R: {result.net_reward_risk}</p>
          <p className="text-slate-400">Effective Risk Budget: {result.effective_risk_budget} | Min Required Capital: {result.minimum_required_capital}</p>
          {result.rejection_reasons.length > 0 && <p className="text-rose-300">Reasons: {result.rejection_reasons.join(", ")}</p>}
        </div>
      )}
    </div>
  );
}

function CapitalEditor({ venue }: { venue: Venue }) {
  const [form, setForm] = useState<Form>(() => ({currency: venue === "BINANCE_FUTURES" ? "USDT" : "USD"}));
  const [view, setView] = useState<ProfileView | null>(null);
  const [broker, setBroker] = useState<Broker | null>(null);
  const [busy, setBusy] = useState(true);
  const [brokerBusy, setBrokerBusy] = useState(false);
  const [error, setError] = useState("");
  const [dirty, setDirty] = useState(false);
  const endpoint = `${getApiBaseUrl()}/api/v1/capital/${venue}`;

  useEffect(() => {
    const controller = new AbortController();
    fetch(`${endpoint}/profile`, {cache: "no-store", signal: controller.signal})
      .then(async response => {
        if (!response.ok) throw new Error(`Could not load profile (HTTP ${response.status})`);
        const result: ProfileView = await response.json();
        if (controller.signal.aborted) return;
        setView(result);
        if (result.profile) setForm(Object.fromEntries(Object.entries(result.profile).map(([key, value]) => [key, value == null ? "" : String(value)])));
      })
      .catch(err => { if (!controller.signal.aborted) setError(String(err.message)); })
      .finally(() => { if (!controller.signal.aborted) setBusy(false); });
    return () => controller.abort();
  }, [endpoint]);

  async function save(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const payload = Object.fromEntries(fields.map(([key]) => [key, key === "daily_profit_target_pct" && !form[key] ? null : form[key]]));
      const response = await fetch(`${endpoint}/profile`, {method: "PUT", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload)});
      const result = await response.json();
      if (!response.ok) throw new Error(Array.isArray(result.detail) ? result.detail.map((item: {loc: string[]; msg: string}) => `${item.loc.slice(1).join(".")}: ${item.msg}`).join("; ") : String(result.detail ?? "Save failed"));
      setView(result);
      setDirty(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Save failed");
    } finally {
      setBusy(false);
    }
  }

  async function readBroker() {
    setBrokerBusy(true);
    setBroker(null);
    setError("");
    try {
      const response = await fetch(`${endpoint}/broker`, {cache: "no-store"});
      if (!response.ok) throw new Error("Could not read broker account");
      setBroker(await response.json());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Broker read failed");
    } finally {
      setBrokerBusy(false);
    }
  }

  return (
    <div className="space-y-4">
      <div className="rounded border border-slate-800 bg-[#0d131f] p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-cyan-300">Connected broker account · read only</h2>
          <button type="button" disabled={brokerBusy} onClick={readBroker} className="rounded border border-cyan-800 px-3 py-2 text-xs text-cyan-200 disabled:opacity-50">{brokerBusy ? "Reading…" : "Read connected account"}</button>
        </div>
        {broker?.status === "CONNECTED" ? <div className="mt-3 space-y-1 text-xs text-slate-300">
          <p>{broker.environment} · {broker.currency} · observed {broker.observed_at_utc}</p>
          <p>Balance: {broker.balance} · Equity: {broker.equity} · Available margin: {broker.available_margin}</p>
          <p className="text-slate-400">Broker values are separate from your manual profile; no automatic overwrite.</p>
          <button type="button" disabled={busy} onClick={() => {setForm(f => ({...f, currency: broker.currency ?? "", balance: String(broker.balance ?? ""), equity: String(broker.equity ?? ""), available_margin: String(broker.available_margin ?? "")})); setDirty(true);}} className="mt-2 rounded border border-slate-600 px-3 py-2">Copy values into manual draft</button>
        </div> : <p className="mt-3 text-xs text-slate-400">{broker ? "Broker account unavailable." : "Read the currently connected account when needed."}</p>}
      </div>
      {error && <p role="alert" className="rounded border border-rose-700 bg-rose-950/30 p-3 text-xs text-rose-200">{error}</p>}
      <div className="grid gap-4 lg:grid-cols-[2fr_1fr]">
        <form onSubmit={save} className="rounded border border-slate-800 bg-[#0d131f] p-4">
          <h2 className="mb-3 text-sm font-semibold text-cyan-300">Manual capital profile</h2>
          <div className="grid gap-4 sm:grid-cols-2">
            {fields.map(([key,label,type]) => <label key={key} className="space-y-1 text-xs text-slate-400">
              <span>{label}</span>
              <input type={type} step={type === "number" ? (key === "max_open_positions" || key === "max_leverage" ? "1" : "any") : undefined} required={key !== "daily_profit_target_pct"} disabled={busy} value={form[key] ?? ""} onChange={e => {setForm(f => ({...f,[key]: key === "currency" ? e.target.value.toUpperCase() : e.target.value}));setDirty(true);}} className="block w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 font-mono text-sm text-slate-100"/>
            </label>)}
          </div>
          <button disabled={busy || !dirty} type="submit" className="mt-4 rounded border border-cyan-800 bg-cyan-950 px-4 py-2 text-sm text-cyan-200 disabled:opacity-50">{busy ? "Working…" : "Save planning profile"}</button>
          <p className="mt-2 text-xs text-slate-400">Manual values are unverified. Saving this profile never enables execution or changes M18 rules.</p>
        </form>
        <aside className="rounded border border-slate-800 bg-[#0d131f] p-4 space-y-3">
          <h2 className="text-sm font-semibold text-cyan-300">Saved risk budget</h2>
          <p className="text-xs text-amber-300">{dirty ? "Unsaved changes — results reflect the last saved profile." : view?.status ?? "Loading"}</p>
          <div className="font-mono text-2xl text-slate-100">{view?.risk_budget != null ? `${view.profile?.currency} ${view.risk_budget}` : "Unavailable"}</div>
          <p className="text-xs text-slate-400">Preliminary per-trade budget before existing exposure, fees, loss limits already consumed, and instrument-specific sizing.</p>
          {view?.effective_limits && <dl className="space-y-2 text-xs">{Object.entries(view.effective_limits).map(([key,value]) => <div key={key} className="flex justify-between gap-2"><dt className="text-slate-400">{key.replaceAll("_"," ")}</dt><dd className="font-mono text-slate-100">{value}</dd></div>)}</dl>}
          <p className="text-xs text-slate-500">{view?.updated_at_utc ? `Saved: ${view.updated_at_utc}` : "No saved profile"}</p>
          <p className="text-xs font-semibold text-rose-300">EXECUTION BLOCKED · PLANNING ONLY</p>
        </aside>
      </div>
    </div>
  );
}

export default function CapitalPage() {
  const {data, error} = useSystemStatus();
  const [venue, setVenue] = useState<Venue>("BINANCE_FUTURES");
  return <TerminalShell statusData={data} backendError={error}>
    <div className="space-y-4">
      <div className="border-b border-slate-800 pb-4">
        <h1 className="text-lg font-semibold text-slate-100">My Trading Account & Capital</h1>
        <p className="mt-1 text-xs text-slate-400">Set your capital and risk limits before preparing personalized trade plans.</p>
      </div>
      <div className="flex gap-2">
        {(["BINANCE_FUTURES","MT5"] as const).map(v => <button key={v} type="button" onClick={() => setVenue(v)} className={`rounded border px-4 py-2 text-xs ${v === venue ? "border-cyan-600 text-cyan-200 bg-cyan-950" : "border-slate-800 text-slate-400"}`}>{v === "MT5" ? "MT5" : "Binance Futures"}</button>)}
      </div>
      <CapitalEditor key={venue} venue={venue}/>
      <SizingCalculator key={`calc-${venue}`} venue={venue}/>
    </div>
  </TerminalShell>;
}
