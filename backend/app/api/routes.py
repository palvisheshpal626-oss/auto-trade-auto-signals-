"""Foundation API Routes: Health, System Status, Settings, and Module Registry."""

import platform
import sys
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends

from app.core.container import ServiceContainer, get_services

router = APIRouter()

MODULE_REGISTRY: list[dict[str, str]] = [
    {"id": "M01", "name": "Market Data Engine", "layer": "Ingestion", "status": "phase2_active"},
    {"id": "M02", "name": "Multi-Market Scanner", "layer": "Ingestion", "status": "phase3_active"},
    {
        "id": "M03-M04",
        "name": "Chart Intelligence & TA",
        "layer": "Analytical",
        "status": "phase4_active",
    },
    {
        "id": "M05-M06",
        "name": "Price Action & SMC",
        "layer": "Analytical",
        "status": "phase5_active",
    },
    {
        "id": "M07-M08",
        "name": "Buyer/Seller & Order Flow",
        "layer": "Analytical",
        "status": "phase6_active",
    },
    {
        "id": "M09-M10",
        "name": "News & Macro Calendar",
        "layer": "Analytical",
        "status": "phase7_active",
    },
    {
        "id": "M11",
        "name": "AI/ML & 15 Specialist Agents",
        "layer": "Intelligence",
        "status": "phase8_active",
    },
    {
        "id": "M12-M14",
        "name": "Strategy Library & Voting",
        "layer": "Strategy",
        "status": "phase9_active",
    },
    {
        "id": "M15-M17",
        "name": "Backtest, Optimizer & Paper",
        "layer": "Research",
        "status": "phase12_m15_m16_m17_active",
    },
    {
        "id": "M18",
        "name": "Independent Risk Engine",
        "layer": "Risk",
        "status": "phase13_m18_active",
    },
    {
        "id": "M19",
        "name": "MT5 Execution Engine",
        "layer": "Execution",
        "status": "phase14_m19_active",
    },
    {
        "id": "M20-M21",
        "name": "Portfolio Analytics & Self-Learning",
        "layer": "Analytics",
        "status": "phase15_m20_m21_active",
    },
    {
        "id": "M22",
        "name": "FastAPI & Next.js Local UI",
        "layer": "Observability",
        "status": "phase15_m22_active",
    },
    {
        "id": "M23",
        "name": "Structured Logging & Audit",
        "layer": "Observability",
        "status": "phase15_m23_active",
    },
    {
        "id": "M24",
        "name": "Hybrid Storage & Supabase Sync",
        "layer": "Persistence",
        "status": "phase15_m24_active",
    },
]


ServicesDep = Annotated[ServiceContainer, Depends(get_services)]


@router.get("/health", tags=["Health"])
async def health_check(
    services: ServicesDep,
) -> dict[str, Any]:
    """Return genuine backend, environment, storage, Supabase, and MT5 health."""
    sqlite_status = services.sqlite.health_check()
    duckdb_status = services.duckdb.health_check()
    redis_status = await services.redis.health_check()
    supabase_status = services.supabase.health_check()
    mt5_status = services.mt5.health_check()

    core_healthy = (
        sqlite_status.get("status") == "connected" and duckdb_status.get("status") == "connected"
    )
    overall_status = "healthy" if core_healthy else "degraded"

    return {
        "status": overall_status,
        "app_name": services.settings.APP_NAME,
        "version": services.settings.APP_VERSION,
        "environment": services.settings.ENVIRONMENT,
        "trading_mode": services.settings.TRADING_MODE,
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "runtime": {
            "python_version": sys.version.split()[0],
            "platform": platform.platform(),
            "architecture": platform.architecture()[0],
            "host": services.settings.BACKEND_HOST,
            "port": services.settings.BACKEND_PORT,
        },
        "services": {
            "sqlite": sqlite_status,
            "duckdb": duckdb_status,
            "redis": redis_status,
            "supabase": supabase_status,
            "mt5": mt5_status,
        },
    }


@router.get("/api/v1/system/status", tags=["System"])
async def system_status(
    services: ServicesDep,
) -> dict[str, Any]:
    """Detailed system status for the Next.js Overview and System Status screens."""
    health = await health_check(services)
    health["modules"] = MODULE_REGISTRY
    health["phase"] = {
        "current": "Phase 15: Complete M01-M24 Integration (Portfolio, Learning, UI, Audit, Sync)",
        "live_trading_enabled": False,
        "paper_trading_enabled": True,
    }
    return health


@router.get("/api/v1/system/settings", tags=["System"])
async def system_settings(
    services: ServicesDep,
) -> dict[str, Any]:
    """Return secret-safe runtime configuration summary."""
    return {
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "settings": services.settings.safe_summary(),
    }


@router.get("/api/v1/system/modules", tags=["System"])
async def list_modules() -> dict[str, Any]:
    """Return the 24-module blueprint registry and Phase 1 readiness status."""
    return {"modules": MODULE_REGISTRY}
