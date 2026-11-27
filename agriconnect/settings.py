"""Paths shared by Flask features and the frontend asset loader."""

from pathlib import Path

from flask import current_app


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATABASE = PROJECT_ROOT / "user_database.db"
DEFAULT_REACT_BUILD = PROJECT_ROOT / "frontend" / "build"
PUBLIC_ASSETS = PROJECT_ROOT / "frontend" / "public"
SERVICE_SIDEBAR = PUBLIC_ASSETS / "service-sidebar"
SITE_GUIDE_ASSETS = PUBLIC_ASSETS / "site-guide"
UPLOAD_FOLDER = PROJECT_ROOT / "static" / "uploads"


def configured_path(key):
    value = current_app.config[key]
    return Path(value() if callable(value) else value)


def database_path():
    return configured_path("DATABASE_PATH")
