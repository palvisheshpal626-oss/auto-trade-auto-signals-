"""Financial Speech Text Normalization for Hindi, Hinglish, and English."""

from __future__ import annotations

import re

SYMBOL_SPOKEN_MAP: dict[str, str] = {
    "EURUSD": "Euro US Dollar",
    "GBPUSD": "British Pound US Dollar",
    "USDJPY": "US Dollar Japanese Yen",
    "AUDUSD": "Australian Dollar US Dollar",
    "USDCAD": "US Dollar Canadian Dollar",
    "USDCHF": "US Dollar Swiss Franc",
    "NZDUSD": "New Zealand Dollar US Dollar",
    "EURGBP": "Euro British Pound",
    "EURJPY": "Euro Japanese Yen",
    "GBPJPY": "British Pound Japanese Yen",
    "AUDJPY": "Australian Dollar Japanese Yen",
    "NZDJPY": "New Zealand Dollar Japanese Yen",
    "XAUUSD": "Gold US Dollar",
    "XAGUSD": "Silver US Dollar",
    "BTCUSD": "Bitcoin US Dollar",
    "BTCUSDT": "Bitcoin US Dollar Tether",
    "ETHUSD": "Ethereum US Dollar",
    "ETHUSDT": "Ethereum US Dollar Tether",
    "SOLUSDT": "Solana US Dollar Tether",
    "XRPUSDT": "Ripple US Dollar Tether",
    "BNBUSDT": "Binance Coin US Dollar Tether",
}

TIMEFRAME_SPOKEN_MAP: dict[str, str] = {
    "M1": "1-minute timeframe",
    "M5": "5-minute timeframe",
    "M15": "15-minute timeframe",
    "M30": "30-minute timeframe",
    "H1": "1-hour timeframe",
    "H4": "4-hour timeframe",
    "D1": "daily timeframe",
    "W1": "weekly timeframe",
    "MN1": "monthly timeframe",
}

DIGIT_WORDS: dict[str, str] = {
    "0": "zero",
    "1": "one",
    "2": "two",
    "3": "three",
    "4": "four",
    "5": "five",
    "6": "six",
    "7": "seven",
    "8": "eight",
    "9": "nine",
}


def _spell_decimal(num_str: str) -> str:
    """Spell out decimal digits so prices like 1.07310 are never rounded or misread."""
    if "." not in num_str:
        return num_str
    whole, frac = num_str.split(".", 1)
    whole_spoken = " ".join(DIGIT_WORDS.get(ch, ch) for ch in whole) if len(whole) == 1 else whole
    if whole == "0":
        whole_spoken = "zero"
    frac_spoken = " ".join(DIGIT_WORDS.get(ch, ch) for ch in frac)
    return f"{whole_spoken} point {frac_spoken}"


def _format_currency_match(m: re.Match[str]) -> str:
    raw = m.group(1).replace(",", "")
    if "." in raw:
        dollars, cents = raw.split(".", 1)
        cents_i = int(cents[:2].ljust(2, "0"))
        if cents_i > 0:
            return f"{int(dollars)} dollars and {cents_i} cents"
        return f"{int(dollars)} dollars"
    return f"{int(raw)} dollars"


def normalize_for_speech(text: str, language: str = "HINGLISH") -> str:
    """Convert raw financial symbols, prices, lots, and timeframes into natural spoken text."""
    if not text:
        return ""

    # Strip raw JSON braces or stack trace lines if accidentally passed
    cleaned = re.sub(r"\{[^}]*\}", "", text)
    cleaned = re.sub(r"Traceback \(most recent call last\):.*", "", cleaned, flags=re.DOTALL)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()

    # Currency amounts ($25.50 -> 25 dollars and 50 cents)
    cleaned = re.sub(r"\$([0-9]+(?:,[0-9]{3})*(?:\.[0-9]{1,2})?)", _format_currency_match, cleaned)

    # Percentages (80.00% -> 80 percent)
    cleaned = re.sub(
        r"([0-9]+(?:\.[0-9]+)?)\s*%",
        lambda m: f"{m.group(1).rstrip('0').rstrip('.') if '.' in m.group(1) else m.group(1)} percent",
        cleaned,
    )

    # Lot sizes (0.01 lots -> zero point zero one lots)
    cleaned = re.sub(
        r"\b([0-9]+\.[0-9]+)\s*lots?\b",
        lambda m: f"{_spell_decimal(m.group(1))} lots",
        cleaned,
        flags=re.IGNORECASE,
    )

    # Known Forex/Crypto symbols
    for sym, spoken in SYMBOL_SPOKEN_MAP.items():
        cleaned = re.sub(rf"\b{re.escape(sym)}\b", spoken, cleaned)

    # Timeframes
    for tf, spoken_tf in TIMEFRAME_SPOKEN_MAP.items():
        cleaned = re.sub(rf"\b{re.escape(tf)}\b", spoken_tf, cleaned)

    # Direction & Trading Terms
    cleaned = re.sub(r"\bBUY\b", "Buy", cleaned)
    cleaned = re.sub(r"\bSELL\b", "Sell", cleaned)
    cleaned = re.sub(r"\bSL\b", "Stop Loss", cleaned)
    cleaned = re.sub(r"\bTP\b", "Take Profit", cleaned)
    cleaned = re.sub(r"\bTP1\b", "Take Profit 1", cleaned)
    cleaned = re.sub(r"\bTP2\b", "Take Profit 2", cleaned)
    cleaned = re.sub(r"\bTP3\b", "Take Profit 3", cleaned)

    # Decimal prices (3+ decimal places like 1.07310 or 154.230 -> digit-by-digit)
    cleaned = re.sub(
        r"\b([0-9]+\.[0-9]{3,6})\b",
        lambda m: _spell_decimal(m.group(1)),
        cleaned,
    )

    return re.sub(r"\s+", " ", cleaned).strip()
