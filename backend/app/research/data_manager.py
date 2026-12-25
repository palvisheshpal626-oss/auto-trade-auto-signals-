"""M15 Historical Market Data Manager with DuckDB/Parquet & MT5 integration."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import polars as pl
from loguru import logger

from app.market_data.engine import MarketDataEngine
from app.persistence.duckdb_store import DuckDBStore
from app.research.models import DatasetInfo, DatasetQualityReport

TIMEFRAME_SECONDS: dict[str, int] = {
    "M1": 60,
    "M2": 120,
    "M3": 180,
    "M4": 240,
    "M5": 300,
    "M6": 360,
    "M10": 600,
    "M12": 720,
    "M15": 900,
    "M20": 1200,
    "M30": 1800,
    "H1": 3600,
    "H2": 7200,
    "H3": 10800,
    "H4": 14400,
    "H6": 21600,
    "H8": 28800,
    "H12": 43200,
    "D1": 86400,
    "W1": 604800,
    "MN1": 2592000,
}


class HistoricalDataManager:
    """Retrieves, validates, and stores historical OHLCV datasets in DuckDB/Parquet."""

    def __init__(
        self,
        market_data: MarketDataEngine,
        duckdb_store: DuckDBStore,
    ) -> None:
        self.market_data = market_data
        self.duckdb = duckdb_store
        self.hist_dir = self.duckdb.parquet_dir / "historical"
        self.hist_dir.mkdir(parents=True, exist_ok=True)
        self._datasets: dict[str, DatasetInfo] = {}

    def _parquet_path(self, symbol: str, timeframe: str) -> Path:
        safe_sym = "".join(c if c.isalnum() or c in ("_", "-") else "_" for c in symbol)
        return self.hist_dir / f"{safe_sym}_{timeframe}.parquet"

    def _dataset_id(self, symbol: str, timeframe: str, start: str, end: str, count: int) -> str:
        raw = f"{symbol}|{timeframe}|{start}|{end}|{count}"
        return f"ds_{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:12]}"

    async def load_historical_candles(
        self,
        symbol: str,
        timeframe: str = "H1",
        bar_count: int = 500,
        start_utc: str | None = None,
        end_utc: str | None = None,
        provided_candles: list[dict[str, Any]] | None = None,
        force_refresh: bool = False,
    ) -> tuple[list[dict[str, Any]], DatasetInfo]:
        """Load historical candles from provided data, MT5, or DuckDB/Parquet cache."""
        tf_norm = timeframe.upper()
        parquet_path = self._parquet_path(symbol, tf_norm)
        source = "DUCKDB_PARQUET"
        candles: list[dict[str, Any]] = []

        if provided_candles is not None:
            candles = [dict(c) for c in provided_candles]
            source = (
                str(candles[0].get("data_source", "PROVIDED_HISTORICAL"))
                if candles
                else "PROVIDED_HISTORICAL"
            )
        else:
            # 1. Try MT5 if connected and refresh requested or cache absent
            if (force_refresh or not parquet_path.exists()) and self.market_data.mt5.is_connected():
                try:
                    res = self.market_data.ohlc.get_candles_by_count(
                        broker_symbol=symbol,
                        timeframe=tf_norm,
                        count=bar_count,
                    )
                    mt5_candles = res.get("valid_candles") or []
                    if mt5_candles:
                        candles = [
                            c.model_dump() if hasattr(c, "model_dump") else dict(c)
                            for c in mt5_candles
                        ]
                        source = "MT5_HISTORICAL"
                        self.save_parquet(symbol, tf_norm, candles)
                except Exception as exc:
                    logger.warning(
                        "MT5 historical fetch failed for {} {}: {}", symbol, tf_norm, exc
                    )

            # 2. Fallback to existing DuckDB / Parquet research store
            if not candles and parquet_path.exists():
                candles = self.read_parquet(
                    symbol, tf_norm, start_utc=start_utc, end_utc=end_utc, limit=bar_count
                )
                source = "DUCKDB_PARQUET"

        # Sort chronologically without fabricating missing bars
        candles = self._normalize_and_sort(candles, symbol, tf_norm)
        if start_utc:
            candles = [c for c in candles if str(c.get("timestamp_utc", "")) >= start_utc]
        if end_utc:
            candles = [c for c in candles if str(c.get("timestamp_utc", "")) <= end_utc]
        if len(candles) > bar_count:
            candles = candles[-bar_count:]

        quality = self.validate_candles(candles, tf_norm, data_source=source)
        start_str = str(candles[0].get("timestamp_utc", "")) if candles else ""
        end_str = str(candles[-1].get("timestamp_utc", "")) if candles else ""
        ds_id = self._dataset_id(symbol, tf_norm, start_str, end_str, len(candles))
        info = DatasetInfo(
            dataset_id=ds_id,
            symbol=symbol,
            timeframe=tf_norm,
            start_utc=start_str,
            end_utc=end_str,
            bar_count=len(candles),
            parquet_path=str(parquet_path) if parquet_path.exists() else None,
            source=source,
            quality=quality,
        )
        self._datasets[ds_id] = info
        return candles, info

    def save_parquet(self, symbol: str, timeframe: str, candles: list[dict[str, Any]]) -> Path:
        """Persist normalized historical candles to Parquet for DuckDB research queries."""
        path = self._parquet_path(symbol, timeframe.upper())
        if not candles:
            return path
        norm = self._normalize_and_sort(candles, symbol, timeframe.upper())
        df = pl.DataFrame(norm)
        if path.exists():
            try:
                existing = pl.read_parquet(path)
                df = (
                    pl.concat([existing, df], how="diagonal_relaxed")
                    .unique(subset=["timestamp_utc"], keep="last")
                    .sort("timestamp_utc")
                )
            except Exception as exc:
                logger.warning("Failed merging existing parquet {}: {}", path, exc)
        df.write_parquet(path)
        return path

    def read_parquet(
        self,
        symbol: str,
        timeframe: str,
        start_utc: str | None = None,
        end_utc: str | None = None,
        limit: int = 5000,
    ) -> list[dict[str, Any]]:
        """Query Parquet historical candles via DuckDB."""
        path = self._parquet_path(symbol, timeframe.upper())
        if not path.exists():
            return []
        clauses: list[str] = []
        params: list[Any] = [str(path)]
        if start_utc:
            clauses.append("timestamp_utc >= ?")
            params.append(start_utc)
        if end_utc:
            clauses.append("timestamp_utc <= ?")
            params.append(end_utc)
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        query = f"SELECT * FROM read_parquet(?) {where_sql} ORDER BY timestamp_utc DESC LIMIT ?;"
        params.append(limit)
        with duckdb.connect(str(self.duckdb.db_path)) as conn:
            rel = conn.execute(query, params)
            cols = [desc[0] for desc in rel.description]
            rows = rel.fetchall()
        records = [dict(zip(cols, row, strict=False)) for row in reversed(rows)]
        return records

    def list_datasets(self) -> list[DatasetInfo]:
        """List registered datasets and discovered Parquet files on disk."""
        discovered: dict[str, DatasetInfo] = dict(self._datasets)
        for p in sorted(self.hist_dir.glob("*.parquet")):
            stem = p.stem
            parts = stem.rsplit("_", 1)
            if len(parts) != 2:
                continue
            sym, tf = parts
            if any(d.parquet_path == str(p) for d in discovered.values()):
                continue
            try:
                with duckdb.connect(str(self.duckdb.db_path)) as conn:
                    row = conn.execute(
                        "SELECT COUNT(*), MIN(timestamp_utc), MAX(timestamp_utc) "
                        "FROM read_parquet(?);",
                        [str(p)],
                    ).fetchone()
                cnt = int(row[0]) if row else 0
                s_utc = str(row[1] or "") if row else ""
                e_utc = str(row[2] or "") if row else ""
                ds_id = self._dataset_id(sym, tf, s_utc, e_utc, cnt)
                discovered[ds_id] = DatasetInfo(
                    dataset_id=ds_id,
                    symbol=sym,
                    timeframe=tf,
                    start_utc=s_utc,
                    end_utc=e_utc,
                    bar_count=cnt,
                    parquet_path=str(p),
                    source="DUCKDB_PARQUET",
                    quality=DatasetQualityReport(
                        total_bars=cnt,
                        is_valid=cnt >= 50,
                        data_source="DUCKDB_PARQUET",
                    ),
                )
            except Exception as exc:
                logger.warning("Failed inspecting parquet {}: {}", p, exc)
        return list(discovered.values())

    def get_symbol_spec(self, symbol: str) -> dict[str, Any]:
        """Retrieve broker symbol specs from M01 if available, else return estimates."""
        try:
            spec = self.market_data.symbols.get_symbol(symbol)
        except Exception:
            spec = None

        if spec is not None:
            point = float(getattr(spec, "point", 0.00001) or 0.00001)
            digits = int(getattr(spec, "digits", 5) or 5)
            pip_size = point * 10.0 if digits in (3, 5) else point
            contract_size = float(
                getattr(spec, "trade_contract_size", None)
                or getattr(spec, "contract_size", 0.0)
                or 100_000.0
            )
            tick_size = float(
                getattr(spec, "trade_tick_size", None)
                or getattr(spec, "tick_size", 0.0)
                or point
            )
            tick_value = float(
                getattr(spec, "trade_tick_value_loss", None)
                or getattr(spec, "trade_tick_value", None)
                or getattr(spec, "tick_value", 0.0)
                or 0.0
            )
            # If cached InstrumentMetadata had tick_value <= 0, query live MT5 symbol_info
            if tick_value <= 0.0:
                mt5 = getattr(self.market_data, "mt5", None)
                if mt5 is not None and hasattr(mt5, "symbol_info"):
                    try:
                        live_si = mt5.symbol_info(symbol)
                        if live_si is not None:
                            tick_value = float(
                                getattr(live_si, "trade_tick_value_loss", 0.0)
                                or getattr(live_si, "trade_tick_value", 0.0)
                                or 0.0
                            )
                            live_ts = float(getattr(live_si, "trade_tick_size", 0.0) or 0.0)
                            live_cs = float(getattr(live_si, "trade_contract_size", 0.0) or 0.0)
                            if live_ts > 0.0:
                                tick_size = live_ts
                            if live_cs > 0.0:
                                contract_size = live_cs
                    except Exception:
                        pass
            return {
                "symbol": symbol,
                "contract_size": contract_size,
                "point_size": point,
                "tick_size": tick_size,
                "pip_size": pip_size,
                "tick_value": tick_value if tick_value > 0.0 else 0.0,
                "spread_points": float(getattr(spec, "spread", 12.0) or 12.0),
                "volume_min": float(getattr(spec, "volume_min", 0.01) or 0.01),
                "volume_max": float(getattr(spec, "volume_max", 100.0) or 100.0),
                "volume_step": float(getattr(spec, "volume_step", 0.01) or 0.01),
                "currency_base": str(getattr(spec, "currency_base", "") or ""),
                "currency_profit": str(getattr(spec, "currency_profit", "") or ""),
                "cost_source": "BROKER_SPEC" if tick_value > 0.0 else "BROKER_SPEC_MISSING_TICK_VALUE",
            }

        is_jpy = "JPY" in symbol.upper()
        is_crypto = any(c in symbol.upper() for c in ("BTC", "ETH", "SOL", "XRP", "CRYPTO"))
        if is_crypto:
            return {
                "symbol": symbol,
                "contract_size": 1.0,
                "point_size": 0.01,
                "pip_size": 1.0,
                "tick_value": 0.01,
                "spread_points": 50.0,
                "cost_source": "ESTIMATED",
            }
        if is_jpy:
            return {
                "symbol": symbol,
                "contract_size": 100_000.0,
                "point_size": 0.001,
                "pip_size": 0.01,
                "tick_value": 1.0,
                "spread_points": 14.0,
                "cost_source": "ESTIMATED",
            }
        return {
            "symbol": symbol,
            "contract_size": 100_000.0,
            "point_size": 0.00001,
            "pip_size": 0.0001,
            "tick_value": 1.0,
            "spread_points": 12.0,
            "cost_source": "ESTIMATED",
        }

    def validate_candles(
        self,
        candles: list[dict[str, Any]],
        timeframe: str,
        data_source: str = "UNKNOWN",
        min_bars: int = 50,
    ) -> DatasetQualityReport:
        """Run strict integrity checks without fabricating missing data."""
        issues: list[str] = []
        total = len(candles)
        if total == 0:
            return DatasetQualityReport(
                total_bars=0,
                is_valid=False,
                issues=["No historical candles available."],
                data_source=data_source,
            )

        seen_ts: set[str] = set()
        duplicate_bars = 0
        invalid_ohlc = 0
        zero_neg = 0
        impossible_spread = 0
        time_gaps = 0
        has_broker_spread = False
        expected_step = TIMEFRAME_SECONDS.get(timeframe.upper(), 3600)

        prev_dt: datetime | None = None
        for bar in candles:
            ts = str(bar.get("timestamp_utc") or bar.get("timestamp") or "")
            if ts in seen_ts:
                duplicate_bars += 1
            seen_ts.add(ts)

            try:
                o = float(bar["open"])
                h = float(bar["high"])
                low = float(bar["low"])
                c = float(bar["close"])
            except (KeyError, TypeError, ValueError):
                invalid_ohlc += 1
                continue

            if o <= 0 or h <= 0 or low <= 0 or c <= 0:
                zero_neg += 1
            if h < max(o, c) or low > min(o, c) or h < low:
                invalid_ohlc += 1

            spread = bar.get("spread")
            if spread is not None:
                has_broker_spread = True
                if float(spread) < 0:
                    impossible_spread += 1

            if ts:
                try:
                    dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
                    if prev_dt is not None:
                        delta = (dt - prev_dt).total_seconds()
                        # Ignore normal weekend closures (>48h), flag unexpected intraday gaps
                        if expected_step < 86400 and expected_step * 2 < delta < 48 * 3600:
                            time_gaps += 1
                    prev_dt = dt
                except ValueError:
                    issues.append(f"Unparseable timestamp: {ts}")

        if total < min_bars:
            issues.append(f"Insufficient history: {total} bars < minimum {min_bars} required.")
        if duplicate_bars > 0:
            issues.append(f"Detected {duplicate_bars} duplicate candle timestamps.")
        if invalid_ohlc > 0:
            issues.append(f"Detected {invalid_ohlc} bars with invalid OHLC relationships.")
        if zero_neg > 0:
            issues.append(f"Detected {zero_neg} bars with zero or negative prices.")
        if impossible_spread > 0:
            issues.append(f"Detected {impossible_spread} bars with negative/impossible spreads.")
        if time_gaps > 0:
            issues.append(f"Detected {time_gaps} intraday time gaps (not fabricated).")

        is_valid = (
            total >= min_bars and invalid_ohlc == 0 and zero_neg == 0 and impossible_spread == 0
        )

        return DatasetQualityReport(
            total_bars=total,
            missing_bars=time_gaps,
            duplicate_bars=duplicate_bars,
            invalid_ohlc_bars=invalid_ohlc,
            zero_or_negative_bars=zero_neg,
            impossible_spread_bars=impossible_spread,
            time_gaps_count=time_gaps,
            is_valid=is_valid,
            issues=issues,
            data_source=data_source,
            spread_data_source="BROKER_SPREAD" if has_broker_spread else "ESTIMATED",
        )

    @staticmethod
    def _normalize_and_sort(
        candles: list[dict[str, Any]],
        symbol: str,
        timeframe: str,
    ) -> list[dict[str, Any]]:
        cleaned: list[dict[str, Any]] = []
        for c in candles:
            ts = c.get("timestamp_utc") or c.get("timestamp")
            if isinstance(ts, datetime):
                ts_str = ts.astimezone(UTC).isoformat()
            else:
                ts_str = str(ts or "")
            cleaned.append(
                {
                    "symbol": str(c.get("symbol", symbol)),
                    "timeframe": str(c.get("timeframe", timeframe)),
                    "timestamp_utc": ts_str,
                    "open": float(c["open"]),
                    "high": float(c["high"]),
                    "low": float(c["low"]),
                    "close": float(c["close"]),
                    "tick_volume": float(c.get("tick_volume", c.get("volume", 0.0)) or 0.0),
                    "real_volume": float(c.get("real_volume", 0.0) or 0.0),
                    "spread": float(c["spread"]) if c.get("spread") is not None else None,
                    "data_source": str(c.get("data_source", "HISTORICAL")),
                }
            )
        cleaned.sort(key=lambda x: x["timestamp_utc"])
        return cleaned
