"""Evaluate saved models only on dates excluded from their training split."""

from datetime import date, timedelta

import numpy as np

from features.pipeline import build_features
from interface.predict import load_artifacts
from interface.predict_config import INDEX_CONFIG, LOOKBACK


def run_backtest(index_name, eval_days=30):
    if index_name not in INDEX_CONFIG:
        raise ValueError(f"Unknown index: {index_name}")
    if not 1 <= eval_days <= 250:
        raise ValueError("eval_days must be between 1 and 250")

    ticker = INDEX_CONFIG[index_name]["ticker"]
    model, input_scaler, target_scaler, metadata = load_artifacts(index_name)
    holdout_start = date.fromisoformat(metadata["test_start"])
    holdout_end = date.fromisoformat(metadata["test_end"])
    df = build_features(
        ticker, holdout_start - timedelta(days=650), holdout_end + timedelta(days=1)
    )
    df = df.loc[df.index.date <= holdout_end]
    eligible = np.flatnonzero(
        (df.index.date >= holdout_start) & (df.index.date <= holdout_end)
    )
    if not len(eligible):
        raise RuntimeError("No saved holdout dates found in the current price data")
    target_indices = eligible[-eval_days:]
    lookback = metadata.get("time_step", LOOKBACK)
    if target_indices[0] < lookback:
        raise RuntimeError("Not enough pre-holdout history for the backtest")

    x_all = input_scaler.transform(df[metadata["features"]])
    x_batch = np.asarray(
        [x_all[target_idx - lookback : target_idx] for target_idx in target_indices],
        dtype=np.float32,
    )
    predicted_returns = target_scaler.inverse_transform(model.predict(x_batch, verbose=0))
    previous_close = df["Close"].iloc[target_indices - 1].to_numpy(dtype=float)
    predicted_prices = previous_close[:, None] * np.exp(predicted_returns)
    actual_prices = df[["Close", "Open"]].iloc[target_indices].to_numpy(dtype=float)
    if not np.isfinite(predicted_prices).all():
        raise RuntimeError("Non-finite backtest predictions")

    results = []
    for i, target_idx in enumerate(target_indices):
        pred_close, pred_open = predicted_prices[i]
        actual_close, actual_open = actual_prices[i]
        close_error = pred_close - actual_close
        open_error = pred_open - actual_open
        results.append({
            "date": df.index[target_idx].date().isoformat(),
            "pred_close": round(float(pred_close), 2),
            "actual_close": round(float(actual_close), 2),
            "pred_open": round(float(pred_open), 2),
            "actual_open": round(float(actual_open), 2),
            "close_error": round(float(close_error), 2),
            "open_error": round(float(open_error), 2),
            "close_error_pct": round(float(close_error / actual_close * 100), 2),
            "open_error_pct": round(float(open_error / actual_open * 100), 2),
            "direction_correct": bool(
                np.sign(pred_close - previous_close[i])
                == np.sign(actual_close - previous_close[i])
            ),
        })

    errors = predicted_prices - actual_prices
    summary = {
        "total_predictions": len(results),
        "directional_accuracy": round(
            100 * sum(row["direction_correct"] for row in results) / len(results), 2
        ),
        "mape_close": round(float(np.mean(np.abs(errors[:, 0] / actual_prices[:, 0])) * 100), 2),
        "mape_open": round(float(np.mean(np.abs(errors[:, 1] / actual_prices[:, 1])) * 100), 2),
        "avg_error_close": round(float(np.mean(np.abs(errors[:, 0]))), 2),
        "avg_error_open": round(float(np.mean(np.abs(errors[:, 1]))), 2),
        "max_error_close": round(float(np.max(np.abs(errors[:, 0]))), 2),
        "max_error_open": round(float(np.max(np.abs(errors[:, 1]))), 2),
        "median_error_close": round(float(np.median(np.abs(errors[:, 0]))), 2),
        "median_error_open": round(float(np.median(np.abs(errors[:, 1]))), 2),
    }
    return {
        "index": index_name,
        "ticker": ticker,
        "eval_days": len(results),
        "holdout_start": metadata["test_start"],
        "holdout_end": metadata["test_end"],
        "model_trained_on": metadata["trained_on"],
        "results": results,
        "summary": summary,
        "full_holdout_metrics": metadata["holdout_metrics"],
    }
