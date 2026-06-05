import React, { useEffect, useMemo, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { Database, Download, LineChart as LineChartIcon, RefreshCw, SlidersHorizontal, Table } from 'lucide-react';
import {
  Area,
  AreaChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis
} from 'recharts';
import './styles.css';

const defaultParams = {
  mode: 'total',
  product: 'SKU-1001',
  model: 'ensemble',
  evaluation: 'rolling',
  tolerancePct: 5,
  days: 60,
  eventDay: 14,
  eventUplift: 18,
  pullForward: 0.12
};

const modelOptions = [
  ['xgboost', 'XGBoost'],
  ['ensemble', 'Ensemble'],
  ['seasonal', 'Saisonal'],
  ['lag7', 'Lag 7 Tage'],
  ['median28', 'Median 28 Tage'],
  ['exp_smoothing', 'Exp. Smoothing']
];

function formatNumber(value) {
  return new Intl.NumberFormat('de-DE', { maximumFractionDigits: 0 }).format(value);
}

function formatPct(value) {
  return `${new Intl.NumberFormat('de-DE', { maximumFractionDigits: 1 }).format(value)}%`;
}

function App() {
  const [products, setProducts] = useState([]);
  const [params, setParams] = useState(defaultParams);
  const [result, setResult] = useState(null);
  const [modelComparison, setModelComparison] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  async function loadForecast(nextParams = params) {
    setLoading(true);
    setError('');
    try {
      const forecastRequest = fetch('/api/forecast', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(nextParams)
      });
      const comparisonRequest = fetch('/api/model-comparison', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(nextParams)
      });
      const [response, comparisonResponse] = await Promise.all([forecastRequest, comparisonRequest]);
      const payload = await response.json();
      const comparisonPayload = await comparisonResponse.json();
      if (!response.ok) throw new Error(payload.error || 'Forecast fehlgeschlagen');
      if (!comparisonResponse.ok) throw new Error(comparisonPayload.error || 'Modellvergleich fehlgeschlagen');
      setResult(payload);
      setModelComparison(comparisonPayload);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    async function init() {
      try {
        const response = await fetch('/api/products');
        const payload = await response.json();
        setProducts(payload.products || []);
      } catch (err) {
        setError(err.message);
      }
      loadForecast(defaultParams);
    }
    init();
  }, []);

  const chartData = useMemo(() => {
    if (!result) return [];
    return result.forecast.map((row, index) => ({
      ...row,
      label: `T${index + 1}`,
      baseline: Number(row.baseline),
      forecast: Number(row.forecast)
    }));
  }, [result]);

  const historyData = useMemo(() => {
    if (!result) return [];
    return result.history.slice(-60).map((row) => ({
      date: row.date,
      label: row.date.slice(5),
      actual: Number(row.kolies),
      predicted: Number(row.predicted)
    }));
  }, [result]);

  const eventPoint = chartData[params.eventDay - 1];

  function updateParam(key, value) {
    const next = { ...params, [key]: value };
    if (key === 'days' && next.eventDay > value) {
      next.eventDay = value;
    }
    setParams(next);
    loadForecast(next);
  }

  function switchMode(mode) {
    updateParam('mode', mode);
  }

  return (
    <main className="app-shell">
      <header className="topbar">
        <div>
          <p className="eyebrow">Logistik Forecasting</p>
          <h1>Kolies Forecast Lab</h1>
        </div>
        {result && (
          <a className="download-link" href={result.excelFile}>
            <Download size={18} />
            Datenquelle
          </a>
        )}
      </header>

      <section className="mode-tabs" aria-label="Forecast Modus">
        <button className={params.mode === 'total' ? 'active' : ''} onClick={() => switchMode('total')}>
          Kolies gesamt
        </button>
        <button className={params.mode === 'product' ? 'active' : ''} onClick={() => switchMode('product')}>
          Produktbasiert
        </button>
      </section>

      <section className="workspace">
        <aside className="controls">
          <div className="panel-title">
            <SlidersHorizontal size={20} />
            <h2>Variablen</h2>
          </div>

          {params.mode === 'product' && (
            <label>
              Produkt
              <select value={params.product} onChange={(event) => updateParam('product', event.target.value)}>
                {products.map((product) => (
                  <option key={product.sku} value={product.sku}>
                    {product.name}
                  </option>
                ))}
              </select>
            </label>
          )}

          <label>
            Modell
            <select value={params.model} onChange={(event) => updateParam('model', event.target.value)}>
              {modelOptions.map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </label>

          <label>
            Testart
            <select value={params.evaluation} onChange={(event) => updateParam('evaluation', event.target.value)}>
              <option value="rolling">Rolling Backtest</option>
              <option value="holdout2023">Train 2021-2022, Test 2023</option>
            </select>
          </label>

          <label>
            Fehler-Toleranz: {params.tolerancePct}%
            <input
              type="range"
              min="2"
              max="20"
              step="1"
              value={params.tolerancePct}
              onChange={(event) => updateParam('tolerancePct', Number(event.target.value))}
            />
          </label>

          <label>
            {params.mode === 'product' ? 'Promo-/Aktionsdruck' : 'Sondereffekt'}: {params.eventUplift}%
            <input
              type="range"
              min="0"
              max="60"
              step="1"
              value={params.eventUplift}
              onChange={(event) => updateParam('eventUplift', Number(event.target.value))}
            />
          </label>

          <label>
            Ereignistag: {params.eventDay}
            <input
              type="range"
              min="1"
              max={params.days}
              value={params.eventDay}
              onChange={(event) => updateParam('eventDay', Number(event.target.value))}
            />
          </label>

          <label>
            Forecast-Horizont: {params.days} Tage
            <input
              type="range"
              min="14"
              max="120"
              step="1"
              value={params.days}
              onChange={(event) => updateParam('days', Number(event.target.value))}
            />
          </label>

          <label>
            Nachlauf-Dip: {Math.round(params.pullForward * 100)}%
            <input
              type="range"
              min="0"
              max="0.4"
              step="0.01"
              value={params.pullForward}
              onChange={(event) => updateParam('pullForward', Number(event.target.value))}
            />
          </label>

          <button className="refresh-button" onClick={() => loadForecast(params)}>
            <RefreshCw size={18} />
            Neu berechnen
          </button>
        </aside>

        <section className="content">
          {error && <div className="error">{error}</div>}
          {loading && <div className="loading">Forecast wird berechnet...</div>}

          {result && (
            <>
              <div className="summary-grid">
                <Metric label="Modus" value={result.series.modeLabel} />
                <Metric label="Testart" value={result.parameters.evaluation === 'holdout2023' ? 'Holdout 2023' : 'Rolling'} />
                <Metric label="Letzter Ist-Ausgang" value={formatNumber(result.summary.lastActual)} />
                <Metric label="MAPE alle Tage" value={formatPct(result.summary.mape)} />
                <Metric label={`Fehler > ${result.summary.tolerancePct}%`} value={formatNumber(result.summary.badRows)} />
                <Metric label="Durchschnitts-Baseline" value={formatNumber(result.summary.meanBaseline)} />
                <Metric label="Ereignis Forecast" value={eventPoint ? formatNumber(eventPoint.forecast) : '-'} />
                {params.mode === 'product' && <Metric label="Gelernter Promo-Lift" value={`${Math.round(result.summary.promoLift * 100)}%`} />}
              </div>

              <section className="chart-panel">
                <div className="section-heading">
                  <LineChartIcon size={20} />
                  <h2>{result.series.name}</h2>
                </div>
                <ResponsiveContainer width="100%" height={340}>
                  <AreaChart data={chartData} margin={{ top: 18, right: 24, left: 8, bottom: 4 }}>
                    <defs>
                      <linearGradient id="forecastFill" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#0f766e" stopOpacity={0.25} />
                        <stop offset="95%" stopColor="#0f766e" stopOpacity={0} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid strokeDasharray="3 3" stroke="#dde4e1" />
                    <XAxis dataKey="label" tickLine={false} axisLine={false} />
                    <YAxis tickLine={false} axisLine={false} tickFormatter={formatNumber} />
                    <Tooltip formatter={(value) => formatNumber(value)} />
                    <Legend />
                    <ReferenceLine x={`T${params.eventDay}`} stroke="#c2410c" strokeDasharray="4 4" />
                    <Area name="Forecast" type="monotone" dataKey="forecast" stroke="#0f766e" fill="url(#forecastFill)" strokeWidth={3} />
                    <Line name="Baseline" type="monotone" dataKey="baseline" stroke="#475569" strokeWidth={2} dot={false} />
                  </AreaChart>
                </ResponsiveContainer>
              </section>

              <section className="chart-panel secondary">
                <h2>Letzte 60 Tage: Ist vs. Modell-Prognose</h2>
                <ResponsiveContainer width="100%" height={250}>
                  <LineChart data={historyData} margin={{ top: 12, right: 24, left: 8, bottom: 4 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#dde4e1" />
                    <XAxis dataKey="label" tickLine={false} axisLine={false} interval={7} />
                    <YAxis tickLine={false} axisLine={false} tickFormatter={formatNumber} />
                    <Tooltip formatter={(value) => formatNumber(value)} />
                    <Legend />
                    <Line name="Tatsaechlich" type="monotone" dataKey="actual" stroke="#2563eb" strokeWidth={2} dot={false} />
                    <Line name="Modell" type="monotone" dataKey="predicted" stroke="#111827" strokeWidth={2} dot={false} />
                  </LineChart>
                </ResponsiveContainer>
              </section>

              {modelComparison && (
                <TablePanel
                  title={`Vergleich aller Modelle: beste Methode ${modelComparison.best?.label || '-'}`}
                  icon={<Table size={20} />}
                  columns={['Modell', 'MAPE', `Fehler > ${modelComparison.tolerancePct}%`, 'Tage']}
                  rows={modelComparison.models.map((row) => ({
                    key: row.model,
                    cells: [
                      row.model === modelComparison.best?.model ? `${row.label} (beste)` : row.label,
                      formatPct(row.mape),
                      formatNumber(row.badRows),
                      formatNumber(row.rows)
                    ],
                    selected: row.model === params.model
                  }))}
                />
              )}

              <TablePanel
                title={`${result.parameters.evaluation === 'holdout2023' ? 'Holdout 2023' : 'Modellvergleich'}: ${result.comparison.length} Tage`}
                icon={<Table size={20} />}
                columns={['Datum', 'Tatsaechlich', 'Modell', 'Fehler']}
                rows={result.comparison.map((row) => ({
                  key: row.date,
                  cells: [row.date, formatNumber(row.actual), formatNumber(row.predicted), formatPct(row.errorPct)],
                  bad: row.bad
                }))}
              />

              <TablePanel
                title={`Datenquelle: alle ${result.sourceRows.length} Zeilen`}
                icon={<Database size={20} />}
                columns={Object.keys(result.sourceRows[0] || {})}
                rows={result.sourceRows.map((row, index) => ({
                  key: `${row.Datum}-${index}`,
                  cells: Object.values(row)
                }))}
              />
            </>
          )}
        </section>
      </section>
    </main>
  );
}

function Metric({ label, value }) {
  return (
    <div className="metric">
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

function TablePanel({ title, icon, columns, rows }) {
  return (
    <section className="table-panel">
      <div className="section-heading">
        {icon}
        <h2>{title}</h2>
      </div>
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              {columns.map((column) => (
                <th key={column}>{column}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.key} className={`${row.bad ? 'bad-row' : ''} ${row.selected ? 'selected-row' : ''}`}>
                {row.cells.map((cell, index) => (
                  <td key={`${row.key}-${index}`}>{cell}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

createRoot(document.getElementById('root')).render(<App />);
