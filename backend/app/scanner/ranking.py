"""NumPy-Vectorized Market-Quality Ranking Engine (M02).

Ranks instruments by market data quality, freshness, spread, and activity.
NEVER assigns BUY/SELL signals and NEVER makes an UNTRADEABLE instrument eligible.
"""

import numpy as np

from app.scanner.models import (
    RankingWeights,
    ScannerFilterConfig,
    ScannerSnapshot,
    ScannerStatus,
    ScoreBreakdown,
)


class ScannerRankingEngine:
    """Computes transparent, deterministic market-quality rankings."""

    def __init__(
        self,
        weights: RankingWeights | None = None,
        filter_config: ScannerFilterConfig | None = None,
    ) -> None:
        self.weights = weights or RankingWeights()
        self.filter_config = filter_config or ScannerFilterConfig()

    def rank(self, snapshots: list[ScannerSnapshot]) -> list[ScannerSnapshot]:
        """Score and rank snapshots deterministically using NumPy."""
        if not snapshots:
            return []

        n = len(snapshots)
        stale_limit = max(self.filter_config.stale_threshold_sec, 0.5)

        freshness_arr = np.zeros(n, dtype=np.float64)
        spread_arr = np.zeros(n, dtype=np.float64)
        avail_arr = np.zeros(n, dtype=np.float64)
        vol_arr = np.zeros(n, dtype=np.float64)
        act_arr = np.zeros(n, dtype=np.float64)
        comp_arr = np.zeros(n, dtype=np.float64)
        prio_arr = np.zeros(n, dtype=np.float64)

        for i, snap in enumerate(snapshots):
            # Freshness score: 100 at 0s -> 0 at >= stale_limit (clamp negative broker-TZ offset)
            if snap.freshness_seconds is not None:
                eff_fresh = max(0.0, snap.freshness_seconds)
                freshness_arr[i] = max(0.0, 100.0 * (1.0 - eff_fresh / stale_limit))

            # Spread quality score relative to category max
            if snap.spread_points is not None and snap.spread_points >= 0:
                max_sp = (
                    self.filter_config.crypto_max_spread_points
                    if snap.category.value == "CRYPTO"
                    else self.filter_config.forex_max_spread_points
                )
                spread_arr[i] = max(0.0, 100.0 * (1.0 - snap.spread_points / max(max_sp, 1.0)))

            avail_arr[i] = 100.0 if (snap.is_tradable and snap.broker_trade_allowed) else 0.0
            vol_arr[i] = min(100.0, snap.volatility_pct * 200.0)
            act_arr[i] = min(100.0, float(snap.tick_updates_count) * 5.0)
            comp_arr[i] = 100.0 if (snap.bid is not None and snap.ask is not None) else 0.0
            prio_arr[i] = 100.0 if snap.pinned else 0.0

        w = self.weights
        w_sum = (
            w.freshness
            + w.spread_quality
            + w.availability
            + w.volatility
            + w.activity
            + w.completeness
            + w.priority
        )
        norm_div = w_sum if w_sum > 0 else 1.0

        totals = (
            freshness_arr * w.freshness
            + spread_arr * w.spread_quality
            + avail_arr * w.availability
            + vol_arr * w.volatility
            + act_arr * w.activity
            + comp_arr * w.completeness
            + prio_arr * w.priority
        ) / norm_div

        updated: list[ScannerSnapshot] = []
        for i, snap in enumerate(snapshots):
            total_score = round(float(totals[i]), 2)
            breakdown = ScoreBreakdown(
                freshness_score=round(float(freshness_arr[i]), 2),
                spread_score=round(float(spread_arr[i]), 2),
                availability_score=round(float(avail_arr[i]), 2),
                volatility_score=round(float(vol_arr[i]), 2),
                activity_score=round(float(act_arr[i]), 2),
                completeness_score=round(float(comp_arr[i]), 2),
                priority_score=round(float(prio_arr[i]), 2),
                weighted_total=total_score,
            )
            # Mandatory guard: untradeable instruments remain ineligible regardless of score
            is_tradable = snap.is_tradable and snap.scanner_status in {
                ScannerStatus.ACTIVE,
                ScannerStatus.WATCH,
            }
            updated.append(
                snap.model_copy(
                    update={
                        "is_tradable": is_tradable,
                        "score_breakdown": breakdown,
                        "ranking_score": total_score,
                    }
                )
            )

        # Deterministic sort: eligible tradable first, then pinned, then score desc, then symbol asc
        updated.sort(
            key=lambda s: (
                0 if s.is_tradable else 1,
                0 if s.pinned else 1,
                -s.ranking_score,
                s.broker_symbol,
            )
        )
        return [s.model_copy(update={"rank": idx + 1}) for idx, s in enumerate(updated)]
