"""M18 Independent Risk Management Engine — 25-Rule Unbypassable Firewall."""

from __future__ import annotations

import hashlib
import hmac
import math
import os
import secrets
import threading
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from loguru import logger

from app.intelligence.news_macro.engine import NewsMacroEngine
from app.market_data.engine import MarketDataEngine
from app.persistence.redis_store import RedisStore
from app.persistence.sqlite_store import SQLiteStore
from app.persistence.supabase_store import SupabaseStore
from app.research.data_manager import HistoricalDataManager
from app.risk.models import (
    ApprovedOrder,
    DrawdownState,
    ExposureSummary,
    KillSwitchActionRequest,
    KillSwitchState,
    MoneyManagementSettings,
    MoneySLTPPreviewRequest,
    MoneySLTPQuote,
    RiskAccountSnapshot,
    RiskRejection,
    RiskRuleEvaluation,
    RiskSettings,
    RiskValidationRequest,
    RiskValidationResponse,
    RuleStatus,
)
from app.risk.money_management import MoneyManagementCalculator
from app.risk.rules import (
    RISK_RULE_CATALOG,
    CurrencyCryptoExposureAggregator,
    DynamicPositionSizer,
    _extract_legs,
)


class IndependentRiskEngine:
    """Unbypassable 25-rule pre-trade firewall, position sizer, and kill-switch controller."""

    def __init__(
        self,
        market_data: MarketDataEngine,
        news_macro: NewsMacroEngine,
        data_manager: HistoricalDataManager,
        sqlite_store: SQLiteStore,
        redis_store: RedisStore,
        supabase_store: SupabaseStore,
    ) -> None:
        self.market_data = market_data
        self.news_macro = news_macro
        self.data_manager = data_manager
        self.sqlite = sqlite_store
        self.redis = redis_store
        self.supabase = supabase_store

        # Signing secret stays strictly in backend memory/env; never logged or exposed to frontend
        self._signing_secret = (
            os.environ.get("RISK_SIGNING_SECRET", "").strip() or secrets.token_hex(32)
        ).encode("utf-8")

        self._lock = threading.RLock()
        self.settings = RiskSettings()
        self.money_settings = MoneyManagementSettings()
        self.money_calc = MoneyManagementCalculator(mt5=market_data.mt5, market_data=market_data)
        self.kill_switch = KillSwitchState()
        self.drawdown = DrawdownState()
        self.sizer = DynamicPositionSizer()
        self.exposure_agg = CurrencyCryptoExposureAggregator()

        self.rule_states: dict[str, RiskRuleEvaluation] = {
            r["rule_id"]: RiskRuleEvaluation(
                rule_id=r["rule_id"],
                rule_name=r["rule_name"],
                purpose=r["purpose"],
                status=RuleStatus.PASS,
                audit_code="INIT",
                message="Initialized; awaiting evaluation.",
            )
            for r in RISK_RULE_CATALOG
        }
        self.approvals: dict[str, ApprovedOrder] = {}
        self.consumed_approvals: set[str] = set()
        self.rejections: list[RiskRejection] = []
        self.seen_idempotency_keys: set[str] = set()
        self.audit_logs: list[dict[str, Any]] = []
        self._paper_broker_ref: Any = None
        self._started = False

    def attach_paper_broker(self, paper_broker: Any) -> None:
        self._paper_broker_ref = paper_broker

    async def start(self) -> None:
        if self._started:
            return
        self._recover_from_sqlite()
        self._started = True
        logger.info(
            "M18 IndependentRiskEngine started (global_emergency_stop={}, rules=25)",
            self.kill_switch.global_emergency_stop,
        )

    async def stop(self) -> None:
        self._persist_state()
        self._started = False
        logger.info("M18 IndependentRiskEngine stopped")

    def _recover_from_sqlite(self) -> None:
        try:
            s_row = self.sqlite.load_risk_settings()
            if s_row:
                self.settings = RiskSettings(**s_row)
            mm_row = self.sqlite._load_risk_kv("money_management")
            if mm_row:
                self.money_settings = MoneyManagementSettings(**mm_row)
            ks_row = self.sqlite.load_risk_kill_switch()
            if ks_row:
                self.kill_switch = KillSwitchState(**ks_row)
            dd_row = self.sqlite.load_risk_drawdown()
            if dd_row:
                self.drawdown = DrawdownState(**dd_row)
            for r_row in self.sqlite.list_risk_rejections(limit=100):
                self.rejections.append(RiskRejection(**r_row))
            for a_row in self.sqlite.list_risk_approvals(limit=100):
                ao = ApprovedOrder(**a_row)
                self.approvals[ao.approval_id] = ao
                self.seen_idempotency_keys.add(ao.idempotency_key)
        except Exception as exc:
            logger.warning("M18 SQLite recovery warning: {}", exc)

    def _persist_state(self) -> None:
        try:
            self.sqlite.save_risk_settings(self.settings.model_dump())
            self.sqlite._save_risk_kv("money_management", self.money_settings.model_dump())
            self.sqlite.save_risk_kill_switch(self.kill_switch.model_dump())
            self.sqlite.save_risk_drawdown(self.drawdown.model_dump())
        except Exception as exc:
            logger.warning("M18 SQLite persist warning: {}", exc)

    def _audit(self, event_type: str, detail: dict[str, Any]) -> None:
        rec = {
            "event_type": event_type,
            "timestamp_utc": datetime.now(UTC).isoformat(),
            **detail,
        }
        self.audit_logs.insert(0, rec)
        if len(self.audit_logs) > 500:
            self.audit_logs = self.audit_logs[:500]
        try:
            self.sqlite.append_risk_audit(rec)
        except Exception:
            pass

    def _sign_payload(self, canonical: str) -> str:
        return hmac.new(self._signing_secret, canonical.encode("utf-8"), hashlib.sha256).hexdigest()

    @staticmethod
    def _canonical_order_str(order: ApprovedOrder) -> str:
        return (
            f"{order.approval_id}|{order.trade_intent_id}|{order.account_context}|"
            f"{order.account_id}|{order.symbol}|{order.direction}|{order.approved_volume:.4f}|"
            f"{order.stop_loss:.6f}|{order.idempotency_key}|{order.expires_at_utc}"
        )

    def verify_approved_order(
        self,
        order: ApprovedOrder,
        account_id: str | None = None,
        symbol: str | None = None,
        volume: float | None = None,
        consume: bool = True,
    ) -> tuple[bool, str]:
        """Verify HMAC signature, expiry, kill switch, account/symbol/volume, and replay."""
        with self._lock:
            if (
                self.kill_switch.global_emergency_stop
                or not self.kill_switch.global_trading_enabled
            ):
                return False, "BLOCKED_BY_KILL_SWITCH"
            if order.approval_id in self.consumed_approvals:
                return False, "REPLAY_DETECTED_TOKEN_ALREADY_CONSUMED"
            stored = self.approvals.get(order.approval_id)
            if stored is None or stored.approval_status != "APPROVED":
                return False, "INVALID_OR_REVOKED_APPROVAL"
            expected_sig = self._sign_payload(self._canonical_order_str(order))
            if not hmac.compare_digest(expected_sig, order.signature_token):
                return False, "INVALID_SIGNATURE_TOKEN"
            try:
                exp_dt = datetime.fromisoformat(order.expires_at_utc.replace("Z", "+00:00"))
                if datetime.now(UTC) > exp_dt:
                    return False, "APPROVAL_TOKEN_EXPIRED"
            except ValueError:
                return False, "INVALID_EXPIRY_TIMESTAMP"
            if account_id and order.account_id != account_id:
                return False, "ACCOUNT_MISMATCH"
            if symbol and order.symbol != symbol:
                return False, "SYMBOL_MISMATCH"
            if volume is not None and abs(order.approved_volume - volume) > 1e-4:
                return False, "VOLUME_MISMATCH"
            if consume:
                self.consumed_approvals.add(order.approval_id)
                stored.approval_status = "CONSUMED"
            return True, "VERIFIED"

    def activate_kill_switch(self, req: KillSwitchActionRequest) -> dict[str, Any]:
        """Activate manual/auto emergency kill switch (<100ms) and revoke unused approvals."""
        t0 = time.perf_counter()
        with self._lock:
            now_utc = datetime.now(UTC).isoformat()
            scope = req.scope.upper()
            if scope == "GLOBAL":
                self.kill_switch.global_emergency_stop = True
                self.kill_switch.global_trading_enabled = False
                # Invalidate all unused pending approval tokens immediately
                for ao in self.approvals.values():
                    if ao.approval_status == "APPROVED":
                        ao.approval_status = "REVOKED_BY_KILL_SWITCH"
            elif scope == "FOREX":
                self.kill_switch.forex_enabled = False
            elif scope == "CRYPTO":
                self.kill_switch.crypto_enabled = False
            elif scope == "PAPER":
                self.kill_switch.paper_trading_enabled = False
            elif scope == "STRATEGY" and req.target:
                if req.target not in self.kill_switch.disabled_strategies:
                    self.kill_switch.disabled_strategies.append(req.target)
            elif scope == "SYMBOL" and req.target:
                sym = req.target.upper()
                if sym not in self.kill_switch.disabled_symbols:
                    self.kill_switch.disabled_symbols.append(sym)

            self.kill_switch.activated_by = req.activated_by
            self.kill_switch.activated_at_utc = now_utc
            self.kill_switch.reason = req.reason
            self._persist_state()
            self._audit(
                "KILL_SWITCH_ACTIVATED",
                {"scope": scope, "target": req.target, "reason": req.reason},
            )

        latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        return {"kill_switch": self.kill_switch.model_dump(), "latency_ms": latency_ms}

    def reset_kill_switch(self, req: KillSwitchActionRequest) -> dict[str, Any]:
        if not req.confirm:
            raise ValueError(
                "Explicit confirmation (confirm=true) is required to reset kill switch."
            )
        with self._lock:
            scope = req.scope.upper()
            if scope == "GLOBAL":
                self.kill_switch.global_emergency_stop = False
                self.kill_switch.global_trading_enabled = True
                self.drawdown.auto_locked = False
                self.drawdown.lock_reason = None
            elif scope == "FOREX":
                self.kill_switch.forex_enabled = True
            elif scope == "CRYPTO":
                self.kill_switch.crypto_enabled = True
            elif scope == "PAPER":
                self.kill_switch.paper_trading_enabled = True
            elif scope == "STRATEGY" and req.target:
                self.kill_switch.disabled_strategies = [
                    s for s in self.kill_switch.disabled_strategies if s != req.target
                ]
            elif scope == "SYMBOL" and req.target:
                sym = req.target.upper()
                self.kill_switch.disabled_symbols = [
                    s for s in self.kill_switch.disabled_symbols if s != sym
                ]
            self._persist_state()
            self._audit(
                "KILL_SWITCH_RESET", {"scope": scope, "target": req.target, "by": req.activated_by}
            )
        return {"kill_switch": self.kill_switch.model_dump()}

    def update_settings(self, new_settings: RiskSettings) -> RiskSettings:
        with self._lock:
            new_settings.version = self.settings.version + 1
            new_settings.updated_at_utc = datetime.now(UTC).isoformat()
            self.settings = new_settings
            self._persist_state()
            self._audit("SETTINGS_UPDATED", {"version": new_settings.version})
            return self.settings

    def update_money_settings(
        self, new_settings: MoneyManagementSettings
    ) -> MoneyManagementSettings:
        with self._lock:
            new_settings.updated_at_utc = datetime.now(UTC).isoformat()
            self.money_settings = new_settings
            self._persist_state()
            try:
                self.sqlite.enqueue_sync_record(
                    record_type="risk_settings",
                    payload={"kind": "money_management", **new_settings.model_dump()},
                    idempotency_key=f"mm_settings_{new_settings.updated_at_utc}",
                )
            except Exception:
                pass
            self._audit(
                "MONEY_MANAGEMENT_UPDATED",
                {
                    "active_risk_mode": new_settings.active_risk_mode.value,
                    "enable_money_tp": new_settings.enable_money_tp,
                    "enable_money_sl": new_settings.enable_money_sl,
                    "take_profit_amount": new_settings.take_profit_amount,
                    "stop_loss_amount": new_settings.stop_loss_amount,
                },
            )
            return self.money_settings

    def preview_money_sltp(self, req: MoneySLTPPreviewRequest) -> MoneySLTPQuote:
        entry_px = req.entry_price
        if entry_px is None or entry_px <= 0:
            tick = self.market_data.mt5.symbol_info_tick(req.symbol)
            if tick is not None:
                entry_px = float(
                    getattr(tick, "ask", 0.0)
                    if req.direction.upper() == "BUY"
                    else getattr(tick, "bid", 0.0)
                )
        if entry_px is None or entry_px <= 0:
            raise ValueError(
                f"No live MT5 tick or entry_price provided for {req.symbol}; cannot preview."
            )
        tp_amt = (
            req.take_profit_amount
            if req.take_profit_amount is not None
            else (
                self.money_settings.take_profit_amount
                if self.money_settings.enable_money_tp
                else None
            )
        )
        sl_amt = (
            req.stop_loss_amount
            if req.stop_loss_amount is not None
            else (
                self.money_settings.stop_loss_amount
                if self.money_settings.enable_money_sl
                else None
            )
        )
        comm = (
            req.estimated_commission_per_lot
            if req.estimated_commission_per_lot is not None
            else self.money_settings.estimated_commission_per_lot
        )
        return self.money_calc.calculate_quote(
            symbol=req.symbol,
            direction=req.direction,
            volume=req.volume,
            entry_price=entry_px,
            tp_amount=tp_amt,
            sl_amount=sl_amt,
            account_currency=self.money_settings.account_currency,
            commission_per_lot=comm,
        )

    def _get_account_snapshot(self, req: RiskValidationRequest) -> RiskAccountSnapshot | None:
        if req.account_override is not None:
            return req.account_override
        if req.account_context.upper() == "PAPER" and self._paper_broker_ref is not None:
            acc = self._paper_broker_ref.recalculate_account()
            open_pos = [
                {
                    "symbol": p.symbol,
                    "direction": p.direction,
                    "volume": p.volume,
                    "entry_price": p.entry_price,
                    "current_price": p.current_price,
                    "contract_size": float(
                        self.data_manager.get_symbol_spec(p.symbol).get("contract_size", 100_000.0)
                    ),
                }
                for p in self._paper_broker_ref.positions.values()
                if p.status.value != "CLOSED" and p.volume > 0
            ]
            # Count consecutive losses from recent trades
            cons_losses = 0
            for t in self._paper_broker_ref.trades:
                if t.net_pnl < 0:
                    cons_losses += 1
                else:
                    break
            today = datetime.now(UTC).date().isoformat()
            daily_cnt = sum(
                1 for t in self._paper_broker_ref.trades if t.closed_at_utc.startswith(today)
            )
            return RiskAccountSnapshot(
                account_context="PAPER",
                account_id=acc.account_id,
                currency=acc.currency,
                balance=acc.balance,
                equity=acc.equity,
                free_margin=acc.free_margin,
                used_margin=acc.used_margin,
                leverage=acc.settings.leverage,
                open_positions=open_pos,
                consecutive_losses=cons_losses,
                daily_trades_count=daily_cnt,
            )
        if req.account_context.upper() in ("MT5_DEMO", "MT5_LIVE", "LIVE"):
            acct = self.market_data.mt5.get_account_info()
            if not acct:
                return None
            bal = float(acct.get("balance", 0.0) or 0.0)
            eq = float(acct.get("equity", 0.0) or 0.0)
            if bal <= 0 or eq <= 0:
                return None
            raw_positions = self.market_data.mt5.positions_get()
            open_pos = [
                {
                    "symbol": str(p.get("symbol", "")),
                    "direction": "BUY" if int(p.get("type", 0)) == 0 else "SELL",
                    "volume": float(p.get("volume", 0.0) or 0.0),
                    "entry_price": float(p.get("price_open", 0.0) or 0.0),
                    "current_price": float(p.get("price_current", 0.0) or 0.0),
                    "contract_size": float(
                        self.data_manager.get_symbol_spec(str(p.get("symbol", ""))).get(
                            "contract_size", 100_000.0
                        )
                    ),
                }
                for p in raw_positions
                if float(p.get("volume", 0.0) or 0.0) > 0
            ]
            return RiskAccountSnapshot(
                account_context=req.account_context.upper(),
                account_id=str(acct.get("login", "mt5")),
                currency=str(acct.get("currency", "USD") or "USD"),
                balance=bal,
                equity=eq,
                free_margin=float(acct.get("margin_free", 0.0) or 0.0),
                used_margin=float(acct.get("margin", 0.0) or 0.0),
                leverage=int(acct.get("leverage", 100) or 100),
                open_positions=open_pos,
                consecutive_losses=self.drawdown.consecutive_losses,
                daily_trades_count=self.drawdown.daily_trades_count,
            )
        return None

    def _sync_drawdown_anchors(self, equity: float, balance: float) -> None:
        now = datetime.now(UTC)
        today_str = now.date().isoformat()
        week_str = f"{now.isocalendar().year}-W{now.isocalendar().week:02d}"
        if self.drawdown.daily_date_utc != today_str:
            self.drawdown.daily_date_utc = today_str
            self.drawdown.daily_starting_equity = equity
            self.drawdown.daily_trades_count = 0
        if self.drawdown.weekly_key_utc != week_str:
            self.drawdown.weekly_key_utc = week_str
            self.drawdown.weekly_starting_equity = equity
        if self.drawdown.peak_equity <= 0:
            self.drawdown.peak_equity = equity
        else:
            self.drawdown.peak_equity = max(self.drawdown.peak_equity, equity)
        self.drawdown.current_equity = equity
        self.drawdown.current_balance = balance
        self.drawdown.daily_drawdown_pct = round(
            max(
                0.0,
                (
                    (self.drawdown.daily_starting_equity - equity)
                    / max(self.drawdown.daily_starting_equity, 1e-6)
                )
                * 100.0,
            ),
            2,
        )
        self.drawdown.weekly_drawdown_pct = round(
            max(
                0.0,
                (
                    (self.drawdown.weekly_starting_equity - equity)
                    / max(self.drawdown.weekly_starting_equity, 1e-6)
                )
                * 100.0,
            ),
            2,
        )
        self.drawdown.total_drawdown_pct = round(
            max(
                0.0,
                ((self.drawdown.peak_equity - equity) / max(self.drawdown.peak_equity, 1e-6))
                * 100.0,
            ),
            2,
        )

    def validate_trade_intent(self, req: RiskValidationRequest) -> RiskValidationResponse:
        """Sequentially evaluate all 25 PDF risk rules and return ApprovedOrder or RiskRejection."""
        t0 = time.perf_counter()
        with self._lock:
            evals: list[RiskRuleEvaluation] = []
            s = self.settings
            ks = self.kill_switch

            def _record(
                rid: str,
                status: RuleStatus,
                cur: str,
                thresh: str,
                code: str,
                msg: str,
            ) -> RiskRuleEvaluation:
                cat = next(r for r in RISK_RULE_CATALOG if r["rule_id"] == rid)
                ev = RiskRuleEvaluation(
                    rule_id=rid,
                    rule_name=cat["rule_name"],
                    purpose=cat["purpose"],
                    status=status,
                    current_value=cur,
                    threshold=thresh,
                    audit_code=code,
                    message=msg,
                )
                self.rule_states[rid] = ev
                evals.append(ev)
                return ev

            def _reject(ev: RiskRuleEvaluation) -> RiskValidationResponse:
                rej = RiskRejection(
                    rejection_id=f"rrej_{uuid.uuid4().hex[:12]}",
                    trade_intent_id=req.trade_intent_id,
                    account_context=req.account_context,
                    symbol=req.symbol,
                    strategy_id=req.strategy_id,
                    direction=req.direction,
                    blocking_rule_id=ev.rule_id,
                    audit_code=ev.audit_code,
                    reason=ev.message,
                    rule_evaluations=evals,
                )
                self.rejections.insert(0, rej)
                if len(self.rejections) > 300:
                    self.rejections = self.rejections[:300]
                try:
                    self.sqlite.append_risk_rejection(rej.model_dump())
                except Exception:
                    pass
                self._persist_state()
                self._audit(
                    "RISK_REJECTED",
                    {"rule_id": ev.rule_id, "code": ev.audit_code, "symbol": req.symbol},
                )
                return RiskValidationResponse(
                    approved=False,
                    rejection=rej,
                    rule_evaluations=evals,
                    latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
                )

            # R01: Global Kill Switch & Emergency Stop
            if ks.global_emergency_stop or not ks.global_trading_enabled:
                return _reject(
                    _record(
                        "R01",
                        RuleStatus.BLOCKED,
                        "STOPPED",
                        "ENABLED",
                        "R01_KILL_SWITCH_ACTIVE",
                        ks.reason or "Global emergency kill switch is active.",
                    )
                )
            _record(
                "R01", RuleStatus.PASS, "ACTIVE", "ACTIVE", "R01_PASS", "Global trading enabled."
            )

            # R02: Asset-Class / Strategy / Symbol / Paper Disable Gate
            ac = req.asset_class.upper()
            if (
                (ac == "FOREX" and not ks.forex_enabled)
                or (ac == "CRYPTO" and not ks.crypto_enabled)
                or (req.account_context.upper() == "PAPER" and not ks.paper_trading_enabled)
                or (req.strategy_id in ks.disabled_strategies)
                or (req.symbol.upper() in ks.disabled_symbols)
            ):
                return _reject(
                    _record(
                        "R02",
                        RuleStatus.BLOCKED,
                        f"{ac}/{req.strategy_id}/{req.symbol}",
                        "ALL_ENABLED",
                        "R02_TARGET_DISABLED",
                        "Target asset class, paper mode, strategy, or symbol is disabled.",
                    )
                )
            _record("R02", RuleStatus.PASS, "ENABLED", "ENABLED", "R02_PASS", "Target enabled.")

            # R03: Account Equity & Balance Validity
            acct = self._get_account_snapshot(req)
            if (
                acct is None
                or acct.equity <= 0
                or acct.balance <= 0
                or math.isnan(acct.equity)
                or math.isnan(acct.balance)
            ):
                return _reject(
                    _record(
                        "R03",
                        RuleStatus.DATA_UNAVAILABLE,
                        "INVALID_OR_MISSING",
                        "> 0",
                        "R03_INVALID_ACCOUNT_EQUITY",
                        "Valid account equity and balance are required (fail-closed).",
                    )
                )
            self._sync_drawdown_anchors(acct.equity, acct.balance)
            _record(
                "R03",
                RuleStatus.PASS,
                f"{acct.equity:.2f}",
                "> 0",
                "R03_PASS",
                "Account equity valid.",
            )

            # R04: Duplicate Order & Idempotency Guard
            idem_key = (
                f"{req.trade_intent_id}|{req.strategy_id}|"
                f"{req.symbol}|{req.direction}|{req.account_context}"
            )
            if idem_key in self.seen_idempotency_keys:
                return _reject(
                    _record(
                        "R04",
                        RuleStatus.BLOCKED,
                        "DUPLICATE",
                        "UNIQUE",
                        "R04_DUPLICATE_TRADE_INTENT",
                        f"Duplicate TradeIntent idempotency key: {idem_key}",
                    )
                )
            _record(
                "R04", RuleStatus.PASS, "UNIQUE", "UNIQUE", "R04_PASS", "Unique idempotency key."
            )

            # R05: Data Freshness & Stale Quote Guard
            bid, ask = req.bid, req.ask
            q_ts = req.quote_timestamp_utc
            if bid is None or ask is None:
                try:
                    tick = self.market_data.ticks.get_latest_tick(req.symbol)
                    if tick is not None:
                        bid = float(getattr(tick, "bid", 0.0) or 0.0)
                        ask = float(getattr(tick, "ask", 0.0) or 0.0)
                        q_ts = str(
                            getattr(tick, "local_receipt_utc", None)
                            or getattr(tick, "local_receipt_timestamp_utc", "")
                            or getattr(tick, "broker_timestamp_utc", "")
                        )
                except Exception:
                    pass
            if bid is None or ask is None or bid <= 0 or ask <= 0 or ask < bid:
                return _reject(
                    _record(
                        "R05",
                        RuleStatus.DATA_UNAVAILABLE,
                        f"{bid}/{ask}",
                        "VALID_BID_ASK",
                        "R05_INVALID_OR_MISSING_QUOTE",
                        f"Valid live Bid/Ask quote unavailable for {req.symbol}.",
                    )
                )
            if q_ts:
                try:
                    age = (
                        datetime.now(UTC) - datetime.fromisoformat(q_ts.replace("Z", "+00:00"))
                    ).total_seconds()
                    if age > s.max_quote_age_seconds:
                        return _reject(
                            _record(
                                "R05",
                                RuleStatus.BLOCKED,
                                f"{age:.1f}s",
                                f"<= {s.max_quote_age_seconds}s",
                                "R05_STALE_QUOTE",
                                f"Quote age {age:.1f}s exceeds {s.max_quote_age_seconds}s.",
                            )
                        )
                except ValueError:
                    pass
            _record(
                "R05",
                RuleStatus.PASS,
                f"{bid:.5f}/{ask:.5f}",
                f"<= {s.max_quote_age_seconds}s",
                "R05_PASS",
                "Quote fresh and valid.",
            )

            # R06: Spread Protection Guard
            is_exchange_venue = req.provider in ("binance_spot_public", "binance_futures_public")
            spec = (
                dict(req.symbol_spec_override)
                if req.symbol_spec_override
                else self.data_manager.get_symbol_spec(req.symbol)
            )
            point_size = float(spec.get("point_size", 0.00001) or 0.00001)
            spread_pts = (ask - bid) / max(point_size, 1e-12)
            max_sp = s.max_spread_points_crypto if ac == "CRYPTO" else s.max_spread_points_forex
            if spread_pts > max_sp:
                return _reject(
                    _record(
                        "R06",
                        RuleStatus.BLOCKED,
                        f"{spread_pts:.1f} pts",
                        f"<= {max_sp:.1f} pts",
                        "R06_SPREAD_TOO_WIDE",
                        f"Spread {spread_pts:.1f} pts exceeds limit {max_sp:.1f} pts.",
                    )
                )
            _record(
                "R06",
                RuleStatus.PASS,
                f"{spread_pts:.1f} pts",
                f"<= {max_sp:.1f} pts",
                "R06_PASS",
                "Spread within limit.",
            )

            # R07: Slippage & Execution Cost Guard
            if req.expected_slippage_points > s.max_slippage_points:
                return _reject(
                    _record(
                        "R07",
                        RuleStatus.BLOCKED,
                        f"{req.expected_slippage_points:.1f} pts",
                        f"<= {s.max_slippage_points:.1f} pts",
                        "R07_SLIPPAGE_EXCEEDED",
                        f"Expected slippage {req.expected_slippage_points:.1f} pts "
                        f"> {s.max_slippage_points:.1f}.",
                    )
                )
            _record(
                "R07",
                RuleStatus.PASS,
                f"{req.expected_slippage_points:.1f} pts",
                f"<= {s.max_slippage_points:.1f} pts",
                "R07_PASS",
                "Slippage acceptable.",
            )

            # R08: Liquidity & Symbol Specification Guard
            cs = float(spec.get("contract_size", 0.0) or 0.0)
            pip_sz = float(spec.get("pip_size", 0.0) or 0.0)
            if cs <= 0 or pip_sz <= 0 or point_size <= 0:
                return _reject(
                    _record(
                        "R08",
                        RuleStatus.DATA_UNAVAILABLE,
                        "INVALID_SPEC",
                        "VALID_SPEC",
                        "R08_INVALID_SYMBOL_SPEC",
                        f"Invalid contract/pip specification for {req.symbol}.",
                    )
                )
            _record(
                "R08",
                RuleStatus.PASS,
                f"cs={cs}",
                "VALID",
                "R08_PASS",
                "Symbol specification valid.",
            )

            # R09: News Blackout & Macro Event Lockout (M10 integration)
            if s.news_blackout_enabled:
                try:
                    flags = self.news_macro.calendar.compute_lockout_flags(symbol=req.symbol)
                    active_flags = [f for f in flags if f.active]
                    if active_flags:
                        f0 = active_flags[0]
                        return _reject(
                            _record(
                                "R09",
                                RuleStatus.BLOCKED,
                                f0.event_name,
                                "NO_ACTIVE_BLACKOUT",
                                "R09_NEWS_BLACKOUT_ACTIVE",
                                f"Active macro lockout: {f0.reason}",
                            )
                        )
                except Exception as exc:
                    return _reject(
                        _record(
                            "R09",
                            RuleStatus.DATA_UNAVAILABLE,
                            "CALENDAR_ERROR",
                            "AVAILABLE",
                            "R09_CALENDAR_UNAVAILABLE",
                            f"Macro calendar check failed (fail-closed): {exc}",
                        )
                    )
            _record(
                "R09", RuleStatus.PASS, "CLEAR", "CLEAR", "R09_PASS", "No active news blackout."
            )

            # R10: Daily Maximum Loss Limit
            if self.drawdown.daily_drawdown_pct >= s.max_daily_loss_pct:
                self.drawdown.auto_locked = True
                self.drawdown.lock_reason = "Daily loss limit reached."
                return _reject(
                    _record(
                        "R10",
                        RuleStatus.BLOCKED,
                        f"{self.drawdown.daily_drawdown_pct:.2f}%",
                        f"< {s.max_daily_loss_pct:.2f}%",
                        "R10_DAILY_LOSS_LIMIT",
                        f"Daily drawdown {self.drawdown.daily_drawdown_pct:.2f}% "
                        f">= {s.max_daily_loss_pct:.2f}%.",
                    )
                )
            _record(
                "R10",
                RuleStatus.PASS,
                f"{self.drawdown.daily_drawdown_pct:.2f}%",
                f"< {s.max_daily_loss_pct:.2f}%",
                "R10_PASS",
                "Daily loss within limit.",
            )

            # R11: Weekly Maximum Loss Limit
            if self.drawdown.weekly_drawdown_pct >= s.max_weekly_loss_pct:
                self.drawdown.auto_locked = True
                self.drawdown.lock_reason = "Weekly loss limit reached."
                return _reject(
                    _record(
                        "R11",
                        RuleStatus.BLOCKED,
                        f"{self.drawdown.weekly_drawdown_pct:.2f}%",
                        f"< {s.max_weekly_loss_pct:.2f}%",
                        "R11_WEEKLY_LOSS_LIMIT",
                        f"Weekly drawdown {self.drawdown.weekly_drawdown_pct:.2f}% "
                        f">= {s.max_weekly_loss_pct:.2f}%.",
                    )
                )
            _record(
                "R11",
                RuleStatus.PASS,
                f"{self.drawdown.weekly_drawdown_pct:.2f}%",
                f"< {s.max_weekly_loss_pct:.2f}%",
                "R11_PASS",
                "Weekly loss within limit.",
            )

            # R12: Total Maximum Account Drawdown
            if self.drawdown.total_drawdown_pct >= s.max_total_drawdown_pct:
                self.kill_switch.global_emergency_stop = True
                self.kill_switch.global_trading_enabled = False
                self.kill_switch.auto_triggered = True
                self.kill_switch.reason = (
                    f"R12 Total Drawdown {self.drawdown.total_drawdown_pct:.2f}% breached."
                )
                return _reject(
                    _record(
                        "R12",
                        RuleStatus.BLOCKED,
                        f"{self.drawdown.total_drawdown_pct:.2f}%",
                        f"< {s.max_total_drawdown_pct:.2f}%",
                        "R12_MAX_TOTAL_DRAWDOWN",
                        self.kill_switch.reason,
                    )
                )
            _record(
                "R12",
                RuleStatus.PASS,
                f"{self.drawdown.total_drawdown_pct:.2f}%",
                f"< {s.max_total_drawdown_pct:.2f}%",
                "R12_PASS",
                "Total drawdown within limit.",
            )

            # R13: Consecutive Loss Protection
            if acct.consecutive_losses >= s.max_consecutive_losses:
                return _reject(
                    _record(
                        "R13",
                        RuleStatus.BLOCKED,
                        str(acct.consecutive_losses),
                        f"< {s.max_consecutive_losses}",
                        "R13_CONSECUTIVE_LOSSES",
                        f"Consecutive losses {acct.consecutive_losses} "
                        f">= limit {s.max_consecutive_losses}.",
                    )
                )
            _record(
                "R13",
                RuleStatus.PASS,
                str(acct.consecutive_losses),
                f"< {s.max_consecutive_losses}",
                "R13_PASS",
                "Consecutive losses within limit.",
            )

            # R14: Daily Trade Count Limit
            d_trades = max(acct.daily_trades_count, self.drawdown.daily_trades_count)
            if d_trades >= s.max_daily_trades:
                return _reject(
                    _record(
                        "R14",
                        RuleStatus.BLOCKED,
                        str(d_trades),
                        f"< {s.max_daily_trades}",
                        "R14_DAILY_TRADE_LIMIT",
                        f"Daily trade count {d_trades} >= limit {s.max_daily_trades}.",
                    )
                )
            _record(
                "R14",
                RuleStatus.PASS,
                str(d_trades),
                f"< {s.max_daily_trades}",
                "R14_PASS",
                "Daily trade count within limit.",
            )

            # R15: Maximum Open Positions Limit
            n_open = len(acct.open_positions)
            if n_open >= s.max_open_positions:
                return _reject(
                    _record(
                        "R15",
                        RuleStatus.BLOCKED,
                        str(n_open),
                        f"< {s.max_open_positions}",
                        "R15_MAX_OPEN_POSITIONS",
                        f"Open positions {n_open} >= limit {s.max_open_positions}.",
                    )
                )
            _record(
                "R15",
                RuleStatus.PASS,
                str(n_open),
                f"< {s.max_open_positions}",
                "R15_PASS",
                "Open positions within limit.",
            )

            # R16: Maximum Simultaneous Trades per Symbol
            sym_open = sum(
                1
                for p in acct.open_positions
                if str(p.get("symbol", "")).upper() == req.symbol.upper()
            )
            if sym_open >= s.max_simultaneous_per_symbol:
                return _reject(
                    _record(
                        "R16",
                        RuleStatus.BLOCKED,
                        str(sym_open),
                        f"< {s.max_simultaneous_per_symbol}",
                        "R16_MAX_SYMBOL_TRADES",
                        f"Open trades for {req.symbol} ({sym_open}) "
                        f">= limit {s.max_simultaneous_per_symbol}.",
                    )
                )
            _record(
                "R16",
                RuleStatus.PASS,
                str(sym_open),
                f"< {s.max_simultaneous_per_symbol}",
                "R16_PASS",
                "Per-symbol trades within limit.",
            )

            # R17: Stop Loss Presence & Orientation
            d_up = req.direction.upper()
            entry_px = req.entry_price or (ask if d_up == "BUY" else bid)
            if req.stop_loss is None:
                return _reject(
                    _record(
                        "R17",
                        RuleStatus.BLOCKED,
                        "MISSING",
                        "REQUIRED",
                        "R17_MISSING_STOP_LOSS",
                        "Stop Loss is mandatory; unprotected orders are never approved.",
                    )
                )
            if (d_up == "BUY" and req.stop_loss >= entry_px) or (
                d_up == "SELL" and req.stop_loss <= entry_px
            ):
                return _reject(
                    _record(
                        "R17",
                        RuleStatus.BLOCKED,
                        f"SL={req.stop_loss}",
                        f"{'< entry' if d_up == 'BUY' else '> entry'}",
                        "R17_INVALID_SL_ORIENTATION",
                        f"Invalid SL orientation for {d_up} "
                        f"(entry={entry_px}, SL={req.stop_loss}).",
                    )
                )
            _record(
                "R17",
                RuleStatus.PASS,
                f"SL={req.stop_loss}",
                "VALID",
                "R17_PASS",
                "Stop Loss valid.",
            )

            # R18: Take Profit Orientation
            if req.take_profit is not None:
                if (d_up == "BUY" and req.take_profit <= entry_px) or (
                    d_up == "SELL" and req.take_profit >= entry_px
                ):
                    return _reject(
                        _record(
                            "R18",
                            RuleStatus.BLOCKED,
                            f"TP={req.take_profit}",
                            f"{'> entry' if d_up == 'BUY' else '< entry'}",
                            "R18_INVALID_TP_ORIENTATION",
                            f"Invalid TP orientation for {d_up} "
                            f"(entry={entry_px}, TP={req.take_profit}).",
                        )
                    )
            _record(
                "R18",
                RuleStatus.PASS,
                f"TP={req.take_profit}",
                "VALID",
                "R18_PASS",
                "Take Profit valid.",
            )

            # R19: Minimum Stop Distance & Risk/Reward
            sl_pips = abs(entry_px - req.stop_loss) / max(pip_sz, 1e-12)
            if sl_pips < s.min_stop_pips:
                return _reject(
                    _record(
                        "R19",
                        RuleStatus.BLOCKED,
                        f"{sl_pips:.1f} pips",
                        f">= {s.min_stop_pips:.1f} pips",
                        "R19_STOP_TOO_CLOSE",
                        f"Stop distance {sl_pips:.1f} pips < minimum {s.min_stop_pips:.1f} pips.",
                    )
                )
            if req.take_profit is not None:
                tp_pips = abs(req.take_profit - entry_px) / max(pip_sz, 1e-12)
                rr = tp_pips / max(sl_pips, 1e-9)
                if rr < s.min_risk_reward:
                    return _reject(
                        _record(
                            "R19",
                            RuleStatus.BLOCKED,
                            f"R:R {rr:.2f}",
                            f">= {s.min_risk_reward:.2f}",
                            "R19_LOW_RISK_REWARD",
                            f"Risk/Reward {rr:.2f} < minimum {s.min_risk_reward:.2f}.",
                        )
                    )
            _record(
                "R19",
                RuleStatus.PASS,
                f"{sl_pips:.1f} pips",
                f">= {s.min_stop_pips:.1f} pips",
                "R19_PASS",
                "Stop distance & R:R valid.",
            )

            # R20: Dynamic Position Sizing & Risk Cap
            eff_settings = s
            if req.max_risk_pct_override is not None:
                eff_settings = s.model_copy(
                    update={
                        "max_risk_per_trade_pct": min(
                            s.max_risk_per_trade_pct, float(req.max_risk_pct_override)
                        )
                    }
                )
            if is_exchange_venue:
                from app.execution.binance_signing import round_step_size
                from app.risk.models import PositionSizingResult

                risk_amt = (
                    float(eff_settings.fixed_monetary_risk)
                    if eff_settings.fixed_monetary_risk is not None
                    else acct.equity * (eff_settings.max_risk_per_trade_pct / 100.0)
                )
                sl_dist = abs(entry_px - req.stop_loss)
                min_q = float(spec.get("volume_min", 0.0) or 0.0)
                max_q = float(spec.get("volume_max", 1_000_000.0) or 1_000_000.0)
                step_q = float(spec.get("volume_step", 0.0) or 0.0)
                min_not = float(spec.get("min_notional", 0.0) or 0.0)
                raw_qty = (risk_amt / max(sl_dist, 1e-12))
                # Cap by available equity / leverage buying power
                max_buy_qty = (acct.free_margin * max(acct.leverage, 1)) / max(entry_px, 1e-12)
                qty_capped = min(raw_qty, max_q, max_buy_qty)
                if step_q > 0:
                    qty_capped = round_step_size(qty_capped, step_q)
                est_loss = qty_capped * sl_dist
                est_margin = (qty_capped * entry_px) / max(acct.leverage, 1)
                notes: list[str] = []
                if qty_capped <= 0 or (min_q > 0 and qty_capped < min_q):
                    notes.append(f"Sized qty {qty_capped} below exchange minQty {min_q} within risk budget ${risk_amt:.2f}.")
                if min_not > 0 and qty_capped * entry_px < min_not:
                    notes.append(f"Sized notional {qty_capped * entry_px:.2f} below minNotional {min_not:.2f}.")
                sizing = PositionSizingResult(
                    symbol=req.symbol,
                    account_currency=acct.currency,
                    equity=acct.equity,
                    risk_pct=eff_settings.max_risk_per_trade_pct,
                    risk_amount=round(risk_amt, 6),
                    entry_price=entry_px,
                    stop_loss=req.stop_loss,
                    stop_distance_pips=round(sl_dist / max(point_size, 1e-12), 2),
                    tick_size=float(spec.get("tick_size", point_size) or point_size),
                    tick_value=float(spec.get("tick_value", point_size) or point_size),
                    contract_size=1.0,
                    conversion_rate=1.0,
                    calculated_lots=qty_capped,
                    estimated_loss_at_sl=round(est_loss, 6),
                    estimated_margin=round(est_margin, 6),
                    notes=notes,
                )
                eff_min_check = max(min_q, 1e-12)
                if qty_capped < eff_min_check or (min_not > 0 and qty_capped * entry_px < min_not):
                    return _reject(
                        _record(
                            "R20",
                            RuleStatus.BLOCKED,
                            f"qty={qty_capped}",
                            f">= minQty {min_q}, minNotional {min_not}",
                            "R20_RISK_CAP_BELOW_MIN_LOT",
                            notes[0] if notes else "Exchange minimum order size exceeds risk budget.",
                        )
                    )
            else:
                sizing = self.sizer.calculate(
                    symbol=req.symbol,
                    equity=acct.equity,
                    entry_price=entry_px,
                    stop_loss=req.stop_loss,
                    spec=spec,
                    settings=eff_settings,
                    account_currency=acct.currency,
                    conversion_rate=req.conversion_rate,
                    leverage=acct.leverage,
                )
                if sizing.calculated_lots < 0.01:
                    return _reject(
                        _record(
                            "R20",
                            RuleStatus.BLOCKED,
                            f"{sizing.calculated_lots} lots",
                            ">= 0.01 lots within risk budget",
                            "R20_RISK_CAP_BELOW_MIN_LOT",
                            sizing.notes[0]
                            if sizing.notes
                            else "Minimum lot exceeds configured risk budget.",
                        )
                    )
            if (
                req.suggested_volume is not None
                and req.suggested_volume > 0
                and req.suggested_volume > sizing.calculated_lots * 1.02
            ):
                return _reject(
                    _record(
                        "R20",
                        RuleStatus.BLOCKED,
                        f"requested {req.suggested_volume}",
                        f"<= {sizing.calculated_lots} (risk ${sizing.risk_amount:.2f})",
                        "R20_SUGGESTED_VOLUME_EXCEEDS_RISK",
                        f"Requested volume {req.suggested_volume} exceeds max risk-compliant "
                        f"size {sizing.calculated_lots}.",
                    )
                )
            # Cross-check calculated SL monetary risk against MT5 order_calc_profit() when connected (MT5 only)
            mt5_svc = getattr(self.market_data, "mt5", None)
            if (
                not is_exchange_venue
                and mt5_svc is not None
                and getattr(mt5_svc, "is_connected", False)
                and hasattr(mt5_svc, "order_calc_profit")
                and hasattr(mt5_svc, "get_trade_constants")
            ):
                try:
                    consts = mt5_svc.get_trade_constants()
                    act = (
                        consts["ORDER_TYPE_BUY"]
                        if d_up == "BUY"
                        else consts["ORDER_TYPE_SELL"]
                    )
                    mt5_calc = mt5_svc.order_calc_profit(
                        act, req.symbol, sizing.calculated_lots, entry_px, req.stop_loss
                    )
                    if isinstance(mt5_calc, (int, float)):
                        mt5_risk = abs(float(mt5_calc))
                        if mt5_risk > sizing.risk_amount * 1.10:
                            return _reject(
                                _record(
                                    "R20",
                                    RuleStatus.BLOCKED,
                                    f"mt5_risk=${mt5_risk:.2f}",
                                    f"<= ${sizing.risk_amount * 1.10:.2f} (10% tol)",
                                    "R20_BROKER_RISK_MISMATCH",
                                    f"MT5 order_calc_profit() SL loss ${mt5_risk:.2f} exceeds "
                                    f"intended risk budget ${sizing.risk_amount:.2f} (>10% tolerance).",
                                )
                            )
                except Exception:
                    pass

            _record(
                "R20",
                RuleStatus.PASS,
                f"{sizing.calculated_lots} lots",
                f"risk <= {s.max_risk_per_trade_pct}%",
                "R20_PASS",
                "Position size calculated.",
            )

            # R21: Margin Availability & Utilization Cap
            if sizing.estimated_margin > acct.free_margin:
                return _reject(
                    _record(
                        "R21",
                        RuleStatus.BLOCKED,
                        f"need ${sizing.estimated_margin:.2f}",
                        f"free ${acct.free_margin:.2f}",
                        "R21_INSUFFICIENT_MARGIN",
                        "Insufficient free margin for calculated position size.",
                    )
                )
            proj_util = (
                (acct.used_margin + sizing.estimated_margin) / max(acct.equity, 1e-6)
            ) * 100.0
            if proj_util > s.max_margin_utilization_pct:
                return _reject(
                    _record(
                        "R21",
                        RuleStatus.BLOCKED,
                        f"{proj_util:.1f}%",
                        f"<= {s.max_margin_utilization_pct:.1f}%",
                        "R21_MARGIN_UTILIZATION_CAP",
                        f"Projected margin utilization {proj_util:.1f}% "
                        f"> {s.max_margin_utilization_pct:.1f}%.",
                    )
                )
            _record(
                "R21",
                RuleStatus.PASS,
                f"{proj_util:.1f}%",
                f"<= {s.max_margin_utilization_pct:.1f}%",
                "R21_PASS",
                "Margin available.",
            )

            # R22-R24: Portfolio, Currency & Crypto Exposure Caps
            exp = self.exposure_agg.compute(
                acct,
                proposed_symbol=req.symbol,
                proposed_direction=d_up,
                proposed_margin=sizing.estimated_margin,
            )
            if exp.total_exposure_pct > s.max_total_exposure_pct:
                return _reject(
                    _record(
                        "R22",
                        RuleStatus.BLOCKED,
                        f"{exp.total_exposure_pct:.1f}%",
                        f"<= {s.max_total_exposure_pct:.1f}%",
                        "R22_MAX_TOTAL_EXPOSURE",
                        f"Total portfolio exposure {exp.total_exposure_pct:.1f}% "
                        f"> {s.max_total_exposure_pct:.1f}%.",
                    )
                )
            _record(
                "R22",
                RuleStatus.PASS,
                f"{exp.total_exposure_pct:.1f}%",
                f"<= {s.max_total_exposure_pct:.1f}%",
                "R22_PASS",
                "Total exposure within limit.",
            )

            base_c, quote_c, is_crypto = _extract_legs(req.symbol)
            max_curr_gross = max(
                exp.currency_gross_exposure.get(base_c, 0.0),
                exp.currency_gross_exposure.get(quote_c, 0.0),
            )
            if not is_crypto and max_curr_gross > s.max_currency_exposure_pct:
                return _reject(
                    _record(
                        "R23",
                        RuleStatus.BLOCKED,
                        f"{max_curr_gross:.1f}%",
                        f"<= {s.max_currency_exposure_pct:.1f}%",
                        "R23_CORRELATED_CURRENCY_CAP",
                        f"Currency exposure ({base_c}/{quote_c}) {max_curr_gross:.1f}% "
                        f"> {s.max_currency_exposure_pct:.1f}%.",
                    )
                )
            _record(
                "R23",
                RuleStatus.PASS,
                f"{max_curr_gross:.1f}%",
                f"<= {s.max_currency_exposure_pct:.1f}%",
                "R23_PASS",
                "Currency exposure within limit.",
            )

            if is_crypto and exp.crypto_exposure_pct > s.max_crypto_exposure_pct:
                return _reject(
                    _record(
                        "R24",
                        RuleStatus.BLOCKED,
                        f"{exp.crypto_exposure_pct:.1f}%",
                        f"<= {s.max_crypto_exposure_pct:.1f}%",
                        "R24_CRYPTO_EXPOSURE_CAP",
                        f"Crypto exposure {exp.crypto_exposure_pct:.1f}% "
                        f"> {s.max_crypto_exposure_pct:.1f}%.",
                    )
                )
            _record(
                "R24",
                RuleStatus.PASS,
                f"{exp.crypto_exposure_pct:.1f}%",
                f"<= {s.max_crypto_exposure_pct:.1f}%",
                "R24_PASS",
                "Crypto exposure within limit.",
            )

            # R25: API / Data / System Integrity Fail-Closed Check
            if req.validation_status != "VALID" or req.data_quality < s.min_data_quality:
                return _reject(
                    _record(
                        "R25",
                        RuleStatus.BLOCKED,
                        f"{req.validation_status} (q={req.data_quality})",
                        f"VALID (q>={s.min_data_quality})",
                        "R25_INTENT_INTEGRITY_FAILED",
                        "TradeIntent validation_status or data_quality failed minimum threshold.",
                    )
                )
            _record(
                "R25", RuleStatus.PASS, "VALID", "VALID", "R25_PASS", "All 25 risk rules passed."
            )

            # Optional Money-Based SL/TP Override & Broker Constraint Validation
            final_sl = round(req.stop_loss, 6)
            final_tp = round(req.take_profit, 6) if req.take_profit is not None else None
            money_quote_dict: dict[str, Any] | None = None

            if self.money_calc.is_applicable(self.money_settings, req.strategy_id, req.symbol):
                mm_quote = self.money_calc.calculate_quote(
                    symbol=req.symbol,
                    direction=d_up,
                    volume=sizing.calculated_lots,
                    entry_price=entry_px,
                    tp_amount=(
                        self.money_settings.take_profit_amount
                        if self.money_settings.enable_money_tp
                        else None
                    ),
                    sl_amount=(
                        self.money_settings.stop_loss_amount
                        if self.money_settings.enable_money_sl
                        else None
                    ),
                    account_currency=acct.currency or self.money_settings.account_currency,
                    commission_per_lot=self.money_settings.estimated_commission_per_lot,
                    conversion_rate=req.conversion_rate,
                )
                if not mm_quote.broker_valid and self.money_settings.reject_on_broker_mismatch:
                    return _reject(
                        _record(
                            "R18",
                            RuleStatus.BLOCKED,
                            "; ".join(mm_quote.validation_errors),
                            "Broker-valid money SL/TP",
                            "MONEY_SLTP_BROKER_CONSTRAINT",
                            "Money-based SL/TP violated broker constraints; trade rejected.",
                        )
                    )
                if mm_quote.calculated_sl_price is not None:
                    final_sl = mm_quote.calculated_sl_price
                if mm_quote.calculated_tp_price is not None:
                    final_tp = mm_quote.calculated_tp_price
                money_quote_dict = mm_quote.model_dump()

            # Issue HMAC-signed ApprovedOrder
            now = datetime.now(UTC)
            exp_ts = (now + timedelta(seconds=s.approval_ttl_seconds)).isoformat()
            approval_id = f"apv_{uuid.uuid4().hex[:12]}"
            order = ApprovedOrder(
                approval_id=approval_id,
                trade_intent_id=req.trade_intent_id,
                account_context=req.account_context.upper(),
                account_id=acct.account_id,
                symbol=req.symbol,
                asset_class=req.asset_class,
                direction=d_up,
                order_type="MARKET_BUY" if d_up == "BUY" else "MARKET_SELL",
                approved_volume=sizing.calculated_lots,
                entry_price=round(entry_px, 6),
                stop_loss=final_sl,
                take_profit=final_tp,
                max_permitted_risk=sizing.estimated_loss_at_sl,
                risk_calculation=sizing,
                strategy_id=req.strategy_id,
                strategy_version=req.strategy_version,
                idempotency_key=idem_key,
                approved_at_utc=now.isoformat(),
                expires_at_utc=exp_ts,
                signature_token="",
                active_risk_mode=self.money_settings.active_risk_mode.value,
                money_management=money_quote_dict,
                decision_provenance=req.decision_provenance,
            )
            order.signature_token = self._sign_payload(self._canonical_order_str(order))
            self.approvals[approval_id] = order
            self.seen_idempotency_keys.add(idem_key)
            self.drawdown.daily_trades_count += 1
            try:
                self.sqlite.append_risk_approval(order.model_dump())
            except Exception:
                pass
            self._persist_state()
            self._audit(
                "RISK_APPROVED",
                {"approval_id": approval_id, "symbol": req.symbol, "lots": order.approved_volume},
            )

            return RiskValidationResponse(
                approved=True,
                approved_order=order,
                rule_evaluations=evals,
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
            )

    def get_overview(self) -> dict[str, Any]:
        snap = self._get_account_snapshot(RiskValidationRequest(trade_intent_id="overview_probe"))
        exp = self.exposure_agg.compute(snap) if snap else ExposureSummary(account_context="PAPER")
        apv_count = len(self.approvals)
        rej_count = len(self.rejections)
        try:
            conn = self.sqlite._connect()
            try:
                r1 = conn.execute("SELECT COUNT(*) FROM m18_approvals;").fetchone()
                r2 = conn.execute("SELECT COUNT(*) FROM m18_rejections;").fetchone()
                if r1 is not None:
                    apv_count = max(apv_count, int(r1[0]))
                if r2 is not None:
                    rej_count = max(rej_count, int(r2[0]))
            finally:
                conn.close()
        except Exception:
            pass
        return {
            "engine_status": "EMERGENCY_STOP"
            if self.kill_switch.global_emergency_stop
            else "ACTIVE",
            "live_trading_enabled": False,
            "kill_switch": self.kill_switch.model_dump(),
            "drawdown": self.drawdown.model_dump(),
            "exposure": exp.model_dump(),
            "account": snap.model_dump() if snap else None,
            "settings": self.settings.model_dump(),
            "money_management": self.money_settings.model_dump(),
            "approvals_count": apv_count,
            "rejections_count": rej_count,
            "approvals_count_in_memory": len(self.approvals),
            "rejections_count_in_memory": len(self.rejections),
            "rules_count": len(self.rule_states),
        }
