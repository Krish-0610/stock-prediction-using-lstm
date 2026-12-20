"""Regression checks for session alignment, flags, and honest evaluation."""

import sys
import types
import unittest
from datetime import date, datetime
from unittest import mock

import numpy as np
import pandas as pd

from features.flags import build_flag_dataframe, fetch_returns
from features.nse_history import download_nse_history
from features.pipeline import build_features, model_feature_columns
from interface.evaluate import run_backtest
from interface.predict import RetrainingRequiredError, load_artifacts, predict_next_day
from training.metrics import compare_forecasts
from training.prepare_data import prepare_data
from utils.market_calendar import (
    CalendarUnavailableError,
    IST,
    latest_completed_session,
    market_is_open,
    market_status,
    next_trading_session,
)


class PreparationTests(unittest.TestCase):
    def test_train_and_first_holdout_target_follow_input_window(self):
        dates = pd.bdate_range("2026-01-01", periods=40)
        close = 100 * np.exp(np.cumsum(np.arange(1, 41) / 1000))
        frame = pd.DataFrame({"Close": close, "Open": close * 0.999}, index=dates)
        original = frame.copy()
        x_train, y_train, x_test, y_test, x_scaler, y_scaler = prepare_data(
            frame, ["Close", "Open"], ["y_close", "y_open"], time_step=3,
            split_ratio=0.6,
        )
        split = int((len(frame) - 1) * 0.6)
        self.assertTrue(frame.equals(original), "Preparation must leave source prices untouched")
        np.testing.assert_allclose(
            x_scaler.inverse_transform(x_train[0])[:, 0], close[1:4]
        )
        self.assertAlmostEqual(
            y_scaler.inverse_transform(y_train[:1])[0, 0],
            np.log(close[4] / close[3]),
        )
        np.testing.assert_allclose(
            x_scaler.inverse_transform(x_test[0])[-1, 0], close[split]
        )
        self.assertAlmostEqual(
            y_scaler.inverse_transform(y_test[:1])[0, 0],
            np.log(close[split + 1] / close[split]),
        )
        self.assertAlmostEqual(x_scaler.data_max_[0], close[split])

    def test_holdout_metrics_compare_prices_on_the_same_dates(self):
        class IdentityScaler:
            def inverse_transform(self, values):
                return values

        class ExactModel:
            def predict(self, values, verbose=0):
                return np.tile([0.02, 0.01], (len(values), 1))

        scores = compare_forecasts(
            ExactModel(),
            np.ones((6, 3, 2)),
            np.tile([0.01, 0.005], (6, 1)),
            np.ones((2, 3, 2)),
            np.tile([0.02, 0.01], (2, 1)),
            IdentityScaler(),
            np.array([100.0, 110.0]),
        )
        self.assertEqual(scores["lstm"]["close"]["mae"], 0)
        self.assertGreater(scores["persistence"]["close"]["mae"], 0)
        self.assertEqual(scores["lstm"]["directional_accuracy_pct"], 100)


class FeatureTests(unittest.TestCase):
    def test_nse_history_parses_ohlc_with_exclusive_end_date(self):
        class Response:
            def raise_for_status(self):
                pass

            def json(self):
                return [
                    {"HistoricalDate": "05 Jan 2026", "OPEN": "105", "HIGH": "106", "LOW": "104", "CLOSE": "105"},
                    {"HistoricalDate": "02 Jan 2026", "OPEN": "100", "HIGH": "102", "LOW": "99", "CLOSE": "101"},
                ]

        class Session:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            def post(self, *args, **kwargs):
                self.cinfo = kwargs["json"]["cinfo"]
                return Response()

        session = Session()
        with mock.patch("features.nse_history.requests.Session", return_value=session):
            prices = download_nse_history("^CNXAUTO", "2026-01-02", "2026-01-05")
        self.assertEqual(len(prices), 1)
        self.assertEqual(prices.iloc[0][("Close", "^CNXAUTO")], 101)
        self.assertEqual(prices.iloc[0][("Volume", "^CNXAUTO")], 0)
        self.assertIn("04 Jan 2026", session.cinfo)

    def test_short_market_feed_is_rejected_before_feature_construction(self):
        fake_yf = types.SimpleNamespace(
            download=lambda *args, **kwargs: pd.DataFrame(
                {"Close": [100, 101, 102]}, index=pd.bdate_range("2026-10-15", periods=3)
            )
        )
        with mock.patch.dict(sys.modules, {"yfinance": fake_yf}), \
             mock.patch("features.pipeline.download_nse_history", return_value=fake_yf.download()) as official:
            with self.assertRaisesRegex(ValueError, "only 3 daily bars"):
                build_features("^CNXAUTO", "2016-10-20", "2026-10-21")
        official.assert_called_once()

    def test_event_returns_are_mapped_by_ticker_not_download_order(self):
        dates = pd.to_datetime(["2026-01-01", "2026-01-02"])
        prices = pd.DataFrame(
            {"CL=F": [100, 105], "^GSPC": [100, 97]}, index=dates
        )
        fake_yf = types.SimpleNamespace(download=lambda *args, **kwargs: {"Close": prices})
        with mock.patch.dict(sys.modules, {"yfinance": fake_yf}):
            returns = fetch_returns("2026-01-01", "2026-01-03")
            flags = build_flag_dataframe(dates)
        self.assertAlmostEqual(returns.iloc[-1]["spx_ret"], -0.03)
        self.assertAlmostEqual(returns.iloc[-1]["crude_ret"], 0.05)
        self.assertEqual(flags.iloc[-1]["global_crash_flag"], 1)
        self.assertEqual(flags.iloc[-1]["oil_shock_flag"], 1)

    def test_macro_values_lag_after_alignment_to_nse_sessions(self):
        prices = self._synthetic_prices()
        dates = prices.index
        macro = pd.DataFrame({"sp500_ret_^GSPC": np.arange(len(dates)) / 1000}, index=dates)
        flags = pd.DataFrame({"fed_policy_flag": 0}, index=dates)
        flags.loc[dates[-2], "fed_policy_flag"] = 1
        result = self._build_with_fake_sources(prices, macro, flags)
        self.assertAlmostEqual(result.loc[dates[-1], "sp500_ret_^GSPC"], macro.iloc[-2, 0])
        self.assertAlmostEqual(result.loc[dates[-2], "sp500_ret_^GSPC"], macro.iloc[-3, 0])
        self.assertEqual(result.loc[dates[-1], "fed_policy_flag"], 1)
        self.assertEqual(result.loc[dates[-2], "fed_policy_flag"], 0)

    def _build_with_fake_sources(self, prices, macro, flags, ticker="^NSEI"):
        fake_yf = types.SimpleNamespace(download=lambda *args, **kwargs: prices)
        with mock.patch.dict(sys.modules, {"yfinance": fake_yf}), \
             mock.patch("features.pipeline.MIN_PRICE_BARS", 1), \
             mock.patch("features.pipeline.get_macro_features", return_value=macro), \
             mock.patch("features.pipeline.build_flag_dataframe", return_value=flags):
            return build_features(ticker, prices.index[0], prices.index[-1])

    def _synthetic_prices(self, scale=1.0, periods=260, ticker="^NSEI"):
        dates = pd.bdate_range("2025-01-01", periods=periods)
        close = scale * 100 * np.exp(np.cumsum(0.01 * np.sin(np.arange(periods))))
        columns = pd.MultiIndex.from_product([["Close", "High", "Low", "Open", "Volume"], [ticker]])
        values = np.column_stack([close, close * 1.01, close * 0.99, close * 0.998, np.zeros(periods)])
        return pd.DataFrame(values, index=dates, columns=columns)

    def test_session_with_a_missing_foreign_return_is_kept(self):
        # A US holiday leaves NaN for US tickers on an NSE session.
        prices = self._synthetic_prices()
        dates = prices.index
        macro = pd.DataFrame(
            {"sp500_ret_^GSPC": 0.01, "usd_inr_ret_USDINR=X": 0.001}, index=dates
        )
        macro.loc[dates[-2], "sp500_ret_^GSPC"] = np.nan
        flags = pd.DataFrame({"fed_policy_flag": 0}, index=dates)
        result = self._build_with_fake_sources(prices, macro, flags)
        self.assertTrue(result.index.equals(dates[dates >= result.index[0]]))
        self.assertEqual(result.loc[dates[-1], "sp500_ret_^GSPC"], 0.0)

    def test_model_features_do_not_depend_on_price_level(self):
        flags_for = lambda idx: pd.DataFrame({"fed_policy_flag": 0}, index=idx)
        macro_for = lambda idx: pd.DataFrame({"sp500_ret_^GSPC": 0.01}, index=idx)
        low = self._synthetic_prices(scale=1.0)
        high = self._synthetic_prices(scale=3.0)
        a = self._build_with_fake_sources(low, macro_for(low.index), flags_for(low.index))
        b = self._build_with_fake_sources(high, macro_for(high.index), flags_for(high.index))
        columns = model_feature_columns(a)
        self.assertIn("MA200_rel", columns)
        self.assertNotIn("Close", columns)
        pd.testing.assert_frame_equal(a[columns], b[columns], rtol=1e-9)


class CalendarTests(unittest.TestCase):
    def test_weekend_and_nse_holiday(self):
        self.assertEqual(next_trading_session(date(2026, 10, 16)), date(2026, 10, 19))
        self.assertEqual(next_trading_session(date(2026, 10, 19)), date(2026, 10, 21))
        self.assertEqual(next_trading_session(date(2026, 11, 6)), date(2026, 11, 8))
        self.assertEqual(
            market_status(datetime(2026, 11, 8, 12, 0, tzinfo=IST)),
            "special_session_schedule_unavailable",
        )

    def test_only_completed_sessions_are_used(self):
        self.assertEqual(
            latest_completed_session(datetime(2026, 10, 19, 14, 0, tzinfo=IST)),
            date(2026, 10, 16),
        )
        self.assertEqual(
            latest_completed_session(datetime(2026, 10, 19, 16, 0, tzinfo=IST)),
            date(2026, 10, 19),
        )
        self.assertFalse(market_is_open(datetime(2026, 10, 20, 11, 0, tzinfo=IST)))

    def test_missing_year_is_explicit(self):
        with self.assertRaises(CalendarUnavailableError):
            next_trading_session(date(2026, 12, 31))


class ArtifactAndBacktestTests(unittest.TestCase):
    def test_legacy_artifact_is_rejected_before_loading_weights(self):
        with mock.patch("builtins.open", mock.mock_open(read_data='{"features": ["Close"]}')):
            with self.assertRaisesRegex(RetrainingRequiredError, "retrain"):
                load_artifacts("nifty50")

    def test_backtest_uses_only_saved_holdout_period(self):
        dates = pd.bdate_range("2026-02-02", periods=20)
        frame = pd.DataFrame(
            {"Close": np.arange(100, 120, dtype=float), "Open": np.arange(99, 119, dtype=float)},
            index=dates,
        )
        metadata = {
            "features": ["Close", "Open"],
            "time_step": 3,
            "test_start": dates[10].date().isoformat(),
            "test_end": dates[14].date().isoformat(),
            "trained_on": "2026-02-01T00:00:00+00:00",
            "holdout_metrics": {"lstm": {}},
        }

        class IdentityScaler:
            def transform(self, values):
                return values

            def inverse_transform(self, values):
                return values

        class ZeroReturnModel:
            def predict(self, values, verbose=0):
                return np.zeros((len(values), 2))

        artifacts = (ZeroReturnModel(), IdentityScaler(), IdentityScaler(), metadata)
        with mock.patch("interface.evaluate.load_artifacts", return_value=artifacts), \
             mock.patch("interface.evaluate.build_features", return_value=frame):
            report = run_backtest("nifty50", eval_days=3)
        self.assertEqual(
            [row["date"] for row in report["results"]],
            [day.date().isoformat() for day in dates[12:15]],
        )
        self.assertEqual(report["holdout_end"], dates[14].date().isoformat())
        self.assertEqual(report["summary"]["total_predictions"], 3)

    def test_implausible_forecast_is_not_served(self):
        dates = pd.bdate_range("2026-10-05", "2026-10-19")
        frame = pd.DataFrame({"Close": 28436.25, "Open": 28400.0}, index=dates)
        metadata = {
            "features": ["Close", "Open"], "time_step": 3,
            "trained_on": "2026-10-20T00:00:00+00:00", "holdout_metrics": {},
        }

        class IdentityScaler:
            def transform(self, values):
                return np.asarray(values)

            def inverse_transform(self, values):
                return values

        class CrashModel:  # the -13% NIFTY AUTO forecast seen in the API
            def predict(self, values, verbose=0):
                return np.array([[np.log(24704 / 28436.25), np.log(25070 / 28436.25)]])

        artifacts = (CrashModel(), IdentityScaler(), IdentityScaler(), metadata)
        now = datetime(2026, 10, 19, 16, 0, tzinfo=IST)
        with mock.patch("interface.predict.load_artifacts", return_value=artifacts), \
             mock.patch("interface.predict.build_features", return_value=frame):
            with self.assertRaisesRegex(RuntimeError, "implausible"):
                predict_next_day("niftyauto", now)


if __name__ == "__main__":
    unittest.main()
