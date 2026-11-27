from collections import deque
from functools import wraps
import hmac
import json
import os
import secrets
import sqlite3
from threading import Lock
from time import monotonic
from urllib.parse import urlsplit

from flask import Blueprint, current_app, g, jsonify, request, session
from flask_cors import CORS
from werkzeug.exceptions import RequestEntityTooLarge

from iot.db import get_db
from .assistant import answer
from .client import AIError, LocalModel, quiet_sdk_logging

api = Blueprint("local_ai", __name__, url_prefix="/api/ai")
browser = Blueprint("farm_assistant", __name__, url_prefix="/api/assistant")
MAX_PROMPT = 3000
MAX_BODY = 32 * 1024


class RequestLimits:
    def __init__(self):
        self.events = {}
        self.lock = Lock()
        self.inference = Lock()

    def allow(self, identity):
        now = monotonic()
        with self.lock:
            for key, calls in list(self.events.items()):
                while calls and calls[0] <= now - 60:
                    calls.popleft()
                if not calls:
                    del self.events[key]
            if identity not in self.events and len(self.events) >= 1024:
                return False
            calls = self.events.setdefault(identity, deque())
            if len(calls) >= 12:
                return False
            calls.append(now)
            return True


@api.after_request
@browser.after_request
def no_store(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@api.errorhandler(AIError)
@browser.errorhandler(AIError)
def handle_ai_error(error):
    if error.status >= 500:
        current_app.logger.warning("Local AI request failed (%s)", error.code)
    return jsonify(success=False, message=str(error), code=error.code), error.status


@browser.errorhandler(sqlite3.Error)
def handle_database_error(_error):
    return handle_ai_error(AIError("Farm data is temporarily unavailable.", 503, "farm_data_unavailable"))


def secret_matches(expected, supplied):
    return bool(expected and supplied and hmac.compare_digest(expected.encode(), supplied.encode()))


def api_key_required(view):
    @wraps(view)
    def authorized(*args, **kwargs):
        header = request.headers.get("Authorization", "")
        scheme, _, token = header.partition(" ")
        if scheme.lower() != "bearer" or not secret_matches(current_app.config["FLASK_API_KEY"], token):
            return (jsonify(success=False, message="A valid Bearer API key is required."), 401,
                    {"WWW-Authenticate": "Bearer"})
        return limited("api", view, *args, **kwargs)
    return authorized


def session_required(view):
    @wraps(view)
    def authorized():
        username = session.get("username")
        owner = get_db().execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone() if (
            username and not session.get("is_admin")
        ) else None
        if owner is None:
            raise AIError("Sign in with a registered AgriConnect account.", 401, "sign_in_required")
        g.farm_owner = owner["id"]
        if request.method == "POST" and (
            session.get("farm_csrf_owner") != g.farm_owner or not
            secret_matches(session.get("farm_csrf"), request.headers.get("X-Assistant-CSRF"))
        ):
            raise AIError("Refresh the assistant and try again.", 403, "invalid_csrf")
        return view()
    return authorized


def limited(identity, view, *args, **kwargs):
    if not current_app.extensions["farm_ai_limits"].allow(identity):
        return (jsonify(success=False, message="Too many requests. Try again in a minute."), 429,
                {"Retry-After": "60"})
    return view(*args, **kwargs)


def read_json_object():
    if not request.is_json:
        raise AIError("Send a JSON request body.", 415, "json_required")
    if request.content_length is not None and request.content_length > MAX_BODY:
        raise AIError("The request is too large.", 413, "body_too_large")
    try:
        raw = request.stream.read(MAX_BODY + 1)
        if len(raw) > MAX_BODY:
            raise AIError("The request is too large.", 413, "body_too_large")
        payload = json.loads(raw.decode("utf-8"))
    except RequestEntityTooLarge:
        raise AIError("The request is too large.", 413, "body_too_large") from None
    except (ValueError, RecursionError):
        raise AIError("Send valid UTF-8 JSON.", 400, "malformed_json") from None
    if not isinstance(payload, dict):
        raise AIError("Send a JSON object.", 400, "object_required")
    return payload


def request_payload():
    payload = read_json_object()
    message = payload.get("message")
    if not isinstance(message, str) or not message.strip():
        raise AIError("The message field is required.", 400, "message_required")
    if len(message) > MAX_PROMPT:
        raise AIError(f"Enter a message of at most {MAX_PROMPT} characters.", 400, "message_too_long")
    return payload, message.strip()


def conversation(payload):
    history = payload.get("history", [])
    if not isinstance(history, list) or len(history) > 6:
        raise AIError("Conversation history must contain at most six messages.", 400, "invalid_history")
    messages = []
    for item in history:
        if (not isinstance(item, dict) or item.get("role") not in ("user", "assistant")
                or not isinstance(item.get("content"), str) or len(item["content"]) > 600):
            raise AIError("Invalid conversation history.", 400, "invalid_history")
        messages.append({"role": item["role"], "content": item["content"]})
    return messages


def infer(operation):
    lock = current_app.extensions["farm_ai_limits"].inference
    if not lock.acquire(blocking=False):
        return (jsonify(success=False, message="The local model is busy. Try again shortly."), 429,
                {"Retry-After": "5"})
    try:
        with LocalModel(current_app.config) as model:
            selected = model.selected_model()
            return jsonify(success=True, model=selected, **operation(model))
    finally:
        lock.release()


@api.post("/chat")
@api_key_required
def chat():
    _, message = request_payload()
    return infer(lambda model: {"response": model.complete([{"role": "user", "content": message}])})


@api.get("/models")
@api_key_required
def models():
    with LocalModel(current_app.config) as model:
        return jsonify(success=True, models=model.models())


@api.get("/health")
@api_key_required
def health():
    with LocalModel(current_app.config) as model:
        model.models()
    return jsonify(success=True, status="reachable")


@browser.get("/session")
@session_required
def assistant_session():
    if session.get("farm_csrf_owner") != g.farm_owner or "farm_csrf" not in session:
        session["farm_csrf_owner"] = g.farm_owner
        session["farm_csrf"] = secrets.token_urlsafe(32)
    return jsonify(csrf=session["farm_csrf"], max_prompt=MAX_PROMPT)


@browser.post("/chat")
@session_required
def assistant_chat():
    def respond():
        payload, message = request_payload()
        history = conversation(payload)
        return infer(lambda model: answer(model, g.farm_owner, history, message))
    return limited(("farmer", g.farm_owner), respond)


def trusted_origins(configured):
    origins = []
    for origin in configured.split(","):
        try:
            value = origin.strip()
            url = urlsplit(value)
            if (url.scheme in ("http", "https") and url.hostname and url.netloc and not
                    (url.username or url.password or url.path or url.query or url.fragment)
                    and (url.port is None or url.port > 0)
                    and not any(character in value for character in "*?^[]{}()\\")):
                origins.append(value)
        except ValueError:
            continue
    return origins


def register_ai(app, catalog):
    app.extensions["farm_catalog"] = catalog
    app.extensions["farm_ai_limits"] = RequestLimits()
    app.config.update(
        LM_STUDIO_BASE_URL=os.environ.get("LM_STUDIO_BASE_URL", "http://127.0.0.1:1234/v1").strip(),
        LM_STUDIO_API_KEY=os.environ.get("LM_STUDIO_API_KEY", "").strip(),
        LM_STUDIO_MODEL=os.environ.get("LM_STUDIO_MODEL", "").strip(),
        FLASK_API_KEY=os.environ.get("FLASK_API_KEY", "").strip(),
        AI_REQUEST_TIMEOUT=os.environ.get("AI_REQUEST_TIMEOUT", "120"),
    )
    origins = trusted_origins(os.environ.get("AI_TRUSTED_ORIGINS", ""))
    if origins:
        CORS(app, resources={r"^/api/ai(?:/|$).*": {
            "origins": origins, "methods": ["GET", "POST", "OPTIONS"],
            "allow_headers": ["Authorization", "Content-Type"], "supports_credentials": False,
        }})
    quiet_sdk_logging()
    app.register_blueprint(api)
    app.register_blueprint(browser)
