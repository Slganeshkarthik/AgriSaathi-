import csv
from contextlib import closing
from io import BytesIO, StringIO
import json
from pathlib import Path
import sqlite3
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

from openpyxl import load_workbook

import app as project
from iot.protocol import sign


class MonitoringTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(__file__).resolve().parent / f"iot-test-{uuid4().hex}.db"
        self.addCleanup(self.path.unlink, missing_ok=True)
        self.clock = int(time.time())
        clock = SimpleNamespace(time=lambda: self.clock)
        for mock in (
            patch.object(project, "DB_PATH", str(self.path)),
            patch.dict(project.app.config, TESTING=True, IOT_DEVICE_MASTER_KEY="ab" * 32,
                       SESSION_COOKIE_SECURE=False),
            patch("iot.time", clock),
            patch("iot.protocol.time", clock),
        ):
            mock.start()
            self.addCleanup(mock.stop)
        project.init_db()
        self.client = project.app.test_client()
        self.device_client = project.app.test_client()
        self.signup(self.client, "grower")
        self.csrf = self.client.get("/api/iot/overview").json["csrf"]

    def signup(self, client, username):
        response = client.post("/api/signup", json={"username": username, "password": "test-password"})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))

    def put(self, path, body=None, method="POST", expected=201, csrf=None, client=None):
        response = (client or self.client).open(
            f"/api/iot{path}", method=method, json=body,
            headers={"X-IoT-CSRF": self.csrf if csrf is None else csrf},
        )
        self.assertEqual(response.status_code, expected)
        return response

    def device(self, name="Greenhouse ESP32", zone="Greenhouse A", interval=10):
        return self.put("/devices", dict(name=name, zone=zone, interval_seconds=interval)).json["id"]

    def provision(self, device_id, rotate=False):
        args = ["iot", "provision", device_id]
        if rotate:
            args.append("--rotate")
        result = project.app.test_cli_runner().invoke(args=args)
        self.assertEqual(result.exit_code, 0, result.output)
        return bytes.fromhex(result.output.strip().split()[-1])

    def sensor(self, device_id, name="Canopy temperature", profile="dht22_temperature", gpio=18):
        return self.put(f"/devices/{device_id}/sensors", dict(name=name, profile=profile, gpio=gpio)).json["id"]

    def ingest(self, device_id, key, readings, *, timestamp=None, nonce=None, tamper=False,
               https=True, expected=201):
        stamp = str(self.clock if timestamp is None else timestamp)
        body = json.dumps({"readings": [{"sensor_id": sensor, "value": value} for sensor, value in readings]})
        nonce = nonce or uuid4().hex
        headers = {
            "X-Device-Id": device_id, "X-Timestamp": stamp, "X-Nonce": nonce,
            "X-Signature": sign(key, device_id, stamp, nonce, body.encode()),
            "X-Forwarded-Proto": "https",
        }
        response = self.device_client.post(
            "/api/iot/ingest", data=body + (" " if tamper else ""), content_type="application/json",
            headers=headers, base_url=f"{'https' if https else 'http'}://localhost",
        )
        if response.status_code != expected:
            self.fail(f"Expected HTTP {expected}, got {response.status_code}: {response.get_data()[:500]}")
        return response

    def latest(self, sensor_id):
        return next(row for row in self.client.get("/api/iot/overview").json["sensors"] if row["id"] == sensor_id)

    def test_migrate_again_keeps_existing_data(self):
        runner = project.app.test_cli_runner()
        for _ in range(2):
            self.assertEqual(runner.invoke(args=["iot", "migrate"]).exit_code, 0)
        self.assertEqual(self.client.get("/api/me").json["user"]["username"], "grower")
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM iot_migrations").fetchone()[0], 1)

    def test_dashboard_authorization(self):
        anonymous = project.app.test_client()
        self.assertEqual(anonymous.get("/api/iot/overview").status_code, 401)
        device_id = self.device()
        sid = self.sensor(device_id)
        other = project.app.test_client()
        self.signup(other, "other-grower")
        other_overview = other.get("/api/iot/overview", headers={"Origin": "https://outside.example"})
        self.assertNotIn("Access-Control-Allow-Origin", other_overview.headers)
        self.assertEqual(other_overview.json["devices"], [])
        self.assertEqual(other.get(f"/api/iot/sensors/{sid}/history").status_code, 404)
        self.assertEqual(other.get(f"/api/iot/security?device_id={device_id}").status_code, 404)
        self.put(f"/reports/xlsx?sensor_id={sid}", csrf=other_overview.json["csrf"], client=other, expected=404)
        self.put(f"/devices/{device_id}", {"active": False}, method="PATCH", csrf="bad", expected=403)
        self.put(f"/devices/{device_id}", {"active": False}, method="PATCH", csrf=other_overview.json["csrf"],
                 client=other, expected=404)
        self.provision(device_id)
        payload = self.client.get("/api/iot/overview").json
        self.assertNotIn("credential_seed", payload["devices"][0])
        self.assertEqual(other.get("/api/iot/reports").json["reports"], [])

    def test_pin_constraints_and_channel_activation(self):
        first, second = self.device("First"), self.device("Second")
        temperature = self.sensor(first, gpio=32)
        self.sensor(first, "Humidity", "dht22_humidity", 32)
        self.sensor(second, gpio=32)
        path = f"/devices/{first}/sensors"
        self.put(path, dict(name="Duplicate", profile="dht22_temperature", gpio=32), expected=409)
        self.put(path, dict(name="Soil", profile="analog_soil_moisture", gpio=32), expected=409)
        self.put(path, dict(name="Bad pin", profile="analog_light", gpio=25), expected=400)
        self.put(path, dict(name="Bad pin", profile="dht22_temperature", gpio=34), expected=400)
        self.put(f"/sensors/{temperature}", {"active": False}, method="PATCH", expected=200)
        replacement = self.sensor(first, "Replacement", gpio=32)
        self.put(f"/sensors/{temperature}", {"active": True}, method="PATCH", expected=409)
        self.assertNotEqual(temperature, replacement)

    def test_ingest_integrity_replay_ranges_and_rotation(self):
        device_id, other = self.device(), self.device("Other", "Elsewhere")
        sid, foreign = self.sensor(device_id), self.sensor(other)
        key = self.provision(device_id)
        nonce = uuid4().hex
        self.ingest(device_id, key, [(sid, 26.5)], https=False, expected=403)
        self.ingest(device_id, key, [(sid, 26.5)], tamper=True, expected=401)
        self.ingest(device_id, key, [(sid, 26.5)], timestamp=self.clock - 301, expected=401)
        self.ingest(device_id, key, [(sid, 26.5)], nonce=nonce)
        self.ingest(device_id, key, [(sid, 26.5)], nonce=nonce, expected=409)
        self.clock += 10
        self.ingest(device_id, key, [(sid, 27), (foreign, 27)], expected=400)
        self.ingest(device_id, key, [(sid, 81)], expected=400)
        self.ingest(device_id, key, [(sid, float("nan"))], expected=400)
        self.ingest(device_id, key, [(sid, True)], expected=400)
        self.assertEqual(self.latest(sid)["value"], 26.5)
        rotated = self.provision(device_id, rotate=True)
        self.ingest(device_id, key, [(sid, 27)], expected=401)
        self.ingest(device_id, rotated, [(sid, 27)])
        self.assertEqual(self.latest(sid)["value"], 27)
        self.put(f"/devices/{device_id}", {"active": False}, method="PATCH", expected=200)
        self.clock += 10
        self.ingest(device_id, rotated, [(sid, 28)], expected=401)
        codes = {item["code"] for item in self.client.get("/api/iot/security").json["events"]}
        self.assertEqual(codes, {"tls_required", "integrity", "stale_timestamp", "replay",
                                 "invalid_readings", "authentication"})

    def two_sensors(self):
        first, second = self.device("First"), self.device("Second")
        return (first, self.provision(first), self.sensor(first)), (second, self.provision(second), self.sensor(second))

    def pair(self, first, second, a, b):
        self.ingest(first[0], first[1], [(first[2], a)])
        self.ingest(second[0], second[1], [(second[2], b)])
        self.clock += 10

    def test_context_change_and_spike(self):
        first, second = self.two_sensors()
        for index in range(6):
            self.pair(first, second, 24 + 0.1 * index, 32 + 0.1 * index)
        self.assertEqual(self.latest(first[2])["status"], "Reliable")
        self.pair(first, second, 29, 37)
        self.assertEqual(self.latest(first[2])["code"], "context_change")
        self.assertEqual(self.latest(second[2])["code"], "context_change")
        self.pair(first, second, 51, 37.3)
        self.assertEqual(self.latest(first[2])["code"], "spike")
        self.assertEqual(self.latest(second[2])["status"], "Reliable")

    def test_progressive_drift_uses_change_in_peer_offset(self):
        first, second = self.two_sensors()
        for index in range(14):
            self.pair(first, second, 24 + 0.31 * index, 30)
        history = self.client.get(f"/api/iot/sensors/{first[2]}/history?period=hour").json
        self.assertIn("drift", [event["code"] for event in history["events"]])
        self.assertEqual(self.latest(second[2])["status"], "Reliable")

    def test_stuck_and_missing_get_distinct_fault_events(self):
        device_id = self.device()
        key, sid = self.provision(device_id), self.sensor(device_id)
        for temperature in [24, 25, 26, 27, 28, 28] + [27.5] * 12:
            self.ingest(device_id, key, [(sid, temperature)])
            self.clock += 10
        self.assertEqual(self.latest(sid)["code"], "stuck")
        self.clock += 40
        self.assertEqual(self.latest(sid)["status"], "Unavailable")
        result = project.app.test_cli_runner().invoke(args=["iot", "check-missing"])
        self.assertIn("Recorded 1", result.output)
        result = project.app.test_cli_runner().invoke(args=["iot", "check-missing"])
        self.assertIn("Recorded 0", result.output)
        self.ingest(device_id, key, [(sid, 28.5)])
        history = self.client.get(f"/api/iot/sensors/{sid}/history?period=week").json
        self.assertEqual(history["counts"]["Unavailable"], 1)
        self.assertIn("missing", {row["code"] for row in history["events"]})
        self.assertIn("stuck", {row["code"] for row in history["events"]})
        self.assertEqual(self.latest(sid)["value"], 28.5)

    def test_reports_are_valid_and_filter_data(self):
        device_id, unwanted = self.device("=3+4"), self.device("Hidden device")
        key, unwanted_key = self.provision(device_id), self.provision(unwanted)
        sid, unwanted_sid = self.sensor(device_id), self.sensor(unwanted)
        start = self.clock - 1
        self.ingest(device_id, key, [(sid, 21)])
        self.ingest(device_id, key, [(sid, 22)], tamper=True, expected=401)
        self.ingest(unwanted, unwanted_key, [(unwanted_sid, 66)])
        self.clock += 5
        self.ingest(device_id, key, [(sid, 22)])
        query = f"?period=custom&start={start}&end={self.clock}&device_id={device_id}&sensor_id={sid}&status=Reliable"
        response = self.put(f"/reports/csv{query}", expected=200)
        rows = list(csv.DictReader(StringIO(response.data.decode("utf-8-sig"))))
        self.assertIn("attachment;", response.headers["Content-Disposition"])
        self.assertEqual([row["Value"] for row in rows if row["Section"] == "Measurements"], ["21.0"])
        self.assertTrue(any(row["Code"] == "integrity" for row in rows))
        self.assertTrue(any(row["Device"] == "'=3+4" for row in rows))
        self.assertFalse(any(row["Device"] == "Hidden device" for row in rows))
        response = self.put(f"/reports/xlsx{query}", expected=200)
        workbook = load_workbook(BytesIO(response.data), read_only=True)
        self.assertEqual(workbook.sheetnames, ["Report filters", "Summary", "Measurements", "Fault events", "Security alerts"])
        _, cells = list(workbook["Measurements"].iter_rows())
        self.assertEqual((cells[1].value, cells[1].data_type, cells[4].value), ("=3+4", "s", 21))
        workbook.close()
        response = self.put(f"/reports/pdf{query}", expected=200)
        self.assertTrue(response.data.startswith(b"%PDF-"))
        self.assertEqual(len(self.client.get("/api/iot/reports").json["reports"]), 3)
        self.assertEqual(self.client.get(f"/api/iot/sensors/{sid}/history?period=custom&start=1&end=0").status_code, 400)

    def test_existing_marketplace_and_login(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/api/products").status_code, 200)
        self.assertEqual(self.client.get("/api/home-products").status_code, 200)
        details = {"name": "Farm Customer", "address": "Test Farm", "phone": "9876543210", "pincode": "560001"}
        self.assertEqual(self.client.post("/api/update-user-details", json=details).status_code, 200)
        response = self.client.post("/api/place-order", json={"cart": [
            {"id": "test-item", "name": "Tomato", "price": 20, "qty": 2},
        ]})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        self.assertTrue(response.json["success"])
        self.assertEqual(self.client.get("/api/profile").status_code, 200)
        self.assertEqual(self.client.get("/api/community/posts").status_code, 200)
        self.client.post("/api/logout")
        self.assertEqual(self.client.get("/api/iot/overview").status_code, 401)
        response = self.client.post("/api/login", json={"username": "grower", "password": "test-password"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get("/api/iot/overview").status_code, 200)

    def test_flask_frontend_links_to_dashboard_and_returns_after_login(self):
        visitor = project.app.test_client()
        for path in ("/", "/farmers2.html"):
            html = visitor.get(path).get_data(as_text=True)
            self.assertIn('<header class="topbar">', html)
            self.assertEqual(html.count('id="searchForm"'), 1)
            self.assertNotIn('class="navbar"', html)
            self.assertEqual(html.count('<agri-service-sidebar'), 1)
            header = html.split('<header class="topbar">', 1)[1].split('</header>', 1)[0]
            self.assertIn('<agri-service-sidebar data-role="guest">', header)
            self.assertIn('src="/service-sidebar/sidebar.js"', html)
            self.assertIn('href="/iot">IoT Monitoring</a>', html)
        response = visitor.get("/iot")
        self.assertEqual(response.location, "/login.html?next=iot")
        response = visitor.get("/iot?section=reports")
        self.assertEqual(response.location, "/login.html?next=iot&section=reports")
        page = visitor.get(response.location).get_data(as_text=True)
        self.assertIn('name="next" value="iot"', page)
        self.assertIn('name="section" value="reports"', page)
        response = visitor.post("/login", data={"username": "grower", "password": "test-password", "next": "iot",
                                                "section": "reports"})
        self.assertEqual(response.location, "/iot?section=reports")
        with patch.object(project, "REACT_BUILD", self.path.with_suffix(".missing-build")):
            response = visitor.get("/iot")
            self.assertEqual(response.status_code, 503)
            self.assertIn("npm run build", response.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
