import React, { useEffect, useRef } from 'react';
import PropTypes from 'prop-types';
import {
  Chart, LinearScale, LineController, LineElement, PointElement, Tooltip, Legend, Filler,
} from 'chart.js';
import { dateTime, valueText } from './monitoringApi';
import { deviceList, sensorChannel, sensorList } from './monitoringTypes';

Chart.register(LinearScale, LineController, LineElement, PointElement, Tooltip, Legend, Filler);

export function Status({ children }) {
  const category = {
    Reliable: 'good', Online: 'good', Active: 'good',
    Suspicious: 'warn', Offline: 'warn', Unavailable: 'muted',
  }[children] || 'muted';
  return <span className={`iot-status ${category}`}>{children || 'Unavailable'}</span>;
}
Status.propTypes = { children: PropTypes.string };

export function Empty({ children }) {
  return <p className="iot-empty">{children}</p>;
}
Empty.propTypes = { children: PropTypes.node.isRequired };

export function Table({ headings, rows, empty, label }) {
  if (!rows.length) return <Empty>{empty}</Empty>;
  return (
    <div className="iot-table-wrap" tabIndex={0} role="region" aria-label={label}>
      <table>
        <thead><tr>{headings.map(heading => <th scope="col" key={heading}>{heading}</th>)}</tr></thead>
        <tbody>{rows.map(({ id, cells }) => (
          <tr key={id}>{cells.map((cell, index) => <td key={headings[index]}>{cell}</td>)}</tr>
        ))}</tbody>
      </table>
    </div>
  );
}
Table.propTypes = {
  headings: PropTypes.arrayOf(PropTypes.string).isRequired,
  rows: PropTypes.arrayOf(PropTypes.shape({
    id: PropTypes.oneOfType([PropTypes.string, PropTypes.number]).isRequired,
    cells: PropTypes.arrayOf(PropTypes.node).isRequired,
  })).isRequired,
  empty: PropTypes.string.isRequired,
  label: PropTypes.string.isRequired,
};

export function PeriodFilter({ filter, onChange }) {
  const set = (key, value) => onChange({ ...filter, [key]: value });
  return (
    <>
      <label>Time range
        <select value={filter.period} onChange={event => set('period', event.target.value)}>
          <option value="hour">Hourly · last hour</option>
          <option value="day">Daily · last 24 hours</option>
          <option value="week">Weekly · last 7 days</option>
          <option value="custom">Custom range</option>
        </select>
      </label>
      {filter.period === 'custom' && (
        <>
          <label>Start (local time)
            <input type="datetime-local" required value={filter.start}
              onChange={event => set('start', event.target.value)} />
          </label>
          <label>End (local time)
            <input type="datetime-local" required value={filter.end}
              onChange={event => set('end', event.target.value)} />
          </label>
        </>
      )}
    </>
  );
}
PeriodFilter.propTypes = {
  filter: PropTypes.shape({
    period: PropTypes.string.isRequired, start: PropTypes.string.isRequired, end: PropTypes.string.isRequired,
  }).isRequired,
  onChange: PropTypes.func.isRequired,
};

export function DeviceSelect({ devices, value, onChange, all = false }) {
  return (
    <label>Device
      <select value={value} onChange={event => onChange(event.target.value)} required={!all}>
        <option value="">{all ? 'All devices' : 'Select a device'}</option>
        {devices.map(device => <option key={device.id} value={device.id}>{device.name} · {device.zone}</option>)}
      </select>
    </label>
  );
}
DeviceSelect.propTypes = {
  devices: deviceList, value: PropTypes.string.isRequired, onChange: PropTypes.func.isRequired, all: PropTypes.bool,
};

export function SensorSelect({ sensors, value, onChange, all = false }) {
  return (
    <label>Sensor
      <select value={value} onChange={event => onChange(event.target.value)}>
        <option value="">{all ? 'All sensors' : 'Select a sensor'}</option>
        {sensors.map(sensor => (
          <option key={sensor.id} value={sensor.id}>{sensor.name} · {sensor.unit} · #{sensor.id}</option>
        ))}
      </select>
    </label>
  );
}
SensorSelect.propTypes = {
  sensors: sensorList, value: PropTypes.oneOfType([PropTypes.string, PropTypes.number]).isRequired,
  onChange: PropTypes.func.isRequired, all: PropTypes.bool,
};

export function SensorCards({ sensors, devices, inspect }) {
  if (!sensors.length) return <Empty>No sensors registered. Add a device and sensor in Sensor Management.</Empty>;
  const names = new Map(devices.map(device => [device.id, device.name]));
  return (
    <div className="iot-cards">
      {sensors.map(sensor => (
        <article key={sensor.id} className="iot-card">
          <div className="iot-card-top"><span>{names.get(sensor.device_id)}</span><Status>{sensor.status}</Status></div>
          <h3>{sensor.name}</h3>
          <p className="iot-measurement">
            {sensor.value == null ? '—' : valueText(sensor.value)} <span>{sensor.unit}</span>
          </p>
          <p className="iot-detail">{sensor.detail}</p>
          <div className="iot-card-foot">
            <span>{sensor.observed_at != null ? `Last reading ${dateTime(sensor.observed_at)}` : 'No readings yet'}</span>
            <button type="button" className="iot-link" onClick={() => inspect(sensor.id)}>View history</button>
          </div>
        </article>
      ))}
    </div>
  );
}
SensorCards.propTypes = { sensors: sensorList, devices: deviceList, inspect: PropTypes.func.isRequired };

export function MeasurementChart({ data, sensor, interval }) {
  const canvas = useRef(null);
  const hasMeasurements = data.points.some(point => point.samples);
  useEffect(() => {
    if (!hasMeasurements || !canvas.current) return undefined;
    const points = [];
    const gap = Math.max(interval * 3, data.bucket_seconds * 1.5);
    for (const point of data.points) {
      const x = point.timestamp * 1000;
      const previous = points[points.length - 1];
      if (previous && x - previous.x > gap * 1000) points.push({ x: previous.x + 1 });
      points.push({ ...point, x });
    }
    const series = (field, label, color, hidden = false) => ({
      label, borderColor: color, backgroundColor: color, hidden,
      data: points.map(point => ({ x: point.x, y: point[field] ?? null, point })),
      pointRadius: points.map(point => point.suspicious && field === 'average' ? 4 : 2),
      pointBackgroundColor: points.map(point => point.suspicious ? '#b45309' : color),
      pointHoverRadius: 5, borderWidth: field === 'average' ? 2 : 1.5,
    });
    const chart = new Chart(canvas.current, {
      type: 'line',
      data: { datasets: [
        { ...series('average', 'Mean', '#18694f'), fill: 'origin', backgroundColor: '#dcefe5' },
        series('minimum', 'Minimum', '#4a8c99', true),
        series('maximum', 'Maximum', '#9b5f3c', true),
      ] },
      options: {
        responsive: true, maintainAspectRatio: false, animation: false, spanGaps: false,
        interaction: { mode: 'nearest', intersect: false, axis: 'x' },
        scales: {
          x: {
            type: 'linear', min: data.start * 1000, max: data.end * 1000,
            grid: { display: false }, ticks: {
              maxTicksLimit: 6,
              callback: tick => new Intl.DateTimeFormat(undefined, data.end - data.start <= 86401
                ? { hour: 'numeric', minute: '2-digit' } : { month: 'short', day: 'numeric' }).format(tick),
            },
          },
          y: { title: { display: true, text: sensor.unit }, grid: { color: '#e5ece7' } },
        },
        plugins: {
          legend: { position: 'bottom' },
          tooltip: {
            callbacks: {
              title: items => dateTime(items[0].parsed.x / 1000),
              label: item => `${item.dataset.label} ${valueText(item.parsed.y)} ${sensor.unit}`,
              afterBody: items => {
                const point = items[0].raw.point;
                return `${point.samples} measured · ${point.suspicious} suspicious · ${point.unavailable} unavailable`;
              },
            },
          },
        },
      },
    });
    return () => chart.destroy();
  }, [data, sensor.unit, interval, hasMeasurements]);
  if (!hasMeasurements) return <Empty>No measurements in this range.</Empty>;
  return <div className="iot-chart"><canvas ref={canvas} role="img"
    aria-label={`Historical measurements for ${sensor.name} in ${sensor.unit}`} /></div>;
}
MeasurementChart.propTypes = {
  data: PropTypes.shape({
    start: PropTypes.number.isRequired, end: PropTypes.number.isRequired, bucket_seconds: PropTypes.number.isRequired,
    points: PropTypes.arrayOf(PropTypes.shape({
      timestamp: PropTypes.number.isRequired, samples: PropTypes.number.isRequired,
      average: PropTypes.number, minimum: PropTypes.number, maximum: PropTypes.number,
      suspicious: PropTypes.number, unavailable: PropTypes.number,
    })).isRequired,
  }).isRequired,
  sensor: sensorChannel.isRequired,
  interval: PropTypes.number.isRequired,
};
