import React, { useEffect, useRef } from 'react';
import PropTypes from 'prop-types';
import Chart from 'chart.js/auto';

export const providerName = { local: 'LM Studio', gemini: 'Gemini' };
const modelStatus = { used: 'Contributed', unconfigured: 'Setup required', unavailable: 'Unavailable', busy: 'Busy', invalid: 'Response could not be verified' };
const number = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 });
const dateLabel = new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' });
const shortDate = new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short', timeZone: 'UTC' });
const money = value => `₹${number.format(value)}`;
const day = value => dateLabel.format(new Date(value));

export function ModelStatus({ models }) {
  if (!models.length) return null;
  const used = models.filter(model => model.status === 'used').length;
  return (
    <section className="decision-models" aria-label="AI model participation">
      <strong>{used === 2 ? 'Hybrid AI result' : used === 1 ? 'Single-model AI result' : 'AI result unavailable'}</strong>
      <ul>
        {models.map(model => (
          <li key={model.provider} title={model.model || undefined} data-used={model.status === 'used'}>
            {providerName[model.provider]} · {modelStatus[model.status]}
          </li>
        ))}
      </ul>
    </section>
  );
}

export function SourceLinks({ ids, sources }) {
  const byId = new Map(sources.map(source => [source.id, source]));
  return (
    <ul className="decision-citations" aria-label="Cited evidence">
      {ids.map(id => byId.get(id)).filter(Boolean).map(source => (
        <li key={source.id}>{source.url ? <a href={source.url} target="_blank" rel="noreferrer">{source.title}</a> : source.title}</li>
      ))}
    </ul>
  );
}

function Evidence({ sources }) {
  return (
    <details className="decision-card decision-details decision-evidence">
      <summary>Retrieved evidence and sources</summary>
      <ul>
        {sources.map(source => (
          <li key={source.id}>
            <strong>{source.url ? <a href={source.url} target="_blank" rel="noreferrer">{source.title}</a> : source.title}</strong>
            <p>{source.text}</p>
          </li>
        ))}
      </ul>
    </details>
  );
}

function PriceChart({ history, forecast, target }) {
  const canvas = useRef(null);

  useEffect(() => {
    const observed = history.map(point => ({ x: Date.parse(point.date), y: point.modal_price }));
    const datasets = [{ label: 'Observed price', data: observed, borderColor: '#176248', backgroundColor: '#176248', pointRadius: 3 }];
    if (forecast) {
      datasets.push({ label: 'AI estimate', data: [observed[observed.length - 1], { x: Date.parse(target), y: forecast.estimate }],
        borderColor: '#8e510a', backgroundColor: '#8e510a', borderDash: [5, 5], pointRadius: 3 });
    }
    const chart = new Chart(canvas.current, {
      type: 'line', data: { datasets },
      options: {
        responsive: true, maintainAspectRatio: false, animation: false,
        plugins: {
          legend: { display: false },
          tooltip: { callbacks: { title: ([item]) => day(item.parsed.x), label: item => `${item.dataset.label} ${money(item.parsed.y)} / quintal` } },
        },
        scales: {
          x: { type: 'linear', ticks: { callback: value => shortDate.format(new Date(value)), maxTicksLimit: 5 }, grid: { display: false } },
          y: { ticks: { callback: money, maxTicksLimit: 5 } },
        },
      },
    });
    return () => chart.destroy();
  }, [history, forecast, target]);

  return (
    <>
      <div className="decision-chart-key" aria-hidden="true"><span>Observed prices</span>{forecast && <span>AI estimate</span>}</div>
      <div className="decision-chart" aria-hidden="true"><canvas ref={canvas} /></div>
      <details className="decision-details">
        <summary>View price and volume records</summary>
        <div className="decision-table-scroll" tabIndex={0} role="region" aria-label="Mandi observations">
          <table className="decision-table">
            <thead><tr><th scope="col">Date</th><th scope="col">Price / quintal</th><th scope="col">Arrivals (t)</th><th scope="col">Traded (t)</th></tr></thead>
            <tbody>
              {[...history].reverse().map(point => <tr key={point.date}>
                <th scope="row">{day(point.date)}</th><td>{money(point.modal_price)}</td>
                <td>{point.arrivals_tonnes == null ? '—' : number.format(point.arrivals_tonnes)}</td>
                <td>{point.traded_tonnes == null ? '—' : number.format(point.traded_tonnes)}</td>
              </tr>)}
            </tbody>
          </table>
        </div>
      </details>
    </>
  );
}

function PriceSignals({ signals }) {
  return (
    <dl className="decision-signals">
      <div><dt>Buyer demand reported by you</dt><dd className="decision-capitalize">{signals.buyer_demand}</dd></div>
      <div><dt>Arrivals (supply)</dt><dd>{signals.arrivals || 'Insufficient arrival data'}</dd></div>
      <div><dt>Traded volume</dt><dd>{signals.traded_volume || 'Insufficient traded-volume data'}</dd></div>
    </dl>
  );
}

export function PriceResults({ data }) {
  const { market, summary, forecast, feed, history, models, sources, target_date: target } = data;
  return (
    <div className="decision-results">
      <section className="decision-card decision-report" aria-label="Wholesale price result">
        <h2>{market.commodity} <span>·</span> {market.market}</h2>
        <p className="decision-market-name">{[market.district, market.state, market.variety, market.grade].filter(Boolean).join(' · ')}</p>
        <ModelStatus models={models} />
        {summary && (
          <div className="decision-metrics">
            <div><span>Last observed price</span><strong>{money(summary.latest_price)}</strong><small>Per quintal · {day(summary.latest_date)}</small></div>
            {forecast && <div className="decision-metric-highlight"><span>AI estimate</span><strong>{money(forecast.estimate)}</strong><small>Per quintal · {day(target)}</small></div>}
            {forecast && <div><span>AI scenario range</span><strong>{money(forecast.low)}–{money(forecast.high)}</strong><small>Per quintal</small></div>}
          </div>
        )}
        {!data.ready && (
          <p className="decision-notice">{summary ? 'This series has insufficient recent price history for an AI estimate.' : 'No price observations matched this crop and mandi.'} Check the market spelling and try again. A forecast needs five price dates spanning at least seven days and a latest quote within 14 days.</p>
        )}
        {data.ready && !forecast && <p className="decision-notice">Neither model returned a usable estimate. Check the model status and try again.</p>}
        {feed === 'unavailable' && <p className="decision-feed-note">The mandi feed could not be refreshed. This report uses any previously saved observations.</p>}
        {feed === 'unconfigured' && <p className="decision-feed-note">The live mandi feed is awaiting setup. This report uses any imported observations.</p>}
        {feed === 'no_matches' && <p className="decision-feed-note">The live mandi feed returned no usable matches for this selection.</p>}
        {summary && <PriceChart history={history} forecast={forecast} target={target} />}
        <PriceSignals signals={data.signals} />
        {forecast && <p className="decision-footnote">The scenario range reflects the model estimates. Verify the latest mandi quote before selling.</p>}
      </section>
      {forecast && (
        <section className="decision-card decision-report">
          <h2>What shaped the estimate</h2>
          {models.filter(model => model.status === 'used').map(({ provider, result }) => (
            <article className="decision-review" key={provider}>
              <h3>{providerName[provider]} <span>{money(result.estimate)} / quintal</span></h3>
              <p>{result.reasoning}</p><p className="decision-muted">{result.uncertainty}</p>
              <SourceLinks ids={result.sources} sources={sources} />
            </article>
          ))}
        </section>
      )}
      <Evidence sources={sources} />
    </div>
  );
}

function CropReview({ review, sources }) {
  return (
    <div className="decision-crop-review">
      <p>{review.why}</p>
      <dl><div><dt>Main risk</dt><dd>{review.risk}</dd></div><div><dt>Next step</dt><dd>{review.next_step}</dd></div></dl>
      <SourceLinks ids={review.sources} sources={sources} />
    </div>
  );
}

export function CropResults({ data }) {
  const { suggestions, sources, models, weather, weather_note: weatherNote } = data;
  const reportedWeather = sources.find(source => source.id === 'field-weather' && !source.url);
  return (
    <div className="decision-results">
      <section className="decision-card decision-report" aria-label="Crop suggestion result">
        <h2>Crops for {data.location}</h2>
        <p>Planting on {day(data.planting_date)} · <span className="decision-capitalize">{data.soil}</span> soil</p>
        <ModelStatus models={models} />
        <div className="decision-weather">
          <h3>{reportedWeather ? 'Your weather outlook' : 'Planting weather'}</h3>
          {weather && (
            <><p>{weather.place} · {day(weather.from)} to {day(weather.to)}</p>
              <dl className="decision-signals">
                {weather.average_high != null && <div><dt>Average daily high</dt><dd>{number.format(weather.average_high)} °C</dd></div>}
                {weather.lowest_temperature != null && <div><dt>Lowest temperature</dt><dd>{number.format(weather.lowest_temperature)} °C</dd></div>}
                {weather.rainfall != null && <div><dt>Total rainfall</dt><dd>{number.format(weather.rainfall)} mm</dd></div>}
              </dl></>
          )}
          {weatherNote && <p>{weatherNote}</p>}
        </div>
        {!suggestions.length && <p className="decision-notice">{models.some(model => model.status === 'used')
          ? 'The evidence did not support a crop for these inputs. Review the caveats and check your field details.'
          : 'Neither model returned usable suggestions. Check the model status and try again.'}</p>}
      </section>
      {suggestions.map(({ crop, reviews }) => (
        <article className="decision-card decision-report" key={crop}>
          <div className="decision-crop-title"><h2>{crop}</h2><span>{reviews.length === 2 ? 'Both models' : providerName[reviews[0].provider]}</span></div>
          <CropReview review={reviews[0]} sources={sources} />
          {reviews.length > 1 && (
            <details className="decision-details decision-peer-review">
              <summary>{providerName[reviews[1].provider]}’s assessment</summary>
              <CropReview review={reviews[1]} sources={sources} />
            </details>
          )}
        </article>
      ))}
      {models.some(model => model.status === 'used') && (
        <details className="decision-card decision-details decision-evidence">
          <summary>Model caveats</summary>
          <ul>{models.filter(model => model.status === 'used').map(model => (
            <li key={model.provider}><strong>{providerName[model.provider]}</strong><p>{model.result.caveat}</p></li>
          ))}</ul>
        </details>
      )}
      <Evidence sources={sources} />
    </div>
  );
}

const { arrayOf, bool, number: numeric, string, shape } = PropTypes;
const sourceList = arrayOf(shape({ id: string, title: string, url: string, text: string }));
const sourceIds = arrayOf(string);
const marketRange = { low: numeric, high: numeric, estimate: numeric };
const modelFields = { provider: string, model: string, status: string };
const historyFields = { date: string, modal_price: numeric, arrivals_tonnes: numeric, traded_tonnes: numeric };
const signalFields = { buyer_demand: string, arrivals: string, traded_volume: string };
const cropReview = shape({ provider: string, why: string, risk: string, next_step: string, sources: sourceIds });

ModelStatus.propTypes = { models: arrayOf(shape(modelFields)).isRequired };
SourceLinks.propTypes = { ids: sourceIds.isRequired, sources: sourceList.isRequired };
Evidence.propTypes = { sources: sourceList.isRequired };
PriceChart.propTypes = { history: arrayOf(shape(historyFields)).isRequired, forecast: shape(marketRange), target: string.isRequired };
PriceSignals.propTypes = { signals: shape(signalFields).isRequired };
PriceResults.propTypes = {
  data: shape({
    market: shape({ commodity: string, market: string, district: string, state: string, variety: string, grade: string }),
    summary: shape({ latest_date: string, latest_price: numeric }),
    forecast: shape(marketRange), feed: string, history: arrayOf(shape(historyFields)),
    models: arrayOf(shape({ ...modelFields, result: shape({ estimate: numeric, reasoning: string, uncertainty: string, sources: sourceIds }) })),
    sources: sourceList, target_date: string, ready: bool, signals: shape(signalFields),
  }).isRequired,
};
CropReview.propTypes = { review: cropReview.isRequired, sources: sourceList.isRequired };
CropResults.propTypes = {
  data: shape({
    suggestions: arrayOf(shape({ crop: string, reviews: arrayOf(cropReview) })), sources: sourceList,
    models: arrayOf(shape({ ...modelFields, result: shape({ caveat: string }) })),
    weather: shape({ place: string, from: string, to: string, average_high: numeric, lowest_temperature: numeric, rainfall: numeric }),
    weather_note: string, location: string, planting_date: string, soil: string,
  }).isRequired,
};
