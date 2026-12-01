"""The acceptance gate: ordered stages, one verdict.

ACCEPT      every stage passed
REJECT      at least one stage failed
UNTESTABLE  nothing failed, but at least one stage could not be run
ERROR       the gate itself or its tools failed; says nothing about the schema

ACCEPT therefore requires the perturbation stage to have moved something and found
the meaning unchanged. A schema that gives it nothing to move is UNTESTABLE.
"""

import hashlib
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import perturb
from .accounting import raw_field_analysis
from .limits import run_worker
from .toolchain import SchemaError, ToolchainError, compile_schema, runtime_path

PASS, FAIL, NOT_RUN, ERROR = "pass", "fail", "not_run", "error"
MIN_TRAIN = 2
MIN_HELDOUT = 3
WORKER = str(Path(__file__).resolve().parent / "worker.py")

STAGES = (
    ("G1", "compile"),
    ("G2", "parse training files"),
    ("G3", "byte-exact round trip"),
    ("G4", "byte accounting"),
    ("G5", "held-out files"),
    ("G6", "layout perturbation"),
)

LIMITATIONS = (
    "A schema that passes has passed these checks; that does not make it correct.",
    "Fields whose values never vary across the samples cannot be told apart from their neighbours.",
    "A schema that locates every region but leaves their contents as sized raw bytes passes every check; it is not "
    "accepted only when one raw read covers more than half of most files. Smaller raw regions are listed, not judged.",
    "Perturbation assumes offsets counted from the start of the file. It assumes padding is allowed unless the "
    "schema states otherwise with a valid rule or a size that ends where the next region starts; it holds region "
    "order against a schema only when the samples show more than one order. A format that forbids padding without "
    "either sign is still rejected wrongly.",
    "Perturbed files keep their old checksums.",
    "Checksums are read as plain numbers and are not verified.",
    "Time and memory limits are not a security sandbox; only verify schemas you are willing to execute.",
)


@dataclass(frozen=True)
class Limits:
    seconds_per_file: float = 30.0
    memory_bytes: int = 512 * 1024 * 1024
    compile_seconds: float = 60.0


class _EngineFailure(Exception):
    pass


def list_samples(directory) -> list:
    path = Path(directory)
    if not path.is_dir():
        raise _EngineFailure(f"sample directory not found: {path}")
    return sorted(p for p in path.iterdir() if p.is_file() and not p.name.startswith("."))


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _observe(module: Path, files, limits: Limits, tick=None) -> list:
    records = []
    files = list(files)
    for path in files:
        job = {"module": str(module), "runtime": str(runtime_path()), "file": str(path.resolve())}
        result, failure = run_worker(WORKER, job, limits.seconds_per_file, limits.memory_bytes)
        if result is not None and result.get("engine_error"):
            raise _EngineFailure(f"{path.name}: {result['engine_error']}")
        if result is not None and result.get("resource"):
            failure = result["resource"]
        if failure:
            result = {"parse": {"ok": False, "error": failure},
                      "roundtrip": {"ok": False, "error": "not attempted: parse failed"}}
        records.append({"name": path.name, "sha256": _digest(path), **result})
        if tick is not None:
            tick(len(records), len(files))
        if failure:
            break  # a schema that hangs or exhausts memory is settled; do not repeat it per file
    return records


def _parse_problems(records):
    return [f"{r['name']}: {r['parse']['error']}" for r in records if not r["parse"]["ok"]]


def _roundtrip_problems(records):
    return [f"{r['name']}: {r['roundtrip']['error']}" for r in records
            if r["parse"]["ok"] and not r["roundtrip"]["ok"]]


def _byte_problems(records):
    problems = []
    for record in records:
        summary = record.get("bytes")
        if summary is None:
            continue
        unbounded = summary["counts"]["unbounded"]
        if unbounded:
            problems.append(
                f"{record['name']}: {unbounded} of {summary['size']} bytes are covered only by data with no "
                f"parsed boundary (raw or repeated to the end), first at offset {summary['first_unbounded']}"
            )
        if summary["undeclared_nonzero"]:
            problems.append(
                f"{record['name']}: {summary['undeclared_nonzero']} non-zero bytes are not described, "
                f"first at offset {summary['first_undeclared_nonzero']}"
            )
    return problems


def _totals(records):
    totals = {}
    size = 0
    for record in records:
        summary = record.get("bytes")
        if summary is None:
            continue
        size += summary["size"]
        for name, count in summary["counts"].items():
            totals[name] = totals.get(name, 0) + count
    return {"bytes": size, "counts": totals}


def _fields(records, limit=300):
    """Each field the parser read in the training files: how it was read and how many bytes."""
    found = {}
    for record in records:
        for read in (record.get("trace") or {}).get("reads", []):
            if read["container"]:
                continue
            item = found.setdefault(read["field"], {"field": read["field"], "reads": 0, "bytes": 0,
                                                    "kinds": {}, "methods": {}})
            item["reads"] += 1
            item["bytes"] += read["end"] - read["start"]
            item["kinds"][read["kind"]] = item["kinds"].get(read["kind"], 0) + 1
            method = read["method"][5:] if read["method"].startswith("read_") else read["method"]
            item["methods"][method] = item["methods"].get(method, 0) + 1
    rows = sorted(found.values(), key=lambda item: (-item["bytes"], item["field"]))
    for row in rows:
        row["kind"] = max(row.pop("kinds").items(), key=lambda pair: pair[1])[0]
        row["read_as"] = max(row.pop("methods").items(), key=lambda pair: pair[1])[0]
    return {"count": len(rows), "rows": rows[:limit]}


def _coverage_summary(records: list, paths: list) -> dict:
    """Compute structural coverage metrics for a set of files."""
    if not records:
        return {}
    
    # Read all file data once
    file_data_cache = {}
    for path in paths:
        file_data_cache[str(Path(path))] = Path(path).read_bytes()
    
    # Aggregate byte class counts
    total_bytes = 0
    structural_bytes = 0  # magic + typed + fixed
    raw_bytes = 0  # bounded + unbounded
    raw_zero_bytes = 0
    
    for record in records:
        summary = record.get("bytes")
        if summary is None:
            continue
        
        total_bytes += summary["size"]
        structural_bytes += (
            summary["counts"].get("magic", 0) +
            summary["counts"].get("typed", 0) +
            summary["counts"].get("fixed", 0)
        )
        raw_bytes += (
            summary["counts"].get("bounded", 0) +
            summary["counts"].get("unbounded", 0)
        )
    
    # Compute zero bytes within raw data
    for record, path in zip(records, paths):
        trace = record.get("trace")
        if trace is None:
            continue
        
        file_data = file_data_cache.get(str(Path(path)))
        if file_data is None:
            continue
        
        for read in trace.get("reads", []):
            if read["kind"] in ("bounded", "unbounded") and not read["container"]:
                start, end = read["start"], read["end"]
                if start < len(file_data) and end <= len(file_data):
                    chunk = file_data[start:end]
                    raw_zero_bytes += chunk.count(0)
    
    # Raw field analysis
    raw_fields = raw_field_analysis(records, paths)
    
    # Per-file max raw read share
    files_info = []
    for record, path in zip(records, paths):
        trace = record.get("trace")
        if trace is None:
            continue
        
        file_data = file_data_cache.get(str(Path(path)))
        if file_data is None:
            continue
        
        file_size = len(file_data)
        max_raw_share = 0.0
        
        for read in trace.get("reads", []):
            if read["kind"] in ("bounded", "unbounded") and not read["container"]:
                start, end = read["start"], read["end"]
                size = end - start
                # Only consider non-zero raw reads
                if start < len(file_data) and end <= len(file_data) and size > 0:
                    chunk = file_data[start:end]
                    if any(chunk):  # has at least one non-zero byte
                        share = size / file_size if file_size > 0 else 0.0
                        max_raw_share = max(max_raw_share, share)
        
        files_info.append({
            "name": Path(path).name,
            "max_raw_share": max_raw_share
        })
    
    return {
        "total_bytes": total_bytes,
        "structural_bytes": structural_bytes,
        "structural_share": structural_bytes / total_bytes if total_bytes > 0 else 0.0,
        "raw_bytes": raw_bytes,
        "raw_share": raw_bytes / total_bytes if total_bytes > 0 else 0.0,
        "raw_zero_bytes": raw_zero_bytes,
        "raw_zero_share": raw_zero_bytes / raw_bytes if raw_bytes > 0 else 0.0,
        "raw_fields": raw_fields,
        "files": files_info
    }



def _label(path: Path) -> str:
    """Training and held-out folders may use the same file names."""
    return f"{path.parent.name}/{path.name}"


def _perturbation(module: Path, paths, records, work: Path, limits: Limits, tick=None):
    """Return (status, notes) for stage G6."""
    traces = [r["trace"] for r in records]
    layout = perturb.find_layout(traces)
    if not layout.pointers:
        return NOT_RUN, ["no integer field consistently points at a region, so there is nothing to move"]

    evidence = perturb.order_evidence(traces, layout)
    magic = {read["field"] for trace in traces for read in trace["reads"] if read["kind"] == "magic"}
    problems, declared, absorbed, unordered = [], [], [], []
    applied = {}
    for number, (path, trace) in enumerate(zip(paths, traces)):
        data = path.read_bytes()
        gap = perturb.gap_for(perturb.movable_points(trace, layout, number), layout, number)
        for operator, changed, expected in perturb.variants(data, trace, layout, number):
            target = work / f"moved_{number}"
            target.write_bytes(changed)
            result = _observe(module, [target], limits)[0]
            applied.setdefault(operator, set()).add(path)
            where = f"{_label(path)}, {operator}"
            if not result["parse"]["ok"]:
                error = result["parse"]["error"] or ""
                difference = f"no longer parses: {error}"
                rule = re.search(r"\(while checking (\S+)\)$", error)
                if rule and error.startswith("Validation") and rule.group(1) not in magic:
                    # The schema's own `valid` rule refuses the move: it states where regions must be.
                    declared.append(f"{where}: {difference}")
                    continue
            elif not result["roundtrip"]["ok"]:
                difference = f"no longer round-trips: {result['roundtrip']['error']}"
            else:
                difference = perturb.compare(trace, result["trace"], expected)
                if difference and operator.startswith("P1") and perturb.absorbed_padding(
                        trace, result["trace"], data, changed, gap, expected, layout.pointed(trace, number)):
                    absorbed.append(f"{where}: {difference}")
                    continue
            if difference and operator.startswith("P2") and evidence is None:
                unordered.append(f"{where}: {difference}")
                continue
            if difference:
                problems.append(f"{where}: {difference}")
        if tick is not None:
            tick(number + 1, len(paths))

    if problems:
        if evidence is not None and any(", P2 " in problem for problem in problems):
            number, why = evidence
            problems.append(f"the samples show regions in more than one order ({_label(paths[number])}: {why})")
        return FAIL, problems
    notes = [f"pointer fields: {', '.join(sorted(layout.pointers))}"]
    caveats = []
    if declared:
        caveats.append("the schema declares where regions must be with a `valid` rule, and moving them breaks "
                       f"it, so their placement could not be tested ({len(declared)} moves; first: {declared[0]})")
    if absorbed:
        caveats.append("the inserted padding became part of the region before it, as when a size is where the "
                       "next region starts; the format may forbid padding, so this is not held against the "
                       f"schema, and those moves test nothing ({len(absorbed)} moves; first: {absorbed[0]})")
    if unordered:
        caveats.append("the schema depends on the order of the regions, and the samples never show regions in "
                       "another order, so the format may require it; not held against the schema "
                       f"({len(unordered)} moves; first: {unordered[0]})")
    if layout.scaled:
        sizes = sorted(set(layout.blocks))
        notes.append(f"counted in blocks ({', '.join(map(str, sizes))} bytes): {', '.join(sorted(layout.scaled))}")
    notes += [f"{operator}: moved regions in {len(names)} files with identical values"
              for operator, names in sorted(applied.items())]
    if caveats:
        return NOT_RUN, notes + caveats
    moved = set().union(*applied.values()) if applied else set()
    for number, trace in enumerate(traces):
        inside = perturb.straddled(trace, layout, number)
        if inside:
            point, read = inside[0]
            start = ("every offset found points inside a single read of the file, so moving that region would "
                     "also cut the read, and nothing was moved") if not moved else (
                     "a pointed region could not be moved, because its offset falls inside a single read of "
                     "the file, so its placement was never tested")
            return NOT_RUN, notes + [
                f"{start} (first: {_label(paths[number])} offset {point} "
                f"is inside {read['field']}, bytes {read['start']} to {read['end']})"
            ]
    if len(moved) < perturb.MIN_FILES:
        return NOT_RUN, notes + [f"need at least {perturb.MIN_FILES} files with something to move, got {len(moved)}"]
    unpointed = perturb.unpointed_regions(traces, layout)
    if unpointed:
        number, offset = unpointed[0]
        return NOT_RUN, notes + [
            "some sized regions start where no pointer leads, so their placement was never tested "
            f"(first: {_label(paths[number])} offset {offset})"
        ]
    prefix = perturb.unexplained_prefix(traces, layout)
    if prefix:
        return NOT_RUN, notes + [
            "more than a fixed header and block padding comes before the first pointed region, so some "
            f"content is placed without a pointer and was never moved (first: {_label(paths[prefix[0]])})"
        ]
    return PASS, notes


def verify(schema, train_dir, heldout_dir=None, limits: Limits = Limits(), progress=None) -> dict:
    """Run every stage that can run and return a report.

    Held-out files are opened only after the training stages pass, so a failing
    schema learns nothing about them.

    `progress`, if given, is called with a dict each time a stage starts, finishes a
    file, or settles: {"stage", "status", "detail", and "done"/"total" while running}.
    """
    stages = {key: {"id": key, "name": name, "status": NOT_RUN, "detail": []} for key, name in STAGES}
    report = {"schema": str(schema), "schema_sha256": None, "stages": list(stages.values()),
              "files": {"train": [], "heldout": []}, "limitations": list(LIMITATIONS)}
    train_coverage = {}
    heldout_coverage = {}

    def emit(key, status=None, **extra):
        if progress is None:
            return
        event = {"stage": key, "status": status or stages[key]["status"], "detail": list(stages[key]["detail"])}
        event.update(extra)
        try:
            progress(event)
        except Exception:  # a display problem must not change a verdict
            pass

    def ticker(key):
        return lambda done, total: emit(key, "running", done=done, total=total)

    def settle(key, problems):
        stages[key]["status"] = FAIL if problems else PASS
        stages[key]["detail"] = problems
        emit(key)

    def skip(keys, why):
        for key in keys:
            stages[key]["detail"] = [why]
            emit(key)

    current = "G1"
    emit("G1", "running")
    try:
        schema = Path(schema)
        if not schema.is_file():
            raise _EngineFailure(f"schema not found: {schema}")
        report["schema_sha256"] = _digest(schema)
        train = list_samples(train_dir)
        heldout = list_samples(heldout_dir) if heldout_dir is not None else None
        with tempfile.TemporaryDirectory(prefix="necro_") as work:
            try:
                module = compile_schema(schema.resolve(), Path(work), limits.compile_seconds)
            except SchemaError as exc:
                settle("G1", [str(exc)])
                skip(("G2", "G3", "G4", "G5", "G6"), "the schema did not compile")
                return _finish(report)
            settle("G1", [])

            current = "G2"
            if len(train) < MIN_TRAIN:
                skip(("G2", "G3", "G4", "G5", "G6"), f"need at least {MIN_TRAIN} training files, got {len(train)}")
                return _finish(report)
            emit("G2", "running", done=0, total=len(train))
            records = _observe(module, train, limits, ticker("G2"))
            report["files"]["train"] = records
            report["train_totals"] = _totals(records)
            report["fields"] = _fields(records)
            # Add coverage summary for training files
            train_coverage = _coverage_summary(records, train)
            settle("G2", _parse_problems(records))
            parsed = [r for r in records if r["parse"]["ok"]]
            if parsed:
                settle("G3", _roundtrip_problems(records))
                settle("G4", _byte_problems(records))
            else:
                skip(("G3", "G4"), "no training file parsed")

            current = "G5"
            if any(stages[k]["status"] != PASS for k in ("G2", "G3", "G4")):
                skip(("G5",), "held-out files are not opened until all training stages pass")
            elif heldout is None:
                skip(("G5",), "no held-out directory was given")
            elif len(heldout) < MIN_HELDOUT:
                skip(("G5",), f"need at least {MIN_HELDOUT} held-out files, got {len(heldout)}")
            else:
                seen = {r["sha256"]: r["name"] for r in records}
                shared = [f"{p.name} has the same content as training file {seen[_digest(p)]}"
                          for p in heldout if _digest(p) in seen]
                if shared:
                    settle("G5", shared)
                else:
                    emit("G5", "running", done=0, total=len(heldout))
                    held = _observe(module, heldout, limits, ticker("G5"))
                    report["files"]["heldout"] = held
                    report["heldout_totals"] = _totals(held)
                    # Add coverage summary for held-out files
                    heldout_coverage = _coverage_summary(held, heldout)
                    settle("G5", _parse_problems(held) + _roundtrip_problems(held) + _byte_problems(held))

            current = "G6"
            if any(stages[k]["status"] != PASS for k in ("G2", "G3", "G4")):
                skip(("G6",), "not attempted until all training stages pass")
            elif stages["G5"]["status"] == FAIL:
                skip(("G6",), "not attempted: the schema already failed on held-out files")
            else:
                paths = list(train)
                observed = list(records)
                if stages["G5"]["status"] == PASS:
                    paths += heldout
                    observed += report["files"]["heldout"]
                emit("G6", "running", done=0, total=len(paths))
                status, notes = _perturbation(module, paths, observed, Path(work), limits, ticker("G6"))
                stages["G6"]["status"], stages["G6"]["detail"] = status, notes
                emit("G6")
            
            # Store coverage summaries in report
            report["coverage"] = {}
            if train_coverage:
                report["coverage"]["train"] = train_coverage
            if heldout_coverage:
                report["coverage"]["heldout"] = heldout_coverage
    except (ToolchainError, _EngineFailure, OSError) as exc:
        stages[current]["status"] = ERROR
        stages[current]["detail"] = [str(exc)]
        emit(current)
    return _finish(report)


def _finish(report):
    statuses = [s["status"] for s in report["stages"]]
    if ERROR in statuses:
        verdict = "ERROR"
    elif FAIL in statuses:
        verdict = "REJECT"
    elif NOT_RUN in statuses:
        verdict = "UNTESTABLE"
    else:
        verdict = "ACCEPT"
    
    # R2: verdict cap for low coverage. Locating regions correctly (G6) does not make up for
    # leaving most of each file as one undescribed block, so the cap applies after every check passed.
    # The finding is recorded whatever the verdict, so training feedback can mention it.
    for set_name in ("train", "heldout"):
        cov = (report.get("coverage") or {}).get(set_name)
        if not cov or not cov.get("files"):
            continue
        files_over_half = [f for f in cov["files"] if f["max_raw_share"] > 0.5]
        if len(files_over_half) > len(cov["files"]) / 2:
            finding = {
                "reason": "low_structural_coverage",
                "files_affected": len(files_over_half),
                "total_files": len(cov["files"]),
                # the largest raw field in this set, which is usually the dominant read
                "field": cov["raw_fields"][0]["field"] if cov.get("raw_fields") else "unknown",
                "set": set_name,
            }
            cov["dominant_raw"] = finding
            if verdict == "ACCEPT":
                verdict = "UNTESTABLE"
                report["coverage_cap"] = finding
            break

    report["verdict"] = verdict
    for records in report["files"].values():
        for record in records:
            record.pop("trace", None)  # working data, large
    return report
