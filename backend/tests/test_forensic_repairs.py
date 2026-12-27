from concurrent.futures import ThreadPoolExecutor

import pytest

from app.crypto_futures.portfolio_intelligence import AtomicRiskReservationLedger as Ledger
from app.crypto_futures.multi_exchange_stage_b_analyzer import _compute_trade_geometry as geometry


@pytest.mark.parametrize("n", [10, 50, 100])
def test_shared_budget(tmp_path, n):
    path = tmp_path / "holds.db"
    ledgers = [Ledger(0.5, path) for _ in range(4)]
    with ThreadPoolExecutor(max_workers=n) as pool:
        assert sum(pool.map(lambda i: ledgers[i % 4].reserve(str(i), .1)["accepted"], range(n))) == 5
    for ledger in ledgers:
        ledger.close()
    recovered = Ledger(.5, path)
    assert recovered.reserved_risk == .5
    recovered.close()


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -float("inf"), 0, -1, None])
def test_invalid(bad):
    with pytest.raises(ValueError):
        Ledger(bad)
    ledger = Ledger(1)
    assert not ledger.reserve("x", bad)["accepted"]
    assert ledger.reserved_risk == 0
    ledger.close()
    for field in ("entry", "atr14", "tick_size", "cost_bps"):
        args = dict(entry=1, atr14=.01, tick_size=.001, cost_bps=20)
        args[field] = bad
        assert geometry("BUY", **args) == (None,) * 4


@pytest.mark.parametrize("e,a,t", [(1e-5, 1e-7, 1e-9), (100000, 1100, .5)])
def test_grid(e, a, t):
    for side, sign in [("BUY", 1), ("SELL", -1)]:
        sl, tp, far, rr = geometry(side, e, a, tick_size=t)
        assert sign*sl < sign*e < sign*tp < sign*far and rr >= 1.8
        assert geometry(side, e, a, tick_size=t, inverse=True) == (None,) * 4


def test_settlements(monkeypatch):
    import numpy as np
    from app.crypto_futures import stage_b_strategy_validator as sim

    assert sim._summarize([dict(gross_bps=-80, outcome="SL")])["max_drawdown_pct"] == -1
    monkeypatch.setattr(sim, "_trigger", lambda *args: True)
    px = np.full(100, 100.)
    f = dict(atr=np.ones(100), time=np.arange(100)*3600000, tick=.01)

    def run(n):
        return sim._simulate_slice("TEST_LONG", 50, n, px, px, px, px, f)[0]

    assert run(98)["outcome"] == "CENSORED"
    assert run(99)["settlement_ms"] == 99*3600000
    px[52] = 90
    assert run(99)["gross_bps"] == -1000


def test_required_gates():
    from app.core.readiness_certification_engine import _strict_levels
    assert not any(_strict_levels([]))
    gates = [dict(gate_id=f"L{level}-{i:02d}", status="PASS", level=level)
             for level, n in enumerate((4, 6, 4, 2, 1, 3)) for i in range(1, n+1)]
    for gate in gates:
        assert all(_strict_levels(gates))
        assert not any(_strict_levels([g for g in gates if g != gate])[gate["level"]:])
        gate["status"] = "FAIL"
        assert not any(_strict_levels(gates)[gate["level"]:])
        gate["status"] = "PASS"


def test_no_target_stretch():
    assert geometry("BUY", .00001, .00000005, tick_size=1e-9) == (None,) * 4


@pytest.mark.parametrize("capital", [10,25,50,100,250,500,1000,5000,10000])
def test_cost_floor(capital):
    from app.crypto_futures.portfolio_intelligence import calculate_safe_position_size
    plan = calculate_safe_position_size(equity=capital, risk_pct=.01, entry_price=100,
                                        stop_price=99, fee_bps_round_trip=15)
    assert plan["valid"]
    assert plan["quantity"] * 1.2 <= capital*.01 + 1e-12
