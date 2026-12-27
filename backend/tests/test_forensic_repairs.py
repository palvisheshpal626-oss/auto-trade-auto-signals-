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


@pytest.mark.parametrize("e,a,t", [(1e-5, 5e-8, 1e-9), (100000, 600, .5)])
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
