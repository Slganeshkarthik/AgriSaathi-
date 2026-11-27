from datetime import timedelta
from io import BytesIO
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx

import app as project
from farm_ai import RequestLimits
from farm_ai.decision_market import market_today
from farm_ai.research_sources import BRAVE_URL, CROSSREF_URL, CrossrefSearch, ReferenceCache
from iot.db import get_db


class SiteGuideTests(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).with_name(f"guide-test-{uuid4().hex}.db")
        self.addCleanup(path.unlink, missing_ok=True)
        self.enterContext(patch.object(project, "DB_PATH", str(path)))
        self.enterContext(patch.dict(project.app.extensions, farm_ai_limits=RequestLimits(),
                                     site_guide_reference_cache=ReferenceCache(), site_guide_crossref=CrossrefSearch()))
        self.enterContext(patch.dict(project.app.config, TESTING=True, SESSION_COOKIE_SECURE=False,
                                     LM_STUDIO_MODEL="", SITE_GUIDE_USE_GEMINI=False, GEMINI_API_KEY="",
                                     SITE_GUIDE_WEB_RESEARCH=False, BRAVE_SEARCH_API_KEY=""))
        project.init_db()
        self.client = project.app.test_client()
        self.csrf = self.client.get("/api/site-guide/session").json["csrf"]

    def chat(self, message, **context):
        return self.client.post("/api/site-guide/chat", json={"message": message, **context},
                                headers={"X-Site-Guide-CSRF": self.csrf})

    def sign_in(self, username="grower", role="farmer"):
        self.client.post("/signup", data={"username": username, "password": "test-only", "login_type": role})
        self.csrf = self.client.get("/api/site-guide/session").json["csrf"]

    def task(self, task, **kwargs):
        return self.client.post(f"/api/site-guide/task/{task}", headers={"X-Site-Guide-CSRF": self.csrf}, **kwargs)

    def test_public_widget_and_direct_navigation(self):
        html = self.client.get("/farmers2.html").get_data(as_text=True)
        self.assertIn('src="/site-guide/speech.js"', html)
        self.assertIn('src="/site-guide/guide.js"', html)
        self.assertLess(html.index('/site-guide/speech.js'), html.index('/site-guide/guide.js'))
        with self.client.get("/site-guide/guide.css") as stylesheet:
            self.assertEqual(stylesheet.status_code, 200)
        self.assertEqual(self.client.post("/api/site-guide/chat", json={"message": "open cart"}).status_code, 403)
        result = self.chat("Open my cart").json
        self.assertTrue(result["navigate"])
        self.assertEqual(result["destination"]["href"], "/cart.html")
        self.assertEqual(result["destination"]["react"], "/cart")
        result = self.chat("Where are government schemes?").json
        self.assertFalse(result["navigate"])
        self.assertEqual(result["destination"]["href"], "/farmer-dashboard?tool=schemes")
        self.assertIn("farmer account", result["response"])
        opened = self.chat("Open it", last_destination=result["destination"]["id"]).json
        self.assertTrue(opened["navigate"])
        self.assertEqual(opened["destination"], result["destination"])

    def test_model_receives_site_evidence_and_cannot_invent_links(self):
        plan = json.dumps({"action": "open", "page": "reports", "reply": "Choose a time range and format to export sensor data."})
        with (patch.dict(project.app.config, LM_STUDIO_MODEL="local-test"),
              patch("farm_ai.decision_models.local_complete", return_value=plan) as model):
            result = self.chat("Where do I export a file with my measurements?", page_path="/iot").json
            self.assertFalse(result["navigate"])
            self.assertEqual(result["destination"]["href"], "/iot?section=reports")
            prompt = model.call_args.args[1]
            self.assertIn('"current_page": "iot"', prompt)
            self.assertIn("Download sensor reports", prompt)
            model.return_value = json.dumps({"action": "open", "page": "https://example.test", "reply": "Open it."})
            result = self.chat("Open https://example.test").json
            self.assertIsNone(result["destination"])
            self.assertFalse(result["navigate"])

    def test_role_requirements_and_non_navigation(self):
        self.assertIsNone(self.chat("Open admin panel").json["destination"])
        self.assertFalse(self.chat("Open cart or profile").json["navigate"])
        self.assertFalse(self.chat("Don't open cart").json["navigate"])
        self.client.post("/api/signup", json={"username": "shopper", "password": "test-only"})
        self.csrf = self.client.get("/api/site-guide/session").json["csrf"]
        result = self.chat("Open government schemes").json
        self.assertIsNone(result["destination"])
        self.assertIn("farmer account", result["response"])

    def test_general_questions_use_retrieved_sources_and_reuse_public_excerpts(self):
        wiki = {"pages": [{"title": "Photosynthesis", "key": "Photosynthesis",
                           "excerpt": "<span>Photosynthesis</span> converts light energy into chemical energy."}]}
        answer = json.dumps({"status": "answered", "answer": "It converts light energy into chemical energy.",
                             "explanation": "This lets plants store energy captured from sunlight.",
                             "sources": ["reference-1"]})
        with (patch.dict(project.app.config, SITE_GUIDE_WEB_RESEARCH=True, LM_STUDIO_MODEL="local-test"),
              patch("farm_ai.research_sources.fetch_json", return_value=wiki) as fetch,
              patch("farm_ai.decision_models.local_complete", return_value=answer) as model):
            self.assertTrue(self.client.get("/api/site-guide/session").json["web_research_enabled"])
            result = self.chat("How does photosynthesis work?").json
            self.assertEqual(result["results"][0]["links"],
                             [{"href": "https://en.wikipedia.org/wiki/Photosynthesis", "label": "Photosynthesis"}])
            self.assertIn("\n\nThis lets plants store energy", result["response"])
            self.assertFalse(result["navigate"])
            self.assertIsNone(result["destination"])
            self.assertEqual(fetch.call_args.args[1]["q"], "photosynthesis")
            self.assertIn("converts light energy", model.call_args.args[1])
            model.return_value = answer.replace("reference-1", "invented-reference")
            result = self.chat("Search the web for photosynthesis").json
            self.assertIn("couldn’t finish analyzing the sources", result["response"])
            self.assertNotIn("rows", result["results"][0])
            self.assertNotIn("links", result["results"][0])
            self.assertNotIn("invented-reference", json.dumps(result))
            fetch.assert_called_once()

    def test_general_chat_uses_gemini_first_and_revises_a_saved_draft(self):
        draft = json.dumps({"action": "answer", "reply": "Dear co-op, could you confirm the delivery time?"})
        revision = json.dumps({"action": "answer", "reply": "Hi, when will my delivery arrive?"})
        with (patch.dict(project.app.config, SITE_GUIDE_USE_GEMINI=True, GEMINI_API_KEY="test-only",
                         LM_STUDIO_MODEL="local-test", SITE_GUIDE_WEB_RESEARCH=True),
              patch("farm_ai.decision_models.gemini_complete", side_effect=[draft, revision]) as cloud,
              patch("farm_ai.decision_models.local_complete") as local,
              patch("farm_ai.research_sources.fetch_json") as fetch):
            message = "Write a delivery-time request using these notes.\n" + "Keep the tone polite. " * 30
            self.assertIn("Dear co-op", self.chat(message).json["response"])
            result = self.chat("Can you make it shorter?", page_path="/community.html").json
            self.assertEqual(result["response"], "Hi, when will my delivery arrive?")
            self.assertIsNone(result["destination"])
            self.assertIn("Dear co-op", cloud.call_args.args[1])
            local.assert_not_called()
            fetch.assert_not_called()

    def test_stable_questions_can_use_local_knowledge_when_cloud_and_web_fail(self):
        unavailable = httpx.ConnectError("unavailable")
        local_answer = json.dumps({"action": "answer", "reply": "Plants use light to make sugars."})
        with (patch.dict(project.app.config, SITE_GUIDE_USE_GEMINI=True, GEMINI_API_KEY="test-only",
                         LM_STUDIO_MODEL="local-test", SITE_GUIDE_WEB_RESEARCH=True),
              patch("farm_ai.decision_models.gemini_complete", side_effect=unavailable) as cloud,
              patch("farm_ai.decision_models.local_complete", return_value=local_answer) as local,
              patch("farm_ai.research_sources.fetch_json", side_effect=unavailable)):
            result = self.chat("How does photosynthesis work?").json["results"][0]
            self.assertEqual(result, {"response": "Plants use light to make sugars.", "note": "General knowledge"})
            self.assertEqual(self.client.get("/api/site-guide/session").json["turns"][-1]["note"], "General knowledge")
            cloud.assert_called_once()
            local.assert_called_once()
            result = self.chat("What is the latest research on photosynthesis?").json["results"][0]
            self.assertNotIn("note", result)
            self.assertNotIn("Plants use light", result["response"])
            result = self.chat("Tomorrow's rainfall in Nashik").json["results"][0]
            self.assertIn("sources", result["response"])
            local.assert_called_once()

    def test_research_followups_send_only_relevant_public_context(self):
        wiki = {"pages": [{"title": "Drip irrigation", "key": "Drip_irrigation",
                           "excerpt": "Drip irrigation directs water to the roots of plants."}]}
        history = [
            {"role": "user", "content": "What is my account email? test@example.com"},
            {"role": "assistant", "content": "Open your profile to check."},
            {"role": "user", "content": "Explain drip irrigation"},
            {"role": "assistant", "content": "Here is an overview."},
        ]
        insufficient = json.dumps({"status": "insufficient", "answer": "How steep is the slope?",
                                  "explanation": "The source explains root-zone watering without testing slope.",
                                  "sources": ["reference-1"]})
        with (patch.dict(project.app.config, SITE_GUIDE_WEB_RESEARCH=True, LM_STUDIO_MODEL="local-test"),
              patch("farm_ai.research_sources.fetch_json", return_value=wiki) as fetch,
              patch("farm_ai.decision_models.local_complete", return_value=insufficient) as model):
            result = self.chat("And on slopes", history=history).json
            self.assertIn("How steep is the slope?", result["response"])
            self.assertIn("without testing slope", result["response"])
            self.assertEqual(result["results"][0]["links"][0]["label"], "Drip irrigation")
            self.assertEqual(fetch.call_args.args[1]["q"], "Explain drip irrigation on slopes")
            self.assertNotIn("test@example.com", model.call_args.args[1])
            result = self.chat("Search the web for details on test@example.com", history=history).json
            self.assertIn("without contact information", result["response"])
            fetch.assert_called_once()
            self.assertTrue(self.chat("Open my cart").json["navigate"])
            self.assertIn("depends on the cause", self.chat("tell me best pestcide to spry in tomato plants").json["response"])
            fetch.assert_called_once()

    def test_recent_web_research_validates_links_and_distinguishes_encyclopedia_sources(self):
        web = {"web": {"results": [
            {"title": "Weekly update", "description": "The university published a new research update.",
             "url": "https://www.example.edu/update"},
            {"title": "Private control panel", "description": "Fake result", "url": "https://127.0.0.1/settings"},
            {"title": "Invalid result", "description": "Fake result", "url": "javascript:alert(1)"},
        ]}}
        wiki = {"pages": [{"title": "Wheat", "key": "Wheat", "excerpt": "Wheat is a cereal grain."}]}
        review = json.dumps({"status": "answered", "answer": "A university published a research update.",
                             "explanation": "The update comes from the university’s release.", "sources": ["reference-1"]})
        background = json.dumps({"status": "answered", "answer": "Wheat is a cereal grain.",
                                 "explanation": "The encyclopedia describes the crop’s classification. " * 13
                                 + "Its botanical classification does not depend on the publication date.",
                                 "sources": ["reference-1"]})
        with (patch.dict(project.app.config, SITE_GUIDE_WEB_RESEARCH=True, BRAVE_SEARCH_API_KEY="test-key",
                         SITE_GUIDE_USE_GEMINI=True, GEMINI_API_KEY="test-only"),
              patch("farm_ai.research_sources.fetch_json", side_effect=[web, {}, wiki]) as fetch,
              patch("farm_ai.decision_models.gemini_complete", side_effect=[review, background]) as model):
            result = self.chat("Search the web for the latest wheat research").json
            self.assertEqual([link["href"] for link in result["results"][0]["links"]], ["https://www.example.edu/update"])
            self.assertEqual(fetch.call_args.args[0], BRAVE_URL)
            self.assertEqual(fetch.call_args.args[1]["freshness"], "pw")
            result = self.chat("What is the latest wheat research?").json
            self.assertIn("Wheat is a cereal grain.", result["response"])
            self.assertIn("botanical classification does not depend", result["response"])
            self.assertIn("couldn’t verify that these findings are the latest", result["response"])
            self.assertEqual(result["results"][0]["links"][0]["href"], "https://en.wikipedia.org/wiki/Wheat")
            self.assertIn("The search retrieved historical evidence.", model.call_args.args[1])

    def test_research_falls_back_to_public_abstracts_when_wikipedia_is_unavailable(self):
        abstract = "<p>" + "The study measured water use under different irrigation systems. " * 12
        abstract += "Drip irrigation used less water in this trial.</p>"
        crossref = {"message": {"items": [{"DOI": "10.1234/irrigation", "title": ["Irrigation study"],
                                         "abstract": abstract}]}}
        answer = json.dumps({"status": "answered", "answer": "Drip irrigation used less water in this trial.",
                             "explanation": "The researchers compared water use across irrigation systems.",
                             "sources": ["reference-1"]})
        with (patch.dict(project.app.config, SITE_GUIDE_WEB_RESEARCH=True, LM_STUDIO_MODEL="local-test"),
              patch("farm_ai.research_sources.fetch_json", side_effect=[httpx.ConnectError("offline"), crossref]) as fetch,
              patch("farm_ai.decision_models.local_complete", return_value=answer) as model):
            result = self.chat("How does drip irrigation work?").json
            self.assertEqual(fetch.call_args.args[0], CROSSREF_URL)
            self.assertEqual(fetch.call_args.args[1]["query.bibliographic"], "drip irrigation")
            self.assertEqual(result["results"][0]["links"][0]["href"], "https://doi.org/10.1234/irrigation")
            self.assertIn("Drip irrigation used less water in this trial.", model.call_args.args[1])
            self.assertIn("researchers compared water use", result["response"])

    def test_saved_research_uses_prior_questions_and_answers_across_pages(self):
        wiki = {"pages": [{"title": "Drip irrigation", "key": "Drip_irrigation",
                           "excerpt": "Drip irrigation directs water to the roots of plants."}]}
        answer = json.dumps({"status": "answered", "answer": "Drip lines water the roots.",
                             "explanation": "This reduces watering outside the root zone.", "sources": ["reference-1"]})
        with (patch.dict(project.app.config, SITE_GUIDE_WEB_RESEARCH=True, LM_STUDIO_MODEL="local-test"),
              patch("farm_ai.research_sources.fetch_json", return_value=wiki) as fetch,
              patch("farm_ai.decision_models.local_complete", return_value=answer) as model):
            first = self.chat("How does drip irrigation work?").json
            for followup in ("Does it work in Karnataka?", "And for sandy soils?", "And during summer?"):
                self.assertIn("Drip lines", self.chat(followup).json["response"])
            turns = self.client.get("/api/site-guide/session").json["turns"]
            self.assertEqual(len(turns), 4)
            self.assertEqual(turns[0]["id"], first["turn_id"])
            self.assertEqual(turns[0]["links"][0]["label"], "Drip irrigation")
            result = self.chat("Does it work on slopes?", page_path="/farmers2.html").json
            self.assertIn("Drip lines", result["response"])
            self.assertEqual(fetch.call_args.args[1]["q"], "drip irrigation on slopes")
            self.assertIn("This reduces watering outside the root zone.", model.call_args.args[1])

    def test_memory_follows_the_account_and_new_chat_clears_it(self):
        self.chat("Remember that my guest crop is rice.")
        self.sign_in()
        self.assertEqual(self.client.get("/api/site-guide/session").json["turns"], [])
        self.chat("Remember that my soil is clay loam.")

        other = project.app.test_client()
        self.assertEqual(other.get("/api/site-guide/session").json["turns"], [])
        with other.session_transaction() as cookie:
            cookie["username"] = "grower"
        saved = other.get("/api/site-guide/session").json
        self.assertEqual(saved["turns"][0]["message"], "Remember that my soil is clay loam.")
        recall = other.post("/api/site-guide/chat", json={"message": "What did I ask last?"},
                            headers={"X-Site-Guide-CSRF": saved["csrf"]}).json
        self.assertIn("my soil is clay loam", recall["response"])

        self.assertEqual(other.delete("/api/site-guide/history").status_code, 403)
        cleared = other.delete("/api/site-guide/history", headers={"X-Site-Guide-CSRF": saved["csrf"]})
        self.assertEqual(cleared.json["turns"], [])
        self.assertEqual(self.client.get("/api/site-guide/session").json["turns"], [])
        self.assertIn("start of the conversation", self.chat("What did I ask last?").json["response"])

    def test_crop_care_can_use_a_previously_mentioned_crop(self):
        self.chat("Remember that I grow tomatoes.")
        answer = self.chat("What should I spray?").json
        self.assertIn("depends on the cause", answer["response"])
        self.assertTrue(answer["results"][0]["links"][0]["href"].startswith("https://niphm.gov.in/"))

    def test_misspelled_tomato_spray_question_gets_crop_care_guidance(self):
        response = self.chat("tell me best pestcide to spry in tomato plants")
        self.assertEqual(response.status_code, 200)
        data = response.json
        self.assertFalse(data["navigate"])
        self.assertIsNone(data["destination"])
        self.assertIn("depends on the cause", data["response"])
        self.assertIn("What damage do you see", data["response"])
        self.assertNotIn("cyantraniliprole", data["response"])
        self.assertTrue(data["results"][0]["links"][0]["href"].startswith("https://niphm.gov.in/"))
        self.assertIn("What damage do you see", self.chat("What should I spray on my tomatoes?").json["response"])

    def test_crop_care_keeps_context_and_limits_spray_labels_to_known_uses(self):
        history = [{"role": "user", "content": "What pesticide should I spray on my tomatoes?"}]
        symptoms = self.chat("Holes in the fruit", history=history).json
        self.assertIn("fruit borers are one possibility", symptoms["response"])
        self.assertNotIn("cyantraniliprole", symptoms["response"])

        named = self.chat("I see whiteflies in Karnataka", history=history).json
        self.assertIn("yellow sticky traps", named["response"])
        self.assertIn("If you've confirmed the pest", named["response"])
        self.assertIn("cyantraniliprole", named["response"])
        self.assertIn("waiting period before harvest", named["response"])
        self.assertTrue(any(link["href"].startswith("https://ppqs.gov.in/") for link in named["results"][0]["links"]))

        catalog = self.chat("Find tomato pesticide", history=history).json
        self.assertEqual(catalog["results"][0]["cart"]["action"], "catalog")
        self.assertTrue(self.chat("Open pesticides", history=history).json["navigate"])

    def test_crop_care_model_can_select_only_a_grounded_pest(self):
        with (patch.dict(project.app.config, LM_STUDIO_MODEL="local-test"),
              patch("farm_ai.decision_models.local_complete", return_value='{"pest":"leafminer"}') as model):
            result = self.chat("My tomato leaves have meandering pale trails inside them").json
            self.assertIn("leafminers", result["response"])
            self.assertIn("winding tunnels", model.call_args.args[1])
            self.assertNotIn("cyantraniliprole", result["response"])
            model.return_value = '{"pest":"invented pesticide"}'
            result = self.chat("My tomato is dying. What should I spray?").json
        self.assertIn("depends on the cause", result["response"])
        self.assertNotIn("invented pesticide", result["response"])

    def test_named_cart_request_and_multiple_builtin_tasks(self):
        catalog = lambda: iter([
            {"id": "t1", "name": "Tomato Seeds", "price": 45, "unit": "packet", "stock": 5},
            {"id": "t2", "name": "Tomato Seeds", "price": 40, "unit": "packet", "stock": 0},
        ])
        with patch.dict(project.app.extensions, farm_catalog=catalog):
            result = self.chat("Add two packets of tomato seeds to my cart; show my cart").json
        offers = [item["cart"] for item in result["results"]]
        self.assertEqual(len(offers), 2)
        self.assertEqual(offers[0]["action"], "cart_add")
        self.assertEqual(offers[0]["quantity"], 2)
        self.assertEqual([item["id"] for item in offers[0]["products"]], ["t1"])
        self.assertEqual(offers[1]["action"], "cart")

    def test_agent_booking_requires_a_review_and_is_retry_safe(self):
        self.sign_in()
        fields = dict(farm_location="Near the research farm", farm_size="2.5", contact_number="9876543210",
                      preferred_date=(market_today() + timedelta(days=3)).isoformat(), test_type="basic")
        self.assertEqual(self.task("soil", json=fields).status_code, 409)
        draft = self.chat("Book a soil test").json["results"][0]["form"]
        with project.app.app_context():
            self.assertEqual(get_db().execute("SELECT COUNT(*) FROM soil_test_bookings").fetchone()[0], 0)
        with patch.dict(project.app.extensions, notify_soil_booking=lambda *_: None):
            booking = self.task("soil", json={**fields, "token": draft["token"]})
            duplicate = self.task("soil", json={**fields, "token": draft["token"]})
        self.assertEqual(booking.status_code, 200)
        self.assertEqual(booking.json, duplicate.json)
        self.assertIn("Status: pending", booking.json["response"])
        with project.app.app_context():
            rows = get_db().execute("SELECT username, farm_size FROM soil_test_bookings").fetchall()
            self.assertEqual([tuple(row) for row in rows], [("grower", 2.5)])
        self.sign_in("other-grower")
        self.assertEqual(self.task("soil", json={**fields, "token": draft["token"]}).status_code, 409)

    def test_order_lookup_and_report_are_account_scoped(self):
        self.assertEqual(self.task("reports", json={}).status_code, 401)
        self.sign_in()
        self.sign_in("other-grower")
        with project.app.app_context():
            db = get_db()
            with db:
                db.execute("INSERT INTO orders (order_number, username, status, total_amount) VALUES (?, ?, ?, ?)",
                           ("TEST-123", "grower", "completed", 120))
        foreign = self.chat("Track order TEST-123").json["results"][0]
        self.assertEqual(foreign["rows"], [])
        self.client.post("/api/login", json={"username": "grower", "password": "test-only"})
        self.csrf = self.client.get("/api/site-guide/session").json["csrf"]
        own = self.chat("Track order TEST-123").json["results"][0]
        self.assertEqual(own["rows"][0]["title"], "Order TEST-123")
        self.assertIn("Completed", own["rows"][0]["detail"])
        self.assertTrue(own["rows"][0]["href"].startswith("/api/download-invoice/"))
        report = self.task("reports", json={"format": "csv", "period": "week"})
        self.assertEqual(report.status_code, 200)
        self.assertIn("attachment", report.headers["Content-Disposition"])

    def test_scheme_task_runs_document_retrieval_and_rejects_customer(self):
        self.sign_in("customer", "customer")
        self.assertEqual(self.task("schemes", data={"goal": "insurance"}).status_code, 403)
        self.sign_in()
        response = self.task("schemes", data={"goal": "insurance", "documents": (
            BytesIO(b"A farmer owns a small land holding and cultivates paddy with rainwater irrigation."),
            "farm.txt",
        )})
        self.assertEqual(response.status_code, 200)
        self.assertIn("Document 1", [row["title"] for row in response.json["rows"]])
        self.assertNotIn("cultivates paddy", response.get_data(as_text=True))

    def test_structured_model_tasks_execute_with_validated_service_inputs(self):
        self.sign_in()
        result = json.dumps({"action": "run", "page": "none", "reply": "I’ll check the market.", "tasks": [
            {"id": "prices", "review": True, "fields": [{"name": name, "value": value} for name, value in {
                "commodity": "Onion", "market": "Lasalgaon", "district": "Nashik", "state": "Maharashtra",
                "horizon": "14", "owner_id": "another user",
            }.items()]},
        ]})
        with (patch.dict(project.app.config, LM_STUDIO_MODEL="local-test"),
              patch("farm_ai.decision_models.local_complete", return_value=result),
              patch("farm_ai.site_tasks.forecast_data", return_value={"sources": [], "forecast": None, "ready": False}) as tool):
            answer = self.chat("What will onions sell for in Lasalgaon, Nashik, Maharashtra in two weeks?").json
        self.assertIn("too few recent observations", answer["results"][0]["response"])
        self.assertEqual(tool.call_args.args[0]["horizon"], 14)
        self.assertNotIn("owner_id", tool.call_args.args[0])
