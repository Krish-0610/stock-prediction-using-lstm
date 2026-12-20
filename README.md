# NSE index forecasting research prototype

This project predicts the next trading session's Open and Close for six NSE
indices. A stacked LSTM consumes 100 completed sessions of price, technical,
global-market, and event features. The Flask API serves forecasts and historical
evaluation to a React dashboard. It is a research prototype, not a trading system.

## Current model status

As of December 18, 2026, all six indices have been retrained with artifact
version 3. Version 3 uses only scale-free model inputs, such as `Close/MA200 - 1`,
instead of raw index levels. It also keeps NSE sessions on which a foreign
market was closed. Earlier versions silently dropped those sessions.

Every LSTM still has **higher holdout close-price MAE** than the
unchanged-price baseline. Most still forecast an up move on nearly every
session. Their forecasts are displayed as research outputs with this warning in
the dashboard, not as validated trading signals. The API also refuses to serve
any forecast of a move larger than 5% from the last close. The exact per-index
scores and test dates are in each model's `metadata.json`.

| Index | Holdout sessions | LSTM close MAE | Unchanged-price close MAE |
| --- | ---: | ---: | ---: |
| NIFTY 50 | 680 | 166.34 | 149.36 |
| BANKNIFTY | 681 | 440.72 | 394.97 |
| NIFTY IT | 681 | 394.53 | 373.88 |
| NIFTY AUTO | 676 | 254.00 | 235.98 |
| NIFTY METAL | 676 | 113.96 | 113.22 |
| NIFTY FMCG | 676 | 525.66 | 373.16 |

The holdouts run from mid-March 2024 through December 18, 2026. Three earlier
expanding-window NIFTY 50 checks also trailed the unchanged-price baseline on
close; their dates and scores are saved in `models/nifty50/walk_forward.json`.

The indices are NIFTY 50 (`^NSEI`), BANKNIFTY (`^NSEBANK`), NIFTY IT
(`^CNXIT`), NIFTY AUTO (`^CNXAUTO`), NIFTY METAL (`^CNXMETAL`), and NIFTY FMCG
(`^CNXFMCG`). All use the same global-market proxy set; the proxies are not
tailored to each index.

## Forecast definition

An input window ends on completed NSE session **t−1**. Its two training targets
are the returns observed on session **t**:

```text
close target = log(Close[t] / Close[t−1])
open target  = log(Open[t]  / Close[t−1])
```

At inference the returns are multiplied back into the last completed Close.
Only previous-session price features are in the input window. Macro returns and
event flags are lagged by one NSE session after alignment to the NSE price dates.
This conservative lag avoids using a global market close before it was available
in India. Feature construction is shared by training, inference, and backtesting.

Model inputs are High, Low, and Open relative to Close, the distance of Close
from MA100, MA200, and EMA50, and MACD and its signal relative to Close. They
also include RSI, stochastic RSI, returns from S&P 500, NASDAQ, India VIX,
crude oil, and USD/INR, plus five event flags. Raw price levels and volume
stay in the feature table for targets and display, but are not model inputs.
A foreign market closed on an NSE session contributes a zero return.
The model has LSTM layers of 128 and 64 units followed by Dense layers of 25
and 2 units. The dashboard's up/down label is the forecast's sign, not a
separate market-regime classifier. News sentiment and transformers remain
experiments or future work.

## Set up and run

Use Python 3.12 or later and Node.js for the frontend. From the project root:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pip install -e .
python -m unittest discover -s tests -v
```

To retrain one index and write its model, scalers, and metadata:

```powershell
python -m training.train_model --index nifty50
```

Omit `--index` to retrain all six. Training downloads roughly ten years of
market data. It fits input and target scalers only on the earlier 70% of target
dates, uses a chronological validation tail for early stopping, and scores the
last 30% after training. Saved metadata includes the date boundaries, feature
order, dependency versions, seed, epoch count, and price-space holdout metrics.
It also saves the exact aligned feature table as `features.csv.gz` with a SHA-256
hash in metadata, so later data revisions can be detected.
The LSTM is compared on identical dates with unchanged-price, mean-return, and
Ridge baselines. Lower MAE/RMSE is better; directional accuracy is reported
separately. A high historical price R² alone does not establish forecast value.

For three expanding historical folds that end before the saved model's final
30% holdout, run:

```powershell
python -m training.train_model --index nifty50 --walk-forward
```

That command writes `models/nifty50/walk_forward.json` and does not replace the
saved forecast model. Each fold fits its own scalers and model on earlier dates.
Model training is compute intensive; do not infer live accuracy from passing
unit tests alone.

To run the API and dashboard in separate terminals:

```powershell
python app.py
```

```powershell
cd portal
npm ci
npm run dev
```

The frontend uses `http://localhost:5000/api` by default. Set `VITE_API_BASE`
if the API is on another address. `npm run lint` and `npm run build` check the
frontend. CLI inference is `python -m interface.predict --index nifty50`.

## API and evaluation

| Endpoint | Result |
| --- | --- |
| `GET /api/config` | Available indices |
| `GET /api/forecast?index=nifty50&days=365` | History, forecast when available, data date, forecast date, and explicit error/status when unavailable |
| `GET /api/evaluation?index=nifty50` | Model metadata and full-holdout baseline comparison; legacy models have `retrain_required` status |
| `GET /api/backtest?index=nifty50&days=30` | Latest **30 sessions within the saved test period**, never dates used for that model's training |

The backtest does not retrain between dates. Use `--walk-forward` for a model
that is trained separately on multiple chronological windows. External market
data may be revised after training, so repeat evaluations when data changes.

## Trading calendar

The API uses the NSE calendar in `data/calendar/nse_sessions_2026.csv` to select
completed sessions and the next forecast date. Its 2026 closures come from
the [NSE capital-market circular](https://nsearchives.nseindia.com/content/circulars/CMTR71775.pdf),
with the [January 15 amendment](https://nsearchives.nseindia.com/content/circulars/CMTR72260.pdf).
The November 8 Muhurat session is listed as special; its intraday hours were
not available in the initial circular, so the API does not claim a normal
market-open status for that session. NSE may revise the schedule. Add the next
annual CSV from an NSE circular before 2027, and update the FOMC event list;
missing calendar years fail explicitly
instead of silently assigning a wrong date.
