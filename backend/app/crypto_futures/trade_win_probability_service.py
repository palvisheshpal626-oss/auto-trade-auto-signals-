"""Shared Trade Win Probability Service (single backend source of truth).

Strictly separates:
- Validated conditional probability of net-profitable exit (P(net_pnl > 0 | filled))
- Experimental research estimate from 3-way purged triple-barrier models (NOT validated for live execution)
- Historical strategy win rate (aggregate past performance, NOT individual trade probability)
- Opportunity ranking score (never converted to a win probability)
- Outcome categories: win, loss, breakeven/unresolved (loss != 100 - win when breakeven exists)
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ARTIFACT_PATH = Path(__file__).resolve().parent / "artifacts" / "tb48_prob_metrics_v1.json"
PROB_SERVICE_VERSION = "trade-win-prob-v1.0.0"

_CACHE: dict[str, Any] | None = None
_CACHE_MTIME: float = -1.0


def load_tb48_artifact() -> dict[str, Any]:
    """Load the latest real 3-way purged triple-barrier probability artifact (cached by mtime)."""
    global _CACHE, _CACHE_MTIME
    if not ARTIFACT_PATH.exists():
        return {}
    try:
        mt = ARTIFACT_PATH.stat().st_mtime
        if _CACHE is not None and mt == _CACHE_MTIME:
            return _CACHE
        data = json.loads(ARTIFACT_PATH.read_text(encoding="utf-8"))
        _CACHE = data
        _CACHE_MTIME = mt
        return data
    except Exception:
        return {}


def evaluate_trade_win_probability(
    *,
    symbol: str,
    direction: str,
    is_fresh: bool = True,
    strategy_validated: bool = False,
    historical_strategy_win_rate_pct: float | None = None,
    historical_sample_size: int | None = None,
    breakeven_required_prob_pct: float | None = None,
    net_rr: float | None = None,
    min_independent_samples: int = 100,
) -> dict[str, Any]:
    """Return the exact unified probability contract consumed by UI, Capital API, M18, and MOTI."""
    sym = symbol.upper()
    d = direction.upper()
    if d == "BUY":
        d = "LONG"
    elif d == "SELL":
        d = "SHORT"

    artifact = load_tb48_artifact()
    sym_entry = (artifact.get("symbols") or {}).get(sym, {})
    target_key = f"{d}_TP6_SL3_48H"
    model_info = sym_entry.get(target_key)

    base: dict[str, Any] = {
        "service_version": PROB_SERVICE_VERSION,
        "symbol": sym,
        "direction": d,
        "model_version": model_info.get("model_version") if model_info else None,
        # Primary validated fields (strictly None unless ALL validation gates pass!)
        "trade_win_prob_pct": None,
        "trade_loss_prob_pct": None,
        "breakeven_prob_pct": None,
        # Separate experimental research estimate (clearly flagged NOT validated)
        "experimental_win_prob_pct": None,
        "experimental_loss_prob_pct": None,
        "experimental_breakeven_prob_pct": None,
        "experimental_auc": None,
        "experimental_bss_raw": None,
        "experimental_bss_iso": None,
        # Historical aggregate strategy metric (kept separate from individual trade probability)
        "historical_strategy_win_rate_pct": (
            round(float(historical_strategy_win_rate_pct), 2)
            if historical_strategy_win_rate_pct is not None
            else None
        ),
        "effective_sample_size": (
            int(historical_sample_size)
            if historical_sample_size is not None
            else (int(model_info["n_ev"]) if model_info and model_info.get("n_ev") is not None else None)
        ),
        "uncertainty_low_pct": None,
        "uncertainty_high_pct": None,
        "breakeven_required_prob_pct": (
            round(float(breakeven_required_prob_pct), 2)
            if breakeven_required_prob_pct is not None
            else None
        ),
        "expected_net_value_r": None,
        "validation_status": "UNAVAILABLE",
        "is_validated": False,
        "display_label": "Win Probability: Not Available",
        "unavailable_reason": "MODEL_UNAVAILABLE",
        "validation_progress": (
            f"samples={historical_sample_size}/{min_independent_samples}"
            if historical_sample_size is not None
            else "no_live_model_artifact"
        ),
    }

    if not is_fresh:
        base["unavailable_reason"] = "STALE_MARKET_DATA"
        base["display_label"] = "Win Probability: Not Available (Stale data)"
        return base

    if d not in ("LONG", "SHORT") or not model_info:
        base["unavailable_reason"] = "MODEL_UNAVAILABLE"
        return base

    p_win = model_info.get("latest_p_win_iso")
    p_loss = model_info.get("latest_p_loss_iso")
    p_be = model_info.get("latest_p_timeout_be", 0.0)
    ci_lo = model_info.get("latest_ci_low_pct")
    ci_hi = model_info.get("latest_ci_high_pct")
    bss_raw = float(model_info.get("bss_raw") or -1.0)
    bss_iso = float(model_info.get("bss_iso") or -1.0)
    n_ev = int(model_info.get("n_ev") or 0)
    auc = model_info.get("auc")

    if p_win is not None and p_loss is not None:
        win_pct = round(max(0.0, min(100.0, float(p_win) * 100.0)), 2)
        loss_pct = round(max(0.0, min(100.0, float(p_loss) * 100.0)), 2)
        be_pct = round(max(0.0, min(100.0, float(p_be) * 100.0)), 2)
        base["experimental_win_prob_pct"] = win_pct
        base["experimental_loss_prob_pct"] = loss_pct
        base["experimental_breakeven_prob_pct"] = be_pct
        base["experimental_auc"] = round(float(auc), 4) if auc is not None else None
        base["experimental_bss_raw"] = round(bss_raw, 5)
        base["experimental_bss_iso"] = round(bss_iso, 5)
        base["uncertainty_low_pct"] = round(float(ci_lo), 2) if ci_lo is not None else None
        base["uncertainty_high_pct"] = round(float(ci_hi), 2) if ci_hi is not None else None
        base["effective_sample_size"] = n_ev

    # Determine whether independent validation & positive EV genuinely pass
    positive_bss = bss_raw > 0.0 and bss_iso > 0.0
    enough_samples = n_ev >= min_independent_samples
    ev_positive = (
        base["experimental_win_prob_pct"] is not None
        and breakeven_required_prob_pct is not None
        and base["experimental_win_prob_pct"] > breakeven_required_prob_pct
    )

    if positive_bss and enough_samples and strategy_validated and ev_positive:
        # Fully validated path (only reachable when ALL gates genuinely pass!)
        base["trade_win_prob_pct"] = base["experimental_win_prob_pct"]
        base["trade_loss_prob_pct"] = base["experimental_loss_prob_pct"]
        base["breakeven_prob_pct"] = base["experimental_breakeven_prob_pct"]
        base["validation_status"] = "VALIDATED_POSITIVE_BSS"
        base["is_validated"] = True
        base["display_label"] = "Validated Trade Win Probability"
        base["unavailable_reason"] = None
        if net_rr is not None:
            pw = base["trade_win_prob_pct"] / 100.0
            base["expected_net_value_r"] = round((pw * float(net_rr)) - (1.0 - pw), 4)
        base["validation_progress"] = f"PASS (BSS_iso={bss_iso:+.5f}, n={n_ev})"
        return base

    # Honest non-validated classification with exact root-cause reason
    if base["experimental_win_prob_pct"] is not None:
        base["validation_status"] = "EXPERIMENTAL_NOT_VALIDATED"
        base["display_label"] = "Experimental probability — Not validated"
    if not positive_bss:
        base["unavailable_reason"] = "PROBABILITY_CALIBRATION_FAILED"
        base["validation_progress"] = f"BSS_raw={bss_raw:+.5f}, BSS_iso={bss_iso:+.5f}, n={n_ev}"
    elif not enough_samples:
        base["unavailable_reason"] = "INSUFFICIENT_INDEPENDENT_SAMPLES"
        base["validation_progress"] = f"n={n_ev}/{min_independent_samples}"
    elif not ev_positive and breakeven_required_prob_pct is not None:
        base["unavailable_reason"] = "BELOW_BREAKEVEN_PROBABILITY"
        base["validation_progress"] = (
            f"exp_p={base['experimental_win_prob_pct']}% < be={breakeven_required_prob_pct:.2f}% "
            f"(BSS_iso={bss_iso:+.5f})"
        )
    elif not strategy_validated:
        base["unavailable_reason"] = "STRATEGY_NOT_INDEPENDENTLY_VALIDATED"
        base["validation_progress"] = (
            f"BSS_iso={bss_iso:+.5f}, n={n_ev} — awaiting independent strategy validation"
        )
    else:
        base["unavailable_reason"] = "CALIBRATION_PENDING"
    return base


def get_probability_universe_summary() -> dict[str, Any]:
    """Return latest model-backed experimental probabilities across tracked liquid pairs."""
    artifact = load_tb48_artifact()
    symbols = artifact.get("symbols") or {}
    rows: list[dict[str, Any]] = []
    for sym, targets in symbols.items():
        for d in ("LONG", "SHORT"):
            if f"{d}_TP6_SL3_48H" in targets:
                rows.append(
                    evaluate_trade_win_probability(
                        symbol=sym,
                        direction=d,
                        is_fresh=True,
                        strategy_validated=False,
                        breakeven_required_prob_pct=34.60,
                    )
                )
    return {
        "service_version": PROB_SERVICE_VERSION,
        "generated_at_utc": artifact.get("generated_at_utc"),
        "source_dataset": artifact.get("source_dataset"),
        "rows": rows,
        "execution_allowed": False,
        "note": "Experimental estimates are NOT validated live trading probabilities. Strategy validation & EV > 0 remain mandatory.",
    }
