from flask import request

STATUSES = ("Reliable", "Suspicious", "Unavailable")
PERIODS = {"hour": 3600, "day": 86400, "week": 604800}
MAX_RANGE = 366 * 86400


def date_range(now):
    period = request.args.get("period", "day")
    if period in PERIODS:
        return now - PERIODS[period], now + 1
    if period != "custom":
        raise ValueError("Choose hourly, daily, weekly, or custom.")
    try:
        start = int(request.args["start"])
        end = int(request.args["end"])
    except (KeyError, ValueError):
        raise ValueError("Custom ranges need start and end times in UTC Unix seconds.") from None
    if not 0 <= start < end <= 253402300799 or end - start > MAX_RANGE:
        raise ValueError("Choose a valid date range of up to 366 days.")
    return start, end


def security_events(db, owner_id, start=0, end=253402300799, device_id=None, limit=100):
    return db.execute(
        """SELECT e.occurred_at, e.code, e.detail, d.id AS device_id, d.name AS device
           FROM iot_devices d JOIN iot_security_events e ON e.device_id = d.id
           WHERE d.owner_id = ? AND e.occurred_at >= ? AND e.occurred_at < ?
               AND (? IS NULL OR d.id = ?)
           ORDER BY e.occurred_at DESC, e.id DESC LIMIT ?""",
        (owner_id, start, end, device_id, device_id, limit),
    ).fetchall()


def history(db, sensor_id, start, end):
    width = max(1, (end - start + 239) // 240)
    rows = db.execute(
        """SELECT (a.observed_at - ?) / ? AS bucket, AVG(r.value) AS average,
                  MIN(r.value) AS minimum, MAX(r.value) AS maximum, COUNT(r.id) AS samples,
                  SUM(a.status = 'Reliable') AS reliable, SUM(a.status = 'Suspicious') AS suspicious,
                  SUM(a.status = 'Unavailable') AS unavailable
           FROM iot_reliability a LEFT JOIN iot_readings r ON r.id = a.reading_id
           WHERE a.sensor_id = ? AND a.observed_at >= ? AND a.observed_at < ?
           GROUP BY bucket ORDER BY bucket""",
        (start, width, sensor_id, start, end),
    ).fetchall()
    points = [dict(row, timestamp=start + row["bucket"] * width) for row in rows]
    events = db.execute(
        """SELECT a.observed_at, a.status, a.code, a.detail, r.value
           FROM iot_reliability a LEFT JOIN iot_readings r ON r.id = a.reading_id
           WHERE a.sensor_id = ? AND a.observed_at >= ? AND a.observed_at < ? AND a.status != 'Reliable'
           ORDER BY a.observed_at DESC, a.id DESC LIMIT 50""",
        (sensor_id, start, end),
    ).fetchall()
    counts = {status: sum(point[status.lower()] for point in points) for status in STATUSES}
    return dict(points=points, events=[dict(row) for row in events], counts=counts,
                start=start, end=end, bucket_seconds=width)


def report_rows(db, owner_id, filters, limit):
    return db.execute(
        """SELECT a.observed_at, d.name AS device, d.id AS device_id, s.id AS sensor_id,
                  s.name AS sensor, s.unit, r.value, a.status, a.code, a.detail
           FROM iot_devices d JOIN iot_sensors s ON s.device_id = d.id
           JOIN iot_reliability a ON a.sensor_id = s.id
           LEFT JOIN iot_readings r ON r.id = a.reading_id
           WHERE d.owner_id = :owner_id AND a.observed_at >= :start AND a.observed_at < :end
               AND (:device_id IS NULL OR d.id = :device_id)
               AND (:sensor_id IS NULL OR s.id = :sensor_id)
               AND (:status IS NULL OR a.status = :status)
           ORDER BY a.observed_at, s.id, a.id LIMIT :limit""",
        dict(filters, owner_id=owner_id, limit=limit),
    ).fetchall()
