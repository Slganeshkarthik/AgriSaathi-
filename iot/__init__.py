from functools import wraps
import hmac
from io import BytesIO
import json
import os
import secrets
import time
from uuid import uuid4

import click
from flask import Blueprint, current_app, g, jsonify, request, send_file, session
from flask.cli import AppGroup
from werkzeug.middleware.proxy_fix import ProxyFix

from .catalog import CATALOG, pin_available, profile_for
from .db import close_db, get_db, migrate
from .protocol import device_key, ingest, master_key
from .queries import STATUSES, date_range, history, report_rows, security_events
from .reliability import due_at, record_missing
from .reports import ENCODERS, FORMATS, sections

api = Blueprint("iot", __name__, url_prefix="/api/iot")
api.add_url_rule("/ingest", methods=["POST"], view_func=ingest)


def fail(message, status=400):
    return jsonify(message=message), status


def dashboard_access(view):
    @wraps(view)
    def authorize(*args, **kwargs):
        username = session.get("username")
        if not username or session.get("is_admin"):
            return fail("Sign in with your AgriConnect account.", 401)
        user = get_db().execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()
        if not user:
            return fail("Sign in with your AgriConnect account.", 401)
        g.iot_owner = user["id"]
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            token = session.get("iot_csrf")
            supplied = request.headers.get("X-IoT-CSRF", "")
            if not token or not hmac.compare_digest(token.encode("ascii"), supplied.encode("utf-8")):
                return fail("Refresh the dashboard and try again.", 403)
        try:
            return view(*args, **kwargs)
        except ValueError as error:
            if get_db().in_transaction:
                get_db().rollback()
            return fail(str(error))
    return authorize


@api.after_request
def disable_caching(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


def read_form():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValueError("Send a JSON object.")
    return data


def label(data, field):
    raw = data.get(field)
    value = raw.strip() if isinstance(raw, str) else ""
    if (not 1 <= len(value) <= 80
            or any(ord(c) < 32 or 0xD800 <= ord(c) <= 0xDFFF or ord(c) in (0xFFFE, 0xFFFF)
                   for c in value)):
        raise ValueError(f"{field.capitalize()} must contain 1 to 80 printable characters.")
    return value


def owned_device(db, device_id, owner_id=None):
    return db.execute("SELECT * FROM iot_devices WHERE id = ? AND owner_id = ?",
                      (device_id, g.iot_owner if owner_id is None else owner_id)).fetchone()


def owned_sensor(db, sensor_id, device_id=None, owner_id=None):
    if not 0 < sensor_id <= 2**63 - 1:
        return None
    return db.execute(
        """SELECT s.* FROM iot_sensors s JOIN iot_devices d ON d.id = s.device_id
           WHERE s.id = ? AND d.owner_id = ? AND (? IS NULL OR s.device_id = ?)""",
        (sensor_id, g.iot_owner if owner_id is None else owner_id, device_id, device_id),
    ).fetchone()


@api.get("/overview")
@dashboard_access
def overview():
    db = get_db()
    now = int(time.time())
    devices = {}
    for row in db.execute(
        """SELECT id, name, zone, interval_seconds, active, provisioned_at, last_seen, created_at
           FROM iot_devices WHERE owner_id = ? ORDER BY created_at, id""", (g.iot_owner,),
    ):
        if not row["active"]:
            connectivity = "Disabled"
        elif row["provisioned_at"] is None:
            connectivity = "Awaiting provisioning"
        elif row["last_seen"] is None:
            connectivity = "Awaiting readings" if now < row["provisioned_at"] + 3 * row["interval_seconds"] else "Offline"
        else:
            connectivity = "Online" if now < row["last_seen"] + 3 * row["interval_seconds"] else "Offline"
        devices[row["id"]] = dict(row, connectivity=connectivity)
    sensors = []
    for row in db.execute(
        """SELECT s.*, r.value, r.observed_at, r.received_at, a.status, a.code, a.detail
           FROM iot_devices d JOIN iot_sensors s ON s.device_id = d.id
           LEFT JOIN iot_readings r ON r.id = (
               SELECT id FROM iot_readings WHERE sensor_id = s.id ORDER BY observed_at DESC LIMIT 1
           )
           LEFT JOIN iot_reliability a ON a.reading_id = r.id
           WHERE d.owner_id = ? ORDER BY s.id""", (g.iot_owner,),
    ):
        sensor = dict(row)
        device = devices.get(row["device_id"])
        if device is None:
            continue
        reason = None
        if not row["active"] or not device["active"]:
            reason = "Sensor or device is disabled."
        elif device["provisioned_at"] is None:
            reason = "Device is awaiting provisioning."
        elif now >= due_at(row["active_since"], device["provisioned_at"],
                           row["received_at"], device["interval_seconds"]):
            reason = "No recent measurement was received."
        elif (row["received_at"] is None
              or row["received_at"] < max(row["active_since"], device["provisioned_at"])):
            reason = "Waiting for a new measurement."
        if reason:
            sensor.update(status="Unavailable", detail=reason, code="unavailable")
        sensors.append(sensor)
    if "iot_csrf" not in session:
        session["iot_csrf"] = secrets.token_urlsafe(32)
    return jsonify(devices=list(devices.values()), sensors=sensors, catalog=CATALOG,
                   csrf=session["iot_csrf"], server_time=now)


@api.post("/devices")
@dashboard_access
def create_device():
    data = read_form()
    name, zone = label(data, "name"), label(data, "zone")
    interval = data.get("interval_seconds")
    if type(interval) is not int or not 5 <= interval <= 86400:
        return fail("Choose a reporting interval from 5 to 86,400 seconds.")
    device_id = uuid4().hex
    db = get_db()
    with db:
        db.execute(
            """INSERT INTO iot_devices (id, owner_id, name, zone, interval_seconds, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (device_id, g.iot_owner, name, zone, interval, int(time.time())),
        )
    return jsonify(id=device_id), 201


@api.patch("/devices/<device_id>")
@dashboard_access
def set_device_state(device_id):
    data = read_form()
    active = data.get("active")
    if type(active) is not bool:
        return fail("Choose whether the device is active.")
    db = get_db()
    with db:
        db.execute("BEGIN IMMEDIATE")
        device = owned_device(db, device_id)
        if not device:
            return fail("Device not found.", 404)
        if not active and device["active"]:
            record_missing(db, int(time.time()), device_id=device_id)
        if active and not device["active"]:
            db.execute("UPDATE iot_sensors SET active_since = ? WHERE device_id = ? AND active = 1",
                       (int(time.time()), device_id))
            db.execute("UPDATE iot_devices SET last_seen = NULL WHERE id = ?", (device_id,))
        db.execute("UPDATE iot_devices SET active = ? WHERE id = ?", (active, device_id))
    return jsonify(active=active)


@api.post("/devices/<device_id>/sensors")
@dashboard_access
def create_sensor(device_id):
    data = read_form()
    name = label(data, "name")
    profile_id = data.get("profile")
    profile = CATALOG.get(profile_id) if isinstance(profile_id, str) else None
    gpio = data.get("gpio")
    if not profile or type(gpio) is not int or gpio not in profile["pins"]:
        return fail("Select a compatible channel type and GPIO.")
    db = get_db()
    with db:
        db.execute("BEGIN IMMEDIATE")
        if not owned_device(db, device_id):
            return fail("Device not found.", 404)
        if not pin_available(db, device_id, gpio, profile):
            return fail("This GPIO is already used by an incompatible or duplicate channel.", 409)
        row = db.execute(
            """INSERT INTO iot_sensors (device_id, name, hardware, kind, unit, gpio, active_since)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (device_id, name, profile["hardware"], profile["kind"], profile["unit"], gpio, int(time.time())),
        )
    return jsonify(id=row.lastrowid), 201


@api.patch("/sensors/<int:sensor_id>")
@dashboard_access
def set_sensor_state(sensor_id):
    data = read_form()
    active = data.get("active")
    if type(active) is not bool:
        return fail("Choose whether the sensor is active.")
    db = get_db()
    with db:
        db.execute("BEGIN IMMEDIATE")
        sensor = owned_sensor(db, sensor_id)
        if not sensor:
            return fail("Sensor not found.", 404)
        if not active and sensor["active"]:
            record_missing(db, int(time.time()), sensor_id=sensor_id)
        if active and not sensor["active"] and not pin_available(
            db, sensor["device_id"], sensor["gpio"], profile_for(sensor), sensor_id,
        ):
            return fail("This GPIO is already used by an incompatible or duplicate channel.", 409)
        started = int(time.time()) if active and not sensor["active"] else sensor["active_since"]
        db.execute("UPDATE iot_sensors SET active = ?, active_since = ? WHERE id = ?",
                   (active, started, sensor_id))
    return jsonify(active=active)


@api.get("/sensors/<int:sensor_id>/history")
@dashboard_access
def sensor_history(sensor_id):
    db = get_db()
    if not owned_sensor(db, sensor_id):
        return fail("Sensor not found.", 404)
    now = int(time.time())
    start, end = date_range(now)
    with db:
        db.execute("BEGIN IMMEDIATE")
        record_missing(db, now, sensor_id=sensor_id)
    with db:
        db.execute("BEGIN")
        data = history(db, sensor_id, start, end)
    return jsonify(data)


@api.get("/security")
@dashboard_access
def security():
    db = get_db()
    device_id = request.args.get("device_id") or None
    if device_id and not owned_device(db, device_id):
        return fail("Device not found.", 404)
    return jsonify(events=[dict(row) for row in security_events(db, g.iot_owner, device_id=device_id)])


@api.get("/reports")
@dashboard_access
def reports():
    rows = get_db().execute(
        """SELECT id, generated_at, format, filters, result_count FROM iot_reports
           WHERE owner_id = ? ORDER BY generated_at DESC, rowid DESC LIMIT 20""", (g.iot_owner,),
    )
    return jsonify(reports=[dict(row, filters=json.loads(row["filters"])) for row in rows])


@api.post("/reports/<format_name>")
@dashboard_access
def download_report(format_name):
    device_id = request.args.get("device_id") or None
    sensor_id = request.args.get("sensor_id", type=int)
    status = request.args.get("status") or None
    if request.args.get("sensor_id") and sensor_id is None:
        return fail("Choose a valid sensor.")
    now = int(time.time())
    return export_report(g.iot_owner, format_name, now, device_id=device_id, sensor_id=sensor_id, status=status)


def export_report(owner_id, format_name, now, start=None, end=None, *, device_id=None, sensor_id=None, status=None):
    if format_name not in FORMATS:
        return fail("Choose CSV, XLSX, or PDF.")
    db = get_db()
    if device_id and not owned_device(db, device_id, owner_id):
        return fail("Device not found.", 404)
    if sensor_id is not None:
        sensor = owned_sensor(db, sensor_id, device_id, owner_id)
        if not sensor:
            return fail("Sensor not found.", 404)
        device_id = sensor["device_id"]
    if status and status not in STATUSES:
        return fail("Choose a valid reliability status.")
    if start is None:
        start, end = date_range(now)
    filters = dict(start=start, end=end, device_id=device_id, sensor_id=sensor_id, status=status)
    mime, limit = FORMATS[format_name]
    with db:
        db.execute("BEGIN IMMEDIATE")
        record_missing(db, now, owner_id=owner_id, device_id=device_id)
        rows = report_rows(db, owner_id, filters, limit + 1)
        alerts = security_events(db, owner_id, start, end, device_id, limit + 1)
    if len(rows) > limit or len(alerts) > limit:
        return fail(f"This format supports up to {limit:,} results per section. Narrow the report filters.", 413)
    content = ENCODERS[format_name](sections(filters, rows, alerts))
    report_id = uuid4().hex
    with db:
        db.execute(
            "INSERT INTO iot_reports (id, owner_id, generated_at, format, filters, result_count) VALUES (?, ?, ?, ?, ?, ?)",
            (report_id, owner_id, now, format_name, json.dumps(filters), len(rows)),
        )
    return send_file(BytesIO(content), mimetype=mime, as_attachment=True,
                     download_name=f"agriconnect-sensors-{report_id[:8]}.{format_name}")


iot_cli = AppGroup("iot", help="Manage AgriConnect IoT monitoring.")


@iot_cli.command("migrate")
def migrate_command():
    migrate(current_app.extensions["iot_db_path"]())
    click.echo("IoT migrations applied.")


@iot_cli.command("provision")
@click.argument("device_id")
@click.option("--rotate", is_flag=True, help="Replace an existing device key.")
def provision_command(device_id, rotate):
    master = master_key()
    if not master:
        raise click.ClickException("Set IOT_DEVICE_MASTER_KEY to a persistent 32-byte hexadecimal secret.")
    db = get_db()
    seed = secrets.token_hex(32)
    with db:
        db.execute("BEGIN IMMEDIATE")
        device = db.execute("SELECT credential_seed FROM iot_devices WHERE id = ?", (device_id,)).fetchone()
        if not device:
            raise click.ClickException("Device not found.")
        if device["credential_seed"] and not rotate:
            raise click.ClickException("Device already provisioned. Use --rotate to replace its key.")
        db.execute("UPDATE iot_devices SET credential_seed = ?, provisioned_at = ?, last_seen = NULL WHERE id = ?",
                   (seed, int(time.time()), device_id))
    click.echo(f"Device key (hex): {device_key(master, device_id, seed).hex()}")


@iot_cli.command("check-missing")
def check_missing_command():
    db = get_db()
    now = int(time.time())
    with db:
        db.execute("BEGIN IMMEDIATE")
        count = record_missing(db, now)
        db.execute("DELETE FROM iot_nonces WHERE expires_at < ?", (now,))
    click.echo(f"Recorded {count} missing sensor events.")


def register_iot(app, db_path):
    app.extensions["iot_db_path"] = db_path
    app.config["IOT_DEVICE_MASTER_KEY"] = os.environ.get("IOT_DEVICE_MASTER_KEY", "")
    if os.environ.get("IOT_TRUST_TLS_PROXY") == "1":
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=0, x_proto=1)
    app.register_blueprint(api)
    app.teardown_appcontext(close_db)
    app.cli.add_command(iot_cli)
