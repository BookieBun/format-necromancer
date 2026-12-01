Read README.md, necro/gate.py, necro/perturb.py, necro/accounting.py, necro/worker.py and the tests in tests/ before writing anything. Do not change any file under necro/ or tests/ in this task.

Create these files.

1. `.kiro/specs/verification-integrity/requirements.md`, `design.md` and `tasks.md`: a spec, in Kiro's spec format with EARS acceptance criteria, for the following changes to the gate.

   R1 Structural coverage report. For training and held-out files separately, the report gives: the share of bytes read as typed values or fixed signatures; the share read as raw data; how much of the raw data is all-zero padding; for each field read as raw bytes (read_bytes, not arrays of one-byte numbers) its total bytes, share of file bytes, share of zero bytes and Shannon entropy in bits per byte, labelled as a heuristic; and for each file the largest single raw read that is not all zero, as a share of the file.

   R2 Verdict cap for low coverage. When every check passes but, in more than half of the files of a set, one raw read that is not all zero covers more than half of the file, the verdict is UNTESTABLE instead of ACCEPT. The report states why: how many files, which field, what share. The status of the six checks does not change. Reason: such a schema has not described the file's structure, but low coverage alone does not prove it wrong (a format can be mostly an opaque payload), so the gate declines to accept rather than rejects.

   R3 Format-aware perturbation (G6). (a) Reordering (P2) counts against a schema only when the samples themselves show pointed regions in different orders; a region's identity is the field of the first read at its start. Otherwise the P2 outcome is reported but does not fail the check. (b) The gap inserted by P1 is the larger of 16 and the largest power of two (at most 4096) that divides every pointed offset in that file. (c) When a moved file fails to parse with a Kaitai validation error raised while reading a pointer field, the schema has declared a placement rule: that move is reported as not applicable for that file, not as a failure. (d) When any pointed offset lies strictly inside another read of the whole file in any file, G6 is NOT_RUN with an explanation naming the offset and the read, unless a failure was already found, because those regions were never moved.

   R4 Truthful reporting. Every reason the gate gives names the file and, where known, the field. Nothing in a report is estimated or simulated; heuristics are labelled. No existing test expectation is weakened without the change and its reason being written in the test.

   tasks.md: one task for R1 and R2 together (with unit tests and integration tests on tests/fixtures/rlq: the true schema must stay ACCEPT; a schema whose single raw block covers most of every file must become UNTESTABLE), one task for R3, one for R4. Mark the R3 task as assigned to another developer.

2. `.kiro/steering/verification-integrity.md` with front matter `inclusion: always`. Short, enforceable rules for anyone changing this project: never count raw or opaque bytes as described structure; never report a simulated, estimated or remembered result as a test result; report every failure with its file and field; never open or read held-out files while proposing a schema; never edit files under tests/fixtures; never weaken a test expectation silently; label heuristics as heuristics; an ACCEPT verdict means consistent with the samples and the layout changes tried, never correct.

3. `.kiro/hooks/verify-schema-on-save.json`: a hook (schema version v1) with trigger `PostFileSave`, matcher `\.ksy$`, a command action `python tools/verify_saved_schema.py`, and a timeout of 900 seconds.

4. `tools/verify_saved_schema.py`: reads the hook's JSON event from standard input. The field that holds the saved file's path is not documented, so search every string value in the JSON for one ending in `.ksy`. Decide the samples from the path: under `tests/fixtures/<name>/`, that fixture's `train` and `heldout` folders; under `sessions/<name>/`, that session's `train` folder only (never its held-out files); anywhere else, print one line saying no samples are known for it. Run `python -m necro verify <schema> --train ... [--heldout ...]` from the repository root and print its output. Always exit 0 so a failing schema never blocks a save. Standard library only.

When done, list the files you created. Do not run long test suites in this task.
