"""Forecast the session after the latest completed NSE price bar."""

import argparse
import json
import os

import joblib
import numpy as np

from features.pipeline import build_features
from interface.predict_config import (
    BASE_MODEL_DIR,
    INDEX_CONFIG,
    INPUT_SCALER_FILENAME,
    METADATA_FILENAME,
    MODEL_FILENAME,
    TARGET_SCALER_FILENAME,
    get_fetch_window,
)
from training.config import ARTIFACT_VERSION
from utils.market_calendar import latest_completed_session, next_trading_session


# A next-session index move beyond this is treated as a model failure, not a
# forecast. NIFTY 50 has moved more than 5% in a day only in rare crashes.
MAX_FORECAST_MOVE = 0.05


class RetrainingRequiredError(RuntimeError):
    pass


def load_artifacts(index_name):
    if index_name not in INDEX_CONFIG:
        raise ValueError(f"Unknown index: {index_name}")
    model_dir = os.path.join(BASE_MODEL_DIR, index_name)
    with open(os.path.join(model_dir, METADATA_FILENAME), encoding="utf-8") as source:
        metadata = json.load(source)
    if metadata.get("artifact_version") != ARTIFACT_VERSION:
        raise RetrainingRequiredError(
            f"{index_name} was trained with an older target/feature pipeline; retrain this index"
        )

    from keras.models import load_model

    model = load_model(os.path.join(model_dir, MODEL_FILENAME))
    input_scaler = joblib.load(os.path.join(model_dir, INPUT_SCALER_FILENAME))
    target_scaler = joblib.load(os.path.join(model_dir, TARGET_SCALER_FILENAME))
    return model, input_scaler, target_scaler, metadata


def predict_next_day(index_name, now=None):
    model, input_scaler, target_scaler, metadata = load_artifacts(index_name)
    ticker = INDEX_CONFIG[index_name]["ticker"]
    start, end = get_fetch_window(now)
    df = build_features(ticker, start, end)

    completed = latest_completed_session(now)
    data_date = df.index[-1].date()
    if data_date != completed:
        raise RuntimeError(
            f"Price data is stale: latest bar {data_date}, expected {completed}"
        )

    lookback = metadata["time_step"]
    if len(df) < lookback:
        raise RuntimeError(f"Only {len(df)} feature rows; need {lookback}")
    missing = set(metadata["features"]) - set(df.columns)
    if missing:
        raise RuntimeError(f"Missing inference features: {sorted(missing)}")

    latest_close = float(df["Close"].iloc[-1])
    x_scaled = input_scaler.transform(df[metadata["features"]])
    x = x_scaled[-lookback:].reshape(1, lookback, len(metadata["features"]))
    if not np.isfinite(x).all():
        raise RuntimeError("Non-finite model input")

    predicted_returns = target_scaler.inverse_transform(model.predict(x, verbose=0))[0]
    predicted_prices = latest_close * np.exp(predicted_returns)
    if not np.isfinite(predicted_prices).all() or (predicted_prices <= 0).any():
        raise RuntimeError("Non-finite or non-positive model forecast")
    largest_move = float(np.max(np.abs(np.expm1(predicted_returns))))
    if largest_move > MAX_FORECAST_MOVE:
        raise RuntimeError(
            f"Model forecast is implausible: a {largest_move:.1%} move from the "
            f"last close exceeds the {MAX_FORECAST_MOVE:.0%} sanity limit"
        )

    scores = metadata.get("holdout_metrics", {})
    lstm_mae = scores.get("lstm", {}).get("close", {}).get("mae")
    baseline_mae = scores.get("persistence", {}).get("close", {}).get("mae")
    quality_status = (
        "below_persistence_baseline"
        if lstm_mae is not None and baseline_mae is not None and lstm_mae >= baseline_mae
        else "above_persistence_baseline"
        if lstm_mae is not None and baseline_mae is not None
        else "not_evaluated"
    )

    return {
        "Close": float(predicted_prices[0]),
        "Open": float(predicted_prices[1]),
        "previous_close": latest_close,
        "as_of_date": data_date.isoformat(),
        "prediction_day": next_trading_session(data_date).isoformat(),
        "model_trained_on": metadata["trained_on"],
        "quality_status": quality_status,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--index", required=True, choices=INDEX_CONFIG.keys())
    args = parser.parse_args()
    print(json.dumps(predict_next_day(args.index), indent=2))
