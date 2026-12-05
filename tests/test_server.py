import http.client
import json
import threading
import time
import unittest
from dataclasses import replace

from pet_server.actions import FlightCheck
from pet_server.config import Config
from pet_server.drone import Drone
from pet_server.server import Service, make_server
from pineacam_app.configure_harness import merge_config


class ServerTests(unittest.TestCase):
    def setUp(self):
        config = replace(Config(), arm_hold=0.02, arm_release=0.02, climb_time=0.02,
                         shutdown_wait=0, spin_time=0.3)
        self.drone = Drone(dry_run=True, config=config)
        self.flight = FlightCheck(self.drone)
        self.service = Service(self.flight, "test-token")
        self.server = make_server(("127.0.0.1", 0), self.service)
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01})
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.thread.join()
        self.server.server_close()
        self.service.close()

    def call(self, path="/action", body=None, token="test-token", method="POST"):
        conn = http.client.HTTPConnection(*self.server.server_address, timeout=2)
        try:
            conn.request(method, path, json.dumps(body) if body is not None else "{}",
                         {"Authorization": "Bearer " + token, "Content-Type": "application/json"})
            reply = conn.getresponse()
            return reply.status, json.loads(reply.read())
        finally:
            conn.close()

    def test_authentication_precedes_actions(self):
        status, _ = self.call(body={"name": "takeoff"}, token="wrong")
        self.assertEqual(status, 401)
        self.assertFalse(self.flight.flying)

    def test_emotion_observation_never_takes_off(self):
        status, data = self.call(body={"name": "none", "emotion": "happy", "evidence": "用户说很开心"})
        self.assertEqual(status, 200)
        self.assertEqual(data["status"], "observed")
        self.assertFalse(self.flight.flying)
        self.assertIsNone(self.flight.busy)

    def test_ground_motion_and_arbitrary_controls_rejected(self):
        status, _ = self.call(body={"name": "spin"})
        self.assertEqual(status, 409)
        for body in ({"name": "flip"}, {"name": "takeoff", "yaw": 1},
                     {"name": []}, {"name": "none", "emotion": "certainly_happy"}, []):
            with self.subTest(body=body):
                self.assertEqual(self.call(body=body)[0], 400)
        self.assertFalse(self.flight.flying)

    def test_http_takeoff_motion_busy_and_emergency(self):
        status, result = self.call(body={"name": "takeoff"})
        self.assertEqual(status, 200)
        self.assertEqual(result["status"], "accepted_not_verified_complete")
        self.flight._worker.join(1)
        self.assertTrue(self.flight.flying)
        self.assertEqual(self.call(body={"name": "spin"})[0], 200)
        self.assertEqual(self.call(body={"name": "nod"})[0], 409)
        self.assertEqual(self.call(body={"name": "estop"})[0], 200)
        self.flight._worker.join(1)
        self.assertIsNotNone(self.drone.error)
        self.assertEqual(self.drone._axes, (0.0,) * 4)
        self.assertEqual(self.call(body={"name": "takeoff"})[0], 409)

    def test_state_is_explicitly_inferred(self):
        for method in ("GET", "POST"):
            status, state = self.call("/state", method=method)
            self.assertEqual(status, 200)
            self.assertTrue(state["dry_run"])
            self.assertEqual(state["state_source"], "commanded_not_telemetry")

    def test_requests_during_shutdown_rejected(self):
        self.service.stopping = True
        self.assertEqual(self.call(body={"name": "takeoff"})[0], 409)


class HarnessTests(unittest.TestCase):
    def test_merge_preserves_credentials_and_other_tools_and_is_repeatable(self):
        original = {"foreground": {"apiKey": "unchanged", "voice": "builtin:zh-female-calm"},
                    "tools": {"custom": {"http": [{"name": "other", "url": "http://example.test"}],
                                         "mcp": [{"name": "existing"}]}}, "audio": {"outputVolume": 30}}
        merged = merge_config(original, "http://192.168.1.10:8765", "test-token")
        self.assertEqual(merged["foreground"]["apiKey"], "unchanged")
        self.assertEqual(merged["foreground"]["mode"], "omni")
        self.assertEqual(merged["audio"], original["audio"])
        self.assertEqual(len(original["tools"]["custom"]["http"]), 1)
        self.assertEqual(merged, merge_config(merged, "http://192.168.1.10:8765", "test-token"))
        tools = merged["tools"]["custom"]["http"]
        self.assertEqual(len(tools), 3)
        self.assertEqual(tools[1]["headers"]["Authorization"], "Bearer test-token")
        self.assertFalse(tools[1]["background"])
        self.assertIn("不能因为识别到开心", merged["foreground"]["taskPrompt"])

    def test_bad_origin_and_incomplete_config_rejected(self):
        for url in ("ftp://example.test", "http://user:pass@example.test", "http://example.test/path"):
            with self.assertRaises(ValueError):
                merge_config({"foreground": {}}, url, "test")
        with self.assertRaises(ValueError):
            merge_config({}, "http://example.test", "test")


if __name__ == "__main__":
    unittest.main()
