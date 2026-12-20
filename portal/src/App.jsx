import React, { useState, useEffect } from 'react';
import axios from 'axios';
import Sidebar from './components/Sidebar';
import StockChart from './components/StockChart';
import ForecastHero from './components/ForecastHero';
import Evaluation from './components/Evaluation';
import BacktestView from './components/BacktestView';
import './App.css';

const API_BASE = import.meta.env.VITE_API_BASE || 'http://localhost:5000/api';

function App() {
  const [config, setConfig] = useState(null);
  const [configError, setConfigError] = useState(null);
  const [selectedIndex, setSelectedIndex] = useState('nifty50');
  const [timeframe, setTimeframe] = useState(365);
  const [indicators, setIndicators] = useState({
    ma: true,
    ema: true,
    rsi: true,
    macd: true,
    stoch: false
  });
  
  const [data, setData] = useState({
    historical: [],
    prediction: null,
    evaluation: null,
    forecastError: null,
    historicalError: null,
    predictionDay: null,
    lastDataDate: null,
    marketOpen: false,
    marketStatus: 'unknown'
  });
  
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const [view, setView] = useState('dashboard');
  const [evalDays, setEvalDays] = useState(30);
  const [backtestData, setBacktestData] = useState(null);
  const [backtestLoading, setBacktestLoading] = useState(false);
  const [backtestError, setBacktestError] = useState(null);

  // Initial config load
  useEffect(() => {
    const fetchConfig = async () => {
      try {
        const res = await axios.get(`${API_BASE}/config`);
        setConfig(res.data);
      } catch (err) {
        console.error('Failed to load config', err);
        setConfigError('Cannot connect to the forecast API. Start the Flask server and reload.');
      }
    };
    fetchConfig();
  }, []);

  // Data fetching effect
  useEffect(() => {
    const controller = new AbortController();
    const fetchData = async () => {
      setLoading(true);
      setError(null);
      setData({
        historical: [], prediction: null, evaluation: null,
        forecastError: null, historicalError: null,
        predictionDay: null, lastDataDate: null, marketOpen: false, marketStatus: 'unknown'
      });
      try {
        const [forecastRes, evalRes] = await Promise.all([
          axios.get(`${API_BASE}/forecast`, {
            params: { index: selectedIndex, days: timeframe },
            signal: controller.signal
          }),
          axios.get(`${API_BASE}/evaluation`, {
            params: { index: selectedIndex },
            signal: controller.signal
          }).catch(() => ({ data: null }))
        ]);

        if (controller.signal.aborted) return;
        setData({
          historical: forecastRes.data.historical || [],
          prediction: forecastRes.data.prediction,
          evaluation: evalRes.data,
          forecastError: forecastRes.data.forecast_error,
          historicalError: forecastRes.data.historical_error,
          predictionDay: forecastRes.data.prediction_day,
          lastDataDate: forecastRes.data.last_data_date,
          marketOpen: forecastRes.data.market_open,
          marketStatus: forecastRes.data.market_status
        });
      } catch (err) {
        if (controller.signal.aborted) return;
        console.error(err);
        setError(err.response?.data?.error || 'Failed to fetch data from backend.');
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    };

    if (config) {
      fetchData();
    }
    return () => controller.abort();
  }, [selectedIndex, timeframe, config]);

  // Backtest data fetching effect
  useEffect(() => {
    if (view !== 'evaluation' || !config) return;
    const controller = new AbortController();
    const fetchBacktest = async () => {
      setBacktestLoading(true);
      setBacktestError(null);
      try {
        const res = await axios.get(`${API_BASE}/backtest`, {
          params: { index: selectedIndex, days: evalDays },
          signal: controller.signal
        });
        if (controller.signal.aborted) return;
        setBacktestData(res.data);
      } catch (err) {
        if (controller.signal.aborted) return;
        console.error('Backtest fetch failed', err);
        setBacktestData(null);
        setBacktestError(err.response?.data?.error || 'Could not load the held-out evaluation.');
      } finally {
        if (!controller.signal.aborted) setBacktestLoading(false);
      }
    };
    fetchBacktest();
    return () => controller.abort();
  }, [view, selectedIndex, evalDays, config]);

  const isMarketOpen = data.marketOpen;
  const lastClose = data.historical.length > 0 
    ? data.historical[data.historical.length - 1].Close 
    : data.prediction?.previous_close;

  if (configError) return <div style={{padding: '48px', color: 'var(--text-primary)'}}>{configError}</div>;
  if (!config) return <div style={{padding: '48px', color: 'var(--text-primary)', fontFamily: 'monospace'}}>SYS.BOOT...</div>;

  return (
    <div className="app-container">
      <Sidebar 
        indexes={config.indexes || {}}
        selectedIndex={selectedIndex}
        setSelectedIndex={setSelectedIndex}
        timeframe={timeframe}
        setTimeframe={setTimeframe}
        indicators={indicators}
        setIndicators={setIndicators}
        view={view}
        setView={setView}
        evalDays={evalDays}
        setEvalDays={setEvalDays}
      />
      
      <main className="main-content">
        <header className="header">
          <div className="header-left">
            <h1>{selectedIndex.toUpperCase()}</h1>
            <p className="header-ticker">TICKER: {config.indexes[selectedIndex]?.ticker || 'UNKNOWN'} // MODEL: STACKED LSTM</p>
          </div>
          <div className="market-status">
            <div className={`status-dot ${isMarketOpen ? 'active' : 'off'}`}></div>
            <span>{data.marketStatus === 'special_session_schedule_unavailable'
              ? 'Special session hours unconfirmed'
              : isMarketOpen ? 'Market Open' : 'Market Closed'}</span>
          </div>
        </header>

        {error && (
          <div style={{background: 'var(--red-muted)', borderBottom: '1px solid var(--red-dim)', padding: '12px 32px', color: 'var(--text-primary)', fontSize: '0.8rem'}}>
            SYS.ERR: {error}
          </div>
        )}

        <div style={{position: 'relative', display: 'flex', flexDirection: 'column', flex: 1}}>
          {view === 'dashboard' ? (
            <>
              {loading && (
                <div className="loading-overlay">
                  <div className="loading-text">FETCHING FEED...</div>
                  <div className="spinner"></div>
                </div>
              )}
              
              <ForecastHero 
                prediction={data.prediction} 
                lastClose={lastClose}
                error={data.forecastError}
                predictionDay={data.predictionDay}
                lastDataDate={data.lastDataDate}
                evaluation={data.evaluation}
              />

              {data.historicalError && <div className="api-error">Historical data unavailable: {data.historicalError}</div>}

              <div className="dashboard-grid">
                <StockChart 
                  historicalData={data.historical} 
                  indicators={indicators}
                />
                
                <Evaluation evalData={data.evaluation} />
              </div>
            </>
          ) : (
            <BacktestView backtestData={backtestData} loading={backtestLoading} error={backtestError} />
          )}
        </div>
      </main>
    </div>
  );
}

export default App;
