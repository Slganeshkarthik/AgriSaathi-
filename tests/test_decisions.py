from datetime import date, timedelta
from io import BytesIO, StringIO
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

import httpx
from reportlab.pdfgen.canvas import Canvas

import app as project
from farm_ai import RequestLimits
from farm_ai.decision_market import import_market_csv
from farm_ai.decision_models import gemini_complete
from iot.db import get_db


class FarmerDecisionTests(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).with_name(f"market-test-{uuid4().hex}.db")
        self.addCleanup(path.unlink, missing_ok=True)
        self.enterContext(patch.object(project, "DB_PATH", str(path)))
        self.enterContext(patch.dict(project.app.extensions, farm_ai_limits=RequestLimits()))
        self.enterContext(patch.dict(project.app.config, TESTING=True, SESSION_COOKIE_SECURE=False,
                                     LM_STUDIO_MODEL="local-test", GEMINI_API_KEY="test-only", AGMARKNET_API_KEY=""))
        self.today = date(2026, 11, 24)
        self.enterContext(patch("farm_ai.decisions.market_today", return_value=self.today))
        self.enterContext(patch("farm_ai.decision_market.market_today", return_value=self.today))
        project.init_db()
        self.client = project.app.test_client()
        self.client.post("/signup", data={"username": "grower", "password": "test-only", "login_type": "farmer"})
        self.csrf = self.client.get("/api/farmer-dashboard/session").json["csrf"]
        self.market = dict(state="Maharashtra", district="Nashik", market="Lasalgaon", commodity="Onion",
                           horizon=7, buyer_demand="rising")

    def submit(self, endpoint, payload):
        return self.client.post(f"/api/farmer-dashboard/{endpoint}", json=payload,
                                headers={"X-Farm-Decision-CSRF": self.csrf})

    def load_history(self):
        lines = ["state,district,market,commodity,variety,grade,date,modal_price,arrivals_tonnes,traded_tonnes"]
        for index, offset in enumerate((12, 10, 7, 5, 2)):
            day = self.today - timedelta(days=offset)
            lines.append(f"Maharashtra,Nashik,Lasalgaon,Onion,Red,FAQ,{day},{2200 + index * 50},{80 + index},{50 + index}")
        lines.append(f"Maharashtra,Nashik,Lasalgaon,Onion,White,FAQ,{self.today},4500,90,70")
        with project.app.app_context():
            import_market_csv(get_db(), StringIO("\n".join(lines)), "Test mandi data", "https://example.test/market")

    def test_farmer_session_and_request_validation(self):
        guest = project.app.test_client()
        self.assertEqual(guest.get("/farmer-dashboard").location, "/login.html?next=farmer-dashboard")
        self.assertEqual(guest.get("/api/farmer-dashboard/session").status_code, 401)
        guest.post("/api/signup", json={"username": "shopper", "password": "test-only"})
        self.assertEqual(guest.get("/farmer-dashboard").status_code, 403)
        self.assertEqual(guest.get("/api/farmer-dashboard/session").status_code, 403)
        self.assertEqual(self.client.get("/api/me").json["user"]["login_type"], "farmer")
        self.assertEqual(self.client.post("/api/farmer-dashboard/price-forecast", json=self.market).status_code, 403)
        self.assertEqual(self.submit("price-forecast", {**self.market, "horizon": 7.0}).status_code, 400)

    def test_price_forecast_combines_models_and_preserves_variety(self):
        self.load_history()
        proposal = dict(low=2250, estimate=2420, high=2600, reasoning="The modal price rose.",
                        uncertainty="Volume is a proxy.", sources=["market-data", "buyer-demand"])
        local = json.dumps(proposal)
        gemini = json.dumps({**proposal, "low": 2300, "estimate": 2460, "high": 2660})
        with (patch("farm_ai.decision_models.local_complete", return_value=local) as local_call,
              patch("farm_ai.decision_models.gemini_complete", return_value=gemini) as cloud_call):
            result = self.submit("price-forecast", self.market).json
            self.assertEqual(result["market"]["variety"], "red")
            self.assertEqual(result["forecast"], {"low": 2250, "estimate": 2440, "high": 2660})
            self.assertEqual(result["target_date"], "2026-12-01")
            self.assertEqual(result["summary"]["observations"], 5)
            prompt = local_call.call_args.args[1]
            self.assertEqual(prompt, cloud_call.call_args.args[1])
            self.assertIn('"buyer_demand": "rising"', prompt)
            self.assertIn('"traded_tonnes": 54.0', prompt)
            self.assertNotIn("grower", prompt)

    def test_no_prediction_without_history_or_validated_model(self):
        with patch("farm_ai.decisions.models") as models:
            result = self.submit("price-forecast", self.market).json
            self.assertFalse(result["ready"])
            self.assertIsNone(result["forecast"])
            models.assert_not_called()
        self.load_history()
        bad = json.dumps({"low": 9, "estimate": 10, "high": 12, "reasoning": "The wrong scale", "uncertainty": "Unknown",
                          "sources": ["market-data"]})
        with (patch("farm_ai.decision_models.local_complete", return_value=bad),
              patch("farm_ai.decision_models.gemini_complete", side_effect=httpx.ConnectError("offline"))):
            result = self.submit("price-forecast", self.market).json
        self.assertTrue(result["ready"])
        self.assertIsNone(result["forecast"])
        self.assertEqual([model["status"] for model in result["models"]], ["invalid", "unavailable"])

    def test_live_market_quote_is_retained_without_fabricating_history(self):
        quote = {"state": "Maharashtra", "district": "Nashik", "market": "Lasalgaon", "commodity": "Onion",
                 "variety": "Red", "grade": "FAQ", "arrival_date": "24/11/2026", "modal_price": "2320"}
        response = httpx.Response(200, request=httpx.Request("GET", "https://api.data.gov.in"), json={"records": [quote]})
        with (patch.dict(project.app.config, AGMARKNET_API_KEY="test-only"),
              patch("farm_ai.decision_market.httpx.get", return_value=response) as get):
            result = self.submit("price-forecast", self.market).json
        self.assertEqual(result["feed"], "refreshed")
        self.assertEqual(get.call_args.kwargs["params"]["filters[market]"], "Lasalgaon")
        self.assertIsNone(result["forecast"])
        saved = self.submit("price-forecast", self.market).json
        self.assertEqual(saved["summary"]["latest_price"], 2320)
        self.assertEqual(saved["signals"]["arrivals"], None)

    def test_crop_suggestions_use_weather_and_only_retrieved_citations(self):
        conditions = dict(location="Pune, Maharashtra", planting_date=self.today.isoformat(), soil="loam", soil_ph=6.5,
                          irrigation="limited", drainage="well drained", goal="low water", previous_crop="Maize",
                          expected_rain_mm=2, expected_high_c=28)

        def local(_config, prompt, schema):
            self.assertIn('"rainfall": 2', prompt)
            crop = schema["properties"]["suggestions"]["items"]["properties"]["crop_id"]["enum"][0]
            return json.dumps({"suggestions": [{"crop_id": crop, "why": "Conditions match the guide.",
                                                "risk": "Limited irrigation", "next_step": "Check sowing moisture",
                                                "sources": [crop, "field-weather"]}], "caveat": "Check the local season."})

        def gemini(config, prompt, schema):
            response = json.loads(local(config, prompt, schema))
            response["suggestions"][0]["sources"] = ["unretrieved-source"]
            return json.dumps(response)

        with (patch("farm_ai.decisions.planting_weather", return_value=(None, "Local weather is unavailable.")),
              patch("farm_ai.decision_models.local_complete", side_effect=local),
              patch("farm_ai.decision_models.gemini_complete", side_effect=gemini)):
            result = self.submit("crop-suggestions", conditions).json
        self.assertEqual([model["status"] for model in result["models"]], ["used", "invalid"])
        self.assertEqual(result["weather"]["place"], conditions["location"])
        self.assertEqual(len(result["suggestions"]), 1)
        self.assertTrue(any(source["id"] == "field-weather" and not source["url"] for source in result["sources"]))

    def test_gemini_rest_request_handles_structured_response(self):
        config = {"GEMINI_MODEL": "gemini-3.5-flash-lite", "GEMINI_API_KEY": "test-only"}
        schema = {"type": "object"}
        response = httpx.Response(200, request=httpx.Request("POST", "https://generativelanguage.googleapis.com"),
                                  json={"candidates": [{"finishReason": "STOP", "content": {"parts": [
                                      {"text": "internal", "thought": True}, {"text": "{}"}]}}]})
        with patch("farm_ai.decision_models.httpx.post", return_value=response) as send:
            self.assertEqual(gemini_complete(config, "Prompt", schema), "{}")
        self.assertEqual(send.call_args.kwargs["headers"], {"x-goog-api-key": "test-only"})
        self.assertEqual(send.call_args.kwargs["json"]["generationConfig"]["responseJsonSchema"], schema)

    def submit_schemes(self, data):
        return self.client.post("/api/farmer-dashboard/government-schemes", data=data, content_type="multipart/form-data",
                                headers={"X-Farm-Decision-CSRF": self.csrf})

    def test_scheme_research_uses_both_models_and_isolates_private_passages(self):
        profile_note = b"Tenant farmer in Odisha. Family has landless livelihood needs. Marker PRIVATE-GROWER-NOTE."

        def assessment(id_, *sources):
            return json.dumps({"matches": [{"scheme_id": id_, "fit": "needs-verification", "reason": "Check the farm category.",
                                            "verify": "Confirm the current registration requirements.", "sources": [id_, *sources]}]})

        with (patch("farm_ai.decision_models.local_complete", return_value=assessment("odisha-cm-kisan", "document-1-1-1")) as local,
              patch("farm_ai.decision_models.gemini_complete", return_value=assessment("pm-kisan")) as gemini):
            response = self.submit_schemes({"goal": "income", "documents": (BytesIO(profile_note), "private-farm-note.txt")})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        result = response.json
        self.assertEqual([model["status"] for model in result["models"]], ["used", "used"])
        self.assertIn("PRIVATE-GROWER-NOTE", local.call_args.args[1])
        self.assertIn("odisha-cm-kisan", local.call_args.args[1])
        for token in ("PRIVATE-GROWER-NOTE", "private-farm-note.txt", "document-1", "odisha-cm-kisan", "Odisha"):
            self.assertNotIn(token, gemini.call_args.args[1] + json.dumps(gemini.call_args.args[2]))
        self.assertNotIn("PRIVATE-GROWER-NOTE", response.get_data(as_text=True))
        match = next(item for item in result["results"] if item["scheme"]["id"] == "odisha-cm-kisan")
        self.assertEqual(match["assessments"][0]["sources"], ["odisha-cm-kisan", "document-1-1-1"])
        self.assertEqual(result["document_sources"][0]["title"], "Document 1 · Document text · Passage 1")

    def test_readable_pdf_and_word_uploads_and_unreadable_scan(self):
        pdf = BytesIO()
        book = Canvas(pdf)
        book.drawString(40, 800, "Unrelated first page")
        book.showPage()
        book.drawString(40, 800, "Tenant farmer needs crop insurance. The land lease is current.")
        book.save()
        pdf.seek(0)
        word = BytesIO()
        with ZipFile(word, "w") as package:
            package.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                             '<w:body><w:p><w:r><w:t>Sharecropper seeking insurance for maize.</w:t></w:r></w:p></w:body></w:document>')
        word.seek(0)
        blank = BytesIO()
        scan = Canvas(blank)
        scan.rect(10, 10, 30, 30)
        scan.save()
        blank.seek(0)
        with (patch.dict(project.app.config, GEMINI_API_KEY=""),
              patch("farm_ai.decision_models.local_complete", return_value='{"matches": []}') as local):
            result = self.submit_schemes({"goal": "insurance", "documents": [
                (pdf, "lease.pdf"), (word, "crop.docx"), (blank, "scan.pdf"),
            ]}).json
        self.assertEqual([file["status"] for file in result["documents"]], ["read", "read", "skipped"])
        self.assertIn("searchable PDF", result["documents"][2]["message"])
        self.assertEqual(result["document_sources"][0]["id"], "document-1-2-1")
        self.assertIn("Sharecropper seeking insurance", local.call_args.args[1])
        self.assertEqual(result["results"][0]["scheme"]["id"], "pmfby")
        self.assertEqual(result["results"][0]["assessments"], [])

    def test_scheme_request_validation_and_official_fallback(self):
        self.assertEqual(self.client.post("/api/farmer-dashboard/government-schemes", json={},
                                         headers={"X-Farm-Decision-CSRF": self.csrf}).status_code, 415)
        self.assertEqual(self.submit_schemes({"state": "invalid"}).status_code, 400)
        too_many = self.submit_schemes({"documents": [(BytesIO(b"test"), f"{index}.txt") for index in range(4)]})
        self.assertEqual(too_many.status_code, 400)
        with patch.dict(project.app.config, GEMINI_API_KEY="", LM_STUDIO_MODEL=""):
            result = self.submit_schemes({"goal": "irrigation", "state": "Tamil Nadu"}).json
        scheme = result["results"][0]["scheme"]
        self.assertEqual(scheme["id"], "pdmc")
        self.assertIn("tn.gov.in", scheme["action_url"])
        self.assertEqual([model["status"] for model in result["models"]], ["unconfigured", "unconfigured"])
