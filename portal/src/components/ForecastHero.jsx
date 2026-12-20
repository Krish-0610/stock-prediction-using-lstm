import React from 'react';

const ForecastHero = ({ prediction, lastClose, error, predictionDay, lastDataDate, evaluation }) => {
  const predClose = Number(prediction?.Close);
  const predOpen = Number(prediction?.Open);
  const previousClose = Number(prediction?.previous_close ?? lastClose);
  const valid = Number.isFinite(predClose) && predClose > 0
    && Number.isFinite(predOpen) && predOpen > 0
    && Number.isFinite(previousClose) && previousClose > 0;
  if (!valid) return (
    <div className="metrics-grid">
      <div className="metric-card" style={{gridColumn: '1 / -1'}}>
        <span className="metric-label">Forecast unavailable</span>
        <span className="metric-sub">{error || 'No valid forecast was returned.'}</span>
        {lastDataDate && <span className="metric-sub">Latest price data: {lastDataDate}</span>}
      </div>
    </div>
  );

  const delta = predClose - previousClose;
  const pct = (delta / previousClose) * 100;
  
  const isBullish = delta >= 0;
  const direction = delta > 0 ? "UP" : delta < 0 ? "DOWN" : "FLAT";
  const colorClass = isBullish ? "text-bull" : "text-bear";
  const badgeClass = isBullish ? "bullish" : "bearish";
  const lstmMae = evaluation?.holdout_metrics?.lstm?.close?.mae;
  const persistenceMae = evaluation?.holdout_metrics?.persistence?.close?.mae;
  const belowBaseline = Number.isFinite(lstmMae) && Number.isFinite(persistenceMae)
    && lstmMae >= persistenceMae;

  return (
    <div className="metrics-grid">
      {belowBaseline && <div className="api-error" style={{gridColumn: '1 / -1'}}>
        Research forecast: this model had higher close-price error than the unchanged-price baseline on its holdout period.
      </div>}
      <div className="metric-card">
        <span className="metric-label">Predicted Close</span>
        <span className="metric-value">{predClose.toFixed(2)}</span>
        <span className="metric-sub">Session: {predictionDay || prediction.prediction_day}</span>
      </div>
      
      <div className="metric-card">
        <span className="metric-label">Expected Move</span>
        <span className={`metric-value ${colorClass}`}>
          {delta > 0 ? '+' : ''}{delta.toFixed(2)}
        </span>
        <span className={`metric-sub ${colorClass}`}>
          {pct > 0 ? '+' : ''}{pct.toFixed(2)}%
        </span>
      </div>

      <div className="metric-card">
        <span className="metric-label">Predicted Open</span>
        <span className="metric-value">{predOpen.toFixed(2)}</span>
      </div>

      <div className="metric-card">
        <span className="metric-label">Predicted Direction</span>
        <div style={{ marginTop: '4px' }}>
          <span className={`regime-badge ${badgeClass}`}>
            {direction}
          </span>
        </div>
        <span className="metric-sub">Data through: {prediction.as_of_date}</span>
      </div>
    </div>
  );
};

export default ForecastHero;
