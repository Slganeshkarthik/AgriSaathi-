"""Farmer-only endpoints for grounded wholesale forecasts and planting suggestions."""

from datetime import date, timedelta
from functools import wraps
import os
import secrets
import sqlite3
from threading import BoundedSemaphore

import click
from flask import Blueprint, current_app, g, jsonify, request, session
from werkzeug.exceptions import RequestEntityTooLarge

from iot.db import get_db
from . import limited, no_store, read_json_object, secret_matches
from .client import AIError
from .decision_context import MARKET_GUIDE, WEATHER_GUIDE, evidence, planting_weather, retrieve_crop_guides
from .decision_market import (
    MARKET_FIELDS, create_market_table, import_market_csv, market_today, price_history, refresh_market,
    series_summary, volume_signal,
)
from .decision_models import (
    checked_crops, checked_prices, combine_crops, combine_prices, crops_schema, forecast_schema, run_models,
)
from .government_schemes import AGE_BANDS, GOALS, LAND_BANDS, MYSCHEME, REVIEWED_ON, ROLES, STATES, retrieve_schemes
from .scheme_documents import MAX_FILES, MAX_PAGES, read_research_form, upload_passages
from .scheme_research import model_request, scheme_report


dashboard = Blueprint("farm_decisions", __name__, url_prefix="/api/farmer-dashboard")
dashboard.after_request(no_store)

PRICE_TASK = (
    "Estimate the wholesale modal price for exactly target_date in INR per quintal. Return low, estimate and high "
    "as a plausible scenario range, ordered from lowest to highest. Compare price level and direction over time; "
    "treat the stated buyer trend as a qualitative local observation, traded tonnage as realized trade and arrivals "
    "as supply. If signals are missing, conflicting, or the forecast horizon is long, explain the uncertainty and "
    "avoid strong extrapolation. Keep all three values between half of observed_low and twice observed_high. "
    "Cite market-data and any other supplied IDs you used. Explain the evidence and uncertainty in separate sentences."
)
CROP_TASK = (
    "Rank up to three crops from the supplied crop guide entries using their own IDs as crop_id. Consider soil type, "
    "known pH, drainage, irrigation, likely season, previous crop, the farmer's goal and the local weather if supplied. "
    "Weather covers only the days stated and informs planting conditions rather than whole-season climate. "
    "The broad season hint and Tamil Nadu references may not match the local schedule; recommend checking a local "
    "sowing window where appropriate. For each crop return why, a material risk, one feasible next step and cite "
    "its own crop guide ID plus other supplied evidence used. Give a caveat about missing or regional data. "
    "Return an empty suggestions list if none of the evidence supports a viable crop."
)


@dashboard.errorhandler(AIError)
def dashboard_error(error):
    return jsonify(success=False, message=str(error), code=error.code), error.status


@dashboard.errorhandler(sqlite3.Error)
def dashboard_data_error(_error):
    return jsonify(success=False, message="Farm data is temporarily unavailable.", code="farm_data_unavailable"), 503


@dashboard.errorhandler(RequestEntityTooLarge)
def dashboard_upload_too_large(_error):
    return jsonify(success=False, message="This form is too large. Upload up to three files of 2 MB each.",
                   code="form_too_large"), 413


def farmer_required(view):
    @wraps(view)
    def authorized():
        username = session.get("username")
        if not username or session.get("is_admin"):
            raise AIError("Sign in with your farmer account.", 401, "sign_in_required")
        account = get_db().execute("""
            SELECT users.id, user_details.login_type FROM users LEFT JOIN user_details USING (username)
            WHERE users.username = ?
        """, (username,)).fetchone()
        if account is None or (account["login_type"] or "").lower() != "farmer":
            raise AIError("This dashboard is available to registered farmers.", 403, "farmer_required")
        g.decision_owner = account["id"]
        if request.method == "POST":
            if (session.get("decision_owner") != g.decision_owner or not
                    secret_matches(session.get("decision_csrf"), request.headers.get("X-Farm-Decision-CSRF"))):
                raise AIError("Refresh the dashboard and try again.", 403, "invalid_csrf")
            return limited(("decision", g.decision_owner), view)
        return view()
    return authorized


@dashboard.get("/session")
@farmer_required
def dashboard_session():
    if session.get("decision_owner") != g.decision_owner or "decision_csrf" not in session:
        session["decision_owner"] = g.decision_owner
        session["decision_csrf"] = secrets.token_urlsafe(32)
    return jsonify(csrf=session["decision_csrf"], today=market_today().isoformat(), schemes={
        "states": STATES, "goals": list(GOALS.items()), "roles": list(ROLES.items()),
        "land_bands": list(LAND_BANDS.items()), "age_bands": list(AGE_BANDS.items()),
        "max_documents": MAX_FILES, "max_pdf_pages": MAX_PAGES,
    })


def invalid(message):
    return AIError(message, 400, "invalid_input")


def text_field(payload, field, label, *, required=False):
    value = payload.get(field, "")
    if not isinstance(value, str) or len(value) > 100 or any(ord(char) < 32 for char in value):
        raise invalid(f"Enter up to 100 characters for {label}.")
    value = " ".join(value.split())
    if required and not value:
        raise invalid(f"Enter {label}.")
    return value


def choice(payload, field, options):
    value = payload.get(field)
    if value not in options:
        raise invalid(f"Select a valid {field.replace('_', ' ')}.")
    return value


def number_field(payload, field, minimum, maximum):
    value = payload.get(field)
    if value in (None, ""):
        return None
    if type(value) not in (int, float) or not minimum <= value <= maximum:
        raise invalid(f"Enter {field.replace('_', ' ')} between {minimum} and {maximum}.")
    return value


def models(task, inputs, docs, schema, validate, *, local_request=None):
    return run_models(current_app.config.copy(), current_app.logger, current_app.extensions["farm_ai_limits"].inference,
                      current_app.extensions["farm_gemini_slots"], task, inputs, docs, schema, validate,
                      local_request=local_request)


@dashboard.post("/price-forecast")
@farmer_required
def forecast():
    return jsonify(forecast_data(read_json_object()))


def forecast_data(payload):
    filters = {field: text_field(payload, field, f"the {field}", required=index < 4)
               for index, field in enumerate(MARKET_FIELDS)}
    days = choice(payload, "horizon", (7, 14, 30))
    if type(days) is not int:
        raise invalid("Select a valid horizon.")
    demand = choice(payload, "buyer_demand", ("unknown", "rising", "steady", "falling"))
    today = market_today()
    target = (today + timedelta(days=days)).isoformat()
    db = get_db()
    feed = refresh_market(db, current_app.config["AGMARKNET_API_KEY"], filters)
    history, origins, series = price_history(db, filters, today)
    summary = series_summary(history, today)
    signals = {"buyer_demand": demand, "arrivals": volume_signal(history, "arrivals_tonnes"),
               "traded_volume": volume_signal(history, "traded_tonnes")}
    sources = [MARKET_GUIDE]
    if history:
        publisher, link = origins[0] if len(origins) == 1 else ("Dated mandi observations", None)
        sources.append(evidence("market-data", publisher,
                                f"{len(history)} observed trading days for the selected series. Latest observation {summary['latest_date']}.", link))
        sources.extend(evidence(f"market-source-{index}", title, "Source of the price history and any reported volumes.", url)
                       for index, (title, url) in enumerate(origins, 1) if len(origins) > 1)
    if demand != "unknown":
        sources.append(evidence("buyer-demand", "Farmer-reported buyer demand", f"The farmer reports {demand} local buyer demand."))
    ready = bool(summary and summary["observations"] >= 5 and summary["days_covered"] >= 7
                 and summary["days_since_latest"] <= 14)
    inputs = {"market": {**filters, **(series or {})}, "history": history, "summary": summary,
              "signals": signals, "target_date": target, "forecast_days": days, "as_of": today.isoformat()}
    reviews = []
    if ready:
        # Keep provenance links in the UI. Both models cite the data series itself.
        docs = [doc for doc in sources if not doc["id"].startswith("market-source-")]
        ids = [doc["id"] for doc in docs]
        reviews = models(PRICE_TASK, inputs, docs, forecast_schema(ids), lambda output: checked_prices(output, ids, summary))
    return dict(**inputs, ready=ready, feed=feed, sources=sources, models=reviews, forecast=combine_prices(reviews))


@dashboard.post("/crop-suggestions")
@farmer_required
def suggest():
    return jsonify(suggestion_data(read_json_object()))


def suggestion_data(payload):
    today = market_today()
    try:
        planting = date.fromisoformat(payload.get("planting_date", ""))
    except (TypeError, ValueError):
        raise invalid("Choose an expected planting date.") from None
    if not today <= planting <= today + timedelta(days=365):
        raise invalid("Choose a planting date within the next year.")
    location = text_field(payload, "location", "your nearest town or PIN code", required=True)
    season = "rabi" if planting.month in (10, 11, 12, 1, 2) else "kharif" if planting.month in (6, 7, 8, 9) else "zaid"
    inputs = {
        "location": location, "planting_date": planting.isoformat(), "season": season,
        "soil": choice(payload, "soil", ("sandy", "sandy loam", "loam", "clay", "clay loam", "silt", "black", "red", "alluvial", "unknown")),
        "drainage": choice(payload, "drainage", ("well drained", "moderate", "poor", "unknown")),
        "irrigation": choice(payload, "irrigation", ("rainfed", "limited", "reliable", "unknown")),
        "goal": choice(payload, "goal", ("best overall fit", "low water", "crop rotation", "cash crop")),
        "soil_ph": number_field(payload, "soil_ph", 0, 14),
        "previous_crop": text_field(payload, "previous_crop", "the previous crop") or None,
    }
    farmer_rain = number_field(payload, "expected_rain_mm", 0, 2000)
    farmer_high = number_field(payload, "expected_high_c", -20, 60)
    weather, weather_note = planting_weather(location, planting, today)
    if weather:
        sources_weather = evidence("field-weather", "Open-Meteo · Planting window forecast",
                                   f"Weather for {weather['place']} from {weather['from']} to {weather['to']}.", WEATHER_GUIDE)
    elif farmer_rain is not None or farmer_high is not None:
        weather = {"place": location, "from": planting.isoformat(), "to": (planting + timedelta(days=6)).isoformat(),
                   "days": 7, "average_high": farmer_high, "rainfall": farmer_rain}
        sources_weather = evidence("field-weather", "Farmer-reported weather outlook",
                                   "Expected weather for the first seven days after planting, as entered by the farmer.")
    else:
        sources_weather = None
    if weather:
        high, rain = weather["average_high"], weather["rainfall"]
        inputs["weather_terms"] = " ".join(("cool" if high is not None and high < 25 else "",
                                           "dry limited" if rain is not None and rain / weather["days"] < 1 else ""))
    docs = retrieve_crop_guides(inputs)
    if sources_weather:
        docs.append(sources_weather)
    inputs.update(weather=weather, weather_note=weather_note)
    candidates = {doc["id"]: doc["crop"] for doc in docs if "crop" in doc}
    ids = [doc["id"] for doc in docs]
    reviews = models(CROP_TASK, inputs, docs, crops_schema(ids, list(candidates)),
                     lambda output: checked_crops(output, ids, candidates))
    return dict(**inputs, sources=docs, models=reviews, suggestions=combine_crops(reviews, candidates))


@dashboard.post("/government-schemes")
@farmer_required
def research_schemes():
    form, uploads = read_research_form(request)
    return jsonify(scheme_data(form, uploads))


def scheme_data(form, uploads=()):
    state = form.get("state", "")
    if state and state not in STATES:
        raise invalid("Select a valid state or union territory.")
    profile = {
        "state": state or None, "goal": choice({"goal": form.get("goal", "any")}, "goal", GOALS),
        "role": choice({"role": form.get("role", "unknown")}, "role", ROLES),
        "land_band": choice({"land_band": form.get("land_band", "unknown")}, "land_band", LAND_BANDS),
        "age_band": choice({"age_band": form.get("age_band", "unknown")}, "age_band", AGE_BANDS),
    }
    files, passages = upload_passages(uploads, profile)
    public_schemes = retrieve_schemes(profile)
    local_schemes = retrieve_schemes(profile, passages) if passages else public_schemes
    local_request = model_request(profile, local_schemes, passages) if passages else None
    reviews = models(*model_request(profile, public_schemes), local_request=local_request)
    # Return private citation locators without including the extracted passages in the response.
    return dict(
        results=scheme_report(profile, public_schemes, local_schemes, reviews), documents=files,
        document_sources=[{"id": item["id"], "title": item["title"]} for item in passages],
        models=[{key: model[key] for key in ("provider", "model", "status")} for model in reviews],
        reviewed_on=REVIEWED_ON, directory_url=MYSCHEME,
    )


def register_decisions(app):
    app.config.update(
        GEMINI_API_KEY=os.getenv("GEMINI_API_KEY", "").strip(),
        GEMINI_MODEL=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite",
        AGMARKNET_API_KEY=os.getenv("AGMARKNET_API_KEY", "").strip(),
    )
    app.extensions["farm_gemini_slots"] = BoundedSemaphore(4)
    app.register_blueprint(dashboard)

    @app.cli.command("import-market-history")
    @click.argument("csv_file", type=click.File("r", encoding="utf-8-sig"))
    @click.option("--source", required=True, help="Publisher of the wholesale observations.")
    @click.option("--source-url", required=True, help="HTTPS link to the original data.")
    def load_market_history(csv_file, source, source_url):
        """Load historical mandi prices in INR per quintal and optional volumes in tonnes."""
        source = source.strip()
        if not 1 <= len(source) <= 120:
            raise click.ClickException("Source name must contain 1–120 characters.")
        db = get_db()
        create_market_table(db)
        try:
            count = import_market_csv(db, csv_file, source, source_url)
        except ValueError as error:
            raise click.ClickException(str(error)) from None
        click.echo(f"Imported {count} wholesale observations.")
