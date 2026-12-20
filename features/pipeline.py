"""Shared feature construction for training, inference, and backtesting."""

from features.flags import build_flag_dataframe
from features.macro_features import get_macro_features
from features.nse_history import NSE_INDEX_NAMES, download_nse_history
from features.technical_indicators import add_technical_indicators
from utils.flatten import flatten_columns

MIN_PRICE_BARS = 200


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
    df = df.rename(columns={f"Open_{ticker}": "Open", f"Close_{ticker}": "Close"})
    df = df.dropna()
    if df.empty or not {"Open", "Close"}.issubset(df.columns):
        raise ValueError(f"Insufficient aligned feature data for {ticker}")
    if not df.index.is_unique or not df.index.is_monotonic_increasing:
        raise ValueError("Feature dates must be unique and chronological")
    df.attrs["price_source"] = price_source
    return df
