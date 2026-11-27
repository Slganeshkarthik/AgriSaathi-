import React, { useEffect, useState } from 'react';
import PropTypes from 'prop-types';
import { useSearchParams } from 'react-router-dom';
import { CropResults, PriceResults } from './DecisionResults';
import { Field, SelectField } from './DecisionFields';
import { SchemeForm, SchemeResults, SchemeOverview } from './SchemeResearch';
import './FarmerDashboard.css';

const API = '/api/farmer-dashboard';
const dashboardTools = [['price', 'Price forecast'], ['crop', 'Crop suggestions'], ['schemes', 'Government schemes']];
const commodities = ['Tomato', 'Onion', 'Paddy(Dhan)(Common)', 'Rice', 'Wheat', 'Maize', 'Groundnut', 'Bajra(Pearl Millet/Cumbu)', 'Jowar(Sorghum)', 'Green Gram (Moong)(Whole)', 'Bengal Gram(Gram)(Whole)'];

async function dashboardRequest(endpoint, options) {
  const response = await fetch(`${API}/${endpoint}`, { credentials: 'same-origin', ...options });
  if (response.status === 401) throw new Error('Your session expired. Sign in again and reopen the dashboard.');
  const data = await response.json().catch(() => null);
  if (!response.ok || !data) throw new Error(data?.message || 'The dashboard could not complete this request.');
  return data;
}

function PriceForm({ disabled, busy, onSubmit }) {
  return (
    <form className="decision-card decision-form" onSubmit={onSubmit}>
      <h2>Market details</h2>
      <p>Use the names shown on your mandi report.</p>
      <fieldset disabled={disabled}>
        <Field label="Crop or commodity">
          <input name="commodity" list="decision-commodities" maxLength="100" placeholder="e.g. Onion" required />
          <datalist id="decision-commodities">{commodities.map(name => <option key={name} value={name} />)}</datalist>
        </Field>
        <Field label="State"><input name="state" maxLength="100" placeholder="e.g. Maharashtra" required /></Field>
        <Field label="District"><input name="district" maxLength="100" placeholder="e.g. Nashik" required /></Field>
        <Field label="Mandi"><input name="market" maxLength="100" placeholder="e.g. Lasalgaon" required /></Field>
        <div className="decision-pair">
          <Field label="Variety" optional><input name="variety" maxLength="100" /></Field>
          <Field label="Grade" optional><input name="grade" maxLength="100" /></Field>
        </div>
        <SelectField label="Buyer demand you’ve observed" name="buyer_demand" defaultValue="unknown" options={[
          ['unknown', 'Unknown'], ['rising', 'Rising'], ['steady', 'Steady'], ['falling', 'Falling'],
        ]} />
        <SelectField label="Forecast horizon" name="horizon" defaultValue="7" options={[
          ['7', '7 days'], ['14', '14 days'], ['30', '30 days'],
        ]} />
        <button className="decision-submit" type="submit">{busy ? 'Estimating price…' : 'Forecast price'} <span aria-hidden="true">→</span></button>
      </fieldset>
    </form>
  );
}

function CropForm({ today, disabled, busy, onSubmit }) {
  return (
    <form className="decision-card decision-form" onSubmit={onSubmit}>
      <h2>Field details</h2>
      <p>Describe the field you plan to plant.</p>
      <fieldset disabled={disabled}>
        <Field label="Nearest town and state, or PIN code">
          <input name="location" maxLength="100" placeholder="e.g. Pune, Maharashtra" required />
        </Field>
        <Field label="Expected planting date">
          <input name="planting_date" type="date" min={today} defaultValue={today} required />
        </Field>
        <div className="decision-pair">
          <SelectField label="Soil type" name="soil" defaultValue="unknown" options={[
            ['unknown', 'Unknown'], ['sandy', 'Sandy'], ['sandy loam', 'Sandy loam'], ['loam', 'Loam'], ['clay', 'Clay'],
            ['clay loam', 'Clay loam'], ['silt', 'Silt'], ['black', 'Black soil'], ['red', 'Red soil'], ['alluvial', 'Alluvial'],
          ]} />
          <Field label="Soil pH" optional><input name="soil_ph" type="number" min="0" max="14" step="0.1" placeholder="e.g. 6.5" /></Field>
        </div>
        <div className="decision-pair">
          <SelectField label="Irrigation" name="irrigation" defaultValue="unknown" options={[
            ['unknown', 'Unknown'], ['rainfed', 'Rainfed'], ['limited', 'Limited'], ['reliable', 'Reliable'],
          ]} />
          <SelectField label="Drainage" name="drainage" defaultValue="unknown" options={[
            ['unknown', 'Unknown'], ['well drained', 'Good'], ['moderate', 'Moderate'], ['poor', 'Poor'],
          ]} />
        </div>
        <Field label="Previous crop" optional><input name="previous_crop" maxLength="100" placeholder="e.g. Paddy" /></Field>
        <SelectField label="Growing goal" name="goal" defaultValue="best overall fit" options={[
          ['best overall fit', 'Best overall fit'], ['low water', 'Use less water'],
          ['crop rotation', 'Rotate crops'], ['cash crop', 'Grow a cash crop'],
        ]} />
        <details className="decision-details decision-weather-input">
          <summary>Enter a weather outlook (optional)</summary>
          <p>Used if live weather is unavailable. Enter the outlook for the first seven days after planting.</p>
          <div className="decision-pair">
            <Field label="Rain total (mm)"><input name="expected_rain_mm" type="number" min="0" max="2000" step="0.1" /></Field>
            <Field label="Average high (°C)"><input name="expected_high_c" type="number" min="-20" max="60" step="0.1" /></Field>
          </div>
        </details>
        <button className="decision-submit" type="submit">{busy ? 'Assessing field…' : 'Get crop suggestions'} <span aria-hidden="true">→</span></button>
      </fieldset>
    </form>
  );
}

function EmptyResult({ mode }) {
  const prices = mode === 'price';
  return (
    <section className="decision-card decision-empty">
      <div className="decision-empty-symbol" aria-hidden="true">{prices ? '↗' : '✦'}</div>
      <h2>{prices ? 'Wholesale price outlook' : 'Crops for your field'}</h2>
      <p>{prices ? 'Choose a crop and mandi to see the latest wholesale price, the projected range and the evidence behind it.'
        : 'Enter your planting conditions to compare crops, see the main risks and find out what to check before sowing.'}</p>
      <div className="decision-empty-note">
        {prices ? <><strong>Market history required</strong><p>At least five observations spanning seven days, with a quote from the last 14 days.</p></>
          : <><strong>Weather coverage</strong><p>Live weather covers the next seven days. For later planting, enter a local outlook if you have one.</p></>}
      </div>
    </section>
  );
}

PriceForm.propTypes = { disabled: PropTypes.bool, busy: PropTypes.bool, onSubmit: PropTypes.func.isRequired };
CropForm.propTypes = { ...PriceForm.propTypes, today: PropTypes.string.isRequired };
EmptyResult.propTypes = { mode: PropTypes.oneOf(['price', 'crop']).isRequired };

export default function FarmerDashboard() {
  const [parameters, setParameters] = useSearchParams();
  const selectedTool = parameters.get('tool');
  const mode = dashboardTools.some(([key]) => key === selectedTool) ? selectedTool : 'price';
  const [session, setSession] = useState(null);
  const [sessionError, setSessionError] = useState('');
  const [attempt, setAttempt] = useState(0);
  const [results, setResults] = useState({});
  const [errors, setErrors] = useState({});
  const [pending, setPending] = useState({});

  useEffect(() => {
    const controller = new AbortController();
    dashboardRequest('session', { signal: controller.signal }).then(setSession).catch(error => {
      if (error.name !== 'AbortError') setSessionError(error.message);
    });
    return () => controller.abort();
  }, [attempt]);

  async function submit(event, tool) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const endpoint = { price: 'price-forecast', crop: 'crop-suggestions', schemes: 'government-schemes' }[tool];
    const headers = { 'X-Farm-Decision-CSRF': session.csrf };
    let body = form;
    if (tool !== 'schemes') {
      const fields = Object.fromEntries(form);
      if (tool === 'price') fields.horizon = Number(fields.horizon);
      if (tool === 'crop') {
        for (const field of ['soil_ph', 'expected_rain_mm', 'expected_high_c']) {
          fields[field] = fields[field] === '' ? null : Number(fields[field]);
        }
      }
      headers['Content-Type'] = 'application/json';
      body = JSON.stringify(fields);
    }
    setPending(previous => ({ ...previous, [tool]: true }));
    setErrors(previous => ({ ...previous, [tool]: '' }));
    setResults(previous => ({ ...previous, [tool]: null }));
    try {
      const result = await dashboardRequest(endpoint, { method: 'POST', headers, body });
      if (tool === 'schemes') result.documentNames = form.getAll('documents').map(file => file.name).filter(Boolean);
      setResults(previous => ({ ...previous, [tool]: result }));
    } catch (error) {
      setErrors(previous => ({ ...previous, [tool]: error.message }));
    } finally {
      setPending(previous => ({ ...previous, [tool]: false }));
    }
  }

  const result = results[mode];
  return (
    <main className="decision-page">
      <div className="decision-shell">
        <div className="decision-hero">
          <h1>Farmer Dashboard</h1>
          <p>Estimate mandi prices, decide what to plant and find government support for your farm.</p>
        </div>
        <label className="agri-view-picker">
          Dashboard tool
          <select value={mode} onChange={event => setParameters({ tool: event.target.value })}>
            {dashboardTools.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
        {sessionError && (
          <div className="decision-notice" role="alert">
            <p>{sessionError}</p>
            <button className="decision-retry" type="button" onClick={() => { setSessionError(''); setAttempt(value => value + 1); }}>Retry connection</button>
          </div>
        )}
        {!session && !sessionError && <p className="decision-muted" role="status">Connecting to your farm account…</p>}
        <div className="decision-layout">
          <div>
            <div hidden={mode !== 'price'}>
              <PriceForm disabled={!session || pending.price} busy={pending.price} onSubmit={event => submit(event, 'price')} />
            </div>
            <div hidden={mode !== 'crop'}>
              {session && <CropForm today={session.today} disabled={pending.crop} busy={pending.crop} onSubmit={event => submit(event, 'crop')} />}
            </div>
            <div hidden={mode !== 'schemes'}>
              {session?.schemes && <SchemeForm options={session.schemes} busy={pending.schemes} onSubmit={event => submit(event, 'schemes')} />}
            </div>
            {mode !== 'schemes' && <p className="decision-form-note">Your form inputs may be sent to Gemini when the cloud model is enabled.</p>}
          </div>
          <div>
            {pending[mode] && <p className="decision-notice" role="status">{mode === 'schemes'
              ? 'Reading selected documents and checking official scheme references…'
              : 'Retrieving evidence and asking the AI models. The local model may take a minute.'}</p>}
            <div aria-live="polite" aria-busy={Boolean(pending[mode])}>
              {errors[mode] && <p className="decision-notice" role="alert">{errors[mode]}</p>}
              {!result && !pending[mode] && (mode === 'schemes' ? <SchemeOverview /> : <EmptyResult mode={mode} />)}
              {result && mode === 'price' && <PriceResults data={result} />}
              {result && mode === 'crop' && <CropResults data={result} />}
              {result && mode === 'schemes' && <SchemeResults data={result} />}
            </div>
          </div>
        </div>
      </div>
    </main>
  );
}
