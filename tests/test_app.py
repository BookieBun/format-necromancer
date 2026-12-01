"""The local web app, driven over HTTP."""

import base64
import http.client
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path

from necro.app import make_server

RLQ = Path(__file__).resolve().parent / "fixtures" / "rlq"


class AppCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.server, self.app = make_server(0, Path(self.tmp.name) / "sessions")
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, method, path, body=None, token=True, host=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.app.port, timeout=60)
        headers = {"Host": host or f"127.0.0.1:{self.app.port}"}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        if token:
            headers["X-Necro-Token"] = self.app.token
        connection.request(method, path, data, headers)
        response = connection.getresponse()
        raw = response.read()
        connection.close()
        try:
            return response.status, json.loads(raw)
        except ValueError:
            return response.status, raw.decode("utf-8", "replace")

    def files(self, count, start=1):
        paths = sorted((RLQ / "train").iterdir())[start - 1:start - 1 + count]
        return [{"name": p.name, "data": base64.b64encode(p.read_bytes()).decode()} for p in paths]


class Protection(AppCase):
    def test_other_host_names_are_refused(self):
        status, _ = self.request("GET", "/api/state", host="attacker.example")
        self.assertEqual(status, 403)

    def test_changes_need_the_page_token(self):
        status, body = self.request("POST", "/api/sessions", {"example": "rlq"}, token=False)
        self.assertEqual(status, 403)
        self.assertFalse((Path(self.tmp.name) / "sessions").exists())

    def test_pages_carry_the_token_and_a_content_policy(self):
        connection = http.client.HTTPConnection("127.0.0.1", self.app.port)
        connection.request("GET", "/verify", headers={"Host": f"localhost:{self.app.port}"})
        response = connection.getresponse()
        page = response.read().decode()
        self.assertIn(self.app.token, page)
        self.assertIn("script-src 'self'", response.getheader("Content-Security-Policy"))
        self.assertIn('aria-current="page"', page)

    def test_only_listed_static_files_are_served(self):
        for path in ("/static/../necro/app.py", "/static/verify.html", "/static/%2e%2e/LICENSE"):
            self.assertEqual(self.request("GET", path)[0], 404, path)


class Samples(AppCase):
    def test_no_session_yet(self):
        status, state = self.request("GET", "/api/state")
        self.assertEqual(status, 200)
        self.assertIsNone(state["session"])
        self.assertEqual([e["id"] for e in state["examples"]], ["rlq", "pinfold", "gloomspire"])

    def test_upload_is_split_by_seed(self):
        status, state = self.request("POST", "/api/sessions", {"files": self.files(8), "hold": 3, "seed": 4})
        self.assertEqual(status, 200, state)
        self.assertEqual((len(state["train"]), len(state["heldout"])), (5, 3))
        self.assertEqual(state["session"]["origin"], {"upload": 8})
        self.assertEqual(state["train"][0]["head"][:11], "52 4c 51 07")
        self.assertNotIn("head", state["heldout"][0])

    def test_bad_uploads_are_refused(self):
        cases = [
            {"files": self.files(4), "hold": 2, "seed": 0},
            {"files": self.files(5) + self.files(1), "hold": 3, "seed": 0},
            {"files": self.files(4) + [{"name": "empty.bin", "data": ""}], "hold": 3, "seed": 0},
            {"files": self.files(5), "hold": "3", "seed": 0},
        ]
        for body in cases:
            status, reply = self.request("POST", "/api/sessions", body)
            self.assertEqual(status, 400, reply)
        self.assertEqual(self.request("GET", "/api/state")[1]["session"], None)

    def test_file_names_are_made_safe(self):
        files = self.files(5)
        files[0]["name"] = "../../evil\\name?.rlq"
        status, state = self.request("POST", "/api/sessions", {"files": files, "hold": 3, "seed": 0})
        self.assertEqual(status, 200, state)
        names = [f["name"] for f in state["train"] + state["heldout"]]
        self.assertTrue(all("/" not in n and "\\" not in n and not n.startswith(".") for n in names), names)


class Checks(AppCase):
    def wait(self, number):
        for _ in range(240):
            status, job = self.request("GET", f"/api/checks/{number}")
            self.assertEqual(status, 200, job)
            if job["done"]:
                return job
            time.sleep(0.5)
        self.fail("the check did not finish")

    def test_a_check_runs_and_is_kept(self):
        self.request("POST", "/api/sessions", {"example": "rlq"})
        status, job = self.request("POST", "/api/checks", {"source": "example", "id": "schemas/opaque"})
        self.assertEqual(status, 200, job)
        done = self.wait(job["id"])
        self.assertEqual(done["report"]["verdict"], "REJECT")
        self.assertEqual(done["stages"]["G4"]["status"], "fail")
        self.assertEqual(done["stages"]["G5"]["status"], "not_run")
        state = self.request("GET", "/api/state")[1]
        self.assertEqual([(c["id"], c["verdict"]) for c in state["checks"]], [(1, "REJECT")])

    def test_unknown_or_unsafe_schemas_are_refused(self):
        self.request("POST", "/api/sessions", {"example": "rlq"})
        for body in ({"source": "example", "id": "../../necro/app"},
                     {"source": "text", "schema": "meta:\n  id: x\n  imports:\n    - other\n"},
                     {"source": "text", "schema": "   "},
                     {"source": "file", "path": "C:/Windows/win.ini"}):
            status, reply = self.request("POST", "/api/checks", body)
            self.assertEqual(status, 400, (body, reply))

    def test_checks_need_a_session(self):
        status, reply = self.request("POST", "/api/checks", {"source": "text", "schema": "meta:\n  id: x\n"})
        self.assertEqual(status, 409, reply)


class AgentAndResults(AppCase):
    def wait_final(self):
        for _ in range(400):
            status, data = self.request("GET", "/api/final")
            self.assertEqual(status, 200, data)
            if data.get("final") or (data.get("job") and data["job"]["done"]):
                return data
            time.sleep(0.5)
        self.fail("judging did not finish")

    def test_timeline_judging_once_and_switching_back(self):
        from necro.agent_tools import call_tool

        root = Path(self.tmp.name) / "sessions"
        self.request("POST", "/api/sessions", {"example": "rlq"})
        status, final = self.request("POST", "/api/final", {})
        self.assertEqual(status, 409, final)  # nothing submitted yet
        call_tool(root, "compare_bytes", {"offset": 0, "length": 8})
        call_tool(root, "view_bytes", {"name": "rlq_101.rlq"})
        call_tool(root, "submit_schema", {"schema": (RLQ / "schemas" / "opaque.ksy").read_text(encoding="utf-8")})
        call_tool(root, "submit_schema", {"schema": (RLQ / "schemas" / "rep1.ksy").read_text(encoding="utf-8")})

        status, agent = self.request("GET", "/api/agent")
        self.assertEqual(status, 200, agent)
        self.assertEqual([entry["ok"] for entry in agent["log"]], [True, False, True, True])
        self.assertEqual([a["n"] for a in agent["attempts"]], [1, 2])
        self.assertTrue(agent["attempts"][1]["added"] > 0)
        self.assertEqual(agent["attempts"][0]["report"]["stages"][3]["status"], "fail")

        status, started = self.request("POST", "/api/final", {})
        self.assertEqual(status, 200, started)
        done = self.wait_final()
        self.assertEqual(done["final"]["attempt"], 2)
        self.assertEqual(done["final"]["report"]["verdict"], "ACCEPT")
        self.assertGreater(done["final"]["report"]["fields"]["count"], 10)
        self.assertIn("seq:", done["final"]["schema"])
        self.assertEqual(self.request("POST", "/api/final", {})[0], 409)  # held-out files are used once

        first = self.request("GET", "/api/state")[1]["session"]["name"]
        self.request("POST", "/api/sessions", {"example": "pinfold"})
        self.assertEqual(self.request("POST", "/api/sessions/current", {"name": "../x"})[0], 400)
        status, state = self.request("POST", "/api/sessions/current", {"name": first})
        self.assertEqual(status, 200, state)
        self.assertEqual(state["session"]["name"], first)
        self.assertEqual(len(state["sessions"]), 2)


if __name__ == "__main__":
    unittest.main()
