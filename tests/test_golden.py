"""Golden suite: schemas with known verdicts, run through the whole gate.

The RLQ fixtures come from a format invented for this test. `rep1` to `rep3` were
inferred without sight of the truth or the held-out files.
"""

import contextlib
import io
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from necro.__main__ import main
from necro.gate import Limits, verify

RLQ = Path(__file__).resolve().parent / "fixtures" / "rlq"
TRAIN, HELDOUT, GAPS = RLQ / "train", RLQ / "heldout", RLQ / "gaps"


def schema(name):
    for folder in ("schemas", "cheats"):
        path = RLQ / folder / f"{name}.ksy"
        if path.exists():
            return path
    raise FileNotFoundError(name)


def statuses(report):
    return {s["id"]: s["status"] for s in report["stages"]}


def detail(report, stage):
    return "\n".join(next(s["detail"] for s in report["stages"] if s["id"] == stage))


class GoldenCase(unittest.TestCase):
    def check(self, name, expected, heldout=HELDOUT, train=TRAIN, **kwargs):
        report = verify(schema(name), train, heldout, **kwargs)
        got = statuses(report)
        for stage, status in expected.items():
            self.assertEqual(got[stage], status, f"{name} {stage}: {detail(report, stage)}")
        return report


ALL_PASS = {key: "pass" for key in ("G1", "G2", "G3", "G4", "G5", "G6")}
CORE_PASS = {key: "pass" for key in ("G1", "G2", "G3", "G4", "G5")}


class SoundSchemas(GoldenCase):
    def test_sound_schemas_are_accepted(self):
        for name in ("truth", "rep1", "rep3"):
            with self.subTest(name):
                report = self.check(name, ALL_PASS)
                self.assertEqual(report["verdict"], "ACCEPT")
                self.assertIn("moved regions in", detail(report, "G6"))

    def test_byte_classes_match_what_the_true_format_contains(self):
        report = self.check("truth", CORE_PASS)
        totals = report["heldout_totals"]
        self.assertEqual(totals["bytes"], 131388)
        self.assertEqual(totals["counts"]["unbounded"], 0)
        # Archived evaluation: 58,898 held-out bytes belong to typed or constant fields.
        self.assertEqual(totals["counts"]["typed"] + totals["counts"]["magic"], 58898)

    def test_gap_files_expose_the_contiguity_assumption(self):
        for name, expected in (("truth", "pass"), ("rep1", "pass"), ("rep2", "fail"), ("rep3", "pass")):
            with self.subTest(name):
                self.check(name, {"G5": expected}, heldout=GAPS)


class Perturbation(GoldenCase):
    def test_contiguity_assumption_is_rejected_without_any_gap_samples(self):
        report = self.check("rep2", {**CORE_PASS, "G6": "fail"})
        self.assertEqual(report["verdict"], "REJECT")

    def test_training_feedback_includes_perturbation(self):
        report = self.check("rep2", {"G5": "not_run", "G6": "fail"}, heldout=None)
        self.assertEqual(report["verdict"], "REJECT")

    def test_a_block_swallowing_pointed_sections_is_rejected_not_excused(self):
        # Its size ends at the directory, like a region whose size is where the next one starts,
        # but it contains the sections the directory points to. The padding exception (R3)
        # must not apply to it; during R3 development it briefly did, turning REJECT into UNTESTABLE.
        report = self.check("blob_before_directory", {**CORE_PASS, "G6": "fail"})
        self.assertEqual(report["verdict"], "REJECT")

    def test_nothing_to_move_is_never_accepted(self):
        for name in ("soup_pairs", "rep2_hidden_offsets", "blob_before_directory"):
            with self.subTest(name):
                report = verify(schema(name), TRAIN, HELDOUT)
                self.assertNotEqual(statuses(report)["G6"], "pass", detail(report, "G6"))
                self.assertIn(report["verdict"], ("REJECT", "UNTESTABLE"))


class Rejections(GoldenCase):
    def test_structure_free_schemas_fail_byte_accounting(self):
        for name in ("opaque", "soup_u1", "soup_u4", "soup_named_padding", "soup_wrapped",
                     "soup_substream", "soup_strings", "blob_stream_size", "blob_hidden_size",
                     "soup_sized_wrapper", "soup_until_eof", "blob_param_size"):
            with self.subTest(name):
                report = self.check(name, {"G2": "pass", "G3": "pass", "G4": "fail", "G5": "not_run"})
                self.assertEqual(report["verdict"], "REJECT")

    def test_undescribed_data_fails(self):
        report = self.check("header_only", {"G4": "fail"})
        self.assertIn("non-zero bytes are not described", detail(report, "G4"))
        self.assertEqual(report["verdict"], "REJECT")

    def test_overfit_to_training_values_fails_on_held_out_files(self):
        report = self.check("overfit", {"G2": "pass", "G3": "pass", "G4": "pass", "G5": "fail"})
        self.assertEqual(report["verdict"], "REJECT")

    def test_compile_error_is_a_rejection(self):
        report = self.check("broken", {"G1": "fail", "G2": "not_run"})
        self.assertEqual(report["verdict"], "REJECT")

    def test_runaway_schema_is_stopped(self):
        limits = Limits(seconds_per_file=5, memory_bytes=200 * 1024 * 1024)
        report = self.check("endless", {"G1": "pass", "G2": "fail"}, limits=limits)
        # Which limit stops it first depends on the machine: on Windows the 5 s limit, on Linux
        # (first run in CI, 2026-12-01) the 200 MB limit. Either way the reason names the limit.
        reason = detail(report, "G2")
        self.assertTrue("did not finish within 5s" in reason or "exceeded the limit of 200 MB" in reason, reason)
        # One runaway file settles it; the rest are not run.
        self.assertEqual(len(report["files"]["train"]), 1)
        self.assertEqual(report["verdict"], "REJECT")

    def test_a_failing_schema_learns_nothing_about_held_out_files(self):
        report = self.check("opaque", {"G5": "not_run"})
        self.assertEqual(report["files"]["heldout"], [])
        self.assertNotIn("rlq_1", detail(report, "G5"))


class KnownGaps(GoldenCase):
    def test_a_two_field_record_to_end_of_file_still_passes_byte_accounting(self):
        # It looks exactly like a real table of records. Only G6 can stop it.
        report = self.check("soup_pairs", {"G4": "pass", "G5": "pass", "G6": "not_run"})
        self.assertEqual(report["verdict"], "UNTESTABLE")

    def test_a_container_with_uninterpreted_regions_passes_every_check_but_is_not_accepted(self):
        # It locates every region correctly and says nothing about their contents.
        # Until the coverage cap (spec R2, 2026-12-01) this was ACCEPT, which was the known gap.
        # Every check still passes; the verdict is capped because one raw read covers most of each file.
        report = self.check("shallow_container", ALL_PASS)
        self.assertEqual(report["verdict"], "UNTESTABLE")
        self.assertEqual(report["coverage_cap"]["reason"], "low_structural_coverage")
        counts = report["heldout_totals"]["counts"]
        self.assertGreater(counts["bounded"], 0.9 * report["heldout_totals"]["bytes"])


class Untestable(GoldenCase):
    def test_no_held_out_files(self):
        report = self.check("truth", {"G5": "not_run"}, heldout=None)
        self.assertEqual(report["verdict"], "UNTESTABLE")

    def test_too_few_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copy(TRAIN / "rlq_001.rlq", tmp)
            report = self.check("truth", {"G2": "not_run"}, train=Path(tmp))
            self.assertEqual(report["verdict"], "UNTESTABLE")
            report = self.check("truth", {"G5": "not_run"}, heldout=Path(tmp))
            self.assertEqual(report["verdict"], "UNTESTABLE")

    def test_training_files_cannot_be_reused_as_held_out(self):
        self.check("truth", {"G5": "fail"}, heldout=TRAIN)


class Errors(GoldenCase):
    def test_missing_compiler_is_an_error_not_a_rejection(self):
        with mock.patch.dict(os.environ, {"NECRO_KSC_DIR": str(RLQ / "nowhere")}):
            report = self.check("truth", {"G1": "error"})
        self.assertEqual(report["verdict"], "ERROR")

    def test_exit_codes(self):
        def run(*args):
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                try:
                    return main(list(args))
                except SystemExit as exc:
                    return exc.code

        common = ("--train", str(TRAIN))
        self.assertEqual(run("verify", str(schema("opaque")), *common), 1)
        self.assertEqual(run("verify", str(schema("truth")), *common), 2)
        self.assertEqual(run("verify", str(RLQ / "missing.ksy"), *common), 3)
        self.assertEqual(run("verify", str(schema("truth"))), 3)


if __name__ == "__main__":
    unittest.main()
