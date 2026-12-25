"""Watchlist Management for M02 Multi-Market Scanner (SQLite persisted)."""

import json
from datetime import UTC, datetime
from uuid import uuid4

from app.market_data.models import InstrumentCategory
from app.persistence.sqlite_store import SQLiteStore
from app.scanner.models import Watchlist, WatchlistCreate, WatchlistUpdate


class WatchlistManager:
    """Manages default (All, Forex, Crypto) and custom persistent watchlists."""

    def __init__(self, sqlite: SQLiteStore) -> None:
        self.sqlite = sqlite
        self._watchlists: dict[str, Watchlist] = {}

    def initialize(self) -> None:
        """Load persisted watchlists and ensure default watchlists exist."""
        rows = self.sqlite.list_watchlists()
        self._watchlists.clear()
        for r in rows:
            cat_raw = r.get("category_filter")
            wl = Watchlist(
                id=r["id"],
                name=r["name"],
                category_filter=InstrumentCategory(cat_raw) if cat_raw else None,
                symbols=json.loads(r["symbols_json"]),
                pinned_symbols=json.loads(r["pinned_symbols_json"]),
                is_default=bool(r["is_default"]),
                created_at_utc=r["created_at_utc"],
                updated_at_utc=r["updated_at_utc"],
            )
            self._watchlists[wl.id] = wl

        now = datetime.now(UTC).isoformat()
        defaults = [
            Watchlist(
                id="all-instruments",
                name="All Broker Instruments",
                category_filter=None,
                is_default=True,
                created_at_utc=now,
                updated_at_utc=now,
            ),
            Watchlist(
                id="default-forex",
                name="Forex Market",
                category_filter=InstrumentCategory.FOREX,
                is_default=True,
                created_at_utc=now,
                updated_at_utc=now,
            ),
            Watchlist(
                id="default-crypto",
                name="Crypto Market",
                category_filter=InstrumentCategory.CRYPTO,
                is_default=True,
                created_at_utc=now,
                updated_at_utc=now,
            ),
        ]
        for d in defaults:
            if d.id not in self._watchlists:
                self._persist(d)
                self._watchlists[d.id] = d

    def _persist(self, wl: Watchlist) -> None:
        self.sqlite.upsert_watchlist(
            {
                "id": wl.id,
                "name": wl.name,
                "category_filter": wl.category_filter.value if wl.category_filter else None,
                "symbols": wl.symbols,
                "pinned_symbols": wl.pinned_symbols,
                "is_default": wl.is_default,
                "created_at_utc": wl.created_at_utc,
                "updated_at_utc": wl.updated_at_utc,
            }
        )

    def list_all(self) -> list[Watchlist]:
        return list(self._watchlists.values())

    def get(self, watchlist_id: str) -> Watchlist | None:
        return self._watchlists.get(watchlist_id)

    def create(self, payload: WatchlistCreate) -> Watchlist:
        now = datetime.now(UTC).isoformat()
        wl = Watchlist(
            id=f"wl-{uuid4().hex[:8]}",
            name=payload.name.strip(),
            symbols=list(dict.fromkeys(payload.symbols)),
            pinned_symbols=list(dict.fromkeys(payload.pinned_symbols)),
            is_default=False,
            created_at_utc=now,
            updated_at_utc=now,
        )
        self._persist(wl)
        self._watchlists[wl.id] = wl
        return wl

    def update(self, watchlist_id: str, payload: WatchlistUpdate) -> Watchlist | None:
        existing = self._watchlists.get(watchlist_id)
        if existing is None:
            return None
        updated = existing.model_copy(
            update={
                "name": payload.name.strip() if payload.name is not None else existing.name,
                "symbols": (
                    list(dict.fromkeys(payload.symbols))
                    if payload.symbols is not None
                    else existing.symbols
                ),
                "pinned_symbols": (
                    list(dict.fromkeys(payload.pinned_symbols))
                    if payload.pinned_symbols is not None
                    else existing.pinned_symbols
                ),
                "updated_at_utc": datetime.now(UTC).isoformat(),
            }
        )
        self._persist(updated)
        self._watchlists[watchlist_id] = updated
        return updated

    def delete(self, watchlist_id: str) -> bool:
        existing = self._watchlists.get(watchlist_id)
        if existing is None or existing.is_default:
            return False
        deleted = self.sqlite.delete_watchlist(watchlist_id)
        if deleted:
            self._watchlists.pop(watchlist_id, None)
        return deleted

    def all_pinned_symbols(self) -> set[str]:
        pinned: set[str] = set()
        for wl in self._watchlists.values():
            pinned.update(wl.pinned_symbols)
        return pinned
