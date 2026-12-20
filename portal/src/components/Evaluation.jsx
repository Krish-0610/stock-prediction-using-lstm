import React from 'react';

const Evaluation = ({ evalData }) => {
  if (!evalData) return (
    <div className="eval-container">
      <h2 className="eval-section-header">Model Analytics</h2>
      <div className="eval-item">
        <span className="eval-key">Status</span>
        <span className="eval-val dim">No metadata available</span>
      </div>
    </div>
  );

  const lstmClose = evalData.holdout_metrics?.lstm?.close?.mae;
  const baselineClose = evalData.holdout_metrics?.persistence?.close?.mae;
  const trailsBaseline = Number.isFinite(lstmClose) && Number.isFinite(baselineClose)
    && lstmClose >= baselineClose;

  return (
    <div className="eval-container">
      <h2 className="eval-section-header">Model Analytics</h2>

      <div className="eval-item">
        <span className="eval-key">Last Trained</span>
        <span className="eval-val">{evalData.trained_on || 'Unknown'}</span>
      </div>
      {evalData.price_source && <div className="eval-item">
        <span className="eval-key">Price source</span>
        <span className="eval-val">{evalData.price_source}</span>
      </div>}
      <div className="eval-item">
        <span className="eval-key">Status</span>
        <span className="eval-val">{evalData.status === 'ready' ? 'Evaluated model' : 'Retraining required'}</span>
      </div>
      {evalData.holdout_metrics && <>
        <div className="eval-item">
          <span className="eval-key">Close-price baseline check</span>
          <span className="eval-val">{trailsBaseline
            ? 'LSTM trails unchanged-price baseline'
            : 'LSTM beats unchanged-price baseline'}</span>
        </div>
        <div className="eval-item">
          <span className="eval-key">Holdout dates</span>
          <span className="eval-val">{evalData.test_start} to {evalData.test_end}</span>
        </div>
        {Object.entries(evalData.holdout_metrics).map(([name, metrics]) => (
          <div className="eval-item" key={name}>
            <span className="eval-key">{name.replace('_', ' ')} close MAE</span>
            <span className="eval-val">{metrics.close.mae.toFixed(2)} pts</span>
          </div>
        ))}
      </>}
      
      <div className="eval-item">
        <span className="eval-key">Timestep Window</span>
        <span className="eval-val">{evalData.time_step || 100} Days</span>
      </div>

      <div style={{ marginTop: '16px' }}>
        <h2 className="eval-section-header" style={{border: 'none', paddingBottom: '4px'}}>
          Features Sequence ({evalData.features?.length || 0})
        </h2>
        <div className="feature-tags">
          {evalData.features?.map((f) => (
            <span key={f} className="feature-tag">
              {f}
            </span>
          ))}
        </div>
      </div>
    </div>
  );
};

export default Evaluation;
