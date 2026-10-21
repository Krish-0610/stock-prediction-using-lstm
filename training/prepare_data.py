"""Chronological training examples for next-session return prediction."""

import numpy as np
from sklearn.preprocessing import MinMaxScaler


def create_sequences(x, y, time_step):
    """Pair a window ending at t-1 with the observed return on t."""
    xs, ys = [], []
    for target_idx in range(time_step, len(x)):
        xs.append(x[target_idx - time_step : target_idx])
        ys.append(y[target_idx])
    return np.asarray(xs), np.asarray(ys)


def prepare_data(df, features, target_cols, time_step, split_ratio=0.7):
    if not 0 < split_ratio < 1:
        raise ValueError("split_ratio must be between 0 and 1")
    if time_step < 1:
        raise ValueError("time_step must be positive")
    if not df.index.is_monotonic_increasing or not df.index.is_unique:
        raise ValueError("Price dates must be unique and chronological")
    if (df[["Close", "Open"]] <= 0).any().any():
        raise ValueError("Open and Close prices must be positive")

    # Target on session t is measured from the close on session t-1. A
    # sequence for t contains only feature rows through t-1.
    aligned = df.copy()
    previous_close = aligned["Close"].shift(1)
    aligned["y_close"] = np.log(aligned["Close"] / previous_close)
    aligned["y_open"] = np.log(aligned["Open"] / previous_close)
    aligned = aligned.replace([np.inf, -np.inf], np.nan).dropna(
        subset=[*features, *target_cols]
    )
    if len(aligned) != len(df) - 1:
        raise ValueError("Missing or non-finite features beyond the first target row")

    split = int(len(aligned) * split_ratio)
    if split <= time_step or split >= len(aligned):
        raise ValueError("Not enough sessions for the requested lookback and split")
    train_df = aligned.iloc[:split]
    test_df = aligned.iloc[split:]

    input_scaler = MinMaxScaler(feature_range=(0, 1))
    target_scaler = MinMaxScaler(feature_range=(0, 1))
    input_scaler.fit(train_df[features])
    target_scaler.fit(train_df[target_cols])

    train_x = input_scaler.transform(train_df[features])
    test_x = input_scaler.transform(test_df[features])
    train_y = target_scaler.transform(train_df[target_cols])
    test_y = target_scaler.transform(test_df[target_cols])

    x_train, y_train = create_sequences(train_x, train_y, time_step)
    # The first test target uses the last `time_step` training feature rows.
    test_input_x = np.concatenate((train_x[-time_step:], test_x))
    test_input_y = np.concatenate((train_y[-time_step:], test_y))
    x_test, y_test = create_sequences(test_input_x, test_input_y, time_step)

    return x_train, y_train, x_test, y_test, input_scaler, target_scaler
