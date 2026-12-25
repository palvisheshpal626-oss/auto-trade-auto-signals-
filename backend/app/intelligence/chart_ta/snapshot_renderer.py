"""Headless Annotated Chart PNG Snapshot Renderer (M03 / M04).

Uses matplotlib (Agg) + mplfinance to render PNG charts off the UI thread,
persists locally under data/snapshots/, and optionally uploads to Supabase Storage.
"""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import matplotlib

matplotlib.use("Agg")  # Non-interactive headless backend

import mplfinance as mpf
import pandas as pd
from loguru import logger

from app.intelligence.chart_ta.models import SupportResistanceZone
from app.market_data.models import NormalizedCandle
from app.persistence.supabase_store import SupabaseStore


class ChartSnapshotRenderer:
    """Renders annotated OHLC PNGs and stores local + optional Supabase metadata."""

    def __init__(self, output_dir: Path, supabase: SupabaseStore | None = None) -> None:
        self.output_dir = output_dir
        self.supabase = supabase

    def render_png(
        self,
        symbol: str,
        timeframe: str,
        candles: list[NormalizedCandle],
        chart_type: str = "CANDLESTICK",
        support_zones: list[SupportResistanceZone] | None = None,
        resistance_zones: list[SupportResistanceZone] | None = None,
        detected_patterns: list[str] | None = None,
        selected_indicators: list[str] | None = None,
    ) -> dict[str, Any]:
        """Render an annotated PNG screenshot and return verified metadata."""
        if not candles:
            raise ValueError("Cannot render chart snapshot with empty candles.")

        self.output_dir.mkdir(parents=True, exist_ok=True)
        analysis_id = uuid4().hex[:12]
        ts_str = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
        safe_sym = symbol.replace("/", "_").replace("\\", "_")
        filename = f"{safe_sym}_{timeframe}_{ts_str}_{analysis_id}.png"
        local_path = self.output_dir / filename

        df = pd.DataFrame(
            [
                {
                    "Date": c.timestamp_utc,
                    "Open": c.open,
                    "High": c.high,
                    "Low": c.low,
                    "Close": c.close,
                    "Volume": c.tick_volume,
                }
                for c in candles[-120:]
            ]
        )
        df.set_index("Date", inplace=True)

        hlines_prices: list[float] = []
        hlines_colors: list[str] = []
        for s in (support_zones or [])[:3]:
            hlines_prices.append(s.price_level)
            hlines_colors.append("#10b981")
        for r in (resistance_zones or [])[:3]:
            hlines_prices.append(r.price_level)
            hlines_colors.append("#f43f5e")

        mpf_style = mpf.make_mpf_style(
            base_mpf_style="nightclouds",
            facecolor="#070b12",
            figcolor="#070b12",
            gridcolor="#1e293b",
        )

        plot_kwargs: dict[str, Any] = {
            "type": "candle" if chart_type != "LINE" else "line",
            "style": mpf_style,
            "title": f"{symbol} ({timeframe}) - {chart_type}",
            "volume": True,
            "savefig": {"fname": str(local_path), "dpi": 130, "bbox_inches": "tight"},
        }
        if hlines_prices:
            plot_kwargs["hlines"] = {
                "hlines": hlines_prices,
                "colors": hlines_colors,
                "linewidths": 0.9,
            }

        mpf.plot(df, **plot_kwargs)

        supabase_uploaded = False
        supabase_path: str | None = None
        if self.supabase is not None and self.supabase.storage_client is not None:
            try:
                bucket = "chart-snapshots"
                remote_key = f"{safe_sym}/{filename}"
                with open(local_path, "rb") as f:
                    self.supabase.storage_client.from_(bucket).upload(
                        remote_key, f, {"content-type": "image/png"}
                    )
                supabase_uploaded = True
                supabase_path = f"{bucket}/{remote_key}"
            except Exception as exc:
                logger.warning("Supabase snapshot upload skipped/failed: {}", exc)

        return {
            "analysis_id": analysis_id,
            "symbol": symbol,
            "timeframe": timeframe,
            "chart_type": chart_type,
            "generated_at_utc": datetime.now(UTC).isoformat(),
            "selected_indicators": selected_indicators or [],
            "detected_patterns": detected_patterns or [],
            "local_path": str(local_path),
            "file_size_bytes": local_path.stat().st_size,
            "supabase_uploaded": supabase_uploaded,
            "supabase_path": supabase_path,
        }
