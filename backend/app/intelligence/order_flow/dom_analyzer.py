"""Broker DOM Imbalance, Liquidity Wall, Sweep & Spoofing Heuristic Analyzer (M08)."""

from collections import deque
from datetime import UTC, datetime
from uuid import uuid4

import numpy as np

from app.intelligence.order_flow.models import (
    DataProvenance,
    DOMImbalance,
    DOMSweep,
    LiquidityWall,
    SpoofingHeuristicEvent,
)
from app.market_data.dom_adapter import DOMAdapter
from app.market_data.models import DOMAvailability, NormalizedDOM


class DOMOrderFlowAnalyzer:
    """Analyses real broker DOM snapshots without fabricating depth."""

    def __init__(self, dom_adapter: DOMAdapter, history_maxlen: int = 30) -> None:
        self.dom_adapter = dom_adapter
        self._history: dict[str, deque[NormalizedDOM]] = {}
        self._history_maxlen = history_maxlen

    def analyze(
        self,
        symbol: str,
        snapshot: NormalizedDOM | None = None,
        wall_multiplier: float = 3.0,
    ) -> dict[str, object]:
        """Compute DOM imbalance, liquidity walls, sweeps, and spoofing heuristics."""
        now = datetime.now(UTC)
        snap = snapshot if snapshot is not None else self.dom_adapter.get_snapshot(symbol)

        if snap.availability != DOMAvailability.BROKER_DOM or (not snap.bids and not snap.asks):
            return {
                "dom_snapshot": snap,
                "imbalance": DOMImbalance(
                    imbalance_id=f"DOMIMB-{uuid4().hex[:8]}",
                    symbol=symbol,
                    event_timestamp_utc=now,
                    calculation_timestamp_utc=now,
                    available=False,
                    data_provenance=DataProvenance.UNAVAILABLE,
                    validity_status="UNAVAILABLE",
                    note=(
                        f"DOM unavailable for this symbol ({symbol}). {snap.limitation_note or ''}"
                    ).strip(),
                ),
                "liquidity_walls": [],
                "dom_sweeps": [],
                "spoofing_heuristics": [],
            }

        hist = self._history.setdefault(symbol, deque(maxlen=self._history_maxlen))
        prev_snap = hist[-1] if hist else None
        hist.append(snap)

        tot_bid = sum(b.volume for b in snap.bids)
        tot_ask = sum(a.volume for a in snap.asks)
        tot = tot_bid + tot_ask
        ratio = round(tot_bid / tot_ask, 4) if tot_ask > 0 else None
        imb_pct = round(((tot_bid - tot_ask) / tot) * 100.0, 2) if tot > 0 else 0.0
        spread = (
            round(snap.asks[0].price - snap.bids[0].price, 6) if snap.bids and snap.asks else None
        )

        imbalance = DOMImbalance(
            imbalance_id=f"DOMIMB-{uuid4().hex[:8]}",
            symbol=symbol,
            event_timestamp_utc=snap.local_receipt_utc,
            calculation_timestamp_utc=now,
            available=True,
            total_bid_depth=round(tot_bid, 4),
            total_ask_depth=round(tot_ask, 4),
            bid_ask_ratio=ratio,
            imbalance_pct=imb_pct,
            spread=spread,
            data_provenance=DataProvenance.BROKER_DOM,
            validity_status="VALID",
            note="Reflects connected MT5 broker DOM only, not global interbank depth.",
        )

        # Liquidity Walls
        all_vols = [x.volume for x in snap.bids + snap.asks if x.volume > 0]
        med_vol = float(np.median(all_vols)) if all_vols else 0.0
        walls: list[LiquidityWall] = []
        if med_vol > 0:
            for b in snap.bids:
                if b.volume >= med_vol * wall_multiplier:
                    walls.append(
                        LiquidityWall(
                            wall_id=f"WALL-B-{uuid4().hex[:6]}",
                            symbol=symbol,
                            side="POTENTIAL_BID_WALL",
                            price_level=b.price,
                            size=b.volume,
                            relative_size_ratio=round(b.volume / med_vol, 2),
                            persistence_status="PERSISTENT" if prev_snap else "TEMPORARY",
                            event_timestamp_utc=snap.local_receipt_utc,
                            calculation_timestamp_utc=now,
                        )
                    )
            for a in snap.asks:
                if a.volume >= med_vol * wall_multiplier:
                    walls.append(
                        LiquidityWall(
                            wall_id=f"WALL-A-{uuid4().hex[:6]}",
                            symbol=symbol,
                            side="POTENTIAL_ASK_WALL",
                            price_level=a.price,
                            size=a.volume,
                            relative_size_ratio=round(a.volume / med_vol, 2),
                            persistence_status="PERSISTENT" if prev_snap else "TEMPORARY",
                            event_timestamp_utc=snap.local_receipt_utc,
                            calculation_timestamp_utc=now,
                        )
                    )

        # DOM Sweeps & Spoofing Heuristics via snapshot diff
        sweeps: list[DOMSweep] = []
        spoofs: list[SpoofingHeuristicEvent] = []
        if prev_snap is not None:
            dt_sec = max(
                (snap.local_receipt_utc - prev_snap.local_receipt_utc).total_seconds(), 0.001
            )
            cur_bids = {b.price: b.volume for b in snap.bids}
            for pb in prev_snap.bids:
                cur_v = cur_bids.get(pb.price, 0.0)
                if pb.volume > med_vol * wall_multiplier and cur_v < pb.volume * 0.2:
                    removed = round(pb.volume - cur_v, 4)
                    sweeps.append(
                        DOMSweep(
                            sweep_id=f"DOMSW-{uuid4().hex[:6]}",
                            symbol=symbol,
                            side="BID_DEPTH_REMOVED",
                            price_level=pb.price,
                            removed_size=removed,
                            sweep_status="LIQUIDITY_WITHDRAWAL",
                            event_timestamp_utc=snap.local_receipt_utc,
                            calculation_timestamp_utc=now,
                        )
                    )
                    if dt_sec <= 5.0:
                        spoofs.append(
                            SpoofingHeuristicEvent(
                                event_id=f"SPF-{uuid4().hex[:6]}",
                                symbol=symbol,
                                price_level=pb.price,
                                observed_size_change=-removed,
                                interval_seconds=round(dt_sec, 3),
                                heuristic_score=min(
                                    100.0, round(removed / max(med_vol, 1.0) * 15.0, 2)
                                ),
                                evidence=f"Bid depth {pb.volume} -> {cur_v} in {dt_sec:.2f}s",
                                event_timestamp_utc=snap.local_receipt_utc,
                                calculation_timestamp_utc=now,
                            )
                        )

        return {
            "dom_snapshot": snap,
            "imbalance": imbalance,
            "liquidity_walls": walls,
            "dom_sweeps": sweeps,
            "spoofing_heuristics": spoofs,
        }
