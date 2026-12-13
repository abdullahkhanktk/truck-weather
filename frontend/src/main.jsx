import React, { lazy, Suspense, useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { colors, levels, unknown } from './riskColors.js';
import './styles.css';

const RouteMap = lazy(() => import('./RouteMap.jsx'));
const browserZone = Intl.DateTimeFormat().resolvedOptions().timeZone;
const departureZones = [...new Set([browserZone, 'America/Chicago', 'America/Indiana/Indianapolis', 'UTC'])];
const zoneLabel = (zone) => zone.replaceAll('_', ' ');

const clock = (seconds) => {
  const minutes = Math.round(seconds / 60);
  return Math.floor(minutes / 60) + ' hr ' + minutes % 60 + ' min';
};

function localDeparture() {
  const date = new Date();
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}

function App() {
  const [form, setForm] = useState(() => ({
    origin: 'Chicago, IL', destination: 'Indianapolis, IN', departure: localDeparture(),
    departureZone: browserZone, load: '32000', spacing: 25,
  }));
  const [data, setData] = useState(null);
  const [routingProvider, setRoutingProvider] = useState(null);
  const [selected, setSelected] = useState(null);
  const [checkpoint, setCheckpoint] = useState(null);
  const [hour, setHour] = useState(0);
  const [heatmap, setHeatmap] = useState(true);
  const activeRequest = useRef(null);
  const [status, setStatus] = useState({ pending: false, error: '' });
  const route = data?.routes.find((item) => item.id === selected);
  const detail = route?.checkpoints[checkpoint];
  const formatter = new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric',
    hour: 'numeric', minute: '2-digit', timeZoneName: 'short', timeZone: form.departureZone });
  const dateText = (value) => formatter.format(new Date(value));

  useEffect(() => {
    const request = new AbortController();
    fetch('/api/config/', { signal: request.signal })
      .then((response) => response.ok ? response.json() : null)
      .then((config) => { if (config) setRoutingProvider(config.routingProvider); })
      .catch(() => {});
    return () => request.abort();
  }, []);

  const provider = data?.routingProvider ?? routingProvider;
  const routingLabel = { mock: 'Mock truck routing', tomtom: 'TomTom truck routing' }[provider];

  function chooseRoute(id) {
    setSelected(id);
    setCheckpoint(null);
  }

  function update(event) {
    const { name, value } = event.target;
    activeRequest.current?.abort();
    setData(null);
    setStatus({ pending: false, error: '' });
    setForm((previous) => ({ ...previous, [name]: value }));
  }

  async function submit(event) {
    event.preventDefault();
    activeRequest.current?.abort();
    const request = new AbortController();
    activeRequest.current = request;
    setData(null);
    setStatus({ pending: true, error: '' });
    try {
      const response = await fetch('/api/trip/', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, signal: request.signal,
        body: JSON.stringify({ ...form,
          load: Number(form.load), spacing: Number(form.spacing) }),
      });
      const result = await response.json();
      if (request.signal.aborted) return;
      if (!response.ok) throw new Error(result.error || 'Trip analysis failed.');
      setData(result);
      chooseRoute(result.recommended ?? result.routes[0].id);
      setHour(0);
      setStatus({ pending: false, error: '' });
    } catch (error) {
      if (!request.signal.aborted) setStatus({ pending: false, error: error.message });
    }
  }

  return <>
    <header className="top"><span className="mark" aria-hidden="true">↗</span>
      <span className="wordmark">WeatherRoute</span>{routingLabel && <span className="mode">{routingLabel}</span>}
    </header>
    <main>
      <section className="panel planner" aria-labelledby="plan-heading">
        <h1 id="plan-heading">Plan your trip</h1>
        <p className="subheading">Compare weather risk along your route.</p>
        <form onSubmit={submit}>
          <label>Origin<input name="origin" value={form.origin} onChange={update} maxLength="250" required /></label>
          <label>Destination<input name="destination" value={form.destination} onChange={update} maxLength="250" required /></label>
            <p className="hint">{provider === 'mock'
            ? 'Demo corridor between Chicago and Indianapolis'
            : 'Enter a U.S. city and state or street address'}</p>
          <label>Departure<input type="datetime-local" name="departure" value={form.departure}
            onChange={update} onInput={update} required /></label>
          <label>Departure time zone<select name="departureZone" value={form.departureZone} onChange={update}>
            {departureZones.map((zone) => <option key={zone} value={zone}>{zoneLabel(zone)}</option>)}
          </select></label>
          <div className="columns">
            <label>Load (lb)<input name="load" type="number" min="1" value={form.load} onChange={update} required /></label>
            <label>Checkpoints<select name="spacing" value={form.spacing} onChange={update}>
              {[10, 25, 50].map((miles) => <option key={miles} value={miles}>Every {miles} mi</option>)}
            </select></label>
          </div>
          <button className="submit" disabled={status.pending}>{status.pending ? 'Analyzing…' : 'Compare routes'}</button>
        </form>
        {status.error && <p className="error" role="alert">{status.error}</p>}
        {data && <section className="results" aria-label="Route comparison">
          <h2>Route options</h2>
          {provider === 'tomtom' && data.routes.length < 3 &&
            <p className="hint">TomTom found {data.routes.length} of 3 requested routes for this trip.</p>}
          <p className="hint" role="status">{data.reason}</p>
          <div className="options">
            {data.routes.map((item) => <button className="option" key={item.id} type="button"
              aria-pressed={item.id === selected} onClick={() => chooseRoute(item.id)}>
              <span className="option-title">{item.name}
                {item.id === data.recommended && <small>Recommended</small>}</span>
              <span>{item.miles.toFixed(0)} mi · {clock(item.seconds)}</span>
              <span className="hint">{item.mileage[3]} severe mi · {item.mileage[2]} high mi</span>
              {item.mileage[4] > 0 && <span className="warn">{item.mileage[4]} No Travel mi</span>}
              {item.unknown > 0 && <span className="warn">{item.unknown} mi missing forecasts</span>}
            </button>)}
          </div>
        </section>}
      </section>
      <section className="panel workspace" aria-label="Route map and forecast">
        <div className="workspace-head"><h2>Trip corridor</h2>
          {data && <span className="source">{data.weatherSource}</span>}</div>
        <Suspense fallback={<div className="map" role="status">Loading map…</div>}>
          <RouteMap result={data} selected={selected} hour={hour} heatmap={heatmap}
            onSelect={chooseRoute} onCheckpoint={setCheckpoint} />
        </Suspense>
        <div className="legend" aria-label="Risk legend">
          {levels.map((level, index) => <span key={level}><i style={{ background: colors[index] }} />{level}</span>)}
          <span><i style={{ background: unknown }} />Unknown</span>
        </div>
        {data && <section className="forecast">
          <div className="forecast-head"><h2>Weather outlook</h2>
            <label className="toggle"><input type="checkbox" checked={heatmap}
              onChange={(event) => setHeatmap(event.target.checked)} /> Heatmap</label>
          </div>
          <label className="slider-label" htmlFor="forecast-hour">{'+' + hour + ' hr · ' + dateText(data.frames[hour].time)}</label>
          <input id="forecast-hour" type="range" min="0" max="48" value={hour}
            onChange={(event) => setHour(Number(event.target.value))} />
          <div className="ticks"><span>Departure</span><span>+24 hr</span><span>+48 hr</span></div>
          {heatmap && data.frames[hour].risks.every((risk) => risk == null) &&
            <p className="hint">No corridor forecast is available for this hour.</p>}
        </section>}
        {route && <section className="checkpoints" aria-label="Selected route checkpoints">
          <label>Checkpoint<select value={checkpoint ?? ''} onChange={(event) =>
            setCheckpoint(event.target.value === '' ? null : Number(event.target.value))}>
            <option value="">Choose a checkpoint</option>
            {route.checkpoints.map((item, index) =>
              <option key={item.miles} value={index}>Mile {item.miles} · {dateText(item.eta)}</option>)}
          </select></label>
          <p className="hint">Destination ETA {dateText(route.checkpoints.at(-1).eta)}</p>
          {detail && <p className="detail">
            {detail.weather ? levels[detail.risk] + ' risk · ' + detail.weather[0] + ' mph wind · '
              + detail.weather[1] + ' in/hr rain · ' + detail.weather[2] + ' in/hr snow' : 'Forecast unavailable'}
          </p>}
        </section>}
      </section>
    </main>
  </>;
}

createRoot(document.getElementById('root')).render(<App />);
