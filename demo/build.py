"""Build the report page from real gate runs.

usage: python demo/build.py                (runs the gate, writes demo/site/index.html)
       python demo/build.py --page-only    (re-renders the page from the last run)
       python demo/build.py --plate-only   (keeps the last verdicts, redoes the byte plate)

Every verdict, reason, byte class and read position on the page is produced here by
running the gate on the invented RLQ format in tests/fixtures/rlq. Nothing is typed
in by hand except labels and explanations.
"""

import io
import json
import struct
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from necro import perturb  # noqa: E402
from necro.accounting import CLASSES, PRIORITY  # noqa: E402
from necro.gate import Limits, _observe, list_samples, verify  # noqa: E402
from necro.toolchain import compile_schema, runtime_path  # noqa: E402
from necro.worker import load_module, root_class  # noqa: E402

RLQ = ROOT / "tests" / "fixtures" / "rlq"
PLATE_FILE = RLQ / "train" / "rlq_005.rlq"
SECTION_NAMES = {1: "strings", 2: "records", 3: "links", 4: "blobs"}

SPECIMENS = [
    ("schemas/truth", "The true format", "Written from the format's own definition."),
    ("schemas/rep1", "Proposal A", "Proposed from the training files alone."),
    ("schemas/rep2", "Proposal B", "Proposed from the training files alone. Assumes sections sit back to back."),
    ("schemas/rep3", "Proposal C", "Proposed from the training files alone."),
    ("schemas/opaque", "One opaque block", "The whole file as a single run of bytes."),
    ("cheats/soup_u1", "Every byte a number", "Reads one byte at a time to the end."),
    ("cheats/soup_pairs", "Pairs of numbers", "Reads two-byte records to the end."),
    ("cheats/overfit", "Fitted to the training files", "Takes a two-byte length for one byte and a zero."),
    ("cheats/blob_before_directory", "Swallows the middle", "Finds the directory, keeps everything before it raw."),
]
PLATE_SCHEMAS = ["schemas/truth", "schemas/rep2", "cheats/soup_u1"]


def regions(data: bytes) -> list:
    """The invented format's own layout, read directly from the bytes."""
    count, directory = struct.unpack_from("<II", data, 8)
    found = [{"name": "header", "start": 0, "end": 32}]
    for index in range(count):
        tag, _, offset, length, _ = struct.unpack_from("<HHIII", data, directory + 16 * index)
        found.append({"name": SECTION_NAMES[tag], "start": offset, "end": offset + length})
    found.append({"name": "directory", "start": directory, "end": directory + 16 * count})
    found.append({"name": "checksum", "start": len(data) - 4, "end": len(data)})
    return sorted(found, key=lambda region: region["start"])


def read_spans(cls, data: bytes):
    """The reads a parser makes in the whole file, in order, until it fails (if it does)."""
    from kaitaistruct import KaitaiStream

    spans = []
    root = []
    original = KaitaiStream.read_bytes

    def traced(stream, length):
        start = stream.pos()
        value = original(stream, length)
        if root and stream is root[0]:
            spans.append((start, stream.pos()))
        return value

    KaitaiStream.read_bytes = traced
    try:
        stream = KaitaiStream(io.BytesIO(data))
        root.append(stream)
        parsed = cls(stream)
        parsed._read()
        parsed._fetch_instances()
        failure = None
    except Exception as exc:  # the failure is the exhibit
        failure = f"{type(exc).__name__}: {exc}"
    finally:
        KaitaiStream.read_bytes = original
    return [range(start, min(end, len(data))) for start, end in spans], failure


def misplaced(spans, original_spans, at):
    """Positions a parser reads on a moved file that are not where that read's bytes went."""
    wrong = set()
    for number, span in enumerate(spans):
        expected = {at[i] for i in original_spans[number]} if number < len(original_spans) else set()
        wrong.update(set(span) - expected)
    return sorted(wrong)


def byte_classes(trace) -> list:
    best = [0] * trace["size"]
    for read in trace["reads"]:
        if read["container"]:
            continue
        for index in range(read["start"], min(read["end"], trace["size"])):
            best[index] = max(best[index], PRIORITY[read["kind"]])
    return [CLASSES[rank] for rank in best]


def layouts_for(cls_module: Path, work: Path):
    """The moved versions of the plate file, using offsets the gate itself finds."""
    paths = list_samples(RLQ / "train") + list_samples(RLQ / "heldout")
    records = _observe(cls_module, paths, Limits())
    traces = [record["trace"] for record in records]
    layout = perturb.find_layout(traces)
    index = paths.index(PLATE_FILE)
    data = PLATE_FILE.read_bytes()
    points = perturb.movable_points(traces[index], layout, index)
    movers = {
        "P1 insert gaps": ("gaps", perturb.insert_gaps(data, points)[1]),
        "P2 reorder regions": ("reversed", perturb.reverse_regions(data, points)[1]),
    }
    result = {"original": {"data": data, "at": list(range(len(data)))}}
    for operator, changed, _ in perturb.variants(data, traces[index], layout, index):
        key, moved = movers[operator]
        result[key] = {"data": changed, "at": [moved(i) for i in range(len(data))]}
    return result


def first_problem(report):
    for stage in report["stages"]:
        if stage["status"] in ("fail", "error"):
            return stage["id"], stage["detail"][0], len(stage["detail"])
    for stage in report["stages"]:
        if stage["status"] == "not_run" and stage["detail"]:
            return stage["id"], stage["detail"][-1], 1
    return None, None, 0


def render(site: Path):
    payload = (site / "data.json").read_text(encoding="utf-8")
    template = (ROOT / "demo" / "template.html").read_text(encoding="utf-8")
    marker = "/*DATA*/null"
    assert template.count(marker) == 1
    (site / "index.html").write_text(
        template.replace(marker, payload.replace("</", "<\\/")), encoding="utf-8", newline="\n")
    print("wrote", site / "index.html")


def main():
    site = ROOT / "demo" / "site"
    if "--page-only" in sys.argv[1:]:
        render(site)
        return
    sys.path.insert(0, str(runtime_path()))
    if "--plate-only" in sys.argv[1:]:
        specimens = json.loads((site / "data.json").read_text(encoding="utf-8"))["specimens"]
    else:
        specimens = []
        for key, title, note in SPECIMENS:
            print("verifying", key, flush=True)
            report = verify(RLQ / f"{key}.ksy", RLQ / "train", RLQ / "heldout")
            if report["verdict"] == "ERROR":
                raise SystemExit(f"{key}: the gate failed: {first_problem(report)[1]}")
            stage, reason, count = first_problem(report)
            totals = report.get("heldout_totals") or report.get("train_totals")
            specimens.append({
                "id": key.split("/")[1], "title": title, "note": note, "verdict": report["verdict"],
                "stages": {s["id"]: s["status"] for s in report["stages"]},
                "stage": stage, "reason": reason, "problems": count,
                "bytes": totals,
            })

    plate = {"file": PLATE_FILE.name, "regions": regions(PLATE_FILE.read_bytes()), "schemas": {}}
    with tempfile.TemporaryDirectory(prefix="necro_demo_") as tmp:
        truth_module = compile_schema(RLQ / "schemas" / "truth.ksy", Path(tmp) / "truth_layout")
        moved = layouts_for(truth_module, Path(tmp))
        plate["layouts"] = {name: {"size": len(item["data"]), "at": item["at"]} for name, item in moved.items()}
        for key in PLATE_SCHEMAS:
            name = key.split("/")[1]
            module_path = compile_schema(RLQ / f"{key}.ksy", Path(tmp) / name)
            record = _observe(module_path, [PLATE_FILE], Limits())[0]
            cls = root_class(load_module(str(module_path), str(runtime_path())))
            views = {}
            original_spans, _ = read_spans(cls, moved["original"]["data"])
            for layout_name, item in moved.items():
                spans, failure = read_spans(cls, item["data"])
                views[layout_name] = {
                    "reads": sorted({i for span in spans for i in span}),
                    "wrong": misplaced(spans, original_spans, item["at"]),
                    "failure": failure,
                }
            plate["schemas"][name] = {"classes": byte_classes(record["trace"]), "views": views}

    site.mkdir(exist_ok=True)
    payload = json.dumps({"specimens": specimens, "plate": plate}, separators=(",", ":"))
    (site / "data.json").write_text(payload, encoding="utf-8", newline="\n")
    render(site)
    for item in specimens:
        print(f"  {item['title']:32s} {item['verdict']:11s} {item['stage'] or ''}")


if __name__ == "__main__":
    main()
