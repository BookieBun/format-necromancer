"""Regressions found on a third invented format."""

import tempfile
import unittest
from pathlib import Path

from necro.gate import verify
from tests.test_blocks import FOLLOWS_OFFSETS, block_file

FIXTURES = Path(__file__).resolve().parent / "fixtures"
RLQ = FIXTURES / "rlq"
GLOOMSPIRE = FIXTURES / "gloomspire"

# Reads the whole file one byte at a time, reaching it through the `io:` key.
SOUP_THROUGH_OTHER_STREAM = """meta:
  id: soup_other_stream
seq:
  - id: wrapper
    size: 4
    type: wrapper
types:
  wrapper:
    instances:
      everything:
        io: _root._io
        pos: 0
        type: u1
        repeat: eos
"""


def stages(report):
    return {s["id"]: s for s in report["stages"]}


class OtherStreams(unittest.TestCase):
    def test_correct_schema_reading_through_another_stream_is_judged(self):
        report = verify(GLOOMSPIRE / "truth.ksy", GLOOMSPIRE / "train", GLOOMSPIRE / "heldout")
        for key in ("G1", "G2", "G3", "G4", "G5"):
            self.assertEqual(stages(report)[key]["status"], "pass", stages(report)[key]["detail"])
        notes = "\n".join(stages(report)["G6"]["detail"])
        self.assertIn("moved regions in 24 files with identical values", notes)
        # The name field inside the fixed header needs no pointer.
        self.assertNotIn("start where no pointer leads", notes)
        # Known limit: the directory offset is 32 in every sample, so it cannot be
        # recognised as an offset and the directory's placement is never tested.
        self.assertEqual(stages(report)["G6"]["status"], "not_run", notes)
        self.assertEqual(report["verdict"], "UNTESTABLE")

    def test_repeating_over_another_stream_is_still_unbounded(self):
        with tempfile.TemporaryDirectory() as tmp:
            schema = Path(tmp) / "schema.ksy"
            schema.write_text(SOUP_THROUGH_OTHER_STREAM, encoding="utf-8")
            report = verify(schema, RLQ / "train", RLQ / "heldout")
        self.assertEqual(stages(report)["G4"]["status"], "fail", stages(report)["G4"]["detail"])


class SharedFileNames(unittest.TestCase):
    def test_files_with_the_same_name_are_counted_separately(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "schema.ksy").write_text(FOLLOWS_OFFSETS, encoding="utf-8")
            for folder, numbers in (("train", range(0, 6)), ("heldout", range(6, 10))):
                (root / folder).mkdir()
                for position, number in enumerate(numbers):
                    (root / folder / f"{position}.bin").write_bytes(block_file(number))
            report = verify(root / "schema.ksy", root / "train", root / "heldout")
        self.assertIn("P1 insert gaps: moved regions in 10 files", "\n".join(stages(report)["G6"]["detail"]))


if __name__ == "__main__":
    unittest.main()
