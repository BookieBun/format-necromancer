# Design: Verification Integrity

## Architecture

This design enhances three existing modules and adds new reporting structures without changing the core verification flow.

### Modified Components

1. **necro/gate.py**: Adds coverage analysis and verdict capping
2. **necro/perturb.py**: Implements format-aware perturbation logic
3. **necro/accounting.py**: Adds raw byte field analysis and entropy calculation

### Data Flow

```
verify() -> _observe() -> worker.py (accounting) -> report with traces
         -> _finish() -> coverage_summary() -> verdict decision
         -> _perturbation() -> enhanced move logic -> detailed failure reasons
```

## R1: Structural Coverage Report

### Implementation Location
Add to `necro/gate.py` and `necro/accounting.py`.

### New Functions

**`coverage_summary(records: list, data_files: list) -> dict`** in `gate.py`:
- Aggregates byte class counts from records
- Computes shares: `(typed + magic + fixed) / total`, `(bounded + unbounded) / total`
- Identifies zero bytes within bounded/unbounded regions using original file data
- Calls `raw_field_analysis()` for detailed per-field statistics

**`raw_field_analysis(records: list, data_files: list) -> list`** in `accounting.py`:
- Groups reads by field where `method == "read_bytes"` OR `kind in ("bounded", "unbounded")`
- Excludes array reads of `u1` or `s1` (single-byte number arrays)
- For each field:
  - Total bytes: sum of `(end - start)` across all reads
  - Share: `total_bytes / sum_of_all_file_sizes`
  - Zero share: count zero bytes in original files at those offsets
  - Entropy: Shannon entropy in bits per byte (labeled "heuristic")

**`shannon_entropy(data: bytes) -> float`**:
```python
from collections import Counter
import math

def shannon_entropy(data: bytes) -> float:
    if not data:
        return 0.0
    counts = Counter(data)
    total = len(data)
    return -sum((count / total) * math.log2(count / total) for count in counts.values())
```

**`max_raw_read_share(record: dict, file_data: bytes) -> float`** in `gate.py`:
- Finds the largest single bounded or unbounded read that contains at least one non-zero byte
- Returns `size / file_size`

### Report Structure
```json
{
  "coverage": {
    "train": {
      "total_bytes": 100000,
      "structural_bytes": 25000,
      "structural_share": 0.25,
      "raw_bytes": 75000,
      "raw_share": 0.75,
      "raw_zero_bytes": 50000,
      "raw_zero_share": 0.667,
      "raw_fields": [
        {
          "field": "Header.payload",
          "total_bytes": 60000,
          "file_share": 0.6,
          "zero_share": 0.8,
          "entropy_bpb": 2.3,
          "entropy_note": "heuristic"
        }
      ],
      "files": [
        {"name": "file1.bin", "max_raw_share": 0.95},
        {"name": "file2.bin", "max_raw_share": 0.42}
      ]
    },
    "heldout": { /* same structure */ }
  }
}
```

## R2: Verdict Cap for Low Coverage

### Implementation Location
Modify `_finish()` in `necro/gate.py`.

### Logic
After computing the verdict but before returning:

```python
def _finish(report):
    # existing verdict logic
    if verdict == "ACCEPT":
        for set_name in ("train", "heldout"):
            cov = report.get("coverage", {}).get(set_name)
            if not cov:
                continue
            files_over_half = [
                f for f in cov["files"] 
                if f["max_raw_share"] > 0.5
            ]
            if len(files_over_half) > len(cov["files"]) / 2:
                verdict = "UNTESTABLE"
                field = cov["raw_fields"][0]["field"]  # largest field
                report["coverage_cap"] = {
                    "reason": "low_structural_coverage",
                    "files_affected": len(files_over_half),
                    "total_files": len(cov["files"]),
                    "field": field,
                    "set": set_name
                }
                break
    report["verdict"] = verdict
    return report
```

The six stage statuses remain "pass"; only the verdict changes.

## R3: Format-Aware Perturbation

### R3a: Reordering Validation

**Implementation Location**: `necro/perturb.py`, `_perturbation()` in `gate.py`

**New Function**: `regions_vary_in_order(traces, layout: Layout) -> bool`
```python
def regions_vary_in_order(traces, layout: Layout) -> bool:
    """Do pointed regions appear in different orders across files?"""
    region_sequences = []
    for index, trace in enumerate(traces):
        pointed = sorted(layout.pointed(trace, index))
        # Map each offset to the field of the first read at that position
        sequence = []
        for offset in pointed:
            for read in trace["reads"]:
                if read["start"] == offset and read["root"]:
                    sequence.append(read["field"])
                    break
        region_sequences.append(tuple(sequence))
    return len(set(region_sequences)) > 1
```

Modify `variants()` to yield a flag indicating whether the move is validation-only:
```python
def variants(data: bytes, trace, layout: Layout, index: int):
    # ... existing code ...
    varies = regions_vary_in_order([trace], layout)  # pass context
    for name, operator in operators:
        # ... existing code ...
        validation_only = name.startswith("P2") and not varies
        yield name, bytes(out), expected, validation_only
```

Modify `_perturbation()` to handle validation-only moves:
```python
def _perturbation(...):
    # ... existing code ...
    for operator, changed, expected, validation_only in perturb.variants(...):
        # ... run parse and compare ...
        if difference:
            if not validation_only:
                problems.append(f"{_label(path)}, {operator}: {difference}")
            else:
                notes.append(f"{operator}: would reorder but samples show no order variation ({_label(path)})")
```

### R3b: Adaptive Gap Insertion

**Implementation Location**: `necro/perturb.py`

Modify `variants()`:
```python
def variants(data: bytes, trace, layout: Layout, index: int):
    points = movable_points(trace, layout, index)
    operators = []
    if points:
        # Find largest power of 2 (up to 4096) that divides all points
        max_gap = 16
        for power in range(5, 13):  # 32, 64, ..., 4096
            candidate = 1 << power
            if all(p % candidate == 0 for p in points):
                max_gap = candidate
            else:
                break
        gap = max(16, max_gap)
        operators.append(("P1 insert gaps", lambda d, p: insert_gaps(d, p, gap)))
    # ... rest unchanged
```

### R3c: Declared Placement Rules

**Implementation Location**: `necro/gate.py`, `_perturbation()`

Enhance error handling:
```python
def _perturbation(...):
    not_applicable = {}  # operator -> set of files
    for number, (path, trace) in enumerate(zip(paths, traces)):
        for operator, changed, expected, validation_only in perturb.variants(...):
            # ... existing code ...
            if not result["parse"]["ok"]:
                error_msg = result["parse"]["error"]
                # Check if it's a validation error on a pointer field
                if _is_pointer_validation_error(error_msg, layout.pointers):
                    not_applicable.setdefault(operator, set()).add(path)
                    continue  # Don't count as a problem
                difference = f"no longer parses: {error_msg}"
            # ... rest unchanged

def _is_pointer_validation_error(error_msg: str, pointer_fields: set) -> bool:
    """Is this a Kaitai validation error raised while reading a pointer field?"""
    if "ValidationError" not in error_msg and "validation" not in error_msg.lower():
        return False
    # Check if any pointer field name appears in the error context
    for field in pointer_fields:
        if field in error_msg:
            return True
    return False
```

Add to notes:
```python
for operator, paths_set in not_applicable.items():
    notes.append(f"{operator}: not applicable to {len(paths_set)} files (validation error on pointer field)")
```

### R3d: Straddled Regions

**Implementation Location**: Already exists as `straddled()` in `perturb.py`

Modify `_perturbation()` to call it earlier and handle the result explicitly:
```python
def _perturbation(...):
    layout = perturb.find_layout(traces)
    if not layout.pointers:
        return NOT_RUN, [...]
    
    # Check for straddled regions before attempting moves
    for number, trace in enumerate(traces):
        inside = perturb.straddled(trace, layout, number)
        if inside:
            point, read = inside[0]
            return NOT_RUN, [
                f"pointer fields: {', '.join(sorted(layout.pointers))}",
                "every offset found points inside a single read of the file, so moving that region would "
                f"also cut the read, and nothing was moved (first: {_label(paths[number])} offset field "
                f"{point} is inside {read['field']}, bytes {read['start']} to {read['end']})"
            ]
    
    # ... continue with moves ...
```

## R4: Truthful Reporting

### Implementation Location
Review all error message construction in `gate.py`, `perturb.py`, `accounting.py`, and `worker.py`.

### Changes Required

1. **File naming**: Already present in most messages via `{record['name']}` and `{path.name}`
2. **Field naming**: Already present in most messages; ensure consistency
3. **Heuristic labeling**: Add `"entropy_note": "heuristic"` to entropy fields
4. **No simulation**: Audit existing code (already compliant; all results come from actual execution)

### Test Documentation
Any test expectation changes must include a comment explaining why:
```python
def test_something(self):
    # Expectation changed from ACCEPT to UNTESTABLE due to R2 coverage cap (2024-01-15)
    self.assertEqual(report["verdict"], "UNTESTABLE")
```

## Error Handling

All new code paths that read files or compute statistics must handle:
- Empty files: return zero or empty structures, don't crash
- Missing trace data: skip that file in aggregation
- Division by zero: use 0.0 for shares when denominator is zero

## Testing Strategy

### Unit Tests (new)
- `test_coverage_summary()`: coverage metrics on synthetic traces
- `test_shannon_entropy()`: entropy calculation correctness
- `test_regions_vary_in_order()`: order variation detection
- `test_adaptive_gap()`: gap size selection
- `test_pointer_validation_error()`: error message parsing

### Integration Tests (modified existing)
- `test_sound_schemas_are_accepted()`: ensure true schemas still pass
- `test_opaque_verdict()`: opaque schema now `UNTESTABLE` instead of `REJECT` (G4)
  - **Document this change**: the schema now passes G4 (no unbounded), but coverage cap triggers
- `test_shallow_container()`: still `ACCEPT`, now with coverage report
- `test_perturbation_with_uniform_order()`: P2 reported but doesn't fail

## Performance Impact

- Coverage analysis: O(n × m) where n = files, m = average reads per file
- Entropy calculation: O(total_bytes) for raw fields only
- Reordering variation check: O(n × p) where p = average pointers per file

Expected overhead: < 5% of total verification time (dominated by parsing and perturbation).

## Backward Compatibility

### Breaking Changes
1. Report structure: adds `coverage` section (additive, no breaking change)
2. Verdict changes: some schemas may change from `ACCEPT` to `UNTESTABLE` (R2)
   - Only affects schemas with low coverage, which arguably should not have been accepted

### Non-Breaking Changes
- G6 behavior refined but existing accepted schemas should remain accepted
- Error messages enhanced with more detail

## Security Considerations

- Shannon entropy calculation on large fields: bounded by file size limits already in place
- No new file I/O beyond existing verification flow
- All file data already read; no new external data sources
