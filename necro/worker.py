"""Runs generated parser code against ONE file, in its own process.

Reads a JSON job on stdin and writes a JSON result on stdout. Nothing here decides
a verdict; it only observes.
"""

import hashlib
import io
import json
import linecache
import re
import sys
import traceback
from pathlib import Path


def load_module(path, runtime):
    sys.path.insert(0, runtime)
    import importlib.util

    spec = importlib.util.spec_from_file_location("necro_generated", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def root_class(module):
    import kaitaistruct

    found = [
        value for value in vars(module).values()
        if isinstance(value, type) and value.__module__ == module.__name__
        and issubclass(value, kaitaistruct.ReadWriteKaitaiStruct)
    ]
    if len(found) != 1:
        raise RuntimeError(f"expected one root type, found {len(found)}")
    return found[0]


VALIDATION = re.compile(r"raise kaitaistruct\.Validation(\w+)Error\((.*)\)\s*$")


def _arguments(text):
    """Split a call's argument text at top-level commas."""
    parts, depth, current = [], 0, ""
    for char in text:
        if char in "([{":
            depth += 1
        elif char in ")]}":
            depth -= 1
        if char == "," and depth == 0:
            parts.append(current.strip())
            current = ""
        else:
            current += char
    return parts + [current.strip()]


def location(exc):
    """'while reading Type.field' for the generated-code line that raised, or ''.

    A failed `valid` or `contents` rule gives 'while checking Type.field' instead.
    """
    source = getattr(sys.modules.get("necro_generated"), "__file__", None)
    tb, last = exc.__traceback__, None
    while tb is not None:
        if tb.tb_frame.f_code.co_filename == source:
            last = tb
        tb = tb.tb_next
    if last is None:
        return ""
    line = linecache.getline(source, last.tb_lineno)
    owner = type(last.tb_frame.f_locals.get("self")).__name__
    check = VALIDATION.search(line)
    if check and owner != "NoneType":
        kind, args = check.group(1), _arguments(check.group(2))
        # NotEqual, LessThan and GreaterThan take the expected value first; the others the actual one.
        actual = args[1] if kind in ("NotEqual", "LessThan", "GreaterThan") and len(args) > 1 else args[0]
        found = re.fullmatch(r"self\.(\w+)", actual)
        if found:
            return f" (while checking {owner}.{found.group(1).lstrip('_')})"
    match = re.search(r"self\.(\w+)\s*(?:=|\.append)", line)
    if not match or owner == "NoneType":
        return ""
    field = re.sub(r"^_raw_|^_m_", "", match.group(1).lstrip("_")).replace("raw__m_", "").lstrip("_")
    return f" (while reading {owner}.{field})"


def describe(exc):
    text = f"{type(exc).__name__}: {exc}"[:400]
    return text + location(exc)


def parse_and_roundtrip(cls, data):
    from kaitaistruct import KaitaiStream

    result = {"parse": {"ok": False, "error": None}, "roundtrip": {"ok": False, "error": None}}
    try:
        obj = cls(KaitaiStream(io.BytesIO(data)))
        obj._read()
        obj._fetch_instances()
    except Exception as exc:
        result["parse"]["error"] = describe(exc)
        result["roundtrip"]["error"] = "not attempted: parse failed"
        return result
    result["parse"]["ok"] = True
    try:
        obj._check()
        out = io.BytesIO(bytes(len(data)))
        obj._write(KaitaiStream(out))
        written = out.getvalue()
    except Exception as exc:
        result["roundtrip"]["error"] = describe(exc)
        return result
    if written == data:
        result["roundtrip"]["ok"] = True
    else:
        common = min(len(written), len(data))
        differing = [i for i in range(common) if written[i] != data[i]]
        first = differing[0] if differing else common
        count = len(differing) + abs(len(written) - len(data))
        result["roundtrip"]["error"] = f"{count} bytes differ, first at offset {first}"
    return result


def account(module, cls, data, facts):
    """Parse again while recording every read, mapped to absolute file offsets."""
    import kaitaistruct
    from kaitaistruct import KaitaiStream

    from necro.accounting import classify, is_bounded_container, summarise

    source_file = module.__file__

    class TracedBytesIO(io.BytesIO):
        def __init__(self, initial=b""):
            super().__init__(initial)
            self.source = initial

    module.BytesIO = TracedBytesIO

    leaves = []
    latest_by_object = {}  # id(bytes returned by a read) -> index of that leaf
    keep = []  # keeps returned objects alive so ids stay unique
    streams = {}  # id(stream) -> (base offset, bounded) or None for processed data
    depth = [0]
    root = []  # id of the stream over the whole file
    sought = set()  # offsets the parser jumped to in that stream

    def wrap(name, original):
        def traced(stream, *args, **kwargs):
            if depth[0]:
                return original(stream, *args, **kwargs)
            depth[0] += 1
            try:
                start = stream.pos()
                value = original(stream, *args, **kwargs)
                end = stream.pos()
            finally:
                depth[0] -= 1
            frame = sys._getframe(1)
            if frame.f_code.co_filename != source_file:
                return value
            info = streams[id(stream)]
            if info is None:
                return value  # inside transformed data: not file bytes
            base, bounded = info
            site = facts.sites[frame.f_lineno]
            field = f"{facts.owner[frame.f_lineno]}.{site.attr or '@' + str(frame.f_lineno)}"
            # The repetition of this value: its own loop, or the loop around the
            # single-value types that wrap it.
            loop = None
            loop_bounded = bounded
            while frame is not None:
                if frame.f_code.co_filename == source_file:
                    number = frame.f_lineno
                    if number in facts.loops:
                        loop = facts.loops[number][-1]
                        # `io:` reads loop over a local stream rather than the object's own
                        over = frame.f_locals.get("io") or getattr(frame.f_locals.get("self"), "_io", None)
                        walked = streams.get(id(over))
                        if walked is not None:
                            loop_bounded = walked[1]
                        break
                    if facts.owner.get(number) not in facts.trivial:
                        break
                frame = frame.f_back
            leaves.append({
                "start": base + start, "end": base + end, "site": site, "loop": loop,
                "field": field, "root": id(stream) == root[0], "value": value,
                "bounded": bounded, "loop_bounded": loop_bounded, "container": False,
            })
            if isinstance(value, bytes):
                keep.append(value)
                latest_by_object[id(value)] = len(leaves) - 1
            return value

        return traced

    original_seek = KaitaiStream.seek

    def traced_seek(stream, position):
        if root and id(stream) == root[0] and sys._getframe(1).f_code.co_filename == source_file:
            sought.add(position)
        return original_seek(stream, position)

    originals = {name: getattr(KaitaiStream, name) for name in dir(KaitaiStream) if name.startswith("read_")}
    original_init = KaitaiStream.__init__

    def traced_init(stream, backing):
        original_init(stream, backing)
        keep.append(stream)
        if not streams:
            streams[id(stream)] = (0, False)
            root.append(id(stream))
            return
        index = latest_by_object.get(id(getattr(backing, "source", None)))
        if index is None:
            streams[id(stream)] = None
            return
        leaf = leaves[index]
        leaf["container"] = True
        streams[id(stream)] = (leaf["start"], is_bounded_container(leaf["site"], leaf["bounded"]))

    for name, original in originals.items():
        setattr(KaitaiStream, name, wrap(name, original))
    KaitaiStream.__init__ = traced_init
    KaitaiStream.seek = traced_seek
    try:
        obj = cls(KaitaiStream(io.BytesIO(data)))
        obj._read()
        obj._fetch_instances()
    finally:
        for name, original in originals.items():
            setattr(KaitaiStream, name, original)
        KaitaiStream.__init__ = original_init
        KaitaiStream.seek = original_seek
        module.BytesIO = kaitaistruct.BytesIO

    spans = []
    reads = []
    for leaf in leaves:
        start, end = leaf["start"], leaf["end"]
        kind = classify(leaf["site"], end - start, leaf["loop"], leaf["bounded"], leaf["loop_bounded"])
        if not leaf["container"] and end > start:
            spans.append((start, end, kind))
        value = leaf["value"]
        reads.append({
            "field": leaf["field"], "start": start, "end": end, "method": leaf["site"].method,
            "int": value if type(value) is int else None,
            "value": hashlib.sha1(value).hexdigest() if isinstance(value, bytes) else repr(value),
            "preview": value[:16].hex(" ") + (" ..." if len(value) > 16 else "") if isinstance(value, bytes) else None,
            "root": leaf["root"], "container": leaf["container"], "kind": kind,
            # raw filler that holds only zeros may legitimately grow or shrink
            "zero_fill": kind in ("bounded", "unbounded") and not any(data[start:end]),
        })
    trace = {"size": len(data), "reads": reads, "sought": sorted(sought)}
    return summarise(data, spans), trace


def main():
    job = json.loads(sys.stdin.readline())
    package_parent = str(Path(__file__).resolve().parent.parent)
    sys.path.insert(0, package_parent)
    result = {"engine_error": None}
    try:
        from necro.sites import analyse

        module = load_module(job["module"], job["runtime"])
        cls = root_class(module)
        data = Path(job["file"]).read_bytes()
        result.update(parse_and_roundtrip(cls, data))
        if result["parse"]["ok"]:
            facts = analyse(Path(job["module"]).read_text(encoding="utf-8"))
            result["bytes"], result["trace"] = account(module, cls, data, facts)
    except MemoryError:
        result["resource"] = "memory limit exceeded"
    except Exception:
        result["engine_error"] = traceback.format_exc()[-3000:]
    sys.stdout.write(json.dumps(result))


if __name__ == "__main__":
    main()
