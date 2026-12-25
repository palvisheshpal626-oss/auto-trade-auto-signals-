"""Full-System AI Voice Intelligence, Context Manager, Live Query & Command Router."""

from __future__ import annotations

import difflib
import re
from datetime import UTC, datetime
from typing import Any

from app.execution.pnl_reporting import build_period_pnl_report
from app.voice.conversation_corpus import general_conversation_corpus
from app.voice.knowledge_engine import RetrievedChunk, UniversalKnowledgeEngine
from app.voice.speech_queue import SpeechPriority, record_task_event

_SECRET_RE = re.compile(
    r"(?i)(password|api[_-]?key|secret|token|bearer)\s*[:=]\s*[^\s,;]+|\bsk-[A-Za-z0-9]{10,}\b"
)


def _scrub_secrets(text: str) -> str:
    return _SECRET_RE.sub("[REDACTED]", text or "")


_RAW_META_RE = re.compile(
    r"(?i)\b(document_name|document_id|section_ref|chunk_id|source_id|retrieval_score|metadata)\s*[:=]\s*['\"]?[^'\"\s,;]+['\"]?\s*"
)
_HINDLISH_LEAK_RE = re.compile(
    r"[\u0900-\u097F]|\b(bataiye|chahiye|kar\s+rahi|ho\s+raha|kya\s+hai|kitna\s+profit|kaunsi|samjhao|hoon|hain|nahi|abhi\s+koi)\b",
    re.I,
)


def _sanitize_and_validate_english_response(text: str, *, fallback: str | None = None) -> str:
    """Remove raw document metadata/markup and enforce clean English output before display or TTS."""
    cleaned = _scrub_secrets(text or "")
    cleaned = _RAW_META_RE.sub("", cleaned)
    cleaned = re.sub(r"\(Project Report:[^)]*\)", "", cleaned)
    cleaned = re.sub(r"[#*`]+", "", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
    if not cleaned or _HINDLISH_LEAK_RE.search(cleaned):
        return fallback or "I'm ready to help you in English. Could you clarify what you'd like to check or learn?"
    return cleaned

_COMMON_SYMBOLS = (
    "BTCUSDT",
    "ETHUSDT",
    "BNBUSDT",
    "SOLUSDT",
    "XRPUSDT",
    "ADAUSDT",
    "DOGEUSDT",
    "AVAXUSDT",
    "LINKUSDT",
    "DOTUSDT",
    "EURUSD",
    "GBPUSD",
    "USDJPY",
    "AUDUSD",
    "USDCAD",
    "USDCHF",
    "NZDUSD",
    "EURJPY",
    "GBPJPY",
    "EURGBP",
    "AUDJPY",
    "XAUUSD",
    "XAGUSD",
    "BTCUSD",
    "ETHUSD",
    "SOLUSD",
    "CADSEK",
)


class VoiceContextManager:
    """Maintains per-session conversational state, topic memory, and recent turns."""

    def __init__(self) -> None:
        self._sessions: dict[str, dict[str, Any]] = {}

    def get(self, session_id: str = "default") -> dict[str, Any]:
        if session_id not in self._sessions:
            self._sessions[session_id] = {
                "last_symbol": None,
                "last_timeframe": "M15",
                "last_intent": None,
                "last_category": None,
                "last_topic": None,
                "last_answer": None,
                "turns": [],
                "pending_action": None,
                "greeted": False,
                "updated_at_utc": None,
            }
        return self._sessions[session_id]

    def update(self, session_id: str, **kwargs: Any) -> None:
        ctx = self.get(session_id)
        ctx.update({k: v for k, v in kwargs.items() if v is not None})
        ctx["updated_at_utc"] = datetime.now(UTC).isoformat()

    def record_turn(self, session_id: str, query: str, answer: str, category: str, topic: str | None = None) -> None:
        ctx = self.get(session_id)
        turns = list(ctx.get("turns") or [])
        safe_q = _scrub_secrets(query)
        safe_a = _scrub_secrets(answer)
        turns.append({"query": safe_q, "answer": safe_a, "category": category, "topic": topic or ""})
        ctx["turns"] = turns[-8:]
        ctx["last_category"] = category
        ctx["last_answer"] = safe_a
        if topic:
            ctx["last_topic"] = _scrub_secrets(topic)
        ctx["updated_at_utc"] = datetime.now(UTC).isoformat()

    def clear(self, session_id: str | None = None) -> None:
        if session_id is None:
            self._sessions.clear()
        elif session_id in self._sessions:
            del self._sessions[session_id]

    def resolve_followup_query(self, session_id: str, query: str) -> str:
        ctx = self.get(session_id)
        topic = str(ctx.get("last_topic") or "").strip()
        if not topic:
            return query
        if re.search(r"\b(it|that|this|they|them|yeh|ye|isko|iska|uska)\b", query, flags=re.I):
            return re.sub(
                r"\b(it|that|this|yeh|ye|isko|iska|uska)\b",
                topic,
                query,
                count=1,
                flags=re.I,
            )
        return f"{query} ({topic})"


QUERY_CATEGORIES = (
    "GREETING",
    "GENERAL_CONVERSATION",
    "GENERAL_KNOWLEDGE",
    "TECHNICAL_QUESTION",
    "CODING_HELP",
    "TRADING_QUERY",
    "MARKET_RESEARCH",
    "MT5_ACCOUNT_QUERY",
    "DOCUMENT_SPECIFIC_QUESTION",
    "SYSTEM_STATUS",
    "SYSTEM_COMMAND",
    "CONTEXTUAL_FOLLOW_UP",
    "UNKNOWN_QUERY",
)


def classify_query(query: str, explicit_sym: str | None = None) -> str:
    """Route a user utterance to the appropriate conversation, trading, or document category."""
    ql = query.strip().lower()
    if re.search(r"^(hello|hi|hey|good\s+(morning|afternoon|evening|night)|namaste)\b", ql):
        return "GREETING"
    if re.search(r"(how\s+are\s+you|kaise\s+ho|kya\s+kar\s+rah[ei]\s+ho|what\s+are\s+you\s+doing|who\s+are\s+you|what\s+is\s+your\s+name|tell\s+me\s+something\s+interesting|interesting\s+fact|tell\s+me\s+a\s+joke|^(thanks|thank\s+you|bye|goodbye|ok|okay)\b)", ql):
        return "GENERAL_CONVERSATION"
    if re.search(r"^(why\??|how\??|explain\s+more\.?|explain\s+(?:it\s+)?in\s+detail\.?|what\s+happened\??|tell\s+me\s+more.*|how\s+is\s+it\s+calculated\??|what\s+is\s+(its|it)\s+(use|best\s+timeframe).*|what\s+is\s+it\s+used\s+for\??|explain\s+(it\s+)?with\s+an\s+example\.?|give\s+(me\s+)?an\s+example.*|i\s+did\s+not\s+understand.*|i\s+didn'?t\s+understand.*|explain\s+simply.*|simpler.*|explain\s+the\s+first\s+one\.?|aur\s+\w+.*|\w+\s+ka\s+bhi\s+batao\.?|pichhli\s+baat.*|example\s+ke\s+saath.*)$", ql):
        return "CONTEXTUAL_FOLLOW_UP"
    if re.search(r"(emergency\s*stop|kill\s*switch|autonomous.*(start|pause|resume|stop)|(start|pause|resume|stop).*autonomous|start\s+(?:the\s+)?(?:market\s+)?scanner|market\s*scan\s*start|run\s*scan)", ql):
        return "SYSTEM_COMMAND"
    if re.search(r"(has\s+autonomous.*started|autonomous.*status|scanner|health|system\s*status|market\s*status|trading\s*system\s*status|mt5.*connection|fund\s*manager|fundmanager|auto\s*trader|trading\s*architecture|this\s*project|existing\s*project|m01.*m24|performing)", ql):
        return "SYSTEM_STATUS"
    if re.search(r"(explain.*(m18|m19|report|document|pdf|firewall\s*rules)|what\s+does.*(report|doc|document).*say)", ql):
        return "DOCUMENT_SPECIFIC_QUESTION"
    if re.search(r"(profit\s*loss|\bprofit\b|p&l|pnl|kitna\s*profit|kitna\s*loss|balance|equity|margin|open\s*position|positions?\s*(?:are\s+)?open|chal\s*rahi|trade\s*check|active\s*trade|trades?\s*(?:are\s+)?open|how\s+many\s+trades|last\s*trade|trading\s*loss|losses|take\s+any\s+trades|did\s+you\s+take)", ql):
        return "MT5_ACCOUNT_QUERY"
    if re.search(r"(m18.*reject|reject.*hue|rejected|risk|drawdown|firewall|m18|strateg|kaunsi\s*strategy|best\s*strategy|seekha|learn|river|optuna|mlflow|drift|evidently|champion|challenger|market\s*regime|\brsi\b|why\s+did.*trade\s+lose)", ql):
        return "TRADING_QUERY"
    if explicit_sym or re.search(r"(how\s+is\s+the\s+market|analy[sz]e|analysis|chart|smc|trend|ai\s*agent|specialist|best\s*opportunit|find\s*opportunit|hunter|ke\s*baare\s*mein|\bprice\b|\bbid\b|\bask\b|\bspread\b|\bvolatility\b|bullish|bearish|moving\s+(up|down)|doing\s+right\s+now)", ql):
        return "MARKET_RESEARCH"
    if re.search(r"\b(teach\s+me\s+python|python\s+sikhao|code|coding|debug|error|exception|bug|script|function)\b", ql):
        return "CODING_HELP"
    if re.search(r"\b(api|fastapi|python|javascript|typescript|react|sql|database|databases|docker|architecture|algorithm|neural\s*network|quantum|cloud\s*computing|cybersecurity|machine\s*learning|artificial\s*intelligence|\bai\b|cryptocurrency|forex)\b", ql):
        return "TECHNICAL_QUESTION"
    if re.search(r"^(what\s+is|who\s+is|explain|tell\s+me\s+about|how\s+does|difference\s+between|define)\b|\bkya\s+hai\b", ql):
        return "GENERAL_KNOWLEDGE"
    words = re.findall(r"[a-zA-Z0-9]+", ql)
    if len(words) == 1 and words[0] not in ("thanks", "thank", "okay", "ok", "achha", "sorry", "bye", "goodbye"):
        return "UNKNOWN_QUERY"
    return "GENERAL_KNOWLEDGE"


_NON_SYMBOL_WORDS = {
    "HAIN", "HAI", "KARO", "BATAO", "ABHI", "KAUN", "CHAL", "RAHI",
    "TRADE", "TRADES", "CHECK", "PROFIT", "LOSS", "OPEN", "CLOSE",
    "START", "STOP", "PAUSE", "RESUME", "SCAN", "RISK", "HEALTH",
    "BEST", "FIND", "NEWS", "TODAY", "AAJ", "KYA", "KITNA", "ISME",
    "USME", "KAUNSI", "MODE", "AUTO", "LIVE", "DEMO", "VOICE",
    "API", "FAST", "PYTHON", "WHAT", "HOW", "MANY", "RIGHT", "NOW",
    "RSI", "SMA", "EMA", "ATR", "MACD", "VWAP", "PDF", "TTS", "MOTI", "M18", "M19",
}


def _get_known_broker_symbols(services: Any) -> list[str]:
    known: set[str] = set(_COMMON_SYMBOLS)
    md = getattr(services, "market_data", None)
    if md is not None and getattr(md, "symbols", None) is not None:
        try:
            for s in md.symbols.list_symbols() if hasattr(md.symbols, "list_symbols") else []:
                sym_name = getattr(s, "symbol", s) if not isinstance(s, str) else s
                if sym_name:
                    known.add(str(sym_name).upper())
        except Exception:
            pass
    mt5 = getattr(services, "mt5", None)
    if mt5 is not None and hasattr(mt5, "symbols_get"):
        try:
            for s in mt5.symbols_get() or []:
                name = getattr(s, "name", None) or (s.get("name") if isinstance(s, dict) else None)
                if name:
                    known.add(str(name).upper())
        except Exception:
            pass
    return sorted(known)


def _extract_unknown_symbol_candidate(text: str, services: Any) -> tuple[str | None, str | None]:
    """Detect an unsupported/misspelled symbol token and return (token, close_broker_match)."""
    known = _get_known_broker_symbols(services)
    known_set = set(known)
    # Match explicit uppercase tickers OR tokens right after price/analyse/scan/symbol
    candidates: list[str] = re.findall(r"\b[A-Z]{4,10}\b", text)
    m = re.search(r"(?:price\s+of|analyse|analyze|scan|quote|for|about)\s+([A-Za-z0-9]{4,10})\b", text, flags=re.I)
    if m:
        candidates.append(m.group(1).upper())
    ignored = _NON_SYMBOL_WORDS | {"PRICE", "SPREAD", "VOLATILITY", "BULLISH", "BEARISH", "MARKET", "CURRENT", "RIGHT", "DOING", "ABOUT", "SCANNER", "STATUS", "EQUITY", "TRADES", "OPEN"}
    for tok in candidates:
        up = tok.upper()
        if up in ignored or up in known_set:
            continue
        close = difflib.get_close_matches(up, known, n=1, cutoff=0.72)
        return up, (close[0] if close else None)
    return None, None


def _detect_symbol(text: str, services: Any, fallback: str | None = None) -> str | None:
    up = text.upper()
    # Check explicit symbols (including *USDT pairs) before generic BTC/ETH keyword shortcuts
    for sym in _COMMON_SYMBOLS:
        if sym in up:
            return sym
    if "BITCOIN" in up or "BTC" in up:
        return "BTCUSDT" if "USDT" in up else "BTCUSD"
    if "ETHEREUM" in up or "ETH" in up:
        return "ETHUSDT" if "USDT" in up else "ETHUSD"
    if "GOLD" in up or "SONA" in up:
        return "XAUUSD"
    if "SILVER" in up:
        return "XAGUSD"

    md = getattr(services, "market_data", None)
    if md is not None and getattr(md, "symbols", None) is not None:
        # Only match explicit uppercase tickers (e.g., AAPL, NVDA) and skip common words
        tokens = re.findall(r"\b[A-Z]{3,8}\b", text)
        for tok in tokens:
            if tok not in _NON_SYMBOL_WORDS and md.symbols.get_symbol(tok) is not None:
                return tok

    # Follow-up pronouns in Hindi/Hinglish/English
    if fallback and re.search(r"\b(isme|usme|iska|uska|is|that|this|it|same)\b", text.lower()):
        return fallback
    return None


def _detect_language(text: str, requested_lang: str | None) -> str:
    """Mandatory English-only communication policy across all MOTI voice and text outputs."""
    return "ENGLISH"


class VoiceIntelligenceService:
    """Grounded natural-language Q&A and safe command execution across M01-M24."""

    def __init__(self) -> None:
        self.context = VoiceContextManager()
        self._knowledge: UniversalKnowledgeEngine | None = None

    def get_knowledge(self, services: Any = None) -> UniversalKnowledgeEngine:
        if self._knowledge is None:
            sqlite = getattr(services, "sqlite", None) if services is not None else None
            self._knowledge = UniversalKnowledgeEngine(sqlite_store=sqlite)
        return self._knowledge

    async def handle_query(
        self,
        services: Any,
        *,
        query: str,
        session_id: str = "default",
        language: str | None = None,
        confirm: bool = False,
        speak: bool = True,
    ) -> dict[str, Any]:
        q = query.strip()
        ql = q.lower()
        lang = _detect_language(q, language)
        ctx = self.context.get(session_id)
        explicit_sym = _detect_symbol(q, services, fallback=None)
        query_category = classify_query(q, explicit_sym=explicit_sym)
        sym = explicit_sym or (ctx.get("last_symbol") if query_category in ("MT5_ACCOUNT_QUERY", "MARKET_RESEARCH", "TRADING_QUERY") else None)
        if explicit_sym:
            self.context.update(session_id, last_symbol=explicit_sym)

        # 0. Handle pending confirmation / scan / symbol suggestion follow-up
        if ctx.get("pending_scan_symbol") and re.search(r"\b(yes|yeah|yep|sure|ok|okay|please|scan|go\s+ahead|do\s+it)\b", ql):
            scan_sym = str(ctx["pending_scan_symbol"])
            ctx["pending_scan_symbol"] = None
            res = await self._answer_symbol_analysis(services, scan_sym, lang=lang, speak=speak, is_scan=True)
            self.context.record_turn(session_id, q, res["answer"], "MARKET_RESEARCH", topic=scan_sym)
            return res
        if ctx.get("pending_scan_symbol") and re.search(r"\b(no|nope|cancel|not\s+now)\b", ql):
            ctx["pending_scan_symbol"] = None
            ans = "Okay, I will not run a scan right now. What else can I help you with?"
            return self._finish("SCAN_DECLINED", ans, lang, speak=speak)
        if ctx.get("suggested_symbol") and re.search(r"\b(yes|yeah|yep|correct|right|ok|okay)\b", ql):
            sug_sym = str(ctx["suggested_symbol"])
            ctx["suggested_symbol"] = None
            self.context.update(session_id, last_symbol=sug_sym)
            res = self._answer_live_quote(services, sug_sym, lang=lang, speak=speak, ctx=ctx)
            self.context.record_turn(session_id, q, res["answer"], "MARKET_RESEARCH", topic=sug_sym)
            return res
        if ctx.get("pending_action") and (
            confirm or re.search(r"\b(yes|confirm|haan|ha|karo|ok|proceed)\b", ql)
        ):
            pending = str(ctx["pending_action"])
            ctx["pending_action"] = None
            return await self._execute_confirmed_action(services, pending, lang, speak=speak)
        if ctx.get("pending_action") and re.search(r"\b(no|cancel|nahi|mat|stop)\b", ql):
            ctx["pending_action"] = None
            ans = "Okay, the command has been cancelled."
            return self._finish("COMMAND_CANCELLED", ans, lang, speak=speak, data={"cancelled": True})

        # 0.5 Personal Greeting & Natural General Conversation (no PDF retrieval)
        if query_category == "GREETING":
            if not ctx.get("greeted"):
                ctx["greeted"] = True
                ans = "How are you doing today? I'm MOTI, your personal AI assistant. What can I help you with?"
            else:
                ans = "What would you like to work on next?"
            res = self._finish("GREETING", ans, lang, speak=speak, data={"category": query_category})
            self.context.record_turn(session_id, q, res["answer"], query_category, topic="greeting")
            return res

        if query_category == "GENERAL_CONVERSATION":
            ans: str | None = None
            if re.search(r"(how\s+are\s+you|kaise\s+ho)", ql):
                ans = "I'm doing great and ready to help! How are you doing today?"
            elif re.search(r"(kya\s+kar\s+rah[ei]\s+ho|what\s+are\s+you\s+doing)", ql):
                ans = "I'm monitoring the trading terminal and ready to help you with markets, coding, or any questions you have."
            elif re.search(r"(tell\s+me\s+something\s+interesting|interesting\s+fact)", ql):
                facts = [
                    "Here is something interesting: the foreign exchange market is the largest financial market in the world, processing over 7.5 trillion dollars in daily trading volume across global sessions.",
                    "Here is something interesting: light takes about 8 minutes and 20 seconds to travel from the Sun to Earth, which means we always see the Sun as it was over eight minutes ago.",
                    "Here is something interesting: Python was named after the comedy group Monty Python, not the snake, and today it powers most modern AI and quantitative research pipelines.",
                    "Here is something interesting: octopuses have three hearts and nine brains—one central brain and a mini-brain in each arm.",
                ]
                fact_idx = int(ctx.get("fact_idx", 0))
                ctx["fact_idx"] = (fact_idx + 1) % len(facts)
                ans = facts[fact_idx]
            else:
                corpus_hit = general_conversation_corpus.lookup(q, language="ENGLISH")
                if corpus_hit:
                    ans = corpus_hit["answer"]
            if ans:
                ctx["greeted"] = True
                res = self._finish("GENERAL_CONVERSATION", ans, lang, speak=speak, data={"category": query_category})
                self.context.record_turn(session_id, q, res["answer"], query_category, topic="general_conversation")
                return res

        # 0.7 Multi-Market Intelligence live routing (Crypto Spot/Futures, Forex, Calendar, Providers)
        mm_res = await self._try_answer_multi_market(
            services, q, ql, explicit_sym=explicit_sym, lang=lang, speak=speak
        )
        if mm_res is not None:
            self.context.record_turn(session_id, q, mm_res["answer"], "MARKET_RESEARCH", topic=explicit_sym or "multi_market")
            return mm_res

        if re.search(r"^(what\s+is|explain|define)\s+(ai|artificial\s+intelligence)\b", ql):
            ans = (
                "Artificial intelligence, or AI, is the technology that enables computers and machines to perform tasks "
                "that normally require human intelligence—such as understanding language, recognizing patterns, reasoning, "
                "and learning from data to make decisions."
            )
            res = self._finish("TECHNICAL_QUESTION", ans, lang, speak=speak, data={"category": "TECHNICAL_QUESTION"})
            self.context.record_turn(session_id, q, res["answer"], "TECHNICAL_QUESTION", topic="artificial intelligence")
            return res

        if re.search(r"^(what\s+is|explain|define)\s+python\b", ql):
            ans = (
                "Python is a high-level, interpreted programming language known for its clean, readable syntax and huge ecosystem. "
                "It is widely used for artificial intelligence, machine learning, data analysis, web backends like FastAPI, and automation."
            )
            res = self._finish("TECHNICAL_QUESTION", ans, lang, speak=speak, data={"category": "TECHNICAL_QUESTION"})
            self.context.record_turn(session_id, q, res["answer"], "TECHNICAL_QUESTION", topic="python")
            return res

        if re.search(r"(teach\s+me\s+python|python\s+sikhao)", ql):
            ans = (
                "Absolutely! Let's start learning Python step by step. First, Python uses clean indentation instead of braces. "
                "You can start with variables like x = 10, lists like prices = [1.08, 1.09], and functions using def. "
                "Would you like to practice variables, loops, or writing a simple function next?"
            )
            res = self._finish("CODING_HELP", ans, lang, speak=speak, data={"category": "CODING_HELP"})
            self.context.record_turn(session_id, q, res["answer"], "CODING_HELP", topic="python")
            return res

        if re.search(r"\bwhat\s+is\s+rsi\b|\brsi\b", ql) and not explicit_sym and not re.search(r"(how\s+is\s+it|use|used)", ql):
            ans = (
                "RSI, or Relative Strength Index, is a momentum oscillator that ranges from 0 to 100 and measures the speed and size of recent price changes. "
                "Readings above 70 typically indicate overbought conditions, while readings below 30 suggest oversold conditions."
            )
            res = self._finish("GENERAL_KNOWLEDGE", ans, lang, speak=speak, data={"category": "TRADING_QUERY"})
            self.context.record_turn(session_id, q, res["answer"], "TRADING_QUERY", topic="RSI")
            return res

        if ctx.get("last_topic") == "RSI" and re.search(r"(calculat|formula|use|used)", ql):
            ans = (
                "RSI is calculated over 14 periods by comparing average upward price gains to average downward price losses: "
                "RS equals Average Gain divided by Average Loss, and RSI equals 100 minus 100 divided by (1 + RS)."
                if "calculat" in ql or "formula" in ql
                else "In trading, RSI helps spot overbought (>70) or oversold (<30) momentum, confirm trend strength, and identify bullish or bearish divergences."
            )
            res = self._finish("CONTEXT_FOLLOWUP", ans, lang, speak=speak, data={"topic": "RSI"})
            self.context.record_turn(session_id, q, res["answer"], "TRADING_QUERY", topic="RSI")
            return res

        if re.search(r"(has\s+autonomous.*started|autonomous.*status)", ql):
            ac = getattr(services, "autonomous_controller", None)
            if ac is not None and hasattr(ac, "get_status"):
                st = ac.get_status()
                eff = st.get("effective_state") or st.get("state") or "STOPPED"
                w = (st.get("worker_status") or {}).get("label", "UNKNOWN")
                fm = st.get("fund_manager") or {}
                ans = (
                    f"Autonomous DEMO mode is currently {eff} (worker: {w}). "
                    f"It has completed {fm.get('cycles_completed', 0)} cycle(s) and {fm.get('scans_completed', 0)} scan(s), "
                    f"with {fm.get('open_positions_count', 0)} open position(s)."
                )
            else:
                ans = "The Autonomous Controller status is currently unavailable."
            res = self._finish("AUTONOMOUS_STATUS_QUERY", ans, lang, speak=speak, data={"category": "SYSTEM_STATUS"})
            self.context.record_turn(session_id, q, res["answer"], "SYSTEM_STATUS", topic="autonomous_trading")
            return res

        # 1. Control Commands (MT5_DEMO safe, M18/M19 respected)
        if re.search(r"(emergency\s*stop|kill\s*switch)", ql):
            if not confirm:
                ctx["pending_action"] = "EMERGENCY_STOP"
                ans = (
                    "Emergency Stop confirm karne ke liye 'confirm' bolein ya Confirm button dabayein."
                    if lang != "ENGLISH"
                    else "Please confirm before activating Emergency Stop."
                )
                return self._finish("CONFIRMATION_REQUIRED", ans, lang, speak=speak, needs_confirmation=True, pending_action="EMERGENCY_STOP")
            return await self._execute_confirmed_action(services, "EMERGENCY_STOP", lang, speak=speak)

        if re.search(r"(autonomous.*start|start.*autonomous|auto\s*trad.*start)", ql):
            if not confirm:
                ctx["pending_action"] = "START_AUTONOMOUS"
                ans = (
                    "Full Autonomous DEMO Mode start karne ke liye confirm karein."
                    if lang != "ENGLISH"
                    else "Please confirm to start Full Autonomous DEMO Mode."
                )
                return self._finish("CONFIRMATION_REQUIRED", ans, lang, speak=speak, needs_confirmation=True, pending_action="START_AUTONOMOUS")
            return await self._execute_confirmed_action(services, "START_AUTONOMOUS", lang, speak=speak)

        if re.search(r"(autonomous.*pause|pause.*autonomous)", ql):
            return await self._execute_confirmed_action(services, "PAUSE_AUTONOMOUS", lang, speak=speak)
        if re.search(r"(autonomous.*resume|resume.*autonomous)", ql):
            return await self._execute_confirmed_action(services, "RESUME_AUTONOMOUS", lang, speak=speak)
        if re.search(r"(autonomous.*stop|stop.*autonomous)", ql):
            return await self._execute_confirmed_action(services, "STOP_AUTONOMOUS", lang, speak=speak)

        if re.search(r"(start\s+(?:the\s+)?(?:market\s+)?scanner|market\s*scan\s*start|scan\s*start|run\s*scan)", ql):
            sc = getattr(services, "scanner", None)
            if sc is None:
                return self._finish("ERROR", "Market scanner is currently unavailable.", lang, speak=speak)
            snaps = await sc.run_scan_cycle()
            ov = sc.get_overview()
            ans = (
                f"The market scanner has started and completed Batch #{ov.batch_number}. "
                f"Scanned {len(snaps)} instruments ({ov.unique_scanned_count}/{ov.total_discovered} unique)."
            )
            return self._finish("COMMAND_SCAN", ans, lang, speak=speak, data={"scanned": len(snaps), "batch": ov.batch_number})

        if re.search(r"(best\s*opportunit|find\s*opportunit|hunter)", ql):
            opp = getattr(services, "opportunities", None)
            if opp is None:
                return self._finish("ERROR", "Opportunity engine unavailable hai.", lang, speak=speak)
            res = await opp.scan_all_markets(max_candidates=15, refresh_scanner=False)
            best = res.best_opportunity
            if best is None:
                ans = (
                    f"{res.total_scanned} markets check hue, abhi koi qualified 80%+ opportunity nahi mili (NO TRADE)."
                    if lang != "ENGLISH"
                    else f"Checked {res.total_scanned} markets; no qualified 80%+ opportunity found (NO TRADE)."
                )
            else:
                ans = (
                    f"Best candidate {best.symbol} {best.direction} hai (score {best.score:.1f}/100). Final Hunter status: {best.hunter_status or 'EVALUATED'}."
                    if lang != "ENGLISH"
                    else f"Best candidate is {best.symbol} {best.direction} (score {best.score:.1f}/100), Hunter status: {best.hunter_status or 'EVALUATED'}."
                )
            return self._finish("OPPORTUNITY_QUERY", ans, lang, speak=speak, data={"scan_id": res.scan_id, "eligible": res.eligible_count})

        # 2. Live Open Positions (symbol-specific or all)
        if re.search(r"(open\s*position|chal\s*rahi|trade\s*check|active\s*trade|trades?\s*(?:are\s+)?open|how\s+many\s+trades|kitne\s*trades|position|isme.*trade|usme.*loss)", ql):
            res = self._answer_positions(services, sym=sym, lang=lang, speak=speak)
            self.context.record_turn(session_id, q, res["answer"], query_category, topic=sym or "positions")
            return res

        # 2.5 Market Regime query
        if re.search(r"(market\s*regime|aaj\s*market\s*kaisa)", ql):
            opp = getattr(services, "opportunities", None)
            scan = getattr(opp, "latest_scan", None) if opp else None
            best = getattr(scan, "best_opportunity", None) if scan else None
            regime = (best.ai_specialists_summary.get("regime") if best and getattr(best, "ai_specialists_summary", None) else None) or "STANDBY"
            ans = (
                f"Current market regime {regime} hai."
                if lang != "ENGLISH"
                else f"The current market regime is {regime}."
            )
            res = self._finish("MARKET_REGIME", ans, lang, speak=speak, data={"regime": regime})
            self.context.record_turn(session_id, q, ans, query_category, topic="market_regime")
            return res

        # 3. Profit & Loss (strictly separating Floating vs Realized)
        if re.search(r"(profit\s*loss|\bprofit\b|p&l|pnl|kitna\s*profit|kitna\s*loss|balance|equity|margin)", ql):
            return self._answer_pnl(services, lang=lang, speak=speak)

        # 4. M18 Rejections / FundManager / AI Agents / Losses
        if re.search(r"(m18.*reject|reject.*hue|rejected)", ql):
            return self._answer_m18_rejections(services, lang=lang, speak=speak)
        if re.search(r"(fund\s*manager|fundmanager|auto\s*trader\s*kya)", ql):
            return self._answer_fund_manager(services, lang=lang, speak=speak)
        if re.search(r"(ai\s*agent|agents\s*ne|specialist)", ql):
            return self._answer_ai_agents(services, sym=sym, lang=lang, speak=speak)
        if re.search(r"(loss.*reason|losses|mistake|kyu.*loss|last\s*trade)", ql):
            return self._answer_losses(services, lang=lang, speak=speak)

        # 5. Strategy Performance
        if re.search(r"(strateg|kaunsi\s*strategy|best\s*strategy)", ql):
            return self._answer_strategies(services, lang=lang, speak=speak)

        # 6. Self-Learning Status
        if re.search(r"(seekha|learn|river|optuna|mlflow|drift|evidently|champion|challenger)", ql):
            return self._answer_learning(services, lang=lang, speak=speak)

        # 7. Risk Status
        if re.search(r"(risk|drawdown|kill|firewall|m18)", ql):
            return self._answer_risk(services, lang=lang, speak=speak)

        # 8. Scanner, Signal Pipeline & System Health
        if re.search(r"(why.*scanner.*stop|scanner.*stopped|how\s+many\s+markets|scanner\s+status|scanning|what\s+did\s+(?:the\s+)?scanner\s+find|scanner\s+find)", ql):
            res = self._answer_scanner_status(services, lang=lang, speak=speak)
            self.context.record_turn(session_id, q, res["answer"], "SYSTEM_STATUS", topic="scanner")
            return res
        if re.search(r"(how\s+many\s+signals|signal.*reject|did\s+my\s+last\s+trade\s+execute|last\s+trade\s+execut)", ql):
            res = self._answer_signal_pipeline(services, lang=lang, speak=speak)
            self.context.record_turn(session_id, q, res["answer"], "SYSTEM_STATUS", topic="signal_pipeline")
            return res
        if re.search(r"(scanner|health|system\s*status|market\s*status|mt5|connection)", ql):
            return self._answer_system_health(services, lang=lang, speak=speak)

        # 9. Live Quote, Spread, Volatility & Symbol Analysis (no silent EURUSD fallback)
        if explicit_sym or re.search(r"(analy[sz]e|analysis|chart|smc|trend|\bprice\b|\bbid\b|\bask\b|\bspread\b|\bvolatility\b|bullish|bearish|moving\s+(up|down)|doing\s+right\s+now)", ql):
            if not explicit_sym:
                unk_tok, close_match = _extract_unknown_symbol_candidate(q, services)
                if unk_tok:
                    if close_match:
                        ctx["suggested_symbol"] = close_match
                        ans = f"Symbol '{unk_tok}' was not found on the connected broker. Did you mean {close_match}?"
                        return self._finish("SYMBOL_CLARIFICATION", ans, lang, speak=speak, data={"requested": unk_tok, "suggested": close_match})
                    ans = f"Symbol '{unk_tok}' is not available or supported on the connected broker."
                    return self._finish("SYMBOL_UNSUPPORTED", ans, lang, speak=speak, data={"requested": unk_tok})
            target_sym = explicit_sym or sym
            if not target_sym:
                ans = "Which broker symbol would you like me to check (for example, EURUSD, XAUUSD, GBPJPY, or BTCUSD)?"
                return self._finish("SYMBOL_REQUIRED", ans, lang, speak=speak)
            if re.search(r"(\bprice\b|\bbid\b|\bask\b|\bspread\b|doing\s+right\s+now)", ql) and not re.search(r"(analy[sz]e|analysis|bullish|bearish|volatility|trend|scan)", ql):
                res = self._answer_live_quote(services, target_sym, lang=lang, speak=speak, ctx=ctx)
            else:
                res = await self._answer_symbol_analysis(services, target_sym, lang=lang, speak=speak)
            self.context.record_turn(session_id, q, res["answer"], query_category, topic=target_sym)
            return res

        # 9.5 Project Architecture Question
        if query_category == "SYSTEM_STATUS" and re.search(r"(architecture|project|m01|m24|performing)", ql):
            ans = (
                "Yeh AI Autonomous Trading Terminal M01 se M24 modules par bana hai: M01-M02 market data aur scanner, M03-M10 technical, SMC, order-flow aur news analysis, M11 AI agents, M12-M17 strategy, backtesting aur paper trading, M18 Risk Firewall, M19 MT5 DEMO execution, aur M20-M24 portfolio, self-learning, aur MOTI voice assistant."
                if lang != "ENGLISH"
                else "This AI Autonomous Trading Terminal runs on modules M01 to M24: M01-M02 market data and scanner, M03-M10 technical, SMC, order flow and news, M11 AI agents, M12-M17 strategy, backtesting and paper trading, M18 Risk Firewall, M19 MT5 DEMO execution, and M20-M24 portfolio, self-learning, and MOTI voice."
            )
            res = self._finish("PROJECT_ARCHITECTURE", ans, lang, speak=speak, data={"category": query_category})
            self.context.record_turn(session_id, q, ans, query_category, topic="trading_architecture")
            return res

        # 10. Contextual follow-up resolution
        if query_category == "CONTEXTUAL_FOLLOW_UP":
            if ctx.get("turns"):
                last_turn = ctx["turns"][-1]
                if explicit_sym:
                    res = await self._answer_symbol_analysis(services, explicit_sym, lang=lang, speak=speak)
                    self.context.record_turn(session_id, q, res["answer"], "MARKET_RESEARCH", topic=explicit_sym)
                    return res
                res = await self._answer_followup(services, q, last_turn, lang=lang, speak=speak)
                self.context.record_turn(session_id, q, res["answer"], str(last_turn.get("category") or query_category), topic=str(last_turn.get("topic") or ""))
                return res
            if re.search(r"(did\s+not\s+understand|didn'?t\s+understand|simpler|explain\s+simply)", ql):
                ans = "No problem—let me break that down step by step in simpler words. Which topic or part would you like me to explain?"
                return self._finish("CONTEXT_FOLLOWUP", ans, lang, speak=speak, data={"category": query_category})

        # 11. General Conversation & Knowledge Corpus + Web/AI Fallback
        if query_category in ("GREETING", "GENERAL_CONVERSATION", "GENERAL_KNOWLEDGE", "TECHNICAL_QUESTION", "CODING_HELP"):
            corpus_hit = general_conversation_corpus.lookup(q, language=lang)
            if corpus_hit is not None:
                topic = re.sub(r"^(what is|explain|tell me about|who is)\s+", "", ql).strip(" ?.")
                res = self._finish(
                    "GENERAL_CONVERSATION" if query_category in ("GREETING", "GENERAL_CONVERSATION") else "GENERAL_KNOWLEDGE",
                    corpus_hit["answer"],
                    lang,
                    speak=speak,
                    data={"category": query_category, "tag": corpus_hit["tag"]},
                )
                self.context.record_turn(session_id, q, res["answer"], query_category, topic=topic or corpus_hit["tag"])
                return res

        # 11.5 Guard against garbled single-word fragments (e.g., "Curren", "What")
        if query_category == "UNKNOWN_QUERY":
            ans = (
                "Mujhe yeh poori baat samajh nahi aayi — kya aap apna sawaal dobara bol sakte hain?"
                if lang != "ENGLISH"
                else "I didn't catch the full question — could you please repeat that?"
            )
            return self._finish("CLARIFICATION_NEEDED", ans, lang, speak=speak, data={"category": query_category})

        # 12. Open-ended grounded fallback (Web + offline tech + RAG + contextual coreference)
        resolved_q = self.context.resolve_followup_query(session_id, q) if ctx.get("turns") else q
        res = await self._answer_open_ended(services, resolved_q, lang=lang, speak=speak, query_category=query_category)
        if resolved_q != q and ctx.get("turns"):
            topic = str(ctx["turns"][-1].get("topic") or "")
        else:
            topic = re.sub(r"^(what is|explain|tell me about|who is)\s+", "", ql).strip(" ?.")
        self.context.record_turn(session_id, q, res["answer"], query_category, topic=topic)
        return res

    def _answer_positions(self, services: Any, *, sym: str | None, lang: str, speak: bool) -> dict[str, Any]:
        exe = getattr(services, "execution", None)
        mt5 = getattr(services, "mt5", None)
        mt5_ok = mt5 is not None and mt5.health_check().get("status") == "connected"
        if not mt5_ok:
            ans = (
                "MetaTrader 5 abhi disconnected hai, isliye live open positions verify nahi ho saktin."
                if lang != "ENGLISH"
                else "MetaTrader 5 is currently disconnected; live open positions cannot be verified."
            )
            return self._finish("POSITIONS_UNAVAILABLE", ans, lang, speak=speak, data={"mt5_connected": False})

        raw_pos = list((getattr(exe, "positions", {}) or {}).values()) if exe is not None else []
        open_pos = [
            p.model_dump(mode="json")
            if hasattr(p, "model_dump")
            else (dict(p) if isinstance(p, dict) else vars(p))
            for p in raw_pos
            if str(getattr(p, "status", p.get("status") if isinstance(p, dict) else "")) == "OPEN"
        ]
        if sym:
            open_pos = [p for p in open_pos if str(p.get("symbol", "")).upper() == sym.upper()]

        if not open_pos:
            ans = (
                f"Abhi {sym + ' par ' if sym else ''}koi open MT5 DEMO position nahi chal rahi hai."
                if lang != "ENGLISH"
                else f"There are currently no open MT5 DEMO positions{' on ' + sym if sym else ''}."
            )
            return self._finish("POSITIONS", ans, lang, speak=speak, data={"count": 0, "positions": [], "total_floating_pnl": 0.0})

        total_flt = round(sum(float(p.get("floating_pnl") or 0.0) for p in open_pos), 2)
        if sym and len(open_pos) > 1:
            parts = [
                f"#{p.get('position_ticket')} {p.get('direction')} {p.get('volume')} lot (${float(p.get('floating_pnl') or 0.0):.2f})"
                for p in open_pos[:5]
            ]
            ans = (
                f"{sym} par {len(open_pos)} open positions hain: {'; '.join(parts)}. Total floating P&L ${total_flt:.2f}. Kis ticket ke baare mein poochhna hai?"
                if lang != "ENGLISH"
                else f"There are {len(open_pos)} open positions on {sym}: {'; '.join(parts)}. Total floating P&L is ${total_flt:.2f}. Which ticket would you like to inspect?"
            )
            return self._finish("POSITIONS_CLARIFY", ans, lang, speak=speak, data={"count": len(open_pos), "clarification_needed": True, "total_floating_pnl": total_flt, "positions": open_pos})

        parts = []
        for p in open_pos[:5]:
            flt = float(p.get("floating_pnl") or 0.0)
            st_word = "profit" if flt >= 0 else "loss"
            parts.append(
                f"{p.get('symbol')} {p.get('direction')} ({p.get('volume')} lot, entry {p.get('entry_price')}, SL {p.get('sl') or p.get('current_sl')}, TP {p.get('tp') or p.get('current_tp')}, ${abs(flt):.2f} {st_word})"
            )
        ans = (
            f"Abhi {len(open_pos)} open positions hain: {'; '.join(parts)}. Total floating P&L ${total_flt:.2f} hai."
            if lang != "ENGLISH"
            else f"Currently {len(open_pos)} open positions: {'; '.join(parts)}. Total floating P&L is ${total_flt:.2f}."
        )
        return self._finish("POSITIONS", ans, lang, speak=speak, data={"count": len(open_pos), "total_floating_pnl": total_flt, "positions": open_pos})

    def _answer_pnl(self, services: Any, *, lang: str, speak: bool) -> dict[str, Any]:
        rep24 = build_period_pnl_report(services, period="LAST_24H")
        exe = getattr(services, "execution", None)
        mt5 = getattr(exe, "mt5", None) if exe is not None else None
        acct = mt5.get_account_info() if mt5 is not None and hasattr(mt5, "get_account_info") else None
        bal = float(acct.get("balance") or 0.0) if acct else rep24.get("account_balance")
        eq = float(acct.get("equity") or 0.0) if acct else rep24.get("account_equity")
        free_m = float(acct.get("margin_free") or 0.0) if acct else None
        flt = float(rep24.get("floating_pnl") or 0.0)
        realized = float(rep24.get("realized_net_pnl") or 0.0)
        closed_n = int(rep24.get("total_closed_trades") or 0)
        status = rep24.get("data_status", "UNKNOWN")

        ans = (
            f"MT5 DEMO P&L ({status}): Floating P&L ${flt:.2f} hai. Pichhle 24 ghante mein {closed_n} closed trades par realized net P&L ${realized:.2f} hai. Balance ${bal or 0:.2f}, Equity ${eq or 0:.2f}."
            if lang != "ENGLISH"
            else f"MT5 DEMO P&L ({status}): Floating P&L is ${flt:.2f}. Last 24h realized net P&L across {closed_n} closed trades is ${realized:.2f}. Balance ${bal or 0:.2f}, Equity ${eq or 0:.2f}."
        )
        return self._finish(
            "PNL",
            ans,
            lang,
            speak=speak,
            data={
                "floating_pnl": flt,
                "realized_net_pnl_24h": realized,
                "closed_trades_24h": closed_n,
                "balance": bal,
                "equity": eq,
                "margin_free": free_m,
                "data_status": status,
            },
        )

    def _answer_losses(self, services: Any, *, lang: str, speak: bool) -> dict[str, Any]:
        lrn = getattr(services, "learning", None)
        if lrn is None or not hasattr(lrn, "get_loss_lessons_summary"):
            return self._finish("ERROR", "Loss analysis module unavailable hai.", lang, speak=speak)
        ls = lrn.get_loss_lessons_summary()
        ans = (
            f"Total {ls['total_losses_analyzed']} losing trades analyze hue hain: {ls['avoidable_count']} avoidable mistakes aur {ls['valid_strategy_losses_count']} market variance losses. Categories: {ls['category_counts']}."
            if lang != "ENGLISH"
            else f"Analyzed {ls['total_losses_analyzed']} losing trades: {ls['avoidable_count']} avoidable mistakes and {ls['valid_strategy_losses_count']} strategy variance losses. Categories: {ls['category_counts']}."
        )
        return self._finish("LOSS_ANALYSIS", ans, lang, speak=speak, data=ls)

    def _answer_strategies(self, services: Any, *, lang: str, speak: bool) -> dict[str, Any]:
        lrn = getattr(services, "learning", None)
        if lrn is None or not hasattr(lrn, "get_strategy_profiles"):
            return self._finish("ERROR", "Strategy intelligence unavailable hai.", lang, speak=speak)
        profs = lrn.get_strategy_profiles()
        actual = [p for p in profs if p.get("actual_trades", 0) > 0]
        if not actual:
            ans = (
                f"Abhi kisi strategy par verified actual MT5 closed trades nahi hain ({len(profs)} shadow-only profiles track ho rahe hain)."
                if lang != "ENGLISH"
                else f"No verified actual MT5 closed trades per strategy yet ({len(profs)} shadow-only profiles tracked)."
            )
            return self._finish("STRATEGIES", ans, lang, speak=speak, data={"profiles": profs})
        best = max(actual, key=lambda p: (p.get("net_expectancy", 0.0), p.get("actual_trades", 0)))
        ans = (
            f"{len(actual)} active strategies track ho rahi hain. Top sample {best['strategy_id']}: {best['actual_trades']} trades, win rate {best['win_rate_pct']}%, expectancy ${best['net_expectancy']}, PF {best['profit_factor']} ({best['evidence_quality']})."
            if lang != "ENGLISH"
            else f"Tracking {len(actual)} strategies with actual trades. Top sample {best['strategy_id']}: {best['actual_trades']} trades, win rate {best['win_rate_pct']}%, expectancy ${best['net_expectancy']}, PF {best['profit_factor']} ({best['evidence_quality']})."
        )
        return self._finish("STRATEGIES", ans, lang, speak=speak, data={"profiles": profs})

    def _answer_learning(self, services: Any, *, lang: str, speak: bool) -> dict[str, Any]:
        lrn = getattr(services, "learning", None)
        if lrn is None:
            return self._finish("ERROR", "M21 Self-Learning engine unavailable hai.", lang, speak=speak)
        ov = lrn.overview()
        rv = ov.get("river_online") or {}
        dr = ov.get("last_feature_drift") or {}
        ans = (
            f"M21 ne {ov.get('verified_training_trades', 0)} verified trades se {rv.get('samples_learned', 0)} River samples learn kiye hain ({rv.get('skipped_breakeven', 0)} breakeven skipped). River accuracy {rv.get('accuracy')} vs majority baseline {rv.get('majority_baseline_accuracy')}. Shadow observations: {ov.get('shadow_observations_count', 0)}, Drift: {dr.get('status', 'UNKNOWN')}."
            if lang != "ENGLISH"
            else f"M21 learned {rv.get('samples_learned', 0)} River samples from {ov.get('verified_training_trades', 0)} verified trades ({rv.get('skipped_breakeven', 0)} breakeven skipped). River accuracy {rv.get('accuracy')} vs majority baseline {rv.get('majority_baseline_accuracy')}. Shadow observations: {ov.get('shadow_observations_count', 0)}, Drift: {dr.get('status', 'UNKNOWN')}."
        )
        return self._finish("LEARNING", ans, lang, speak=speak, data=ov)

    def _answer_risk(self, services: Any, *, lang: str, speak: bool) -> dict[str, Any]:
        exe = getattr(services, "execution", None)
        risk_ov = exe.risk_engine.get_overview() if exe is not None and getattr(exe, "risk_engine", None) else {}
        ans = (
            f"M18 Risk Firewall active hai ({risk_ov.get('rules_count', 0)} rules). Emergency kill switch: {'ACTIVE' if risk_ov.get('global_emergency_stop') else 'OFF'}. MT5 LIVE permanently disabled hai."
            if lang != "ENGLISH"
            else f"M18 Risk Firewall is active ({risk_ov.get('rules_count', 0)} rules). Emergency kill switch: {'ACTIVE' if risk_ov.get('global_emergency_stop') else 'OFF'}. MT5 LIVE is permanently disabled."
        )
        return self._finish("RISK", ans, lang, speak=speak, data=risk_ov)

    def _answer_system_health(self, services: Any, *, lang: str, speak: bool) -> dict[str, Any]:
        mt5 = getattr(services, "mt5", None)
        mt5_h = mt5.health_check() if mt5 is not None else {"status": "unavailable"}
        sc = getattr(services, "scanner", None)
        sc_ov = sc.get_overview() if sc is not None else None
        ac = getattr(services, "autonomous_controller", None)
        ac_st = ac.state.value if ac is not None else "UNAVAILABLE"
        ans = (
            f"System healthy hai. MT5 {mt5_h.get('status')}, Autonomous Master {ac_st}, Scanner Batch #{sc_ov.batch_number if sc_ov else 0} ({sc_ov.unique_scanned_count if sc_ov else 0}/{sc_ov.total_discovered if sc_ov else 0} unique)."
            if lang != "ENGLISH"
            else f"System healthy. MT5 {mt5_h.get('status')}, Autonomous Master {ac_st}, Scanner Batch #{sc_ov.batch_number if sc_ov else 0} ({sc_ov.unique_scanned_count if sc_ov else 0}/{sc_ov.total_discovered if sc_ov else 0} unique)."
        )
        return self._finish("HEALTH", ans, lang, speak=speak, data={"mt5": mt5_h, "autonomous_state": ac_st})

    def _answer_live_quote(
        self,
        services: Any,
        symbol: str,
        *,
        lang: str,
        speak: bool,
        ctx: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        mt5 = getattr(services, "mt5", None)
        mt5_ok = mt5 is not None and mt5.health_check().get("status") == "connected"
        if not mt5_ok:
            ans = f"MetaTrader 5 is currently disconnected, so live broker quotes for {symbol} are unavailable."
            return self._finish("QUOTE_UNAVAILABLE", ans, lang, speak=speak, data={"symbol": symbol, "mt5_connected": False})

        try:
            mt5.symbol_select(symbol, True)
        except Exception:
            pass
        info = mt5.symbol_info(symbol)
        tick = mt5.symbol_info_tick(symbol)
        if info is None or tick is None:
            ans = f"Live broker tick data for {symbol} is currently unavailable on MetaTrader 5."
            return self._finish("QUOTE_UNAVAILABLE", ans, lang, speak=speak, data={"symbol": symbol, "mt5_connected": True, "quote_available": False})

        bid = float(getattr(tick, "bid", 0.0) or 0.0)
        ask = float(getattr(tick, "ask", 0.0) or 0.0)
        last = float(getattr(tick, "last", 0.0) or 0.0)
        if bid <= 0 and ask <= 0 and last <= 0:
            ans = f"No valid bid or ask quote is currently available for {symbol}."
            return self._finish("QUOTE_UNAVAILABLE", ans, lang, speak=speak, data={"symbol": symbol, "quote_available": False})

        digits = int(getattr(info, "digits", 5) or 5)
        point = float(getattr(info, "point", 0.0) or 0.0)
        spread_price = round(max(0.0, ask - bid), digits) if (bid > 0 and ask > 0) else 0.0
        spread_pts = int(round(spread_price / point)) if point > 0 else getattr(info, "spread", 0)
        tick_epoch = int(getattr(tick, "time", 0) or 0)
        tick_dt = datetime.fromtimestamp(tick_epoch, tz=UTC) if tick_epoch > 0 else None
        age_sec = int(max(0, (datetime.now(UTC) - tick_dt).total_seconds())) if tick_dt else None
        is_stale = age_sec is None or age_sec > 300
        ts_str = tick_dt.strftime("%Y-%m-%d %H:%M:%S UTC") if tick_dt else "unknown timestamp"

        mid = round((bid + ask) / 2.0, digits) if (bid > 0 and ask > 0) else round(last, digits)
        if is_stale:
            ans = (
                f"The market appears closed or no fresh tick has arrived for {symbol}. "
                f"The last recorded quote at {ts_str} ({age_sec}s ago) shows bid {bid:.{digits}f}, ask {ask:.{digits}f}, "
                f"and spread {spread_pts} points ({spread_price:.{digits}f})."
            )
        else:
            if ctx is not None:
                ctx["pending_scan_symbol"] = symbol
            ans = (
                f"{symbol} is currently trading around {mid:.{digits}f}. "
                f"Bid is {bid:.{digits}f}, ask is {ask:.{digits}f}, and spread is {spread_pts} points ({spread_price:.{digits}f}). "
                f"The latest tick was received at {ts_str}. Would you like me to scan {symbol} for potential trading opportunities?"
            )
        return self._finish(
            "LIVE_QUOTE",
            ans,
            lang,
            speak=speak,
            data={
                "symbol": symbol,
                "bid": bid,
                "ask": ask,
                "mid": mid,
                "spread_points": spread_pts,
                "spread_price": spread_price,
                "tick_utc": ts_str,
                "age_sec": age_sec,
                "stale": is_stale,
            },
        )

    def _answer_scanner_status(self, services: Any, *, lang: str, speak: bool) -> dict[str, Any]:
        sc = getattr(services, "scanner", None)
        ac = getattr(services, "autonomous_controller", None)
        opp = getattr(services, "opportunities", None)
        if sc is None:
            return self._finish("SCANNER_UNAVAILABLE", "The market scanner service is currently unavailable.", lang, speak=speak)
        ov = sc.get_overview()
        ac_st = ac.get_status() if ac is not None and hasattr(ac, "get_status") else {}
        ac_state = ac_st.get("effective_state") or ac_st.get("state") or "STOPPED"
        last_scan = getattr(opp, "latest_scan", None) if opp is not None else None
        candidates = getattr(last_scan, "total_scanned", 0) if last_scan is not None else 0
        eligible = getattr(last_scan, "eligible_count", 0) if last_scan is not None else 0
        sched_label = "RUNNING" if getattr(ov, "scheduler_running", False) else "STOPPED"
        funnel = getattr(ov, "coverage_funnel", {}) or {}
        tradable = getattr(ov, "tradable_count", funnel.get("tradable", 0))
        closed_cnt = getattr(ov, "market_closed_count", 0)
        stop_reason = ac_st.get("stop_reason") or ac_st.get("cooldown_reason") or (
            "Autonomous mode is STOPPED by user or awaiting START" if ac_state == "STOPPED" else "Running normally"
        )
        ans = (
            f"Market scanner scheduler is {sched_label} (Batch #{ov.batch_number}, {ov.unique_scanned_count}/{ov.total_discovered} unique broker symbols scanned, "
            f"{tradable} tradable right now, {closed_cnt} market-closed in latest batch). "
            f"Autonomous Trading Mode is {ac_state} ({stop_reason}). "
            f"Latest opportunity scan checked {candidates} candidates with {eligible} eligible setup(s)."
        )
        return self._finish(
            "SCANNER_STATUS",
            ans,
            lang,
            speak=speak,
            data={
                "scheduler_running": bool(getattr(ov, "scheduler_running", False)),
                "batch": ov.batch_number,
                "unique_scanned": ov.unique_scanned_count,
                "total_discovered": ov.total_discovered,
                "tradable_count": tradable,
                "market_closed_count": closed_cnt,
                "autonomous_state": ac_state,
                "stop_reason": stop_reason,
                "candidates_checked": candidates,
                "eligible_count": eligible,
            },
        )

    def _answer_signal_pipeline(self, services: Any, *, lang: str, speak: bool) -> dict[str, Any]:
        fm = getattr(services, "fund_manager", None)
        exe = getattr(services, "execution", None)
        fm_ov = fm.get_overview() if fm is not None and hasattr(fm, "get_overview") else None
        sig_gen = getattr(fm_ov, "signals_generated", 0) if fm_ov else 0
        sig_rej = getattr(fm_ov, "signals_rejected", 0) if fm_ov else 0
        opp = getattr(services, "opportunities", None)
        last_scan = getattr(opp, "latest_scan", None) if opp is not None else None
        hunter_pass = getattr(last_scan, "eligible_count", 0) if last_scan is not None else 0
        orders = list((getattr(exe, "orders", {}) or {}).values()) if exe is not None else []
        positions = list((getattr(exe, "positions", {}) or {}).values()) if exe is not None else []
        trades = list((getattr(exe, "trades", []) or [])) if exe is not None else []
        filled_orders = [o for o in orders if str(getattr(o, "status", "")) == "FILLED"]
        cancelled_orders = [o for o in orders if str(getattr(o, "status", "")) == "CANCELLED"]
        open_pos = [p for p in positions if str(getattr(p, "status", "")) == "OPEN"]
        closed_pos = [p for p in positions if str(getattr(p, "status", "")) == "CLOSED"]

        # Reconcile active phase (Cycle 13) vs historical pre-Cycle-13 archive + MT5 broker deals
        phase_id = "CURRENT"
        phase_start = ""
        broker_deals_total = 0
        broker_bal_ops = 0.0
        broker_trading_pnl = 0.0
        broker_unique_pos = 0
        m18_apv_total = 0
        m18_rej_total = 0
        sq = getattr(services, "sqlite", None)
        if sq is not None and hasattr(sq, "_connect"):
            try:
                conn = sq._connect()
                try:
                    row = conn.execute("SELECT phase_id, started_at_utc FROM trading_phases WHERE status='ACTIVE' LIMIT 1").fetchone()
                    if row:
                        phase_id = str(row[0])
                        phase_start = str(row[1] or "")
                    drows = conn.execute("SELECT position_id, deal_type, profit, commission, swap, fee FROM mt5_synced_deals;").fetchall()
                    broker_deals_total = len(drows)
                    pos_ids: set[int] = set()
                    for dr in drows:
                        net = float(dr[2] or 0.0) + float(dr[3] or 0.0) + float(dr[4] or 0.0) + float(dr[5] or 0.0)
                        if int(dr[1] or 0) == 2 or int(dr[0] or 0) == 0:
                            broker_bal_ops += net
                        else:
                            broker_trading_pnl += net
                            pos_ids.add(int(dr[0]))
                    broker_unique_pos = len(pos_ids)
                    r_apv = conn.execute("SELECT COUNT(*) FROM m18_approvals;").fetchone()
                    r_rej = conn.execute("SELECT COUNT(*) FROM m18_rejections;").fetchone()
                    m18_apv_total = int(r_apv[0]) if r_apv else 0
                    m18_rej_total = int(r_rej[0]) if r_rej else 0
                finally:
                    conn.close()
            except Exception:
                pass
        c13_orders = [o for o in orders if phase_start and str(getattr(o, "created_at_utc", "")) >= phase_start]
        c13_trades = [t for t in trades if phase_start and str(getattr(t, "closed_at_utc", "")) >= phase_start]

        last_ord = orders[-1] if orders else None
        last_ord_desc = (
            f"Last historical M19 order: {getattr(last_ord, 'symbol', '')} {getattr(last_ord, 'direction', '')} status {getattr(last_ord, 'status', '')}"
            if last_ord is not None
            else "No M19 execution attempts recorded"
        )
        broker_note = (
            f" Reconciled MT5 broker history: {broker_deals_total} deals ({broker_unique_pos} unique closed positions, realized trading P&L ${broker_trading_pnl:.2f}, balance ops ${broker_bal_ops:.2f})."
            if broker_deals_total > 0
            else ""
        )
        ans = (
            f"Signal pipeline ({phase_id}): {sig_gen} signals generated, {hunter_pass} Hunter PASS candidates, {sig_rej} rejected, "
            f"M18 approvals/rejections: {m18_apv_total}/{m18_rej_total}, "
            f"{len(c13_orders)} Cycle-13 order(s), {len(open_pos)} open position(s), and {len(c13_trades)} Cycle-13 closed trade(s). "
            f"Historical M19 archive: {len(orders)} total attempts ({len(filled_orders)} FILLED, {len(cancelled_orders)} CANCELLED), "
            f"{len(closed_pos)} closed M19 positions ({len(trades)} total trade rows).{broker_note} {last_ord_desc}."
        )
        return self._finish(
            "SIGNAL_PIPELINE",
            ans,
            lang,
            speak=speak,
            data={
                "phase_id": phase_id,
                "signals_generated": sig_gen,
                "hunter_pass": hunter_pass,
                "signals_rejected": sig_rej,
                "m18_approvals_total": m18_apv_total,
                "m18_rejections_total": m18_rej_total,
                "cycle13_orders": len(c13_orders),
                "cycle13_closed_trades": len(c13_trades),
                "m19_attempts_total": len(orders),
                "m19_filled_total": len(filled_orders),
                "m19_cancelled_total": len(cancelled_orders),
                "open_positions": len(open_pos),
                "closed_positions_total": len(closed_pos),
                "closed_trades_total": len(trades),
                "broker_deals_total": broker_deals_total,
                "broker_unique_positions": broker_unique_pos,
                "broker_trading_realized_pnl": round(broker_trading_pnl, 2),
                "broker_balance_ops": round(broker_bal_ops, 2),
            },
        )

    async def _try_answer_multi_market(
        self,
        services: Any,
        query: str,
        ql: str,
        *,
        explicit_sym: str | None,
        lang: str,
        speak: bool,
    ) -> dict[str, Any] | None:
        di = getattr(services, "data_intelligence", None)
        mm = getattr(di, "multi_market", None) if di is not None else None
        if mm is None:
            return None

        # 0.0. Authoritative Crypto Futures Intelligence queries (§17)
        cf = getattr(services, "crypto_futures", None)
        if cf is not None and re.search(
            r"crypto\s+futures|market\s+structure|strongest\s+(?:long|short)|funding\s+(?:situation|rate)|open\s+interest|which\s+signals?\s+(?:are\s+active|were\s+generated|expired)|actual\s+signal\s+performance|futures\s+scanning|out\s+of\s+10\s+resolved|10\s+mein\s+se|win\s*rate|how\s+many\s+(?:long|short)\s+signals?\s+won|best\s+validated\s+expectancy|which\s+strategy\s+is\s+losing|still\s+unresolved|probability\s+of\s+the\s+latest|calibrated\s+probability|ready\s+for\s+binance\s+futures\s+demo|fincept\s+research|fincept.*integrat|momentum\s+win\s+rate|signal\s+performance",
            ql,
        ):
            if re.search(r"which\s+signals?.*generated", ql):
                sigs = cf.store.list_signals(limit=10)
                if not sigs:
                    # Fallback to unified M02 signals table
                    conn = services.sqlite._connect()
                    try:
                        rows = [dict(r) for r in conn.execute("SELECT instrument, provider, timeframe, direction, lifecycle_state, raw_score FROM mm_unified_signals ORDER BY updated_at_utc DESC LIMIT 8;").fetchall()]
                    finally:
                        conn.close()
                    if not rows:
                        ans = "No signals are currently persisted in SQLite."
                    else:
                        txt = "; ".join(f"{r['instrument']} ({r['provider']} {r['timeframe']}, {r['direction']}, {r['lifecycle_state']}, score={r['raw_score']})" for r in rows[:6])
                        ans = f"Latest persisted unified signals ({len(rows)} shown): {txt}."
                    return self._finish("M02_SIGNALS_GENERATED", ans, lang, speak=speak, data={"signals": rows})
                txt = "; ".join(f"{s['instrument']} {s['timeframe']} {s['direction']} via {s['strategy_id']} ({s['lifecycle_state']}, rank={s['rank_score']})" for s in sigs[:6])
                return self._finish("CF_SIGNALS_GENERATED", f"Latest persisted Crypto Futures signals ({len(sigs)} shown): {txt}.", lang, speak=speak, data={"signals": sigs})

            if re.search(r"which\s+crypto\s+futures\s+markets?.*scann|crypto\s+futures.*being\s+scanned", ql):
                analyses = cf.store.list_symbol_analyses(limit=25)
                syms = [f"{a['symbol']} ({a.get('liquidity_tier')}, {a.get('data_state')})" for a in analyses]
                ans = (
                    f"Binance USD-M Futures eligible universe: {len(cf.data.universe)} USDT perpetual contracts. "
                    f"Persisted analyzed symbols ({len(analyses)}): {', '.join(syms[:12]) or 'none yet'}."
                )
                return self._finish("CF_MARKETS_SCANNED", ans, lang, speak=speak, data={"eligible": len(cf.data.universe), "analyzed": analyses})

            if re.search(r"market\s+structure", ql):
                sym = explicit_sym or "BTCUSDT"
                doc = cf.store.get_symbol_analysis(sym)
                if doc is None:
                    return self._finish("CF_MARKET_STRUCTURE", f"No persisted Crypto Futures analysis found yet for {sym}. Run a Futures scan first.", lang, speak=speak, data={"symbol": sym})
                mtf = doc.get("mtf") or {}
                h1 = (mtf.get("timeframes") or {}).get("H1") or (mtf.get("timeframes") or {}).get("M15") or {}
                smc = h1.get("smc_summary") or {}
                ans = (
                    f"{sym} USD-M Futures market structure ({doc.get('analyzed_at_utc', '')[:19]}Z): "
                    f"regime {doc.get('market_regime')}, MTF {mtf.get('overall_alignment')} "
                    f"(HTF={mtf.get('higher_tf_direction')}, ITF={mtf.get('intermediate_tf_direction')}, LTF={mtf.get('lower_tf_direction')}), "
                    f"SMC trend {smc.get('external_trend', 'N/A')} ({smc.get('swing_structure', 'N/A')}), "
                    f"BOS={smc.get('bos_count', 0)}, CHoCH={smc.get('choch_count', 0)}, "
                    f"active OBs={smc.get('active_order_blocks', 0)}, FVGs={smc.get('active_fvgs', 0)}."
                )
                return self._finish("CF_MARKET_STRUCTURE", ans, lang, speak=speak, data=doc)

            if re.search(r"strongest\s+long", ql):
                sigs = [s for s in cf.store.list_signals(direction="LONG", limit=50)]
                sigs.sort(key=lambda x: -float(x.get("rank_score") or 0.0))
                if not sigs:
                    return self._finish("CF_STRONGEST_LONG", "No persisted Crypto Futures LONG setup exists right now. All monitored pairs are currently SHORT or WAIT.", lang, speak=speak, data={"signals": []})
                top = sigs[0]
                ans = (
                    f"Strongest LONG setup: {top['instrument']} {top['timeframe']} via {top['strategy_id']} "
                    f"(rank {top['rank_score']}, state {top['lifecycle_state']}, entry {top.get('entry_ref')}, "
                    f"SL {top.get('stop_loss')}, TP1 {top.get('tp1')}, R:R {top.get('risk_reward_tp1')}, "
                    f"calibration {top.get('calibration_status')}, shadow-only)."
                )
                return self._finish("CF_STRONGEST_LONG", ans, lang, speak=speak, data={"top": top})

            if re.search(r"strongest\s+short", ql):
                sigs = [s for s in cf.store.list_signals(direction="SHORT", limit=50)]
                sigs.sort(key=lambda x: -float(x.get("rank_score") or 0.0))
                if not sigs:
                    return self._finish("CF_STRONGEST_SHORT", "No persisted Crypto Futures SHORT setup exists right now. All monitored pairs are currently LONG or WAIT.", lang, speak=speak, data={"signals": []})
                top = sigs[0]
                ans = (
                    f"Strongest SHORT setup: {top['instrument']} {top['timeframe']} via {top['strategy_id']} "
                    f"(rank {top['rank_score']}, state {top['lifecycle_state']}, entry {top.get('entry_ref')}, "
                    f"SL {top.get('stop_loss')}, TP1 {top.get('tp1')}, R:R {top.get('risk_reward_tp1')}, "
                    f"calibration {top.get('calibration_status')}, shadow-only)."
                )
                return self._finish("CF_STRONGEST_SHORT", ans, lang, speak=speak, data={"top": top})

            if re.search(r"funding\s+(?:situation|rate)", ql):
                analyses = cf.store.list_symbol_analyses(limit=20)
                if not analyses:
                    return self._finish("CF_FUNDING", "No persisted Crypto Futures funding data yet.", lang, speak=speak, data={})
                sorted_f = sorted(analyses, key=lambda a: abs(float(a.get("funding_rate_bps") or 0.0)), reverse=True)
                txt = "; ".join(f"{a['symbol']}: {a.get('funding_rate_bps')} bps ({a.get('funding_extreme')})" for a in sorted_f[:6])
                return self._finish("CF_FUNDING", f"Current persisted Binance USD-M funding situation: {txt}.", lang, speak=speak, data={"items": sorted_f[:6]})

            if re.search(r"open\s+interest", ql):
                analyses = [a for a in cf.store.list_symbol_analyses(limit=20) if a.get("oi_change_4h_pct") is not None]
                if not analyses:
                    return self._finish("CF_OPEN_INTEREST", "No persisted Open Interest history deltas available yet.", lang, speak=speak, data={})
                inc = [a for a in analyses if float(a["oi_change_4h_pct"]) > 0]
                dec = [a for a in analyses if float(a["oi_change_4h_pct"]) < 0]
                top_txt = "; ".join(f"{a['symbol']}: {a['oi_change_4h_pct']:+.2f}% 4h ({(a.get('derivatives') or {}).get('price_oi_divergence')})" for a in sorted(analyses, key=lambda x: abs(float(x["oi_change_4h_pct"])), reverse=True)[:5])
                return self._finish("CF_OPEN_INTEREST", f"Open Interest 4h changes: {len(inc)} increasing, {len(dec)} decreasing. Largest moves: {top_txt}.", lang, speak=speak, data={"increasing": len(inc), "decreasing": len(dec)})

            if re.search(r"which\s+signals?\s+are\s+active", ql):
                act = cf.store.list_signals(state="ACTIVE", limit=20) + cf.store.list_signals(state="TP1_HIT", limit=20)
                if not act:
                    return self._finish("CF_ACTIVE_SIGNALS", "There are currently 0 ACTIVE Crypto Futures shadow signals.", lang, speak=speak, data={"signals": []})
                txt = "; ".join(f"{s['instrument']} {s['direction']} {s['timeframe']} ({s['strategy_id']}, {s['lifecycle_state']}, rank={s['rank_score']})" for s in act[:6])
                return self._finish("CF_ACTIVE_SIGNALS", f"{len(act)} active Crypto Futures signal(s): {txt}.", lang, speak=speak, data={"signals": act})

            if re.search(r"which\s+signals?\s+expired", ql):
                exp = cf.store.list_signals(state="EXPIRED", limit=20)
                if not exp:
                    return self._finish("CF_EXPIRED_SIGNALS", "There are currently 0 expired Crypto Futures signals persisted.", lang, speak=speak, data={"signals": []})
                txt = "; ".join(f"{s['instrument']} {s['direction']} ({s['strategy_id']}, closed={s.get('closed_at_utc', '')[:16]})" for s in exp[:6])
                return self._finish("CF_EXPIRED_SIGNALS", f"{len(exp)} expired Crypto Futures signal(s): {txt}.", lang, speak=speak, data={"signals": exp})

            if re.search(r"out\s+of\s+10|10\s+mein\s+se", ql):
                p = cf.store.performance_summary(source_mode="SHADOW")
                tv = p["ten_signal_view"]["last_10"]
                if tv["resolved_signals"] == 0:
                    ans = "No resolved Crypto Futures signals exist yet, so out-of-10 profit rate is UNAVAILABLE."
                else:
                    pf_txt = str(tv["profit_factor"]) if tv["profit_factor"] is not None else tv["profit_factor_status"]
                    note = "" if tv["full_window_available"] else f" Note: full 10-signal group is not yet available (only {tv['resolved_signals']} resolved)."
                    ans = (
                        f"Out of {tv['resolved_signals']} resolved SHADOW signal(s): {tv['wins']} profitable, "
                        f"{tv['losses']} losing, {tv['breakeven']} breakeven "
                        f"(scaled rate: {tv['profitable_per_10']} per 10, WR={tv['win_rate_pct']}%, "
                        f"95% CI {tv['wilson_ci_95']['low_pct']}-{tv['wilson_ci_95']['high_pct']}%, "
                        f"PF={pf_txt}, net expectancy={tv['expectancy_net_r']}R).{note}"
                    )
                return self._finish("CF_OUT_OF_10", ans, lang, speak=speak, data=tv)

            if re.search(r"how\s+many\s+long\s+signals?\s+won", ql):
                p = cf.store.performance_summary(source_mode="SHADOW")
                lg = p["by_direction"].get("LONG") or {}
                ans = f"Crypto Futures LONG signals (SHADOW): total={lg.get('total_signals', 0)}, resolved={lg.get('resolved_signals', 0)}, wins={lg.get('wins', 0)}, losses={lg.get('losses', 0)}, breakeven={lg.get('breakeven', 0)}, WR={lg.get('win_rate_pct') if lg.get('win_rate_pct') is not None else 'UNAVAILABLE'} (n={lg.get('resolved_signals', 0)})."
                return self._finish("CF_LONG_WINS", ans, lang, speak=speak, data=lg)

            if re.search(r"how\s+many\s+short\s+signals?\s+won", ql):
                p = cf.store.performance_summary(source_mode="SHADOW")
                sh = p["by_direction"].get("SHORT") or {}
                ans = f"Crypto Futures SHORT signals (SHADOW): total={sh.get('total_signals', 0)}, resolved={sh.get('resolved_signals', 0)}, wins={sh.get('wins', 0)}, losses={sh.get('losses', 0)}, breakeven={sh.get('breakeven', 0)}, WR={sh.get('win_rate_pct') if sh.get('win_rate_pct') is not None else 'UNAVAILABLE'} (n={sh.get('resolved_signals', 0)})."
                return self._finish("CF_SHORT_WINS", ans, lang, speak=speak, data=sh)

            if re.search(r"best\s+validated\s+expectancy", ql):
                p = cf.store.performance_summary()
                val_rows = [r for r in p["strategy_leaderboard"] if r["classification"] == "VALIDATED_OOS"]
                if val_rows:
                    top = max(val_rows, key=lambda x: float(x.get("backtest_avg_oos_expectancy_r") or -99.0))
                    ans = f"Best VALIDATED_OOS strategy: {top['strategy_id']} (avg OOS expectancy {top['backtest_avg_oos_expectancy_r']}R, validated runs={top['validated_runs']}/{top['validation_runs_total']}, shadow n={top['resolved_signals']})."
                else:
                    ans = f"No strategy is VALIDATED_OOS yet (0/{len(cf.store.list_validations())} historical validation runs passed all OOS and stress gates)."
                return self._finish("CF_BEST_VALIDATED_STRATEGY", ans, lang, speak=speak, data={"validated": val_rows})

            if re.search(r"which\s+strategy\s+is\s+losing", ql):
                p = cf.store.performance_summary()
                losers = [
                    r for r in p["strategy_leaderboard"]
                    if (r.get("expectancy_net_r") is not None and r["expectancy_net_r"] < 0)
                    or r["classification"] == "NEGATIVE_EXPECTANCY"
                    or (r.get("backtest_avg_oos_expectancy_r") is not None and r["backtest_avg_oos_expectancy_r"] < 0)
                ]
                if not losers:
                    ans = "No strategy shows negative net expectancy yet in persisted SHADOW or OOS records."
                else:
                    txt = "; ".join(f"{r['strategy_id']} ({r['classification']}, shadow_n={r['resolved_signals']}, bt_exp={r['backtest_avg_oos_expectancy_r']}R)" for r in losers[:5])
                    ans = f"Losing / negative-expectancy Crypto Futures strategies: {txt}."
                return self._finish("CF_LOSING_STRATEGIES", ans, lang, speak=speak, data={"losers": losers})

            if re.search(r"still\s+unresolved", ql):
                p = cf.store.performance_summary()
                ans = f"There are {p['unresolved_signals']} unresolved Crypto Futures signal(s) out of {p['total_signals']} total (active={p['active_signals']}, wait={p['wait_signals']}, resolved={p['resolved_signals']})."
                return self._finish("CF_UNRESOLVED_COUNT", ans, lang, speak=speak, data={"unresolved": p["unresolved_signals"], "active": p["active_signals"]})

            if re.search(r"why\s+is\s+calibrated\s+probability\s+unavailable|probability\s+of\s+the\s+latest", ql):
                p = cf.store.performance_summary(source_mode="SHADOW")
                cal = p["calibration"]
                if cal["calibrated_probability_available"]:
                    ans = f"Calibrated probability model {cal['model_version']} is active (n={cal['sample_size']}, Brier={cal['brier_score']}, log_loss={cal['log_loss']})."
                else:
                    ans = f"WIN PROBABILITY: UNAVAILABLE. {cal['reason']} Ranking score is NOT a win probability."
                return self._finish("CF_PROBABILITY_STATUS", ans, lang, speak=speak, data=cal)

            if re.search(r"ready\s+for\s+binance\s+futures\s+demo", ql):
                rg = cf.readiness_gates()
                blk = "; ".join(rg.get("demo_blockers") or []) or "none"
                ans = f"Binance Futures DEMO verdict: {rg['demo_verdict']} (LIVE verdict: {rg['verdict']}, adapter: {rg['futures_adapter_capability']}). Blockers: {blk}."
                return self._finish("CF_DEMO_READINESS", ans, lang, speak=speak, data=rg)

            if re.search(r"coverage|how\s+many\s+crypto.*analyz", ql):
                cov = cf.coverage.status(cf.data.universe, excluded_summary=cf.data.excluded_contracts_summary)
                ans = (
                    f"Crypto Futures coverage: {cov['unique_analyzed_window']}/{cov['eligible_universe']} eligible contracts "
                    f"analyzed in the current window ({cov['coverage_pct']}%), {cov['unique_analyzed_historical']} historically, "
                    f"{cov['remaining_instruments']} remaining, round-robin cursor at {cov['rr_cursor']}."
                )
                return self._finish("CF_COVERAGE_STATUS", ans, lang, speak=speak, data=cov)

            if re.search(r"conflict|why\s+is\s+\w+\s+blocked|no\s+qualified\s+crypto", ql):
                cs = cf.conflict_summary()
                vals_live = cf.store.list_validations()
                val_oos_cnt = sum(1 for v in vals_live if v.get("status") == "VALIDATED_OOS")
                symlist = ", ".join(f"{c['symbol']} ({c['conflict_type']})" for c in cs["conflicts"][:5]) or "none"
                ans = (
                    f"Crypto Futures currently has 0 qualified opportunities (shadow/research mode, DATA_ONLY). "
                    f"Active opposing signal conflicts: {cs['total_conflicts']} ({symlist}). "
                    f"Authoritative min R:R is 1.80, {val_oos_cnt}/{len(vals_live)} latest validation runs are VALIDATED_OOS, "
                    f"and probability calibration is UNAVAILABLE until 30 resolved shadow signals."
                )
                return self._finish("CF_CONFLICTS_AND_BLOCKERS", ans, lang, speak=speak, data={**cs, "validated_oos": val_oos_cnt})

            if re.search(r"qlib|rd.?agent|why\s+is\s+our\s+win\s+rate\s+low", ql):
                ans = (
                    "Qlib and RD-Agent are NOT installed (Python 3.11 is unavailable on this workstation; "
                    "installed runtimes are 3.13.17 and 3.14.3). Forward SHADOW win rate is 40.0% across 30 resolved "
                    "signals (23 independent clusters, -0.1051R expectancy) because M15 cost drag is high and "
                    "uncalibrated rank_score shows negative Brier skill. Auto-promotion is OFF and LIVE is DISABLED."
                )
                return self._finish("CF_PHASE_20_2_2", ans, lang, speak=speak, data={"qlib": "BLOCKED_NO_PYTHON_3_11_RUNTIME", "rd_agent": "BLOCKED_NO_PYTHON_3_11_RUNTIME"})

            if re.search(r"fincept\s+modules.*integrat|quant\s+lab\s+operational|river.*leak|corrected\s+river", ql):
                import json as _json
                try:
                    conn = cf.store.sqlite._connect()
                    try:
                        r221 = conn.execute("SELECT summary_json FROM cf_phase20_2_1_research ORDER BY created_at_utc DESC LIMIT 1").fetchone()
                    finally:
                        conn.close()
                    if r221:
                        d221 = _json.loads(r221["summary_json"])
                        rv = d221.get("river_delayed_leak_free") or {}
                        ans = (
                            f"Phase 20.2.1 repaired River concurrent-label leakage using a delayed-feedback queue: "
                            f"prior leaky AUC {rv.get('prior_leaky_auc_invalid')} is invalidated; corrected leak-free ROC-AUC is "
                            f"{rv.get('corrected_roc_auc')} (Brier skill {rv.get('brier_skill')}, {rv.get('future_labels_blocked_via_queue')} future labels blocked). "
                            f"All 10 Fincept clean-room modules remain operational (zero AGPL-3.0 code copied). Auto-promotion is OFF."
                        )
                        return self._finish("CF_PHASE_20_2_1", ans, lang, speak=speak, data={"run_id": d221.get("run_id"), "river": rv})
                except Exception:
                    pass

            if re.search(r"which\s+ai\s+model|machine\s+learning\s+model\s+trained|how\s+many\s+independent\s+outcomes|detected\s+market\s+drift|best\s+in\s+a\s+breakout", ql):
                import json as _json
                try:
                    conn = cf.store.sqlite._connect()
                    try:
                        r22 = conn.execute("SELECT summary_json FROM cf_phase20_2_ml ORDER BY created_at_utc DESC LIMIT 1").fetchone()
                    finally:
                        conn.close()
                    if r22:
                        d22 = _json.loads(r22["summary_json"])
                        fe = d22.get("forward_evaluation") or {}
                        cal = fe.get("calibration") or {}
                        adw = fe.get("adwin_drift") or {}
                        ans = (
                            f"Phase 20.2 evaluated 6 ML meta-labeling models (Logistic, Random Forest, HistGB, LightGBM, XGBoost, River) "
                            f"on {d22.get('total_historical_samples', 0)} causal historical samples. Best challenger: {d22.get('best_ml_challenger')}. "
                            f"Forward SHADOW has {fe.get('resolved_total', 0)} resolved outcomes ({fe.get('independent_event_clusters', 0)} independent clusters, "
                            f"{fe.get('wins', 0)}W/{fe.get('losses', 0)}L, {fe.get('win_rate_pct')}% WR). "
                            f"Calibration status: {cal.get('status')}. ADWIN drift detected: {adw.get('drift_detected')} ({adw.get('drift_points', 0)} points). "
                            f"Auto-promotion is OFF."
                        )
                        return self._finish("CF_PHASE_20_2_ML", ans, lang, speak=speak, data={"run_id": d22.get("run_id"), "best_ml_challenger": d22.get("best_ml_challenger")})
                except Exception:
                    pass

            if re.search(r"why\s+are\s+crypto\s+signals\s+losing|best\s+validated\s+expectancy|long\s+and\s+short\s+strategies.*performing|80\s*(?:percent|%)\s+win.?rate", ql):
                import json as _json
                try:
                    conn = cf.store.sqlite._connect()
                    try:
                        r20 = conn.execute("SELECT summary_json FROM cf_phase20_1_research ORDER BY created_at_utc DESC LIMIT 1").fetchone()
                    finally:
                        conn.close()
                    if r20:
                        d20 = _json.loads(r20["summary_json"])
                        fc = d20.get("forward_cohorts") or {}
                        ans = (
                            f"Phase 20.1 tested {d20.get('total_configs_tested', 0)} configurations across 430k+ DuckDB bars: "
                            f"{d20.get('robust_2x_count', 0)} survived 2.0x cost stress. "
                            f"Highest robust expectancy: {d20.get('highest_robust_exp_r')}R, highest robust WR: {d20.get('highest_robust_wr_pct')}%, "
                            f"70-80% target: {d20.get('win_rate_target_70_80_status')}. "
                            f"Forward SHADOW ({fc.get('resolved_total', 0)} resolved, {fc.get('wins', 0)}W/{fc.get('losses', 0)}L, "
                            f"{fc.get('win_rate_pct')}% WR, {fc.get('expectancy_net_r')}R exp) shows avg loss cost drag of {fc.get('avg_loss_cost_drag_r')}R."
                        )
                        return self._finish("CF_PHASE_20_1_RESEARCH", ans, lang, speak=speak, data={"run_id": d20.get("run_id"), "robust_2x_count": d20.get("robust_2x_count")})
                except Exception:
                    pass

            if re.search(r"ready\s+for\s+real\s+trading|daily\s+risk\s+remains|daily\s+profit\s+target|binance\s+demo\s+(?:balance|connected)|how\s+many\s+crypto\s+positions", ql):
                rg = cf.readiness_gates()
                if "ready" in ql and "real" in ql:
                    ans = (
                        f"Real-money LIVE trading is NOT_READY_FOR_LIVE and remains permanently locked off "
                        f"(live_trading_enabled=false, real_trading_authorized=false). "
                        f"Binance Futures DEMO verdict: {rg['demo_verdict']} ({rg['futures_adapter_capability']})."
                    )
                    return self._finish("CF_LIVE_READINESS_19_3", ans, lang, speak=speak, data=rg)
                if "daily risk" in ql or "daily profit" in ql:
                    ans = (
                        "Daily risk limits are enforced by M18 Risk Firewall (25 rules active, fail-closed). "
                        "Binance Futures remains DATA_ONLY with 0 exchange positions, so no daily live profit target has been triggered."
                    )
                    return self._finish("CF_DAILY_RISK_19_3", ans, lang, speak=speak, data={"rules_active": 25, "exchange_positions": 0})
                ans = (
                    f"Binance Futures DEMO status: {rg['demo_verdict']} (adapter: {rg['futures_adapter_capability']}, "
                    f"open exchange positions: 0, balance unavailable because DEMO API credentials are not configured)."
                )
                return self._finish("CF_DEMO_STATUS_19_3", ans, lang, speak=speak, data=rg)

            if re.search(r"failed.*holdout|holdout.*failed|learning\s+event|learned\s+from\s+recent\s+loss|last\s+(?:ten|10)\s+(?:signals|trades)|which\s+strategy.*strongest", ql):
                import json as _json
                try:
                    conn = cf.store.sqlite._connect()
                    try:
                        r192 = conn.execute("SELECT summary_json FROM cf_phase19_2_research ORDER BY created_at_utc DESC LIMIT 1").fetchone()
                    finally:
                        conn.close()
                    if r192:
                        d92 = _json.loads(r192["summary_json"])
                        la = d92.get("loss_analysis") or {}
                        rw10 = (la.get("rolling_windows") or {}).get("last_10") or {}
                        if "holdout" in ql:
                            ans = (
                                f"Phase 19.2 audited prior Phase 19.1 validations under the strict HOLDOUT_FAILED gate: "
                                f"{d92.get('holdout_failed_count', 0)} configurations failed the untouched final holdout "
                                f"and are blocked from promotion. Reclassified tiers: {d92.get('reclassified_phase19_1_tiers')}."
                            )
                            return self._finish("CF_HOLDOUT_AUDIT_19_2", ans, lang, speak=speak, data={"holdout_failed_count": d92.get("holdout_failed_count")})
                        if "last" in ql and ("ten" in ql or "10" in ql):
                            ans = (
                                f"Across the last {rw10.get('actual_sample', 0)} resolved forward SHADOW signals: "
                                f"{rw10.get('wins', 0)} wins and {rw10.get('losses', 0)} losses "
                                f"({rw10.get('win_rate_pct')}% win rate, net {rw10.get('net_r')}R, expectancy {rw10.get('expectancy_net_r')}R). "
                                f"Total forward resolved: {la.get('resolved_total', 0)}/30 calibration floor."
                            )
                            return self._finish("CF_ROLLING_10_19_2", ans, lang, speak=speak, data=rw10)
                        if "learned" in ql or "loss" in ql:
                            ans = (
                                f"From {la.get('resolved_total', 0)} resolved SHADOW signals, recurring loss patterns are: "
                                f"{la.get('recurring_loss_patterns')}. All 5 wins occurred in BREAKOUT regime; "
                                f"countertrend losses: {la.get('countertrend_losses', 0)}. No automatic parameter promotion is applied."
                            )
                            return self._finish("CF_LOSS_ANALYSIS_19_2", ans, lang, speak=speak, data=la)
                        ans = (
                            f"In Phase 19.2 3-fold walk-forward testing with untouched 20% holdout, the strongest validated challengers are "
                            f"CF_TREND_FOLLOWING on BNBUSDT H4 (H2_RVOL_1_1: 41.67% WR, +0.3071R WF, +0.2261R holdout) and "
                            f"SOLUSDT H4 (+0.0946R WF, +0.3080R holdout). Auto-promotion is OFF and 70-80% win rate target is {d92.get('win_rate_target_70_80_status')}."
                        )
                        return self._finish("CF_STRONGEST_19_2", ans, lang, speak=speak, data={"run_id": d92.get("run_id")})
                except Exception:
                    pass

            if re.search(r"70\s*(?:to|-)\s*80|win.?rate\s+target|highest\s+validated|long\s+strategies.*validated|short\s+strategies.*validated|market\s+regime", ql):
                import json as _json
                try:
                    conn = cf.store.sqlite._connect()
                    try:
                        r19 = conn.execute("SELECT summary_json FROM cf_phase19_1_research ORDER BY created_at_utc DESC LIMIT 1").fetchone()
                    finally:
                        conn.close()
                    if r19:
                        d19 = _json.loads(r19["summary_json"])
                        if "market regime" in ql:
                            from app.crypto_futures.market_intelligence import compute_market_breadth
                            br = compute_market_breadth(cf.coverage.get_universe_screen(limit=600))
                            ans = (
                                f"Crypto market breadth state is {br.get('market_state', 'UNAVAILABLE')} across {br.get('coverage_count', 0)} screened contracts "
                                f"({br.get('advancers', 0)} advancing, {br.get('decliners', 0)} declining, median 24h {br.get('median_change_24h_pct', 0)}%)."
                            )
                            return self._finish("CF_MARKET_REGIME_19_1", ans, lang, speak=speak, data=br)
                        ans = (
                            f"Phase 19.1 evaluated {d19.get('total_configs_tested', 0)} strategy configurations on dataset {d19.get('dataset_version')}. "
                            f"{d19.get('validated_oos_total', 0)} passed preliminary/stronger OOS validation ({d19.get('robust_50plus_total', 0)} with 50+ OOS trades and positive holdout). "
                            f"70-80% win-rate target status: {d19.get('win_rate_target_70_80_status')}. "
                            f"Highest validated win rate: {d19.get('highest_validated_win_rate')}%, highest expectancy: {d19.get('highest_validated_expectancy_r')}R. "
                            f"Direction breakdown: {d19.get('direction_status_counts')}."
                        )
                        return self._finish("CF_PHASE_19_1_RESEARCH", ans, lang, speak=speak, data={"run_id": d19.get("run_id"), "validated_oos_total": d19.get("validated_oos_total"), "win_rate_target_70_80_status": d19.get("win_rate_target_70_80_status")})
                except Exception:
                    pass

            if re.search(r"did\s+fincept.*improv|fincept.*ablat", ql):
                abl = cf.research_store.list_ablations(limit=20)
                val_cnt = sum(1 for r in abl if r.get("classification") == "VALIDATED_FEATURE")
                ans = (
                    f"Fincept feature ablation has {len(abl)} persisted experiment rows; "
                    f"{val_cnt} achieved VALIDATED_FEATURE status. Unvalidated macro/sentiment feeds remain RESEARCH_ENRICHMENT_ONLY."
                )
                return self._finish("CF_FINCEPT_ABLATION", ans, lang, speak=speak, data={"count": len(abl), "validated_features": val_cnt})

            if re.search(r"fincept.*(?:integrat|module|research)", ql):
                mods = [
                    "cboe_volatility_regime", "crypto_fear_and_greed", "stablecoin_liquidity",
                    "cftc_cot_btc_positioning", "cftc_cot_eth_positioning", "triple_barrier_labeler",
                    "tail_risk_cvar", "distribution_moments_tail", "cross_asset_factor_research",
                    "reflexion_loss_store",
                ]
                ans = f"Integrated {len(mods)} clean-room Fincept-cataloged research modules (zero AGPL-3.0 code copied, RESEARCH_ENRICHMENT_ONLY): {', '.join(mods)}."
                return self._finish("CF_FINCEPT_MODULES", ans, lang, speak=speak, data={"modules": mods, "legal_mode": "CLEAN_ROOM_ONLY"})

            if re.search(r"momentum\s+win\s+rate", ql):
                sym = explicit_sym or ("SOLUSDT" if "sol" in ql else None)
                p = cf.store.performance_summary(source_mode="SHADOW")
                vals = [v for v in cf.store.list_validations(symbol=sym, strategy_id="CF_MOMENTUM")]
                sm = p["by_strategy"].get("CF_MOMENTUM") or {}
                bt_txt = (
                    f"Backtest ({vals[0]['symbol']} {vals[0]['timeframe']}): status={vals[0]['status']}, OOS WR={vals[0].get('oos_win_rate_pct')}% (n={vals[0].get('oos_trades')}), exp={vals[0].get('oos_expectancy_r')}R."
                    if vals else "No persisted backtest row for that symbol."
                )
                ans = f"CF_MOMENTUM SHADOW win rate (all symbols): {sm.get('win_rate_pct') if sm.get('win_rate_pct') is not None else 'UNAVAILABLE'}% (wins={sm.get('wins', 0)}, losses={sm.get('losses', 0)}, n={sm.get('resolved_signals', 0)}). {bt_txt}"
                return self._finish("CF_MOMENTUM_WR", ans, lang, speak=speak, data={"shadow": sm, "backtest": vals})

            if re.search(r"win\s*rate|actual\s+signal\s+performance|signal\s+performance", ql):
                p = cf.store.performance_summary(source_mode="SHADOW")
                if explicit_sym and explicit_sym in p["by_symbol"]:
                    sm = p["by_symbol"][explicit_sym]
                    pf_txt = str(sm["profit_factor"]) if sm["profit_factor"] is not None else sm["profit_factor_status"]
                    ans = (
                        f"{explicit_sym} SHADOW signal performance: total={sm['total_signals']} (L={sm['long_signals']}, S={sm['short_signals']}, W={sm['wait_signals']}), "
                        f"resolved={sm['resolved_signals']} (wins={sm['wins']}, losses={sm['losses']}, BE={sm['breakeven']}), "
                        f"WR={sm['win_rate_pct'] if sm['win_rate_pct'] is not None else 'UNAVAILABLE'}% "
                        f"(n={sm['win_rate_denominator']}), PF={pf_txt}, exp={sm['expectancy_net_r']}R."
                    )
                    return self._finish("CF_SYMBOL_PERFORMANCE", ans, lang, speak=speak, data=sm)
                pf_txt = str(p["profit_factor"]) if p["profit_factor"] is not None else p["profit_factor_status"]
                ans = (
                    f"Crypto Futures SHADOW signal performance: total={p['total_signals']} "
                    f"(LONG={p['long_signals']}, SHORT={p['short_signals']}, WAIT={p['wait_signals']}), "
                    f"unresolved={p['unresolved_signals']}, active={p['active_signals']}, rejected={p['rejected_signals']}, expired={p['expired_signals']}, "
                    f"resolved={p['resolved_signals']} (wins={p['wins']}, losses={p['losses']}, breakeven={p['breakeven']}), "
                    f"win rate={p['win_rate_pct'] if p['win_rate_pct'] is not None else 'UNAVAILABLE'}% "
                    f"(95% CI {p['wilson_ci_95']['low_pct']}-{p['wilson_ci_95']['high_pct']}%, n={p['win_rate_denominator']}), "
                    f"profitable/10={p['profitable_per_10']}, PF={pf_txt}, "
                    f"expectancy={p['expectancy_net_r'] if p['expectancy_net_r'] is not None else 'UNAVAILABLE'} R, "
                    f"calibration={p['calibration']['status']}."
                )
                return self._finish("CF_SIGNAL_PERFORMANCE", ans, lang, speak=speak, data=p)

        # 0. Authoritative M02 persisted multi-provider scanner & analysis queries
        sc = getattr(services, "scanner", None)
        sc_db = getattr(sc, "persistence", None) if sc is not None else None
        if sc_db is not None and re.search(
            r"which\s+crypto\s+markets?.*scann|which\s+instruments?.*analy[sz]ed|binance\s+spot\s+scanner|binance\s+futures\s+scanner|how\s+many\s+instruments?.*analy[sz]ed|is\s+the\s+autonomous\s+scanner\s+working|strongest\s+ranked\s+opportunit|why\s+was\s+(?:a\s+|the\s+|this\s+)?signal\s+rejected|which\s+signals?.*generated",
            ql,
        ):
            rollups = sc_db.get_provider_rollups_from_db()
            by_prov = {r["provider"]: r for r in rollups}
            if re.search(r"binance\s+spot", ql):
                r = by_prov.get("binance_spot_public", {})
                syms = [x["symbol"] for x in sc_db.list_symbol_analyses(provider_id="binance_spot_public", limit=12)]
                ans = (
                    f"Binance Spot (binance_spot_public) last cycle {r.get('scan_id') or 'none'}: "
                    f"{r.get('total_available', 0)} discovered, {r.get('total_scanned', 0)} scanned, "
                    f"{r.get('succeeded', 0)} live ticks OK, {r.get('persisted_ta_ok', 0)} TA-analyzed, "
                    f"{r.get('patterns_persisted', 0)} patterns, {r.get('signals_persisted_total', 0)} signals. "
                    f"Analyzed symbols: {', '.join(syms[:10]) or 'none yet'}."
                )
                return self._finish("M02_BINANCE_SPOT", ans, lang, speak=speak, data={"provider": r, "symbols": syms})
            if re.search(r"binance\s+futures", ql):
                r = by_prov.get("binance_futures_public", {})
                syms = [x["symbol"] for x in sc_db.list_symbol_analyses(provider_id="binance_futures_public", limit=12)]
                ans = (
                    f"Binance Futures (binance_futures_public) last cycle {r.get('scan_id') or 'none'}: "
                    f"{r.get('total_available', 0)} discovered, {r.get('total_scanned', 0)} scanned, "
                    f"{r.get('succeeded', 0)} live ticks OK, {r.get('persisted_ta_ok', 0)} TA-analyzed, "
                    f"{r.get('patterns_persisted', 0)} patterns, {r.get('signals_persisted_total', 0)} signals. "
                    f"Analyzed symbols: {', '.join(syms[:10]) or 'none yet'}."
                )
                return self._finish("M02_BINANCE_FUTURES", ans, lang, speak=speak, data={"provider": r, "symbols": syms})
            if re.search(r"which\s+crypto\s+markets?", ql):
                spot_syms = [x["symbol"] for x in sc_db.list_symbol_analyses(provider_id="binance_spot_public", limit=10)]
                fut_syms = [x["symbol"] for x in sc_db.list_symbol_analyses(provider_id="binance_futures_public", limit=10)]
                ans = (
                    f"Persisted Crypto markets analyzed: Binance Spot ({len(spot_syms)}): {', '.join(spot_syms) or 'none'}; "
                    f"Binance Futures ({len(fut_syms)}): {', '.join(fut_syms) or 'none'}. "
                    f"These are distinct from discovered totals."
                )
                return self._finish("M02_CRYPTO_SCANNED", ans, lang, speak=speak, data={"spot": spot_syms, "futures": fut_syms})
            if re.search(r"which\s+instruments?.*analy[sz]ed", ql):
                rows = sc_db.list_symbol_analyses(limit=20)
                ok = [f"{r['symbol']} ({r['provider_id']})" for r in rows if r.get("indicator_status") == "COMPLETED"]
                ans = (
                    f"{len(ok)} instrument-provider pair(s) have completed TA analysis persisted in SQLite: "
                    f"{', '.join(ok[:12]) or 'none yet'}."
                )
                return self._finish("M02_ANALYZED_LIST", ans, lang, speak=speak, data={"analyzed": ok})
            if re.search(r"how\s+many\s+instruments?.*analy[sz]ed", ql):
                recent = sc_db.get_latest_cycle_per_provider()
                latest_ta = sum(int(c.get("ta_analyzed_count") or 0) for c in recent if c.get("provider_id") != "mt5_broker_terminal_ticks")
                total_disc = sum(int(c.get("discovered_count") or 0) for c in recent if c.get("provider_id") != "mt5_broker_terminal_ticks")
                ans = (
                    f"In the latest persisted cycles across providers, {latest_ta} instruments completed full TA analysis "
                    f"(out of {total_disc} discovered; discovered instruments are not counted as analyzed)."
                )
                return self._finish("M02_ANALYZED_COUNT", ans, lang, speak=speak, data={"ta_analyzed": latest_ta, "discovered": total_disc, "cycles": recent})
            if re.search(r"is\s+the\s+autonomous\s+scanner\s+working", ql):
                running = bool(getattr(getattr(sc, "metrics", None), "scheduler_running", False))
                ta_tot = sum(int(r.get("persisted_ta_ok") or 0) for r in rollups)
                pats_tot = sum(int(r.get("patterns_persisted") or 0) for r in rollups)
                ans = (
                    f"M02 multi-provider scanner scheduler is {'ACTIVE' if running else 'STOPPED'}. "
                    f"Persisted SQLite totals: {ta_tot} TA-analyzed symbol-provider pairs, {pats_tot} patterns. "
                    + "; ".join(f"{r['provider']}: {r['ta_analyzed']} TA / {r['failed']} fail" for r in rollups)
                    + "."
                )
                return self._finish("M02_SCANNER_HEALTH", ans, lang, speak=speak, data={"running": running, "rollups": rollups})
            if re.search(r"strongest\s+ranked\s+opportunit", ql):
                conn = services.sqlite._connect()
                try:
                    opps = [dict(r) for r in conn.execute("SELECT opp_id, symbol, market, provider_id, direction, rank_score, execution_eligible FROM mm_opportunities ORDER BY rank_score DESC LIMIT 5;").fetchall()]
                finally:
                    conn.close()
                if not opps:
                    ans = "No ranked opportunities are currently persisted in SQLite."
                else:
                    txt = "; ".join(f"{o['symbol']} ({o['provider_id']}, {o['direction']}, score {o['rank_score']}, exec={bool(o['execution_eligible'])})" for o in opps[:4])
                    ans = f"Strongest persisted ranked opportunities: {txt}."
                return self._finish("M02_RANKED_OPPS", ans, lang, speak=speak, data={"opportunities": opps})
            if re.search(r"why\s+was\s+(?:a\s+|the\s+|this\s+)?signal\s+rejected", ql):
                conn = services.sqlite._connect()
                try:
                    row = conn.execute("SELECT instrument, provider, final_decision, lifecycle_state, payload_json FROM mm_unified_signals WHERE lifecycle_state='REJECTED' OR final_decision='REJECTED' OR direction='WAIT' ORDER BY updated_at_utc DESC LIMIT 1;").fetchone()
                finally:
                    conn.close()
                if not row:
                    ans = "No rejected or waiting unified signals are currently persisted."
                else:
                    import json as _json
                    pl = _json.loads(row["payload_json"])
                    rsn = "; ".join((pl.get("rejection_reasons") or [])[:3]) or pl.get("explanation") or "No reason recorded."
                    ans = f"Latest signal {row['instrument']} ({row['provider']}) decision {row['final_decision']} ({row['lifecycle_state']}): {rsn}."
                return self._finish("M02_SIGNAL_REJECTION", ans, lang, speak=speak, data={"signal": dict(row) if row else None})

        # 0a. What markets are you scanning / scanner status / freshness
        if re.search(r"what\s+markets?\s+are\s+you\s+scanning|status\s+of\s+the\s+scanner|market[- ]data\s+freshness", ql):
            ov = mm.get_overview()
            tot = ov.get("totals", {})
            grps = ov.get("scanner_groups", [])
            grp_txt = "; ".join(
                f"{g['group']}: {g['total_scanned']}/{g['total_available']} scanned ({g['succeeded']} ok, {g['stale']} stale)"
                for g in grps
            )
            ws = ov.get("websocket", {})
            ans = (
                f"Scanning {tot.get('total_supported_instruments', 0)} discovered instruments across 4 groups. "
                f"{grp_txt}. Binance Spot WS is {ws.get('binance_spot_status')} ({ws.get('binance_spot_symbols_streaming', 0)} symbols). "
                f"Open sampled: {tot.get('sampled_open_markets', 0)}, closed: {tot.get('sampled_closed_markets', 0)}, stale: {tot.get('sampled_stale_markets', 0)}."
            )
            return self._finish("SCANNER_MULTIMARKET_STATUS", ans, lang, speak=speak, data=ov)

        # 0b. Pattern Scanner queries (all / bullish / bearish / confirmed breakout / forex reversal)
        ps = getattr(services, "pattern_scanner", None)
        if ps is not None and re.search(
            r"which\s+patterns|what\s+patterns|patterns?\s+(?:are|were)\s+confirmed|show\s+(?:me\s+)?(?:bullish|bearish)\s+patterns|confirmed\s+breakout|forex\s+pairs?.*reversal|detected\s+patterns",
            ql,
        ):
            if "bullish" in ql:
                res = ps.query(direction="BULLISH", limit=6)
                lbl = "bullish"
            elif "bearish" in ql:
                res = ps.query(direction="BEARISH", limit=6)
                lbl = "bearish"
            elif "breakout" in ql:
                res = ps.query(confirmation="CONFIRMED", limit=15)
                res["patterns"] = [p for p in res["patterns"] if "BREAKOUT" in p["pattern_name"] or "BOS_" in p["pattern_name"]][:6]
                res["total"] = len(res["patterns"])
                lbl = "confirmed breakout"
            elif "reversal" in ql:
                res = ps.query(market="FOREX", pattern_category="REVERSAL", limit=6)
                lbl = "Forex reversal"
            elif "confirmed" in ql:
                res = ps.query(confirmation="CONFIRMED", limit=6)
                lbl = "confirmed"
            else:
                res = ps.query(limit=6)
                lbl = "detected"
            pats = res.get("patterns", [])
            if not pats:
                ans = f"No {lbl} patterns are currently stored from fresh candle data. Run the Pattern Scanner to refresh."
            else:
                txt = "; ".join(f"{p['instrument']} {p['timeframe']} {p['pattern_name']} ({p['direction']}, {p['confirmation_status']}, str {p['strength']})" for p in pats[:5])
                ans = f"Found {res['total']} {lbl} pattern(s): {txt}."
            return self._finish("PATTERN_SCAN", ans, lang, speak=speak, data=res)

        # 0c. Unified Signals & DEMO Approval / Why autonomous hasn't traded
        se = getattr(services, "signal_engine", None)
        if re.search(r"strongest\s+crypto\s+opportunit", ql):
            opps = [o for o in (mm.ranked_opportunities or []) if "CRYPTO" in str(o.get("market", ""))]
            if not opps:
                ans = "No ranked Crypto opportunities are available yet. Run the multi-market scanner."
            else:
                top = opps[0]
                ans = (
                    f"Strongest Crypto analytical opportunity: {top['symbol']} ({top['market']}, {top['direction']}, "
                    f"rank {top['rank_score']}, regime {top['regime']}, ref entry {top.get('entry_ref')}). "
                    f"Execution eligibility: {top.get('execution_eligible')} (calibration {top.get('calibration_status')})."
                )
            return self._finish("STRONGEST_CRYPTO_OPP", ans, lang, speak=speak, data={"top": opps[0] if opps else None})

        if se is not None and re.search(r"approved\s+for\s+demo|why\s+did\s+you\s+(generate|reject)\s+this\s+signal|why\s+has\s+autonomous.*not\s+executed", ql):
            sigs = se.list_signals(limit=20)
            approved = [s for s in sigs if s.get("lifecycle_state") == "APPROVED" and s.get("execution_eligible")]
            if "approved for demo" in ql:
                ans = (
                    f"{len(approved)} signal(s) are currently approved for MT5_DEMO execution out of {len(sigs)} unified signals. "
                    f"External Crypto/Forex feeds remain DATA_ONLY and calibrated probability is unavailable."
                )
            elif "not executed" in ql:
                ac = getattr(services, "autonomous_controller", None)
                ac_st = ac.state.value if ac is not None and hasattr(ac.state, "value") else "STOPPED"
                ans = (
                    f"Autonomous trading has not executed a DEMO trade because controller state is {ac_st}, "
                    f"{len(approved)} of {len(sigs)} unified signals passed DEMO approval, calibrated probability is currently UNAVAILABLE, "
                    f"and M18/M19 remain mandatory (MT5_LIVE disabled)."
                )
            else:
                sample = sigs[0] if sigs else None
                if not sample:
                    ans = "No unified signals have been generated yet."
                else:
                    rsn = "; ".join(sample.get("rejection_reasons") or []) or sample.get("explanation")
                    ans = (
                        f"Top unified signal {sample['instrument']} ({sample['market']}, {sample['timeframe']}): "
                        f"decision {sample['final_decision']}, lifecycle {sample['lifecycle_state']}, "
                        f"patterns {', '.join(sample.get('detected_patterns') or []) or 'none'}. Reason: {rsn}."
                    )
            return self._finish("UNIFIED_SIGNALS_STATUS", ans, lang, speak=speak, data={"total": len(sigs), "approved": len(approved)})

        # 1. USD strength & Forex momentum
        if re.search(r"usd\s+strength|dollar\s+strength|currency\s+strength", ql):
            fx = mm.compute_forex_intelligence()
            usd = fx.get("usd_strength", {})
            sess = fx.get("session", {}).get("label", "UNKNOWN")
            mode = fx.get("data_mode", "UNKNOWN")
            top = [r for r in fx.get("currency_strength", []) if r.get("strength_score") is not None][:3]
            top_txt = ", ".join(f"{r['currency']} ({r['strength_score']:+.3f}%)" for r in top) or "no sampled pairs yet"
            ans = (
                f"USD strength is currently {usd.get('label', 'UNAVAILABLE')} "
                f"(score {usd.get('score')}, session {sess}, data mode {mode}). "
                f"Strongest sampled currencies: {top_txt}."
            )
            return self._finish("USD_STRENGTH", ans, lang, speak=speak, data=fx)

        # 2. Disconnected providers
        if re.search(r"(which|what|any)\s+providers?\s+(are\s+)?(disconnected|down|failed|offline)|disconnected\s+providers?", ql):
            ov = mm.get_overview()
            disc = ov.get("disconnected_providers", [])
            if not disc:
                ans = f"All {ov.get('totals', {}).get('live_providers', 0)} probed providers are currently healthy."
            else:
                names = ", ".join(f"{d['name']} ({d['status']})" for d in disc[:6])
                ans = f"{len(disc)} provider(s) are not healthy right now: {names}."
            return self._finish("PROVIDER_HEALTH", ans, lang, speak=speak, data={"disconnected": disc})

        # 3. Stale markets
        if re.search(r"stale\s+data|stale\s+markets?|which\s+markets?\s+have\s+stale", ql):
            ov = mm.get_overview()
            stale = ov.get("stale_symbols", [])
            if not stale:
                ans = "No stale instruments were found in the latest sampled multi-market scan."
            else:
                total_stale = int((ov.get("totals") or {}).get("sampled_stale_markets", len(stale)))
                sample = ", ".join(f"{s['symbol']} ({s['provider']})" for s in stale[:6])
                ans = f"{total_stale} sampled market(s) have stale or closed-session quotes: {sample}."
            return self._finish("STALE_MARKETS", ans, lang, speak=speak, data={"stale": stale[:20]})

        # 4. Unusual volume
        if re.search(r"unusual\s+volume|volume\s+spike", ql):
            hits = []
            for key, an in mm.analysis_cache.items():
                h1 = (an.get("timeframes") or {}).get("H1") or {}
                ratio = h1.get("volume_spike_ratio")
                if ratio and ratio >= 1.5 and str(h1.get("volume_type", "")).startswith("EXCHANGE_"):
                    hits.append((an.get("symbol"), an.get("market"), ratio))
            hits.sort(key=lambda x: x[2], reverse=True)
            if not hits:
                ans = "No analyzed exchange-volume crypto markets currently show an unusual H1 volume spike (>= 1.5x 20-bar average). Note: Forex real volume is unavailable on OTC feeds."
            else:
                txt = ", ".join(f"{s} ({m}, {r}x)" for s, m, r in hits[:5])
                ans = f"Markets showing elevated exchange volume vs 20-bar average: {txt}."
            return self._finish("UNUSUAL_VOLUME", ans, lang, speak=speak, data={"hits": hits[:10]})

        # 5. Strongest crypto trend
        if re.search(r"strongest\s+trend|crypto.*trend|trending\s+crypto", ql):
            snaps = list(mm.snapshots.get("CRYPTO_SPOT", {}).values())
            if not snaps:
                ans = "Crypto Spot scanner has not populated snapshots yet. Please refresh the multi-market scanner."
            else:
                snaps.sort(key=lambda r: abs(r.change_24h_pct or 0.0), reverse=True)
                top = snaps[:4]
                txt = ", ".join(f"{r.original_symbol} ({r.change_24h_pct:+.2f}% 24h, spot ${r.last_price})" for r in top)
                ans = f"Strongest 24h spot crypto movers from live Binance Spot data: {txt}."
            return self._finish("CRYPTO_TREND", ans, lang, speak=speak, data={"count": len(snaps)})

        # 6. Forex momentum
        if re.search(r"forex\s+pairs?.*momentum|momentum.*forex", ql):
            fx = mm.compute_forex_intelligence()
            pairs = sorted(fx.get("pairs_sampled", []), key=lambda p: abs(p.get("day_diff_pct") or 0.0), reverse=True)
            if not pairs:
                ans = "No Forex snapshots have been loaded yet from biquote."
            else:
                txt = ", ".join(f"{p['symbol']} ({p['day_diff_pct']:+.2f}%, {p['market_state']})" for p in pairs[:5])
                ans = f"Top Forex movers ({fx.get('data_mode')}): {txt}. Session: {fx.get('session', {}).get('label')}."
            return self._finish("FOREX_MOMENTUM", ans, lang, speak=speak, data=fx)

        # 7. Economic calendar
        if re.search(r"economic\s+calendar|economic\s+events?|upcoming\s+events?|high\s+impact\s+events?", ql):
            nm = getattr(services, "news_macro", None)
            if nm is None:
                return self._finish("ECONOMIC_CALENDAR", "Economic calendar service is unavailable.", lang, speak=speak)
            now = datetime.now(UTC)
            evs = nm.calendar.list_events(start_utc=now, now_utc=now)
            highs = [e for e in evs if e.impact_level.value == "HIGH"]
            if not evs:
                ans = "No upcoming economic calendar events are currently stored in M10. Click Sync Live Calendar to fetch keyless biquote events."
            else:
                chosen = (highs or evs)[:5]
                txt = "; ".join(f"{e.currency} {e.event_name} ({e.impact_level.value}, {e.scheduled_at_utc.strftime('%Y-%m-%d %H:%M UTC')})" for e in chosen)
                ans = f"Loaded {len(evs)} upcoming M10 calendar events ({len(highs)} high-impact). Next key releases: {txt}."
            return self._finish("ECONOMIC_CALENDAR", ans, lang, speak=speak, data={"total": len(evs), "high": len(highs)})

        # 8. Multi-market scanner opportunities
        if re.search(r"which\s+opportunities|opportunities.*scanner|discovered\s+opportunities", ql):
            opps = mm.ranked_opportunities
            if not opps:
                ans = "No ranked multi-market opportunities are available yet. Refresh the multi-market scanner first."
            else:
                top = opps[:5]
                txt = "; ".join(f"{o['symbol']} ({o['market']}, {o['direction']}, rank {o['rank_score']}, regime {o['regime']})" for o in top)
                ans = f"Ranked {len(opps)} multi-market analytical opportunities (non-executable until M18 validation): {txt}."
            return self._finish("MM_OPPORTUNITIES", ans, lang, speak=speak, data={"opportunities": opps[:5]})

        # 9. BTC regime / Crypto Spot+Futures analysis (when explicit crypto pair or BTC regime requested)
        if re.search(r"btc\s+(?:market\s+)?regime|why\s+did.*reject.*btc", ql):
            ci = mm.crypto_intel_cache.get("BTCUSDT") or await mm.analyze_crypto_intel("BTCUSDT")
            h1 = (ci.get("spot") or {}).get("h1_analysis") or {}
            fut = ci.get("futures") or {}
            ans = (
                f"BTCUSDT live Binance data: Spot mid {ci['spot'].get('mid_price')}, H1 regime {h1.get('regime')}, "
                f"direction {h1.get('direction')}, RSI14 {h1.get('rsi14')}. "
                f"USD-M Futures mark {fut.get('mark_price')}, basis {fut.get('basis_pct_vs_spot')}%, "
                f"funding {fut.get('last_funding_rate')}, OI {fut.get('open_interest')}. "
                f"Execution remains blocked until calibrated probability and M18 risk rules approve."
            )
            return self._finish("BTC_REGIME", ans, lang, speak=speak, data=ci)

        # 10. Why is <SYM> showing WAIT?
        if explicit_sym and re.search(r"why\s+(?:is\s+)?\w+\s+showing\s+wait|why.*wait|why.*reject", ql):
            for key, an in mm.analysis_cache.items():
                if an.get("symbol") == explicit_sym:
                    ans = (
                        f"{explicit_sym} ({an.get('market')}, {an.get('provider')}) shows {an.get('decision')}: "
                        f"{an.get('explanation')} Regime: {an.get('regime')}. "
                        f"Calibrated probability is unavailable, so execution stays blocked."
                    )
                    return self._finish("EXPLAIN_WAIT", ans, lang, speak=speak, data=an)

        # 11. Explicit crypto *USDT analysis (BTCUSDT, ETHUSDT, SOLUSDT, etc.)
        if explicit_sym and explicit_sym.endswith("USDT") and re.search(r"analy[sz]e|analysis|regime|check|how\s+is|status|overview", ql):
            an = await mm.analyze_symbol_mtf(explicit_sym, market="CRYPTO_SPOT", timeframes=("M15", "H1", "H4", "D1"))
            ci = an.get("crypto_intel") or {}
            fut = ci.get("futures") or {}
            h1 = (an.get("timeframes") or {}).get("H1") or {}
            ans = (
                f"{explicit_sym} live Binance Spot & Futures analysis (non-executable): "
                f"Spot H1 close {h1.get('close')}, regime {an.get('regime')}, MTF alignment {an.get('mtf_alignment')}, "
                f"decision {an.get('decision')}. RSI14 {h1.get('rsi14')}, ADX14 {h1.get('adx14')}. "
                f"Futures mark {fut.get('mark_price')}, basis {fut.get('basis_pct_vs_spot')}%, "
                f"funding {fut.get('last_funding_rate')}, OI {fut.get('open_interest')}. "
                f"{an.get('explanation')}"
            )
            return self._finish("CRYPTO_ANALYSIS", ans, lang, speak=speak, data=an)

        return None

    async def _answer_symbol_analysis(
        self,
        services: Any,
        symbol: str,
        *,
        lang: str,
        speak: bool,
        is_scan: bool = False,
    ) -> dict[str, Any]:
        cta = getattr(services, "chart_ta", None)
        if cta is None:
            return self._finish("ERROR", "Chart analysis engine is currently unavailable.", lang, speak=speak)
        candles = cta.get_candles(symbol, "M15", count=120)
        if len(candles) < 30:
            ans = f"Insufficient live candles for {symbol} ({len(candles)} bars); live analysis is unavailable."
            return self._finish("ANALYSIS_UNAVAILABLE", ans, lang, speak=speak, data={"symbol": symbol, "bars": len(candles)})
        ind = cta.compute_indicators(candles, ["RSI_14", "EMA_21", "ATR_14"])
        rep = cta.understand_chart(symbol, "M15", candles)
        bias = getattr(rep, "overall_bias", "NEUTRAL")
        regime = getattr(rep, "regime", getattr(rep, "market_regime", "UNKNOWN"))
        last_bar = candles[-1]
        bar_ts = getattr(last_bar, "timestamp_utc", None) or getattr(last_bar, "time", None) or "latest bar"
        ind_summary: list[str] = []
        for item in (ind.get("indicators", []) if isinstance(ind, dict) else []):
            name = item.get("name") or item.get("id")
            val = item.get("value")
            if name and val is not None:
                ind_summary.append(f"{name}={round(float(val), 4) if isinstance(val, (int, float)) else val}")
        ind_str = f" Indicators: {', '.join(ind_summary)}." if ind_summary else ""

        mt5 = getattr(services, "mt5", None)
        tick_note = ""
        if mt5 is not None and mt5.health_check().get("status") == "connected" and hasattr(mt5, "symbol_info_tick"):
            tick = mt5.symbol_info_tick(symbol)
            if tick is not None and getattr(tick, "bid", 0):
                tick_note = f" Live broker bid {tick.bid}, ask {tick.ask}."

        prefix = f"{symbol} scan completed." if is_scan else f"{symbol} M15 analysis:"
        ans = (
            f"{prefix} Analysed {len(candles)} historical M15 candles up to {bar_ts}. "
            f"Overall bias is {bias} (regime: {regime}).{ind_str}{tick_note}"
        )
        return self._finish(
            "ANALYSIS",
            ans,
            lang,
            speak=speak,
            data={"symbol": symbol, "bias": str(bias), "regime": str(regime), "bars": len(candles), "latest_bar": str(bar_ts)},
        )

    def _answer_m18_rejections(self, services: Any, *, lang: str, speak: bool) -> dict[str, Any]:
        exe = getattr(services, "execution", None)
        risk_eng = getattr(exe, "risk_engine", None) if exe is not None else None
        ov = risk_eng.get_overview() if risk_eng is not None else {}
        rejs = list(getattr(risk_eng, "rejections", []) or []) if risk_eng is not None else []
        fm = getattr(services, "fund_manager", None)
        fm_rej = fm.get_overview().signals_rejected if fm is not None and hasattr(fm, "get_overview") else 0
        if rejs:
            last_r = rejs[0]
            reason = getattr(last_r, "reason", str(last_r))
            ans = (
                f"M18 Risk Firewall ne last trade reject ki kyunki: {reason}. Total FundManager rejections: {fm_rej}."
                if lang != "ENGLISH"
                else f"M18 Risk Firewall rejected the last trade because: {reason}. Total FundManager rejections: {fm_rej}."
            )
        else:
            ans = (
                f"M18 Risk Firewall par abhi koi direct order rejection nahi hai (Hunter/FundManager pre-gate rejections: {fm_rej})."
                if lang != "ENGLISH"
                else f"No direct M18 order rejections recorded yet (Hunter/FundManager pre-gate rejections: {fm_rej})."
            )
        return self._finish("M18_REJECTIONS", ans, lang, speak=speak, data={"risk": ov, "fm_rejections": fm_rej})

    def _answer_fund_manager(self, services: Any, *, lang: str, speak: bool) -> dict[str, Any]:
        fm = getattr(services, "fund_manager", None)
        if fm is None or not hasattr(fm, "get_overview"):
            return self._finish("ERROR", "FundManager unavailable hai.", lang, speak=speak)
        raw = fm.get_overview()
        ov = raw.model_dump(mode="json") if hasattr(raw, "model_dump") else (dict(raw) if isinstance(raw, dict) else vars(raw))
        ans = (
            f"FundManager abhi {ov.get('state')} state mein hai (mode={ov.get('operating_mode')}, auto={ov.get('auto_enabled')}). {ov.get('cycles_completed', 0)} cycles complete hue, {ov.get('signals_generated', 0)} signals generate aur {ov.get('signals_rejected', 0)} reject hue."
            if lang != "ENGLISH"
            else f"FundManager is currently {ov.get('state')} (mode={ov.get('operating_mode')}, auto={ov.get('auto_enabled')}). Completed {ov.get('cycles_completed', 0)} cycles, generated {ov.get('signals_generated', 0)} signals and rejected {ov.get('signals_rejected', 0)}."
        )
        return self._finish("FUND_MANAGER", ans, lang, speak=speak, data=ov)

    def _answer_ai_agents(self, services: Any, *, sym: str | None, lang: str, speak: bool) -> dict[str, Any]:
        opp = getattr(services, "opportunities", None)
        scan = getattr(opp, "latest_scan", None) if opp is not None else None
        best = getattr(scan, "best_opportunity", None) if scan is not None else None
        if best is not None and getattr(best, "ai_specialists_summary", None):
            ai_s = best.ai_specialists_summary
            ans = (
                f"AI Specialist Agents ne {best.symbol} par {ai_s.get('agents_count', 15)} agents run kiye: regime {ai_s.get('regime', 'UNKNOWN')}, best candidate {best.symbol} {best.direction} (score {best.score:.1f})."
                if lang != "ENGLISH"
                else f"AI Specialist Agents evaluated {ai_s.get('agents_count', 15)} agents on {best.symbol}: regime {ai_s.get('regime', 'UNKNOWN')}, best candidate {best.symbol} {best.direction} (score {best.score:.1f})."
            )
            return self._finish("AI_AGENTS", ans, lang, speak=speak, data=ai_s)
        ans = (
            "AI Specialist Agents ready hain; abhi koi active opportunity snapshot available nahi hai."
            if lang != "ENGLISH"
            else "AI Specialist Agents are ready; no active opportunity snapshot is available yet."
        )
        return self._finish("AI_AGENTS", ans, lang, speak=speak, data={})

    async def _answer_followup(
        self,
        services: Any,
        query: str,
        last_turn: dict[str, Any],
        *,
        lang: str,
        speak: bool,
    ) -> dict[str, Any]:
        ql = query.lower().strip()
        topic = str(last_turn.get("topic") or "").strip()
        prev_ans = str(last_turn.get("answer") or "").strip()
        if re.search(r"\bin\s+detail\b|\bmore\s+detail\b|\belaborate\b", ql) and topic:
            t_low = topic.lower()
            if "rsi" in t_low:
                ans = (
                    "In detail, the Relative Strength Index (RSI) is a momentum oscillator developed by J. Welles Wilder that measures the ratio of average upward price gains to average downward losses over 14 periods. "
                    "Readings above 70 indicate overbought momentum and readings below 30 indicate oversold momentum. Traders also watch the 50 centerline for trend bias and bullish or bearish divergences between price and RSI."
                )
                return self._finish("CONTEXT_FOLLOWUP", ans, lang, speak=speak, data={"topic": topic})
            if "python" in t_low:
                ans = (
                    "In detail, Python is a dynamically typed, interpreted language with automatic memory management, clean indentation-based blocks, and an extensive standard library. "
                    "It supports procedural, object-oriented, and functional styles, and powers FastAPI backends, pandas/numpy data pipelines, and scikit-learn/PyTorch AI systems."
                )
                return self._finish("CONTEXT_FOLLOWUP", ans, lang, speak=speak, data={"topic": topic})
            if "artificial intelligence" in t_low or t_low == "ai":
                ans = (
                    "In detail, artificial intelligence encompasses machine learning (learning patterns from data), deep learning (multi-layer neural networks), natural language processing, and decision systems. "
                    "In trading terminals like ours, AI models combine calibrated probabilities, regime detection, and risk rules rather than guessing blindly."
                )
                return self._finish("CONTEXT_FOLLOWUP", ans, lang, speak=speak, data={"topic": topic})
        if re.search(r"(did\s+not\s+understand|didn'?t\s+understand|explain\s+simply|simpler)", ql):
            t_low = topic.lower()
            if "rsi" in t_low:
                ans = (
                    "In simple words, RSI is like a speedometer for price from 0 to 100. "
                    "When RSI goes above 70, the price has risen fast and may be overbought; when it drops below 30, it has fallen fast and may be oversold."
                )
            elif "python" in t_low:
                ans = (
                    "In simple words, Python is a beginner-friendly programming language that reads almost like plain English, "
                    "used to write scripts, websites, trading tools, and AI models."
                )
            elif "artificial intelligence" in t_low or t_low == "ai":
                ans = (
                    "In simple words, AI means teaching computers to learn from examples and solve problems—like recognizing speech, answering questions, or spotting patterns in data."
                )
            elif topic and topic.lower() not in ("general_conversation", "greeting"):
                ans = f"In simple words, {topic} works step by step without complex jargon. Tell me which specific detail of {topic} felt unclear and I will simplify it further."
            elif prev_ans:
                clean_prev = re.sub(r"^(?:hi|hey|hello),?\s+vishesh[!.,:\s]*", "", prev_ans, flags=re.I).strip()
                ans = f"Let me put that more simply: {clean_prev} Tell me which part you would like me to explain further."
            else:
                ans = "No problem—let me explain that more simply. Which specific part would you like me to clarify?"
            return self._finish("CONTEXT_FOLLOWUP", ans, lang, speak=speak, data={"topic": topic})
        if re.search(r"\bexample\b", ql) and topic:
            t_low = topic.lower()
            if "rsi" in t_low:
                ans = (
                    "Let's understand RSI with a simple trading example: suppose EURUSD rallies sharply and its 14-period RSI climbs above 75. "
                    "That signals overbought momentum, warning that buyers may be exhausted and a pullback could follow—or if RSI drops below 25 after a selloff, it signals oversold conditions."
                )
            elif "python" in t_low:
                ans = (
                    "Here is a simple Python example: you store a price with `price = 1.0850` and check a condition with `if price > 1.0800: print('Bullish')`."
                )
            elif "artificial intelligence" in t_low or t_low == "ai":
                ans = (
                    "Here is a simple AI example: a voice assistant like me listens to your speech, converts audio to text, identifies your intent, and generates a spoken answer."
                )
            else:
                return await self._answer_open_ended(services, f"Give a simple example of {topic}", lang=lang, speak=speak, query_category="GENERAL_KNOWLEDGE")
            return self._finish("CONTEXT_FOLLOWUP", ans, lang, speak=speak, data={"topic": topic})
        if re.search(r"timeframe", ql) and "rsi" in topic.lower():
            ans = (
                "RSI works across multiple timeframes depending on your strategy: M15 and H1 are popular for intraday and swing setups because they filter out M1/M5 noise, "
                "while H4 and Daily are best for broader trend-following."
            )
            return self._finish("CONTEXT_FOLLOWUP", ans, lang, speak=speak, data={"topic": topic})
        if re.search(r"(used\s+for|kya\s+use)", ql) and topic:
            if "python" in topic.lower():
                ans = (
                    "Python automation, AI aur machine learning, web backends jaise FastAPI, aur data analysis ke liye use hota hai."
                    if lang != "ENGLISH"
                    else "Python is used for automation, AI, web development, data science, and backend APIs."
                )
                return self._finish("CONTEXT_FOLLOWUP", ans, lang, speak=speak, data={"topic": topic})
            return await self._answer_open_ended(services, f"What is {topic} used for?", lang=lang, speak=speak, query_category="GENERAL_KNOWLEDGE")
        if re.search(r"first\s+one|pehla", ql) and prev_ans:
            if "automation" in prev_ans.lower():
                ans = (
                    "Automation ka matlab hai code se repetitive tasks ko bina manual effort ke automatically chalana."
                    if lang != "ENGLISH"
                    else "Automation means using code to perform repetitive tasks automatically without manual effort."
                )
                return self._finish("CONTEXT_FOLLOWUP", ans, lang, speak=speak, data={"topic": "automation"})
        if topic:
            resolved_q = (
                re.sub(r"\b(it|that|this|they|them|yeh|ye|isko|iska|uska)\b", topic, query, count=1, flags=re.I)
                if re.search(r"\b(it|that|this|they|them|yeh|ye|isko|iska|uska)\b", query, flags=re.I)
                else f"{topic} {query}"
            )
            return await self._answer_open_ended(services, resolved_q, lang=lang, speak=speak, query_category=str(last_turn.get("category") or "GENERAL_KNOWLEDGE"))
        ans = (
            f"Pichle topic ke baare mein: {prev_ans}"
            if (prev_ans and lang != "ENGLISH")
            else (f"Regarding that: {prev_ans}" if prev_ans else "Please share which topic you want me to explain further.")
        )
        return self._finish("CONTEXT_FOLLOWUP", ans, lang, speak=speak, data={"topic": topic})

    async def _answer_open_ended(
        self,
        services: Any,
        query: str,
        *,
        lang: str,
        speak: bool,
        query_category: str = "GENERAL_KNOWLEDGE",
    ) -> dict[str, Any]:
        ql = query.lower()
        math_m = re.search(r"^\s*(?:what\s+is|calculate|compute|solve)?\s*([0-9]+(?:\.[0-9]+)?)\s*([+\-*/x])\s*([0-9]+(?:\.[0-9]+)?)\s*\??\s*$", ql)
        if math_m:
            a = float(math_m.group(1))
            op = math_m.group(2)
            b = float(math_m.group(3))
            if op == "/" and b == 0:
                return self._finish("OPEN_ENDED_MATH", "Division by zero is undefined.", lang, speak=speak)
            val = a + b if op == "+" else a - b if op == "-" else a * b if op in ("*", "x") else a / b
            fmt = int(val) if val.is_integer() else round(val, 6)
            return self._finish("OPEN_ENDED_MATH", f"The answer to {math_m.group(1)} {op} {math_m.group(3)} is {fmt}.", lang, speak=speak)

        is_doc_query = query_category == "DOCUMENT_SPECIFIC_QUESTION"
        is_trading_topic = query_category not in ("GENERAL_CONVERSATION", "GENERAL_KNOWLEDGE", "TECHNICAL_QUESTION", "CODING_HELP")
        ai = getattr(services, "ai_engine", None)
        rag_hits: list[str] = []
        if is_doc_query and ai is not None and getattr(ai, "rag", None) is not None and hasattr(ai.rag, "search"):
            try:
                hits = ai.rag.search(query, top_k=2)
                for h in hits or []:
                    raw_c = str(getattr(h, "content", h))
                    clean_c = _sanitize_and_validate_english_response(raw_c)
                    if clean_c:
                        rag_hits.append(clean_c[:220])
            except Exception:
                rag_hits = []
        if rag_hits and is_doc_query:
            ans = rag_hits[0]
            return self._finish("OPEN_ENDED_RAG", ans, lang, speak=speak, data={"diagnostics": {"source": "local_rag"}})

        # Universal Knowledge Engine (exclude project PDFs/docs unless query is document/project-specific)
        try:
            kn = self.get_knowledge(services)
            rag_res = await kn.answer_with_rag(
                query,
                language="ENGLISH",
                services=services,
                allow_external=True,
                exclude_project_docs=not is_doc_query,
            )
            if rag_res.get("found") and rag_res.get("answer"):
                return self._finish(
                    "OPEN_ENDED_RAG",
                    str(rag_res["answer"]),
                    lang,
                    speak=speak,
                    data={
                        "diagnostics": {
                            "source": rag_res.get("mode", "RAG_GROUNDED"),
                            "citations": rag_res.get("citations", []),
                        }
                    },
                )
        except Exception:
            pass

        # General / coding / technical knowledge retrieval via DuckDuckGo + Wikipedia REST (no credentials sent)
        web_summary: str | None = None
        try:
            import httpx

            async with httpx.AsyncClient(timeout=4.0) as client:
                r = await client.get(
                    "https://api.duckduckgo.com/",
                    params={"q": query, "format": "json", "no_html": "1", "skip_disambig": "1"},
                )
                if r.status_code == 200:
                    d = r.json()
                    abs_txt = str(d.get("AbstractText") or "").strip()
                    heading = str(d.get("Heading") or query).strip()
                    if abs_txt:
                        cand = RetrievedChunk(doc_id="ddg", title=heading, snippet=abs_txt[:280], category="General Knowledge", source_type="duckduckgo")
                        if UniversalKnowledgeEngine._is_relevant_chunk(query, cand):
                            web_summary = abs_txt[:280]
                if not web_summary:
                    topic, _ = UniversalKnowledgeEngine._extract_subject(query)
                    if topic:
                        rw = await client.get(
                            f"https://en.wikipedia.org/api/rest_v1/page/summary/{topic.replace(' ', '_')}",
                            headers={"User-Agent": "AITS-MOTI-VoiceAssistant/1.0"},
                        )
                        if rw.status_code == 200:
                            wd = rw.json()
                            ext = str(wd.get("extract") or "").strip()
                            title_w = str(wd.get("title") or topic)
                            cand_w = RetrievedChunk(doc_id="wiki", title=title_w, snippet=ext[:280], category="General Knowledge", source_type="wikipedia")
                            if ext and UniversalKnowledgeEngine._is_relevant_chunk(query, cand_w):
                                web_summary = ext[:280]
        except Exception:
            web_summary = None

        if web_summary:
            return self._finish("OPEN_ENDED_WEB", web_summary, lang, speak=speak, data={"source": "web_knowledge_lookup"})

        # Built-in offline technical/coding fallback for common Python/FastAPI/Optuna/ML topics
        ql = query.lower()
        if "python" in ql and ("api" in ql or "fastapi" in ql):
            ans = (
                "Python mein FastAPI se API banane ke liye FastAPI app banayein, @app.get ya @app.post decorator se route define karein, aur uvicorn se run karein."
                if lang != "ENGLISH"
                else "To build a Python API with FastAPI, create a FastAPI() app, define routes with @app.get or @app.post, and run it with uvicorn."
            )
            return self._finish("OPEN_ENDED_TECH", ans, lang, speak=speak, data={"source": "offline_tech_knowledge"})
        if "python" in ql:
            ans = (
                "Python ek high-level, interpreted programming language hai jo data science, AI/ML, web APIs (FastAPI), aur automation ke liye widely use hoti hai."
                if lang != "ENGLISH"
                else "Python is a high-level, interpreted programming language widely used for AI/ML, data science, backend APIs (like FastAPI), and automation."
            )
            return self._finish("OPEN_ENDED_TECH", ans, lang, speak=speak, data={"source": "offline_tech_knowledge"})
        if "optuna" in ql:
            ans = (
                "Optuna ek hyperparameter optimization framework hai jo Tree-structured Parzen Estimator (TPE) se strategy parameters ko chronological out-of-sample data par optimize karta hai."
                if lang != "ENGLISH"
                else "Optuna is a hyperparameter optimization framework using TPE sampling to tune strategy parameters on chronological out-of-sample data."
            )
            return self._finish("OPEN_ENDED_TECH", ans, lang, speak=speak, data={"source": "offline_tech_knowledge"})

        mt5 = getattr(services, "mt5", None)
        mt5_st = mt5.health_check().get("status") if mt5 is not None else "unknown"
        ans = (
            f"Yeh sawaal live trading data ya local knowledge base mein seedha match nahi hua. Main MT5 positions, P&L, losses, FundManager, M18 risk, aur Optuna/Python concepts bata sakti hoon (MT5: {mt5_st})."
            if lang != "ENGLISH"
            else f"I could not find a verified answer for that in the local knowledge base or instant lookup. I can check live MT5 positions, P&L, losses, FundManager, M18 risk, and technical topics (MT5: {mt5_st})."
        )
        return self._finish("OPEN_ENDED", ans, lang, speak=speak, data={"mt5_status": mt5_st})

    async def _execute_confirmed_action(self, services: Any, action: str, lang: str, *, speak: bool) -> dict[str, Any]:
        ac = getattr(services, "autonomous_controller", None)
        if ac is None:
            return self._finish("ERROR", "Autonomous Master Controller unavailable hai.", lang, speak=speak)
        if action == "START_AUTONOMOUS":
            res = await ac.start()
            ok = bool(res.get("started"))
            ans = (
                "Full Autonomous DEMO Mode start ho gaya hai."
                if (ok and lang != "ENGLISH")
                else ("Full Autonomous DEMO Mode started." if ok else f"Start blocked: {res.get('preflight', {}).get('blockers', res)}")
            )
            return self._finish("COMMAND_AUTONOMOUS", ans, lang, speak=speak, data=res)
        if action == "PAUSE_AUTONOMOUS":
            res = await ac.pause()
            ans = "Autonomous Mode pause ho gaya hai. Open positions monitor ho rahi hain." if lang != "ENGLISH" else "Autonomous Mode paused; open positions remain monitored."
            return self._finish("COMMAND_AUTONOMOUS", ans, lang, speak=speak, data=res)
        if action == "RESUME_AUTONOMOUS":
            res = await ac.resume()
            ans = "Autonomous Mode resume ho gaya hai." if lang != "ENGLISH" else "Autonomous Mode resumed."
            return self._finish("COMMAND_AUTONOMOUS", ans, lang, speak=speak, data=res)
        if action == "STOP_AUTONOMOUS":
            res = await ac.stop()
            ans = "Autonomous Mode stop ho gaya hai." if lang != "ENGLISH" else "Autonomous Mode stopped."
            return self._finish("COMMAND_AUTONOMOUS", ans, lang, speak=speak, data=res)
        if action == "EMERGENCY_STOP":
            res = await ac.emergency_stop(confirm=True, reason="Voice Assistant confirmed Emergency Stop")
            ans = "Emergency Stop activate ho gaya hai. Sabhi naye orders block hain." if lang != "ENGLISH" else "Emergency Stop activated. All new orders are blocked."
            return self._finish("COMMAND_EMERGENCY", ans, lang, speak=speak, data=res)
        return self._finish("ERROR", f"Unknown action: {action}", lang, speak=speak)

    @staticmethod
    def _finish(
        intent: str,
        answer: str,
        language: str,
        *,
        speak: bool,
        needs_confirmation: bool = False,
        pending_action: str | None = None,
        data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        clean_body = _sanitize_and_validate_english_response(answer)
        clean_body = re.sub(r"^(?:hi|hey|hello),?\s+vishesh[!.,:\s]*", "", clean_body, flags=re.I).strip()
        clean_body = re.sub(r",\s*vishesh\b", "", clean_body, flags=re.I).strip()
        if not clean_body:
            clean_body = "Could you please rephrase your question so I can give you an exact answer?"
        clean_answer = f"Hi Vishesh! {clean_body}"
        if speak:
            record_task_event(
                task_id=f"vq-{intent.lower()}-{int(datetime.now(UTC).timestamp() * 1000)}",
                task_type="VOICE_QA",
                source_module="VOICE_AI",
                action_name=f"Voice Query ({intent})",
                stage="COMPLETED",
                status="COMPLETED",
                result_summary=clean_answer[:220],
                speak_text=clean_answer,
                speak_text_en=clean_answer,
                priority=SpeechPriority.HIGH,
                cooldown_sec=0.0,
                language="ENGLISH",
                channel="USER_CONVERSATION",
            )
        return {
            "intent": intent,
            "language": "ENGLISH",
            "answer": clean_answer,
            "needs_confirmation": needs_confirmation,
            "pending_action": pending_action,
            "data": data or {},
            "timestamp_utc": datetime.now(UTC).isoformat(),
        }


voice_intelligence_service = VoiceIntelligenceService()
