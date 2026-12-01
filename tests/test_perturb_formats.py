"""Perturbation on formats with rules of their own (R3).

Three small formats are generated here:
  * trio: sections that may sit apart, then a directory of (offset, length) pairs
    at the end, found through an offset in the header.
  * chain: a directory of offsets only; sections sit back to back in directory
    order and each one ends where the next begins (the last one at the file
    length in the header), so padding is impossible.
  * lenchain: a directory of (offset, length) pairs; sections sit back to back.

The checks may not reject a schema only because the format forbids what a move
does, and they may not accept a schema whose region placement they never tested.
"""

import random
import struct
import tempfile
import unittest
from pathlib import Path

from necro import perturb
from necro.gate import verify

TRIO = """meta:
  id: trio
  endian: le
seq:
  - id: magic
    contents: TRI1
  - id: count
    type: u1
  - id: reserved
    size: 3
  - id: dir_offset
    type: u4
instances:
  dir:
    pos: dir_offset
    type: entry
    repeat: expr
    repeat-expr: count
types:
  entry:
    seq:
      - id: offset
        type: u4
      - id: length
        type: u4
    instances:
      body:
        pos: offset
        size: length
"""

# The true trio schema, plus one 8-byte read across the start of the second section.
TRIO_PEEK = TRIO.replace("meta:\n  id: trio", "meta:\n  id: trio_peek").replace("instances:\n  dir:", """instances:
  peek:
    pos: dir[1].offset - 4
    size: 8
  dir:""", 1)

CHAIN = """meta:
  id: chain
  endian: le
seq:
  - id: magic
    contents: CHN1
  - id: count
    type: u1
  - id: reserved
    size: 3
  - id: total
    type: u4
  - id: offsets
    type: u4
    repeat: expr
    repeat-expr: count
instances:
  sections:
    type: section(_index)
    repeat: expr
    repeat-expr: count
types:
  section:
    params:
      - id: i
        type: s4
    instances:
      body:
        io: _root._io
        pos: _root.offsets[i]
        size: '(i == _root.count - 1 ? _root.total : _root.offsets[i + 1]) - _root.offsets[i]'
"""

LENCHAIN_HEAD = """meta:
  id: {id}
  endian: le
seq:
  - id: magic
    contents: LCH1
  - id: count
    type: u1
  - id: reserved
    size: 3
  - id: dir
    type: entry
    repeat: expr
    repeat-expr: count
  - id: sections
    type: placed(_index)
    repeat: expr
    repeat-expr: count
types:
  entry:
    seq:
      - id: offset
        type: u4
      - id: length
        type: u4
  body:
    seq:
      - id: kind
        type: u1
      - id: data
        size-eos: true
  placed:
    params:
      - id: i
        type: s4
    seq:
"""
# Reads the sections one after another and says, with a `valid` rule, that each starts at its offset.
LENCHAIN_DECLARED = LENCHAIN_HEAD.format(id="lenchain_declared") + """      - id: here
        size: 0
        valid:
          expr: _io.pos == _root.dir[i].offset
      - id: body
        size: _root.dir[i].length
        type: body
"""
# Reads the sections one after another and never says so.
LENCHAIN_SILENT = LENCHAIN_HEAD.format(id="lenchain_silent") + """      - id: body
        size: _root.dir[i].length
        type: body
"""


def payload(rng, size):
    return bytes([rng.randrange(1, 256)]) + bytes(rng.randrange(256) for _ in range(size - 1))


def trio_file(rng):
    count = rng.randrange(4, 7)
    lengths = [rng.randrange(20, 90) for _ in range(count)]
    offset = 12
    entries, body = [], b""
    for number, length in enumerate(lengths):
        pad = rng.choice((0, 0, 3, 8)) if number else 0
        body += bytes(pad)
        offset += pad
        entries.append((offset, length))
        body += payload(rng, length)
        offset += length
    head = b"TRI1" + bytes([count]) + bytes(3) + struct.pack("<I", offset)
    return head + body + b"".join(struct.pack("<II", *e) for e in entries)


def chain_file(rng):
    count = rng.randrange(3, 6)
    lengths = [rng.randrange(20, 90) for _ in range(count)]
    offset = 12 + 4 * count
    offsets = []
    for length in lengths:
        offsets.append(offset)
        offset += length
    head = b"CHN1" + bytes([count]) + bytes(3) + struct.pack("<I", offset)
    head += b"".join(struct.pack("<I", o) for o in offsets)
    return head + b"".join(payload(rng, length) for length in lengths)


def lenchain_file(rng):
    count = rng.randrange(3, 6)
    lengths = [rng.randrange(20, 90) for _ in range(count)]
    offset = 8 + 8 * count
    entries = []
    for length in lengths:
        entries.append((offset, length))
        offset += length
    head = b"LCH1" + bytes([count]) + bytes(3) + b"".join(struct.pack("<II", *e) for e in entries)
    return head + b"".join(payload(rng, length) for length in lengths)


class FormatCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def samples(self, make, seed=7, train=8, heldout=4):
        rng = random.Random(seed)
        folders = []
        for group, count in (("train", train), ("heldout", heldout)):
            folder = self.root / f"{make.__name__}_{group}"
            folder.mkdir()
            for number in range(count):
                (folder / f"s{number:02d}.bin").write_bytes(make(rng))
            folders.append(folder)
        return folders

    def verify(self, text, make):
        schema = self.root / f"{make.__name__}_{abs(hash(text))}.ksy"
        schema.write_text(text, encoding="utf-8")
        train, heldout = self.samples(make)
        report = verify(schema, train, heldout)
        stages = {s["id"]: s for s in report["stages"]}
        return report, stages

    def assertCorePass(self, stages):
        for key in ("G1", "G2", "G3", "G4", "G5"):
            self.assertEqual(stages[key]["status"], "pass", f"{key}: {stages[key]['detail']}")


class Placement(FormatCase):
    def test_true_trio_schema_is_accepted(self):
        report, stages = self.verify(TRIO, trio_file)
        self.assertCorePass(stages)
        self.assertEqual(stages["G6"]["status"], "pass", stages["G6"]["detail"])
        self.assertEqual(report["verdict"], "ACCEPT")

    def test_a_pointed_region_that_could_not_be_moved_keeps_the_stage_from_passing(self):
        # Before R3 this was accepted: the other sections moved, the second never did.
        report, stages = self.verify(TRIO_PEEK, trio_file)
        self.assertCorePass(stages)
        self.assertEqual(stages["G6"]["status"], "not_run", stages["G6"]["detail"])
        self.assertIn("could not be moved", "\n".join(stages["G6"]["detail"]))
        self.assertEqual(report["verdict"], "UNTESTABLE")


class FormatsWithRules(FormatCase):
    def test_sizes_that_end_at_the_next_section_are_not_rejected_for_padding(self):
        # Before R3 the true schema was rejected: the inserted padding became part of each section.
        report, stages = self.verify(CHAIN, chain_file)
        self.assertCorePass(stages)
        self.assertEqual(stages["G6"]["status"], "not_run", stages["G6"]["detail"])
        note = "\n".join(stages["G6"]["detail"])
        self.assertIn("padding became part of", note)
        self.assertIn("never show regions in another order", note)
        self.assertEqual(report["verdict"], "UNTESTABLE")

    def test_a_declared_placement_rule_makes_the_stage_untestable(self):
        report, stages = self.verify(LENCHAIN_DECLARED, lenchain_file)
        self.assertCorePass(stages)
        self.assertEqual(stages["G6"]["status"], "not_run", stages["G6"]["detail"])
        self.assertIn("the schema declares", "\n".join(stages["G6"]["detail"]))
        self.assertEqual(report["verdict"], "UNTESTABLE")

    def test_the_same_assumption_left_unsaid_is_still_rejected(self):
        report, stages = self.verify(LENCHAIN_SILENT, lenchain_file)
        self.assertCorePass(stages)
        self.assertEqual(stages["G6"]["status"], "fail", stages["G6"]["detail"])
        self.assertEqual(report["verdict"], "REJECT")


def trace(pointers):
    """A minimal trace: pointer reads in order, then a region read at each pointed offset."""
    reads = [{"field": "E.offset", "int": value, "start": 8 + 4 * n, "end": 12 + 4 * n, "root": True,
              "container": False} for n, value in enumerate(pointers)]
    reads += [{"field": f"Kind{value % 2}.body", "int": None, "start": value, "end": value + 4, "root": True,
               "container": True} for value in sorted(pointers)]
    return {"reads": reads}


class Helpers(unittest.TestCase):
    def test_alignment(self):
        self.assertEqual(perturb.alignment([512, 1024, 4608]), 512)
        self.assertEqual(perturb.alignment([32, 92]), 4)
        self.assertEqual(perturb.alignment([8192, 16384]), perturb.MAX_ALIGN)
        layout = perturb.Layout({"E.offset"}, set(), set(), [1])
        self.assertEqual(perturb.gap_for([512, 1024], layout, 0), 512)
        self.assertEqual(perturb.gap_for([33, 92], layout, 0), perturb.GAP)

    def test_order_evidence(self):
        layout = perturb.Layout({"E.offset"}, set(), set(), [1, 1])
        self.assertIsNone(perturb.order_evidence([trace([40, 80, 120]), trace([40, 90])], layout))
        found = perturb.order_evidence([trace([40, 80, 120]), trace([90, 40])], layout)
        self.assertIsNotNone(found)
        self.assertEqual(found[0], 1)
        self.assertIn("points backwards", found[1])


if __name__ == "__main__":
    unittest.main()
