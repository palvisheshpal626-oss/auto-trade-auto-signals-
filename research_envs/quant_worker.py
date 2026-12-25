"""Isolated Python 3.11 Quant Worker (JSON stdin -> JSON stdout).

Executed strictly as a local subprocess from `py311_quant_bridge.py` using
`E:\\AI tool for tr\\research_envs\\fincept\\Scripts\\python.exe`.
Zero network access, zero side effects, zero arbitrary code execution.
"""
from __future__ import annotations

import json
import sys
from typing import Any


def _handle_health(_payload: dict[str, Any]) -> dict[str, Any]:
    import catboost
    import numpy as np
    import pandas as pd
    import pypfopt
    import ruptures as rpt

    return {
        "ok": True,
        "python": sys.version.split()[0],
        "versions": {
            "catboost": catboost.__version__,
            "pyportfolioopt": pypfopt.__version__,
            "ruptures": rpt.__version__,
            "numpy": np.__version__,
            "pandas": pd.__version__,
        },
    }


def _handle_portfolio_hrp(payload: dict[str, Any]) -> dict[str, Any]:
    import numpy as np
    import pandas as pd
    from pypfopt import EfficientFrontier, HRPOpt, risk_models

    returns_map = payload.get("returns") or {}
    if len(returns_map) < 2:
        return {"ok": False, "error": "NEED_AT_LEAST_2_ASSETS"}
    df = pd.DataFrame(returns_map).replace([np.inf, -np.inf], np.nan).dropna()
    if len(df) < 30:
        return {"ok": False, "error": f"INSUFFICIENT_OBSERVATIONS:{len(df)}"}

    hrp = HRPOpt(df)
    hrp_w = {str(k): round(float(v), 6) for k, v in hrp.optimize().items()}

    cov = risk_models.CovarianceShrinkage(df, returns_data=True, frequency=int(payload.get("frequency", 8760))).ledoit_wolf()
    ef = EfficientFrontier(None, cov)
    minvol_w = {str(k): round(float(v), 6) for k, v in ef.min_volatility().items()}

    # Marginal & percentage risk contribution under HRP weights
    w_vec = np.array([hrp_w[c] for c in df.columns], dtype=np.float64)
    cov_m = cov.values
    port_var = float(w_vec @ cov_m @ w_vec)
    port_vol = float(np.sqrt(max(port_var, 1e-18)))
    mrc = (cov_m @ w_vec) / max(port_vol, 1e-12)
    rc_pct = {str(c): round(float((w_vec[i] * mrc[i]) / max(port_vol, 1e-12)), 4) for i, c in enumerate(df.columns)}

    return {
        "ok": True,
        "observations": int(len(df)),
        "assets": [str(c) for c in df.columns],
        "hrp_weights": hrp_w,
        "minvol_weights": minvol_w,
        "hrp_risk_contribution_pct": rc_pct,
        "annualized_vol_est": round(port_vol, 4),
        "note": "Trailing-data weights only; adapt for futures leverage/funding/margin before sizing.",
    }


def _handle_ruptures_changepoint(payload: dict[str, Any]) -> dict[str, Any]:
    import numpy as np
    import ruptures as rpt

    series = payload.get("returns") or []
    arr = np.asarray(series, dtype=np.float64)
    arr = arr[np.isfinite(arr)]
    min_size = max(8, int(payload.get("min_size", 24)))
    pen = float(payload.get("penalty", 5.0))
    if arr.size < min_size * 3:
        return {"ok": False, "error": f"INSUFFICIENT_BARS:{arr.size}"}

    # Causal contract: caller supplies ONLY bars up to decision timestamp.
    algo = rpt.Pelt(model="rbf", min_size=min_size).fit(arr)
    bkps = [int(b) for b in algo.predict(pen=pen)]
    internal_bkps = [b for b in bkps if b < arr.size]
    last_bkp = internal_bkps[-1] if internal_bkps else None
    bars_since = int(arr.size - last_bkp) if last_bkp is not None else int(arr.size)
    return {
        "ok": True,
        "window_bars": int(arr.size),
        "changepoints": internal_bkps,
        "last_changepoint_idx": last_bkp,
        "bars_since_last_changepoint": bars_since,
        "recent_transition_detected": bool(bars_since <= min_size),
        "causal_only": True,
    }


HANDLERS = {
    "health": _handle_health,
    "portfolio_hrp": _handle_portfolio_hrp,
    "ruptures_changepoint": _handle_ruptures_changepoint,
}


def main() -> int:
    try:
        req = json.loads(sys.stdin.read())
        op = str(req.get("op") or "")
        payload = req.get("payload") or {}
        fn = HANDLERS.get(op)
        if fn is None:
            out = {"ok": False, "error": f"UNKNOWN_OP:{op}"}
        else:
            out = fn(payload)
    except Exception as exc:
        out = {"ok": False, "error": f"{type(exc).__name__}:{str(exc)[:240]}"}
    sys.stdout.write(json.dumps(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
