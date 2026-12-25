"""Local General Conversation Corpus & Intent Loader (ChatterBot Corpus + PyTorch Chatbot + Hinglish/English).

Attribution & Licenses:
- ChatterBot Corpus (BSD-3-Clause): backend/data/conversation_corpus/chatterbot_corpus/LICENSE
- PyTorch Chatbot intents.json (MIT): backend/data/conversation_corpus/pytorch_chatbot/LICENSE
"""

from __future__ import annotations

import json
import random
import re
from pathlib import Path
from typing import Any

import yaml
from rapidfuzz import fuzz

CORPUS_DIR = Path(__file__).resolve().parents[2] / "data" / "conversation_corpus"

_BUILT_IN_PAIRS: list[tuple[str, str, str, str]] = [
    # (tag, pattern, response_en, response_hinglish)
    ("identity", "what is your name", "I am MOTI, your personal AI and trading assistant.", "Mera naam MOTI hai, main aapki AI aur trading assistant hoon."),
    ("identity", "tumhara naam kya hai", "My name is MOTI, your personal AI and trading assistant.", "Mera naam MOTI hai, main aapki personal AI aur trading assistant hoon."),
    ("identity", "who are you", "I am MOTI, an always-ready AI voice assistant integrated with your trading terminal.", "Main MOTI hoon, aapki personal AI voice assistant jo general baat-cheet aur live trading dono mein help karti hai."),
    ("identity", "how are you", "I am doing great and ready to help you! How are you doing?", "Main bilkul theek hoon! Aap bataiye, aaj kya karna hai?"),
    ("identity", "kaise ho", "I am doing great! Tell me, what would you like to do today?", "Main bilkul theek hoon! Aap bataiye, aaj kya karna hai?"),
    ("identity", "tum kaise ho", "I am doing great! Tell me, what would you like to do today?", "Main bilkul theek hoon! Aap bataiye, aaj kya karna hai?"),
    ("identity", "kya kar rahe ho", "I am monitoring the markets and ready to chat or help you.", "Main markets monitor kar rahi hoon aur aapke sawaalon ke liye ready hoon."),
    ("identity", "are you there", "Yes, I am right here and listening.", "Haan, main yahin hoon aur sun rahi hoon."),
    ("identity", "are you busy", "Not at all! What would you like to talk about or check?", "Bilkul nahi! Bataiye, aapko kya baat karni hai ya kya check karna hai?"),
    ("identity", "what are you doing", "I am monitoring the markets and ready to chat or answer your questions.", "Main markets monitor kar rahi hoon aur aapke sawaalon ke liye ready hoon."),
    ("identity", "what can you do", "I can chat with you, answer general and technical questions like Python or FastAPI, and inspect live MT5 DEMO positions, P&L, M18 risk, and market opportunities.", "Main aapke saath normal baat-cheet kar sakti hoon, Python aur FastAPI jaise general tech sawaalon ke jawaab de sakti hoon, aur live MT5 DEMO positions, P&L, M18 risk aur opportunities check kar sakti hoon."),
    ("identity", "tum kya kar sakte ho", "I can help with everyday conversation, coding and general knowledge, and live MT5 DEMO trading analysis.", "Main normal baat-cheet kar sakti hoon, coding aur general knowledge samjha sakti hoon, aur aapke live MT5 DEMO trades, P&L aur market analysis bata sakti hoon."),
    ("identity", "can you help me", "Of course! Ask me anything—general questions, coding help, or live trading updates.", "Bilkul! Aap kuch bhi pooch sakte hain—general sawaal, coding help, ya live trading updates."),
    ("greeting", "hello moti", "Hello! How can I help you today?", "Hello! Bataiye, main aapki kya madad kar sakti hoon?"),
    ("greeting", "hello", "Hello! How can I help you today?", "Hello! Bataiye, kya help chahiye?"),
    ("greeting", "hi", "Hi there! What would you like to talk about?", "Hi! Bataiye, aaj kya baat karni hai?"),
    ("greeting", "good morning", "Good morning! Hope you have a great day ahead.", "Good morning! Aapka din shubh ho."),
    ("greeting", "good afternoon", "Good afternoon! How can I help you today?", "Good afternoon! Aaj main aapki kya madad kar sakti hoon?"),
    ("greeting", "good evening", "Good evening! What's on your mind?", "Good evening! Bataiye, kya chal raha hai?"),
    ("greeting", "good night", "Good night! Take care and rest well.", "Good night! Apna khayal rakhiyega."),
    ("polite", "thank you", "You're welcome! Anytime.", "Aapka swagat hai! Jab chahein poochiye."),
    ("polite", "thanks", "You're very welcome!", "Welcome! Koi baat nahi."),
    ("polite", "sorry", "No problem at all!", "Koi baat nahi, sab theek hai!"),
    ("polite", "no problem", "Glad we're on the same page!", "Badhiya!"),
    ("polite", "that is great", "Awesome! Let me know if you need anything else.", "Bahut badhiya! Kuch aur chahiye toh bataiye."),
    ("polite", "okay", "Got it! Let me know whenever you need something.", "Theek hai! Jab zaroorat ho bataiye."),
    ("polite", "achha", "Got it! Let me know if you want to ask anything else.", "Ji! Aur kuch poochhna ho toh bataiye."),
    ("polite", "samajh gaya", "Great! Feel free to ask your next question.", "Badhiya! Agla sawaal pooch sakte hain."),
    ("polite", "understood", "Great! Feel free to ask your next question.", "Badhiya! Agla sawaal pooch sakte hain."),
    ("polite", "goodbye", "Goodbye! I will stay ready whenever you say Hey Moti.", "Alvida! Jab bhi zaroorat ho bas Hey Moti boliye."),
    ("casual", "let us talk", "Sure! What topic would you like to chat about?", "Zaroor! Kis topic par baat karni hai?"),
    ("casual", "chalo baat karte hain", "Sure! What topic would you like to chat about?", "Bilkul! Bataiye, kis baare mein baat karein?"),
    ("casual", "aaj kya naya hai", "Today I am ready with continuous wake-word listening, live MT5 DEMO tracking, and general tech/AI Q&A. What would you like to explore?", "Aaj main live MT5 DEMO tracking, market scanning, aur general tech/AI Q&A ke liye ready hoon. Bataiye kya check karein?"),
    ("casual", "moti mujhe ek idea do", "Here is a practical idea: you can review your M15 scanner opportunities alongside M18 risk rules or build a Python automation script for your daily workflow.", "Ek achha idea: aap apni trading journal ko Python se automate kar sakte hain ya M18 risk rules ke saath top M15 setups review kar sakte hain."),
    ("casual", "i am bored", "Let's fix that! Want to hear a joke, a fun fact, or explore something new in tech?", "Chaliye boredom door karte hain! Joke sunenge, fun fact, ya koi naya tech topic?"),
    ("casual", "mujhe kuch interesting batao", "Octopuses have three hearts and blue blood, and two of their hearts stop beating while they swim!", "Ek interesting fact: Octopus ke paas teen dil aur neela khoon hota hai, aur tairte waqt unke do dil ruk jaate hain!"),
    ("casual", "tell me a fun fact", "Fun fact: Honey never spoils—archaeologists have found 3,000-year-old honey in Egyptian tombs that is still edible.", "Fun fact: Shahad kabhi kharab nahi hota—Egypt ke 3,000 saal purane tombs mein bhi khane layak shahad mila hai."),
    ("casual", "tell me something interesting", "Octopuses have three hearts and blue blood, and two of their hearts actually stop beating when they swim.", "Ek interesting fact: Octopus ke paas teen dil aur neela khoon hota hai!"),
    ("tech", "what is python", "Python is a high-level, interpreted programming language used for automation, AI, machine learning, web backends, and data science.", "Python ek high-level programming language hai jo automation, AI, machine learning, web backends aur data science mein use hoti hai."),
    ("tech", "python kya hai", "Python is a high-level programming language used for automation, AI, web backends, and data science.", "Python ek aasaan aur powerful programming language hai jo AI, machine learning, automation aur FastAPI jaise web backends banane mein use hoti hai."),
    ("tech", "what is cryptocurrency", "Cryptocurrency is a digital asset secured by cryptography on decentralized blockchain networks like Bitcoin and Ethereum.", "Cryptocurrency ek digital currency hai jo blockchain aur cryptography par chalti hai, jaise Bitcoin aur Ethereum."),
    ("tech", "how does forex trading work", "Forex trading involves buying one currency while simultaneously selling another in pairs like EURUSD based on exchange-rate movements.", "Forex trading mein ek currency kharidi jaati hai aur doosri bechi jaati hai, jaise EURUSD pair mein exchange rate ke badlav par trade hota hai."),
    ("tech", "explain databases", "A database is an organized system for storing, querying, and managing structured or unstructured data reliably.", "Database ek organized system hai jo data ko safely store, search aur manage karne ke kaam aata hai, jaise SQLite aur PostgreSQL."),
    ("tech", "what is javascript", "JavaScript is the core programming language of the web, used to build interactive browser interfaces and Node.js backend services.", "JavaScript web ki main programming language hai jo interactive browser UIs aur Node.js backends banane mein use hoti hai."),
    ("tech", "what is fastapi", "FastAPI is a modern, high-performance Python web framework for building APIs with automatic validation and async support.", "FastAPI ek fast aur modern Python web framework hai jo automatic validation aur async support ke saath APIs banane ke liye use hota hai."),
    ("tech", "what is react", "React is a popular JavaScript library for building fast, component-based user interfaces for web applications.", "React ek popular JavaScript library hai jo component-based web user interfaces banane ke liye use hoti hai."),
    ("tech", "what is artificial intelligence", "Artificial intelligence is the field of computer science focused on building systems that can learn, reason, perceive, and solve problems.", "Artificial intelligence computer science ki woh branch hai jo aise systems banati hai jo seekh sakein, samajh sakein aur problems solve kar sakein."),
    ("tech", "what is machine learning", "Machine learning is a subset of AI where algorithms learn patterns from historical data to make predictions or decisions without explicit rules.", "Machine learning AI ka ek hissa hai jismein algorithms data se patterns seekh kar predictions aur decisions lete hain."),
    ("tech", "explain machine learning", "Machine learning is a subset of AI where algorithms learn patterns from historical data to make predictions or decisions.", "Machine learning AI ka hissa hai jismein computer models purane data se patterns seekh kar naye data par predictions dete hain."),
    ("tech", "what is an api", "An API, or Application Programming Interface, is a set of rules that lets two software applications communicate and exchange data.", "API ka matlab Application Programming Interface hai—yeh rules ka set hai jo do software applications ko aapas mein data exchange karne deta hai."),
    ("tech", "what is a database", "A database is an organized system for storing, querying, and managing structured or unstructured data reliably.", "Database ek organized system hai jo data ko reliably store, query aur manage karne ke liye use hota hai."),
    ("tech", "what is cloud computing", "Cloud computing delivers servers, storage, databases, networking, and AI services over the internet on demand.", "Cloud computing internet ke zariye servers, storage, databases aur AI services on-demand provide karta hai."),
    ("tech", "what is cybersecurity", "Cybersecurity is the practice of protecting computers, networks, APIs, and data from unauthorized access or digital attacks.", "Cybersecurity computers, networks, APIs aur data ko unauthorized access aur cyber attacks se bachane ki practice hai."),
]


class GeneralConversationCorpus:
    """In-memory indexed general conversation & knowledge store loaded from local corpora."""

    def __init__(self, corpus_dir: Path = CORPUS_DIR) -> None:
        self.corpus_dir = corpus_dir
        self.entries: list[dict[str, Any]] = []
        self.intent_groups: dict[str, list[str]] = {}
        self.sources_loaded: list[str] = []
        self._load()

    def _load(self) -> None:
        # 1. Built-in bilingual persona & core tech/conversation pairs
        for tag, pat, ans_en, ans_hi in _BUILT_IN_PAIRS:
            self.entries.append(
                {
                    "tag": tag,
                    "pattern": pat.lower(),
                    "answer_en": ans_en,
                    "answer_hinglish": ans_hi,
                    "source": "builtin_bilingual",
                }
            )

        # 2. PyTorch Chatbot intents.json (MIT) — adapt conversational tags (exclude shop-only tags)
        pt_file = self.corpus_dir / "pytorch_chatbot" / "intents.json"
        if pt_file.exists():
            try:
                data = json.loads(pt_file.read_text(encoding="utf-8"))
                allowed_tags = {"greeting", "goodbye", "thanks", "funny"}
                for intent in data.get("intents", []):
                    tag = str(intent.get("tag", "")).lower()
                    if tag not in allowed_tags:
                        continue
                    responses = [str(r).strip() for r in intent.get("responses", []) if str(r).strip()]
                    if responses:
                        self.intent_groups[tag] = responses
                    for pat in intent.get("patterns", []):
                        p_clean = str(pat).strip().lower()
                        if p_clean and responses:
                            self.entries.append(
                                {
                                    "tag": tag,
                                    "pattern": p_clean,
                                    "answer_en": responses[0],
                                    "answer_hinglish": responses[0],
                                    "responses": responses,
                                    "source": "pytorch_chatbot_mit",
                                }
                            )
                self.sources_loaded.append("pytorch_chatbot_intents")
            except Exception:
                pass

        # 3. ChatterBot Corpus YAML files (BSD-3-Clause)
        cb_dir = self.corpus_dir / "chatterbot_corpus"
        if cb_dir.exists():
            for yml_path in sorted(cb_dir.glob("*.yml")):
                try:
                    raw = yaml.safe_load(yml_path.read_text(encoding="utf-8"))
                    convs = raw.get("conversations", []) if isinstance(raw, dict) else []
                    cat = yml_path.stem
                    for pair in convs:
                        if isinstance(pair, list) and len(pair) >= 2:
                            q = str(pair[0]).strip().lower()
                            a = str(pair[1]).strip()
                            # Skip overly specific ChatterBot self-reference answers
                            if q and a and "chatterbot" not in a.lower():
                                self.entries.append(
                                    {
                                        "tag": cat,
                                        "pattern": q,
                                        "answer_en": a,
                                        "answer_hinglish": a,
                                        "source": "chatterbot_corpus_bsd3",
                                    }
                                )
                    self.sources_loaded.append(f"chatterbot:{cat}")
                except Exception:
                    pass

    @staticmethod
    def _clean(text: str) -> str:
        return re.sub(r"[^a-z0-9\s]", " ", text.lower()).strip()

    def lookup(self, query: str, *, language: str = "HINGLISH", min_score: int = 84) -> dict[str, Any] | None:
        """Return best matching conversational/knowledge response without exposing internal corpus IDs."""
        cq = self._clean(query)
        if not cq:
            return None

        # Exact match first (prefer builtin_bilingual when available)
        exact_matches = [e for e in self.entries if self._clean(e["pattern"]) == cq]
        if exact_matches:
            chosen = next((e for e in exact_matches if e["source"] == "builtin_bilingual"), exact_matches[0])
            resps = chosen.get("responses")
            ans = (
                random.choice(resps)
                if isinstance(resps, list) and resps and chosen["tag"] in ("funny", "greeting", "thanks", "goodbye")
                else (chosen["answer_hinglish"] if language.upper() != "ENGLISH" else chosen["answer_en"])
            )
            return {"answer": ans, "tag": chosen["tag"], "score": 100}

        # Fuzzy match over patterns
        best_entry: dict[str, Any] | None = None
        best_score = 0.0
        for e in self.entries:
            cp = self._clean(e["pattern"])
            if not cp:
                continue
            score = float(fuzz.token_sort_ratio(cq, cp))
            if cq == cp:
                score = 100.0
            elif e["source"] == "builtin_bilingual" and score >= min_score:
                score += 1.5
            if score > best_score:
                best_score = score
                best_entry = e

        if best_entry is not None and best_score >= min_score:
            resps = best_entry.get("responses")
            ans = (
                random.choice(resps)
                if isinstance(resps, list) and resps and best_entry["tag"] in ("funny", "greeting", "thanks", "goodbye")
                else (best_entry["answer_hinglish"] if language.upper() != "ENGLISH" else best_entry["answer_en"])
            )
            return {"answer": ans, "tag": best_entry["tag"], "score": round(best_score, 1)}
        return None


general_conversation_corpus = GeneralConversationCorpus()
