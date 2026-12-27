"""Phase 13 — Advanced Portfolio, Correlation, Covariance & Risk Intelligence Engine.

Strict quantitative & safety guarantees:
- Correlations computed on synchronized log RETURNS (never raw prices, no zero-filling!).
- Ledoit-Wolf shrinkage covariance validated for symmetry & positive semidefiniteness.
- Position sizing rounds DOWN conservatively to `qty_step` — never exceeds risk budget!
- Atomic risk reservation ledger prevents concurrent budget over-allocation.
- Safety locks preserved: `shadow_mode = True`, `live_trading_enabled = False`,
  `execution_allowed = False`, `auto_promotion_applied = False`.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import squareform
from sklearn.covariance import LedoitWolf

PORTFOLIO_VERSION = "cf-portfolio-v13.0.0"


def compute_aligned_log_returns(close_map: dict[str, pd.Series]) -> pd.DataFrame:
    """Align multi-symbol close series strictly by shared timestamps and compute log returns."""
    if not close_map:
        return pd.DataFrame()
    df = pd.DataFrame(close_map).sort_index()
    df = df.dropna(how="any")
    if len(df) < 3:
        return pd.DataFrame(columns=list(close_map.keys()))
    df = df.where(df > 0.0).dropna(how="any")
    rets = np.log(df / df.shift(1)).dropna(how="any")
    return rets


def compute_correlation_and_covariance(returns_df: pd.DataFrame) -> dict[str, Any]:
    """Compute Pearson, Spearman, downside corr (BTC<0), Ledoit-Wolf cov & PSD check."""
    cols = list(returns_df.columns)
    n_obs = len(returns_df)
    if n_obs < 20 or len(cols) < 2:
        return {"status": "INSUFFICIENT_DATA", "n_obs": n_obs}

    pearson = returns_df.corr(method="pearson").round(4)
    spearman = returns_df.corr(method="spearman").round(4)

    down_corr: dict[str, Any] = {}
    if "BTCUSDT" in returns_df.columns:
        down = returns_df[returns_df["BTCUSDT"] < 0.0]
        if len(down) >= 15:
            down_corr = down.corr(method="pearson").round(4).to_dict()

    lw = LedoitWolf().fit(returns_df.to_numpy(dtype=np.float64))
    cov = 0.5 * (lw.covariance_ + lw.covariance_.T)
    eigvals = np.linalg.eigvalsh(cov)
    min_eig = float(np.min(eigvals))
    is_psd = bool(min_eig >= -1e-10 and np.all(np.isfinite(cov)))

    # Correlation distance d(i,j) = sqrt((1 - rho(i,j)) / 2)
    p_mat = np.clip(pearson.to_numpy(dtype=np.float64), -1.0, 1.0)
    np.fill_diagonal(p_mat, 1.0)
    dist_mat = np.sqrt(np.maximum(0.0, (1.0 - p_mat) / 2.0))
    dist_mat = 0.5 * (dist_mat + dist_mat.T)
    np.fill_diagonal(dist_mat, 0.0)
    Z = linkage(squareform(dist_mat), method="average")
    labels = fcluster(Z, t=2, criterion="maxclust")
    clusters = {cols[i]: int(labels[i]) for i in range(len(cols))}

    return {
        "status": "OK",
        "n_obs": n_obs,
        "symbols": cols,
        "pearson": pearson.to_dict(),
        "spearman": spearman.to_dict(),
        "downside_corr_btc_neg": down_corr,
        "ledoit_wolf_shrinkage": round(float(lw.shrinkage_), 4),
        "covariance_is_psd": is_psd,
        "covariance_min_eigenvalue": float(min_eig),
        "clusters": clusters,
    }


def compute_btc_beta(asset_rets: np.ndarray, btc_rets: np.ndarray) -> dict[str, Any]:
    """Linear BTC beta, R^2, and residual volatility."""
    a = np.asarray(asset_rets, dtype=np.float64)
    b = np.asarray(btc_rets, dtype=np.float64)
    if len(a) < 20 or len(a) != len(b):
        return {"status": "INSUFFICIENT_DATA"}
    var_b = float(np.var(b, ddof=1))
    if var_b <= 1e-14:
        return {"status": "ZERO_BENCHMARK_VARIANCE"}
    cov_ab = float(np.cov(a, b, ddof=1)[0, 1])
    beta = cov_ab / var_b
    resid = a - (np.mean(a) + beta * (b - np.mean(b)))
    var_a = float(np.var(a, ddof=1))
    r2 = 1.0 - (float(np.var(resid, ddof=1)) / max(var_a, 1e-14))
    return {
        "status": "OK",
        "n_obs": int(len(a)),
        "beta": round(beta, 4),
        "r_squared": round(max(0.0, min(1.0, r2)), 4),
        "residual_vol": round(float(np.std(resid, ddof=1)), 6),
    }


def compute_portfolio_variance_and_risk(weights: np.ndarray, cov_matrix: np.ndarray) -> dict[str, Any]:
    """Exact w^T Sigma w, volatility, marginal/component risk, diversification ratio & HHI."""
    w = np.asarray(weights, dtype=np.float64)
    S = np.asarray(cov_matrix, dtype=np.float64)
    var = float(w.T @ S @ w)
    if var <= 0:
        return {"status": "ZERO_VARIANCE", "portfolio_vol": 0.0}
    vol = math.sqrt(var)
    mrc = (S @ w) / vol
    crc = w * mrc
    indiv_vols = np.sqrt(np.maximum(np.diag(S), 0.0))
    w_vol_sum = float(np.sum(np.abs(w) * indiv_vols))
    div_ratio = w_vol_sum / vol if vol > 0 else 1.0
    gross = float(np.sum(np.abs(w)))
    norm_abs = (np.abs(w) / gross) if gross > 0 else np.zeros_like(w)
    hhi = float(np.sum(norm_abs ** 2))
    return {
        "status": "OK",
        "portfolio_var": round(var, 8),
        "portfolio_vol": round(vol, 6),
        "diversification_ratio": round(div_ratio, 4),
        "hhi_concentration": round(hhi, 4),
        "component_risk_share": [round(float(x / vol), 4) for x in crc],
    }


def compute_var_and_expected_shortfall(returns: np.ndarray, *, alpha: float = 0.95) -> dict[str, Any]:
    """Historical VaR and Expected Shortfall (CVaR) expressed as positive loss fractions."""
    r = np.asarray(returns, dtype=np.float64)
    if len(r) < 30:
        return {"status": "INSUFFICIENT_DATA", "n": int(len(r))}
    q = float(np.percentile(r, (1.0 - alpha) * 100.0))
    tail = r[r <= q]
    es = float(np.mean(tail)) if len(tail) > 0 else q
    return {
        "status": "OK",
        "n": int(len(r)),
        "alpha": alpha,
        "var_loss_pct": round(abs(min(0.0, q)) * 100.0, 4),
        "expected_shortfall_pct": round(abs(min(0.0, es)) * 100.0, 4),
    }


def calculate_safe_position_size(
    *,
    equity: float,
    risk_pct: float,
    entry_price: float,
    stop_price: float,
    qty_step: float = 0.001,
    min_notional: float = 5.0,
    fee_bps_round_trip: float = 20.0,
) -> dict[str, Any]:
    """Conservative position sizing rounding DOWN to qty_step; never exceeds risk budget."""
    from fractions import Fraction

    invalid = {"valid": False, "reason": "INVALID_INPUT", "quantity": 0.0}
    values = (equity, risk_pct, entry_price, stop_price, qty_step, min_notional, fee_bps_round_trip)
    if not all(isinstance(x, (int, float)) and not isinstance(x, bool)
               and math.isfinite(x) and x > 0 for x in values) or risk_pct > 1:
        return invalid
    capital, pct, entry, stop, step, minimum, fees = map(lambda x: Fraction(str(x)), values)
    if entry == stop:
        return {"valid": False, "reason": "ZERO_STOP_DISTANCE", "quantity": 0.0}
    budget = capital * pct
    loss = abs(entry - stop) + entry * max(20, fees) / 10000
    units = (budget // (loss * step)) * step
    if units * entry < minimum:
        return {"valid": False, "reason": "BELOW_MIN_NOTIONAL", "quantity": 0.0}
    try:
        qty, notional, risk_budget, actual_risk = map(float, (units, units*entry, budget, units*loss))
    except OverflowError:
        return invalid
    if Fraction(str(qty)) != units or actual_risk > risk_budget:
        return invalid
    return {
        "valid": True,
        "quantity": qty,
        "notional": round(notional, 4),
        "risk_budget": risk_budget,
        "post_rounding_risk": actual_risk,
        "within_budget": bool(actual_risk <= risk_budget + 1e-9),
        "execution_allowed": False,
    }


class AtomicRiskReservationLedger:
    """Use one SQLite file per shared portfolio. In-memory by default."""

    def __init__(self, max_total_risk: float, db_path=":memory:") -> None:
        import sqlite3
        import threading
        from fractions import Fraction

        self._budget = self._amount(max_total_risk)
        if self._budget is None:
            raise ValueError("Invalid risk budget")
        self.max_total_risk = float(self._budget)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(db_path, check_same_thread=False, timeout=30)
        with self._db:
            self._db.execute("BEGIN IMMEDIATE")
            self._db.execute("CREATE TABLE IF NOT EXISTS risk_budget (id INTEGER PRIMARY KEY, amount TEXT)")
            self._db.execute("CREATE TABLE IF NOT EXISTS risk_holds (candidate TEXT PRIMARY KEY, amount TEXT)")
            self._db.execute("INSERT OR IGNORE INTO risk_budget VALUES (1, ?)", (str(self._budget),))
            if Fraction(self._db.execute("SELECT amount FROM risk_budget WHERE id=1").fetchone()[0]) != self._budget:
                raise ValueError("Shared portfolio budget mismatch")

    @staticmethod
    def _amount(value):
        from fractions import Fraction
        import math

        try:
            if math.isfinite(float(value)) and float(value) > 0:
                return Fraction(str(value))
        except (ValueError, TypeError, OverflowError):
            pass
        return None

    def _total(self):
        from fractions import Fraction
        return sum(Fraction(row[0]) for row in self._db.execute("SELECT amount FROM risk_holds"))

    @property
    def reserved_risk(self) -> float:
        with self._lock:
            return float(self._total())

    @property
    def available_risk(self) -> float:
        with self._lock:
            return float(self._budget - self._total())

    def reserve(self, candidate_id: str, risk_amount: float) -> dict[str, Any]:
        amt = self._amount(risk_amount)
        if amt is None:
            return {"accepted": False, "reason": "INVALID_RISK_AMOUNT"}
        if not isinstance(candidate_id, str) or not candidate_id.strip():
            return {"accepted": False, "reason": "INVALID_CANDIDATE"}
        with self._lock, self._db:
            self._db.execute("BEGIN IMMEDIATE")
            if self._db.execute("SELECT 1 FROM risk_holds WHERE candidate=?", (candidate_id,)).fetchone():
                return {"accepted": False, "reason": "DUPLICATE_RESERVATION"}
            total = self._total()
            if total + amt > self._budget:
                return {"accepted": False, "reason": "INSUFFICIENT_RISK_BUDGET", "available": float(self._budget-total)}
            self._db.execute("INSERT INTO risk_holds VALUES (?,?)", (candidate_id, str(amt)))
            return {"accepted": True, "reserved": float(total+amt), "available": float(self._budget-total-amt)}

    def release(self, candidate_id: str) -> bool:
        with self._lock, self._db:
            return self._db.execute("DELETE FROM risk_holds WHERE candidate=?", (candidate_id,)).rowcount == 1

    def close(self):
        with self._lock:
            self._db.close()


def run_portfolio_stress_scenarios(
    positions: list[dict[str, Any]],
    *,
    shocks_pct: tuple[float, ...] = (-5.0, -10.0, -20.0),
) -> list[dict[str, Any]]:
    """Hypothetical BTC-shock beta-scaled portfolio stress tests (NOT forecasts!)."""
    out: list[dict[str, Any]] = []
    for shock in shocks_pct:
        pnl = 0.0
        for p in positions:
            notional = float(p.get("notional", 0.0))
            sign = 1.0 if str(p.get("direction", "LONG")).upper() == "LONG" else -1.0
            beta = float(p.get("btc_beta", 1.0))
            pnl += sign * notional * beta * (shock / 100.0)
        out.append({
            "scenario": f"HYPOTHETICAL_BTC_{shock:+.0f}%",
            "estimated_pnl": round(pnl, 2),
            "is_forecast": False,
        })
    return out
