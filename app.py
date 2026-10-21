"""Flask API for NSE forecasts, model metadata, and held-out evaluation."""

import json
import os
from datetime import timedelta

import numpy as np
import pandas as pd
import yfinance as yf
from flask import Flask, jsonify, request
from flask_cors import CORS

from features.technical_indicators import add_technical_indicators
from features.nse_history import NSE_INDEX_NAMES, download_nse_history
from interface.evaluate import run_backtest
from interface.predict import RetrainingRequiredError, predict_next_day
from interface.predict_config import BASE_MODEL_DIR, INDEX_CONFIG, METADATA_FILENAME
from training.config import (
    ARTIFACT_VERSION,
    INPUT_SCALER_FILENAME,
    MODEL_FILENAME,
    TARGET_SCALER_FILENAME,
)
from utils.market_calendar import (
    CalendarUnavailableError,
    latest_completed_session,
    market_is_open,
    market_status,
    next_trading_session,
)


app = Flask(__name__)
CORS(app)


def _index_arg():
    index_name = request.args.get("index", "nifty50")
    if index_name not in INDEX_CONFIG:
        raise ValueError("Invalid index")
    return index_name


def _days_arg(default, maximum):
    try:
        days = int(request.args.get("days", default))
    except ValueError as exc:
        raise ValueError("days must be an integer") from exc
    if not 1 <= days <= maximum:
        raise ValueError(f"days must be between 1 and {maximum}")
    return days


@app.route("/api/config", methods=["GET"])
def get_config():
    return jsonify({"indexes": INDEX_CONFIG})


def _historical_prices(ticker, days, completed):
    end = completed + timedelta(days=1)
    display_start = end - timedelta(days=days)
    # Indicators need pre-display price bars for their rolling windows.
    df = yf.download(
        ticker,
        start=display_start - timedelta(days=320),
        end=end,
        progress=False,
    )
    if len(df) < 200 and ticker in NSE_INDEX_NAMES:
        df = download_nse_history(ticker, display_start - timedelta(days=320), end)
    if df.empty:
        raise RuntimeError(f"No historical price data for {ticker}")
    if isinstance(df.columns, pd.MultiIndex):
        df = df.xs(ticker, axis=1, level=1)
    df = add_technical_indicators(df.dropna())
    df = df.loc[df.index.date >= display_start]
    df = df.replace([np.inf, -np.inf], np.nan)
    df.index = df.index.strftime("%Y-%m-%d")
    df.index.name = "time"
    return df.astype(object).where(pd.notna(df), None).reset_index().to_dict(orient="records")


@app.route("/api/forecast", methods=["GET"])
def get_forecast():
    try:
        index_name = _index_arg()
        days = _days_arg(365, 1095)
        completed = latest_completed_session()
        forecast_day = next_trading_session(completed)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except CalendarUnavailableError as exc:
        return jsonify({"error": str(exc)}), 503

    ticker = INDEX_CONFIG[index_name]["ticker"]
    prediction, forecast_error, model_status = None, None, "ready"
    try:
        prediction = predict_next_day(index_name)
    except RetrainingRequiredError as exc:
        forecast_error, model_status = str(exc), "retrain_required"
    except (OSError, ValueError, RuntimeError, KeyError, ImportError) as exc:
        forecast_error, model_status = str(exc), "unavailable"

    historical, historical_error = [], None
    try:
        historical = _historical_prices(ticker, days, completed)
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        historical_error = str(exc)

    return jsonify({
        "ticker": ticker,
        "prediction": prediction,
        "prediction_day": prediction["prediction_day"] if prediction else forecast_day.isoformat(),
        "forecast_error": forecast_error,
        "model_status": model_status,
        "historical": historical,
        "historical_error": historical_error,
        "last_data_date": historical[-1]["time"] if historical else None,
        "market_open": market_is_open(),
        "market_status": market_status(),
    })


@app.route("/api/evaluation", methods=["GET"])
def get_evaluation():
    try:
        index_name = _index_arg()
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    path = os.path.join(BASE_MODEL_DIR, index_name, METADATA_FILENAME)
    if not os.path.exists(path):
        return jsonify({"error": "Model metadata not found"}), 404
    with open(path, encoding="utf-8") as source:
        metadata = json.load(source)
    if metadata.get("artifact_version") != ARTIFACT_VERSION:
        metadata["status"] = "retrain_required"
    elif all(
        os.path.exists(os.path.join(BASE_MODEL_DIR, index_name, name))
        for name in (MODEL_FILENAME, INPUT_SCALER_FILENAME, TARGET_SCALER_FILENAME)
    ):
        metadata["status"] = "ready"
    else:
        metadata["status"] = "unavailable"
    return jsonify(metadata)


@app.route("/api/backtest", methods=["GET"])
def get_backtest():
    try:
        result = run_backtest(_index_arg(), eval_days=_days_arg(30, 250))
        return jsonify(result)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except RetrainingRequiredError as exc:
        return jsonify({"error": str(exc), "status": "retrain_required"}), 409
    except (OSError, RuntimeError, KeyError, ImportError) as exc:
        return jsonify({"error": str(exc)}), 503


if __name__ == "__main__":
    app.run(port=5000, debug=True)
