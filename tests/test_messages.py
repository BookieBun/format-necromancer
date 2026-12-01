"""The gate's reasons must point at the cause, because an agent acts on them."""

import tempfile
import unittest
from pathlib import Path

from necro.gate import verify

RLQ = Path(__file__).resolve().parent / "fixtures" / "rlq"

READS_TOO_FAR = """meta:
  id: too_far
seq:
  - id: magic
    contents: [0x52, 0x4c, 0x51, 0x07]
  - id: far_field
    size: 100000
"""


def overlapping_blob() -> str:
    """Like blob_before_directory, but the raw block runs 4 bytes into the directory."""
    text = (RLQ / "cheats" / "blob_before_directory.ksy").read_text(encoding="utf-8")
    assert "size: dir_offset - 32" in text
    return text.replace("size: dir_offset - 32", "size: dir_offset - 28").replace(
        "id: blob_before_directory", "id: overlapping_blob")


def run(schema: str):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "schema.ksy"
        path.write_text(schema, encoding="utf-8")
        report = verify(path, RLQ / "train", RLQ / "heldout")
    return {s["id"]: s for s in report["stages"]}, report


class Messages(unittest.TestCase):
    def test_parse_failures_name_the_field(self):
        stages, _ = run(READS_TOO_FAR)
        self.assertEqual(stages["G2"]["status"], "fail")
        self.assertIn("while reading TooFar.far_field", stages["G2"]["detail"][0])

    def test_pointed_offsets_inside_a_raw_read_are_explained(self):
        stages, report = run(overlapping_blob())
        for key in ("G1", "G2", "G3", "G4", "G5"):
            self.assertEqual(stages[key]["status"], "pass", stages[key]["detail"])
        self.assertEqual(stages["G6"]["status"], "not_run")
        note = "\n".join(stages["G6"]["detail"])
        self.assertIn("inside a single read", note)
        self.assertIn("OverlappingBlob.everything_between", note)
        self.assertEqual(report["verdict"], "UNTESTABLE")


if __name__ == "__main__":
    unittest.main()
