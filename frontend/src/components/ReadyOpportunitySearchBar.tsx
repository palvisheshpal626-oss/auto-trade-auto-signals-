"use client";

import { useCallback, useEffect, useState } from "react";
import { PauseCircle, Pin, RefreshCw, Search, SkipForward } from "lucide-react";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

interface SearchSnapshot {
  engine_version: string;
  mode: string;
  max_foreground_wait_seconds: number;
  remaining_wait_seconds: number;
  overall_state: string;
  button_label: string;
  selected_symbol: string | null;
  pinned: boolean;
  switched_reason: string | null;
  markets_scanned: number;
  qualified_count: number;
  research_ready_count: number;
  approaching_count: number;
  moti_announcement: string | null;
  eval_latency_ms: number;
}

function fmtMMSS(sec: number): string {
  const s = Math.max(0, Math.floor(sec));
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`;
}

export function ReadyOpportunitySearchBar() {
  const [snap, setSnap] = useState<SearchSnapshot | null>(null);
  const [displaySec, setDisplaySec] = useState<number>(120);
  const [busy, setBusy] = useState(false);

  const poll = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/api/v1/universal/ready-opportunities`, { cache: "no-store" });
      if (!res.ok) return;
      const data: SearchSnapshot = await res.json();
      setSnap(data);
      // Backend-controlled remaining seconds — refreshing page never resets countdown!
      setDisplaySec(data.remaining_wait_seconds);
    } catch {
      // Keep last known snapshot silently on transient network hiccup
    }
  }, []);

  useEffect(() => {
    poll();
    const pollId = setInterval(poll, 5000);
    const tickId = setInterval(() => {
      setDisplaySec((prev) => (prev > 0 ? prev - 1 : 0));
    }, 1000);
    return () => {
      clearInterval(pollId);
      clearInterval(tickId);
    };
  }, [poll]);

  async function skipMarket() {
    setBusy(true);
    try {
      const res = await fetch(`${API_BASE}/api/v1/universal/ready-opportunities/skip`, { method: "POST" });
      if (res.ok) {
        const data: SearchSnapshot = await res.json();
        setSnap(data);
        setDisplaySec(data.remaining_wait_seconds);
      }
    } finally {
      setBusy(false);
    }
  }

  async function togglePin() {
    if (!snap?.selected_symbol) return;
    setBusy(true);
    try {
      const url = snap.pinned
        ? `${API_BASE}/api/v1/universal/ready-opportunities/pin`
        : `${API_BASE}/api/v1/universal/ready-opportunities/pin?symbol=${encodeURIComponent(snap.selected_symbol)}`;
      await fetch(url, { method: "POST" });
      await poll();
    } finally {
      setBusy(false);
    }
  }

  const state = snap?.overall_state || "SEARCHING";
  const isReady = state.startsWith("READY TO TRADE");
  const isResearch = state === "RESEARCH ENTRY READY";
  const pillCls = isReady
    ? "border-[#00e5a0]/50 bg-[#00e5a0]/15 text-[#00e5a0]"
    : isResearch
      ? "border-[#00e5ff]/50 bg-[#00e5ff]/15 text-[#00e5ff]"
      : "border-[#ffb020]/50 bg-[#ffb020]/15 text-[#ffb020]";

  return (
    <div
      data-testid="ready-opportunity-search-bar"
      className="rounded-2xl border border-[#293a55] bg-gradient-to-r from-[#141e32] to-[#0e1525] p-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <span className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-extrabold ${pillCls}`}>
            {isReady ? <Search className="h-3.5 w-3.5" /> : <PauseCircle className="h-3.5 w-3.5" />}
            {snap?.button_label || "SEARCHING FOR READY TRADE"}
          </span>

          <div className="text-xs text-[#94a3b8]">
            Selected:{" "}
            <strong className="font-mono text-sm text-[#f1f5ff]">
              {snap?.selected_symbol || "Scanning…"}
            </strong>
          </div>

          <div className="rounded-lg border border-[#293a55] bg-[#0e1525] px-2.5 py-1 font-mono text-sm font-bold text-[#00e5ff] tabular-nums">
            {fmtMMSS(displaySec)}
          </div>

          <div className="text-xs text-[#94a3b8]">
            Scanned: <strong className="text-[#f1f5ff]">{snap?.markets_scanned ?? 0}</strong> · Qualified:{" "}
            <strong className="text-[#00e5a0]">{snap?.qualified_count ?? 0}</strong> · Research:{" "}
            <strong className="text-[#00e5ff]">{snap?.research_ready_count ?? 0}</strong>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {snap?.selected_symbol ? (
            <button
              type="button"
              disabled={busy}
              onClick={togglePin}
              className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1.5 text-xs font-semibold ${
                snap.pinned
                  ? "border-[#00e5ff]/60 bg-[#00e5ff]/20 text-[#00e5ff]"
                  : "border-[#293a55] bg-[#19263d] text-[#94a3b8] hover:text-[#f1f5ff]"
              }`}
            >
              <Pin className="h-3.5 w-3.5" />
              {snap.pinned ? "Pinned" : "Pin"}
            </button>
          ) : null}

          <button
            type="button"
            disabled={busy}
            onClick={skipMarket}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[#ffb020]/45 bg-[#ffb020]/10 px-3 py-1.5 text-xs font-semibold text-[#ffb020] hover:bg-[#ffb020]/20"
          >
            <SkipForward className="h-3.5 w-3.5" />
            Find Another Market
          </button>

          <button
            type="button"
            disabled={busy}
            onClick={poll}
            className="inline-flex items-center gap-1 rounded-lg border border-[#293a55] bg-[#19263d] px-2.5 py-1.5 text-xs text-[#00e5ff] hover:bg-[#19263d]/80"
          >
            <RefreshCw className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {snap?.moti_announcement ? (
        <p className="mt-2.5 text-xs text-[#94a3b8]">
          <strong className="text-[#00e5ff]">MOTI:</strong> {snap.moti_announcement}
        </p>
      ) : null}
    </div>
  );
}
