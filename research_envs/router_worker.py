"""Isolated multi-env research worker (JSON stdin -> single-line JSON stdout).

Invoked strictly by `backend/app/crypto_futures/research_env_router.py`.
Read-only against DuckDB; zero broker access; zero arbitrary code execution.
"""
from __future__ import annotations

import json
import sys
from typing import Any

DEFAULT_DUCKDB = r"E:\AI tool for tr\data\duckdb\research.duckdb"


def _fincept_health(_p: dict[str, Any]) -> dict[str, Any]:
    import catboost, numpy, pypfopt, ruptures
    return {
        "ok": True,
        "python": sys.version.split()[0],
        "versions": {
            "catboost": catboost.__version__,
            "pypfopt": pypfopt.__version__,
            "ruptures": ruptures.__version__,
            "numpy": numpy.__version__,
        },
    }


def _quant_health(_p: dict[str, Any]) -> dict[str, Any]:
    import duckdb, htmldate, numpy, pysr, trafilatura, vectorbt
    return {
        "ok": True,
        "python": sys.version.split()[0],
        "versions": {
            "vectorbt": vectorbt.__version__,
            "pysr": pysr.__version__,
            "duckdb": duckdb.__version__,
            "numpy": numpy.__version__,
            "trafilatura": trafilatura.__version__,
            "htmldate": htmldate.__version__,
        },
    }


def _qlib_health(_p: dict[str, Any]) -> dict[str, Any]:
    import duckdb, lightgbm, mlflow, qlib
    return {
        "ok": True,
        "python": sys.version.split()[0],
        "versions": {
            "qlib": qlib.__version__,
            "lightgbm": lightgbm.__version__,
            "mlflow": mlflow.__version__,
            "duckdb": duckdb.__version__,
        },
    }


def _exec_health(_p: dict[str, Any]) -> dict[str, Any]:
    import duckdb, nautilus_trader, pandas
    return {
        "ok": True,
        "python": sys.version.split()[0],
        "versions": {
            "nautilus_trader": nautilus_trader.__version__,
            "duckdb": duckdb.__version__,
            "pandas": pandas.__version__,
        },
    }


def _hft_health(_p: dict[str, Any]) -> dict[str, Any]:
    import duckdb, hftbacktest, numpy
    return {
        "ok": True,
        "python": sys.version.split()[0],
        "versions": {
            "hftbacktest": getattr(hftbacktest, "__version__", "installed"),
            "duckdb": duckdb.__version__,
            "numpy": numpy.__version__,
        },
    }


def _vectorbt_signal_backtest(p: dict[str, Any]) -> dict[str, Any]:
    import duckdb, pandas as pd, vectorbt as vbt

    sym = str(p.get("symbol", "BTCUSDT"))
    tf = str(p.get("timeframe", "H4"))
    fees = float(p.get("fees_per_side", 0.0010))
    slippage = float(p.get("slippage_per_side", 0.0005))
    fast_n = int(p.get("fast", 20))
    slow_n = int(p.get("slow", 50))
    db_path = str(p.get("duckdb_path", DEFAULT_DUCKDB))

    con = duckdb.connect(db_path, read_only=True)
    rows = con.execute(
        "SELECT open_time_ms, close FROM cf_candles WHERE symbol=? AND timeframe=? ORDER BY open_time_ms ASC",
        [sym, tf],
    ).fetchall()
    con.close()
    if len(rows) < slow_n + 20:
        return {"ok": False, "error": f"INSUFFICIENT_BARS:{len(rows)}"}

    idx = pd.to_datetime([r[0] for r in rows], unit="ms", utc=True)
    close = pd.Series([float(r[1]) for r in rows], index=idx, name=sym)
    fast = vbt.MA.run(close, fast_n)
    slow = vbt.MA.run(close, slow_n)
    freq = {"H1": "1h", "H4": "4h", "D1": "1D"}.get(tf, "4h")
    pf = vbt.Portfolio.from_signals(
        close,
        fast.ma_crossed_above(slow),
        fast.ma_crossed_below(slow),
        fees=fees,
        slippage=slippage,
        init_cash=1000.0,
        freq=freq,
    )
    trades = int(pf.trades.count())
    return {
        "ok": True,
        "symbol": sym,
        "timeframe": tf,
        "bars": len(close),
        "total_return_pct": round(float(pf.total_return() * 100.0), 3),
        "sharpe_ratio": round(float(pf.sharpe_ratio()), 4),
        "max_drawdown_pct": round(float(pf.max_drawdown() * 100.0), 3),
        "trades": trades,
        "win_rate_pct": round(float(pf.trades.win_rate() * 100.0), 2) if trades > 0 else 0.0,
        "engine": f"vectorbt=={vbt.__version__}",
    }


def _pysr_eval_formula(p: dict[str, Any]) -> dict[str, Any]:
    """Evaluate frozen PySR ETHUSDT H1 formula on fresh/specified causal DuckDB slice."""
    import duckdb, numpy as np, pandas as pd

    sym = str(p.get("symbol", "ETHUSDT"))
    tf = str(p.get("timeframe", "H1"))
    cost_rt = float(p.get("cost_rt", 0.0020))
    db_path = str(p.get("duckdb_path", DEFAULT_DUCKDB))

    con = duckdb.connect(db_path, read_only=True)
    rows = con.execute(
        "SELECT open_time_ms, close FROM cf_candles WHERE symbol=? AND timeframe=? ORDER BY open_time_ms ASC",
        [sym, tf],
    ).fetchall()
    con.close()
    df = pd.DataFrame(rows, columns=["open_time_ms", "close"])
    df["close"] = df["close"].astype(float)
    df["ret_24"] = df["close"].pct_change(24)
    df["fwd_ret_24_net"] = (df["close"].shift(-24) / df["close"] - 1.0) - cost_rt
    df = df.dropna().reset_index(drop=True)
    # Frozen candidate formula discovered in commit 196aca4
    r24 = df["ret_24"].to_numpy(dtype=np.float64)
    pred = -0.013194601 + (np.abs(r24) * ((-0.013194601 - r24) - r24))
    y = df["fwd_ret_24_net"].to_numpy(dtype=np.float64)
    # Non-overlapping 24-bar independent-window sample for honest evaluation
    non_ov_idx = np.arange(0, len(df), 24)
    pred_no = pred[non_ov_idx]
    y_no = y[non_ov_idx]
    sig = pred_no > 0
    return {
        "ok": True,
        "symbol": sym,
        "timeframe": tf,
        "formula": "-0.013194601 + (abs(ret_24) * ((-0.013194601 - ret_24) - ret_24))",
        "non_overlapping_windows": int(len(y_no)),
        "non_overlapping_corr": round(float(np.corrcoef(pred_no, y_no)[0, 1]), 5) if len(y_no) > 5 else 0.0,
        "non_overlapping_rmse": round(float(np.sqrt(np.mean((pred_no - y_no) ** 2))), 6),
        "baseline_zero_rmse": round(float(np.sqrt(np.mean(y_no ** 2))), 6),
        "non_overlapping_signals": int(sig.sum()),
        "non_overlapping_mean_net_pct": round(float(np.mean(y_no[sig]) * 100.0), 4) if sig.sum() > 0 else 0.0,
        "non_overlapping_win_rate_pct": round(float(np.mean(y_no[sig] > 0) * 100.0), 2) if sig.sum() > 0 else 0.0,
        "promotion_status": "RESEARCH_CANDIDATE_NOT_PROMOTED",
    }


HANDLERS = {
    "fincept_health": _fincept_health,
    "quant_health": _quant_health,
    "qlib_health": _qlib_health,
    "exec_health": _exec_health,
    "hft_health": _hft_health,
    "vectorbt_signal_backtest": _vectorbt_signal_backtest,
    "pysr_eval_formula": _pysr_eval_formula,
}


def main() -> int:
    try:
        req = json.loads(sys.stdin.read())
        op = str(req.get("op") or "")
        payload = req.get("payload") or {}
        fn = HANDLERS.get(op)
        out = fn(payload) if fn is not None else {"ok": False, "error": f"UNKNOWN_OP:{op}"}
    except Exception as exc:
        out = {"ok": False, "error": f"{type(exc).__name__}:{str(exc)[:240]}"}
    sys.stdout.write("\n" + json.dumps(out) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
