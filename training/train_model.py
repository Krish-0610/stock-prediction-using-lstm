"""Train, compare baselines, and save versioned NSE forecasting models."""

import argparse
import gzip
import hashlib
import json
import os
import traceback
from datetime import datetime, timedelta, timezone
from importlib.metadata import PackageNotFoundError, version

import joblib
import keras
from keras.callbacks import EarlyStopping
from keras.utils import set_random_seed

from features.pipeline import build_features, model_feature_columns
from training.config import (
    ARTIFACT_VERSION,
    BASE_MODEL_DIR,
    BATCH_SIZE,
    EPOCHS,
    INDEX_CONFIG,
    INPUT_SCALER_FILENAME,
    LEARNING_RATE,
    LOOKBACK,
    METADATA_FILENAME,
    MODEL_FILENAME,
    SPLIT_RATIO,
    TARGET_COLS,
    TARGET_SCALER_FILENAME,
    get_train_window,
)
from training.metrics import compare_forecasts
from training.model import build_model_v1
from training.prepare_data import prepare_data


SEED = 42


def _versions():
    names = ("keras", "tensorflow", "numpy", "pandas", "scikit-learn", "yfinance")
    result = {}
    for name in names:
        try:
            result[name] = version(name)
        except PackageNotFoundError:
            pass
    return result


def _train_and_score(df, features, split_ratio, seed=SEED):
    set_random_seed(seed)
    x_train, y_train, x_test, y_test, input_scaler, target_scaler = prepare_data(
        df, features=features, target_cols=TARGET_COLS,
        time_step=LOOKBACK, split_ratio=split_ratio,
    )
    model = build_model_v1(LOOKBACK, x_train.shape[2])
    model.compile(optimizer=keras.optimizers.Adam(LEARNING_RATE), loss="mse")
    history = model.fit(
        x_train, y_train,
        epochs=EPOCHS,
        batch_size=BATCH_SIZE,
        validation_split=0.1,
        shuffle=False,
        callbacks=[EarlyStopping(monitor="val_loss", patience=10, restore_best_weights=True)],
        verbose=2,
    )

    # The first raw row has no previous close, so aligned targets start at row 1.
    split = int((len(df) - 1) * split_ratio)
    previous_close = df["Close"].iloc[split:-1].to_numpy()
    if len(previous_close) != len(y_test):
        raise RuntimeError("Holdout dates and targets are misaligned")
    scores = compare_forecasts(
        model, x_train, y_train, x_test, y_test, target_scaler, previous_close
    )
    return model, input_scaler, target_scaler, scores, len(history.history["loss"]), split


def _fetch_index(ticker):
    start, end = get_train_window()
    # yfinance's end boundary is exclusive.
    df = build_features(ticker, start, end + timedelta(days=1))
    if len(df) < LOOKBACK + 50:
        raise RuntimeError(f"Insufficient training history for {ticker}: {len(df)} sessions")
    return df


def train_index(index_name, ticker):
    print(f"Training {index_name} ({ticker})")
    df = _fetch_index(ticker)
    features = model_feature_columns(df)
    model, input_scaler, target_scaler, scores, epochs_used, split = _train_and_score(
        df, features, SPLIT_RATIO
    )
    model_dir = os.path.join(BASE_MODEL_DIR, index_name)
    os.makedirs(model_dir, exist_ok=True)
    feature_snapshot = df.to_csv(index_label="Date").encode("utf-8")

    metadata = {
        "artifact_version": ARTIFACT_VERSION,
        "index": index_name,
        "ticker": ticker,
        "price_source": df.attrs.get("price_source", "unknown"),
        "time_step": LOOKBACK,
        "features": features,
        "target_cols": TARGET_COLS,
        "target_definition": "log(price[t] / close[t-1]); input ends at t-1",
        "feature_lag": "macro and event flags lagged one NSE session",
        "feature_data_sha256": hashlib.sha256(feature_snapshot).hexdigest(),
        "feature_data_file": "features.csv.gz",
        "trained_on": datetime.now(timezone.utc).isoformat(),
        "data_start": str(df.index[0].date()),
        "data_end": str(df.index[-1].date()),
        "train_end": str(df.index[split].date()),
        "test_start": str(df.index[split + 1].date()),
        "test_end": str(df.index[-1].date()),
        "training_sequences": split - LOOKBACK,
        "test_sessions": len(df) - split - 1,
        "split_ratio": SPLIT_RATIO,
        "seed": SEED,
        "epochs_run": epochs_used,
        "batch_size": BATCH_SIZE,
        "learning_rate": LEARNING_RATE,
        "dependency_versions": _versions(),
        "holdout_metrics": scores,
    }

    with open(os.path.join(model_dir, "features.csv.gz"), "wb") as output:
        output.write(gzip.compress(feature_snapshot, mtime=0))
    model.save(os.path.join(model_dir, MODEL_FILENAME))
    joblib.dump(input_scaler, os.path.join(model_dir, INPUT_SCALER_FILENAME))
    joblib.dump(target_scaler, os.path.join(model_dir, TARGET_SCALER_FILENAME))
    # Metadata is saved last. A legacy artifact is never passed off as corrected.
    with open(os.path.join(model_dir, METADATA_FILENAME), "w", encoding="utf-8") as output:
        json.dump(metadata, output, indent=2)
    print(json.dumps({"index": index_name, "holdout_metrics": scores}, indent=2))
    return metadata


def walk_forward_index(index_name, ticker):
    """Three expanding training windows, each followed by unseen sessions.

    All folds end before the final 30% holdout used by the saved model.
    """
    df = _fetch_index(ticker)
    features = model_feature_columns(df)
    folds = []
    for fold, train_fraction in enumerate((0.4, 0.5, 0.6), start=1):
        train_end = int(len(df) * train_fraction)
        test_end = int(len(df) * (train_fraction + 0.1))
        fold_df = df.iloc[:test_end]
        # prepare_data removes its first target row.
        split_ratio = (train_end - 0.5) / (len(fold_df) - 1)
        _, _, _, scores, epochs_used, split = _train_and_score(
            fold_df, features, split_ratio, seed=SEED + fold
        )
        folds.append({
            "fold": fold,
            "train_end": str(fold_df.index[split].date()),
            "test_start": str(fold_df.index[split + 1].date()),
            "test_end": str(fold_df.index[-1].date()),
            "epochs_run": epochs_used,
            "metrics": scores,
        })
    result = {
        "index": index_name,
        "ticker": ticker,
        "generated_on": datetime.now(timezone.utc).isoformat(),
        "seed": SEED,
        "folds": folds,
    }
    model_dir = os.path.join(BASE_MODEL_DIR, index_name)
    os.makedirs(model_dir, exist_ok=True)
    with open(os.path.join(model_dir, "walk_forward.json"), "w", encoding="utf-8") as output:
        json.dump(result, output, indent=2)
    print(json.dumps(result, indent=2))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--index", choices=INDEX_CONFIG.keys())
    parser.add_argument("--walk-forward", action="store_true")
    args = parser.parse_args()
    selected = {args.index: INDEX_CONFIG[args.index]} if args.index else INDEX_CONFIG
    failures = []
    for index_name, config in selected.items():
        try:
            if args.walk_forward:
                walk_forward_index(index_name, config["ticker"])
            else:
                train_index(index_name, config["ticker"])
        except Exception as exc:
            failures.append((index_name, str(exc)))
            traceback.print_exc()
            print(f"Failed {index_name}: {exc}")
    if failures:
        raise SystemExit(f"{len(failures)} index run(s) failed: {failures}")
