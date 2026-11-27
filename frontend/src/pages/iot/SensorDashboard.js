import React, { useEffect, useState } from 'react';
import PropTypes from 'prop-types';
import { useSearchParams } from 'react-router-dom';
import Management from './Management';
import {
  DeviceSelect, Empty, MeasurementChart, PeriodFilter, SensorCards, SensorSelect, Status, Table,
} from './MonitoringViews';
import { dateTime, emptyFilter, filterReady, monitoringRequest, periodQuery, valueText } from './monitoringApi';
import { deviceList, sensorList } from './monitoringTypes';
import './SensorDashboard.css';

const SECTIONS = [
  ['overview', 'Overview'], ['live', 'Live Sensors'], ['management', 'Sensor Management'],
  ['reliability', 'Reliability Analytics'], ['security', 'Security Monitoring'], ['reports', 'Download Reports'],
];
const RELIABILITY = ['Reliable', 'Suspicious', 'Unavailable'];

function useMonitoringData(path, refresh = 0, delay = 0) {
  const [result, setResult] = useState(null);
  useEffect(() => {
    if (!path) return undefined;
    const controller = new AbortController();
    let timer;
    async function load() {
      try {
        const data = await monitoringRequest(path, { signal: controller.signal });
        if (!controller.signal.aborted) setResult({ path, data });
      } catch (error) {
        if (!controller.signal.aborted) {
          setResult(previous => ({ path, data: previous?.path === path ? previous.data : null, error: error.message }));
        }
      } finally {
        if (delay && !controller.signal.aborted) timer = window.setTimeout(load, delay);
      }
    }
    load();
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [path, refresh, delay]);
  return result?.path === path ? result : {};
}

function Overview({ devices, sensors, inspect, navigate }) {
  const measurements = [
    ['Devices online', devices.filter(device => device.connectivity === 'Online').length, devices.length],
    ['Registered sensors', sensors.length],
    ['Suspicious sensors', sensors.filter(sensor => sensor.status === 'Suspicious').length],
    ['Unavailable sensors', sensors.filter(sensor => sensor.status === 'Unavailable').length],
  ];
  return (
    <>
      <div className="iot-metrics">
        {measurements.map(([name, count, total]) => (
          <div className="iot-metric" key={name}>
            <span>{name}</span><strong>{count}{total != null && <small> / {total}</small>}</strong>
          </div>
        ))}
      </div>
      <div className="iot-panel">
        <div className="iot-panel-heading">
          <h3>Device connectivity</h3>
          <button className="iot-link" type="button" onClick={() => navigate('management')}>Manage devices</button>
        </div>
        <Table label="Device connectivity" empty="Register an ESP32 to start monitoring."
          headings={['Device', 'Zone', 'Status', 'Last received']}
          rows={devices.map(device => ({ id: device.id, cells: [
            device.name, device.zone, <Status>{device.connectivity}</Status>, dateTime(device.last_seen),
          ] }))} />
      </div>
      <div className="iot-panel-heading">
        <h3>Latest sensor readings</h3>
        {!!sensors.length && <button className="iot-link" type="button" onClick={() => navigate('live')}>View live sensors</button>}
      </div>
      <SensorCards sensors={sensors.slice(0, 3)} devices={devices} inspect={inspect} />
    </>
  );
}
Overview.propTypes = {
  devices: deviceList, sensors: sensorList, inspect: PropTypes.func.isRequired, navigate: PropTypes.func.isRequired,
};

function Live({ devices, sensors, inspect }) {
  const [deviceId, setDeviceId] = useState('');
  const selected = deviceId ? sensors.filter(sensor => sensor.device_id === deviceId) : sensors;
  return (
    <>
      <div className="iot-filters">
        <DeviceSelect devices={devices} value={deviceId} onChange={setDeviceId} all />
      </div>
      {selected.length || !deviceId ? <SensorCards sensors={selected} devices={devices} inspect={inspect} />
        : <Empty>No sensors registered to this device.</Empty>}
    </>
  );
}
Live.propTypes = { devices: deviceList, sensors: sensorList, inspect: PropTypes.func.isRequired };

function Analytics({ devices, sensors, selectedId, select }) {
  const [filter, setFilter] = useState(emptyFilter);
  const sensor = sensors.find(item => String(item.id) === selectedId) || sensors[0];
  const ready = filterReady(filter);
  const path = sensor && ready ? `/sensors/${sensor.id}/history?${periodQuery(filter)}` : null;
  const { data, error } = useMonitoringData(path);
  const device = devices.find(item => item.id === sensor?.device_id);
  return (
    <>
      <div className="iot-filters">
        <SensorSelect sensors={sensors} value={sensor?.id || ''} onChange={select} />
        <PeriodFilter filter={filter} onChange={setFilter} />
      </div>
      {!sensor && <Empty>Register a sensor to view historical analytics.</Empty>}
      {sensor && !ready && <Empty>Enter a start time and a later end time.</Empty>}
      {path && !data && !error && <p role="status" className="iot-detail">Loading history…</p>}
      {error && <p role="alert" className="iot-notice iot-error">{error}</p>}
      {data && (
        <>
          <article className="iot-panel">
            <div className="iot-panel-heading"><h3>{sensor.name}</h3><span>{device?.name}</span></div>
            <div className="iot-counts">
              {RELIABILITY.map(status => (
                <span key={status}><Status>{status}</Status> <strong>{data.counts[status]}</strong></span>
              ))}
            </div>
            <MeasurementChart data={data} sensor={sensor} interval={device?.interval_seconds || 60} />
          </article>
          <article className="iot-panel">
            <h3>Recent fault events</h3>
            <Table label="Recent fault events" empty="No fault events in this range."
              headings={['Time', 'Status', 'Value', 'Reason']}
              rows={data.events.map(event => ({ id: `${event.observed_at}-${event.code}`, cells: [
                dateTime(event.observed_at), <Status>{event.status}</Status>,
                event.value == null ? '—' : `${valueText(event.value)} ${sensor.unit}`, event.detail,
              ] }))} />
          </article>
        </>
      )}
    </>
  );
}
Analytics.propTypes = {
  devices: deviceList, sensors: sensorList, selectedId: PropTypes.string.isRequired, select: PropTypes.func.isRequired,
};

function Security({ devices }) {
  const [deviceId, setDeviceId] = useState('');
  const params = new URLSearchParams(deviceId ? { device_id: deviceId } : {});
  const { data, error } = useMonitoringData(`/security?${params}`, 0, 15000);
  return (
    <article className="iot-panel">
      <div className="iot-filters">
        <DeviceSelect devices={devices} value={deviceId} onChange={setDeviceId} all />
      </div>
      {error && <p role="alert" className="iot-notice iot-error">{error}</p>}
      {!data && !error && <p className="iot-detail" role="status">Loading security events…</p>}
      {data && <Table label="Recent security alerts" empty="No security alerts for the selected devices."
        headings={['Time', 'Device', 'Event', 'Detail']}
        rows={data.events.map(event => ({ id: `${event.device_id}-${event.occurred_at}-${event.code}`, cells: [
          dateTime(event.occurred_at), event.device, event.code.replaceAll('_', ' '), event.detail,
        ] }))} />}
    </article>
  );
}
Security.propTypes = { devices: deviceList };

function Downloads({ devices, sensors, csrf }) {
  const [filter, setFilter] = useState(emptyFilter);
  const [deviceId, setDeviceId] = useState('');
  const [sensorId, setSensorId] = useState('');
  const [status, setStatus] = useState('');
  const [format, setFormat] = useState('pdf');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null);
  const [revision, setRevision] = useState(0);
  const { data, error } = useMonitoringData('/reports', revision);
  const visibleSensors = deviceId ? sensors.filter(sensor => sensor.device_id === deviceId) : sensors;
  const ready = filterReady(filter);
  async function download(event) {
    event.preventDefault();
    setBusy(true);
    setMessage(null);
    const query = periodQuery(filter);
    if (deviceId) query.set('device_id', deviceId);
    if (sensorId) query.set('sensor_id', sensorId);
    if (status) query.set('status', status);
    try {
      await monitoringRequest(`/reports/${format}?${query}`, { method: 'POST', csrf, file: true });
      setMessage({ text: 'Report downloaded.' });
      setRevision(value => value + 1);
    } catch (error) {
      setMessage({ text: error.message, error: true });
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <form className="iot-panel iot-form" onSubmit={download}>
        <div className="iot-filters">
          <PeriodFilter filter={filter} onChange={setFilter} />
          <DeviceSelect devices={devices} value={deviceId} all onChange={value => {
            setDeviceId(value);
            setSensorId('');
          }} />
          <SensorSelect sensors={visibleSensors} value={sensorId} onChange={setSensorId} all />
          <label>Reliability
            <select value={status} onChange={event => setStatus(event.target.value)}>
              <option value="">All statuses</option>
              {RELIABILITY.map(value => <option key={value}>{value}</option>)}
            </select>
          </label>
          <label>File format
            <select value={format} onChange={event => setFormat(event.target.value)}>
              <option value="pdf">PDF</option><option value="xlsx">Excel (.xlsx)</option><option value="csv">CSV</option>
            </select>
          </label>
        </div>
        {!ready && <p className="iot-detail">Enter a start time and a later end time.</p>}
        <button className="iot-button" type="submit" disabled={busy || !ready}>
          {busy ? 'Generating report…' : 'Download report'}
        </button>
        {message && <p role={message.error ? 'alert' : 'status'}
          className={`iot-notice ${message.error ? 'iot-error' : ''}`}>{message.text}</p>}
      </form>
      <article className="iot-panel">
        <h3>Recently generated reports</h3>
        {error && <p role="alert" className="iot-notice iot-error">{error}</p>}
        {!data && !error && <p role="status" className="iot-detail">Loading report history…</p>}
        {data && <Table label="Recently generated reports" empty="No reports generated yet."
          headings={['Generated', 'Format', 'Time range', 'Reliability', 'Results']}
          rows={data.reports.map(report => ({ id: report.id, cells: [
            dateTime(report.generated_at), report.format.toUpperCase(),
            `${dateTime(report.filters.start)} to ${dateTime(report.filters.end)}`,
            report.filters.status || 'All statuses', report.result_count,
          ] }))} />}
      </article>
    </>
  );
}
Downloads.propTypes = { devices: deviceList, sensors: sensorList, csrf: PropTypes.string.isRequired };

export default function SensorDashboard() {
  const [parameters, setParameters] = useSearchParams();
  const selection = SECTIONS.find(([id]) => id === parameters.get('section')) || SECTIONS[0];
  const [section, title] = selection;
  const navigate = id => setParameters({ section: id });
  const [selectedId, select] = useState('');
  const [refreshCount, setRefreshCount] = useState(0);
  const { data, error } = useMonitoringData('/overview', refreshCount, 5000);
  const refresh = () => setRefreshCount(value => value + 1);
  const inspect = id => { select(String(id)); navigate('reliability'); };

  return (
    <main className="iot-dashboard">
      <div className="iot-banner">
        <div className="iot-shell iot-banner-inner">
          <div>
            <h1>Sensor Monitoring</h1>
            <p>Field measurements, device health, and data reliability</p>
          </div>
          {data && <div className="iot-sync">
            <span className={error ? 'iot-sync-delayed' : ''} />
            {error ? 'Updates delayed' : `Synced ${dateTime(data.server_time)}`}
          </div>}
        </div>
      </div>
      <div className="iot-shell iot-layout">
        <label className="agri-view-picker">
          Monitoring view
          <select value={section} onChange={event => navigate(event.target.value)}>
            {SECTIONS.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
          </select>
        </label>
        <section className="iot-content" aria-labelledby="iot-section-title">
          <h2 id="iot-section-title">{title}</h2>
          {error && <p className="iot-notice iot-error" role="alert">{error}
            <button type="button" className="iot-link" onClick={refresh}>Retry</button>
          </p>}
          {!data && !error && <p role="status" className="iot-detail">Loading sensor monitoring…</p>}
          {data && section === 'overview' && <Overview {...data} inspect={inspect} navigate={navigate} />}
          {data && section === 'live' && <Live {...data} inspect={inspect} />}
          {data && section === 'management' && <Management {...data} refresh={refresh} />}
          {data && section === 'reliability' && <Analytics {...data} selectedId={selectedId} select={select} />}
          {data && section === 'security' && <Security devices={data.devices} />}
          {data && section === 'reports' && <Downloads {...data} />}
        </section>
      </div>
    </main>
  );
}
