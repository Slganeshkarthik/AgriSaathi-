"""Authenticated ESP32 ingestion. Device keys are derived and provisioned out of band."""

from hashlib import sha256
import hmac
import json
import math
import re
import time

from flask import current_app, jsonify, request
from werkzeug.exceptions import RequestEntityTooLarge

from .catalog import profile_for
from .db import get_db
from .reliability import assess_reading, reconsider_recent_context, record_missing

WINDOW = 300
MAX_PAYLOAD = 16 * 1024


def master_key():
    raw = current_app.config.get("IOT_DEVICE_MASTER_KEY", "")
    if re.fullmatch(r"[a-fA-F0-9]{64}", raw):
        return bytes.fromhex(raw)
    return None


def device_key(master, device_id, seed):
    return hmac.digest(master, f"agriconnect/iot/v1/{device_id}/{seed}".encode("ascii"), "sha256")


def sign(key, device_id, timestamp, nonce, body):
    digest = sha256(body).hexdigest()
    message = f"agriconnect-iot-v1\n{device_id}\n{timestamp}\n{nonce}\n{digest}"
    return hmac.new(key, message.encode("ascii"), sha256).hexdigest()


def security_event(db, device_id, now, code, detail):
    # Coalesce repeat failures from the same source category within a minute.
    prior = db.execute(
        """SELECT 1 FROM iot_security_events
           WHERE device_id IS ? AND code = ? AND occurred_at > ? LIMIT 1""",
        (device_id, code, now - 60),
    ).fetchone()
    if not prior:
        db.execute(
            "INSERT INTO iot_security_events (device_id, occurred_at, code, detail) VALUES (?, ?, ?, ?)",
            (device_id, now, code, detail),
        )


def reject(db, device_id, now, code, detail, status):
    security_event(db, device_id, now, code, detail)
    current_app.logger.warning("IoT ingest rejected: %s (device %s)", code, device_id or "unknown")
    return jsonify(message=detail), status


def unique_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("JSON object contains duplicate fields.")
    return result


def validate_readings(db, device_id, body, timestamp):
    try:
        data = json.loads(body.decode("utf-8"), object_pairs_hook=unique_fields)
    except (ValueError, RecursionError):
        raise ValueError("Send a valid UTF-8 JSON object with unique fields.") from None
    if not isinstance(data, dict) or set(data) != {"readings"} or not isinstance(data["readings"], list):
        raise ValueError("Send a readings array.")
    if not 1 <= len(data["readings"]) <= 64:
        raise ValueError("Send between 1 and 64 readings per request.")
    sensors = {
        row["id"]: row for row in db.execute(
            """SELECT s.*, d.owner_id, d.zone, d.interval_seconds, d.provisioned_at,
                      (SELECT max(r.observed_at) FROM iot_readings r WHERE r.sensor_id = s.id) AS latest
               FROM iot_sensors s JOIN iot_devices d ON d.id = s.device_id
               WHERE s.device_id = ? AND s.active = 1""", (device_id,),
        )
    }
    accepted = {}
    for reading in data["readings"]:
        if not isinstance(reading, dict) or set(reading) != {"sensor_id", "value"}:
            raise ValueError("Each reading needs a sensor_id and value.")
        sensor_id, value = reading["sensor_id"], reading["value"]
        sensor = sensors.get(sensor_id) if type(sensor_id) is int else None
        if sensor is None or sensor_id in accepted:
            raise ValueError("Each sensor must be active, belong to this device, and appear once per request.")
        profile = profile_for(sensor)
        if (type(value) not in (int, float) or not profile["min"] <= value <= profile["max"]
                or not math.isfinite(value)):
            raise ValueError(f"Sensor {sensor_id} requires a finite value from {profile['min']} to {profile['max']}.")
        if sensor["latest"] is not None and timestamp <= sensor["latest"]:
            raise ValueError(f"Sensor {sensor_id} requires a sample newer than its last reading.")
        accepted[sensor_id] = sensor, value
    return list(accepted.values())


def ingest():
    db = get_db()
    now = int(time.time())
    device_id = request.headers.get("X-Device-Id", "")
    timestamp = request.headers.get("X-Timestamp", "")
    nonce = request.headers.get("X-Nonce", "")
    signature = request.headers.get("X-Signature", "")
    body = None
    if request.is_secure:
        try:
            body = request.stream.read(MAX_PAYLOAD + 1) if request.is_json and (
                request.content_length is None or request.content_length <= MAX_PAYLOAD
            ) else None
        except RequestEntityTooLarge:
            pass
    with db:
        db.execute("BEGIN IMMEDIATE")
        device = None
        if re.fullmatch(r"[a-f0-9]{32}", device_id):
            device = db.execute("SELECT * FROM iot_devices WHERE id = ?", (device_id,)).fetchone()
        logged_id = device_id if device else None
        if not request.is_secure:
            return reject(db, logged_id, now, "tls_required", "HTTPS is required.", 403)
        master = master_key()
        if not master:
            return jsonify(message="Device provisioning is unavailable."), 503
        if (not device or not device["active"] or not device["credential_seed"]
                or not re.fullmatch(r"[0-9]{1,11}", timestamp)
                or not re.fullmatch(r"[a-f0-9]{32,64}", nonce)
                or not re.fullmatch(r"[a-f0-9]{64}", signature)):
            return reject(db, logged_id, now, "authentication", "Device authentication failed.", 401)
        if body is None or len(body) > MAX_PAYLOAD:
            return reject(db, logged_id, now, "invalid_payload", "Send a JSON request of at most 16 KiB.", 400)
        key = device_key(master, device_id, device["credential_seed"])
        if not hmac.compare_digest(signature, sign(key, device_id, timestamp, nonce, body)):
            return reject(db, logged_id, now, "integrity", "Device authentication failed.", 401)
        observed_at = int(timestamp)
        if abs(now - observed_at) > WINDOW:
            return reject(db, logged_id, now, "stale_timestamp", "Request timestamp is outside the accepted window.", 401)
        db.execute("DELETE FROM iot_nonces WHERE expires_at < ?", (now,))
        reserved = db.execute(
            "INSERT OR IGNORE INTO iot_nonces (device_id, nonce, expires_at) VALUES (?, ?, ?)",
            (device_id, nonce, observed_at + WINDOW),
        )
        if not reserved.rowcount:
            return reject(db, logged_id, now, "replay", "Request nonce was already used.", 409)
        try:
            readings = validate_readings(db, device_id, body, observed_at)
        except ValueError as error:
            return reject(db, logged_id, now, "invalid_readings", str(error), 400)

        record_missing(db, now, device_id=device_id)
        inserted = []
        for sensor, value in readings:
            row = db.execute(
                "INSERT INTO iot_readings (sensor_id, observed_at, received_at, value) VALUES (?, ?, ?, ?)",
                (sensor["id"], observed_at, now, value),
            )
            inserted.append((row.lastrowid, sensor, value))
        for reading_id, sensor, value in inserted:
            assess_reading(db, reading_id, sensor, observed_at, value)
        for _, sensor, _ in inserted:
            reconsider_recent_context(db, sensor, observed_at)
        db.execute("UPDATE iot_devices SET last_seen = ? WHERE id = ?", (now, device_id))
    return jsonify(accepted=len(inserted)), 201
