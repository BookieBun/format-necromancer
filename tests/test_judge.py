"""The judges' version of the app: shipped schemas and recorded runs only."""

import http.client
import json
import shutil
import tempfile
import threading
import unittest
from unittest import mock
from pathlib import Path

from necro.app import AppError, build_judge_root, make_server
from necro.session import Session

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def recorded_run(runs: Path, name="kiro-rlq-x"):
    """A stand-in for an exported run: a manifest and one attempt, no sample files."""
    tmp = Path(tempfile.mkdtemp())
    try:
        session = Session.create(tmp, name, train=FIXTURES / "rlq" / "train", heldout=FIXTURES / "rlq" / "heldout")
        (session.path / "attempts" / "01").mkdir(parents=True)
        shutil.copy(FIXTURES / "rlq" / "schemas" / "rep2.ksy", session.path / "attempts" / "01" / "schema.ksy")
        shutil.rmtree(session.path / "train")
        shutil.rmtree(session.path / "heldout")
        shutil.copytree(session.path, runs / name)
    finally:
        shutil.rmtree(tmp)


class JudgeCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        runs = Path(self.tmp.name) / "runs"
        runs.mkdir()
        recorded_run(runs)
        root = build_judge_root(Path(self.tmp.name) / "sessions", runs=runs)
        self.server, self.app = make_server(0, root, judge=True, hosts=("judges.example",))
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, method, path, body=None, cookie=None, host=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.app.port, timeout=120)
        headers = {"Host": host or f"127.0.0.1:{self.app.port}", "X-Necro-Token": self.app.token}
        if cookie:
            headers["Cookie"] = cookie
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        connection.request(method, path, data, headers)
        response = connection.getresponse()
        raw = response.read()
        connection.close()
        return response.status, json.loads(raw), response.getheader("Set-Cookie")


class JudgeMode(JudgeCase):
    def test_examples_and_recorded_runs_are_listed_with_their_files(self):
        status, state, _ = self.request("GET", "/api/state")
        self.assertEqual(status, 200)
        self.assertTrue(state["judge"])
        names = {item["name"] for item in state["sessions"]}
        self.assertEqual(names, {"example-rlq", "example-pinfold", "example-gloomspire", "kiro-rlq-x"})
        rebuilt = Path(self.tmp.name) / "sessions" / "kiro-rlq-x"
        self.assertEqual(len(list((rebuilt / "train").iterdir())), 14)
        self.assertEqual(len(list((rebuilt / "heldout").iterdir())), 10)

    def test_nothing_new_can_be_brought_in_or_judged(self):
        refused = [
            ("/api/sessions", {"example": "rlq"}),
            ("/api/checks", {"source": "text", "schema": "meta: {id: x}"}),
            ("/api/final", {}),
        ]
        for path, body in refused:
            with self.subTest(path):
                status, reply, _ = self.request("POST", path, body)
                self.assertEqual(status, 403)
                self.assertIn("judges' version", reply["error"])

    def test_each_viewer_keeps_their_own_session(self):
        status, state, cookie = self.request("POST", "/api/sessions/current", {"name": "kiro-rlq-x"})
        self.assertEqual(status, 200)
        self.assertEqual(state["session"]["name"], "kiro-rlq-x")
        self.assertIn("necro_session=kiro-rlq-x", cookie)
        # another viewer, without the cookie, still sees the default
        _, other, _ = self.request("GET", "/api/state")
        self.assertEqual(other["session"]["name"], "example-rlq")
        _, again, _ = self.request("GET", "/api/state", cookie="necro_session=kiro-rlq-x")
        self.assertEqual(again["session"]["name"], "kiro-rlq-x")
        _, agent, _ = self.request("GET", "/api/agent", cookie="necro_session=kiro-rlq-x")
        self.assertEqual(len(agent["attempts"]), 1)

    def test_a_bad_cookie_falls_back_to_the_default(self):
        for cookie in ("necro_session=../../etc", "necro_session=nothing-here"):
            _, state, _ = self.request("GET", "/api/state", cookie=cookie)
            self.assertEqual(state["session"]["name"], "example-rlq")

    def test_shipped_schemas_still_run(self):
        status, _, _ = self.request("POST", "/api/checks", {"source": "example", "id": "cheats/soup_u1"})
        self.assertEqual(status, 200)

    def test_listed_host_names_are_accepted(self):
        status, _, _ = self.request("GET", "/api/state", host="judges.example")
        self.assertEqual(status, 200)
        connection = http.client.HTTPConnection("127.0.0.1", self.app.port)
        connection.request("GET", "/api/state", headers={"Host": "elsewhere.example"})
        self.assertEqual(connection.getresponse().status, 403)
        connection.close()


class Embedding(JudgeCase):
    def headers(self, method, path, body=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.app.port, timeout=60)
        headers = {"Host": f"127.0.0.1:{self.app.port}", "X-Necro-Token": self.app.token}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        connection.request(method, path, data, headers)
        response = connection.getresponse()
        response.read()
        connection.close()
        return response

    def test_framing_is_refused_unless_one_origin_is_named(self):
        self.assertIn("frame-ancestors 'none'", self.headers("GET", "/verify").getheader("Content-Security-Policy"))
        cookie = self.headers("POST", "/api/sessions/current", {"name": "kiro-rlq-x"}).getheader("Set-Cookie")
        self.assertIn("SameSite=Strict", cookie)

    def test_a_named_origin_may_frame_the_judges_version(self):
        with mock.patch("necro.app.EMBED_ORIGIN", "https://huggingface.co"):
            policy = self.headers("GET", "/verify").getheader("Content-Security-Policy")
            cookie = self.headers("POST", "/api/sessions/current", {"name": "kiro-rlq-x"}).getheader("Set-Cookie")
        self.assertIn("frame-ancestors https://huggingface.co;", policy)
        self.assertIn("SameSite=None; Secure; Partitioned", cookie)


class FullVersionStaysLocal(unittest.TestCase):
    def test_full_version_refuses_other_addresses(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(AppError):
                make_server(0, Path(tmp), host="0.0.0.0")


if __name__ == "__main__":
    unittest.main()
