"""Targeted regression tests for Crypto Futures signal clarity & dashboard refresh reliability."""
from __future__ import annotations

from pathlib import Path

from app.crypto_futures.signal_store import format_calibration_rejection_reason


def test_calibration_reason_never_contradicts_sample_floor():
    # Preliminary with n >= floor must NOT say UNAVAILABLE or imply n < floor
    msg_prelim = format_calibration_rejection_reason("PRELIMINARY_CALIBRATION", 126, 30)
    assert "PRELIMINARY_CALIBRATION" in msg_prelim
    assert "n=126 resolved >= 30 floor" in msg_prelim
    assert "UNAVAILABLE" not in msg_prelim

    # Unavailable with n < floor states exact shortfall
    msg_unavail = format_calibration_rejection_reason("UNAVAILABLE", 12, 30)
    assert "n=12 < 30" in msg_unavail

    # Backtest OOS only is distinct
    msg_bt = format_calibration_rejection_reason("BACKTEST_OOS_ONLY", 5, 30)
    assert "BACKTEST_OOS_ONLY" in msg_bt
    assert "5/30" in msg_bt

    # Unavailable even when n >= floor explains quality checks
    msg_q = format_calibration_rejection_reason("UNAVAILABLE", 87, 60)
    assert "87 < 60" not in msg_q
    assert "calibration quality checks not yet passed" in msg_q


def test_crypto_futures_page_uses_allsettled_abort_and_guards():
    src = Path(r"E:\AI tool for tr\frontend\src\app\crypto-futures\page.tsx").read_text(encoding="utf-8")
    assert "Promise.allSettled" in src
    assert "AbortController" in src
    assert "reqSeqRef" in src
    assert "inFlightRef" in src
    assert "Partial refresh failure" in src
    assert "await Promise.all([" not in src
