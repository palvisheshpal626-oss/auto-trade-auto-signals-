"""M10 Economic Calendar Engine, Countdown & High-Impact Lockout Controller."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import httpx
from loguru import logger

from app.intelligence.news_macro.models import (
    EconomicEvent,
    EventImpactLevel,
    EventStatus,
    MacroLockoutFlag,
)
from app.market_data.symbol_discovery import SymbolDiscoveryService

HIGH_IMPACT_KEYWORDS = (
    "nfp",
    "non-farm",
    "nonfarm",
    "cpi",
    "core cpi",
    "fomc",
    "interest rate",
    "rate decision",
    "ecb",
    "boe",
    "boj",
    "rbi",
    "gdp",
    "unemployment",
    "ppi",
    "retail sales",
    "pmi",
)


def classify_event_impact(
    event_name: str, provided_impact: str | None = None
) -> tuple[EventImpactLevel, str]:
    """Classify economic event impact transparently."""
    if provided_impact:
        up = provided_impact.strip().upper()
        if up in {"HIGH", "3"}:
            return EventImpactLevel.HIGH, "Provider-classified HIGH impact"
        if up in {"MEDIUM", "2"}:
            return EventImpactLevel.MEDIUM, "Provider-classified MEDIUM impact"
        if up in {"LOW", "1"}:
            return EventImpactLevel.LOW, "Provider-classified LOW impact"

    low_name = event_name.lower()
    if any(k in low_name for k in HIGH_IMPACT_KEYWORDS):
        return EventImpactLevel.HIGH, "Matched high-impact macro keyword rule"
    return EventImpactLevel.MEDIUM, "Default rule-based classification"


class EconomicCalendarEngine:
    """Manages normalized economic events, countdowns, FRED series, and lockout flags."""

    def __init__(
        self,
        symbol_discovery: SymbolDiscoveryService,
        fred_api_key: str = "",
        pre_event_mins: int = 30,
        post_event_mins: int = 15,
    ) -> None:
        self.discovery = symbol_discovery
        self._fred_key = fred_api_key.strip()
        self.pre_event_mins = pre_event_mins
        self.post_event_mins = post_event_mins
        self.events: dict[str, EconomicEvent] = {}
        self.countries: list[dict[str, Any]] = []
        self.source_health: dict[str, Any] = {
            "fred_api": {
                "status": "HEALTHY" if self._fred_key else "API_KEY_MISSING",
                "note": "FRED provides macro time series; requires FRED_API_KEY in .env."
                if not self._fred_key
                else "Configured",
            },
            "biquote_calendar": {
                "status": "READY_KEYLESS",
                "last_updated_utc": None,
                "countries_count": 0,
                "events_synced": 0,
                "last_error": None,
                "note": "Keyless biquote.io economic calendar (https://biquote.io/api/calendar).",
            },
            "calendar_feed": {
                "status": "READY_KEYLESS",
                "last_updated_utc": None,
                "note": "Backed by keyless biquote.io Economic Calendar API + ingested events.",
            },
        }

    def ingest_events(self, raw_events: list[dict[str, Any]]) -> list[EconomicEvent]:
        """Normalize external economic events to UTC without fabricating missing values."""
        now = datetime.now(UTC)
        ingested: list[EconomicEvent] = []
        for raw in raw_events:
            name = str(raw.get("event_name", "") or "").strip()
            sched = raw.get("scheduled_at_utc")
            if not name or sched is None:
                continue
            if isinstance(sched, str):
                dt = datetime.fromisoformat(sched.replace("Z", "+00:00")).astimezone(UTC)
            elif isinstance(sched, datetime):
                dt = sched.astimezone(UTC) if sched.tzinfo else sched.replace(tzinfo=UTC)
            else:
                continue

            impact, reason = classify_event_impact(name, raw.get("impact_level"))
            status_raw = str(raw.get("status", "SCHEDULED")).upper()
            try:
                ev_status = EventStatus(status_raw)
            except ValueError:
                ev_status = EventStatus.SCHEDULED

            if ev_status == EventStatus.SCHEDULED and dt > now:
                ev_status = EventStatus.UPCOMING

            ev_id = str(raw.get("event_id") or f"EVT-{uuid4().hex[:8]}")

            def _opt_str(val: Any) -> str | None:
                if val is None or val == "":
                    return None
                return str(val)

            ev = EconomicEvent(
                event_id=ev_id,
                event_name=name,
                country=str(raw.get("country", "US")),
                currency=str(raw.get("currency", "USD")).upper(),
                category=str(raw.get("category", "MACRO")),
                scheduled_at_utc=dt,
                original_timezone=str(raw.get("original_timezone", "UTC")),
                impact_level=impact,
                impact_reason=reason,
                previous_value=_opt_str(raw.get("previous_value")),
                forecast_value=_opt_str(raw.get("forecast_value")),
                actual_value=_opt_str(raw.get("actual_value")),
                revised_previous_value=_opt_str(raw.get("revised_previous_value")),
                unit=_opt_str(raw.get("unit")),
                multiplier=_opt_str(raw.get("multiplier")),
                event_type=_opt_str(raw.get("event_type")),
                time_mode=str(raw.get("time_mode") or "exact"),
                source=str(raw.get("source", "EXTERNAL")),
                source_url=str(raw.get("source_url", "")),
                status=ev_status,
                countdown_seconds=max(0, int((dt - now).total_seconds())) if dt > now else 0,
                last_updated_utc=now,
            )
            self.events[ev.event_id] = ev
            ingested.append(ev)

        if ingested:
            self.source_health["calendar_feed"]["status"] = "HEALTHY"
            self.source_health["calendar_feed"]["last_updated_utc"] = now.isoformat()
        return ingested

    async def fetch_fred_series(self, series_id: str = "CPIAUCSL") -> dict[str, Any]:
        """Fetch macro series observations from FRED API if FRED_API_KEY is configured."""
        if not self._fred_key:
            return {"status": "API_KEY_MISSING", "series_id": series_id, "observations": []}
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.get(
                    "https://api.stlouisfed.org/fred/series/observations",
                    params={
                        "series_id": series_id,
                        "api_key": self._fred_key,
                        "file_type": "json",
                        "limit": 5,
                        "sort_order": "desc",
                    },
                )
                resp.raise_for_status()
                return {
                    "status": "OK",
                    "series_id": series_id,
                    "observations": resp.json().get("observations", []),
                }
        except Exception as exc:
            logger.warning("FRED fetch failed for {}: {}", series_id, type(exc).__name__)
            return {"status": "ERROR", "series_id": series_id, "error": type(exc).__name__}

    async def fetch_fred_endpoint(
        self, endpoint: str, extra_params: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Query FRED API endpoints (series, series/search, releases, release/dates)."""
        if not self._fred_key:
            return {"status": "API_KEY_MISSING", "endpoint": endpoint}
        params: dict[str, Any] = {"api_key": self._fred_key, "file_type": "json"}
        if extra_params:
            params.update(extra_params)
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(
                    f"https://api.stlouisfed.org/fred/{endpoint.lstrip('/')}",
                    params=params,
                )
                resp.raise_for_status()
                return {"status": "OK", "endpoint": endpoint, "data": resp.json()}
        except Exception as exc:
            logger.warning("FRED {} failed: {}", endpoint, type(exc).__name__)
            return {"status": "ERROR", "endpoint": endpoint, "error": type(exc).__name__}

    async def sync_from_biquote(
        self,
        *,
        from_iso: str | None = None,
        to_iso: str | None = None,
        countries: str | None = None,
        importance: str | None = None,
    ) -> list[EconomicEvent]:
        """Fetch real economic calendar events & countries from keyless biquote.io API."""
        from app.data_intelligence.connectors import USER_AGENT, BiquoteMarketDataConnector

        conn = BiquoteMarketDataConnector()
        now = datetime.now(UTC)
        try:
            async with httpx.AsyncClient(
                timeout=12.0, headers={"User-Agent": USER_AGENT}, follow_redirects=True
            ) as client:
                c_list = await conn.fetch_calendar_countries(client)
                if c_list:
                    self.countries = c_list
                raw_range = await conn.fetch_calendar_events(
                    client,
                    from_iso=from_iso,
                    to_iso=to_iso,
                    countries=countries,
                    importance=importance,
                )
                raw_upcoming = await conn.fetch_calendar_upcoming(client)

            by_id: dict[str, dict[str, Any]] = {}
            for row in raw_range + raw_upcoming:
                if not isinstance(row, dict):
                    continue
                rid = str(row.get("id") or row.get("eventId") or "")
                t_val = row.get("time")
                name = str(row.get("name") or "").strip()
                if not rid or not t_val or not name:
                    continue
                by_id[rid] = {
                    "event_id": rid,
                    "event_name": name,
                    "country": str(row.get("countryCode") or ""),
                    "currency": str(row.get("currency") or "").upper(),
                    "category": str(row.get("type") or "indicator").upper(),
                    "scheduled_at_utc": t_val,
                    "original_timezone": "UTC",
                    "impact_level": row.get("importance"),
                    "previous_value": row.get("previous"),
                    "forecast_value": row.get("forecast"),
                    "actual_value": row.get("actual"),
                    "revised_previous_value": row.get("revisedPrevious"),
                    "unit": row.get("unit"),
                    "multiplier": row.get("multiplier"),
                    "event_type": row.get("type"),
                    "time_mode": row.get("timeMode") or "exact",
                    "status": "RELEASED" if row.get("actual") is not None else "UPCOMING",
                    "source": "biquote_calendar",
                    "source_url": "https://biquote.io/api/calendar",
                }

            ingested = self.ingest_events(list(by_id.values()))
            self.source_health["biquote_calendar"].update(
                {
                    "status": "HEALTHY" if (ingested or c_list) else "DEGRADED",
                    "last_updated_utc": now.isoformat(),
                    "countries_count": len(self.countries),
                    "events_synced": len(ingested),
                    "last_error": None,
                }
            )
            return ingested
        except Exception as exc:
            self.source_health["biquote_calendar"].update(
                {
                    "status": "ERROR",
                    "last_error": f"{type(exc).__name__}: {exc}",
                }
            )
            logger.warning("biquote economic calendar sync failed: {}", exc)
            return []

    def list_events(
        self,
        currency: str | None = None,
        impact: EventImpactLevel | None = None,
        start_utc: datetime | None = None,
        end_utc: datetime | None = None,
        now_utc: datetime | None = None,
    ) -> list[EconomicEvent]:
        now = now_utc or datetime.now(UTC)
        out: list[EconomicEvent] = []
        for ev in self.events.values():
            if currency and ev.currency != currency.upper():
                continue
            if impact and ev.impact_level != impact:
                continue
            if start_utc and ev.scheduled_at_utc < start_utc:
                continue
            if end_utc and ev.scheduled_at_utc > end_utc:
                continue
            cd = (
                max(0, int((ev.scheduled_at_utc - now).total_seconds()))
                if ev.scheduled_at_utc > now
                else 0
            )
            out.append(ev.model_copy(update={"countdown_seconds": cd}))
        out.sort(key=lambda e: e.scheduled_at_utc)
        return out

    def compute_lockout_flags(
        self,
        symbol: str | None = None,
        now_utc: datetime | None = None,
    ) -> list[MacroLockoutFlag]:
        """Generate pre/post-event restriction flags for high-impact events (future M18)."""
        now = now_utc or datetime.now(UTC)
        all_syms = self.discovery.filter_symbols()
        flags: list[MacroLockoutFlag] = []

        for ev in self.events.values():
            if ev.impact_level != EventImpactLevel.HIGH:
                continue
            if ev.status == EventStatus.CANCELLED:
                continue

            r_start = ev.scheduled_at_utc - timedelta(minutes=self.pre_event_mins)
            r_end = ev.scheduled_at_utc + timedelta(minutes=self.post_event_mins)
            is_approx = str(ev.time_mode or "exact").lower() != "exact"
            # PDF rule: timeMode != "exact" means placeholder clock time — do not fire phantom exact lockout
            is_active = (not is_approx) and (r_start <= now <= r_end)

            affected = [
                s.broker_symbol
                for s in all_syms
                if ev.currency in {s.currency_base.upper(), s.currency_profit.upper()}
                or ev.currency in s.internal_symbol.upper()
            ]
            if symbol and symbol not in affected and ev.currency not in symbol.upper():
                continue

            flags.append(
                MacroLockoutFlag(
                    lockout_id=f"LOCK-{ev.event_id}",
                    event_id=ev.event_id,
                    event_name=ev.event_name,
                    currency=ev.currency,
                    impact_level=ev.impact_level,
                    affected_symbols=affected,
                    restriction_start_utc=r_start,
                    restriction_end_utc=r_end,
                    active=is_active,
                    approximate_time=is_approx,
                    reason=(
                        f"High-impact {ev.currency} event (approximate time — date only): {ev.event_name}"
                        if is_approx
                        else f"High-impact {ev.currency} event: {ev.event_name}"
                    ),
                    created_at_utc=now,
                    expires_at_utc=r_end,
                )
            )
        return flags
