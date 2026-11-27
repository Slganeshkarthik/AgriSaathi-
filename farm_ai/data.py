from datetime import date, datetime, time, timedelta, timezone
import math
import re
import time as clock

from flask import current_app

from iot.db import get_db
from iot.queries import PERIODS
from iot.reliability import record_missing


def words(value):
    return {word.removesuffix("es") if word.endswith(("oes", "ches")) else word.removesuffix("s")
            for word in re.findall(r"\w+", value.casefold())}


def catalog_matches(query):
    if not isinstance(query, str) or not query.strip():
        return []
    tokens = words(query)
    if not tokens:
        return []
    matches = []
    seen = set()
    for row in current_app.extensions["farm_catalog"]():
        if not isinstance(row, dict):
            continue
        real_id = row.get("id")
        if type(real_id) not in (str, int):
            continue
        product_id = str(real_id)
        name = row.get("name")
        if not re.fullmatch(r"[\w.\-]{1,80}", product_id) or not isinstance(name, str) or product_id in seen:
            continue
        category = str(row.get("category") or "")
        name_match = tokens <= words(name)
        if not name_match and not tokens <= words(f"{name} {category}"):
            continue
        stock = row.get("stock")
        if type(stock) in (int, float) and stock <= 0:
            continue
        try:
            price = float(row["price"])
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if not math.isfinite(price) or not 0 <= price <= 10**7:
            continue
        seen.add(product_id)
        # These two labels can also be displayed by the legacy storefront cart.
        unit = str(row.get("unit") or "item").replace("<", "").replace(">", "")[:35]
        display_name = name.replace("<", "").replace(">", "")[:120]
        product = dict(id=real_id, name=display_name, price=price, unit=unit)
        if type(stock) is int:
            product["stock"] = stock
        matches.append((not name_match, price, name, product_id, product))
    return [row[-1] for row in sorted(matches)[:8]]


def sensor_summary(owner_id, period, start, end, sensor):
    now = int(clock.time())
    if period == "custom":
        try:
            first = date.fromisoformat(start)
            last = date.fromisoformat(end)
            if not timedelta(0) <= last - first <= timedelta(days=30):
                raise ValueError()
            start_at = int(datetime.combine(first, time.min, timezone.utc).timestamp())
            end_at = int(datetime.combine(last + timedelta(days=1), time.min, timezone.utc).timestamp())
        except (ValueError, TypeError, OverflowError, OSError):
            return {"error": "Use start and end dates in YYYY-MM-DD order, up to 31 calendar days."}
    elif isinstance(period, str) and period in PERIODS:
        start_at, end_at = now - PERIODS[period], now + 1
    else:
        return {"error": "Choose the last hour, day, week, or a custom date range."}

    db = get_db()
    with db:
        db.execute("BEGIN IMMEDIATE")
        record_missing(db, now, owner_id=owner_id)
    query = sensor[:80].strip()
    if query.casefold() in {"all", "any", "*", "all sensors", "my sensors", "sensor readings",
                            "measurements", "reliability", "reliability issues"}:
        query = ""
    sensors = db.execute(
        """SELECT s.id, s.name, s.unit, d.name AS device FROM iot_devices d
           JOIN iot_sensors s ON s.device_id = d.id
           WHERE d.owner_id = ? AND (instr(lower(s.name), lower(?)) > 0
               OR instr(lower(s.kind), lower(?)) > 0 OR instr(lower(d.name), lower(?)) > 0
               OR CAST(s.id AS TEXT) = ?)
           ORDER BY s.active DESC, s.id LIMIT 21""",
        (owner_id, query, query, query, query),
    ).fetchall()
    summary = []
    for row in sensors[:20]:
        data = db.execute(
            """SELECT COUNT(CASE WHEN a.status = 'Reliable' THEN 1 END) AS reliable,
                      COUNT(CASE WHEN a.status = 'Suspicious' THEN 1 END) AS suspicious,
                      COUNT(CASE WHEN a.status = 'Unavailable' THEN 1 END) AS unavailable,
                      ROUND(AVG(CASE WHEN a.status = 'Reliable' THEN r.value END), 2) AS mean,
                      ROUND(MIN(CASE WHEN a.status = 'Reliable' THEN r.value END), 2) AS minimum,
                      ROUND(MAX(CASE WHEN a.status = 'Reliable' THEN r.value END), 2) AS maximum
               FROM iot_reliability a LEFT JOIN iot_readings r ON r.id = a.reading_id
               WHERE a.sensor_id = ? AND a.observed_at >= ? AND a.observed_at < ?""",
            (row["id"], start_at, end_at),
        ).fetchone()
        events = db.execute(
            """SELECT observed_at, status, code, detail FROM iot_reliability
               WHERE sensor_id = ? AND observed_at >= ? AND observed_at < ? AND status != 'Reliable'
               ORDER BY observed_at DESC LIMIT 2""",
            (row["id"], start_at, end_at),
        )
        summary.append(dict(row) | dict(data) | {"faults": [dict(event) for event in events]})
    return {"start": start_at, "end": end_at, "sensors": summary, "truncated": len(sensors) > 20}
