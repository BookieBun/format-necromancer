---
inclusion: always
---

# Verification Integrity

## Core Principles

**Raw bytes are not structure.** A schema that reads most file bytes as unsized or unbounded raw data has not demonstrated understanding of the format. Report coverage honestly; never count opaque reads as described structure.

**Report what happened, not what might happen.** Every result in a verification report must come from the current run. Never simulate, estimate, or remember results from previous runs. If a check didn't run, report it as `NOT_RUN` with a reason.

**Name what failed.** Every failure, reason, or diagnostic must name the file where it occurred. If the field is known, name it. Users debug from specifics, not generalities.

**Held-out files stay held out.** Never open, read, or parse held-out files while proposing a schema. The gate opens them once after training stages pass. Held-out means held out.

**Test fixtures are immutable.** Never edit files under `tests/fixtures/`. They are the ground truth for regression tests. If a test needs different data, create a new fixture or use temporary files.

**Test changes are explicit.** Never silently weaken a test expectation. Document every change in a comment at the test site or in the commit message: what changed, why, and when.

**Heuristics are labeled.** Statistical measures like entropy are diagnostic hints, not proofs. Label them as "heuristic" so readers know their limits.

**Acceptance means consistency, never correctness.** An `ACCEPT` verdict means the schema is consistent with the samples and survives the layout changes tried. It does not mean the schema is correct, complete, or optimal. Fields that never vary cannot be validated. Document this in every report.

## Specific Rules

### Coverage and Verdicts

- When every check passes but most files have one raw read covering more than half the file, the verdict is `UNTESTABLE`, not `ACCEPT`.
- The gate declines to accept schemas that have not described structure, but does not reject them (they might be correct for a format that is mostly opaque payload).
- Report both the share of bytes interpreted (typed, magic, fixed) and the share read as raw data (bounded, unbounded).
- Within raw data, report how much is all-zero padding versus actual content.

### Perturbation

- Perturbation (G6) tests whether offsets are real by moving the regions they point to. If nothing moved, the verdict cannot be `ACCEPT`.
- Format-aware moves: adapt gap size to file alignment, recognize when samples never vary region order, and treat validation errors on pointer fields as declared placement rules, not failures.
- When a pointed offset lies inside another whole-file read, report `NOT_RUN`: those regions were never moved, so the test didn't happen.

### Error Messages

- **File and field**: "file.bin: Header.offset is 5000 but only 4096 bytes remain"
- **Not**: "offset out of range"

### Held-Out Files

- Schema proposals run on training files only. The agent tools (`necro.agent_tools`) must never expose held-out files.
- Held-out files are opened once by `necro session finish`, after the last schema is submitted.
- No path, name, size, or hash of a held-out file appears in training feedback.

### Testing

- Never edit existing test expectations without a dated comment explaining why.
- Example: `# Changed 2024-01-15: R2 coverage cap makes this UNTESTABLE instead of ACCEPT`
- If a fixture needs to change, that's a breaking change. Discuss it first.
