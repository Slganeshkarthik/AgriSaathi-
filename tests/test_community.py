from contextlib import closing
from pathlib import Path
import sqlite3
import unittest
from unittest.mock import patch
from uuid import uuid4

import app as project
from agriconnect.features.community.repository import PAGE_SIZE, migrate_community
from farm_ai.service_records import add_community_post
from iot.db import get_db


class CommunityTests(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).with_name(f"community-test-{uuid4().hex}.db")
        self.addCleanup(path.unlink, missing_ok=True)
        self.enterContext(patch.object(project, "DB_PATH", str(path)))
        self.enterContext(patch.dict(project.app.config, TESTING=True, SESSION_COOKIE_SECURE=False))
        project.init_db()
        self.farmer = project.app.test_client()
        self.farmer.post("/signup", data={"username": "grower", "name": "Farm Owner",
                                         "password": "test-only", "login_type": "farmer"})
        self.guest = project.app.test_client()

    def create(self, title, content="Looking for help from other farmers.", **fields):
        response = self.farmer.post("/api/community/posts", data={"title": title, "content": content, **fields})
        self.assertEqual(response.status_code, 200, response.json)
        return response.json["post_id"]

    def feed(self, **filters):
        response = self.guest.get("/api/community/posts", query_string=filters)
        self.assertEqual(response.status_code, 200, response.json)
        return response.json

    def test_filter_by_crop_topic_search_and_replies(self):
        rice = self.create("Brown spots", "Brown spots in the lower field.", crop="rice", topic="pests")
        tomato = self.create("Brown spots", crop="tomato", topic="pests")
        watering = self.create("Scheduling the pump", crop="rice", topic="water")
        reported = self.farmer.post(f"/api/community/posts/{rice}/replies", json={"content": "Check the leaves."})
        self.assertEqual(reported.status_code, 200)
        self.assertEqual([post["id"] for post in self.feed(crop="rice", replies="unanswered")["posts"]], [watering])
        self.assertEqual([post["id"] for post in self.feed(topic="pests", sort="discussed")["posts"]], [rice, tomato])
        filtered = self.feed(crop="rice", topic="pests", q="lower field", replies="answered")["posts"]
        self.assertEqual([post["id"] for post in filtered], [rice])
        self.assertEqual(filtered[0]["crop_label"], "Rice (paddy)")
        self.assertEqual(filtered[0]["replies"][0]["content"], "Check the leaves.")
        self.assertEqual(self.feed(post=str(tomato))["posts"][0]["id"], tomato)
        self.assertEqual(self.guest.get("/api/community/posts?crop=unknown").status_code, 400)

    def test_legacy_writes_infer_crop_and_explicit_general_is_preserved(self):
        rice = self.create("Paddy transplanting")
        general = self.create("Paddy transport tips", crop="general")
        other = self.create("Marigold planting", crop="other", topic="planting")
        self.assertEqual([item["id"] for item in self.feed(crop="rice")["posts"]], [rice])
        self.assertEqual([item["id"] for item in self.feed(crop="general")["posts"]], [general])
        self.assertEqual([item["id"] for item in self.feed(crop="other")["posts"]], [other])
        self.assertEqual(self.farmer.post("/api/community/posts", data={
            "title": "A post", "content": "Content", "crop": "invented",
        }).status_code, 400)

    def test_search_ranks_titles_and_matches_keywords_across_fields(self):
        title = self.create("Rice brown spots", crop="rice", topic="pests")
        tagged = self.create("Brown spots on leaves", "Symptoms appeared after transplanting.", crop="rice", topic="pests")
        other = self.create("Brown spots", crop="tomato", topic="pests")
        self.assertEqual([item["id"] for item in self.feed(q="RICE brown-spots")["posts"]], [title, tagged])
        self.assertEqual([item["id"] for item in self.feed(q="paddy spots brown", sort="newest")["posts"]], [tagged, title])
        self.assertEqual([item["id"] for item in self.feed(q="paddy transplanting", crop="rice")["posts"]], [tagged])
        self.assertEqual([item["id"] for item in self.feed(q="diseases", crop="tomato")["posts"]], [other])
        self.assertEqual(self.feed(q="!!!")["posts"], [])

    def test_search_supports_prefixes_crop_typos_and_unicode(self):
        plant = self.create("Curling leaves", crop="tomato", topic="pests")
        rice = self.create("धान में कीट", crop="rice", topic="pests")
        prefix = self.feed(q="tom curl")
        self.assertEqual([item["id"] for item in prefix["posts"]], [plant])
        self.assertEqual(prefix["search_correction"], "")
        typo = self.feed(q="tomto leaf", topic="pests")
        self.assertEqual([item["id"] for item in typo["posts"]], [plant])
        self.assertEqual(typo["search_correction"], "tomato leaf")
        self.assertEqual(self.feed(q="tomto leaf", crop="rice")["posts"], [])
        self.assertEqual([item["id"] for item in self.feed(q="कीट")["posts"]], [rice])

    def test_search_index_tracks_edits_author_renames_and_deletion(self):
        post = self.create("Irrigation for maize", crop="maize", topic="water")
        self.assertEqual([item["id"] for item in self.feed(q="farm owner corn")["posts"]], [post])
        with project.app.app_context():
            db = get_db()
            with db:
                db.execute("UPDATE user_details SET name = ? WHERE username = ?", ("José Grower", "grower"))
        self.assertEqual(self.feed(q="farm owner")["posts"], [])
        self.assertEqual([item["id"] for item in self.feed(q="jose maize")["posts"]], [post])
        endpoint = f"/api/community/posts/{post}"
        update = {"title": "Onion storage", "content": "How to keep the bulbs dry", "crop": "onion", "topic": "harvest"}
        self.assertEqual(self.farmer.patch(endpoint, json=update).status_code, 200)
        self.assertEqual(self.feed(q="maize")["posts"], [])
        self.assertEqual([item["id"] for item in self.feed(q="onions storage")["posts"]], [post])
        self.assertEqual(self.farmer.delete(endpoint).status_code, 200)
        self.assertEqual(self.feed(q="onions storage")["posts"], [])

    def test_owner_can_edit_crop_and_guests_return_to_the_discussion(self):
        post = self.create("Tomatoes", crop="tomato")
        endpoint = f"/api/community/posts/{post}"
        update = {"title": "Preparing wheat seed", "content": "Advice welcome.", "crop": "wheat", "topic": "planting"}
        self.assertEqual(self.guest.patch(endpoint, json=update).status_code, 401)
        other = project.app.test_client()
        other.post("/api/signup", json={"username": "other", "password": "test-only"})
        self.assertEqual(other.patch(endpoint, json=update).status_code, 403)
        self.assertEqual(other.delete(endpoint).status_code, 403)
        self.assertEqual(self.farmer.patch(endpoint, json=update).status_code, 200)
        self.assertEqual(self.feed(crop="tomato")["posts"], [])
        self.assertEqual(self.feed(crop="wheat")["posts"][0]["title"], update["title"])
        login = self.guest.post("/login", data={"username": "grower", "password": "test-only",
                                               "next": "community", "post": str(post)})
        self.assertEqual(login.location, f"/community.html?post={post}")

    def test_community_page_and_pagination(self):
        html = self.farmer.get("/community.html").get_data(as_text=True)
        for fragment in ('id="community-filters"', 'id="community-create"', 'value="rice"', '/static/community.js'):
            self.assertIn(fragment, html)
        with project.app.app_context():
            db = get_db()
            with db:
                for index in range(PAGE_SIZE + 1):
                    add_community_post(db, "grower", f"Groundnut {index}", "A test entry")
        first = self.feed(crop="groundnut", page="1")
        second = self.feed(crop="groundnut", page="2")
        self.assertEqual(len(first["posts"]), PAGE_SIZE)
        self.assertTrue(first["has_more"])
        self.assertEqual(len(second["posts"]), 1)
        self.assertLess(second["posts"][0]["id"], first["posts"][-1]["id"])
        self.assertFalse(second["has_more"])
        self.assertEqual(len(self.feed(crop="groundnut")["posts"]), PAGE_SIZE + 1)
        self.assertEqual([post["id"] for post in self.feed(q="peanuts", page="2")["posts"]],
                         [post["id"] for post in second["posts"]])

    def test_migration_keeps_existing_discussions_and_honors_later_tags(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript("""
                CREATE TABLE community_posts (id INTEGER PRIMARY KEY, title TEXT, content TEXT, username TEXT);
                CREATE TABLE community_replies (id INTEGER PRIMARY KEY, post_id INTEGER, content TEXT);
                CREATE TABLE user_details (username TEXT UNIQUE, name TEXT);
                INSERT INTO community_posts VALUES (1, 'Poor yield in paddy', 'Advice for next season?', 'farmer');
                INSERT INTO community_posts VALUES (2, 'What to sow?', 'Considering maize and tomatoes', 'farmer');
                INSERT INTO community_replies VALUES (1, 1, 'Try a soil test.');
            """)
            with db:
                migrate_community(db)
            self.assertEqual(db.execute("SELECT id, crop, topic FROM community_posts ORDER BY id").fetchall(),
                             [(1, "rice", "general"), (2, "general", "general")])
            with db:
                db.execute("UPDATE community_posts SET crop = 'other' WHERE id = 1")
            with db:
                migrate_community(db)
            self.assertEqual(db.execute("SELECT crop FROM community_posts WHERE id = 1").fetchone()[0], "other")
            self.assertEqual(db.execute("SELECT post_id, content FROM community_replies").fetchone(), (1, "Try a soil test."))
