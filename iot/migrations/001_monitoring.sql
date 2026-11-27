CREATE TABLE IF NOT EXISTS iot_devices (
    id TEXT PRIMARY KEY,
    owner_id INTEGER NOT NULL REFERENCES users(id),
    name TEXT NOT NULL,
    zone TEXT NOT NULL,
    interval_seconds INTEGER NOT NULL CHECK (interval_seconds BETWEEN 5 AND 86400),
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    created_at INTEGER NOT NULL,
    credential_seed TEXT,
    provisioned_at INTEGER,
    last_seen INTEGER
);

CREATE INDEX IF NOT EXISTS iot_devices_owner ON iot_devices(owner_id, id);

CREATE TABLE IF NOT EXISTS iot_sensors (
    id INTEGER PRIMARY KEY,
    device_id TEXT NOT NULL REFERENCES iot_devices(id),
    name TEXT NOT NULL,
    hardware TEXT NOT NULL,
    kind TEXT NOT NULL,
    unit TEXT NOT NULL,
    gpio INTEGER NOT NULL,
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    active_since INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS iot_sensors_device ON iot_sensors(device_id, gpio);
CREATE UNIQUE INDEX IF NOT EXISTS iot_sensors_active_channel
    ON iot_sensors(device_id, gpio, kind) WHERE active = 1;

CREATE TABLE IF NOT EXISTS iot_readings (
    id INTEGER PRIMARY KEY,
    sensor_id INTEGER NOT NULL REFERENCES iot_sensors(id),
    observed_at INTEGER NOT NULL,
    received_at INTEGER NOT NULL,
    value REAL NOT NULL,
    UNIQUE (sensor_id, observed_at)
);

CREATE TABLE IF NOT EXISTS iot_reliability (
    id INTEGER PRIMARY KEY,
    sensor_id INTEGER NOT NULL REFERENCES iot_sensors(id),
    observed_at INTEGER NOT NULL,
    reading_id INTEGER UNIQUE REFERENCES iot_readings(id),
    status TEXT NOT NULL CHECK (status IN ('Reliable', 'Suspicious', 'Unavailable')),
    code TEXT NOT NULL,
    detail TEXT NOT NULL,
    CHECK ((status = 'Unavailable') = (reading_id IS NULL))
);

CREATE INDEX IF NOT EXISTS iot_reliability_sensor_time
    ON iot_reliability(sensor_id, observed_at);
CREATE UNIQUE INDEX IF NOT EXISTS iot_missing_sensor_time
    ON iot_reliability(sensor_id, observed_at) WHERE reading_id IS NULL;

CREATE TABLE IF NOT EXISTS iot_security_events (
    id INTEGER PRIMARY KEY,
    device_id TEXT REFERENCES iot_devices(id),
    occurred_at INTEGER NOT NULL,
    code TEXT NOT NULL,
    detail TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS iot_security_device_time
    ON iot_security_events(device_id, occurred_at);

CREATE TABLE IF NOT EXISTS iot_nonces (
    device_id TEXT NOT NULL REFERENCES iot_devices(id),
    nonce TEXT NOT NULL,
    expires_at INTEGER NOT NULL,
    PRIMARY KEY (device_id, nonce)
);

CREATE INDEX IF NOT EXISTS iot_nonces_expiration ON iot_nonces(expires_at);

CREATE TABLE IF NOT EXISTS iot_reports (
    id TEXT PRIMARY KEY,
    owner_id INTEGER NOT NULL REFERENCES users(id),
    generated_at INTEGER NOT NULL,
    format TEXT NOT NULL CHECK (format IN ('csv', 'xlsx', 'pdf')),
    filters TEXT NOT NULL,
    result_count INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS iot_reports_owner_time ON iot_reports(owner_id, generated_at);
