"""Deterministic Phase 40 tests: certificate schema, acceptance level cap, safety lock, MOTI summary."""

from __future__ import annotations

import json
from pathlib import Path

from app.core.final_acceptance_engine import (
    FINAL_ACCEPTANCE_VERSION,
    SAFETY_LOCK,
    compute_certificate_id,
    determine_final_acceptance_level,
    format_moti_acceptance_summary,
)


def test_acceptance_levels_and_safety_locks():
    assert determine_final_acceptance_level(False, True, True, True)["level"] == 0
    assert determine_final_acceptance_level(True, False, True, True)["level"] == 2
    assert determine_final_acceptance_level(True, True, False, True)["level"] == 2
    lvl3 = determine_final_acceptance_level(True, True, True, False)
    assert lvl3["level"] == 3 and lvl3["live_execution_enabled"] is False
    lvl4 = determine_final_acceptance_level(True, True, True, True)
    assert lvl4["level"] == 4 and lvl4["live_execution_enabled"] is False

    cid1 = compute_certificate_id("2ceb5e0", "2026-12-25T13:45:00+00:00")
    cid2 = compute_certificate_id("2ceb5e0", "2026-12-25T13:45:00+00:00")
    assert cid1 == cid2 and cid1.startswith("cert-p40-")

    cert_path = Path(r"E:\AI tool for tr\FINAL_SYSTEM_ACCEPTANCE.json")
    assert cert_path.exists()
    cert = json.loads(cert_path.read_text(encoding="utf-8"))
    assert cert["live_execution_enabled"] is False
    assert cert["final_classification"] == "NOT_READY_FOR_LIVE_EXECUTION"
    assert cert["independent_review_status"] == "INDEPENDENT_REVIEW_PENDING"
    assert cert["safety_lock"]["real_trading_authorized"] is False

    msg = format_moti_acceptance_summary(cert)
    assert msg.startswith("Hi Vishesh!")
    assert "disabled" in msg.lower()
    assert FINAL_ACCEPTANCE_VERSION.startswith("cf-final-acceptance-v40")
    assert SAFETY_LOCK["live_trading_enabled"] is False
