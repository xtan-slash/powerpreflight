import json
import shutil
import tempfile
import threading
import tomllib
import unittest
import zipfile
from http.client import HTTPConnection
from pathlib import Path

from powerpreflight.api import handle, handle_json, to_toml
from powerpreflight.server import make_server

DESIGN = {
    "robot": {"name": 'Arm "one"'},
    "battery": {"cell": "generic-18650", "series": 3, "parallel": 2, "cell_capacity_mah": 2400},
    "rails": [{"part": "xl4015", "name": "servo 5V", "output_voltage": 5}],
    "loads": [{"part": "sg90", "rail": "servo 5V", "quantity": 2, "duty": 0.5}],
}


class Api(unittest.TestCase):
    def test_check_returns_report_filled_design_and_markdown(self):
        answer = handle("check", DESIGN)
        self.assertTrue(answer["ok"], answer)
        self.assertEqual(answer["robot"]["battery"]["capacity_mah"], 4800)
        self.assertEqual(answer["robot"]["loads"][0]["peak_a"], 0.75)
        self.assertEqual(answer["report"]["errors"], 0)
        self.assertIn("# Power check", answer["markdown"])
        json.dumps(answer)

    def test_saved_file_opens_as_the_same_design(self):
        text = handle("save", DESIGN)["text"]
        self.assertEqual(tomllib.loads(text), DESIGN)
        self.assertEqual(handle("open", {"text": "\ufeff" + text})["design"], DESIGN)

    def test_problems_come_back_as_messages(self):
        for action, payload, words in [
            ("check", {}, "battery"),
            ("check", {"battery": 5, "loads": [1]}, ""),
            ("check", None, ""),
            ("open", {"text": "not = = toml"}, "TOML"),
            ("open", {}, ""),
            ("open", {"text": "[robot]"}, "battery"),
            ("nothing", {}, "unknown"),
        ]:
            with self.subTest(action=action, payload=payload):
                answer = handle(action, payload)
                self.assertFalse(answer["ok"])
                self.assertIn(words, answer["error"])

    def test_text_in_and_out(self):
        self.assertTrue(json.loads(handle_json("library", "{}"))["parts"]["load"])

    def test_odd_keys_stay_valid_toml(self):
        design = {"battery": {"a b]": 1}}
        self.assertEqual(tomllib.loads(to_toml(design)), design)


class Server(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = make_server(0)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def ask(self, method, path, body=None, headers=None):
        connection = HTTPConnection("127.0.0.1", self.port, timeout=10)
        connection.request(method, path, body, headers or {})
        reply = connection.getresponse()
        data = reply.read()
        connection.close()
        return reply.status, data

    def test_serves_the_screen(self):
        for path in ("/", "/app.js", "/engine.js", "/chat.js", "/feedback.js", "/drone.html", "/drone-parts.html", "/drone.js", "/style.css", "/config.js"):
            with self.subTest(path=path):
                status, data = self.ask("GET", path)
                self.assertEqual(status, 200)
                self.assertTrue(data)

    def test_serves_nothing_else(self):
        for path in ("/api.py", "/../api.py", "/web/app.js", "/%2e%2e/parts.toml"):
            with self.subTest(path=path):
                self.assertEqual(self.ask("GET", path)[0], 404)

    def test_a_second_app_takes_another_port(self):
        second = make_server(self.port)
        self.addCleanup(second.server_close)
        self.assertNotEqual(second.server_address[1], self.port)

    def test_checks_a_design(self):
        status, data = self.ask(
            "POST", "/api/check", json.dumps(DESIGN), {"Content-Type": "application/json"}
        )
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(data)["ok"])

    def test_refuses_other_sites(self):
        body = json.dumps(DESIGN)
        plain = {"Content-Type": "text/plain"}
        foreign = {"Content-Type": "application/json", "Host": "evil.example"}
        self.assertEqual(self.ask("POST", "/api/check", body, plain)[0], 403)
        self.assertEqual(self.ask("POST", "/api/check", body, foreign)[0], 403)
        self.assertEqual(self.ask("GET", "/", headers={"Host": "evil.example"})[0], 403)

    def test_refuses_bad_requests(self):
        kind = {"Content-Type": "application/json"}
        self.assertEqual(self.ask("POST", "/api/check", "{", kind)[0], 400)
        self.assertEqual(self.ask("POST", "/other", "{}", kind)[0], 400)
        self.assertEqual(self.ask("POST", "/api/check", "[" * 100_000, kind)[0], 400)


class Website(unittest.TestCase):
    def test_build_holds_the_screen_and_the_checker(self):
        import runpy

        tool = runpy.run_path(str(Path(__file__).parents[1] / "tools" / "build_site.py"))
        out = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, out)
        tool["build"](out, "https://example.test/pyodide/")
        for name in ("index.html", "app.js", "engine.js", "chat.js", "feedback.js", "drone.html", "drone-parts.html", "drone.js", "style.css"):
            self.assertTrue((out / name).is_file(), name)
        self.assertIn("web", (out / "config.js").read_text("utf-8"))
        with zipfile.ZipFile(out / "powerpreflight.zip") as archive:
            self.assertIn("powerpreflight/api.py", archive.namelist())
            self.assertIn("powerpreflight/parts.toml", archive.namelist())


if __name__ == "__main__":
    unittest.main()
