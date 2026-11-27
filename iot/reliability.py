from statistics import median

from .catalog import profile_for


def due_at(active_since, provisioned_at, last_received, interval):
    start = max(active_since, provisioned_at or 0, last_received or 0)
    return start + 3 * interval


def record_missing(db, now, owner_id=None, device_id=None, sensor_id=None):
    restrictions = {"d.owner_id": owner_id, "d.id": device_id, "s.id": sensor_id}
    filters = [(field, value) for field, value in restrictions.items() if value is not None]
    where = "".join(f" AND {field} = ?" for field, _ in filters)
    candidates = db.execute(
        f"""SELECT s.id, s.active_since, d.interval_seconds, d.provisioned_at,
               (SELECT r.received_at FROM iot_readings r WHERE r.sensor_id = s.id
                ORDER BY r.observed_at DESC LIMIT 1) AS last_received
           FROM iot_sensors s JOIN iot_devices d ON d.id = s.device_id
           WHERE s.active = 1 AND d.active = 1 AND d.provisioned_at IS NOT NULL {where}""",
        tuple(value for _, value in filters),
    ).fetchall()
    count = 0
    for row in candidates:
        deadline = due_at(row["active_since"], row["provisioned_at"],
                          row["last_received"], row["interval_seconds"])
        if now < deadline:
            continue
        result = db.execute(
            """INSERT INTO iot_reliability (sensor_id, observed_at, status, code, detail)
               VALUES (?, ?, 'Unavailable', 'missing', ?)
               ON CONFLICT(sensor_id, observed_at) WHERE reading_id IS NULL DO NOTHING""",
            (row["id"], deadline,
             f"No measurement was received within {3 * row['interval_seconds']} seconds."),
        )
        count += result.rowcount
    return count


def assess(db, sensor, timestamp, value):
    profile = profile_for(sensor)
    noise, jump = profile["noise"], profile["jump"]
    interval = sensor["interval_seconds"]
    history = db.execute(
        """SELECT r.observed_at, r.value, a.code FROM iot_readings r
           JOIN iot_reliability a ON a.reading_id = r.id
           WHERE r.sensor_id = ? AND r.observed_at >= ? AND r.observed_at < ?
               AND r.received_at >= ? AND a.code NOT IN ('spike', 'drift')
           ORDER BY r.observed_at DESC LIMIT 24""",
        (sensor["id"], timestamp - 30 * interval, timestamp,
         max(sensor["active_since"], sensor["provisioned_at"])),
    ).fetchall()
    reliable = "Reliable", "normal", "No fault pattern detected."
    if len(history) < 4:
        return "Reliable", "baseline", "Collecting a historical baseline."

    values = [row["value"] for row in history]
    baseline = median(values[:9])
    deviation = median(abs(item - baseline) for item in values[:9])
    delta = value - values[0]
    peers = comparable_peers(db, sensor)
    peer_changes = []
    for peer in peers:
        current = peer_value(db, peer, timestamp, interval, current=True)
        previous = peer_value(db, peer, history[0]["observed_at"], interval)
        if current is not None and previous is not None:
            peer_changes.append(current - previous)

    corroborated = (
        peer_changes and abs(delta) > noise
        and sum(change * delta > 0 and abs(change) >= max(noise, abs(delta) * 0.35)
                for change in peer_changes) > len(peer_changes) / 2
    )
    contiguous = timestamp - history[0]["observed_at"] <= 2 * interval
    if contiguous and abs(delta) >= jump and abs(value - baseline) >= max(jump, 6 * deviation):
        if corroborated:
            return "Reliable", "context_change", "Nearby comparable sensors show a matching change."
        return "Suspicious", "spike", "Abrupt change exceeds the sensor's recent variability."

    flat = [value, *values[:11]]
    since = history[min(len(history), 5) - 1]["observed_at"]
    if contiguous and max(flat[:6]) - min(flat[:6]) <= noise and timestamp - since <= 10 * interval:
        movements = []
        for peer in peers:
            current = peer_value(db, peer, timestamp, interval, current=True)
            older = peer_value(db, peer, since, interval)
            if current is not None and older is not None:
                movements.append(abs(current - older) >= jump / 2)
        prior_variation = len(values) >= 9 and max(values[5:]) - min(values[5:]) >= jump / 2
        if (len(history) >= 5 and (len(movements) >= 2 or prior_variation)
                and sum(movements) > len(movements) / 2):
            return "Suspicious", "stuck", "Values stayed nearly constant while nearby sensors changed."
        if (len(history) >= 16
                and timestamp - history[10]["observed_at"] <= 20 * interval
                and max(flat) - min(flat) <= noise
                and max(values[11:]) - min(values[11:]) >= jump
                and profile["min"] + noise < value < profile["max"] - noise):
            return "Suspicious", "stuck", "A prolonged plateau followed a period of greater variation."
        if history[0]["code"] == "stuck":
            return "Suspicious", "stuck", "The previously flagged plateau is continuing."

    if contiguous and len(history) >= 11:
        drift_votes = []
        samples = [(timestamp, value), *((r["observed_at"], r["value"]) for r in history[:11])]
        own_change = median(item[1] for item in samples[:4]) - median(item[1] for item in samples[-4:])
        if abs(own_change) >= jump * 0.75:
            for peer in peers:
                reference = [peer_value(db, peer, at, interval, current=(index == 0))
                             for index, (at, _) in enumerate(samples)]
                if any(item is None for item in reference):
                    continue
                offsets = [sample[1] - ref for sample, ref in zip(samples, reference)]
                recent, middle, early = (median(offsets[index:index + 4]) for index in (0, 4, 8))
                reference_change = median(reference[:4]) - median(reference[-4:])
                drift_votes.append(
                    abs(reference_change) < abs(own_change) / 2
                    and (recent - middle) * (middle - early) > 0
                    and abs(recent - early) >= jump * 0.75
                )
            if drift_votes and sum(drift_votes) > len(drift_votes) / 2:
                return "Suspicious", "drift", "The offset from a stable nearby reference grew over successive windows."
    return reliable


def comparable_peers(db, sensor):
    return db.execute(
        """SELECT s.id, d.interval_seconds, max(s.active_since, d.provisioned_at) AS since
           FROM iot_sensors s JOIN iot_devices d ON d.id = s.device_id
           WHERE d.owner_id = ? AND d.zone = ? COLLATE NOCASE AND s.kind = ? AND s.unit = ?
               AND s.id != ? AND s.active = 1 AND d.active = 1 AND d.provisioned_at IS NOT NULL
               AND d.interval_seconds BETWEEN ? AND ?
           ORDER BY s.id LIMIT 8""",
        (sensor["owner_id"], sensor["zone"], sensor["kind"], sensor["unit"], sensor["id"],
         sensor["interval_seconds"] / 2, sensor["interval_seconds"] * 2),
    ).fetchall()


def peer_value(db, peer, timestamp, interval, current=False):
    tolerance = max(2, min(interval, peer["interval_seconds"]) // 2)
    # A nearby sensor may have submitted the current sample just before this device.
    current_filter = "AND a.code NOT IN ('spike', 'drift', 'stuck')" if not current else ""
    row = db.execute(
        f"""SELECT r.value FROM iot_readings r
            LEFT JOIN iot_reliability a ON a.reading_id = r.id
            WHERE r.sensor_id = ? AND r.observed_at BETWEEN ? AND ? AND r.received_at >= ?
                {current_filter}
            ORDER BY abs(r.observed_at - ?), r.observed_at DESC LIMIT 1""",
        (peer["id"], timestamp - tolerance, timestamp + tolerance, peer["since"], timestamp),
    ).fetchone()
    return row["value"] if row else None


def assess_reading(db, reading_id, sensor, timestamp, value):
    status, code, detail = assess(db, sensor, timestamp, value)
    db.execute(
        """INSERT INTO iot_reliability (sensor_id, observed_at, reading_id, status, code, detail)
           VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(reading_id) DO UPDATE SET
               status = excluded.status, code = excluded.code, detail = excluded.detail""",
        (sensor["id"], timestamp, reading_id, status, code, detail),
    )
    return status, code


def reconsider_recent_context(db, sensor, timestamp):
    """Revisit recent assessments once the matching peer samples arrive."""
    tolerance = max(2, sensor["interval_seconds"] // 2)
    recent = db.execute(
        """SELECT r.id AS reading_id, r.observed_at, r.value, a.code AS previous_code,
                  s.*, d.owner_id, d.zone,
                  d.interval_seconds, d.provisioned_at
           FROM iot_devices d JOIN iot_sensors s ON s.device_id = d.id
           JOIN iot_readings r ON r.sensor_id = s.id
           JOIN iot_reliability a ON a.reading_id = r.id
           WHERE d.owner_id = ? AND d.zone = ? COLLATE NOCASE AND s.kind = ? AND s.unit = ?
               AND s.id != ? AND s.active = 1 AND d.active = 1 AND d.provisioned_at IS NOT NULL
               AND r.received_at >= max(s.active_since, d.provisioned_at)
               AND r.observed_at BETWEEN ? AND ? AND a.code IN ('spike', 'normal')
           ORDER BY r.observed_at DESC LIMIT 8""",
        (sensor["owner_id"], sensor["zone"], sensor["kind"], sensor["unit"], sensor["id"],
         timestamp - tolerance, timestamp + tolerance),
    ).fetchall()
    for row in recent:
        status, code, detail = assess(db, row, row["observed_at"], row["value"])
        if (row["previous_code"] == "spike" and code == "context_change") or (
            row["previous_code"] == "normal" and code in ("stuck", "drift")
        ):
            db.execute("UPDATE iot_reliability SET status = ?, code = ?, detail = ? WHERE reading_id = ?",
                       (status, code, detail, row["reading_id"]))
