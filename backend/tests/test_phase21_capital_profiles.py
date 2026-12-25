"""TEST_FIXTURE: no credentials, orders, or production data."""

from types import SimpleNamespace
import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.api.capital_routes import router


class FixtureStore:
    def __init__(self):
        self.records = {}

    def save_capital_profile(self, venue, payload):
        self.records[venue] = payload

    def load_capital_profile(self, venue):
        return self.records.get(venue)


class CapitalProfileTests(unittest.TestCase):
    def setUp(self):
        self.store = FixtureStore()
        self.services = SimpleNamespace(
            sqlite=self.store,
            risk_engine=SimpleNamespace(settings=SimpleNamespace(
                max_risk_per_trade_pct=1, max_daily_loss_pct=3, max_weekly_loss_pct=7,
                max_open_positions=10, fixed_monetary_risk=None,
            )),
            risk_authority=SimpleNamespace(config=SimpleNamespace(
                max_risk_per_trade_pct=0.4, max_daily_loss_pct=2, max_daily_risk_budget_pct=1.2,
                max_open_risk_pct=1.5, max_open_positions=3,
            )),
            mt5=SimpleNamespace(get_account_info=lambda: None),
        )
        app = FastAPI()
        app.state.services = self.services
        app.include_router(router)
        self.client = TestClient(app)
        self.path = "/api/v1/capital/BINANCE_FUTURES/profile"
        self.payload = dict(currency="USDT", balance="1000", equity="900",
                            available_margin="500", risk_per_trade_pct="1",
                            daily_loss_pct="3", weekly_loss_pct="7",
                            portfolio_risk_pct="2", max_open_positions=5,
                            max_leverage=2)

    def test_no_profile_and_venue_isolation(self):
        self.assertEqual(self.client.get(self.path).json()["status"], "PROFILE_REQUIRED")
        response = self.client.put(self.path, json=self.payload)
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual(data["risk_budget"], "3.60000000")
        self.assertEqual(data["effective_limits"]["max_open_positions"], "3")
        self.assertFalse(data["execution_allowed"])
        self.assertEqual(self.client.get(self.path).json(), data)
        self.assertEqual(self.client.get("/api/v1/capital/MT5/profile").json()["status"], "PROFILE_REQUIRED")
        self.assertEqual(self.services.risk_authority.config.max_risk_per_trade_pct, 0.4)

    def test_invalid_inputs_rejected_without_mutation(self):
        for patch in ({"balance": "NaN"}, {"equity": "-1"}, {"available_margin": "901"},
                      {"daily_loss_pct": "8"}, {"risk_per_trade_pct": "4"},
                      {"execution_allowed": True}):
            response = self.client.put(self.path, json={**self.payload, **patch})
            self.assertEqual(response.status_code, 422, response.text)
        self.assertFalse(self.store.records)

    def test_broker_unavailable_and_manual_separate(self):
        self.client.put("/api/v1/capital/MT5/profile", json=self.payload)
        result = self.client.get("/api/v1/capital/MT5/broker").json()
        self.assertEqual(result["status"], "UNAVAILABLE")
        self.assertNotIn("balance", result)
        self.services.mt5.get_account_info = lambda: dict(
            balance=400, equity=400, margin_free=390, margin=10,
            currency="USD", trade_mode="DEMO", login=123456)
        result = self.client.get("/api/v1/capital/MT5/broker").json()
        self.assertEqual(result["balance"], 400)
        self.assertEqual(result["environment"], "DEMO")
        self.assertNotIn("login", result)
        self.assertFalse(result["execution_allowed"])
        self.assertEqual(self.client.get("/api/v1/capital/MT5/profile").json()["profile"]["balance"], "1000")

    def test_fixed_risk_and_missing_authority_fail_closed(self):
        self.services.risk_engine.settings.fixed_monetary_risk = 20
        data = self.client.put(self.path, json=self.payload).json()
        self.assertIsNone(data["risk_budget"])
        self.services.risk_authority = None
        self.assertEqual(self.client.get(self.path).json()["status"], "RISK_LIMITS_UNAVAILABLE")

    def test_zero_equity_no_capital(self):
        data = self.client.put(self.path, json={**self.payload, "equity": "0", "available_margin": "0"}).json()
        self.assertEqual(data["status"], "NO_AVAILABLE_CAPITAL")
        self.assertEqual(data["risk_budget"], "0.00000000")


if __name__ == "__main__":
    unittest.main()
