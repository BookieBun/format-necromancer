# Tasks: Verification Integrity

## Task 1: Coverage Reporting and Verdict Cap (R1, R2)

**Status**: Not started  
**Assigned**: Unassigned  
**Effort**: 2-3 days

### Scope
Implement structural coverage reporting and low-coverage verdict cap.

### Implementation Steps

1. **Add entropy calculation** (`necro/accounting.py`):
   - Function `shannon_entropy(data: bytes) -> float`
   - Handle empty data (return 0.0)
   - Use `collections.Counter` and `math.log2`

2. **Add raw field analysis** (`necro/accounting.py`):
   - Function `raw_field_analysis(records: list, data_paths: list) -> list`
   - Group reads by field where `kind in ("bounded", "unbounded")`
   - For each field:
     - Collect all byte ranges across all files
     - Read original file data at those offsets
     - Compute: total bytes, file share, zero share, entropy (labeled "heuristic")

3. **Add coverage summary** (`necro/gate.py`):
   - Function `_coverage_summary(records: list, paths: list) -> dict`
   - Aggregate byte class counts from `records[]["bytes"]["counts"]`
   - Compute structural share: `(magic + typed + fixed) / total`
   - Compute raw share: `(bounded + unbounded) / total`
   - Within raw bytes, compute zero share
   - Call `raw_field_analysis()` for field details
   - For each file, find largest non-zero raw read as share of file size

4. **Integrate into verify()** (`necro/gate.py`):
   - After `_observe()` returns records for train/heldout
   - Call `_coverage_summary()` for each set
   - Add `report["coverage"]` with `train` and `heldout` subsections

5. **Implement verdict cap** (`necro/gate.py`, `_finish()`):
   - After computing verdict, before final return
   - If verdict is `ACCEPT`, check coverage for both train and heldout
   - For each set: if more than half of files have `max_raw_share > 0.5`, cap to `UNTESTABLE`
   - Add `report["coverage_cap"]` with reason, file count, field name, set name
   - Keep all stage statuses as "pass"

### Unit Tests (new file: `tests/test_coverage.py`)

```python
def test_shannon_entropy_uniform_is_maximum():
    # Uniform distribution: 8 bits per byte
    data = bytes(range(256)) * 10
    assert 7.9 < shannon_entropy(data) < 8.0

def test_shannon_entropy_constant_is_zero():
    assert shannon_entropy(b"aaaa") == 0.0

def test_shannon_entropy_empty():
    assert shannon_entropy(b"") == 0.0

def test_raw_field_analysis_excludes_byte_arrays():
    # Test that u1 arrays are not included in raw fields

def test_coverage_summary_computes_shares():
    # Synthetic records with known byte class counts

def test_max_raw_read_excludes_all_zero():
    # Largest raw read should ignore zero-only reads
```

### Integration Tests (modify `tests/test_golden.py`)

```python
def test_opaque_schema_is_untestable_not_rejected(self):
    """Opaque schema now triggers coverage cap instead of failing G4.
    
    Changed 2024-XX-XX: R2 coverage cap. The schema reads all bytes
    (passes accounting), but provides no structure, so verdict is UNTESTABLE.
    """
    report = self.check("opaque", {"G1": "pass", "G2": "pass", "G3": "pass", "G4": "pass"})
    self.assertEqual(report["verdict"], "UNTESTABLE")
    self.assertIn("coverage_cap", report)
    self.assertEqual(report["coverage_cap"]["reason"], "low_structural_coverage")

def test_coverage_report_exists_for_true_schema(self):
    report = self.check("truth", ALL_PASS)
    self.assertIn("coverage", report)
    self.assertIn("train", report["coverage"])
    self.assertIn("heldout", report["coverage"])
    self.assertGreater(report["coverage"]["train"]["structural_share"], 0.1)

def test_raw_field_entropy_is_labeled_heuristic(self):
    report = self.check("shallow_container", ALL_PASS)
    for field in report["coverage"]["train"]["raw_fields"]:
        self.assertEqual(field["entropy_note"], "heuristic")
```

**Note**: The `opaque.ksy` schema currently fails G4 because it reads all bytes as unbounded. This may need investigation: if `size-eos: true` is considered bounded (which it should be in a sized context), then the test expectation is already correct for the coverage cap. If it currently fails G4, that's a separate issue to document.

### Acceptance

- [ ] All unit tests pass
- [ ] Integration tests pass with documented expectation changes
- [ ] True RLQ schema remains `ACCEPT`
- [ ] Opaque schema becomes `UNTESTABLE` (or stays `REJECT` if G4 still fails)
- [ ] Coverage report includes all required fields
- [ ] Entropy is labeled "heuristic"

---

## Task 2: Format-Aware Perturbation (R3)

**Status**: Not started  
**Assigned**: @other-developer  
**Effort**: 3-4 days

### Scope
Enhance G6 perturbation with region order variation detection, adaptive gap sizing, validation error handling, and straddled region checking.

### Implementation Steps

1. **Region order variation** (`necro/perturb.py`):
   - Function `regions_vary_in_order(traces, layout: Layout) -> bool`
   - For each file, build sequence of field names at pointed offsets
   - Return True if sequences differ across files
   - Modify `variants()` to yield `validation_only` flag for P2 when order doesn't vary
   - Modify `_perturbation()` to report but not fail validation-only moves

2. **Adaptive gap insertion** (`necro/perturb.py`, `variants()`):
   - Compute max power-of-2 gap (16 to 4096) that divides all pointed offsets
   - Use `max(16, computed_gap)` for P1
   - Ensure gap aligns with block size if blocks are used

3. **Validation error handling** (`necro/gate.py`, `_perturbation()`):
   - Function `_is_pointer_validation_error(error_msg: str, pointer_fields: set) -> bool`
   - Check for "ValidationError" or "validation" in message
   - Check if any pointer field name appears in error context
   - Track "not applicable" moves separately from failures
   - Report in notes how many files had non-applicable moves

4. **Straddled region early exit** (`necro/gate.py`, `_perturbation()`):
   - Check `straddled()` immediately after finding layout
   - If any file has straddled regions, return `NOT_RUN` with detailed explanation
   - Name the offset field and the containing read field
   - Ensure this check runs before attempting any moves

### Unit Tests (modify `tests/test_perturb.py`)

```python
def test_regions_vary_in_order_detects_variation():
    # Two traces with same regions, different orders
    # Result: True

def test_regions_vary_in_order_uniform_order():
    # Three traces with same region order
    # Result: False

def test_adaptive_gap_respects_alignment():
    # File with offsets at 0, 128, 256, 384
    # Gap should be 128, not 16

def test_validation_error_on_pointer_field():
    # Schema with validation on offset field
    # Move that violates it should be "not applicable"

def test_straddled_region_reports_both_fields():
    # Synthetic trace with pointer inside a read
    # Message should name both the pointer and the container
```

### Integration Tests (new cases in `tests/test_golden.py`)

```python
def test_p2_does_not_fail_when_order_is_uniform(self):
    """When samples show no order variation, P2 is informational."""
    # Need a test schema where regions are always in same order
    # P2 should be reported but G6 should still pass

def test_adaptive_gap_handles_large_alignment(self):
    """Gap size adapts to format alignment requirements."""
    # Test on pinfold fixture (block-aligned offsets)

def test_declared_placement_rule_does_not_fail_g6(self):
    """Validation errors on moved offsets indicate declared rules."""
    # Schema with validation: `valid: { min: 100, max: 1000 }` on offset
    # Moving outside that range triggers validation error
    # G6 should report "not applicable," not fail
```

### Acceptance

- [ ] Unit tests pass
- [ ] Integration tests pass
- [ ] RLQ fixtures still behave correctly
- [ ] Pinfold fixture (block offsets) uses appropriate gap size
- [ ] No correct schema is rejected due to uniform region order
- [ ] Validation errors on pointers are handled gracefully

---

## Task 3: Truthful Reporting Audit (R4)

**Status**: Not started  
**Assigned**: Unassigned  
**Effort**: 1 day

### Scope
Ensure all error messages name files and fields, label heuristics, and document any test changes.

### Implementation Steps

1. **Audit all error message construction**:
   - `necro/gate.py`: `_parse_problems()`, `_roundtrip_problems()`, `_byte_problems()`, `_perturbation()`
   - `necro/perturb.py`: `compare()`
   - `necro/accounting.py`: `summarise()`
   - `necro/worker.py`: `describe()`, `location()`

2. **Verify file naming**:
   - All messages in `_*_problems()` already include `record['name']`
   - Perturbation messages use `_label(path)` which includes parent folder
   - Worker errors include file name from `location()`

3. **Verify field naming**:
   - Byte accounting: "first at offset X" should include field if known
   - Perturbation: already includes field names in comparison messages
   - Parsing errors: include field from `location()` when available

4. **Label heuristics**:
   - Entropy already labeled in coverage report
   - Review any other statistical measures (none currently)

5. **Document test changes**:
   - Add comments to any modified test expectations (from Task 1)
   - Ensure commit messages explain changes (this document serves as that)

### Verification Checklist

- [ ] Every failure message includes file name
- [ ] Field names included where known
- [ ] Entropy labeled "heuristic"
- [ ] No estimated/simulated results in reports
- [ ] Test changes documented in test file or this spec
- [ ] Run full test suite: `python -m unittest discover -s tests -t .`

### Acceptance

- [ ] All existing tests pass (except documented changes)
- [ ] Spot-check: manually verify 5 random error messages include file name
- [ ] Code review confirms no simulated results

---

## Notes

- **Task 1** and **Task 3** are independent and can run in parallel
- **Task 2** is assigned to another developer and may proceed independently
- All tasks should merge in sequence: 1 → 3 → 2, to minimize conflicts
- Each task should include its own tests before merging
