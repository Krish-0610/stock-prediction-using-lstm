"""Shared feature construction for training, inference, and backtesting."""

from features.flags import build_flag_dataframe
from features.macro_features import get_macro_features
from features.nse_history import NSE_INDEX_NAMES, download_nse_history
from features.technical_indicators import add_technical_indicators
from utils.flatten import flatten_columns

MIN_PRICE_BARS = 200

# Raw price-scale columns. They stay in the frame for targets, display, and
# price reconstruction, but are never model inputs: index levels drift far
# outside the range a scaler saw during training.
PRICE_LEVEL_COLUMNS = (
    "Open", "High", "Low", "Close", "Volume",
    "MA100", "MA200", "EMA50", "MACD", "MACD_Signal",
)


def add_relative_features(df):
    """Scale-free versions of the price-level columns, relative to Close."""
    df = df.copy()
    close = df["Close"]
    for column in ("High", "Low", "Open", "MA100", "MA200", "EMA50"):
        df[f"{column}_rel"] = df[column] / close - 1
    for column in ("MACD", "MACD_Signal"):
        df[f"{column}_rel"] = df[column] / close
    return df


def model_feature_columns(df):
    return [column for column in df.columns if column not in PRICE_LEVEL_COLUMNS]


def build_features(ticker, start, end):
    import yfinance as yf

    price_df = yf.download(ticker, start=start, end=end, progress=False)
    price_source = "Yahoo Finance"
    if len(price_df) < MIN_PRICE_BARS and ticker in NSE_INDEX_NAMES:
        price_df = download_nse_history(ticker, start, end)
        price_source = "NSE Indices historical reports"
    if len(price_df) < MIN_PRICE_BARS:
        raise ValueError(
            f"Market feed has only {len(price_df)} daily bars for {ticker}; "
            f"at least {MIN_PRICE_BARS} are needed for the technical features"
        )

    price_df = flatten_columns(add_technical_indicators(price_df))
    price_df = price_df.rename(columns={
        f"{column}_{ticker}": column
        for column in ("Open", "High", "Low", "Close", "Volume")
    })
    price_df = add_relative_features(price_df)
    dates = price_df.index

    # Each macro return is computed on its own trading days. A NaN after the
    # outer join means that market was closed (e.g. a US holiday), so there
    # was no move: use 0 rather than dropping the NSE session.
    macro_df = get_macro_features(dates.min(), dates.max()).fillna(0.0)
    # Align source returns to NSE sessions first, then lag one NSE session.
    # This avoids using a US close before it was available in India.
    macro_df = macro_df.reindex(dates, method="ffill").shift(1)
    macro_df = flatten_columns(macro_df)

    flags = build_flag_dataframe(dates).shift(1).fillna(0)
    flags.columns = flags.columns.astype(str)

    df = price_df.join([macro_df, flags])
    df = flatten_columns(df)
    df = df.dropna()
    if df.empty or not {"Open", "Close"}.issubset(df.columns):
        raise ValueError(f"Insufficient aligned feature data for {ticker}")
    if not df.index.is_unique or not df.index.is_monotonic_increasing:
        raise ValueError("Feature dates must be unique and chronological")
    df.attrs["price_source"] = price_source
    return df
