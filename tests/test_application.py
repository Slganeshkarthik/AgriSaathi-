from pathlib import Path
import unittest
from uuid import uuid4

from agriconnect.application import create_app


class ApplicationFactoryTests(unittest.TestCase):
    def new_app(self):
        path = Path(__file__).with_name(f"application-test-{uuid4().hex}.db")
        self.addCleanup(path.unlink, missing_ok=True)
        app = create_app({
            "DATABASE_PATH": path, "TESTING": True, "SESSION_COOKIE_SECURE": False,
        })
        result = app.test_cli_runner().invoke(args=["init-db"])
        self.assertEqual(result.exit_code, 0, result.output)
        return app

    def test_apps_can_run_with_separate_databases_and_notifications(self):
        first, second = self.new_app(), self.new_app()
        for app in (first, second):
            client = app.test_client()
            self.assertEqual(client.post("/api/signup", json={
                "username": "factory-account", "password": "test-only",
            }).status_code, 200)
            self.assertEqual(client.get("/profile.html").status_code, 200)

        with first.app_context():
            first.extensions["notify_soil_booking"]("factory-account", "Test Farmer", "STTEST", "basic")
        self.assertEqual(len(first.extensions["admin_notifications"]), 1)
        self.assertEqual(second.extensions["admin_notifications"], [])

    def test_grouped_templates_keep_their_existing_routes(self):
        client = self.new_app().test_client()
        for route in (
            "/", "/home.html", "/farmers2.html", "/30-min.html", "/contact.html",
            "/cart.html", "/login.html", "/signup.html", "/community.html",
        ):
            with self.subTest(route=route):
                self.assertEqual(client.get(route).status_code, 200)
