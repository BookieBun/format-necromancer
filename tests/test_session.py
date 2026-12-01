"""A schema author's session: sees training files, submits schemas, is judged once."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from necro.session import Session, SessionError

ROOT = Path(__file__).resolve().parent.parent
RLQ = ROOT / "tests" / "fixtures" / "rlq"
SCHEMAS = RLQ / "schemas"


def read(name):
    return (SCHEMAS / f"{name}.ksy").read_text(encoding="utf-8")


class WithSessions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "sessions"

    def new(self, name="run", **kwargs):
        kwargs.setdefault("train", RLQ / "train")
        kwargs.setdefault("heldout", RLQ / "heldout")
        return Session.create(self.root, name, **kwargs)


class Lifecycle(WithSessions):
    def test_new_session_copies_files_and_becomes_current(self):
        self.new()
        session = Session.current(self.root)
        self.assertEqual(len(session.samples()), 14)
        manifest = json.loads((session.path / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(len(manifest["heldout"]), 10)

    def test_a_session_is_never_overwritten(self):
        self.new()
        with self.assertRaises(SessionError):
            self.new()

    def test_one_folder_of_samples_can_be_split_by_seed(self):
        with tempfile.TemporaryDirectory() as tmp:
            for path in (RLQ / "train").iterdir():
                shutil.copy(path, tmp)
            first = self.new("a", train=None, heldout=None, samples=Path(tmp), hold=4, seed=7)
            second = self.new("b", train=None, heldout=None, samples=Path(tmp), hold=4, seed=7)
        self.assertEqual(len(first.samples()), 10)
        self.assertEqual([p.name for p in first.samples()], [p.name for p in second.samples()])

    def test_byte_views_are_limited_to_training_files(self):
        session = self.new()
        self.assertIn("52 4c 51 07", session.view("rlq_001.rlq", 0, 16))
        for name in ("rlq_101.rlq", "../heldout/rlq_101.rlq", "..\\heldout\\rlq_101.rlq"):
            with self.assertRaises(SessionError):
                session.view(name, 0, 16)

    def test_compare_can_line_files_up_on_their_ends(self):
        text = self.new().compare(0, 4, from_end=True)
        rows = text.splitlines()[1:]
        self.assertEqual(len(rows), 14)
        for row in rows:
            size, at = int(row.split()[1]), int(row.split()[3])
            self.assertEqual(at, size - 4)

    def test_tries_show_fields_and_use_no_attempt(self):
        session = self.new()
        text = session.try_schema(read("truth"))
        self.assertIn("parses 14 of 14 training files; writes back exactly: 14", text)
        self.assertIn("RlqTruth.dir_offset = 84", text)
        self.assertIn("cut out for DirEntry.body", text)
        failed = session.try_schema("meta:\n  id: x\n  endian: le\nseq:\n  - id: a\n    type: u4\n  - id: b\n    size: 99999\n")
        self.assertIn("parses 0 of 14", failed)
        self.assertIn("while reading X.b", failed)
        self.assertEqual((session.tries_used(), session.attempts_used()), (2, 0))
        with self.assertRaises(SessionError):
            session.try_schema("meta:\n  id: x\n  imports:\n    - ../heldout/rlq_101\n")

    def test_compare_shows_every_training_file_and_nothing_else(self):
        text = self.new().compare(0, 8)
        self.assertIn("rlq_014.rlq", text)
        self.assertNotIn("rlq_101", text)

    def test_submissions_give_training_feedback_and_never_touch_held_out(self):
        session = self.new()
        feedback = session.submit(read("rep2"))
        self.assertIn("REJECT", feedback)
        self.assertIn("G6", feedback)
        self.assertNotIn("rlq_1", feedback.replace("rlq_01", ""))
        feedback = session.submit(read("rep1"))
        self.assertIn("All training checks passed", feedback)
        self.assertEqual(session.attempts_used(), 2)

    def test_attempts_are_limited(self):
        session = self.new(max_attempts=1)
        session.submit("meta:\n  id: x\nseq:\n  - id: a\n    type: nothing\n")
        with self.assertRaises(SessionError):
            session.submit(read("rep1"))

    def test_imports_are_refused_without_using_an_attempt(self):
        session = self.new()
        with self.assertRaises(SessionError):
            session.submit("meta:\n  id: x\n  imports:\n    - ../heldout/rlq_101\n")
        self.assertEqual(session.attempts_used(), 0)

    def test_finishing_judges_the_last_submission_on_held_out_files_once(self):
        session = self.new()
        session.submit(read("rep1"))
        report = session.finish()
        self.assertEqual(report["verdict"], "ACCEPT")
        self.assertEqual(len(report["files"]["heldout"]), 10)
        with self.assertRaises(SessionError):
            session.finish()
        with self.assertRaises(SessionError):
            session.submit(read("rep1"))

    def test_nothing_submitted_cannot_be_finished(self):
        with self.assertRaises(SessionError):
            self.new().finish()


class ToolProtocol(WithSessions):
    def talk(self, *messages):
        stdin = "".join(json.dumps(m) + "\n" for m in messages)
        run = subprocess.run(
            [sys.executable, "-m", "necro.agent_tools", "--sessions", str(self.root)],
            input=stdin.encode(), capture_output=True, cwd=ROOT, timeout=300)
        self.assertEqual(run.returncode, 0, run.stderr.decode())
        return [json.loads(line) for line in run.stdout.decode().splitlines()]

    def call(self, number, tool, **arguments):
        return {"jsonrpc": "2.0", "id": number, "method": "tools/call",
                "params": {"name": tool, "arguments": arguments}}

    def test_handshake_listing_and_calls(self):
        self.new()
        replies = self.talk(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            self.call(3, "list_samples"),
            self.call(4, "view_bytes", name="rlq_101.rlq"),
            self.call(5, "no_such_tool"),
            {"jsonrpc": "2.0", "id": 6, "method": "no/such/method"},
        )
        by_id = {r["id"]: r for r in replies}
        self.assertEqual(sorted(by_id), [1, 2, 3, 4, 5, 6])
        self.assertEqual(by_id[1]["result"]["protocolVersion"], "2025-06-18")
        names = [t["name"] for t in by_id[2]["result"]["tools"]]
        self.assertEqual(names, ["list_samples", "compare_bytes", "view_bytes", "try_schema", "submit_schema"])
        self.assertIn("rlq_001.rlq", by_id[3]["result"]["content"][0]["text"])
        self.assertTrue(by_id[4]["result"]["isError"])
        self.assertTrue(by_id[5]["result"]["isError"])
        self.assertEqual(by_id[6]["error"]["code"], -32601)

    def test_every_call_is_logged(self):
        session = self.new()
        self.talk(self.call(1, "list_samples"), self.call(2, "view_bytes", name="rlq_001.rlq", length=8))
        lines = (session.path / "log.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual([json.loads(line)["tool"] for line in lines], ["list_samples", "view_bytes"])

    def test_without_a_session_the_tools_say_so(self):
        reply = self.talk(self.call(1, "list_samples"))[0]
        self.assertTrue(reply["result"]["isError"])
        self.assertIn("no session", reply["result"]["content"][0]["text"])


class Feedback(unittest.TestCase):
    """What the author is told about coverage, from a training-only report."""

    def report(self, raw_share, dominant=None):
        coverage = {"total_bytes": 1000, "structural_share": 1 - raw_share, "raw_share": raw_share,
                    "raw_zero_share": 0.2, "raw_fields": [{"field": "Entry.body", "file_share": raw_share,
                                                           "zero_share": 0.2}], "files": []}
        if dominant:
            coverage["dominant_raw"] = dominant
        stages = [{"id": key, "name": key, "status": "pass", "detail": []}
                  for key in ("G1", "G2", "G3", "G4", "G5", "G6")]
        return {"verdict": "UNTESTABLE", "stages": stages, "coverage": {"train": coverage}}

    def test_mostly_raw_training_files_draw_a_warning(self):
        from necro.session import feedback
        text = feedback(self.report(0.93), 1, 8)
        self.assertIn("WARNING: 93% of the training bytes are raw", text)
        self.assertIn("raw Entry.body", text)

    def test_a_dominant_raw_read_is_named_as_unacceptable(self):
        from necro.session import feedback
        dominant = {"files_affected": 9, "total_files": 14, "field": "Entry.body", "set": "train",
                    "reason": "low_structural_coverage"}
        text = feedback(self.report(0.93, dominant), 1, 8)
        self.assertIn("most of each file is one raw block", text)
        self.assertIn("NOT ACCEPTABLE AS IT STANDS: in 9 of 14", text)
        self.assertNotIn("WARNING", text)

    def test_mostly_typed_files_draw_no_warning(self):
        from necro.session import feedback
        text = feedback(self.report(0.1), 1, 8)
        self.assertNotIn("WARNING", text)
        self.assertNotIn("NOT ACCEPTABLE", text)


if __name__ == "__main__":
    unittest.main()
