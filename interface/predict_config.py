"""Inference settings shared with training."""

from datetime import timedelta

from training.config import (
    BASE_MODEL_DIR,
    INDEX_CONFIG,
    INPUT_SCALER_FILENAME,
    LOOKBACK,
    METADATA_FILENAME,
    MODEL_FILENAME,
    TARGET_SCALER_FILENAME,
)
from utils.market_calendar import latest_completed_session


FETCH_DAYS = 650


def get_fetch_window(now=None):
    completed = latest_completed_session(now)
    end = completed + timedelta(days=1)  # Yahoo's end date is exclusive.
    return end - timedelta(days=FETCH_DAYS), end
