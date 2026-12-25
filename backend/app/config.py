"""Application configuration using Pydantic Settings.

Loads environment variables from the repository root `.env` file.
Secrets (MT5_PASSWORD, SUPABASE_SERVICE_ROLE_KEY) are stored using SecretStr
and masked whenever serialized for status or settings endpoints.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# Resolve repository root: backend/app/config.py -> backend/app -> backend -> repo root
REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_ENV_FILE = REPO_ROOT / ".env"


class Settings(BaseSettings):
    """Runtime settings for the AI Autonomous Trading System backend."""

    model_config = SettingsConfigDict(
        env_file=str(DEFAULT_ENV_FILE),
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # --- Application ---
    APP_NAME: str = "AI Autonomous Trading System"
    APP_VERSION: str = "0.1.0"
    ENVIRONMENT: Literal["development", "test", "production"] = "development"
    TRADING_MODE: Literal["PAPER", "LIVE"] = "PAPER"
    LOG_LEVEL: str = "INFO"
    LOG_DIR: Path = Field(default=REPO_ROOT / "logs")

    # --- Backend Server (Strictly Localhost) ---
    BACKEND_HOST: str = "127.0.0.1"
    BACKEND_PORT: int = 8000
    CORS_ORIGINS: list[str] = Field(
        default_factory=lambda: ["http://127.0.0.1:3000", "http://localhost:3000"]
    )

    # --- MetaTrader 5 ---
    MT5_TERMINAL_PATH: str = r"C:\Program Files\MetaTrader 5\terminal64.exe"
    MT5_LOGIN: str = ""
    MT5_PASSWORD: SecretStr = SecretStr("")
    MT5_SERVER: str = ""
    MT5_TIMEOUT_MS: int = 10000

    # --- Local Storage ---
    REDIS_URL: str = "redis://127.0.0.1:6379/0"
    REDIS_ENABLED: bool = True
    SQLITE_PATH: Path = Field(default=REPO_ROOT / "data" / "sqlite" / "trading_system.db")
    DUCKDB_PATH: Path = Field(default=REPO_ROOT / "data" / "duckdb" / "research.duckdb")
    PARQUET_DIR: Path = Field(default=REPO_ROOT / "data" / "parquet")

    # --- Supabase Cloud Persistence (Backend-Only) ---
    SUPABASE_URL: str = ""
    SUPABASE_SERVICE_ROLE_KEY: SecretStr = SecretStr("")

    # --- News & Macro APIs (M09 / M10 - Backend-Only) ---
    FINNHUB_API_KEY: SecretStr = SecretStr("")
    NEWSAPI_KEY: SecretStr = SecretStr("")
    FRED_API_KEY: SecretStr = SecretStr("")

    # --- Binance Exchange Execution (Strictly Separate Spot & Futures, Disabled by Default) ---
    BINANCE_SPOT_API_KEY: SecretStr = SecretStr("")
    BINANCE_SPOT_API_SECRET: SecretStr = SecretStr("")
    BINANCE_SPOT_ENVIRONMENT: Literal["DISABLED", "TESTNET", "LIVE"] = "DISABLED"
    BINANCE_FUTURES_API_KEY: SecretStr = SecretStr("")
    BINANCE_FUTURES_API_SECRET: SecretStr = SecretStr("")
    BINANCE_FUTURES_ENVIRONMENT: Literal["DISABLED", "DEMO", "TESTNET", "LIVE"] = "DISABLED"

    def resolve_path(self, path: Path) -> Path:
        """Resolve relative paths against the repository root."""
        if path.is_absolute():
            return path
        return (REPO_ROOT / path).resolve()

    @property
    def sqlite_file(self) -> Path:
        return self.resolve_path(self.SQLITE_PATH)

    @property
    def duckdb_file(self) -> Path:
        return self.resolve_path(self.DUCKDB_PATH)

    @property
    def parquet_dir_path(self) -> Path:
        return self.resolve_path(self.PARQUET_DIR)

    @property
    def log_dir_path(self) -> Path:
        return self.resolve_path(self.LOG_DIR)

    def safe_summary(self) -> dict[str, object]:
        """Return a secret-safe configuration summary for UI/status endpoints."""
        return {
            "app_name": self.APP_NAME,
            "app_version": self.APP_VERSION,
            "environment": self.ENVIRONMENT,
            "trading_mode": self.TRADING_MODE,
            "backend_host": self.BACKEND_HOST,
            "backend_port": self.BACKEND_PORT,
            "log_level": self.LOG_LEVEL,
            "mt5": {
                "terminal_path": self.MT5_TERMINAL_PATH,
                "login_configured": bool(self.MT5_LOGIN.strip()),
                "password_configured": bool(self.MT5_PASSWORD.get_secret_value().strip()),
                "server": self.MT5_SERVER or None,
            },
            "storage": {
                "redis_enabled": self.REDIS_ENABLED,
                "redis_url": self.REDIS_URL,
                "sqlite_path": str(self.sqlite_file),
                "duckdb_path": str(self.duckdb_file),
                "parquet_dir": str(self.parquet_dir_path),
            },
            "supabase": {
                "url_configured": bool(self.SUPABASE_URL.strip()),
                "service_role_key_configured": bool(
                    self.SUPABASE_SERVICE_ROLE_KEY.get_secret_value().strip()
                ),
            },
            "news_macro": {
                "finnhub_configured": bool(self.FINNHUB_API_KEY.get_secret_value().strip()),
                "newsapi_configured": bool(self.NEWSAPI_KEY.get_secret_value().strip()),
                "fred_configured": bool(self.FRED_API_KEY.get_secret_value().strip()),
            },
            "exchange_execution": {
                "binance_spot_configured": bool(
                    self.BINANCE_SPOT_API_KEY.get_secret_value().strip()
                    and self.BINANCE_SPOT_API_SECRET.get_secret_value().strip()
                ),
                "binance_spot_environment": self.BINANCE_SPOT_ENVIRONMENT,
                "binance_futures_configured": bool(
                    self.BINANCE_FUTURES_API_KEY.get_secret_value().strip()
                    and self.BINANCE_FUTURES_API_SECRET.get_secret_value().strip()
                ),
                "binance_futures_environment": self.BINANCE_FUTURES_ENVIRONMENT,
            },
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
