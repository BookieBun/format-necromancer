"""Formats that count offsets in blocks."""

import struct
import tempfile
import unittest
from pathlib import Path

from necro.gate import verify

PINFOLD = Path(__file__).resolve().parent / "fixtures" / "pinfold"

HEADER = """meta:
  id: blocks
  endian: le
seq:
  - id: magic
    contents: "BK"
  - id: shift
    type: u1
  - id: count
    type: u1
  - id: dir_unit
    type: u2
  - id: num_units
    type: u2
  - id: header_pad
    size: (7 / (1 << shift) + 1) * (1 << shift) - 8
"""

FOLLOWS_OFFSETS = HEADER + """instances:
  directory:
    pos: dir_unit * (1 << shift)
    type: entry
    repeat: expr
    repeat-expr: count
types:
  entry:
    seq:
      - id: start_unit
        type: u2
      - id: len_body
        type: u2
    instances:
      body:
        pos: start_unit * (1 << _root.shift)
        size: len_body
        type: words
  words:
    seq:
      - id: values
        type: u2
        repeat: eos
"""

# Reads the offsets, then walks the sections in file order instead.
ASSUMES_ORDER = HEADER + """  - id: sections
    type: section(directory[_index].len_body)
    repeat: expr
    repeat-expr: count
instances:
  directory:
    pos: dir_unit * (1 << shift)
    type: entry
    repeat: expr
    repeat-expr: count
types:
  entry:
    seq:
      - id: start_unit
        type: u2
      - id: len_body
        type: u2
  section:
    params:
      - id: len_body
        type: u2
    seq:
      - id: body
        size: len_body
        type: words
      - id: pad
        size: (-len_body) % (1 << _root.shift)
  words:
    seq:
      - id: values
        type: u2
        repeat: eos
"""


def block_file(number: int) -> bytes:
    shift = 4 + number % 3
    unit = 1 << shift
    count = 2 + number % 3
    body = bytearray()
    entries = []
    for index in range(count):
        words = [1000 * number + 100 * index + i + 1 for i in range(3 + (5 * number + 11 * index) % 40)]
        data = struct.pack(f"<{len(words)}H", *words)
        entries.append((1 + len(body) // unit, len(data)))
        body += data + bytes(-len(data) % unit)
    directory = b"".join(struct.pack("<HH", *entry) for entry in entries)
    directory += bytes(-len(directory) % unit)
    dir_unit = 1 + len(body) // unit
    num_units = dir_unit + len(directory) // unit
    header = b"BK" + struct.pack("<BBHH", shift, count, dir_unit, num_units)
    return header + bytes(unit - len(header)) + body + directory


def verify_blocks(schema: str):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "schema.ksy").write_text(schema, encoding="utf-8")
        for folder, numbers in (("train", range(0, 6)), ("heldout", range(6, 10))):
            (root / folder).mkdir()
            for number in numbers:
                (root / folder / f"{number}.bin").write_bytes(block_file(number))
        report = verify(root / "schema.ksy", root / "train", root / "heldout")
    return report, {s["id"]: s for s in report["stages"]}


class BlockOffsets(unittest.TestCase):
    def test_a_correct_schema_is_accepted(self):
        report, stages = verify_blocks(FOLLOWS_OFFSETS)
        self.assertEqual(report["verdict"], "ACCEPT", stages)
        self.assertIn("counted in blocks", "\n".join(stages["G6"]["detail"]))

    def test_assuming_file_order_is_rejected_by_perturbation(self):
        report, stages = verify_blocks(ASSUMES_ORDER)
        for key in ("G1", "G2", "G3", "G4", "G5"):
            self.assertEqual(stages[key]["status"], "pass", stages[key]["detail"])
        self.assertEqual(stages["G6"]["status"], "fail", stages["G6"]["detail"])


class Pinfold(unittest.TestCase):
    """A second invented format. It exposed the gate's lack of block offsets, so it
    is now a regression fixture and no longer counts as an unseen format."""

    def run_schema(self, name):
        path = PINFOLD / "truth.ksy" if name == "truth" else PINFOLD / "wrong" / f"{name}.ksy"
        return verify(path, PINFOLD / "train", PINFOLD / "heldout")

    def test_correct_schema_is_accepted(self):
        report = self.run_schema("truth")
        self.assertEqual(report["verdict"], "ACCEPT", report["stages"][-1]["detail"])

    def test_wrong_schemas_that_break_on_held_out_files_are_rejected(self):
        for name in ("fixed_unit", "no_slack", "short_strings", "single_segment", "stamp_by_version"):
            with self.subTest(name):
                self.assertEqual(self.run_schema(name)["verdict"], "REJECT")

    def test_known_gap_a_wrong_sign_is_accepted(self):
        # The values are read wrongly but moved, written back and compared consistently.
        self.assertEqual(self.run_schema("unsigned_coords")["verdict"], "ACCEPT")


if __name__ == "__main__":
    unittest.main()
