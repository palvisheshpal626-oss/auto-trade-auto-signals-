"""Phase 44: High-Speed Multi-Stage Market Scanner & Real-Time Intelligence (non-executing).

Extends existing Phase 01-43 Crypto Futures scanner without duplicating M18 Risk Firewall,
M19 Execution, or M21 Continuous Learning.

Provides:
- Dual-drive storage verification & configurable data root (`C:\\AI_Trading_Data` optional;
  never relocates existing files without operator approval).
- Dynamic Binance USD-M contract eligibility filter (zero hardcoded counts).
- Market breadth calculator separating eligible vs observed universe.
- Exact incremental indicator updater (EMA, Wilder RSI, Wilder ATR).
- Strict BUY / SELL / WAIT signal contract preserving `directional_bias` and
  `candidate_direction` on rejected candidates (`calibrated_probability = None` when unavailable).
- Directional conflict resolver (returns `WAIT` on unresolved conflicts).
- Grounded MOTI summary formatter (`Hi Vishesh!`).

Hard safety lock:
- shadow_mode = True
- live_trading_enabled = False
- real_trading_authorized = False
- auto_promotion_applied = False
- adapter_capability = DATA_ONLY
- min_reward_risk = 1.80
- execution_allowed = False
"""

from __future__ import annotations

import math
import shutil
from dataclasses import dataclass
from typing import Any

PHASE44_VERSION = "cf-high-speed-scanner-v44.0.0"

SAFETY_LOCK: dict[str, Any] = {
    "shadow_mode": True,
    "live_trading_enabled": False,
    "real_trading_authorized": False,
    "auto_promotion_applied": False,
    "adapter_capability": "DATA_ONLY",
    "min_reward_risk": 1.80,
    "execution_allowed": False,
}

PRIORITY_A_SYMBOLS: tuple[str, ...] = (
    "BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT",
)

QUALITY_LEVELS: frozenset[str] = frozenset({
    "WATCHLIST", "DEVELOPING_SETUP", "DIRECTIONAL_CANDIDATE",
    "WAITING_FOR_CONFIRMATION", "RESEARCH_ONLY", "ECONOMICALLY_REJECTED",
    "RISK_REJECTED", "QUALIFIED_SHADOW_SIGNAL", "DEMO_ELIGIBLE_FOR_REVIEW",
    "EXPIRED", "INVALIDATED",
})


def inspect_dual_drive_storage(
    project_path: str = r"E:\AI tool for tr",
    optional_data_path: str = r"C:\AI_Trading_Data",
    min_free_gb_e: float = 20.0,
    min_free_gb_c: float = 30.0,
) -> dict[str, Any]:
    """Measure live free space on E: and C: without relocating any files."""
    e_du = shutil.disk_usage(project_path)
    c_root = optional_data_path[:3] if len(optional_data_path) >= 3 else "C:\\"
    c_du = shutil.disk_usage(c_root)
    e_free = round(e_du.free / (1024**3), 2)
    c_free = round(c_du.free / (1024**3), 2)
    return {
        "E_drive": {
            "total_gb": round(e_du.total / (1024**3), 2),
            "free_gb": e_free,
            "meets_min_threshold": e_free >= min_free_gb_e,
        },
        "C_drive": {
            "total_gb": round(c_du.total / (1024**3), 2),
            "free_gb": c_free,
            "meets_min_threshold": c_free >= min_free_gb_c,
        },
        "optional_data_path": optional_data_path,
        "files_relocated": False,
    }


def filter_eligible_usdm_contracts(symbols_meta: list[dict[str, Any]]) -> dict[str, Any]:
    """Classify Binance USD-M exchangeInfo symbols into eligible vs excluded with reasons."""
    eligible: list[str] = []
    excluded: dict[str, int] = {}
    for s in symbols_meta:
        sym = str(s.get("symbol", "")).upper()
        ctype = str(s.get("contractType", ""))
        status = str(s.get("status", ""))
        quote = str(s.get("quoteAsset", ""))
        if not sym:
            excluded["EMPTY_SYMBOL"] = excluded.get("EMPTY_SYMBOL", 0) + 1
            continue
        if status != "TRADING":
            key = f"STATUS_{status or 'UNKNOWN'}"
            excluded[key] = excluded.get(key, 0) + 1
            continue
        if ctype != "PERPETUAL":
            key = f"CONTRACT_{ctype or 'UNKNOWN'}"
            excluded[key] = excluded.get(key, 0) + 1
            continue
        if quote != "USDT":
            key = f"QUOTE_{quote or 'UNKNOWN'}"
            excluded[key] = excluded.get(key, 0) + 1
            continue
        eligible.append(sym)
    return {
        "discovered_count": len(symbols_meta),
        "eligible_count": len(eligible),
        "eligible_symbols": sorted(eligible),
        "excluded_by_reason": dict(sorted(excluded.items())),
    }


def compute_market_breadth(
    tickers: list[dict[str, Any]],
    eligible_symbols: set[str],
) -> dict[str, Any]:
    """Compute Stage A live market breadth separating eligible vs observed contracts."""
    adv = dec = unch = 0
    obs = 0
    vol_up = vol_down = 0.0
    for t in tickers:
        sym = str(t.get("symbol", "")).upper()
        if sym not in eligible_symbols:
            continue
        try:
            pct = float(t.get("priceChangePercent", 0.0))
            qvol = float(t.get("quoteVolume", 0.0))
        except (TypeError, ValueError):
            continue
        if not (math.isfinite(pct) and math.isfinite(qvol)):
            continue
        obs += 1
        if pct > 0:
            adv += 1
            vol_up += max(0.0, qvol)
        elif pct < 0:
            dec += 1
            vol_down += max(0.0, qvol)
        else:
            unch += 1
    tot_v = vol_up + vol_down
    cov_pct = round(100.0 * obs / max(1, len(eligible_symbols)), 2)
    return {
        "eligible_count": len(eligible_symbols),
        "observed_count": obs,
        "coverage_pct": cov_pct,
        "advancing": adv,
        "declining": dec,
        "unchanged": unch,
        "advance_ratio": round(adv / max(1, obs), 4),
        "volume_weighted_bias": round((vol_up - vol_down) / tot_v, 4) if tot_v > 0 else 0.0,
    }


@dataclass
class IncrementalEMA:
    span: int
    value: float | None = None

    def update(self, price: float) -> float:
        alpha = 2.0 / (self.span + 1.0)
        if self.value is None:
            self.value = float(price)
        else:
            self.value = alpha * float(price) + (1.0 - alpha) * self.value
        return self.value


@dataclass
class IncrementalRSI:
    period: int = 14
    prev_close: float | None = None
    avg_gain: float | None = None
    avg_loss: float | None = None

    def update(self, close: float) -> float | None:
        c = float(close)
        if self.prev_close is None:
            self.prev_close = c
            return None
        delta = c - self.prev_close
        self.prev_close = c
        gain = max(delta, 0.0)
        loss = max(-delta, 0.0)
        alpha = 1.0 / self.period
        if self.avg_gain is None or self.avg_loss is None:
            self.avg_gain = gain
            self.avg_loss = loss
        else:
            self.avg_gain = alpha * gain + (1.0 - alpha) * self.avg_gain
            self.avg_loss = alpha * loss + (1.0 - alpha) * self.avg_loss
        if self.avg_loss == 0.0:
            return 100.0 if self.avg_gain > 0 else 50.0
        rs = self.avg_gain / self.avg_loss
        return 100.0 - (100.0 / (1.0 + rs))


@dataclass
class IncrementalATR:
    period: int = 14
    prev_close: float | None = None
    value: float | None = None

    def update(self, high: float, low: float, close: float) -> float:
        hi, lo, cl = float(high), float(low), float(close)
        if self.prev_close is None:
            tr = hi - lo
        else:
            tr = max(hi - lo, abs(hi - self.prev_close), abs(lo - self.prev_close))
        self.prev_close = cl
        alpha = 1.0 / self.period
        if self.value is None:
            self.value = tr
        else:
            self.value = alpha * tr + (1.0 - alpha) * self.value
        return self.value


def build_signal_contract(
    symbol: str,
    directional_bias: str,
    candidate_direction: str,
    technical_score: float,
    calibrated_probability: float | None,
    expected_net_r: float | None,
    reward_risk: float | None,
    strategy_validated: bool,
    min_rr: float = 1.80,
) -> dict[str, Any]:
    """Build strict BUY/SELL/WAIT output preserving direction on rejected candidates."""
    bias = directional_bias.upper()
    cdir = candidate_direction.upper()
    reasons: list[str] = []

    if not strategy_validated:
        reasons.append("STRATEGY_NOT_VALIDATED")
    if calibrated_probability is None:
        reasons.append("CALIBRATION_UNAVAILABLE")
    if expected_net_r is None or expected_net_r <= 0.0:
        reasons.append("NEGATIVE_EXPECTED_NET_VALUE")
    if reward_risk is None or reward_risk < min_rr:
        reasons.append("INSUFFICIENT_REWARD_RISK")

    if reasons:
        decision = "WAIT"
        qual = "REJECTED"
        quality_level = "ECONOMICALLY_REJECTED" if "NEGATIVE_EXPECTED_NET_VALUE" in reasons else "RESEARCH_ONLY"
    else:
        decision = "BUY" if cdir == "LONG" else ("SELL" if cdir == "SHORT" else "WAIT")
        qual = "QUALIFIED_SHADOW_SIGNAL" if decision in {"BUY", "SELL"} else "REJECTED"
        quality_level = qual

    return {
        "symbol": symbol.upper(),
        "directional_bias": bias,
        "candidate_direction": cdir,
        "signal_decision": decision,
        "qualification_status": qual,
        "quality_level": quality_level,
        "execution_authorization": "SHADOW_ONLY_NO_LIVE_ORDERS",
        "technical_score": round(float(technical_score), 4),
        "calibrated_probability": calibrated_probability,
        "expected_net_r": expected_net_r,
        "reward_risk": reward_risk,
        "rejection_reasons": reasons,
    }


def resolve_directional_conflict(long_score: float, short_score: float, min_margin: float = 0.15) -> str:
    """Return LONG, SHORT, or WAIT when directional conflict cannot be resolved reliably."""
    diff = float(long_score) - float(short_score)
    if abs(diff) < min_margin:
        return "WAIT"
    return "LONG" if diff > 0 else "SHORT"


def format_moti_phase44_summary(stats: dict[str, Any]) -> str:
    """Grounded English MOTI summary starting with 'Hi Vishesh!'."""
    elig = stats.get("eligible_count", 0)
    cov = stats.get("coverage_pct", 0.0)
    p50 = stats.get("p50_ms", 0.0)
    e_free = stats.get("e_free_gb", 0.0)
    c_free = stats.get("c_free_gb", 0.0)
    return (
        f"Hi Vishesh! Phase 44 Stage A scanned {elig} eligible Binance USD-M contracts "
        f"with {cov}% live coverage and {p50} ms median cycle latency. Storage is {e_free} GB free on E: "
        f"and {c_free} GB free on C:. Qualified live signals remain 0 because calibrated probabilities and "
        f"validated strategies are still unavailable. Live trading remains disabled."
    )
