import React, { useState } from 'react';
import PropTypes from 'prop-types';
import { DeviceSelect, Empty, Status, Table } from './MonitoringViews';
import { monitoringRequest } from './monitoringApi';
import { deviceList, sensorList } from './monitoringTypes';

export default function Management({ devices, sensors, catalog, csrf, refresh }) {
  const [deviceId, setDeviceId] = useState('');
  const [profileId, setProfileId] = useState('');
  const [pending, setPending] = useState(false);
  const [notice, setNotice] = useState(null);
  const profile = catalog[profileId];

  async function save(path, method, body, message, next) {
    setPending(true);
    setNotice(null);
    try {
      const result = await monitoringRequest(path, { method, body, csrf });
      next?.(result);
      setNotice({ text: message });
      refresh();
    } catch (error) {
      setNotice({ text: error.message, error: true });
    } finally {
      setPending(false);
    }
  }

  function addDevice(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = new FormData(form);
    save('/devices', 'POST', {
      name: values.get('name'), zone: values.get('zone'),
      interval_seconds: Number(values.get('interval')),
    }, 'Device registered. Provision its key on the server before sending readings.', result => {
      form.reset();
      setDeviceId(result.id);
    });
  }

  function addSensor(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = new FormData(form);
    save(`/devices/${deviceId}/sensors`, 'POST', {
      name: values.get('name'), gpio: Number(values.get('gpio')), profile: profileId,
    }, 'Sensor channel registered.', () => {
      form.reset();
      setProfileId('');
    });
  }

  function toggle(path, active, kind) {
    save(path, 'PATCH', { active: !active }, `${kind} ${active ? 'disabled' : 'enabled'}.`);
  }

  return (
    <>
      {notice && <p role={notice.error ? 'alert' : 'status'}
        className={`iot-notice ${notice.error ? 'iot-error' : ''}`}>{notice.text}</p>}
      <div className="iot-columns">
        <form className="iot-panel iot-form" onSubmit={addDevice}>
          <h3>Register an ESP32</h3>
          <label>Device name<input name="name" maxLength={80} required placeholder="Greenhouse controller" /></label>
          <label>Monitoring zone<input name="zone" maxLength={80} required placeholder="Greenhouse A" /></label>
          <label>Reporting interval (seconds)
            <input name="interval" type="number" min={5} max={86400} defaultValue={60} required />
          </label>
          <p className="iot-detail">Use the same zone name for devices measuring comparable conditions.</p>
          <button type="submit" className="iot-button" disabled={pending}>Register device</button>
        </form>
        <form className="iot-panel iot-form" onSubmit={addSensor}>
          <h3>Register a sensor channel</h3>
          {devices.length ? (
            <>
              <DeviceSelect devices={devices} value={deviceId} onChange={setDeviceId} />
              <label>Sensor name<input name="name" maxLength={80} required placeholder="Canopy temperature" /></label>
              <label>Sensor type
                <select value={profileId} onChange={event => setProfileId(event.target.value)} required>
                  <option value="">Select a type</option>
                  {Object.entries(catalog).map(([id, channel]) => (
                    <option key={id} value={id}>{channel.label} · {channel.unit}</option>
                  ))}
                </select>
              </label>
              <label>Data GPIO
                <select name="gpio" key={profileId} required disabled={!profile}>
                  <option value="">Select a compatible pin</option>
                  {profile?.pins.map(pin => <option key={pin} value={pin}>GPIO {pin}</option>)}
                </select>
              </label>
              {profile?.hardware === 'dht22' && <p className="iot-detail">
                Temperature and humidity channels may share the GPIO of one DHT22.
              </p>}
              <button type="submit" className="iot-button" disabled={pending || !profile}>Register sensor</button>
            </>
          ) : <Empty>Register a device to add its sensor channels.</Empty>}
        </form>
      </div>
      <div className="iot-panel">
        <h3>Registered devices</h3>
        <Table
          label="Registered devices" empty="No devices registered."
          headings={['Device', 'Device ID', 'Zone', 'Interval', 'Status', 'Action']}
          rows={devices.map(device => ({
            id: device.id,
            cells: [device.name, <code>{device.id}</code>, device.zone, `${device.interval_seconds} s`,
              <Status>{device.connectivity}</Status>,
              <button type="button" className="iot-link" disabled={pending}
                onClick={() => toggle(`/devices/${device.id}`, device.active, 'Device')}>
                {device.active ? 'Disable' : 'Enable'}
              </button>],
          }))}
        />
      </div>
      <div className="iot-panel">
        <h3>Registered sensor channels</h3>
        <Table
          label="Registered sensor channels" empty="No sensors registered."
          headings={['Sensor', 'ID', 'Device', 'Type', 'Unit', 'GPIO', 'Status', 'Action']}
          rows={sensors.map(sensor => ({
            id: sensor.id,
            cells: [sensor.name, sensor.id, devices.find(device => device.id === sensor.device_id)?.name,
              catalog[`${sensor.hardware}_${sensor.kind}`]?.label, sensor.unit, sensor.gpio,
              <Status>{sensor.active ? 'Active' : 'Disabled'}</Status>,
              <button type="button" className="iot-link" disabled={pending}
                onClick={() => toggle(`/sensors/${sensor.id}`, sensor.active, 'Sensor')}>
                {sensor.active ? 'Disable' : 'Enable'}
              </button>],
          }))}
        />
      </div>
    </>
  );
}

Management.propTypes = {
  devices: deviceList, sensors: sensorList, csrf: PropTypes.string.isRequired, refresh: PropTypes.func.isRequired,
  catalog: PropTypes.objectOf(PropTypes.shape({
    label: PropTypes.string.isRequired,
    hardware: PropTypes.string.isRequired,
    unit: PropTypes.string.isRequired,
    pins: PropTypes.arrayOf(PropTypes.number).isRequired,
  })).isRequired,
};
