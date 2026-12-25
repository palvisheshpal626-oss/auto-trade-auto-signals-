"""Event-driven Smart Speech Queue with Deduplication, Cooldowns, and Priority Ordering."""

from __future__ import annotations

import re
from collections import deque
from datetime import UTC, datetime
from enum import IntEnum
from typing import Any

from pydantic import BaseModel, Field

from app.voice.normalizer import normalize_for_speech


class SpeechPriority(IntEnum):
    CRITICAL = 1
    HIGH = 2
    NORMAL = 3
    LOW = 4


class SpeechAnnouncement(BaseModel):
    event_id: str
    event_type: str
    category: str
    channel: str = "SYSTEM_NARRATION"  # USER_CONVERSATION | SYSTEM_NARRATION
    priority: str  # CRITICAL | HIGH | NORMAL | LOW
    symbol: str | None = None
    ticket: int | None = None
    raw_text: str
    spoken_text: str
    language: str = "HINGLISH"
    timestamp_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    delivered: bool = False
    delivery_state: str = "QUEUED"  # CREATED | QUEUED | SENT_TO_FRONTEND | PLAYING | PLAYED | SKIPPED | FAILED | CANCELLED
    delivery_error: str | None = None
    operation_status: str = "COMPLETED"
    tts_status: str = "PENDING"
    delivery_status: str = "QUEUED"
    playback_status: str = "PENDING"


class TaskActivityRecord(BaseModel):
    task_id: str
    task_type: str
    source_module: str
    action_name: str
    symbol: str | None = None
    timeframe: str | None = None
    started_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    completed_at_utc: str | None = None
    duration_ms: int | None = None
    stage: str = "STARTED"  # CREATED | STARTED | RUNNING | PROGRESS | COMPLETED | RESULT_READY | REJECTED | FAILED
    progress_pct: float | None = None
    status: str = "RUNNING"  # RUNNING | COMPLETED | REJECTED | FAILED
    operation_status: str = "RUNNING"
    result_summary: str = ""
    error_reason: str | None = None
    priority: str = "NORMAL"
    channel: str = "SYSTEM_NARRATION"
    speech_event_id: str | None = None
    speech_status: str = "NONE"
    tts_status: str = "NONE"
    delivery_status: str = "NONE"
    playback_status: str = "NONE"


class SpeechContentFilter:
    """Centralized speech-content filter preventing UI labels, raw JSON, debug logs, and unrequested chatter from entering TTS."""

    _BLOCKED_UI_LABELS = (
        "current market",
        "multi-market",
        "market regime",
        "scanner progress",
        "calibration & prob",
        "ai activity & voice transcript",
        "voice transcript",
        "dev diagnostics",
        "eligible setups",
    )
    _DEBUG_OR_META_RE = re.compile(
        r"(?i)(chunk_id=|document_name=|source_id=|retrieval_score=|payload_json|traceback \(most recent|status=200|^\s*[\{\[])"
    )

    @classmethod
    def is_allowed(
        cls,
        *,
        raw_text: str,
        channel: str,
        event_type: str,
        priority: SpeechPriority,
    ) -> tuple[bool, str | None]:
        txt = (raw_text or "").strip()
        if not txt:
            return False, "EMPTY_TEXT"
        if cls._DEBUG_OR_META_RE.search(txt):
            return False, "RAW_JSON_OR_DEBUG"
        if channel == "USER_CONVERSATION":
            return True, None
        if priority >= SpeechPriority.LOW:
            return False, "LOW_PRIORITY_LOG_ONLY"
        low = txt.lower().strip(" .:-")
        if low in cls._BLOCKED_UI_LABELS or (len(low.split()) <= 3 and any(lbl == low for lbl in cls._BLOCKED_UI_LABELS)):
            return False, "DASHBOARD_UI_LABEL"
        return True, None


class SmartSpeechQueue:
    """Anti-spam speech queue that converts verified backend state transitions into announcements."""

    def __init__(self, max_history: int = 60) -> None:
        self._seen_ids: set[str] = set()
        self._last_category_ts: dict[str, float] = {}
        self._recent_content_ts: dict[tuple[str, str], float] = {}
        self._queue: list[SpeechAnnouncement] = []
        self._history: deque[SpeechAnnouncement] = deque(maxlen=max_history)
        self._tasks: deque[TaskActivityRecord] = deque(maxlen=120)
        self._task_index: dict[str, TaskActivityRecord] = {}
        self._current_language: str = "HINGLISH"

        # State-transition trackers (initialized on first poll to avoid startup replay spam)
        self._initialized = False
        self._last_mt5_status: str | None = None
        self._last_fm_state: str | None = None
        self._last_scan_id: str | None = None
        self._known_open_tickets: set[int] = set()
        self._known_closed_ids: set[str] = set()
        self._last_lock_state: str | None = None
        self._known_m18_rejection_count: int = 0

    @staticmethod
    def _priority_sort_key(item: SpeechAnnouncement) -> tuple[int, int]:
        prio = SpeechPriority[item.priority].value if item.priority in SpeechPriority.__members__ else 3
        if prio == SpeechPriority.CRITICAL.value:
            return (0, 0)
        if item.channel == "USER_CONVERSATION":
            return (1, prio)
        if prio == SpeechPriority.HIGH.value:
            return (2, 0)
        if prio == SpeechPriority.NORMAL.value:
            return (3, 0)
        return (4, 0)

    def enqueue(
        self,
        event_id: str,
        event_type: str,
        category: str,
        priority: SpeechPriority,
        raw_text: str,
        language: str = "HINGLISH",
        symbol: str | None = None,
        ticket: int | None = None,
        cooldown_sec: float = 15.0,
        channel: str = "SYSTEM_NARRATION",
        content_dedup_sec: float | None = None,
    ) -> SpeechAnnouncement | None:
        if event_id in self._seen_ids:
            return None

        allowed, _reason = SpeechContentFilter.is_allowed(
            raw_text=raw_text,
            channel=channel,
            event_type=event_type,
            priority=priority,
        )
        if not allowed:
            return None

        now_ts = datetime.now(UTC).timestamp()
        cat_key = f"{channel}:{category}"
        last_ts = self._last_category_ts.get(cat_key, 0.0)
        # CRITICAL system events and USER_CONVERSATION are never blocked by system cooldowns
        if channel == "SYSTEM_NARRATION" and priority > SpeechPriority.CRITICAL and (now_ts - last_ts) < cooldown_sec:
            return None

        norm_key = " ".join(raw_text.strip().lower().split())
        dedup_window = (
            content_dedup_sec
            if content_dedup_sec is not None
            else (1.5 if channel == "USER_CONVERSATION" else 120.0)
        )
        if priority > SpeechPriority.CRITICAL and dedup_window > 0:
            prev_content_ts = self._recent_content_ts.get((channel, norm_key), 0.0)
            if (now_ts - prev_content_ts) < dedup_window:
                return None

        self._seen_ids.add(event_id)
        if len(self._seen_ids) > 2000:
            self._seen_ids = set(list(self._seen_ids)[-1000:])
        self._last_category_ts[cat_key] = now_ts
        self._recent_content_ts[(channel, norm_key)] = now_ts
        if len(self._recent_content_ts) > 500:
            oldest_k = next(iter(self._recent_content_ts))
            self._recent_content_ts.pop(oldest_k, None)

        item = SpeechAnnouncement(
            event_id=event_id,
            event_type=event_type,
            category=category,
            channel=channel,
            priority=priority.name,
            symbol=symbol,
            ticket=ticket,
            raw_text=raw_text,
            spoken_text=normalize_for_speech(raw_text, language=language),
            language=language,
        )

        # Critical events preempt lower-priority system narration (preserve USER_CONVERSATION)
        if priority == SpeechPriority.CRITICAL:
            self._queue = [
                q
                for q in self._queue
                if q.priority in ("CRITICAL", "HIGH") or q.channel == "USER_CONVERSATION"
            ]

        if len(self._queue) >= 12:
            # Drop the lowest-priority item instead of popping index 0
            self._queue.sort(key=self._priority_sort_key)
            self._queue.pop()

        self._queue.append(item)
        self._queue.sort(key=self._priority_sort_key)
        self._history.appendleft(item)
        return item

    def poll_from_services(self, services: Any, language: str = "HINGLISH") -> list[SpeechAnnouncement]:
        """Inspect live backend services and emit only genuine state transitions."""
        self._current_language = (language or "HINGLISH").upper()
        exe = getattr(services, "execution", None)
        mt5 = getattr(services, "mt5", None)
        fm = getattr(services, "fund_manager", None)
        opp = getattr(services, "opportunities", None)
        ra = getattr(services, "risk_authority", None)

        mt5_h = mt5.health_check() if mt5 is not None else {}
        mt5_status = str(mt5_h.get("status", "unknown"))

        open_tickets: set[int] = set()
        if exe is not None:
            for p in list(getattr(exe, "positions", {}).values()):
                if getattr(p, "status", "") == "OPEN":
                    open_tickets.add(int(getattr(p, "position_ticket", 0) or 0))

        closed_ids: set[str] = set()
        if exe is not None:
            raw_trades = getattr(exe, "trades", []) or []
            t_list = list(raw_trades.values() if isinstance(raw_trades, dict) else raw_trades)
            for t in t_list:
                tid = str(getattr(t, "trade_id", "") or "")
                if tid:
                    closed_ids.add(tid)

        # First-poll reconciliation: record existing state without re-announcing historical trades
        if not self._initialized:
            self._initialized = True
            self._last_category_ts["Position Monitoring"] = datetime.now(UTC).timestamp()
            self._last_mt5_status = mt5_status
            self._last_fm_state = str(getattr(fm, "state", "STOPPED")) if fm else "STOPPED"
            self._last_scan_id = getattr(getattr(opp, "latest_scan", None), "scan_id", None) if opp else None
            self._known_open_tickets = open_tickets
            self._known_closed_ids = closed_ids
            self._last_lock_state = str(getattr(getattr(ra, "last_ledger", None), "lock_state", "UNLOCKED")) if ra else "UNLOCKED"
            re_obj = getattr(exe, "risk_engine", None) if exe is not None else None
            self._known_m18_rejection_count = len(getattr(re_obj, "rejections", []) or []) if re_obj is not None else 0

            msg = (
                "AI Autonomous Trading Terminal ready hai. Backend aur MT5 DEMO connected hain."
                if language.upper() == "HINGLISH"
                else "AI Autonomous Trading Terminal is ready. Backend and MT5 DEMO connected."
            )
            if mt5_status != "connected":
                msg = (
                    "AI Terminal ready hai, lekin MT5 abhi disconnected hai."
                    if language.upper() == "HINGLISH"
                    else "AI Terminal is ready, but MetaTrader 5 is currently disconnected."
                )
            self.enqueue(
                event_id="startup-ready",
                event_type="STARTUP",
                category="Startup and Shutdown",
                priority=SpeechPriority.NORMAL,
                raw_text=msg,
                language=language,
                cooldown_sec=0.0,
            )
            return self.drain_queue()

        # 1. MT5 Connection Transitions
        if self._last_mt5_status != mt5_status:
            if mt5_status != "connected":
                self.enqueue(
                    event_id=f"mt5-disc-{int(datetime.now(UTC).timestamp())}",
                    event_type="MT5_DISCONNECTED",
                    category="MT5 Connection",
                    priority=SpeechPriority.CRITICAL,
                    raw_text=(
                        "Critical warning. MetaTrader 5 disconnect ho gaya hai."
                        if language.upper() == "HINGLISH"
                        else "Critical warning. MetaTrader 5 has disconnected."
                    ),
                    language=language,
                    cooldown_sec=10.0,
                )
            else:
                self.enqueue(
                    event_id=f"mt5-conn-{int(datetime.now(UTC).timestamp())}",
                    event_type="MT5_CONNECTED",
                    category="MT5 Connection",
                    priority=SpeechPriority.HIGH,
                    raw_text=(
                        "MetaTrader 5 DEMO dubara connect ho gaya hai."
                        if language.upper() == "HINGLISH"
                        else "MetaTrader 5 DEMO reconnected successfully."
                    ),
                    language=language,
                    cooldown_sec=10.0,
                )
            self._last_mt5_status = mt5_status

        # 2. Daily Risk Lock Transitions
        if ra is not None and getattr(ra, "last_ledger", None) is not None:
            lock_st = str(ra.last_ledger.lock_state)
            if lock_st != self._last_lock_state and lock_st != "UNLOCKED":
                reason = str(ra.last_ledger.lock_reason or lock_st)
                self.enqueue(
                    event_id=f"risk-lock-{lock_st}-{datetime.now(UTC).strftime('%Y%m%d%H%M')}",
                    event_type="RISK_LOCK",
                    category="Risk Warnings",
                    priority=SpeechPriority.CRITICAL,
                    raw_text=(
                        f"Warning. {reason}. Naye trade entries blocked hain."
                        if language.upper() == "HINGLISH"
                        else f"Warning. {reason}. New trade entries are blocked."
                    ),
                    language=language,
                    cooldown_sec=30.0,
                )
            self._last_lock_state = lock_st

        # 3. FundManager State Transitions
        if fm is not None:
            fm_state = str(getattr(fm, "state", "STOPPED"))
            if fm_state != self._last_fm_state:
                if fm_state == "RUNNING":
                    self.enqueue(
                        event_id=f"fm-run-{int(datetime.now(UTC).timestamp())}",
                        event_type="AUTO_STARTED",
                        category="Startup and Shutdown",
                        priority=SpeechPriority.HIGH,
                        raw_text=(
                            "Autonomous DEMO trading initialize ho rahi hai. Market scanner, AI analysis aur opportunity hunter prepare ho rahe hain."
                            if language.upper() == "HINGLISH"
                            else "Autonomous DEMO trading is running. Market scanner, AI analysis, and Opportunity Hunter are active."
                        ),
                        language=language,
                        cooldown_sec=10.0,
                    )
                elif fm_state == "STOPPED":
                    self.enqueue(
                        event_id=f"fm-stop-{int(datetime.now(UTC).timestamp())}",
                        event_type="AUTO_STOPPED",
                        category="Startup and Shutdown",
                        priority=SpeechPriority.NORMAL,
                        raw_text=(
                            "Auto Trader stop kar diya gaya hai."
                            if language.upper() == "HINGLISH"
                            else "Auto Trader has been stopped."
                        ),
                        language=language,
                        cooldown_sec=10.0,
                    )
                self._last_fm_state = fm_state

        # 4. New Confirmed MT5 DEMO Position Opened
        new_tickets = open_tickets - self._known_open_tickets
        if exe is not None and new_tickets:
            for p in list(getattr(exe, "positions", {}).values()):
                tkt = int(getattr(p, "position_ticket", 0) or 0)
                if tkt in new_tickets:
                    sym = str(getattr(p, "symbol", ""))
                    d = str(getattr(p, "direction", "BUY"))
                    vol = getattr(p, "volume", 0.01)
                    entry = getattr(p, "entry_price", 0.0)
                    sl = getattr(p, "stop_loss", None)
                    tp = getattr(p, "take_profit", None)
                    if language.upper() == "HINGLISH":
                        txt = f"{sym} par nayi {d} position execute hui hai. Volume {vol} lots, Entry {entry}."
                        if sl:
                            txt += f" Stop Loss {sl}."
                        if tp:
                            txt += f" Take Profit {tp}."
                    else:
                        txt = f"New {sym} {d} position executed. Volume {vol} lots, Entry {entry}."
                        if sl:
                            txt += f" Stop Loss {sl}."
                        if tp:
                            txt += f" Take Profit {tp}."
                    if not sl or float(sl) <= 0:
                        txt += " Critical warning: protective Stop Loss is missing."
                    self.enqueue(
                        event_id=f"pos-open-{tkt}",
                        event_type="TRADE_EXECUTED",
                        category="Trade Executed",
                        priority=SpeechPriority.HIGH,
                        raw_text=txt,
                        language=language,
                        symbol=sym,
                        ticket=tkt,
                        cooldown_sec=2.0,
                    )
        self._known_open_tickets = open_tickets

        # 5. Confirmed Trade Closed
        new_closed = closed_ids - self._known_closed_ids
        if exe is not None and new_closed:
            raw_trades = getattr(exe, "trades", []) or []
            t_list = list(raw_trades.values() if isinstance(raw_trades, dict) else raw_trades)
            for t in t_list:
                tid = str(getattr(t, "trade_id", "") or "")
                if tid in new_closed:
                    sym = str(getattr(t, "symbol", ""))
                    net = float(getattr(t, "realized_pnl", 0.0) or 0.0)
                    txt = (
                        f"{sym} position close hui hai. Net result ${abs(net):.2f} {'profit' if net >= 0 else 'loss'} hai."
                        if language.upper() == "HINGLISH"
                        else f"{sym} position closed. Net {'profit' if net >= 0 else 'loss'} is ${abs(net):.2f}."
                    )
                    self.enqueue(
                        event_id=f"pos-close-{tid}",
                        event_type="TRADE_CLOSED",
                        category="Profit Alerts" if net >= 0 else "Loss Alerts",
                        priority=SpeechPriority.HIGH,
                        raw_text=txt,
                        language=language,
                        symbol=sym,
                        cooldown_sec=2.0,
                    )
        self._known_closed_ids = closed_ids

        # 6. Global Scan Completed + Hunter Summary + Position Summary
        if opp is not None and getattr(opp, "latest_scan", None) is not None:
            scan = opp.latest_scan
            if scan.scan_id != self._last_scan_id:
                self._last_scan_id = scan.scan_id
                txt = (
                    f"Market scan complete ho gaya hai. Total {scan.total_discovered} instruments mein se {scan.total_scanned} scan hue, "
                    f"{scan.eligible_count} preliminary setups aur {scan.rejected_count} rejected hain."
                    if language.upper() == "HINGLISH"
                    else f"Market scan completed. {scan.total_scanned} of {scan.total_discovered} instruments scanned, "
                    f"{scan.eligible_count} preliminary setups and {scan.rejected_count} rejected."
                )
                self.enqueue(
                    event_id=f"scan-{scan.scan_id}",
                    event_type="SCAN_COMPLETED",
                    category="Market Scanning",
                    priority=SpeechPriority.NORMAL,
                    raw_text=txt,
                    language=language,
                    cooldown_sec=25.0,
                )

                # Hunter Gate Summary
                qual_cnt = 1 if getattr(opp, "qualified_candidate", None) is not None else 0
                if qual_cnt > 0:
                    qc = opp.qualified_candidate
                    q_sym = getattr(qc, "symbol", "")
                    q_dir = getattr(qc, "direction", "")
                    self.enqueue(
                        event_id=f"qual-{scan.scan_id}-{q_sym}",
                        event_type="OPPORTUNITY_FOUND",
                        category="Opportunity Found",
                        priority=SpeechPriority.HIGH,
                        raw_text=(
                            f"{q_sym} {q_dir} candidate ne 80 percent probability gate pass kar liya hai. Ab risk aur execution checks ho rahe hain."
                            if language.upper() == "HINGLISH"
                            else f"{q_sym} {q_dir} candidate passed the 80 percent probability gate. Running risk and execution checks."
                        ),
                        language=language,
                        symbol=q_sym,
                        cooldown_sec=20.0,
                    )
                elif fm is not None and str(getattr(fm, "last_cycle_outcome", "")) in ("NO_QUALIFYING_SETUP", "ABSTAINED"):
                    wait_txt = (
                        "Abhi koi fully validated 80 percent opportunity nahi mili hai. Main market scanning continue kar rahi hoon."
                        if language.upper() == "HINGLISH"
                        else "No fully validated 80 percent opportunity found yet. Continuing market scanning."
                    )
                    self.enqueue(
                        event_id=f"wait-{scan.scan_id}",
                        event_type="WAITING_FOR_OPPORTUNITY",
                        category="Market Analysis",
                        priority=SpeechPriority.LOW,
                        raw_text=wait_txt,
                        language=language,
                        cooldown_sec=60.0,
                    )

        # 7. Periodic Open Position Summary (throttled every 90s)
        if exe is not None and open_tickets:
            open_list = [p for p in list(getattr(exe, "positions", {}).values()) if getattr(p, "status", "") == "OPEN"]
            if open_list:
                wins = sum(1 for p in open_list if float(getattr(p, "unrealized_pnl", 0.0) or 0.0) >= 0)
                losses = len(open_list) - wins
                net_flt = sum(float(getattr(p, "unrealized_pnl", 0.0) or 0.0) for p in open_list)
                pos_txt = (
                    f"Abhi {len(open_list)} open positions chal rahi hain. {wins} profit mein aur {losses} loss mein hain. "
                    f"Combined floating P&L ${abs(net_flt):.2f} {'positive' if net_flt >= 0 else 'negative'} hai."
                    if language.upper() == "HINGLISH"
                    else f"Currently {len(open_list)} open positions: {wins} in profit and {losses} in loss. "
                    f"Combined floating P&L is ${net_flt:.2f}."
                )
                self.enqueue(
                    event_id=f"pos-sum-{datetime.now(UTC).strftime('%Y%m%d%H%M')}",
                    event_type="POSITION_SUMMARY",
                    category="Position Monitoring",
                    priority=SpeechPriority.LOW,
                    raw_text=pos_txt,
                    language=language,
                    cooldown_sec=90.0,
                )

        # 8. New M18 Risk Firewall Rejection (narrate once per new rejection, never on unchanged polling)
        re_obj = getattr(exe, "risk_engine", None) if exe is not None else None
        if re_obj is not None:
            rejs = list(getattr(re_obj, "rejections", []) or [])
            if len(rejs) > self._known_m18_rejection_count:
                latest_rej = rejs[-1]
                reason = str(getattr(latest_rej, "reason", "risk limit reached") or "risk limit reached")
                sym = getattr(latest_rej, "symbol", None)
                rej_txt = (
                    f"M18 ne {sym + ' ' if sym else ''}trade reject kar diya: {reason}."
                    if language.upper() == "HINGLISH"
                    else f"M18 rejected a {sym + ' ' if sym else ''}trade because {reason}."
                )
                self.enqueue(
                    event_id=f"m18-rej-{len(rejs)}",
                    event_type="M18_REJECTION",
                    category="Risk Warnings",
                    priority=SpeechPriority.HIGH,
                    raw_text=rej_txt,
                    language=language,
                    symbol=sym,
                    cooldown_sec=0.0,
                    channel="SYSTEM_NARRATION",
                )
            self._known_m18_rejection_count = len(rejs)

        return self.get_pending_for_frontend()

    def get_pending_for_frontend(self) -> list[SpeechAnnouncement]:
        """Return pending items for playback without discarding them until frontend acknowledges."""
        now_ts = datetime.now(UTC).timestamp()
        kept: list[SpeechAnnouncement] = []
        for it in self._queue:
            if it.delivery_state in ("PLAYED", "CANCELLED"):
                continue
            # Expire stale LOW/NORMAL items older than 180s
            try:
                age = now_ts - datetime.fromisoformat(it.timestamp_utc.replace("Z", "+00:00")).timestamp()
            except Exception:
                age = 0.0
            if age > 180.0 and it.priority in ("LOW", "NORMAL"):
                it.delivery_state = "CANCELLED"
                it.delivery_status = "EXPIRED"
                it.playback_status = "SKIPPED"
                continue
            kept.append(it)
        self._queue = kept
        for it in self._queue[:3]:
            if it.delivery_state == "QUEUED":
                it.delivery_state = "SENT_TO_FRONTEND"
                it.delivery_status = "SENT_TO_FRONTEND"
                for t in self._tasks:
                    if t.speech_event_id == it.event_id:
                        t.speech_status = "SENT_TO_FRONTEND"
                        t.delivery_status = "SENT_TO_FRONTEND"
        return list(self._queue[:3])

    def acknowledge(
        self,
        event_id: str,
        status: str,
        error: str | None = None,
        tts_status: str | None = None,
        delivery_status: str | None = None,
        playback_status: str | None = None,
    ) -> bool:
        """Mark an announcement with accurate independent lifecycle statuses after frontend playback."""
        st = status.strip().upper()
        if st not in (
            "SYNTHESIZED",
            "PLAYING",
            "PLAYBACK_COMPLETED",
            "PLAYED",
            "SKIPPED",
            "FILTERED",
            "FAILED",
            "CANCELLED",
        ):
            st = "PLAYED"
        is_terminal_played = st in ("PLAYED", "PLAYBACK_COMPLETED")
        is_skipped = st in ("SKIPPED", "FILTERED")
        norm_tts = (tts_status or ("SKIPPED" if is_skipped else ("FAILED" if st == "FAILED" and error and "synthesis" in error.lower() else "SUCCESS"))).upper()
        norm_deliv = (delivery_status or ("FILTERED" if is_skipped else "DELIVERED")).upper()
        norm_play = (playback_status or ("SKIPPED" if is_skipped else ("PLAYED" if is_terminal_played else st))).upper()
        norm_speech = "SKIPPED" if is_skipped else st
        found = False
        for it in self._queue:
            if it.event_id == event_id:
                it.delivery_state = norm_speech
                it.delivery_error = error
                it.delivered = is_terminal_played
                it.tts_status = norm_tts
                it.delivery_status = norm_deliv
                it.playback_status = norm_play
                found = True
                break
        for h in self._history:
            if h.event_id == event_id:
                h.delivery_state = norm_speech
                h.delivery_error = error
                h.delivered = is_terminal_played
                h.tts_status = norm_tts
                h.delivery_status = norm_deliv
                h.playback_status = norm_play
                break
        for t in self._tasks:
            if t.speech_event_id == event_id:
                t.speech_status = norm_speech
                t.tts_status = norm_tts
                t.delivery_status = norm_deliv
                t.playback_status = norm_play
        if st in ("PLAYED", "PLAYBACK_COMPLETED", "SKIPPED", "FILTERED", "FAILED", "CANCELLED"):
            self._queue = [q for q in self._queue if q.event_id != event_id]
        return found

    def get_queue_snapshot(self) -> dict[str, Any]:
        return {
            "pending_count": len(self._queue),
            "items": [q.model_dump(mode="json") for q in self._queue],
            "history_count": len(self._history),
        }

    def interrupt_playback(self) -> int:
        """Safely cancel currently playing/sent items without corrupting queued items."""
        cancelled = 0
        kept: list[SpeechAnnouncement] = []
        for q in self._queue:
            if q.delivery_state in ("PLAYING", "SENT_TO_FRONTEND"):
                q.delivery_state = "CANCELLED"
                q.playback_status = "CANCELLED"
                cancelled += 1
            else:
                kept.append(q)
        self._queue = kept
        return cancelled

    def drain_queue(self) -> list[SpeechAnnouncement]:
        items = list(self._queue)
        self._queue.clear()
        for it in items:
            it.delivered = True
            it.delivery_state = "PLAYED"
        return items

    def get_history(self) -> list[dict[str, Any]]:
        return [h.model_dump(mode="json") for h in self._history]

    def record_task(
        self,
        *,
        task_id: str,
        task_type: str,
        source_module: str,
        action_name: str,
        stage: str = "COMPLETED",
        status: str = "COMPLETED",
        result_summary: str = "",
        speak_text: str | None = None,
        speak_text_en: str | None = None,
        symbol: str | None = None,
        timeframe: str | None = None,
        ticket: int | None = None,
        progress_pct: float | None = None,
        duration_ms: int | None = None,
        error_reason: str | None = None,
        priority: SpeechPriority = SpeechPriority.NORMAL,
        category: str | None = None,
        cooldown_sec: float = 2.0,
        language: str | None = None,
        channel: str = "SYSTEM_NARRATION",
    ) -> TaskActivityRecord:
        """Record or update a structured M01-M24 task event and optionally enqueue its voice output."""
        now_dt = datetime.now(UTC)
        now_iso = now_dt.isoformat()
        existing = self._task_index.get(task_id)
        is_terminal = status in ("COMPLETED", "REJECTED", "FAILED") or stage in (
            "COMPLETED",
            "RESULT_READY",
            "REJECTED",
            "FAILED",
        )

        if existing is None:
            record = TaskActivityRecord(
                task_id=task_id,
                task_type=task_type,
                source_module=source_module,
                action_name=action_name,
                symbol=symbol,
                timeframe=timeframe,
                started_at_utc=now_iso,
                completed_at_utc=now_iso if is_terminal else None,
                duration_ms=duration_ms if duration_ms is not None else (0 if is_terminal else None),
                stage=stage,
                progress_pct=progress_pct if progress_pct is not None else (100.0 if is_terminal else 0.0),
                status=status,
                operation_status=status,
                result_summary=result_summary,
                error_reason=error_reason,
                priority=priority.name,
            )
            self._tasks.appendleft(record)
            self._task_index[task_id] = record
            if len(self._task_index) > 250:
                valid_ids = {t.task_id for t in self._tasks}
                self._task_index = {k: v for k, v in self._task_index.items() if k in valid_ids}
        else:
            record = existing
            record.stage = stage
            record.status = status
            record.operation_status = status
            if result_summary:
                record.result_summary = result_summary
            if error_reason:
                record.error_reason = error_reason
            if progress_pct is not None:
                record.progress_pct = progress_pct
            elif is_terminal:
                record.progress_pct = 100.0
            if symbol:
                record.symbol = symbol
            if timeframe:
                record.timeframe = timeframe
            record.priority = priority.name
            record.channel = channel
            if is_terminal:
                record.completed_at_utc = now_iso
                if duration_ms is not None:
                    record.duration_ms = duration_ms
                elif record.duration_ms is None:
                    try:
                        started_ts = datetime.fromisoformat(record.started_at_utc.replace("Z", "+00:00")).timestamp()
                        record.duration_ms = max(0, int((now_dt.timestamp() - started_ts) * 1000))
                    except Exception:
                        record.duration_ms = 0

        lang = (language or self._current_language or "HINGLISH").upper()
        chosen_text = speak_text if lang == "HINGLISH" else (speak_text_en or speak_text)
        if chosen_text:
            ev_id = f"task-{task_id}-{stage.lower()}"
            if channel == "SYSTEM_NARRATION" and priority >= SpeechPriority.LOW:
                record.speech_status = "ACTIVITY_LOG_ONLY"
                record.tts_status = "NONE"
                record.delivery_status = "ACTIVITY_LOG_ONLY"
                record.playback_status = "SKIPPED"
                return record
            ann = self.enqueue(
                event_id=ev_id,
                event_type=f"{task_type}_{stage}",
                category=category or source_module,
                priority=priority,
                raw_text=chosen_text,
                language=lang,
                symbol=symbol,
                ticket=ticket,
                cooldown_sec=cooldown_sec,
                channel=channel,
            )
            if ann is not None:
                ann.operation_status = status
                record.speech_event_id = ann.event_id
                record.speech_status = ann.delivery_state
                record.tts_status = "PENDING"
                record.delivery_status = ann.delivery_status
                record.playback_status = "PENDING"
            elif record.speech_event_id is None:
                record.speech_event_id = ev_id
                record.speech_status = "DEDUP_SKIPPED"
                record.tts_status = "NONE"
                record.delivery_status = "DEDUP_SKIPPED"
                record.playback_status = "SKIPPED"

        return record

    def get_tasks(self, limit: int = 50) -> list[dict[str, Any]]:
        return [t.model_dump(mode="json") for t in list(self._tasks)[: max(1, min(limit, 120))]]

    def clear_tasks(self) -> int:
        n = len(self._tasks)
        self._tasks.clear()
        self._task_index.clear()
        return n

    def replay_event(self, event_id: str) -> SpeechAnnouncement | None:
        """Re-enqueue a previously spoken announcement or task speech by event_id."""
        target: SpeechAnnouncement | None = None
        for h in self._history:
            if h.event_id == event_id:
                target = h
                break
        if target is None:
            return None
        replay_id = f"replay-{event_id}-{int(datetime.now(UTC).timestamp() * 1000)}"
        return self.enqueue(
            event_id=replay_id,
            event_type=target.event_type,
            category=f"REPLAY:{target.category}",
            priority=SpeechPriority.HIGH,
            raw_text=target.raw_text,
            language=self._current_language or target.language,
            symbol=target.symbol,
            ticket=target.ticket,
            cooldown_sec=0.0,
            channel="USER_CONVERSATION",
            content_dedup_sec=0.0,
        )


global_speech_queue = SmartSpeechQueue()


def record_task_event(**kwargs: Any) -> TaskActivityRecord:
    """Convenience wrapper to record a task event and enqueue speech on the global queue."""
    return global_speech_queue.record_task(**kwargs)
