"""Validated AgriConnect operations available to the site assistant."""

from dataclasses import asdict, dataclass
from datetime import date, datetime, time, timedelta, timezone
import json
from math import isfinite
import re
import secrets
from time import time as now

from flask import current_app, jsonify, request, session, url_for
from itsdangerous import BadData, URLSafeTimedSerializer
from werkzeug.exceptions import RequestEntityTooLarge

from agriconnect.features.community.repository import CROPS, TOPICS

from iot import export_report
from iot.db import get_db
from iot.queries import PERIODS, STATUSES
from . import limited, read_json_object, secret_matches
from .client import AIError
from .data import catalog_matches, sensor_summary
from .decision_market import market_today
from .decisions import forecast_data, scheme_data, suggestion_data
from .government_schemes import AGE_BANDS, GOALS, LAND_BANDS, ROLES, STATES
from .scheme_documents import read_research_form
from agriconnect.features.community.service import add_community_post
from agriconnect.features.soil_testing.service import add_soil_booking


@dataclass(frozen=True)
class Field:
    name: str
    label: str
    type: str = "text"
    required: bool = False
    options: tuple = ()
    default: str = ""
    limit: int = 100


def select(name, label, options, default=""):
    choices = tuple(options.items()) if isinstance(options, dict) else tuple((value, str(value).capitalize()) for value in options)
    return Field(name, label, "select", not default and not any(key == "" for key, _ in choices), choices, default)


@dataclass(frozen=True)
class Tool:
    label: str
    description: str
    access: str = "public"
    fields: tuple[Field, ...] = ()
    writes: bool = False


SOILS = ("sandy", "sandy loam", "loam", "clay", "clay loam", "silt", "black", "red", "alluvial", "unknown")
SOIL_TESTS = {"basic": "Basic soil test (₹500)", "comprehensive": "Comprehensive soil test (₹1,200)",
              "advanced": "Advanced soil and water test (₹2,000)"}
PERIOD_OPTIONS = {"hour": "Last hour", "day": "Last day", "week": "Last week", "custom": "Custom dates"}
START, END = Field("start", "Start date", "date"), Field("end", "End date", "date")
QUERY = Field("query", "Product name", required=True, limit=80)
QUANTITY = Field("quantity", "Quantity", "number", default="1")
ORDER = Field("order", "Order number (leave blank for latest)", limit=80)

TOOLS = {
    "catalog": Tool("Find products", "Find marketplace products and current catalog prices.", fields=(QUERY,)),
    "cart": Tool("View cart", "Read the cart in the user's browser."),
    "cart_add": Tool("Add to cart", "Find a named product and prepare an addition.", fields=(QUERY, QUANTITY)),
    "cart_remove": Tool("Remove from cart", "Prepare removal of a named cart item.", fields=(QUERY,)),
    "cart_quantity": Tool("Set cart quantity", "Set a named cart item's quantity to an exact count.", fields=(QUERY, QUANTITY)),
    "prices": Tool("Run price forecast", "Forecast a named crop at a specific market, district and state.", "farmer", (
        Field("commodity", "Crop", required=True), Field("market", "Mandi", required=True),
        Field("district", "District", required=True), Field("state", "State", required=True),
        Field("variety", "Variety"), Field("grade", "Grade"),
        select("horizon", "Forecast horizon (days)", ("7", "14", "30"), "7"),
        select("buyer_demand", "Local buyer demand", ("unknown", "rising", "steady", "falling"), "unknown"),
    )),
    "crops": Tool("Get crop suggestions", "Recommend crops based on farm location, soil and planting conditions.", "farmer", (
        Field("location", "Town or PIN code", required=True), Field("planting_date", "Planting date", "date", True),
        select("soil", "Soil type", SOILS, "unknown"),
        select("drainage", "Drainage", ("well drained", "moderate", "poor", "unknown"), "unknown"),
        select("irrigation", "Irrigation", ("rainfed", "limited", "reliable", "unknown"), "unknown"),
        select("goal", "Goal", ("best overall fit", "low water", "crop rotation", "cash crop"), "best overall fit"),
        Field("soil_ph", "Soil pH", "number"), Field("previous_crop", "Previous crop"),
        Field("expected_rain_mm", "Expected rainfall (mm)", "number"),
        Field("expected_high_c", "Expected average high (°C)", "number"),
    )),
    "schemes": Tool("Research government schemes", "Match government schemes to a farmer profile and optional documents.", "farmer", (
        select("state", "State or union territory", {"": "Any state", **{state: state for state in STATES}}, ""),
        select("goal", "Support needed", GOALS, "any"), select("role", "Farming role", ROLES, "unknown"),
        select("land_band", "Landholding", LAND_BANDS, "unknown"),
        select("age_band", "Age range", AGE_BANDS, "unknown"), Field("documents", "PDF, DOCX or TXT documents", "file"),
    )),
    "sensors": Tool("Summarize sensors", "Read aggregate measurements and reliability from sensors owned by this account.", "account", (
        Field("sensor", "Sensor or device name", limit=80), select("period", "Date range", PERIOD_OPTIONS, "day"), START, END,
    )),
    "reports": Tool("Download sensor report", "Generate a CSV, XLSX or PDF sensor report for this account.", "account", (
        select("format", "Format", {"csv": "CSV", "xlsx": "Excel", "pdf": "PDF"}, "csv"),
        select("period", "Date range", PERIOD_OPTIONS, "day"), START, END,
        Field("device", "Device name or ID"), Field("sensor", "Sensor name or ID"),
        select("status", "Reading status", {"": "All statuses", **{status: status for status in STATUSES}}),
    )),
    "orders": Tool("Check my order", "Read current status and total for the user's latest or named order.", "account", (ORDER,)),
    "invoice": Tool("Open my invoice", "Find the invoice for an order belonging to this user.", "account", (ORDER,)),
    "inventory": Tool("Check my listings", "Show stock and price for the farmer's own marketplace listings.", "farmer", (
        Field("query", "Listing name (leave blank for all)", limit=80),
    )),
    "dealers": Tool("Find dealers", "Look up public contacts in the site's dealer directory.", fields=(
        Field("query", "Dealer name or category", required=True, limit=80),
    )),
    "soil": Tool("Submit soil-test booking", "Request a soil test for the farmer after reviewing location, contact and date.", "farmer", (
        Field("farm_location", "Farm location", required=True, limit=250),
        Field("farm_size", "Farm size (acres)", "number", True),
        Field("contact_number", "Contact number", "tel", True, limit=10),
        Field("preferred_date", "Preferred date", "date", True),
        select("test_type", "Test type", SOIL_TESTS),
    ), writes=True),
    "community": Tool("Publish community post", "Draft a text post from the user and publish after review.", "account", (
        Field("title", "Post title", required=True, limit=120),
        Field("content", "Post text", "textarea", True, limit=2000),
        select("crop", "Crop", {"auto": "Detect from post", **CROPS}, "auto"),
        select("topic", "Topic", TOPICS, "general"),
    ), writes=True),
}

FORM_TOOLS = {"prices", "crops", "schemes", "reports", "sensors", "soil", "community", "catalog",
              "cart_add", "cart_remove", "cart_quantity", "dealers"}
REVIEW_TOOLS = {"soil", "community", "reports"}
RECEIPT_TTL = 900


def actor():
    if session.get("is_admin"):
        return "admin", None
    account = get_db().execute("""
        SELECT users.id, users.username, user_details.login_type, user_details.phone, user_details.name
        FROM users LEFT JOIN user_details USING (username) WHERE users.username = ?
    """, (session.get("username"),)).fetchone() if session.get("username") else None
    if account is None:
        return "guest", None
    return ("farmer" if (account["login_type"] or "").lower() == "farmer" else "customer"), account


def access_error(tool, kind):
    if tool.access == "farmer" and kind != "farmer":
        return "Sign in with a farmer account to use this service."
    if tool.access == "account" and kind not in {"farmer", "customer"}:
        return "Sign in with your AgriConnect account to use this service."
    return ""


def normalize_fields(tool, values, *, draft=False):
    fields = {}
    for field in tool.fields:
        if field.type == "file":
            continue
        raw = values.get(field.name, field.default)
        value = raw.strip() if isinstance(raw, str) else ""
        if field.type == "select" and value:
            value = next((key for key, _ in field.options if value.casefold() == key.casefold()), None)
        invalid = (value is None or len(value) > field.limit or any(
            0xD800 <= ord(char) <= 0xDFFF or (ord(char) < 32 and (field.type != "textarea" or char not in "\n\r\t"))
            for char in value))
        if not invalid and value and field.type in {"number", "date", "tel"}:
            try:
                if field.type == "number" and not isfinite(float(value)):
                    raise ValueError
                if field.type == "date" and date.fromisoformat(value).isoformat() != value:
                    raise ValueError
                if field.type == "tel" and not re.fullmatch(r"[0-9]{10}", value):
                    raise ValueError
            except (ValueError, OverflowError):
                invalid = True
        if invalid or not value and field.required:
            if not draft:
                raise AIError(f"Enter a valid value for {field.label.lower()}.", 400, "invalid_task_input")
            value = "" if field.required else field.default
        fields[field.name] = value
    return fields


def signer():
    return URLSafeTimedSerializer(current_app.secret_key, salt="agriconnect-site-agent")


def form_result(task, values, account):
    tool = TOOLS[task]
    if task == "soil" and not values["contact_number"]:
        phone = (account["phone"] or "").strip()
        if re.fullmatch(r"[0-9]{10}", phone):
            values = {**values, "contact_number": phone}
    form = {"task": task, "label": tool.label, "fields": [{**asdict(field), "value": values.get(field.name, "")}
                                                         for field in tool.fields]}
    if tool.writes:
        form["token"] = signer().dumps([task, account["id"], secrets.token_hex(16), session["site_guide_csrf"]])
    prompt = {
        "soil": "Review the details below to request a soil test.",
        "community": "Review the title and text below before publishing to the community.",
        "reports": "Choose the format and date range for your sensor report.",
    }.get(task, "Fill in the details below to run this task.")
    return {"response": prompt, "form": form}


def completed(response, rows=(), **details):
    return {"response": response, "rows": list(rows), **details}


def row(title, detail="", **extra):
    return {"title": title, "detail": detail, **extra}


def sources(items):
    return [{"label": item["title"], "href": item["url"]} for item in items if item.get("url")][:6]


def models(data):
    used = [model["provider"] for model in data.get("models", ()) if model["status"] == "used"]
    names = {"local": "LM Studio", "gemini": "Gemini"}
    return "Models used: " + " and ".join(names[name] for name in used) + "." if used else "No AI model returned a usable result."


def decision_result(task, values, files):
    if task == "prices":
        data = forecast_data({**values, "horizon": int(values["horizon"])})
        if result := data["forecast"]:
            message = (f"For {data['market']['commodity']} at {data['market']['market']} on {data['target_date']}, "
                       f"the estimate is ₹{result['estimate']:,.2f} per quintal "
                       f"with a range of ₹{result['low']:,.2f}–₹{result['high']:,.2f}.")
            notes = [row("Forecast evidence", f"{model['result']['reasoning']} {model['result']['uncertainty']}")
                     for model in data["models"] if model["status"] == "used"]
        else:
            message = ("There are too few recent observations for this mandi and crop to produce a forecast."
                       if not data["ready"] else "The market data was retrieved, but a forecast is unavailable.")
            notes = []
        return completed(f"{message} {models(data)}" if data["ready"] else message, notes, links=sources(data["sources"]))
    if task == "crops":
        numeric = {key: float(values[key]) if values[key] else None
                   for key in ("soil_ph", "expected_rain_mm", "expected_high_c")}
        data = suggestion_data({**values, **numeric})
        rows = [row(item["crop"], " ".join((
            item["reviews"][0]["why"], item["reviews"][0]["risk"], item["reviews"][0]["next_step"])))
                for item in data["suggestions"]]
        message = f"Crop suggestions for {data['location']} on {data['planting_date']}." if rows else "No crop suggestions were returned."
        weather = data["weather"]
        if weather:
            conditions = []
            if weather["average_high"] is not None:
                conditions.append(f"an average high of {weather['average_high']} °C")
            if weather["rainfall"] is not None:
                conditions.append(f"{weather['rainfall']} mm total rainfall")
            if conditions:
                message += f" The {weather['days']}-day outlook has {' and '.join(conditions)}."
        if data["weather_note"]:
            message += f" {data['weather_note']}"
        return completed(f"{message} {models(data)}", rows, links=sources(data["sources"]))

    data = scheme_data(values, files)
    rows = []
    for result in data["results"]:
        scheme, assessments = result["scheme"], result["assessments"]
        text = (f"{assessments[0]['reason']} Verify: {assessments[0]['verify']}"
                if assessments else f"Official reference: {scheme['benefit']}")
        rows.append(row(scheme["title"], text, href=scheme["url"], link="Official source"))
    rows.extend(row(f"Document {item['number']}", item.get("message") or "Read successfully.") for item in data["documents"])
    rows.extend(row(item["title"]) for item in data["document_sources"])
    return completed(f"Government scheme research. {models(data)}", rows,
                     links=[{"label": "myScheme directory", "href": data["directory_url"]}])


def sensor_result(values, owner):
    data = sensor_summary(owner, values["period"], values["start"], values["end"], values["sensor"])
    if "error" in data:
        raise AIError(data["error"], 400, "invalid_sensor_range")
    rows = []
    for item in data["sensors"]:
        mean = f"Mean {item['mean']} {item['unit']}. " if item["mean"] is not None else ""
        counts = f"{item['reliable']} reliable, {item['suspicious']} suspicious, {item['unavailable']} unavailable."
        rows.append(row(f"{item['device']} · {item['name']}", mean + counts))
    message = "Sensor summary for your account." if rows else "No sensors matched your request."
    if data.get("truncated"):
        message += " Showing the first 20 sensors."
    return completed(message, rows)


def order_result(task, order, account):
    reference = order.removeprefix("#").strip()
    match = get_db().execute("""
        SELECT id, order_number, status, total_amount, created_at FROM orders
        WHERE username = ? AND (? = '' OR lower(order_number) = lower(?) OR CAST(id AS TEXT) = ?)
        ORDER BY id DESC LIMIT 1
    """, (account["username"], reference, reference, reference)).fetchone()
    if match is None:
        return completed("I couldn’t find that order in your account." if reference else "Your account has no orders yet.")
    label = f"Order {match['order_number']}"
    detail = f"{(match['status'] or 'Pending').capitalize()} · ₹{(match['total_amount'] or 0):,.2f} · {match['created_at']}"
    invoice = row(label, detail, href=url_for("orders.download_invoice", order_id=match["id"]), link="Open invoice")
    return completed("Your invoice is ready to open." if task == "invoice" else "Here is your order status.", [invoice])


def perform_read(task, values, account, files=()):
    if task in {"prices", "crops", "schemes"}:
        return decision_result(task, values, files)
    if task == "sensors":
        return sensor_result(values, account["id"])
    if task in {"orders", "invoice"}:
        return order_result(task, values["order"], account)
    if task == "cart":
        return completed("Here is your cart.", cart={"action": task})
    if task in {"cart_remove", "cart_quantity"}:
        quantity = cart_quantity(values) if task == "cart_quantity" else 0
        return completed("Review the matching cart items.", cart={"action": task, "query": values["query"], "quantity": quantity})
    if task in {"catalog", "cart_add"}:
        products = catalog_matches(values["query"])
        cart = {"action": task, "products": products, "quantity": cart_quantity(values) if task == "cart_add" else 1}
        message = "Here are the matching products." if products else "No in-stock products matched that name."
        return completed(message, cart=cart)
    if task == "inventory":
        query = values["query"].casefold()
        listings = [item for item in current_app.extensions["farm_catalog"]() if isinstance(item, dict)
                    and item.get("seller_type") == "farmer" and item.get("seller_username") == account["username"]
                    and query in str(item.get("name") or "").casefold()][:20]
        return completed("Showing up to 20 of your matching listings." if listings else "No listings matched in your account.",
                         [row(item["name"], f"{item.get('stock', 0)} in stock · ₹{item['price']} / {item.get('unit') or 'item'}")
                          for item in listings])
    directory = current_app.extensions["site_agent_dealers"]()
    query = values["query"].casefold()
    matches = [row(item["name"], " · ".join(item[key] for key in ("contact", "phone", "email") if item.get(key)))
               for category, items in directory.items() for item in items
               if query in category.casefold() or query in item["name"].casefold()]
    return completed("Here are matching dealer contacts." if matches else "No dealers matched in the site directory.", matches[:8])


def cart_quantity(values):
    value = values["quantity"]
    if not re.fullmatch(r"[0-9]{1,3}", value) or not 1 <= int(value) <= 100:
        raise AIError("Choose a whole-number cart quantity between 1 and 100.", 400, "invalid_quantity")
    return int(value)


def report_file(values, owner):
    stamp = int(now())
    if values["period"] == "custom":
        if not values["start"] or not values["end"]:
            raise AIError("Enter both report dates.", 400, "invalid_report_range")
        first, last = date.fromisoformat(values["start"]), date.fromisoformat(values["end"])
        if not date(1970, 1, 1) <= first <= last < date.max or (last - first).days >= 366:
            raise AIError("Choose an ordered date range of up to 366 days.", 400, "invalid_report_range")
        start = int(datetime.combine(first, time.min, timezone.utc).timestamp())
        end = int(datetime.combine(last + timedelta(days=1), time.min, timezone.utc).timestamp())
    else:
        start, end = stamp - PERIODS[values["period"]], stamp + 1
    device_query, sensor_query = values["device"], values["sensor"]
    db = get_db()
    device_id, sensor_id = None, None
    if device_query:
        devices = db.execute("""
            SELECT id FROM iot_devices WHERE owner_id = ? AND (id = ? OR name = ? COLLATE NOCASE) LIMIT 2
        """, (owner, device_query, device_query)).fetchall()
        if len(devices) != 1:
            raise AIError("Enter the exact name or ID of one device in your account.", 400, "invalid_report_device")
        device_id = devices[0]["id"]
    if sensor_query:
        sensors = db.execute("""
            SELECT s.id FROM iot_sensors s JOIN iot_devices d ON d.id = s.device_id
            WHERE d.owner_id = ? AND (? IS NULL OR d.id = ?)
            AND (CAST(s.id AS TEXT) = ? OR s.name = ? COLLATE NOCASE) LIMIT 2
        """, (owner, device_id, device_id, sensor_query, sensor_query)).fetchall()
        if len(sensors) != 1:
            raise AIError("Enter the exact name or ID of one sensor in your account.", 400, "invalid_report_sensor")
        sensor_id = sensors[0]["id"]
    return export_report(owner, values["format"], stamp, start, end, device_id=device_id,
                         sensor_id=sensor_id, status=values["status"] or None)


def write_task(task, values, token, account):
    try:
        if not isinstance(token, str) or len(token) > 512:
            raise ValueError
        kind, owner, nonce, csrf = signer().loads(token, max_age=RECEIPT_TTL)
        if (kind, owner, csrf) != (task, account["id"], session["site_guide_csrf"]):
            raise ValueError
    except (BadData, ValueError, TypeError):
        raise AIError("This review expired. Ask the assistant for a new review.", 409, "invalid_task_review") from None

    stamp = int(now())
    db = get_db()
    with db:
        db.execute("BEGIN IMMEDIATE")
        receipt = db.execute("SELECT result FROM site_agent_receipts WHERE nonce = ? AND owner_id = ?",
                             (nonce, owner)).fetchone()
        if receipt:
            return json.loads(receipt["result"])
        if task == "soil":
            size = float(values["farm_size"])
            if not 0 < size <= 100_000 or date.fromisoformat(values["preferred_date"]) < market_today():
                raise AIError("Choose a future or current date and a farm size above zero.", 400, "invalid_booking")
            booking = add_soil_booking(db, account["username"], {**values, "farm_size": size})
            result = completed(f"Soil-test request submitted. Your booking reference is {booking}. Status: pending.")
        else:
            add_community_post(db, account["username"], values["title"], values["content"],
                               crop=None if values["crop"] == "auto" else values["crop"], topic=values["topic"])
            result = completed("Your post was published to the farmer community.")
        db.execute("DELETE FROM site_agent_receipts WHERE expires_at < ?", (stamp,))
        db.execute("INSERT INTO site_agent_receipts VALUES (?, ?, ?, ?)",
                   (nonce, owner, stamp + RECEIPT_TTL, json.dumps(result)))
    if task == "soil":
        current_app.extensions["notify_soil_booking"](account["username"], account["name"] or account["username"],
                                                       booking, values["test_type"])
    return result


def execute_form(task, account):
    if task == "schemes":
        try:
            submitted, files = read_research_form(request)
        except RequestEntityTooLarge:
            raise AIError("Upload up to three documents of 2 MB each.", 413, "form_too_large") from None
    else:
        submitted, files = read_json_object(), ()
    values = normalize_fields(TOOLS[task], submitted)
    if TOOLS[task].writes:
        return jsonify(write_task(task, values, submitted.get("token"), account))
    if task == "reports":
        return report_file(values, account["id"])
    return jsonify(perform_read(task, values, account, files))


def register_tasks(guide):
    @guide.post("/task/<task>")
    def run_task(task):
        if task not in FORM_TOOLS:
            raise AIError("This assistant task is unavailable.", 404, "unknown_task")
        if not secret_matches(session.get("site_guide_csrf"), request.headers.get("X-Site-Guide-CSRF")):
            raise AIError("Reopen the site assistant and try again.", 403, "invalid_csrf")
        kind, account = actor()
        if error := access_error(TOOLS[task], kind):
            raise AIError(error, 401 if kind == "guest" else 403, "task_access")
        return limited(("site-guide", request.remote_addr), execute_form, task, account)
