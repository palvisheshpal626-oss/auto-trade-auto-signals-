"""MetaTrader 5 (MT5) Centralized Connection Engine & IPC Bridge (M01 / M19).

Phase 1 + Phase 2 Scope:
- Centralized, thread-safe connection initialization, reconnection, and shutdown.
- Terminal info, broker connection state, and account permission inspection.
- Read-only market data IPC wrappers (symbols, ticks, OHLC rates, DOM).
- Graceful handling of missing terminal, unlogged broker session, or IPC errors.
- STRICTLY NO order placement, fund modification, or trade execution in Phase 2.
"""

import platform
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from loguru import logger

try:
    import MetaTrader5 as mt5

    MT5_PACKAGE_AVAILABLE = True
except ImportError as exc:  # pragma: no cover - environment dependent
    mt5 = None  # type: ignore[assignment]
    MT5_PACKAGE_AVAILABLE = False
    MT5_IMPORT_ERROR = str(exc)
else:
    MT5_IMPORT_ERROR = ""


class MT5Service:
    """Centralized MetaTrader 5 terminal IPC connection and data bridge."""

    def __init__(
        self,
        terminal_path: str,
        login: str = "",
        password: str = "",
        server: str = "",
        timeout_ms: int = 10000,
    ) -> None:
        self.terminal_path = terminal_path
        self._login = login.strip()
        self._password = password
        self._server = server.strip()
        self.timeout_ms = timeout_ms
        self._lock = threading.RLock()
        self._connected = False
        self._last_error: str | None = None
        self._diagnostic_hint: str | None = None
        self._last_check_utc: str | None = None
        self._last_init_attempt_mono: float = 0.0
        self._init_cooldown_sec: float = 15.0

    def detect_terminal_path(self) -> str:
        """Return configured MT5 path if present, else auto-detect standard Windows install."""
        if self.terminal_path and Path(self.terminal_path).is_file():
            return self.terminal_path
        candidates = (
            r"C:\Program Files\MetaTrader 5\terminal64.exe",
            r"C:\Program Files (x86)\MetaTrader 5\terminal64.exe",
        )
        for cand in candidates:
            if Path(cand).is_file():
                self.terminal_path = cand
                return cand
        return self.terminal_path

    @staticmethod
    def _explain_mt5_error(err: Any) -> str:
        code = err[0] if isinstance(err, (tuple, list)) and err else None
        if code == -6:
            return (
                "MT5 terminal is installed, but no valid broker/demo trading account is "
                "authorized. Open MT5 -> File -> Open an Account (or Login to Trade Account) "
                "with a valid Demo account; MQL5.community login alone does not authorize IPC."
            )
        if code in (-10001, -10003, -10004):
            return (
                "MT5 IPC timeout or privilege mismatch. Ensure MT5 desktop terminal is open "
                "under the same Windows user privilege level as the backend."
            )
        return (
            "Verify MT5 terminal is open, logged into a Demo/broker account, "
            "and Algo Trading is enabled."
        )

    @property
    def terminal_exists(self) -> bool:
        return bool(self.terminal_path) and Path(self.terminal_path).is_file()

    @property
    def is_connected(self) -> bool:
        return self._connected

    @property
    def last_error(self) -> str | None:
        return self._last_error

    def initialize(self, force: bool = False) -> bool:
        """Initialize IPC connection to the local MetaTrader 5 terminal."""
        with self._lock:
            if not MT5_PACKAGE_AVAILABLE or mt5 is None:
                self._connected = False
                self._last_error = f"MetaTrader5 package unavailable: {MT5_IMPORT_ERROR}"
                self._diagnostic_hint = "Install MetaTrader5 in the backend .venv."
                logger.error(self._last_error)
                return False

            if self._connected and mt5.terminal_info() is not None:
                return True

            if not self.terminal_exists:
                if not self.terminal_path:
                    self.detect_terminal_path()
            if not self.terminal_exists:
                self._connected = False
                self._last_error = f"MT5 terminal executable not found at: {self.terminal_path}"
                self._diagnostic_hint = "Set MT5_TERMINAL_PATH in .env to your terminal64.exe."
                logger.warning(self._last_error)
                return False

            now_mono = time.monotonic()
            if (
                not force
                and self._last_init_attempt_mono > 0.0
                and (now_mono - self._last_init_attempt_mono) < self._init_cooldown_sec
                and self._last_error is not None
            ):
                return False
            self._last_init_attempt_mono = now_mono

            init_kwargs: dict[str, Any] = {
                "path": self.terminal_path,
                "timeout": self.timeout_ms,
            }
            if self._login and self._password and self._server:
                try:
                    init_kwargs["login"] = int(self._login)
                except ValueError:
                    self._connected = False
                    self._last_error = "MT5_LOGIN must be a numeric account ID."
                    self._diagnostic_hint = "Update MT5_LOGIN in .env to a numeric account ID."
                    logger.error(self._last_error)
                    return False
                init_kwargs["password"] = self._password
                init_kwargs["server"] = self._server

            ok = False
            err = None
            for attempt in (1, 2):
                try:
                    ok = mt5.initialize(**init_kwargs)
                except Exception as exc:
                    self._connected = False
                    self._last_error = f"MT5 initialize raised exception: {exc}"
                    self._diagnostic_hint = self._explain_mt5_error(None)
                    logger.error(self._last_error)
                    return False
                if ok:
                    break
                err = mt5.last_error()
                if attempt == 1 and isinstance(err, tuple) and len(err) > 0 and err[0] == -10005:
                    time.sleep(1.5)
                    continue
                break

            if not ok:
                err = err or mt5.last_error()
                self._connected = False
                self._last_error = f"MT5 initialize failed: {err}"
                self._diagnostic_hint = self._explain_mt5_error(err)
                logger.warning("{} — {}", self._last_error, self._diagnostic_hint)
                return False

            self._connected = True
            self._last_error = None
            self._diagnostic_hint = None
            logger.info("MT5 IPC connection initialized successfully.")
            return True

    def reconnect(self) -> bool:
        """Safely shut down any stale IPC handle and re-initialize MT5."""
        with self._lock:
            self.shutdown()
            return self.initialize()

    def ensure_connected(self) -> bool:
        """Ensure an active MT5 IPC connection exists before issuing data calls."""
        with self._lock:
            if self._connected and MT5_PACKAGE_AVAILABLE and mt5 is not None:
                if mt5.terminal_info() is not None:
                    return True
                self._connected = False
            return self.initialize()

    def shutdown(self) -> None:
        """Cleanly shut down the MetaTrader 5 IPC connection."""
        with self._lock:
            if MT5_PACKAGE_AVAILABLE and mt5 is not None and self._connected:
                try:
                    mt5.shutdown()
                    logger.info("MT5 IPC connection shut down.")
                except Exception as exc:
                    logger.warning("Error during MT5 shutdown: {}", exc)
            self._connected = False

    def get_terminal_info(self) -> dict[str, Any] | None:
        """Read terminal metadata and trading permissions if connected."""
        with self._lock:
            if not MT5_PACKAGE_AVAILABLE or mt5 is None or not self._connected:
                return None
            info = mt5.terminal_info()
            if info is None:
                return None
            return {
                "name": getattr(info, "name", None),
                "company": getattr(info, "company", None),
                "build": getattr(info, "build", None),
                "connected": bool(getattr(info, "connected", False)),
                "trade_allowed": bool(getattr(info, "trade_allowed", False)),
                "dlls_allowed": bool(getattr(info, "dlls_allowed", False)),
                "community_account": bool(getattr(info, "community_account", False)),
                "path": getattr(info, "path", None),
                "data_path": getattr(info, "data_path", None),
            }

    def get_account_info(self) -> dict[str, Any] | None:
        """Read safe account metadata when an authorized terminal session exists."""
        with self._lock:
            if not MT5_PACKAGE_AVAILABLE or mt5 is None or not self._connected:
                return None
            acct = mt5.account_info()
            if acct is None:
                return None
            trade_mode_map = {0: "DEMO", 1: "CONTEST", 2: "REAL"}
            return {
                "login": getattr(acct, "login", None),
                "server": getattr(acct, "server", None),
                "currency": getattr(acct, "currency", None),
                "leverage": getattr(acct, "leverage", None),
                "trade_mode": trade_mode_map.get(getattr(acct, "trade_mode", -1), "UNKNOWN"),
                "trade_allowed": bool(getattr(acct, "trade_allowed", False)),
                "trade_expert": bool(getattr(acct, "trade_expert", False)),
                "balance": getattr(acct, "balance", None),
                "equity": getattr(acct, "equity", None),
                "margin": getattr(acct, "margin", None),
                "margin_free": getattr(acct, "margin_free", None),
            }

    # --- M01 Read-Only Market Data IPC Wrappers ---

    def get_timeframe_constant(self, mt5_constant_name: str) -> int | None:
        """Resolve an MT5 timeframe constant (e.g., TIMEFRAME_M1) from the installed package."""
        if not MT5_PACKAGE_AVAILABLE or mt5 is None:
            return None
        val = getattr(mt5, mt5_constant_name, None)
        return int(val) if val is not None else None

    def symbols_get(self, group: str | None = None) -> list[Any]:
        """Retrieve all or group-filtered MT5 symbols."""
        with self._lock:
            if not self.ensure_connected() or mt5 is None:
                return []
            res = mt5.symbols_get(group) if group else mt5.symbols_get()
            return list(res) if res is not None else []

    def symbol_info(self, symbol: str) -> Any | None:
        """Retrieve full SymbolInfo for a single broker symbol."""
        with self._lock:
            if not self.ensure_connected() or mt5 is None:
                return None
            return mt5.symbol_info(symbol)

    def symbol_select(self, symbol: str, enable: bool = True) -> bool:
        """Select or deselect a symbol in Market Watch."""
        with self._lock:
            if not self.ensure_connected() or mt5 is None:
                return False
            return bool(mt5.symbol_select(symbol, enable))

    def symbol_info_tick(self, symbol: str) -> Any | None:
        """Retrieve the latest tick for a broker symbol."""
        with self._lock:
            if not self.ensure_connected() or mt5 is None:
                return None
            return mt5.symbol_info_tick(symbol)

    def orders_get(self, symbol: str | None = None) -> list[dict[str, Any]]:
        """Retrieve active pending orders from MT5 terminal."""
        with self._lock:
            if not self.ensure_connected() or mt5 is None:
                return []
            res = mt5.orders_get(symbol=symbol) if symbol else mt5.orders_get()
            return [r._asdict() for r in res] if res is not None else []

    def positions_get(self, symbol: str | None = None) -> list[dict[str, Any]]:
        """Retrieve active open positions from MT5 terminal."""
        with self._lock:
            if not self.ensure_connected() or mt5 is None:
                return []
            res = mt5.positions_get(symbol=symbol) if symbol else mt5.positions_get()
            return [r._asdict() for r in res] if res is not None else []

    def history_deals_get(self, date_from: datetime, date_to: datetime) -> list[dict[str, Any]]:
        """Retrieve historical executed deals from MT5 terminal."""
        with self._lock:
            if not self.ensure_connected() or mt5 is None:
                return []
            res = mt5.history_deals_get(date_from, date_to)
            return [r._asdict() for r in res] if res is not None else []

    def history_orders_get(self, date_from: datetime, date_to: datetime) -> list[dict[str, Any]]:
        """Retrieve historical orders from MT5 terminal."""
        with self._lock:
            if not self.ensure_connected() or mt5 is None:
                return []
            res = mt5.history_orders_get(date_from, date_to)
            return [r._asdict() for r in res] if res is not None else []

    def order_send(self, request: dict[str, Any]) -> dict[str, Any] | None:
        """Dispatch a trading request to MT5 (only called by M19 after M18 approval)."""
        with self._lock:
            if not self.ensure_connected() or mt5 is None:
                return None
            res = mt5.order_send(request)
            if res is None:
                return {
                    "retcode": -1,
                    "comment": f"mt5.order_send returned None: {mt5.last_error()}",
                }
            return res._asdict() if hasattr(res, "_asdict") else dict(res)

    def order_check(self, request: dict[str, Any]) -> dict[str, Any] | None:
        """Validate an MT5 trade request via mt5.order_check without executing."""
        with self._lock:
            if not self.ensure_connected() or mt5 is None:
                return None
            res = mt5.order_check(request)
            if res is None:
                return None
            return res._asdict() if hasattr(res, "_asdict") else dict(res)

    def select_filling_mode(
        self, symbol: str, request_template: dict[str, Any] | None = None
    ) -> int:
        """Select a broker-supported filling mode from symbol_info().filling_mode + order_check."""
        consts = self.get_trade_constants()
        fok = consts["ORDER_FILLING_FOK"]
        ioc = consts["ORDER_FILLING_IOC"]
        ret = consts["ORDER_FILLING_RETURN"]

        info = self.symbol_info(symbol)
        fm = int(getattr(info, "filling_mode", 0) or 0) if info is not None else 0

        candidates: list[int] = []
        if fm & 2:
            candidates.append(ioc)
        if fm & 1:
            candidates.append(fok)
        if fm == 0 or (fm & 4) or ret not in candidates:
            candidates.append(ret)
        for c in (fok, ioc, ret):
            if c not in candidates:
                candidates.append(c)

        if request_template is not None and mt5 is not None:
            for cand in candidates:
                probe = {**request_template, "type_filling": cand}
                chk = self.order_check(probe)
                if chk is not None and int(chk.get("retcode", -1)) != 10030:
                    return cand

        return candidates[0]

    def order_calc_profit(
        self,
        action: int,
        symbol: str,
        volume: float,
        price_open: float,
        price_close: float,
    ) -> float | None:
        """Compute exact broker profit in account currency via mt5.order_calc_profit."""
        with self._lock:
            if not self.ensure_connected() or mt5 is None:
                return None
            try:
                val = mt5.order_calc_profit(action, symbol, volume, price_open, price_close)
                return float(val) if val is not None else None
            except Exception as exc:
                logger.warning("mt5.order_calc_profit failed for {}: {}", symbol, exc)
                return None

    def order_calc_margin(
        self,
        action: int,
        symbol: str,
        volume: float,
        price: float,
    ) -> float | None:
        """Compute exact broker required margin via mt5.order_calc_margin."""
        with self._lock:
            if not self.ensure_connected() or mt5 is None:
                return None
            try:
                val = mt5.order_calc_margin(action, symbol, volume, price)
                return float(val) if val is not None else None
            except Exception as exc:
                logger.warning("mt5.order_calc_margin failed for {}: {}", symbol, exc)
                return None

    def get_trade_constants(self) -> dict[str, int]:
        """Return MT5 trade action/type/filling/retcode constants with safe defaults."""
        if mt5 is None:
            return {
                "TRADE_ACTION_DEAL": 1,
                "TRADE_ACTION_PENDING": 5,
                "TRADE_ACTION_SLTP": 6,
                "TRADE_ACTION_REMOVE": 8,
                "ORDER_TYPE_BUY": 0,
                "ORDER_TYPE_SELL": 1,
                "ORDER_TYPE_BUY_LIMIT": 2,
                "ORDER_TYPE_SELL_LIMIT": 3,
                "ORDER_TYPE_BUY_STOP": 4,
                "ORDER_TYPE_SELL_STOP": 5,
                "ORDER_FILLING_FOK": 0,
                "ORDER_FILLING_IOC": 1,
                "ORDER_FILLING_RETURN": 2,
                "ORDER_TIME_GTC": 0,
                "TRADE_RETCODE_DONE": 10009,
                "TRADE_RETCODE_DONE_PARTIAL": 10010,
                "TRADE_RETCODE_PLACED": 10008,
                "TRADE_RETCODE_REQUOTE": 10004,
                "TRADE_RETCODE_PRICE_OFF": 10021,
                "TRADE_RETCODE_CONNECTION": 10031,
            }
        return {
            "TRADE_ACTION_DEAL": int(mt5.TRADE_ACTION_DEAL),
            "TRADE_ACTION_PENDING": int(mt5.TRADE_ACTION_PENDING),
            "TRADE_ACTION_SLTP": int(mt5.TRADE_ACTION_SLTP),
            "TRADE_ACTION_REMOVE": int(mt5.TRADE_ACTION_REMOVE),
            "ORDER_TYPE_BUY": int(mt5.ORDER_TYPE_BUY),
            "ORDER_TYPE_SELL": int(mt5.ORDER_TYPE_SELL),
            "ORDER_TYPE_BUY_LIMIT": int(mt5.ORDER_TYPE_BUY_LIMIT),
            "ORDER_TYPE_SELL_LIMIT": int(mt5.ORDER_TYPE_SELL_LIMIT),
            "ORDER_TYPE_BUY_STOP": int(mt5.ORDER_TYPE_BUY_STOP),
            "ORDER_TYPE_SELL_STOP": int(mt5.ORDER_TYPE_SELL_STOP),
            "ORDER_FILLING_FOK": int(mt5.ORDER_FILLING_FOK),
            "ORDER_FILLING_IOC": int(mt5.ORDER_FILLING_IOC),
            "ORDER_FILLING_RETURN": int(mt5.ORDER_FILLING_RETURN),
            "ORDER_TIME_GTC": int(mt5.ORDER_TIME_GTC),
            "TRADE_RETCODE_DONE": int(mt5.TRADE_RETCODE_DONE),
            "TRADE_RETCODE_DONE_PARTIAL": int(mt5.TRADE_RETCODE_DONE_PARTIAL),
            "TRADE_RETCODE_PLACED": int(mt5.TRADE_RETCODE_PLACED),
            "TRADE_RETCODE_REQUOTE": int(mt5.TRADE_RETCODE_REQUOTE),
            "TRADE_RETCODE_PRICE_OFF": int(mt5.TRADE_RETCODE_PRICE_OFF),
            "TRADE_RETCODE_CONNECTION": int(mt5.TRADE_RETCODE_CONNECTION),
        }

    def copy_ticks_from(self, symbol: str, date_from: datetime, count: int) -> Any:
        """Copy historical ticks starting from date_from."""
        with self._lock:
            if not self.ensure_connected() or mt5 is None:
                return None
            return mt5.copy_ticks_from(symbol, date_from, count, mt5.COPY_TICKS_ALL)

    def copy_ticks_range(self, symbol: str, date_from: datetime, date_to: datetime) -> Any:
        """Copy historical ticks within [date_from, date_to]."""
        with self._lock:
            if not self.ensure_connected() or mt5 is None:
                return None
            return mt5.copy_ticks_range(symbol, date_from, date_to, mt5.COPY_TICKS_ALL)

    def copy_rates_from_pos(
        self, symbol: str, timeframe_const: int, start_pos: int, count: int
    ) -> Any:
        """Copy OHLCV bars starting at bar index start_pos."""
        with self._lock:
            if not self.ensure_connected() or mt5 is None:
                return None
            return mt5.copy_rates_from_pos(symbol, timeframe_const, start_pos, count)

    def copy_rates_range(
        self, symbol: str, timeframe_const: int, date_from: datetime, date_to: datetime
    ) -> Any:
        """Copy OHLCV bars within [date_from, date_to]."""
        with self._lock:
            if not self.ensure_connected() or mt5 is None:
                return None
            return mt5.copy_rates_range(symbol, timeframe_const, date_from, date_to)

    def market_book_add(self, symbol: str) -> bool:
        """Subscribe to broker Market Depth (DOM) for a symbol."""
        with self._lock:
            if not self.ensure_connected() or mt5 is None:
                return False
            return bool(mt5.market_book_add(symbol))

    def market_book_get(self, symbol: str) -> list[Any]:
        """Retrieve Market Depth entries for a subscribed symbol."""
        with self._lock:
            if not self.ensure_connected() or mt5 is None:
                return []
            res = mt5.market_book_get(symbol)
            return list(res) if res is not None else []

    def market_book_release(self, symbol: str) -> bool:
        """Unsubscribe from broker Market Depth (DOM)."""
        with self._lock:
            if not MT5_PACKAGE_AVAILABLE or mt5 is None or not self._connected:
                return False
            return bool(mt5.market_book_release(symbol))

    def health_check(self) -> dict[str, Any]:
        """Return genuine MT5 connection, terminal, and session status."""
        arch = platform.architecture()[0]
        base: dict[str, Any] = {
            "package_installed": MT5_PACKAGE_AVAILABLE,
            "python_architecture": arch,
            "terminal_installed": self.terminal_exists,
            "terminal_path": self.terminal_path,
        }

        if not MT5_PACKAGE_AVAILABLE or mt5 is None:
            base["status"] = "unavailable"
            base["error"] = MT5_IMPORT_ERROR
            return base

        if not self.terminal_exists:
            base["status"] = "not_installed"
            base["error"] = f"Terminal not found at {self.terminal_path}"
            return base

        if not self._connected:
            self.initialize()

        if not self._connected:
            base["status"] = "disconnected"
            base["error"] = self._last_error or "MT5 terminal not connected or no active session."
            if self._diagnostic_hint:
                base["diagnostic_hint"] = self._diagnostic_hint
            return base

        terminal_info = self.get_terminal_info()
        if terminal_info is None:
            self._connected = False
            err = mt5.last_error()
            base["status"] = "disconnected"
            base["error"] = f"MT5 terminal_info unavailable: {err}"
            return base

        account_info = self.get_account_info()
        broker_connected = bool(terminal_info.get("connected", False))
        base["status"] = (
            "connected"
            if (broker_connected and account_info is not None)
            else "terminal_open_no_session"
        )
        base["terminal"] = terminal_info
        base["account"] = account_info
        if not broker_connected or account_info is None:
            base["note"] = (
                "MT5 terminal IPC is reachable, but no authorized broker account session is active."
            )
        return base
