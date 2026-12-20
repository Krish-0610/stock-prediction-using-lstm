# React forecast dashboard

Start the Flask API from the repository root with `python app.py`, then run
`npm ci` and `npm run dev` here. The dashboard uses
`http://localhost:5000/api` unless `VITE_API_BASE` is set.

The dashboard shows saved-model forecasts, the latest available historical
price data, and evaluation on the model's saved holdout period. A model trained
with an older pipeline is shown as needing retraining; failed forecasts are
never displayed as zero prices. When an LSTM's held-out close-price error is
higher than the unchanged-price baseline, the forecast is marked as a research
result with that limitation visible.

Use `npm run lint` and `npm run build` before merging frontend changes. The
backend commands and model evaluation method are documented in the root README.
