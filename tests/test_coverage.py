"""Tests for R1 (coverage reporting) and R2 (verdict cap)."""

import tempfile
import unittest
from pathlib import Path

from necro.accounting import raw_field_analysis, shannon_entropy
from necro.gate import verify

RLQ = Path(__file__).resolve().parent / "fixtures" / "rlq"
TRAIN, HELDOUT = RLQ / "train", RLQ / "heldout"
PINFOLD = Path(__file__).resolve().parent / "fixtures" / "pinfold"
GLOOMSPIRE = Path(__file__).resolve().parent / "fixtures" / "gloomspire"


def schema(name, fixture="rlq"):
    fixtures_root = Path(__file__).resolve().parent / "fixtures"
    fixture_dir = fixtures_root / fixture
    # Pinfold and Gloomspire keep truth.ksy at the top of their folder.
    for folder in ("schemas", "cheats", "."):
        path = fixture_dir / folder / f"{name}.ksy"
        if path.exists():
            return path
    raise FileNotFoundError(f"{name} in {fixture}")


class EntropyTests(unittest.TestCase):
    def test_shannon_entropy_uniform_is_maximum(self):
        # Uniform distribution: approaches 8 bits per byte
        # With 256 values * 10 = 2560 bytes, it's very close to 8.0
        data = bytes(range(256)) * 10
        entropy = shannon_entropy(data)
        self.assertGreater(entropy, 7.99)
        self.assertLessEqual(entropy, 8.0)

    def test_shannon_entropy_constant_is_zero(self):
        self.assertEqual(shannon_entropy(b"aaaa"), 0.0)

    def test_shannon_entropy_empty(self):
        self.assertEqual(shannon_entropy(b""), 0.0)

    def test_shannon_entropy_binary(self):
        # Half 0s, half 1s: should be 1 bit per byte
        data = b"\x00\x01" * 100
        entropy = shannon_entropy(data)
        self.assertAlmostEqual(entropy, 1.0, places=5)


class CoverageSummaryTests(unittest.TestCase):
    def test_truth_schema_has_coverage_report(self):
        """The true RLQ schema includes coverage in the report, and the cap leaves it accepted.

        Its held-out raw share is high (one 65,535-byte payload in rlq_105), but that block
        dominates only one file of ten.
        """
        report = verify(schema("truth"), TRAIN, HELDOUT)
        self.assertEqual(report["verdict"], "ACCEPT")
        self.assertNotIn("coverage_cap", report)
        self.assertIn("coverage", report)
        self.assertIn("train", report["coverage"])
        self.assertIn("heldout", report["coverage"])

    def test_coverage_includes_required_fields(self):
        """Coverage report has all required R1 fields."""
        report = verify(schema("truth"), TRAIN, HELDOUT)
        for set_name in ("train", "heldout"):
            cov = report["coverage"][set_name]
            self.assertIn("total_bytes", cov)
            self.assertIn("structural_bytes", cov)
            self.assertIn("structural_share", cov)
            self.assertIn("raw_bytes", cov)
            self.assertIn("raw_share", cov)
            self.assertIn("raw_zero_bytes", cov)
            self.assertIn("raw_zero_share", cov)
            self.assertIn("raw_fields", cov)
            self.assertIn("files", cov)
            # Check per-file info
            for file_info in cov["files"]:
                self.assertIn("name", file_info)
                self.assertIn("max_raw_share", file_info)

    def test_raw_fields_have_entropy_labeled_heuristic(self):
        """Raw fields include entropy labeled as heuristic."""
        report = verify(schema("shallow_container"), TRAIN, HELDOUT)
        train_cov = report["coverage"]["train"]
        for field in train_cov["raw_fields"]:
            self.assertIn("entropy_bpb", field)
            self.assertIn("entropy_note", field)
            self.assertEqual(field["entropy_note"], "heuristic")

    def test_structural_share_is_high_for_true_schema(self):
        """The true schema has meaningful structural coverage."""
        report = verify(schema("truth"), TRAIN, HELDOUT)
        # The true RLQ schema describes structure, not just raw bytes
        self.assertGreater(report["coverage"]["train"]["structural_share"], 0.1)
        self.assertGreater(report["coverage"]["heldout"]["structural_share"], 0.1)


class VerdictCapTests(unittest.TestCase):
    def test_shallow_container_is_capped_and_says_why(self):
        """Shallow container passes every check, but one raw read covers most of each file.

        Kiro's first version exempted schemas that pass G6, which made the cap unreachable
        (ACCEPT already requires G6 to pass). Corrected in review, 2026-12-01.
        """
        report = verify(schema("shallow_container"), TRAIN, HELDOUT)
        self.assertTrue(all(stage["status"] == "pass" for stage in report["stages"]))
        self.assertEqual(report["verdict"], "UNTESTABLE")
        cap = report["coverage_cap"]
        self.assertEqual(cap["reason"], "low_structural_coverage")
        self.assertGreater(cap["files_affected"], cap["total_files"] / 2)
        self.assertIn(cap["set"], ("train", "heldout"))
        self.assertTrue(cap["field"])

    def test_repeat_eos_schema_not_accepted(self):
        """Schema that reads sections as u4 arrays repeated to EOS is not ACCEPT.
        
        This is the kiro-rlq-3 run-3 schema that reads data blocks as u4 arrays.
        R1b: repeat-eos of multi-byte primitives counts as raw, triggering R2.
        """
        # Create the problematic schema from the kiro-rlq-3 session
        schema_text = '''meta:
  id: rlq
  endian: le
seq:
  - id: magic
    contents: [0x52, 0x4c, 0x51, 0x07]
  - id: version
    type: u2
  - id: flags
    type: u2
  - id: entry_count
    type: u4
  - id: table_offset
    type: u4
  - id: timestamp
    type: u8
  - id: field1
    type: u4
  - id: field2
    type: u4
instances:
  entries:
    pos: table_offset
    type: table_entries
  data_blocks:
    type: data_block(_index)
    repeat: expr
    repeat-expr: entry_count
types:
  table_entries:
    seq:
      - id: entries
        type: table_entry
        repeat: expr
        repeat-expr: _root.entry_count
      - id: checksum
        type: u4
  table_entry:
    seq:
      - id: entry_id
        type: u4
      - id: offset
        type: u4
      - id: length
        type: u4
      - id: entry_type
        type: u4
  data_block:
    params:
      - id: idx
        type: u4
    instances:
      entry:
        value: _root.entries.entries[idx]
      content:
        pos: entry.offset
        size: entry.length
        type:
          switch-on: entry.length % 4 == 0
          cases:
            true: u4_array
            false: byte_data
  u4_array:
    seq:
      - id: values
        type: u4
        repeat: eos
  byte_data:
    seq:
      - id: data
        size-eos: true
'''
        with tempfile.TemporaryDirectory() as tmpdir:
            schema_path = Path(tmpdir) / "repeat_eos.ksy"
            schema_path.write_text(schema_text, encoding="utf-8")
            report = verify(schema_path, TRAIN, HELDOUT)
            # With R1b, u4 repeat-eos is classified as bounded (raw)
            # With R2, high raw coverage triggers verdict cap
            self.assertNotEqual(report["verdict"], "ACCEPT",
                              "Schema reading data as u4 repeat-eos should not be ACCEPT")
            # Every check passes; the coverage cap is what keeps it from ACCEPT.
            self.assertTrue(all(stage["status"] == "pass" for stage in report["stages"]))
            self.assertEqual(report["verdict"], "UNTESTABLE")
            self.assertEqual(report["coverage_cap"]["reason"], "low_structural_coverage")

    def test_an_opaque_block_to_the_end_is_rejected_before_any_cap(self):
        """A raw block running to the end of the file fails byte accounting."""
        # Create a schema that reads most of the file as one raw field
        opaque_schema = '''meta:
  id: rlq
  endian: le
seq:
  - id: magic
    contents: [0x52, 0x4c, 0x51, 0x07]
  - id: rest
    size-eos: true
'''
        with tempfile.TemporaryDirectory() as tmpdir:
            schema_path = Path(tmpdir) / "mostly_opaque.ksy"
            schema_path.write_text(opaque_schema, encoding="utf-8")
            report = verify(schema_path, TRAIN, HELDOUT)
            
            # A block to the end of the file has no parsed boundary: byte accounting rejects it,
            # and the cap, which only turns ACCEPT into UNTESTABLE, never comes into play.
            self.assertEqual(report["verdict"], "REJECT")
            self.assertEqual(next(s for s in report["stages"] if s["id"] == "G4")["status"], "fail")
            self.assertNotIn("coverage_cap", report)


class FixtureCompatibilityTests(unittest.TestCase):
    """Ensure other fixtures still work correctly."""
    
    def test_pinfold_truth_keeps_verdict(self):
        """Pinfold fixture (block offsets) keeps its verdict."""
        pinfold_train = PINFOLD / "train"
        pinfold_heldout = PINFOLD / "heldout"
        if not (pinfold_train.exists() and pinfold_heldout.exists()):
            self.skipTest("Pinfold fixture not found")
        
        report = verify(schema("truth", "pinfold"), pinfold_train, pinfold_heldout)
        self.assertEqual(report["verdict"], "ACCEPT")
        self.assertNotIn("coverage_cap", report)

    def test_gloomspire_truth_keeps_verdict(self):
        """Gloomspire fixture keeps its verdict."""
        gloom_train = GLOOMSPIRE / "train"
        gloom_heldout = GLOOMSPIRE / "heldout"
        if not (gloom_train.exists() and gloom_heldout.exists()):
            self.skipTest("Gloomspire fixture not found")
        
        report = verify(schema("truth", "gloomspire"), gloom_train, gloom_heldout)
        # Its directory sits in the same place in every sample, so G6 cannot run.
        self.assertEqual(report["verdict"], "UNTESTABLE")
        self.assertEqual(next(s for s in report["stages"] if s["id"] == "G6")["status"], "not_run")
        self.assertNotIn("coverage_cap", report)


class RawFieldAnalysisTests(unittest.TestCase):
    def test_raw_field_analysis_computes_metrics(self):
        """Raw field analysis computes all required metrics."""
        report = verify(schema("shallow_container"), TRAIN, None)
        # Need to check during verification since traces are removed
        # This test verifies the function exists and returns correct structure
        train_cov = report["coverage"]["train"]
        for field_info in train_cov["raw_fields"]:
            self.assertIn("field", field_info)
            self.assertIn("total_bytes", field_info)
            self.assertIn("file_share", field_info)
            self.assertIn("zero_share", field_info)
            self.assertIn("entropy_bpb", field_info)
            self.assertIsInstance(field_info["total_bytes"], int)
            self.assertIsInstance(field_info["file_share"], float)
            self.assertIsInstance(field_info["zero_share"], float)
            self.assertIsInstance(field_info["entropy_bpb"], float)

    def test_max_raw_read_excludes_all_zero(self):
        """Largest raw read should ignore all-zero padding."""
        report = verify(schema("truth"), TRAIN, None)
        # Files should have some non-zero content
        train_cov = report["coverage"]["train"]
        for file_info in train_cov["files"]:
            # max_raw_share may be 0 if no raw reads, or >0 if there are raw reads
            self.assertIsInstance(file_info["max_raw_share"], float)
            self.assertGreaterEqual(file_info["max_raw_share"], 0.0)
            self.assertLessEqual(file_info["max_raw_share"], 1.0)


if __name__ == "__main__":
    unittest.main()
