import json
import unittest
from unittest.mock import patch

from flask import Flask
import httpx

import app as project
from farm_ai import RequestLimits, register_ai
import test_iot


class AITests(unittest.TestCase):
    def setUp(self):
        self.client = project.app.test_client()
        self.headers = {"Authorization": "Bearer test-flask-key"}
        self.posts = []
        self.model_ids = ["my-model"]
        self.completions = ["Mock reply"]
        self.failure = None
        config = patch.dict(project.app.config, TESTING=True, FLASK_API_KEY="test-flask-key",
                            LM_STUDIO_BASE_URL="http://127.0.0.1:1234/v1",
                            LM_STUDIO_API_KEY="test-studio-token", LM_STUDIO_MODEL="my-model",
                            AI_REQUEST_TIMEOUT="2")
        limits = patch.dict(project.app.extensions, farm_ai_limits=RequestLimits())
        client = httpx.Client
        transport = patch("farm_ai.client.Client", side_effect=lambda **kwargs:
                          client(transport=httpx.MockTransport(self.upstream), **kwargs))
        for mock in (config, limits, transport):
            mock.start()
            self.addCleanup(mock.stop)

    def upstream(self, request):
        self.assertEqual(request.url.host, "127.0.0.1")
        self.assertEqual(request.headers["Authorization"], "Bearer test-studio-token")
        if self.failure:
            return self.failure(request)
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"object": "list", "data": [
                {"id": model, "object": "model", "created": 0, "owned_by": "local"} for model in self.model_ids
            ]})
        self.assertEqual(request.url.path, "/v1/chat/completions")
        self.posts.append(json.loads(request.content))
        self.assertLessEqual(len(self.posts), len(self.completions))
        return httpx.Response(200, json={
            "id": "chat-1", "model": "my-model", "object": "chat.completion", "created": 0,
            "choices": [{"index": 0, "finish_reason": "stop", "message": {
                "role": "assistant", "content": self.completions[len(self.posts) - 1],
            }}],
        })

    def chat(self, payload):
        return self.client.post("/api/ai/chat", headers=self.headers, json=payload)

    def test_chat_success_and_model_is_controlled_by_server(self):
        result = self.chat({"message": "Explain machine learning", "model": "other"})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json, {"success": True, "response": "Mock reply", "model": "my-model"})
        self.assertEqual(self.posts[0]["model"], "my-model")
        self.assertEqual(self.posts[0]["messages"], [{"role": "user", "content": "Explain machine learning"}])

    def test_all_operator_endpoints_require_bearer_key(self):
        for method, path in [("GET", "/models"), ("GET", "/health"), ("POST", "/chat")]:
            for header in ("", "Bearer incorrect", "Basic test-flask-key"):
                response = self.client.open(f"/api/ai{path}", method=method, headers={"Authorization": header})
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response.headers["WWW-Authenticate"], "Bearer")
        with patch.dict(project.app.config, FLASK_API_KEY=""):
            self.assertEqual(self.client.get("/api/ai/health", headers=self.headers).status_code, 401)

    def test_validation_and_body_bounds(self):
        for payload in ({}, {"message": " "}, {"message": 42}, {"message": "a" * 3001}, ["message"]):
            self.assertEqual(self.chat(payload).status_code, 400)
        self.assertEqual(self.chat({"message": "a" * 33000}).status_code, 413)
        self.assertEqual(self.client.post("/api/ai/chat", headers=self.headers, data="hello").status_code, 415)
        self.assertEqual(self.client.post("/api/ai/chat", headers=self.headers, data="{broken",
                                          content_type="application/json").status_code, 400)
        self.assertEqual(self.posts, [])

    def test_models_are_dynamic_and_empty_list_does_not_trigger_a_switch(self):
        self.model_ids = ["second-model", "my-model", "my-model"]
        result = self.client.get("/api/ai/models", headers=self.headers)
        self.assertEqual(result.json["models"], ["my-model", "second-model"])
        self.model_ids = []
        self.assertEqual(self.client.get("/api/ai/models", headers=self.headers).json["models"], [])
        self.assertEqual(self.client.get("/api/ai/health", headers=self.headers).json["status"], "reachable")
        result = self.chat({"message": "Hello"})
        self.assertEqual((result.status_code, result.json["code"]), (503, "no_models"))
        self.assertEqual(self.posts, [])

    def test_invalid_model_and_external_url_fail_safely(self):
        for model, code in [("not-installed", "model_unavailable"), ("", "model_not_configured")]:
            with patch.dict(project.app.config, LM_STUDIO_MODEL=model):
                response = self.chat({"message": "Hello"})
                self.assertEqual((response.status_code, response.json["code"]), (503, code))
        with patch.dict(project.app.config, LM_STUDIO_BASE_URL="https://external.invalid/v1"):
            response = self.client.get("/api/ai/health", headers=self.headers)
            self.assertEqual(response.json["code"], "invalid_configuration")

    def test_connection_failure_timeout_and_safe_errors(self):
        def connect_error(request):
            raise httpx.ConnectError("secret upstream debug data", request=request)

        def time_out(request):
            raise httpx.ReadTimeout("secret upstream debug data", request=request)

        cases = [(connect_error, 503), (time_out, 504), (lambda _: httpx.Response(500, json={
            "error": {"message": "secret upstream debug data"},
        }), 502)]
        for failure, code in cases:
            self.failure = failure
            with self.assertLogs(project.app.logger, level="WARNING") as output:
                response = self.chat({"message": "private prompt"})
            self.assertEqual(response.status_code, code)
            text = response.get_data(as_text=True) + "".join(output.output)
            for secret in ("secret upstream debug data", "private prompt", "test-studio-token", "test-flask-key"):
                self.assertNotIn(secret, text)

    def test_rate_limit_and_default_cors(self):
        for _ in range(12):
            response = self.client.get("/api/ai/health",
                                       headers=self.headers | {"Origin": "https://untrusted.test"})
            self.assertEqual(response.status_code, 200)
            self.assertNotIn("Access-Control-Allow-Origin", response.headers)
        response = self.client.get("/api/ai/health", headers=self.headers)
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.headers["Retry-After"], "60")

    def test_explicit_cors_allowlist(self):
        app = Flask("assistant_cors_test")
        with patch.dict("os.environ", AI_TRUSTED_ORIGINS="https://trusted.test,*"):
            register_ai(app, list)
        client = app.test_client()
        for origin in ("https://trusted.test", "https://trusted.test.evil", "https://elsewhere.test"):
            response = client.options("/api/ai/chat", headers={
                "Origin": origin, "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "Authorization, Content-Type",
            })
            self.assertEqual(response.headers.get("Access-Control-Allow-Origin"),
                             origin if origin == "https://trusted.test" else None)

    def assistant_fixture(self):
        fixture = test_iot.MonitoringTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        return fixture

    def test_browser_session_csrf_and_catalog_resolve_model_proposal(self):
        fixture = self.assistant_fixture()
        visitor = project.app.test_client()
        self.assertEqual(visitor.get("/assistant").location, "/login.html?next=assistant")
        self.assertEqual(visitor.get("/api/assistant/session", headers=self.headers).status_code, 401)
        session = fixture.client.get("/api/assistant/session").json
        self.assertEqual(fixture.client.get("/api/ai/models").status_code, 401)
        self.assertEqual(fixture.client.post("/api/assistant/chat", json={"message": "add tomatoes"}).status_code, 403)
        self.completions = [json.dumps({"action": "add", "items": [{"query": "tomatoes", "quantity": 2}]})]
        catalog = lambda: [{"id": 12, "name": "Fresh Tomato", "price": 40, "unit": "kg", "stock": 10}]
        with patch.dict(project.app.extensions, farm_catalog=catalog):
            result = fixture.client.post("/api/assistant/chat", headers={"X-Assistant-CSRF": session["csrf"]},
                                         json={"message": "Add two lots of tomatoes"})
        self.assertEqual(result.status_code, 200)
        group = result.json["groups"][0]
        self.assertEqual(group["quantity"], 2)
        self.assertEqual(group["products"][0]["price"], 40)
        self.assertIn("response_format", self.posts[0])

    def test_sensor_summary_respects_ownership_through_model_and_response(self):
        fixture = self.assistant_fixture()
        device = fixture.device()
        sensor = fixture.sensor(device, "Private Orchard Temperature")
        fixture.ingest(device, fixture.provision(device), [(sensor, 21.5)])
        second = project.app.test_client()
        fixture.signup(second, "other-account")
        plan = json.dumps({"action": "sensors", "period": "week", "sensor": ""})
        self.completions = [plan, "The reliable average was 21.5 degrees Celsius.", plan]
        for client in (fixture.client, second):
            csrf = client.get("/api/assistant/session").json["csrf"]
            response = client.post("/api/assistant/chat", headers={"X-Assistant-CSRF": csrf},
                                   json={"message": "Summarize the sensor reports"})
            self.assertEqual(response.status_code, 200)
            if client is second:
                self.assertEqual(response.json["summary"]["sensors"], [])
                self.assertNotIn("Private Orchard", json.dumps(self.posts[-1]))
            else:
                self.assertEqual(response.json["summary"]["sensors"][0]["mean"], 21.5)
                self.assertIn("Private Orchard", json.dumps(self.posts[1]))


if __name__ == "__main__":
    unittest.main()
