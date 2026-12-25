"""Phase 14 deterministic tests — quant research lab, factors, FDR & sandbox."""
from __future__ import annotations

import numpy as np
import pandas as pd

from app.crypto_futures.quant_lab_engine import (
    ALPHA_FACTOR_REGISTRY,
    benjamini_hochberg_fdr,
    check_stationarity_adf,
    compute_causal_factor_frame,
    compute_cointegration_pair,
    compute_factor_decay_curve,
    compute_information_coefficient,
    validate_strategy_expression,
)


def _synth_df(n: int = 200, seed: int = 17) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    c = 100.0 * np.cumprod(1.0 + rng.normal(0.0, 0.01, size=n))
    o = np.roll(c, 1)
    o[0] = c[0]
    h = np.maximum(o, c) * 1.003
    l = np.minimum(o, c) * 0.997
    v = rng.uniform(500.0, 2000.0, size=n)
    return pd.DataFrame({"open": o, "high": h, "low": l, "close": c, "volume": v})


def test_phase14_registry_and_prefix_invariant_factors():
    assert len(ALPHA_FACTOR_REGISTRY) == 10
    assert all(r["causality"] == "CAUSAL_CLOSED_BAR_ONLY" for r in ALPHA_FACTOR_REGISTRY)
    df = _synth_df()
    cut = 140
    f1 = compute_causal_factor_frame(df.iloc[:cut])
    df_mut = df.copy()
    df_mut.iloc[cut:, df_mut.columns.get_loc("close")] *= 10.0
    f2 = compute_causal_factor_frame(df_mut.iloc[:cut])
    pd.testing.assert_frame_equal(f1, f2)


def test_phase14_ic_decay_and_fdr():
    df = _synth_df(300)
    ff = compute_causal_factor_frame(df)
    decay = compute_factor_decay_curve(ff["mom_1"], df["close"])
    assert set(decay.keys()) == {"h1", "h3", "h5", "h10", "h20"}
    ic = compute_information_coefficient(ff["mom_1"], np.log(df["close"]).shift(-1) - np.log(df["close"]))
    assert ic["status"] == "OK" and -1.0 <= ic["rank_ic"] <= 1.0

    fdr = benjamini_hochberg_fdr({"f_good": 0.001, "f_mid": 0.04, "f_bad": 0.50}, q=0.05)
    assert "f_good" in fdr["rejected_null"] and "f_bad" not in fdr["rejected_null"]


def test_phase14_stationarity_and_cointegration():
    rng = np.random.default_rng(9)
    noise = rng.normal(0.0, 1.0, size=250)
    adf = check_stationarity_adf(noise)
    assert adf["status"] == "OK" and adf["stationary_5pct"] is True

    rw = np.cumsum(rng.normal(0.0, 1.0, size=250))
    co = compute_cointegration_pair(rw, rw + rng.normal(0.0, 0.2, size=250))
    assert co["status"] == "OK" and co["cointegrated_5pct"] is True
    assert co["execution_allowed"] is False


def test_phase14_sandbox_expression_validator():
    assert validate_strategy_expression("mom_5 > 0.01 & rvol_20 > 1.2")["valid"] is True
    assert validate_strategy_expression("import os; os.system('rm')")["valid"] is False
    assert validate_strategy_expression("broker.place_order(1)")["valid"] is False
    assert validate_strategy_expression("open('secret.env')")["valid"] is False
