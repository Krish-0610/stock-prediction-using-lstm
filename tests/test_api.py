"""API responses must expose unavailable legacy models without fake prices."""

import unittest
from datetime import date
from unittest import mock

try:
    from app import app
    from interface.predict import RetrainingRequiredError
except ImportError:
    app = None


@unittest.skipIf(app is None, "Flask/yfinance API dependencies are not installed")
class ApiTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_legacy_model_has_no_price_prediction(self):
        with mock.patch("app.latest_completed_session", return_value=date(2026, 10, 19)), \
             mock.patch("app._historical_prices", return_value=[{"time": "2026-10-19", "Close": 100}]), \
             mock.patch("app.predict_next_day", side_effect=RetrainingRequiredError("retrain this index")), \
             mock.patch("app.market_is_open", return_value=False), \
             mock.patch("app.market_status", return_value="closed"):
            response = self.client.get("/api/forecast?index=nifty50&days=365")
        self.assertEqual(response.status_code, 200)
        body = response.get_json()
        self.assertIsNone(body["prediction"])
        self.assertEqual(body["model_status"], "retrain_required")
        self.assertEqual(body["prediction_day"], "2026-10-21")
        self.assertIn("retrain", body["forecast_error"])

    def test_evaluation_marks_old_artifacts(self):
        with mock.patch("app.os.path.exists", return_value=True), \
             mock.patch("builtins.open", mock.mock_open(read_data='{"features": ["Close"]}')):
            response = self.client.get("/api/evaluation?index=nifty50")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["status"], "retrain_required")

    def test_invalid_index_is_rejected(self):
        response = self.client.get("/api/evaluation?index=../nifty50")
        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()
