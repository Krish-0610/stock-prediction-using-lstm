"""Public NSE Indices historical OHLC fallback for sector indices."""

from datetime import timedelta

import pandas as pd
import requests


NSE_INDEX_NAMES = {
    "^CNXAUTO": "NIFTY AUTO",
    "^CNXMETAL": "NIFTY METAL",
    "^CNXFMCG": "NIFTY FMCG",
}
HISTORY_URL = "https://www.niftyindices.com/BackPage/getHistoricaldatatabletoString"


def download_nse_history(ticker, start, end):
    """Return Yahoo-shaped daily index bars for the half-open [start, end) range."""
    if ticker not in NSE_INDEX_NAMES:
        raise ValueError(f"No NSE history mapping for {ticker}")
    first = pd.Timestamp(start).date()
    exclusive_end = pd.Timestamp(end).date()
    if first >= exclusive_end:
        raise ValueError("History start must be before end")

    name = NSE_INDEX_NAMES[ticker]
    rows = []
    cursor = first
    with requests.Session() as session:
        while cursor < exclusive_end:
            # The report endpoint limits each request to one calendar year.
            last = min(cursor + timedelta(days=364), exclusive_end - timedelta(days=1))
            cinfo = (
                f"{{'name':'{name}','startDate':'{cursor:%d %b %Y}',"
                f"'endDate':'{last:%d %b %Y}','indexName':'{name}'}}"
            )
            response = session.post(
                HISTORY_URL,
                json={"cinfo": cinfo},
                headers={
                    "User-Agent": "Mozilla/5.0",
                    "Referer": "https://www.niftyindices.com/reports",
                    "Content-Type": "application/json; charset=utf-8",
                },
                timeout=30,
            )
            response.raise_for_status()
            batch = response.json()
            if not isinstance(batch, list):
                raise ValueError(f"Unexpected NSE history response for {name}")
            rows.extend(batch)
            cursor = last + timedelta(days=1)

    if not rows:
        raise ValueError(f"NSE history returned no daily bars for {name}")
    frame = pd.DataFrame(rows)
    required = {"HistoricalDate", "OPEN", "HIGH", "LOW", "CLOSE"}
    if not required.issubset(frame.columns):
        raise ValueError(f"NSE history is missing OHLC fields for {name}")
    frame.index = pd.to_datetime(frame["HistoricalDate"], format="%d %b %Y")
    frame = frame.sort_index()
    if not frame.index.is_unique:
        raise ValueError(f"NSE history has duplicate dates for {name}")
    frame = frame.loc[(frame.index.date >= first) & (frame.index.date < exclusive_end)]
    prices = pd.DataFrame(index=frame.index)
    for source, target in (("CLOSE", "Close"), ("HIGH", "High"),
                           ("LOW", "Low"), ("OPEN", "Open")):
        prices[target] = pd.to_numeric(frame[source], errors="raise")
    if prices.isna().any().any() or (prices <= 0).any().any():
        raise ValueError(f"NSE history has missing or non-positive OHLC for {name}")
    # Cash index histories have no traded volume; Yahoo also reports zero here.
    prices["Volume"] = 0.0
    prices.columns = pd.MultiIndex.from_product([prices.columns, [ticker]])
    return prices
