"use client";

import { useEffect, useState } from "react";
import { ChevronDown, ChevronUp, Lock, ShieldCheck, Sparkles, Wallet } from "lucide-react";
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

type AutoPlanRow = {
  symbol: string;
  eligibleSize: boolean;
  qty: string;
  margin: string;
  lossAtSl: string;
  profitAtTp: string;
  minCap: string;
  reason: string;
};

type UniverseMeta = {
  universeAnalyzed: number;
  freshCount: number;
  staleCount: number;
  capitalFeasibleCount: number;
  qualifiedCount: number;
  elapsedMs: number;
  headline: string;
};

const BALANCE_PRESETS = ["10", "25", "50", "100", "250", "500", "1000", "5000", "10000"] as const;

const CONSERVATIVE_DEFAULTS = {
  risk_per_trade_pct: "0.5",
  daily_loss_pct: "2",
  weekly_loss_pct: "5",
  portfolio_risk_pct: "3",
  max_open_positions: "2",
  max_leverage: "5",
  daily_profit_target_pct: "",
};

function SizingCalculator({ venue }: { venue: Venue }) {
  const [balance, setBalance] = useState("100");
  const [riskPct, setRiskPct] = useState("1");
  const [direction, setDirection] = useState<"LONG" | "SHORT">("LONG");
  const [symbol, setSymbol] = useState(venue === "MT5" ? "EURUSD" : "BTCUSDT");
  const [entry, setEntry] = useState(venue === "MT5" ? "1.1000" : "87000");
  const [sl, setSl] = useState(venue === "MT5" ? "1.0980" : "85260");
  const [tp1, setTp1] = useState(venue === "MT5" ? "1.1040" : "90828");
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
    <div className="space-y-3 rounded-xl border border-[#293a55] bg-[#0e1525] p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold text-[#00e5ff]">Manual Position Sizing Calculator</h3>
        <span className="text-[11px] font-medium text-[#ffb020]">PLANNING ONLY • NO ORDER</span>
      </div>
      <div className="grid gap-3 sm:grid-cols-4">
        <label className="text-xs text-[#94a3b8]">Balance<input value={balance} onChange={e => setBalance(e.target.value)} className="mt-1 block w-full rounded-lg border border-[#293a55] bg-[#080c16] px-2.5 py-1.5 font-mono text-sm text-[#f1f5ff]" /></label>
        <label className="text-xs text-[#94a3b8]">Risk %<input value={riskPct} onChange={e => setRiskPct(e.target.value)} className="mt-1 block w-full rounded-lg border border-[#293a55] bg-[#080c16] px-2.5 py-1.5 font-mono text-sm text-[#f1f5ff]" /></label>
        <label className="text-xs text-[#94a3b8]">Symbol<input value={symbol} onChange={e => setSymbol(e.target.value.toUpperCase())} className="mt-1 block w-full rounded-lg border border-[#293a55] bg-[#080c16] px-2.5 py-1.5 font-mono text-sm text-[#f1f5ff]" /></label>
        <label className="text-xs text-[#94a3b8]">Direction<select value={direction} onChange={e => setDirection(e.target.value as "LONG" | "SHORT")} className="mt-1 block w-full rounded-lg border border-[#293a55] bg-[#080c16] px-2.5 py-1.5 font-mono text-sm text-[#f1f5ff]"><option value="LONG">LONG</option><option value="SHORT">SHORT</option></select></label>
        <label className="text-xs text-[#94a3b8]">Entry<input value={entry} onChange={e => setEntry(e.target.value)} className="mt-1 block w-full rounded-lg border border-[#293a55] bg-[#080c16] px-2.5 py-1.5 font-mono text-sm text-[#f1f5ff]" /></label>
        <label className="text-xs text-[#94a3b8]">Stop Loss<input value={sl} onChange={e => setSl(e.target.value)} className="mt-1 block w-full rounded-lg border border-[#293a55] bg-[#080c16] px-2.5 py-1.5 font-mono text-sm text-[#f1f5ff]" /></label>
        <label className="text-xs text-[#94a3b8]">Take Profit 1<input value={tp1} onChange={e => setTp1(e.target.value)} className="mt-1 block w-full rounded-lg border border-[#293a55] bg-[#080c16] px-2.5 py-1.5 font-mono text-sm text-[#f1f5ff]" /></label>
        <label className="text-xs text-[#94a3b8]">Max Leverage<input value={leverage} onChange={e => setLeverage(e.target.value)} className="mt-1 block w-full rounded-lg border border-[#293a55] bg-[#080c16] px-2.5 py-1.5 font-mono text-sm text-[#f1f5ff]" /></label>
      </div>
      <button type="button" disabled={busy} onClick={calculate} className="rounded-lg border border-[#00e5ff]/40 bg-[#00e5ff]/10 px-4 py-2 text-xs font-semibold text-[#00e5ff] disabled:opacity-50">{busy ? "Calculating…" : "Calculate safe position size"}</button>
      {err && <p className="text-xs text-[#ff476f]">{err}</p>}
      {result && (
        <div className="space-y-1 rounded-lg border border-[#293a55] bg-[#080c16] p-3 font-mono text-xs">
          <p className={result.qualification_status === "PLANNING_ONLY_SIZED" ? "text-[#00e5a0]" : "text-[#ffb020]"}>Status: {result.qualification_status} | Execution Allowed: {String(result.execution_allowed)}</p>
          <p className="text-[#f1f5ff]">Qty: {result.quantity} | Notional: {result.position_notional} | Initial Margin: {result.estimated_initial_margin}</p>
          <p className="text-[#f1f5ff]">Est. SL Loss: {result.estimated_loss_at_sl} | Est. TP Profit: {result.estimated_profit_at_tp} | Net R:R: {result.net_reward_risk}</p>
          <p className="text-[#94a3b8]">Effective Risk Budget: {result.effective_risk_budget} | Min Required Capital: {result.minimum_required_capital}</p>
          {result.rejection_reasons.length > 0 && <p className="text-[#ff476f]">Reasons: {result.rejection_reasons.join(", ")}</p>}
        </div>
      )}
    </div>
  );
}

function CapitalEditor({ venue }: { venue: Venue }) {
  const defaultCurrency = venue === "BINANCE_FUTURES" ? "USDT" : "USD";
  const [form, setForm] = useState<Form>(() => ({
    currency: defaultCurrency,
    balance: "100",
    equity: "100",
    available_margin: "100",
    ...CONSERVATIVE_DEFAULTS,
  }));
  const [view, setView] = useState<ProfileView | null>(null);
  const [broker, setBroker] = useState<Broker | null>(null);
  const [busy, setBusy] = useState(true);
  const [brokerBusy, setBrokerBusy] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const [autoPlan, setAutoPlan] = useState<AutoPlanRow[] | null>(null);
  const [universeMeta, setUniverseMeta] = useState<UniverseMeta | null>(null);
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [statusMsg, setStatusMsg] = useState("");
  const [error, setError] = useState("");
  const endpoint = `${getApiBaseUrl()}/api/v1/capital/${venue}`;

  useEffect(() => {
    const controller = new AbortController();
    fetch(`${endpoint}/profile`, { cache: "no-store", signal: controller.signal })
      .then(async response => {
        if (!response.ok) throw new Error(`Could not load profile (HTTP ${response.status})`);
        const result: ProfileView = await response.json();
        if (controller.signal.aborted) return;
        setView(result);
        if (result.profile) {
          setForm(prev => ({
            ...prev,
            ...Object.fromEntries(
              Object.entries(result.profile!).map(([key, value]) => [key, value == null ? "" : String(value)]),
            ),
          }));
        }
      })
      .catch(err => {
        if (!controller.signal.aborted) setError(String(err.message));
      })
      .finally(() => {
        if (!controller.signal.aborted) setBusy(false);
      });
    return () => controller.abort();
  }, [endpoint]);

  function selectBalance(val: string) {
    setForm(f => ({
      ...f,
      currency: f.currency || defaultCurrency,
      balance: val,
      equity: val,
      available_margin: val,
    }));
    setStatusMsg("");
  }

  async function saveBalance(customBalance?: string) {
    const balStr = (customBalance ?? form.balance ?? "").trim();
    const balNum = Number(balStr);
    if (!balStr || !Number.isFinite(balNum) || balNum <= 0) {
      setError("Please enter a valid positive balance greater than 0.");
      return false;
    }
    setBusy(true);
    setError("");
    setStatusMsg("");
    try {
      const nextForm: Form = {
        ...CONSERVATIVE_DEFAULTS,
        ...form,
        currency: form.currency || defaultCurrency,
        balance: balStr,
        equity: balStr,
        available_margin: balStr,
      };
      const payload = Object.fromEntries(
        fields.map(([key]) => [key, key === "daily_profit_target_pct" && !nextForm[key] ? null : nextForm[key]]),
      );
      const response = await fetch(`${endpoint}/profile`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const result = await response.json();
      if (!response.ok) {
        throw new Error(
          Array.isArray(result.detail)
            ? result.detail.map((item: { loc: string[]; msg: string }) => `${item.loc.slice(1).join(".")}: ${item.msg}`).join("; ")
            : String(result.detail ?? "Save failed"),
        );
      }
      setView(result);
      setForm(nextForm);
      setStatusMsg(`Saved ${balStr} ${nextForm.currency} (user-declared planning profile, not broker-verified).`);
      return true;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Save failed");
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function analyzeMyCapital() {
    const balNum = Number((form.balance ?? "").trim());
    if (!Number.isFinite(balNum) || balNum <= 0) {
      setError("Enter a positive balance before running automatic capital analysis.");
      return;
    }
    setAnalyzing(true);
    setError("");
    try {
      const saved = await saveBalance(form.balance);
      if (!saved) return;
      const nextForm: Form = {
        ...CONSERVATIVE_DEFAULTS,
        ...form,
        currency: form.currency || defaultCurrency,
        balance: String(form.balance).trim(),
        equity: String(form.balance).trim(),
        available_margin: String(form.balance).trim(),
      };
      const payload = {
        ...Object.fromEntries(
          fields.map(([key]) => [key, key === "daily_profit_target_pct" && !nextForm[key] ? null : nextForm[key]]),
        ),
        max_rows: 25,
      };
      const resp = await fetch(`${getApiBaseUrl()}/api/v1/capital/analyze-universe`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const d = await resp.json();
      if (!resp.ok) {
        throw new Error(String(d.detail ?? `Universe analysis failed (HTTP ${resp.status})`));
      }
      const rows: AutoPlanRow[] = (Array.isArray(d.rows) ? d.rows : []).map((r: Record<string, unknown>) => ({
        symbol: String(r.symbol ?? ""),
        eligibleSize: r.size_status === "SIZE_FEASIBLE",
        qty: String(r.est_qty ?? "0"),
        margin: String(r.est_margin ?? "0"),
        lossAtSl: String(r.est_loss_at_sl ?? "0"),
        profitAtTp: String(r.est_profit_at_tp ?? "0"),
        minCap: String(r.min_notional ?? "—"),
        reason: String(r.reason ?? ""),
      }));
      setUniverseMeta({
        universeAnalyzed: Number(d.universe_analyzed ?? 0),
        freshCount: Number(d.fresh_count ?? 0),
        staleCount: Number(d.stale_count ?? 0),
        capitalFeasibleCount: Number(d.capital_feasible_count ?? 0),
        qualifiedCount: Number(d.economically_qualified_count ?? 0),
        elapsedMs: Number(d.elapsed_ms ?? 0),
        headline: String(d.reason ?? "WAIT — No qualified opportunity for your available capital."),
      });
      setAutoPlan(rows);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Automatic capital analysis failed");
    } finally {
      setAnalyzing(false);
    }
  }

  async function readBroker() {
    setBrokerBusy(true);
    setBroker(null);
    setError("");
    try {
      const response = await fetch(`${endpoint}/broker`, { cache: "no-store" });
      if (!response.ok) throw new Error("Could not read broker account");
      setBroker(await response.json());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Broker read failed");
    } finally {
      setBrokerBusy(false);
    }
  }

  const eligibleCount = autoPlan ? autoPlan.filter(r => r.eligibleSize).length : null;
  const maxRiskEst = Number.isFinite(Number(form.balance)) && Number(form.balance) > 0
    ? (Number(form.balance) * (Number(form.risk_per_trade_pct || "0.5") / 100)).toFixed(2)
    : "—";

  return (
    <div className="space-y-5">
      {/* Default Balance-Only Automatic Capital Intelligence Card */}
      <section className="rounded-2xl border border-[#00e5ff]/35 bg-gradient-to-br from-[#141e32] to-[#0e1525] p-6 shadow-[0_12px_36px_-14px_rgba(0,229,255,0.3)]">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="flex h-11 w-11 items-center justify-center rounded-xl border border-[#00e5ff]/40 bg-[#00e5ff]/15 text-[#00e5ff]">
              <Wallet className="h-5 w-5" />
            </div>
            <div>
              <h2 className="text-xl font-bold text-[#f1f5ff]">Automatic AI Capital Management</h2>
              <p className="text-sm text-[#94a3b8]">Enter only your total available balance — AI handles risk sizing and feasibility.</p>
            </div>
          </div>
          <span className="inline-flex items-center gap-1.5 rounded-lg border border-[#00e5a0]/40 bg-[#00e5a0]/10 px-3 py-1.5 text-xs font-semibold text-[#00e5a0]">
            <ShieldCheck className="h-4 w-4" />
            ACTIVE • Planning Only
          </span>
        </div>

        <div className="mt-5 grid gap-5 lg:grid-cols-[1.5fr_1fr]">
          <div className="space-y-4">
            <label className="block">
              <span className="text-sm font-medium text-[#f1f5ff]">Total Available Trading Balance ({form.currency || defaultCurrency})</span>
              <input
                type="number"
                step="any"
                min="0"
                disabled={busy || analyzing}
                value={form.balance ?? ""}
                onChange={e => selectBalance(e.target.value)}
                placeholder="Enter balance, e.g. 100"
                data-testid="capital-balance-input"
                className="mt-2 block w-full rounded-xl border border-[#293a55] bg-[#080c16] px-4 py-3 font-mono text-[28px] font-bold text-[#f1f5ff] outline-none transition-colors focus:border-[#00e5ff]"
              />
            </label>

            <div className="flex flex-wrap gap-2">
              {BALANCE_PRESETS.map(p => (
                <button
                  key={p}
                  type="button"
                  onClick={() => selectBalance(p)}
                  className={`rounded-lg border px-3 py-1.5 font-mono text-xs font-semibold transition-colors ${
                    form.balance === p
                      ? "border-[#00e5ff] bg-[#00e5ff]/20 text-[#00e5ff]"
                      : "border-[#293a55] bg-[#19263d] text-[#94a3b8] hover:border-[#00e5ff]/40 hover:text-[#f1f5ff]"
                  }`}
                >
                  {Number(p).toLocaleString()} {defaultCurrency}
                </button>
              ))}
            </div>

            <div className="flex flex-wrap gap-3 pt-1">
              <button
                type="button"
                disabled={busy || analyzing}
                onClick={() => void saveBalance()}
                data-testid="save-balance-btn"
                className="rounded-xl border border-[#293a55] bg-[#19263d] px-5 py-2.5 text-sm font-semibold text-[#f1f5ff] transition-colors hover:border-[#00e5ff]/50 disabled:opacity-50"
              >
                {busy ? "Saving…" : "Save Balance"}
              </button>
              <button
                type="button"
                disabled={busy || analyzing}
                onClick={() => void analyzeMyCapital()}
                data-testid="analyze-capital-btn"
                className="inline-flex items-center gap-2 rounded-xl border border-[#00e5ff]/50 bg-gradient-to-r from-[#00e5ff]/25 via-[#3b82f6]/25 to-[#a855f7]/25 px-5 py-2.5 text-sm font-bold text-[#f1f5ff] shadow-[0_0_20px_-6px_rgba(0,229,255,0.5)] transition-all hover:brightness-110 disabled:opacity-50"
              >
                <Sparkles className="h-4 w-4 text-[#00e5ff]" />
                {analyzing ? "Analyzing Markets…" : "Analyze My Capital"}
              </button>
            </div>
          </div>

          <div className="flex flex-col justify-between gap-3 rounded-xl border border-[#293a55] bg-[#0e1525] p-4">
            <div className="space-y-2">
              <div className="text-xs font-semibold uppercase tracking-wider text-[#94a3b8]">Auto Risk Budget ({form.risk_per_trade_pct || "0.5"}% / trade)</div>
              <div className="font-mono text-[28px] font-bold text-[#00e5ff] tabular-nums">
                {view?.risk_budget != null ? `${view.profile?.currency ?? defaultCurrency} ${view.risk_budget}` : `${defaultCurrency} ${maxRiskEst}`}
              </div>
              <p className="text-xs leading-relaxed text-[#94a3b8]">
                AI keeps max leverage capped at <strong className="text-[#f1f5ff]">{form.max_leverage || "5"}×</strong>, daily loss guard at <strong className="text-[#f1f5ff]">{form.daily_loss_pct || "2"}%</strong>, and never risks 100% of your balance.
              </p>
            </div>
            <div className="rounded-lg border border-[#ffb020]/35 bg-[#ffb020]/10 px-3 py-2 text-xs text-[#ffb020]">
              <Lock className="mr-1.5 inline h-3.5 w-3.5" />
              User-declared planning values (not broker-verified). Execution disabled.
            </div>
          </div>
        </div>

        {error && <p role="alert" className="mt-4 rounded-xl border border-[#ff476f]/50 bg-[#ff476f]/10 p-3 text-sm text-[#ff476f]">{error}</p>}
        {statusMsg && <p className="mt-4 rounded-xl border border-[#00e5a0]/40 bg-[#00e5a0]/10 p-3 text-sm text-[#00e5a0]">{statusMsg}</p>}
      </section>

      {/* Automatic Capital Analysis Results */}
      {autoPlan && (
        <section className="space-y-3 rounded-2xl border border-[#293a55] bg-[#141e32] p-5">
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#ffb020]/40 bg-[#ffb020]/10 px-4 py-3">
            <div>
              <div className="text-base font-bold text-[#ffb020]">{universeMeta?.headline ?? "WAIT — No qualified opportunity for your available capital."}</div>
              <div className="text-xs text-[#f1f5ff]/80">
                Universe scanned: <strong>{universeMeta?.universeAnalyzed ?? autoPlan.length}</strong> symbols (fresh: <strong>{universeMeta?.freshCount ?? 0}</strong>, stale: <strong>{universeMeta?.staleCount ?? 0}</strong>) • Size-feasible for {form.balance} {form.currency || defaultCurrency}: <strong>{universeMeta?.capitalFeasibleCount ?? eligibleCount}</strong> • Economically qualified: <strong>{universeMeta?.qualifiedCount ?? 0}</strong> • <strong>{universeMeta?.elapsedMs ?? 0} ms</strong> (showing top {autoPlan.length} by liquidity).
              </div>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="terminal-table text-left text-xs">
              <thead>
                <tr>
                  <th className="px-3 py-2">Instrument</th>
                  <th className="px-3 py-2">Size Status</th>
                  <th className="px-3 py-2">Qty</th>
                  <th className="px-3 py-2">Est. Margin</th>
                  <th className="px-3 py-2">Max SL Loss</th>
                  <th className="px-3 py-2">Est. TP Gain</th>
                  <th className="px-3 py-2">Note</th>
                </tr>
              </thead>
              <tbody>
                {autoPlan.map(r => (
                  <tr key={r.symbol}>
                    <td className="px-3 py-2.5 font-semibold text-[#f1f5ff]">{r.symbol}</td>
                    <td className="px-3 py-2.5">
                      <span className={`rounded px-2 py-0.5 text-[11px] font-semibold ${r.eligibleSize ? "bg-[#00e5a0]/15 text-[#00e5a0]" : "bg-[#ffb020]/15 text-[#ffb020]"}`}>
                        {r.eligibleSize ? "SIZE OK" : "CAPITAL_INSUFFICIENT"}
                      </span>
                    </td>
                    <td className="px-3 py-2.5 font-mono text-[#f1f5ff]">{r.qty}</td>
                    <td className="px-3 py-2.5 font-mono text-[#f1f5ff]">{r.margin}</td>
                    <td className="px-3 py-2.5 font-mono text-[#ff476f]">{r.lossAtSl}</td>
                    <td className="px-3 py-2.5 font-mono text-[#00e5a0]">{r.profitAtTp}</td>
                    <td className="px-3 py-2.5 text-[#94a3b8]">{r.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* Collapsed-by-default Advanced Settings (preserves 100% of manual backend fields & broker reader) */}
      <section className="rounded-2xl border border-[#293a55] bg-[#141e32] p-4">
        <button
          type="button"
          onClick={() => setShowAdvanced(v => !v)}
          className="flex w-full items-center justify-between text-left"
        >
          <span className="text-sm font-semibold text-[#94a3b8]">Advanced Settings (Manual Risk Limits, Broker Read-Only &amp; Calculator)</span>
          {showAdvanced ? <ChevronUp className="h-4 w-4 text-[#00e5ff]" /> : <ChevronDown className="h-4 w-4 text-[#00e5ff]" />}
        </button>

        {showAdvanced && (
          <div className="mt-4 space-y-4 border-t border-[#293a55] pt-4">
            <div className="rounded-xl border border-[#293a55] bg-[#0e1525] p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-sm font-semibold text-[#00e5ff]">Connected broker account • read only</h3>
                <button type="button" disabled={brokerBusy} onClick={readBroker} className="rounded-lg border border-[#293a55] px-3 py-1.5 text-xs text-[#00e5ff] disabled:opacity-50">{brokerBusy ? "Reading…" : "Read connected account"}</button>
              </div>
              {broker?.status === "CONNECTED" ? (
                <div className="mt-2 space-y-1 text-xs text-[#94a3b8]">
                  <p>{broker.environment} • {broker.currency} • observed {broker.observed_at_utc}</p>
                  <p>Balance: {broker.balance} • Equity: {broker.equity} • Available margin: {broker.available_margin}</p>
                </div>
              ) : (
                <p className="mt-2 text-xs text-[#94a3b8]">{broker ? "Broker account unavailable." : "Kept separate from your manual crypto trading balance."}</p>
              )}
            </div>

            <form
              onSubmit={e => {
                e.preventDefault();
                void saveBalance();
              }}
              className="rounded-xl border border-[#293a55] bg-[#0e1525] p-4"
            >
              <h3 className="mb-3 text-sm font-semibold text-[#00e5ff]">Manual risk parameter overrides</h3>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {fields.map(([key, label, type]) => (
                  <label key={key} className="space-y-1 text-xs text-[#94a3b8]">
                    <span>{label}</span>
                    <input
                      type={type}
                      step={type === "number" ? (key === "max_open_positions" || key === "max_leverage" ? "1" : "any") : undefined}
                      required={key !== "daily_profit_target_pct"}
                      disabled={busy}
                      value={form[key] ?? ""}
                      onChange={e => setForm(f => ({ ...f, [key]: key === "currency" ? e.target.value.toUpperCase() : e.target.value }))}
                      className="block w-full rounded-lg border border-[#293a55] bg-[#080c16] px-3 py-2 font-mono text-sm text-[#f1f5ff]"
                    />
                  </label>
                ))}
              </div>
              <button disabled={busy} type="submit" className="mt-4 rounded-lg border border-[#00e5ff]/40 bg-[#00e5ff]/10 px-4 py-2 text-xs font-semibold text-[#00e5ff] disabled:opacity-50">Save Advanced Overrides</button>
            </form>

            <SizingCalculator key={`calc-${venue}`} venue={venue} />
          </div>
        )}
      </section>
    </div>
  );
}

export default function CapitalPage() {
  const { data, error } = useSystemStatus();
  const [venue, setVenue] = useState<Venue>("BINANCE_FUTURES");
  return (
    <TerminalShell statusData={data} backendError={error}>
      <div className="space-y-5">
        <div className="flex flex-wrap items-end justify-between gap-3 border-b border-[#293a55] pb-4">
          <div>
            <h1 className="text-[28px] font-bold tracking-tight text-[#f1f5ff]">My Trading Capital</h1>
            <p className="mt-1 text-sm text-[#94a3b8]">Simple balance-only planning with automatic AI risk sizing. Separate from MT5 demo.</p>
          </div>
          <div className="flex gap-2">
            {(["BINANCE_FUTURES", "MT5"] as const).map(v => (
              <button
                key={v}
                type="button"
                onClick={() => setVenue(v)}
                className={`rounded-lg border px-4 py-2 text-xs font-semibold transition-colors ${
                  v === venue
                    ? "border-[#00e5ff]/60 bg-[#00e5ff]/15 text-[#00e5ff]"
                    : "border-[#293a55] bg-[#141e32] text-[#94a3b8] hover:text-[#f1f5ff]"
                }`}
              >
                {v === "MT5" ? "MT5" : "Binance Futures"}
              </button>
            ))}
          </div>
        </div>
        <CapitalEditor key={venue} venue={venue} />
      </div>
    </TerminalShell>
  );
}
