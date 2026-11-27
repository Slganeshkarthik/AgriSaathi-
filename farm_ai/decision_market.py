"""Dated wholesale observations and market evidence for crop price estimates."""

import csv
from datetime import date, datetime, timedelta, timezone
import math
from statistics import mean, median
from urllib.parse import urlsplit

import httpx


AGMARKNET = "https://data.gov.in/catalog/current-daily-price-various-commodities-various-markets-mandi"
MARKET_API = "https://api.data.gov.in/resource/9ef84268-d588-465a-a308-a864a43d0070"
MARKET_FIELDS = ("state", "district", "market", "commodity", "variety", "grade")
IST = timezone(timedelta(hours=5, minutes=30))


def market_today():
    return datetime.now(IST).date()


def create_market_table(db):
    db.execute("""
        CREATE TABLE IF NOT EXISTS farm_market_observations (
            state TEXT NOT NULL, district TEXT NOT NULL, market TEXT NOT NULL,
            commodity TEXT NOT NULL, variety TEXT NOT NULL, grade TEXT NOT NULL,
            observed_on TEXT NOT NULL, modal_price REAL NOT NULL,
            arrivals_tonnes REAL, traded_tonnes REAL,
            source TEXT NOT NULL, source_url TEXT NOT NULL,
            PRIMARY KEY (state, district, market, commodity, variety, grade, observed_on, source, source_url)
        )
    """)


def market_key(value):
    return " ".join(value.split()).lower()


def check_source(url):
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
            or any(character.isspace() for character in url)):
        raise ValueError("Use an HTTPS link to the source of the imported data.")


def market_number(row, field, *, required=False):
    value = row.get(field)
    if value in (None, "") and not required:
        return None
    try:
        number = float(value)
    except (ValueError, TypeError):
        raise ValueError(f"{field} must be a number.") from None
    if not math.isfinite(number) or number < 0 or (required and number == 0):
        raise ValueError(f"{field} must be {'positive' if required else 'non-negative'}.")
    return number


def observation(row, source, source_url):
    names = [market_key(str(row.get(field) or "")) for field in MARKET_FIELDS]
    if not all(names[:4]) or any(len(name) > 100 for name in names):
        raise ValueError("State, district, market and commodity are required (100 characters each).")
    raw_date = str(row.get("date") or row.get("arrival_date") or "").strip()
    try:
        day = date.fromisoformat(raw_date)
    except ValueError:
        try:
            day = datetime.strptime(raw_date, "%d/%m/%Y").date()
        except ValueError:
            raise ValueError("Date must be YYYY-MM-DD or DD/MM/YYYY.") from None
    if day > market_today():
        raise ValueError("Observation dates cannot be in the future.")
    return (*names, day.isoformat(), market_number(row, "modal_price", required=True),
            market_number(row, "arrivals_tonnes"), market_number(row, "traded_tonnes"), source, source_url)


def save_observations(db, rows):
    with db:
        db.executemany("""
            INSERT INTO farm_market_observations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT DO UPDATE SET modal_price = excluded.modal_price,
                arrivals_tonnes = excluded.arrivals_tonnes, traded_tonnes = excluded.traded_tonnes
        """, rows)


def import_market_csv(db, handle, source, source_url):
    check_source(source_url)
    reader = csv.DictReader(handle)
    reader.fieldnames = ["_".join(name.strip().lower().split()) for name in (reader.fieldnames or [])]
    fields = set(reader.fieldnames)
    if not fields.issuperset((*MARKET_FIELDS[:4], "modal_price")) or fields.isdisjoint(("date", "arrival_date")):
        raise ValueError("CSV needs state, district, market, commodity, date (or arrival_date), and modal_price columns.")
    count = 0

    def rows():
        nonlocal count
        for row in reader:
            try:
                yield observation(row, source, source_url)
                count += 1
            except ValueError as error:
                raise ValueError(f"CSV line {reader.line_num}: {error}") from None

    save_observations(db, rows())
    return count


def refresh_market(db, api_key, filters):
    if not api_key:
        return "unconfigured"
    params = {"api-key": api_key, "format": "json", "limit": 200}
    params.update({f"filters[{field}]": filters[field] for field in MARKET_FIELDS if filters[field]})
    try:
        response = httpx.get(MARKET_API, params=params, timeout=5.0)
        response.raise_for_status()
        records = response.json()["records"]
        if not isinstance(records, list):
            return "unavailable"
    except (httpx.HTTPError, KeyError, ValueError, TypeError):
        return "unavailable"

    rows = []
    for record in records:
        if not isinstance(record, dict):
            continue
        try:
            rows.append(observation(record, "AGMARKNET wholesale prices", AGMARKNET))
        except ValueError:
            continue
    if rows:
        save_observations(db, rows)
    return "refreshed" if rows else "no_matches"


def price_history(db, filters, today):
    conditions = [f"{field} = ?" for field in MARKET_FIELDS if filters[field]]
    values = [market_key(filters[field]) for field in MARKET_FIELDS if filters[field]]
    records = db.execute(f"""
        SELECT variety, grade, observed_on, modal_price, arrivals_tonnes, traded_tonnes, source, source_url
        FROM farm_market_observations WHERE {' AND '.join(conditions)} AND observed_on BETWEEN ? AND ?
        ORDER BY observed_on, variety, grade, source, source_url
    """, (*values, (today - timedelta(days=90)).isoformat(), today.isoformat()))
    series = {}
    for row in records:
        key = (row["variety"], row["grade"])
        series.setdefault(key, {}).setdefault(row["observed_on"], []).append(row)
    if not series:
        return [], [], None

    def series_rank(key):
        days = series[key]
        latest = date.fromisoformat(next(reversed(days)))
        span = (latest - date.fromisoformat(next(iter(days)))).days
        ready = len(days) >= 5 and span >= 7 and (today - latest).days <= 14
        return ready, latest, len(days)

    variety, grade = max(series, key=series_rank)
    history = []
    sources = {}
    for day, rows in list(series[variety, grade].items())[-40:]:
        point = {"date": day}
        for field in ("modal_price", "arrivals_tonnes", "traded_tonnes"):
            amounts = [row[field] for row in rows if row[field] is not None]
            point[field] = round(median(amounts), 2) if amounts else None
        history.append(point)
        for row in rows:
            sources[(row["source"], row["source_url"])] = None
    return history, list(sources), {"variety": variety, "grade": grade}


def series_summary(history, today):
    if not history:
        return None
    dates = [date.fromisoformat(row["date"]) for row in history]
    prices = [row["modal_price"] for row in history]
    return {
        "observations": len(prices), "days_covered": (dates[-1] - dates[0]).days,
        "days_since_latest": (today - dates[-1]).days, "latest_price": prices[-1], "latest_date": dates[-1].isoformat(),
        "observed_low": min(prices), "observed_high": max(prices),
        "first_half_median": median(prices[:max(1, len(prices) // 2)]),
        "recent_half_median": median(prices[len(prices) // 2:]),
    }


def volume_signal(history, field):
    values = [row[field] for row in history if row[field] is not None]
    if len(values) < 4:
        return None
    half = len(values) // 2
    return f"{len(values)} reported days. Mean of earlier reports {mean(values[:half]):.2f} t; recent reports {mean(values[half:]):.2f} t."
