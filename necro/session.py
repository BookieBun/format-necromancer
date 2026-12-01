"""One schema author's attempt at one set of samples.

The author sees training files and gate feedback on them. Held-out files are used
once, by `finish`, on the last schema submitted. Everything is recorded in the
session folder.
"""

import hashlib
import json
import re
import shutil
import tempfile
import time
from pathlib import Path

from .gate import list_samples, verify
from .toolchain import ROOT

DEFAULT_ROOT = ROOT / "sessions"
MAX_ATTEMPTS = 8
MAX_VIEW = 512
MAX_COMPARE = 64
MAX_SCHEMA_BYTES = 100_000
MAX_TRIES = 40
MAX_TRY_LINES = 160
SHOWN = 6
IMPORTS = re.compile(r"""imports["']?\s*:""")


class SessionError(Exception):
    pass


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _hex(data: bytes) -> str:
    return " ".join(f"{byte:02x}" for byte in data)


def _text(data: bytes) -> str:
    return "".join(chr(byte) if 32 <= byte < 127 else "." for byte in data)


def _check_schema_text(schema):
    if not isinstance(schema, str) or not schema.strip():
        raise SessionError("submit the whole schema as text")
    if len(schema.encode("utf-8")) > MAX_SCHEMA_BYTES:
        raise SessionError("the schema is too large")
    if IMPORTS.search(schema):
        raise SessionError("imports are not allowed; submit a single self-contained schema")


def _store(folder: Path, lines) -> str:
    text = "\n".join(lines)
    (folder / "result.txt").write_text(text, encoding="utf-8", newline="\n")
    return text


def _window(offset, length, limit):
    if not isinstance(offset, int) or not isinstance(length, int) or offset < 0 or length < 1:
        raise SessionError("offset must be 0 or more and length 1 or more")
    return offset, min(length, limit)


class Session:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.manifest = json.loads((self.path / "manifest.json").read_text(encoding="utf-8"))

    # ----- creation -----

    @classmethod
    def create(cls, root, name, train=None, heldout=None, samples=None, hold=None, seed=0,
               max_attempts=MAX_ATTEMPTS, origin=None):
        root = Path(root)
        if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
            raise SessionError("a session name may use letters, digits, - and _")
        path = root / name
        if path.exists():
            raise SessionError(f"session {name} already exists; sessions are never overwritten")
        if samples is not None:
            if train is not None or heldout is not None:
                raise SessionError("give either one folder to split, or training and held-out folders")
            files = sorted(list_samples(samples),
                           key=lambda p: hashlib.sha256(f"{seed}:{p.name}".encode()).hexdigest())
            if hold is None or not 0 < hold < len(files):
                raise SessionError(f"--hold must be between 1 and {len(files) - 1}")
            groups = {"train": files[hold:], "heldout": files[:hold]}
        else:
            if train is None or heldout is None:
                raise SessionError("training and held-out folders are both required")
            groups = {"train": list_samples(train), "heldout": list_samples(heldout)}
        manifest = {"name": name, "created": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                    "max_attempts": max_attempts, "seed": seed if samples is not None else None,
                    "origin": origin}
        for group, files in groups.items():
            (path / group).mkdir(parents=True)
            for source in files:
                shutil.copy(source, path / group / source.name)
            manifest[group] = {source.name: _digest(source) for source in sorted(files)}
        (path / "attempts").mkdir()
        (path / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
        (root / "current").write_text(name, encoding="utf-8")
        return cls(path)

    @classmethod
    def current(cls, root=DEFAULT_ROOT):
        pointer = Path(root) / "current"
        if not pointer.is_file():
            raise SessionError("there is no session; create one with: python -m necro session new")
        return cls(Path(root) / pointer.read_text(encoding="utf-8").strip())

    # ----- what the author may see -----

    def samples(self) -> list:
        return list_samples(self.path / "train")

    def _sample(self, name) -> Path:
        for path in self.samples():
            if path.name == name:
                return path
        raise SessionError(f"no training file called {name!r}")

    def listing(self) -> str:
        files = self.samples()
        return "\n".join([f"{len(files)} training files"]
                         + [f"{p.name}  {p.stat().st_size} bytes" for p in files])

    def view(self, name, offset=0, length=256) -> str:
        offset, length = _window(offset, length, MAX_VIEW)
        data = self._sample(name).read_bytes()
        rows = [f"{name}  {len(data)} bytes"]
        for start in range(offset, min(offset + length, len(data)), 16):
            row = data[start:min(start + 16, offset + length)]
            rows.append(f"{start:08x}  {_hex(row):<47}  {_text(row)}")
        return "\n".join(rows)

    def compare(self, offset=0, length=32, from_end=False) -> str:
        """The same byte range of every training file, one file per row.

        With from_end, `offset` counts back from the end of each file, so the rows
        line up on each file's last bytes.
        """
        offset, length = _window(offset, length, MAX_COMPARE)
        if not from_end:
            rows = [f"offset {offset}, {length} bytes"]
            for path in self.samples():
                data = path.read_bytes()
                rows.append(f"{path.name}  {len(data):>7}  {_hex(data[offset:offset + length])}")
            return "\n".join(rows)
        rows = [f"{length} bytes ending {offset} bytes before the end of each file; 'at' is where they start"]
        for path in self.samples():
            data = path.read_bytes()
            end = max(len(data) - offset, 0)
            start = max(end - length, 0)
            rows.append(f"{path.name}  {len(data):>7}  at {start:>7}  {_hex(data[start:end])}")
        return "\n".join(rows)

    def tries_used(self) -> int:
        return len(list((self.path / "tries").glob("[0-9]*"))) if (self.path / "tries").is_dir() else 0

    def try_schema(self, schema: str, name: str = None) -> str:
        """Parse the training files with a draft schema. Not an attempt; nothing is judged."""
        from .gate import Limits, _observe
        from .toolchain import SchemaError, ToolchainError, compile_schema

        if self.finished():
            raise SessionError("this session is finished")
        if self.tries_used() >= MAX_TRIES:
            raise SessionError(f"all {MAX_TRIES} tries are used; submit a schema instead")
        _check_schema_text(schema)
        files = self.samples()
        if name is None:
            target = min(files, key=lambda p: p.stat().st_size)
        else:
            target = self._sample(name)
        folder = self.path / "tries" / f"{self.tries_used() + 1:02d}"
        folder.mkdir(parents=True)
        (folder / "schema.ksy").write_text(schema, encoding="utf-8", newline="\n")
        lines = [f"Try {int(folder.name)} of {MAX_TRIES} (not an attempt; nothing is judged)"]
        with tempfile.TemporaryDirectory(prefix="necro_try_") as work:
            try:
                module = compile_schema(folder / "schema.ksy", Path(work))
            except SchemaError as exc:
                lines.append(f"does not compile: {str(exc)[:800]}")
                return _store(folder, lines)
            except ToolchainError as exc:
                raise SessionError(f"the tools failed: {exc}") from None
            records = _observe(module, files, Limits(seconds_per_file=15))
        parsed = [r for r in records if r["parse"]["ok"]]
        exact = [r for r in parsed if r["roundtrip"]["ok"]]
        lines.append(f"parses {len(parsed)} of {len(files)} training files; writes back exactly: {len(exact)}")
        for record in records:
            if not record["parse"]["ok"]:
                lines.append(f"  {record['name']}: {record['parse']['error'][:300]}")
            elif not record["roundtrip"]["ok"]:
                lines.append(f"  {record['name']}: write-back differs: {record['roundtrip']['error']}")
        shown = next((r for r in records if r["name"] == target.name), None)
        if shown is None or not shown["parse"]["ok"]:
            lines.append(f"{target.name} did not parse, so no fields are shown for it.")
            return _store(folder, lines)
        counts = shown["bytes"]["counts"]
        size = shown["bytes"]["size"]
        lines.append(f"{target.name}, {size} bytes: " + ", ".join(
            f"{k} {100 * v / size:.0f}%" for k, v in counts.items() if v))
        lines.append("Every read, by position (raw values show their first 16 bytes):")
        reads = sorted((r for r in shown["trace"]["reads"] if r["end"] > r["start"]),
                       key=lambda r: (r["start"], -r["end"]))
        for read in reads[:MAX_TRY_LINES]:
            if read["container"]:
                field = re.sub(r"\._raw_+(m_)?", ".", read["field"])
                lines.append(f"  {read['start']:#07x}-{read['end']:#07x}  [region of {read['end'] - read['start']} bytes"
                             f" cut out for {field}]")
                continue
            value = read.get("preview") or read["value"]
            lines.append(f"  {read['start']:#07x}-{read['end']:#07x}  {read['field']} = {str(value)[:60]}"
                         f"  ({read.get('kind', '')})")
        if len(reads) > MAX_TRY_LINES:
            lines.append(f"  ... and {len(reads) - MAX_TRY_LINES} more reads")
        return _store(folder, lines)

    # ----- submissions -----

    def attempts_used(self) -> int:
        return len(list((self.path / "attempts").glob("[0-9]*")))

    def finished(self) -> bool:
        return (self.path / "final.json").exists()

    def submit(self, schema: str) -> str:
        if self.finished():
            raise SessionError("this session is finished; its held-out files have been used")
        number = self.attempts_used() + 1
        limit = self.manifest["max_attempts"]
        if number > limit:
            raise SessionError(f"all {limit} attempts are used")
        if not isinstance(schema, str) or not schema.strip():
            raise SessionError("submit the whole schema as text")
        if len(schema.encode("utf-8")) > MAX_SCHEMA_BYTES:
            raise SessionError("the schema is too large")
        if IMPORTS.search(schema):
            raise SessionError("imports are not allowed; submit a single self-contained schema")
        folder = self.path / "attempts" / f"{number:02d}"
        folder.mkdir()
        (folder / "schema.ksy").write_text(schema, encoding="utf-8", newline="\n")
        report = verify(folder / "schema.ksy", self.path / "train")
        (folder / "report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
        if report["verdict"] == "ERROR":
            folder.rename(self.path / "attempts" / f"error-{number:02d}-{int(time.time())}")
            detail = next(s["detail"] for s in report["stages"] if s["status"] == "error")
            raise SessionError(f"the gate itself failed (no attempt used): {detail[0][-500:]}")
        return feedback(report, number, limit)

    def finish(self, progress=None) -> dict:
        if self.finished():
            raise SessionError("this session is already finished; held-out files are used only once")
        attempts = sorted((self.path / "attempts").glob("[0-9]*"))
        if not attempts:
            raise SessionError("nothing has been submitted")
        report = verify(attempts[-1] / "schema.ksy", self.path / "train", self.path / "heldout", progress=progress)
        if report["verdict"] == "ERROR":
            raise SessionError("the gate itself failed; the session is not finished")
        report["attempt"] = int(attempts[-1].name)
        (self.path / "final.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
        return report

    def log(self, tool: str, arguments: dict, ok: bool, text: str):
        entry = {"time": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "tool": tool, "ok": ok,
                 "arguments": {k: v for k, v in arguments.items() if k != "schema"},
                 "result": text[:2000]}
        with open(self.path / "log.jsonl", "a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry) + "\n")


def feedback(report: dict, number: int, limit: int) -> str:
    """What the author is told. Built from a training-only report."""
    stages = {s["id"]: s for s in report["stages"]}
    passed = all(stages[key]["status"] == "pass" for key in ("G1", "G2", "G3", "G4", "G6"))
    capped = bool(((report.get("coverage") or {}).get("train") or {}).get("dominant_raw"))
    headline = ("All training checks passed, but most of each file is one raw block" if passed and capped
                else "All training checks passed" if passed else report["verdict"])
    lines = [f"Attempt {number} of {limit}: {headline}"]
    for key in ("G1", "G2", "G3", "G4", "G6"):
        stage = stages[key]
        lines.append(f"{key} {stage['name']}: {stage['status']}")
        lines += [f"  {item[:400]}" for item in stage["detail"][:SHOWN]]
        if len(stage["detail"]) > SHOWN:
            lines.append(f"  ... and {len(stage['detail']) - SHOWN} more")
    totals = report.get("train_totals")
    if totals and totals["bytes"]:
        lines.append("training bytes: " + ", ".join(
            f"{name} {100 * count / totals['bytes']:.1f}%"
            for name, count in totals["counts"].items() if count))
    coverage = (report.get("coverage") or {}).get("train") or {}
    if coverage.get("total_bytes"):
        lines.append(f"coverage: {100 * coverage['structural_share']:.1f}% read as typed values or signatures, "
                     f"{100 * coverage['raw_share']:.1f}% raw ({100 * coverage['raw_zero_share']:.0f}% of the raw "
                     "bytes are zero)")
        for row in coverage.get("raw_fields", [])[:3]:
            lines.append(f"  raw {row['field']}: {100 * row['file_share']:.1f}% of the bytes, "
                         f"{100 * row['zero_share']:.0f}% zero")
    dominant = coverage.get("dominant_raw")
    if dominant:
        lines.append(f"NOT ACCEPTABLE AS IT STANDS: in {dominant['files_affected']} of {dominant['total_files']} "
                     f"training files one raw read covers more than half the file (largest raw field: "
                     f"{dominant['field']}). A schema like this is not accepted even if every check passes. "
                     "Arrays of one number type repeated to the end of a region count as raw too.")
    elif coverage.get("raw_share", 0) > 0.5:
        lines.append(f"WARNING: {100 * coverage['raw_share']:.0f}% of the training bytes are raw. When the schema "
                     "is judged, it is not accepted if one raw read covers more than half of most held-out files, "
                     "and larger files tend to be dominated by one region. Describe what the regions contain.")
    if passed:
        lines.append("Your last submission is judged once on held-out files when the session is finished. "
                     "Raw data counts as described only when it is opaque content; if much of each file is still "
                     "raw, describing it makes the schema more useful.")
    lines.append(f"{limit - number} attempts left.")
    return "\n".join(lines)
