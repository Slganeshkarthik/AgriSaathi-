"""Create Flask applications and register the AgriConnect features."""

import os
import secrets
from threading import BoundedSemaphore

from dotenv import load_dotenv
from flask import Flask
from flask_cors import CORS

from farm_ai import register_ai
from farm_ai.decisions import register_decisions
from farm_ai.research import USER_AGENT
from farm_ai.research_sources import CrossrefSearch, ReferenceCache
from farm_ai.site_guide import guide
from iot import register_iot

from .database import initialize_database
from .features.accounts.routes import bp as accounts
from .features.admin.notifications import notify_admin_soil_test
from .features.admin.routes import bp as admin
from .features.checkout.routes import bp as checkout
from .features.community.routes import bp as community
from .features.feedback.routes import bp as feedback
from .features.orders.routes import bp as orders
from .features.portal.routes import bp as portal
from .features.seller.routes import bp as seller
from .features.soil_testing.routes import bp as soil_testing
from .features.storefront.catalog import assistant_catalog, read_catalog
from .features.storefront.routes import bp as storefront
from .settings import DEFAULT_DATABASE, DEFAULT_REACT_BUILD, PROJECT_ROOT, UPLOAD_FOLDER, database_path


def create_app(config=None):
    load_dotenv(PROJECT_ROOT / ".env")
    app = Flask(__name__, static_folder=PROJECT_ROOT / "static", template_folder=PROJECT_ROOT / "templates")
    app.config.from_mapping(
        SECRET_KEY=os.getenv("SECRET_KEY") or secrets.token_hex(32),
        MAX_CONTENT_LENGTH=16 * 1024 * 1024,
        MAX_COOKIE_SIZE=4096,
        SESSION_COOKIE_SECURE=os.getenv("SESSION_COOKIE_SECURE") == "1",
        SESSION_COOKIE_SAMESITE="Lax",
        SITE_GUIDE_USE_GEMINI=os.getenv("SITE_GUIDE_USE_GEMINI") == "1",
        SITE_GUIDE_WEB_RESEARCH=os.getenv("SITE_GUIDE_WEB_RESEARCH", "1") == "1",
        SITE_GUIDE_WIKI_USER_AGENT=os.getenv("SITE_GUIDE_WIKI_USER_AGENT", "").strip() or USER_AGENT,
        BRAVE_SEARCH_API_KEY=os.getenv("BRAVE_SEARCH_API_KEY", "").strip(),
        DATABASE_PATH=DEFAULT_DATABASE,
        REACT_BUILD=DEFAULT_REACT_BUILD,
    )
    CORS(app, resources={
        r"/(?!api/(?:iot|ai|assistant|site-guide|farmer-dashboard)(?:/|$)).*": {"supports_credentials": True},
    })

    UPLOAD_FOLDER.mkdir(exist_ok=True)
    app.extensions["admin_notifications"] = []
    app.extensions["notify_soil_booking"] = notify_admin_soil_test
    app.extensions["site_agent_dealers"] = lambda: read_catalog("dealers.json")
    app.extensions["site_guide_reference_cache"] = ReferenceCache()
    app.extensions["site_guide_crossref"] = CrossrefSearch()
    app.extensions["site_guide_research_slots"] = BoundedSemaphore(4)

    register_iot(app, database_path)
    register_ai(app, assistant_catalog)
    register_decisions(app)
    for blueprint in (guide, accounts, admin, checkout, community, feedback, orders, portal, seller, soil_testing, storefront):
        app.register_blueprint(blueprint)

    if config is not None:
        app.config.update(config)

    @app.cli.command("init-db")
    def init_db_command():
        """Initialize the database and apply migrations."""
        initialize_database(database_path())

    return app
