import struct
import tempfile
import unittest
from pathlib import Path

from necro.gate import verify
from necro.perturb import GAP, insert_gaps, reverse_regions

# Three sections. The schema reads the first and last offsets, leaves the middle one
# as raw bytes, and assumes the middle section sits right after the first.
SKIPPED_POINTER = """meta:
  id: skipped_pointer
  endian: le
seq:
  - id: magic
    contents: "SQ"
  - id: ends
    type: u2
    repeat: expr
    repeat-expr: 2
  - id: unread
    size: 2
  - id: sizes
    type: u2
    repeat: expr
    repeat-expr: 3
instances:
  head:
    pos: ends[0]
    size: sizes[_index]
    type: words
    repeat: expr
    repeat-expr: 2
  tail:
    pos: ends[1]
    size: sizes[2]
    type: words
types:
  words:
    seq:
      - id: values
        type: u2
        repeat: eos
"""
HEADER = 14


def three_section_file(number: int) -> bytes:
    sections = []
    for index in range(3):
        count = 2 + (number + index) % 3
        words = [1000 * number + 100 * index + i + 1 for i in range(count)]
        sections.append(struct.pack(f"<{count}H", *words))
    first = HEADER
    middle = first + len(sections[0])
    last = middle + len(sections[1])
    header = b"SQ" + struct.pack("<6H", first, last, middle, *map(len, sections))
    return header + b"".join(sections)


class Moves(unittest.TestCase):
    DATA = b"HEADaaaabbbbbbTAIL"
    POINTS = [4, 8, 14]

    def test_gaps_go_before_each_point_and_offsets_follow(self):
        changed, moved = insert_gaps(self.DATA, self.POINTS)
        self.assertEqual(len(changed), len(self.DATA) + 3 * GAP)
        for point in self.POINTS:
            self.assertEqual(changed[moved(point):moved(point) + 4], self.DATA[point:point + 4])
            self.assertEqual(changed[moved(point) - GAP:moved(point)], bytes(GAP))

    def test_reordering_keeps_the_last_region_in_place(self):
        changed, moved = reverse_regions(self.DATA, self.POINTS)
        self.assertEqual(changed, b"HEADbbbbbbaaaaTAIL")
        self.assertEqual([moved(p) for p in self.POINTS], [10, 4, 14])


def verify_three_sections(schema: str):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "schema.ksy").write_text(schema, encoding="utf-8")
        for folder, numbers in (("train", range(0, 4)), ("heldout", range(4, 8))):
            (root / folder).mkdir()
            for number in numbers:
                (root / folder / f"{number}.bin").write_bytes(three_section_file(number))
        report = verify(root / "schema.ksy", root / "train", root / "heldout")
    return report, {s["id"]: s for s in report["stages"]}


# The same mistake, with the sections counted item by item and never cut to a size.
SKIPPED_POINTER_UNSIZED = SKIPPED_POINTER.replace(
    "    size: sizes[_index]\n    type: words\n", "    type: counted(sizes[_index] / 2)\n"
).replace(
    "types:\n",
    "types:\n  counted:\n    params:\n      - id: n\n        type: u2\n    seq:\n"
    "      - id: values\n        type: u2\n        repeat: expr\n        repeat-expr: n\n",
)


class PartialPointers(unittest.TestCase):
    def test_known_gap_unsized_regions_without_a_pointer_are_not_noticed(self):
        # This schema is wrong (it assumes the middle section is adjacent) and is accepted.
        self.assertNotEqual(SKIPPED_POINTER_UNSIZED, SKIPPED_POINTER)
        report, stages = verify_three_sections(SKIPPED_POINTER_UNSIZED)
        self.assertEqual(report["verdict"], "ACCEPT", stages["G6"]["detail"])

    def test_a_region_reached_without_a_pointer_blocks_acceptance(self):
        report, stages = verify_three_sections(SKIPPED_POINTER)
        for key in ("G1", "G2", "G3", "G4", "G5"):
            self.assertEqual(stages[key]["status"], "pass", stages[key]["detail"])
        self.assertEqual(stages["G6"]["status"], "not_run", stages["G6"]["detail"])
        self.assertIn("start where no pointer leads", "\n".join(stages["G6"]["detail"]))
        self.assertEqual(report["verdict"], "UNTESTABLE")


if __name__ == "__main__":
    unittest.main()
