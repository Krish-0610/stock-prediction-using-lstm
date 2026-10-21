import pandas as pd

tickers = {
    "sp500_ret": "^GSPC",
    "nasdaq_ret": "^IXIC",
    "vix_ret": "^INDIAVIX",
    "crude_ret": "CL=F",
    "usd_inr_ret": "USDINR=X"
}

def get_macro_features(start, end):
    import yfinance as yf

    dfs = []

    for name, ticker in tickers.items():
        df = yf.download(ticker, start=start, end=end)
        df = df[["Close"]].rename(columns={"Close": name})
        df[name] = df[name].pct_change(fill_method=None)
        dfs.append(df)

    macro_df = pd.concat(dfs, axis=1)
    return macro_df
