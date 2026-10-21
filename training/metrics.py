"""Price-space scores for the model and simple next-session baselines."""

import numpy as np
from sklearn.linear_model import Ridge


def score_prices(actual, predicted, previous_close):
    actual = np.asarray(actual, dtype=float)
    predicted = np.asarray(predicted, dtype=float)
    previous_close = np.asarray(previous_close, dtype=float)
    if actual.shape != predicted.shape or actual.shape != (len(previous_close), 2):
        raise ValueError("Expected matching (sessions, [Close, Open]) prices")
    if not np.isfinite(actual).all() or not np.isfinite(predicted).all():
        raise ValueError("Non-finite forecast prices")

    scores = {"sessions": len(actual)}
    for position, name in enumerate(("close", "open")):
        error = predicted[:, position] - actual[:, position]
        scores[name] = {
            "mae": round(float(np.mean(np.abs(error))), 4),
            "rmse": round(float(np.sqrt(np.mean(error**2))), 4),
            "mape_pct": round(float(np.mean(np.abs(error / actual[:, position])) * 100), 4),
        }
    actual_direction = np.sign(actual[:, 0] - previous_close)
    predicted_direction = np.sign(predicted[:, 0] - previous_close)
    scores["directional_accuracy_pct"] = round(
        float(np.mean(actual_direction == predicted_direction) * 100), 4
    )
    return scores


def compare_forecasts(model, x_train, y_train, x_test, y_test, target_scaler, previous_close):
    previous_close = np.asarray(previous_close, dtype=float)
    actual_returns = target_scaler.inverse_transform(y_test)
    actual_prices = previous_close[:, None] * np.exp(actual_returns)

    model_returns = target_scaler.inverse_transform(model.predict(x_test, verbose=0))
    ridge = Ridge(alpha=1.0)
    ridge.fit(x_train[:, -1, :], y_train)
    ridge_returns = target_scaler.inverse_transform(ridge.predict(x_test[:, -1, :]))
    mean_returns = np.mean(target_scaler.inverse_transform(y_train), axis=0)

    forecasts = {
        "lstm": previous_close[:, None] * np.exp(model_returns),
        "persistence": np.repeat(previous_close[:, None], 2, axis=1),
        "mean_return": previous_close[:, None] * np.exp(mean_returns),
        "ridge": previous_close[:, None] * np.exp(ridge_returns),
    }
    return {
        name: score_prices(actual_prices, predicted, previous_close)
        for name, predicted in forecasts.items()
    }
