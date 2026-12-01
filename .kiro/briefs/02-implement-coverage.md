Implement Task 1 of the spec in .kiro/specs/verification-integrity (R1 structural coverage report and R2 verdict cap), with one addition.

Addition, R1b, found in a real agent run: the agent read each section of a file as an array of 4-byte numbers repeated to the end of the section. The gate counted those bytes as typed, so the schema looked like it described half the file while describing nothing about its contents. Rule: a single primitive value repeated to the end of a sized region (a repeat-eos loop, or a repeat-until that tests the stream position) counts as raw data, not typed, whatever its width. Arrays whose count comes from a parsed field stay typed. First add R1b to requirements.md, design.md and tasks.md, then implement.

That schema is in sessions/kiro-rlq-3/attempts/03/schema.ksy. The sessions folder is not part of the repository, so copy its text into the test as a string. Under the new rules it must not be ACCEPT on tests/fixtures/rlq.

Scope: change only necro/gate.py, necro/accounting.py, necro/worker.py, necro/__main__.py (show the coverage report in the command-line output) and tests. Do not change necro/session.py, necro/perturb.py, necro/app.py, app/ or anything under tests/fixtures.

Required outcomes, each covered by a test:
- On tests/fixtures/rlq the true schema (schemas/truth.ksy) stays ACCEPT, and rep1 and rep3 keep their current verdicts.
- tests/fixtures/pinfold/truth.ksy keeps its current verdict, and so does tests/fixtures/gloomspire/truth.ksy.
- The run-3 schema above is not ACCEPT.
- The report states, for training and held-out files separately, the typed share, raw share, all-zero padding within raw, the per-field raw table with entropy labelled as a heuristic, and the largest single raw read per file.

If an existing test expectation must change, change it explicitly with a comment saying what changed and why. Run these and fix what fails: python -m unittest tests.test_coverage tests.test_golden tests.test_accounting tests.test_messages tests.test_blocks. Report the exact test output at the end, including failures, and list every file you changed.
