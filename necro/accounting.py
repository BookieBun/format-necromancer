"""Which kind of evidence covers each byte of a file."""

import math
from collections import Counter
from pathlib import Path

from .sites import Site

# Higher wins when two reads cover the same byte.
CLASSES = ("undeclared", "unbounded", "bounded", "fixed", "typed", "magic")
PRIORITY = {name: rank for rank, name in enumerate(CLASSES)}

MAX_FIXED_BYTES = 16  # literal-size raw bytes, or literal-count primitive arrays
MAX_FIXED_STRING = 64
MAX_MAGIC = 64


def is_bounded_container(site: Site, parent_bounded: bool) -> bool:
    """Does a substream cut by this read have an end the parsed data determines?"""
    if site.size in ("field", "term"):
        return True
    if site.size == "const" and site.const <= MAX_FIXED_BYTES:
        return True
    return parent_bounded


def classify(site: Site, width: int, loop, stream_bounded: bool, loop_bounded: bool = None) -> str:
    """Classify one leaf read.

    `loop` is the repetition of this single value, or None. `stream_bounded` describes
    the stream the value is read from; `loop_bounded` the stream the repetition walks,
    which differs when each element is cut into its own fixed-size substream.
    """
    if loop_bounded is None:
        loop_bounded = stream_bounded
    if site.magic and width <= MAX_MAGIC:
        return "magic"
    if loop is not None:
        runs_to_end = loop.kind in ("eos", "until_stream", "stream")
        if runs_to_end and not loop_bounded:
            return "unbounded"
        if loop.kind == "literal":
            total = loop.count * max(width, 1)
            if total > MAX_FIXED_BYTES:
                return "unbounded"
        if site.size == "number":
            one_byte_array = width == 1 and loop.kind in ("eos", "field", "stream")
            # R1b: multi-byte primitives repeated to EOS in a sized region count as raw data
            if runs_to_end and loop_bounded and width > 1:
                return "bounded"
            return "bounded" if one_byte_array else "typed"
    if site.size == "number":
        return "typed"
    if site.size in ("eos", "stream"):
        if not stream_bounded:
            return "unbounded"
        return "typed" if site.is_str else "bounded"
    if site.size == "const":
        limit = MAX_FIXED_STRING if site.is_str else MAX_FIXED_BYTES
        if site.const > limit:
            return "unbounded"
        return "typed" if site.is_str else "fixed"
    return "typed" if site.is_str else "bounded"


def summarise(data: bytes, spans) -> dict:
    """spans: iterable of (start, end, class). Returns byte counts over the union."""
    best = bytearray(len(data))
    hits = bytearray(len(data))
    for start, end, name in spans:
        rank = PRIORITY[name]
        for index in range(max(start, 0), min(end, len(data))):
            if rank > best[index]:
                best[index] = rank
            if hits[index] < 2:
                hits[index] += 1
    counts = {name: 0 for name in CLASSES}
    for rank in best:
        counts[CLASSES[rank]] += 1
    nonzero = [i for i, rank in enumerate(best) if rank == 0 and data[i] != 0]
    unbounded = best.find(PRIORITY["unbounded"])
    return {
        "size": len(data),
        "counts": counts,
        "overlapping": sum(1 for h in hits if h > 1),
        "undeclared_nonzero": len(nonzero),
        "first_undeclared_nonzero": nonzero[0] if nonzero else None,
        "first_unbounded": unbounded if unbounded >= 0 else None,
    }


def shannon_entropy(data: bytes) -> float:
    """Compute Shannon entropy in bits per byte. Returns 0.0 for empty data."""
    if not data:
        return 0.0
    counts = Counter(data)
    total = len(data)
    return -sum((count / total) * math.log2(count / total) for count in counts.values())


def raw_field_analysis(records: list, data_paths: list) -> list:
    """Analyze fields that read raw bytes, excluding single-byte arrays.
    
    Returns a list of dicts with: field, total_bytes, file_share, zero_share, entropy_bpb.
    """
    # Collect all raw reads grouped by field
    fields = {}
    total_file_bytes = 0
    
    # Read all file data once
    file_data_cache = {}
    for data_path in data_paths:
        path_obj = Path(data_path)
        file_data_cache[str(path_obj)] = path_obj.read_bytes()
        total_file_bytes += len(file_data_cache[str(path_obj)])
    
    for record, data_path in zip(records, data_paths):
        trace = record.get("trace")
        if trace is None:
            continue
        
        file_data = file_data_cache.get(str(Path(data_path)))
        if file_data is None:
            continue
        
        for read in trace.get("reads", []):
            # Include reads classified as bounded or unbounded (raw data)
            if read["kind"] not in ("bounded", "unbounded"):
                continue
            if read["container"]:
                continue
            
            field = read["field"]
            if field not in fields:
                fields[field] = []
            
            start, end = read["start"], read["end"]
            if start < len(file_data) and end <= len(file_data) and end > start:
                chunk = file_data[start:end]
                fields[field].append(chunk)
    
    # Analyze each field
    results = []
    for field, chunks in fields.items():
        all_bytes = b"".join(chunks)
        if not all_bytes:
            continue
        
        total_bytes = len(all_bytes)
        zero_bytes = all_bytes.count(0)
        
        results.append({
            "field": field,
            "total_bytes": total_bytes,
            "file_share": total_bytes / total_file_bytes if total_file_bytes > 0 else 0.0,
            "zero_share": zero_bytes / total_bytes if total_bytes > 0 else 0.0,
            "entropy_bpb": shannon_entropy(all_bytes),
            "entropy_note": "heuristic"
        })
    
    # Sort by total bytes descending
    results.sort(key=lambda x: (-x["total_bytes"], x["field"]))
    return results
