# Verification Integrity

## Overview

Enhancements to the Format Necromancer verification gate to improve structural coverage reporting, verdict accuracy, format-aware perturbation testing, and reporting transparency.

## Background

The gate currently accepts schemas that leave most file bytes as raw data, making it difficult to judge whether a schema has actually described the format's structure. Perturbation testing (G6) also applies uniform transformations that may not reflect a format's actual constraints, and error messages sometimes lack the detail needed to diagnose failures.

## Requirements

### R1: Structural coverage report

**WHEN** the gate completes verification for any set of files,  
**THEN** the report SHALL include, for training and held-out files separately:

- The share of bytes read as typed values or fixed signatures (magic, typed, fixed classes)
- The share of bytes read as raw data (bounded, unbounded classes)
- For the raw data share, what portion consists of all-zero padding
- For each field read as raw bytes (`read_bytes` method, excluding arrays of one-byte numbers):
  - Total bytes read across all files
  - Share of total file bytes
  - Share of zero bytes within that field
  - Shannon entropy in bits per byte, labeled as "heuristic"
- For each file, the largest single raw read that is not all zero, as a share of that file's size

#### R1b: Repeat-eos detection

**WHEN** a field is read as a single primitive value repeated to the end of a sized region (a repeat-eos loop, or a repeat-until that tests the stream position),  
**THEN** those bytes SHALL count as raw data, not typed, whatever the width of the primitive.

**WHEN** an array's count comes from a parsed field (repeat-expr),  
**THEN** those bytes SHALL remain typed.

This prevents schemas that read sections as arrays of multi-byte numbers (e.g., u4 repeated to end-of-stream) from appearing to describe structure when they describe nothing about the contents.

### R2: Verdict cap for low coverage

**WHEN** every check passes (all stages return "pass"),  
**AND** in more than half of the files in a set (training or held-out), one raw read that is not all zero covers more than half of the file,  
**THEN** the verdict SHALL be `UNTESTABLE` instead of `ACCEPT`.

**WHEN** this verdict cap is applied,  
**THEN** the report SHALL state the reason: how many files triggered the cap, which field caused it, and what share of those files it covered.

**AND** the status of the six checks (G1-G6) SHALL remain unchanged (all marked "pass").

### R3: Format-aware perturbation (G6)

#### R3a: Reordering validation

**WHEN** perturbation stage P2 (region reordering) is applied,  
**AND** the samples do not show pointed regions in different orders,  
**THEN** the P2 outcome SHALL be reported but SHALL NOT cause the check to fail.

Region identity is determined by the field of the first read at the region's start.

**WHEN** the samples do show pointed regions in different orders,  
**AND** P2 fails,  
**THEN** the check SHALL fail as before.

#### R3b: Adaptive gap insertion

**WHEN** perturbation stage P1 (gap insertion) is applied to a file,  
**THEN** the gap size SHALL be the larger of:
- 16 bytes
- The largest power of two (at most 4096) that divides every pointed offset in that file

#### R3c: Declared placement rules

**WHEN** a moved file fails to parse,  
**AND** the parse failure is a Kaitai validation error,  
**AND** the validation error is raised while reading a pointer field,  
**THEN** that move SHALL be reported as "not applicable" for that file, not as a failure.

This indicates the schema has declared a placement rule that the perturbation violates.

#### R3d: Straddled regions

**WHEN** any pointed offset lies strictly inside another read of the whole file in any file,  
**AND** no other failure has been found,  
**THEN** G6 SHALL return `NOT_RUN` with an explanation naming the offset field and the read.

The explanation SHALL state that those regions were never moved because moving them would cut the containing read.

### R4: Truthful reporting

**WHEN** the gate reports any failure, reason, or diagnostic message,  
**THEN** the message SHALL name the specific file where the condition occurred.

**WHEN** the gate knows the field involved,  
**THEN** the message SHALL name that field.

**WHEN** a report includes heuristic measurements (such as entropy),  
**THEN** those measurements SHALL be labeled as "heuristic" or similar qualifier.

**AND** nothing in a report SHALL be estimated, simulated, or remembered from a previous run; every reported result SHALL come from the current verification run.

**AND** no test expectation SHALL be weakened without documenting the change and its reason in the test file or commit message.

## Acceptance Criteria

### AC1: Coverage reporting (R1)

**WHEN** verifying the true RLQ schema with training and held-out files,  
**THEN** the JSON report SHALL contain a `coverage` or `structural_summary` section (or similar) with:
- `train` and `heldout` subsections
- Byte counts and percentages for typed/fixed vs. raw data
- Zero padding percentage within raw data
- A list of raw byte fields with size, share, zero share, and entropy (labeled "heuristic")
- Per-file maximum raw read proportions

### AC2: Low coverage verdict cap (R2)

**WHEN** verifying a schema where `opaque.ksy` or a similar schema reads most of each file as a single raw field,  
**AND** all six checks pass,  
**THEN** the verdict SHALL be `UNTESTABLE`.

**AND** the report SHALL explain which field caused the cap and how many files were affected.

**WHEN** verifying the true RLQ schema,  
**THEN** the verdict SHALL remain `ACCEPT` (high coverage).

### AC3: Format-aware perturbation (R3)

**WHEN** verifying a schema on samples where pointed regions never change order,  
**AND** P2 reordering is attempted,  
**THEN** P2 SHALL be reported but SHALL NOT cause G6 to fail.

**WHEN** verifying a file where pointed offsets are aligned to 128 bytes,  
**THEN** P1 SHALL insert a 128-byte gap (not 16).

**WHEN** a moved file triggers a validation error on a pointer field,  
**THEN** that file SHALL be reported as "not applicable," not as a failure.

**WHEN** a pointed offset falls inside a whole-file read,  
**THEN** G6 SHALL return `NOT_RUN` with the offset field and containing read field named.

### AC4: Truthful reporting (R4)

**WHEN** any failure is reported,  
**THEN** the report SHALL name the file.

**WHEN** a field is known,  
**THEN** the report SHALL name the field.

**WHEN** entropy is reported,  
**THEN** it SHALL be labeled "heuristic."

**AND** all tests SHALL pass with their expectations unchanged or explicitly documented if changed.

## Non-Goals

- Inferring correctness from coverage metrics
- Rejecting low-coverage schemas (verdict cap uses `UNTESTABLE`, not `REJECT`)
- Detecting all possible misinterpretations (such as signed vs. unsigned)
- Handling formats with non-power-of-two block sizes
- Supporting offsets relative to positions other than file start

## Notes

The verdict cap (R2) acknowledges that a schema leaving most file bytes uninterpreted has not demonstrated structural understanding, but cannot be proven wrong from that alone. The gate declines to accept rather than rejects.

Format-aware perturbation (R3) reduces false rejections of correct schemas when the samples' actual structure doesn't require the full flexibility the gate tests for.
