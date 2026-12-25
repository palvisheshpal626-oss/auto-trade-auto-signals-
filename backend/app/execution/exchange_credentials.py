"""Encrypted local credential vault separating Binance Spot & Futures secrets.

Priority: Environment variables (Settings) -> Windows DPAPI vault (or Fernet fallback).
Never logs, returns, or transmits raw API secrets to frontend or third-party hosts.
"""

from __future__ import annotations

import base64
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from loguru import logger

from app.execution.binance_signing import mask_api_key
from app.execution.exchange_models import ExchangeEnvironment, ExchangeVenue

try:
    import win32crypt  # type: ignore[import-untyped]

    _HAS_DPAPI = True
except Exception:
    _HAS_DPAPI = False

try:
    from cryptography.fernet import Fernet

    _HAS_FERNET = True
except Exception:
    _HAS_FERNET = False


@dataclass(frozen=True)
class LoadedCredentials:
    venue: ExchangeVenue
    api_key: str
    api_secret: str
    environment: ExchangeEnvironment
    source: str  # ENV | DPAPI_VAULT | FERNET_VAULT | NONE

    @property
    def configured(self) -> bool:
        return bool(self.api_key and self.api_secret and self.environment != ExchangeEnvironment.DISABLED)

    @property
    def masked_key(self) -> str:
        return mask_api_key(self.api_key)


class ExchangeCredentialVault:
    """Per-venue encrypted storage keeping Spot & Futures credentials strictly separate."""

    def __init__(self, vault_dir: Path, settings: Any = None) -> None:
        self.vault_dir = vault_dir
        self.settings = settings
        self.vault_file = vault_dir / "exchange_credentials.bin"
        self.fernet_key_file = vault_dir / "exchange_vault.key"

    def _encrypt(self, raw: bytes) -> tuple[str, bytes]:
        if _HAS_DPAPI:
            blob = win32crypt.CryptProtectData(raw, "AITS_EXCHANGE_VAULT", None, None, None, 0)
            return "DPAPI_VAULT", blob
        if _HAS_FERNET:
            self.vault_dir.mkdir(parents=True, exist_ok=True)
            if not self.fernet_key_file.exists():
                key = Fernet.generate_key()
                self.fernet_key_file.write_bytes(key)
                try:
                    os.chmod(self.fernet_key_file, 0o600)
                except Exception:
                    pass
            f = Fernet(self.fernet_key_file.read_bytes())
            return "FERNET_VAULT", f.encrypt(raw)
        raise RuntimeError("No encryption backend available (win32crypt or cryptography required).")

    def _decrypt(self, mode: str, blob: bytes) -> bytes:
        if mode == "DPAPI_VAULT" and _HAS_DPAPI:
            _desc, plain = win32crypt.CryptUnprotectData(blob, None, None, None, 0)
            return plain
        if mode == "FERNET_VAULT" and _HAS_FERNET:
            f = Fernet(self.fernet_key_file.read_bytes())
            return f.decrypt(blob)
        raise RuntimeError(f"Cannot decrypt vault mode '{mode}' on this host.")

    def _read_vault_dict(self) -> tuple[str, dict[str, dict[str, str]]]:
        if not self.vault_file.exists():
            return "NONE", {}
        try:
            wrapper = json.loads(self.vault_file.read_text(encoding="utf-8"))
            mode = str(wrapper.get("mode") or "")
            data_b64 = str(wrapper.get("data_b64") or "")
            plain = self._decrypt(mode, base64.b64decode(data_b64))
            parsed = json.loads(plain.decode("utf-8"))
            return mode, parsed if isinstance(parsed, dict) else {}
        except Exception as exc:
            logger.warning("Exchange credential vault read failed: {}", type(exc).__name__)
            return "NONE", {}

    def _write_vault_dict(self, payload: dict[str, dict[str, str]]) -> str:
        self.vault_dir.mkdir(parents=True, exist_ok=True)
        raw = json.dumps(payload).encode("utf-8")
        mode, blob = self._encrypt(raw)
        wrapper = {"version": 1, "mode": mode, "data_b64": base64.b64encode(blob).decode("ascii")}
        self.vault_file.write_text(json.dumps(wrapper), encoding="utf-8")
        try:
            os.chmod(self.vault_file, 0o600)
        except Exception:
            pass
        return mode

    def _from_env(self, venue: ExchangeVenue) -> LoadedCredentials | None:
        if self.settings is None:
            return None
        if venue == ExchangeVenue.BINANCE_SPOT:
            k = getattr(self.settings, "BINANCE_SPOT_API_KEY", None)
            s = getattr(self.settings, "BINANCE_SPOT_API_SECRET", None)
            env_raw = str(getattr(self.settings, "BINANCE_SPOT_ENVIRONMENT", "DISABLED") or "DISABLED").upper()
        else:
            k = getattr(self.settings, "BINANCE_FUTURES_API_KEY", None)
            s = getattr(self.settings, "BINANCE_FUTURES_API_SECRET", None)
            env_raw = str(getattr(self.settings, "BINANCE_FUTURES_ENVIRONMENT", "DISABLED") or "DISABLED").upper()
        key_val = (k.get_secret_value() if hasattr(k, "get_secret_value") else str(k or "")).strip()
        sec_val = (s.get_secret_value() if hasattr(s, "get_secret_value") else str(s or "")).strip()
        if not key_val or not sec_val:
            return None
        env = ExchangeEnvironment(env_raw) if env_raw in ("DISABLED", "DEMO", "TESTNET", "LIVE") else ExchangeEnvironment.DISABLED
        return LoadedCredentials(
            venue=venue,
            api_key=key_val,
            api_secret=sec_val,
            environment=env,
            source="ENV",
        )

    def load(self, venue: ExchangeVenue) -> LoadedCredentials:
        env_cred = self._from_env(venue)
        if env_cred is not None:
            return env_cred
        mode, data = self._read_vault_dict()
        rec = data.get(venue.value)
        if isinstance(rec, dict) and rec.get("api_key") and rec.get("api_secret"):
            env_raw = str(rec.get("environment") or "TESTNET").upper()
            env = ExchangeEnvironment(env_raw) if env_raw in ("DISABLED", "DEMO", "TESTNET", "LIVE") else ExchangeEnvironment.DISABLED
            return LoadedCredentials(
                venue=venue,
                api_key=str(rec["api_key"]),
                api_secret=str(rec["api_secret"]),
                environment=env,
                source=mode,
            )
        return LoadedCredentials(
            venue=venue,
            api_key="",
            api_secret="",
            environment=ExchangeEnvironment.DISABLED,
            source="NONE",
        )

    def save(
        self,
        venue: ExchangeVenue,
        *,
        api_key: str,
        api_secret: str,
        environment: ExchangeEnvironment,
    ) -> dict[str, Any]:
        clean_k = api_key.strip()
        clean_s = api_secret.strip()
        if not clean_k or not clean_s:
            raise ValueError("API key and API secret must both be non-empty.")
        _mode, data = self._read_vault_dict()
        data[venue.value] = {
            "api_key": clean_k,
            "api_secret": clean_s,
            "environment": environment.value,
        }
        mode = self._write_vault_dict(data)
        return {
            "venue": venue.value,
            "environment": environment.value,
            "source": mode,
            "api_key_masked": mask_api_key(clean_k),
            "saved": True,
        }

    def delete(self, venue: ExchangeVenue) -> bool:
        _mode, data = self._read_vault_dict()
        if venue.value not in data:
            return False
        del data[venue.value]
        self._write_vault_dict(data)
        return True
