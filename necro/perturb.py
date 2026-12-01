"""Layout perturbation: move what the file points to, and expect the same meaning.

Offsets are found in the data, not taken from how the schema uses them: an integer
field is a pointer if every one of its non-zero values, in every file, leads to the
start of a region the parser visits. A schema that reads the offsets but walks the
file in order is therefore still tested against them.

An offset may be counted in bytes or in blocks. The block size is a power of two,
may differ from file to file, and must divide every position the parser jumps to.
Zero means "no offset" and is left alone.

Assumptions, which a real format may not satisfy:
  * offsets are counted from the start of the file;
  * the regions they point to may be separated by padding (P1), unless the schema
    states otherwise with a `valid` rule, which then makes the stage untestable;
  * the regions may be reordered (P2). This is held against a schema only when the
    samples themselves show regions in more than one order; otherwise a schema that
    depends on the order is reported as untestable, not rejected.

Padding keeps the alignment the samples show: the gap is a multiple of the largest
power of two (up to 4096) that divides every offset in the file.
"""

import re
from dataclasses import dataclass

GAP = 16  # keeps 2, 4, 8 and 16 byte alignment
MAX_ALIGN = 4096
MIN_DISTINCT = 2
MIN_FILES = 3
BLOCK_SIZES = tuple(1 << power for power in range(1, 17))
INTEGER_READ = re.compile(r"read_([us])([248])(le|be)$")


@dataclass
class Layout:
    pointers: set  # fields holding offsets
    lengths: set  # fields holding the file length
    scaled: set  # members of either set that count blocks, not bytes
    blocks: list  # block size of each file, 1 when none is used

    def scale(self, field: str, index: int) -> int:
        return self.blocks[index] if field in self.scaled else 1

    def pointed(self, trace, index: int) -> set:
        """Byte offsets named by pointer fields in one file."""
        return {
            read["int"] * self.scale(read["field"], index)
            for read in trace["reads"] if read["field"] in self.pointers and read["int"]
        }


def region_starts(trace) -> set:
    """Offsets in the whole file where a sized region begins or the parser jumps to."""
    sought = set(trace["sought"])
    return {
        read["start"] for read in trace["reads"]
        if read["root"] and read["start"] > 0 and (read["container"] or read["start"] in sought)
    }


def _integer_fields(traces) -> dict:
    """field -> list of (file number, value)"""
    values = {}
    for index, trace in enumerate(traces):
        for read in trace["reads"]:
            if INTEGER_READ.match(read["method"]) and read["int"] is not None:
                values.setdefault(read["field"], []).append((index, read["int"]))
    return values


def _distinct(seen) -> bool:
    return len({value for _, value in seen if value}) >= MIN_DISTINCT


def _block_pointers(candidates: dict, traces, starts):
    """Choose one block size per file and the fields that are offsets under it."""
    allowed = []
    for trace in traces:
        jumps = [position for position in trace["sought"] if position]
        allowed.append([size for size in BLOCK_SIZES if all(p % size == 0 for p in jumps)])

    def sizes_for(seen, index):
        mine = [value for file, value in seen if file == index and value]
        return {size for size in allowed[index] if all(value * size in starts[index] for value in mine)} if mine else None

    # A field qualifies only if, in every file, some block size explains all its values.
    support = {}
    for field, seen in candidates.items():
        per_file = [sizes_for(seen, index) for index in range(len(traces))]
        if _distinct(seen) and all(sizes is None or sizes for sizes in per_file):
            support[field] = per_file

    while support:
        blocks = []
        for index in range(len(traces)):
            votes = {}
            for field, per_file in support.items():
                for size in per_file[index] or ():
                    votes[size] = votes.get(size, 0) + sum(
                        1 for file, value in candidates[field] if file == index and value)
            # the size explaining most values; the smallest of equals
            blocks.append(min(votes, key=lambda size: (-votes[size], size)) if votes else 1)
        agreeing = {
            field: per_file for field, per_file in support.items()
            if all(sizes is None or blocks[index] in sizes for index, sizes in enumerate(per_file))
        }
        if len(agreeing) == len(support):
            return set(support), blocks
        if not agreeing:
            break
        support = agreeing
    return set(), [1] * len(traces)


def find_layout(traces) -> Layout:
    values = _integer_fields(traces)
    starts = [region_starts(trace) for trace in traces]
    pointers = {
        field for field, seen in values.items()
        if _distinct(seen) and all(value in starts[index] for index, value in seen if value)
    }
    rest = {field: seen for field, seen in values.items() if field not in pointers}
    in_blocks, blocks = _block_pointers(rest, traces, starts)
    pointers |= in_blocks

    lengths, scaled = set(), set(in_blocks)
    for field, seen in values.items():
        if field in pointers or len({value for _, value in seen}) < MIN_DISTINCT:
            continue
        if all(value == traces[index]["size"] for index, value in seen):
            lengths.add(field)
        elif in_blocks and all(value * blocks[index] == traces[index]["size"] for index, value in seen):
            lengths.add(field)
            scaled.add(field)
    return Layout(pointers, lengths, scaled, blocks)


def movable_points(trace, layout: Layout, index: int) -> list:
    """Pointed offsets that no single read of the whole file straddles."""
    whole = [(r["start"], r["end"]) for r in trace["reads"] if r["root"]]
    return sorted(p for p in layout.pointed(trace, index) if not any(start < p < end for start, end in whole))


def straddled(trace, layout: Layout, index: int):
    """(offset, read) for each pointed offset that falls inside one read of the whole file."""
    found = []
    for point in sorted(layout.pointed(trace, index)):
        for read in trace["reads"]:
            if read["root"] and read["start"] < point < read["end"]:
                found.append((point, read))
                break
    return found


def unpointed_regions(traces, layout: Layout) -> list:
    """(file number, offset) of sized regions whose place nothing accounts for.

    A region is accounted for when its field always sits at one fixed distance after
    a pointed offset (a header and then a body, say), or always at one fixed distance
    from the start of the file (a structure inside the file header).
    """
    places = {}  # field -> {(after a pointer, distance): first (file, offset)}
    for index, trace in enumerate(traces):
        pointed = sorted(layout.pointed(trace, index))
        for read in trace["reads"]:
            if read["root"] and read["container"]:
                before = [p for p in pointed if p <= read["start"]]
                place = (bool(before), read["start"] - (before[-1] if before else 0))
                places.setdefault(read["field"], {}).setdefault(place, (index, read["start"]))
    return sorted(seen[max(seen)] for seen in places.values() if len(seen) > 1)


def unexplained_prefix(traces, layout: Layout) -> list:
    """Files where more than a fixed header and block padding precedes the first pointed region."""
    firsts = {}
    for index, trace in enumerate(traces):
        points = movable_points(trace, layout, index)
        if points:
            firsts[index] = points[0]
    if not firsts:
        return []
    leading = [
        [(r["field"], r["end"] - r["start"]) for r in traces[index]["reads"] if r["root"] and r["end"] <= first]
        for index, first in firsts.items()
    ]
    header = 0
    for position in zip(*leading):
        if len(set(position)) != 1:
            break
        header += position[0][1]
    bad = []
    for index, first in firsts.items():
        block = layout.blocks[index]
        if first != -(-header // block) * block:
            bad.append(index)
    return bad


def alignment(points) -> int:
    """The largest power of two, up to MAX_ALIGN, that divides every point."""
    size = MAX_ALIGN
    while size > 1 and any(point % size for point in points):
        size //= 2
    return size


def gap_for(points, layout: Layout, index: int) -> int:
    """Padding to insert: at least GAP, and a multiple of the file's block size and alignment."""
    return max(GAP, layout.blocks[index], alignment(points) if points else 1)


def region_identity(trace, offset):
    """The field of the first read of the whole file that starts at this offset."""
    for read in trace["reads"]:
        if read["root"] and read["start"] == offset:
            return read["field"]
    return None


def order_evidence(traces, layout: Layout):
    """(file number, explanation) where the samples show regions in another order, or None.

    Evidence is either a pointer field whose values, in the order they are read, go
    backwards in some file, or two kinds of region that appear in opposite orders in
    two files.
    """
    for index, trace in enumerate(traces):
        last = {}
        for read in trace["reads"]:
            field = read["field"]
            if field in layout.pointers and read["int"]:
                value = read["int"] * layout.scale(field, index)
                if field in last and value < last[field]:
                    return index, f"{field} points backwards ({last[field]}, then {value})"
                last[field] = value
    seen = {}
    for index, trace in enumerate(traces):
        kinds = []
        for offset in sorted(layout.pointed(trace, index)):
            kind = region_identity(trace, offset)
            if kind and kind not in kinds:
                kinds.append(kind)
        for position, first in enumerate(kinds):
            for second in kinds[position + 1:]:
                if (second, first) in seen:
                    return index, f"{second} comes before {first} in one file and after it in another"
                seen.setdefault((first, second), index)
    return None


def insert_gaps(data: bytes, points, gap: int = GAP):
    """Zero padding before every point. Returns (new data, old offset -> new offset)."""
    edges = [0, *points, len(data)]
    pieces = [data[a:b] for a, b in zip(edges, edges[1:])]

    def moved(offset):
        return offset + gap * sum(1 for point in points if point <= offset)

    return bytes(gap).join(pieces), moved


def reverse_regions(data: bytes, points):
    """Reverse the order of the regions between the first and last point.

    The last region stays put because nothing says where it ends.
    """
    first, last = points[0], points[-1]
    regions = list(zip(points, points[1:]))
    target = {}
    cursor = first
    for start, end in reversed(regions):
        target[(start, end)] = cursor
        cursor += end - start
    body = b"".join(data[start:end] for start, end in reversed(regions))

    def moved(offset):
        for start, end in regions:
            if start <= offset < end:
                return target[(start, end)] + offset - start
        return offset

    return data[:first] + body + data[last:], moved


def variants(data: bytes, trace, layout: Layout, index: int):
    """Yield (operator, new data, expected integer values by (field, old read offset))."""
    points = movable_points(trace, layout, index)
    operators = []
    if points:
        gap = gap_for(points, layout, index)  # powers of two, so every alignment the file shows holds
        operators.append(("P1 insert gaps", lambda d, p: insert_gaps(d, p, gap)))
    if len(points) >= 3:
        operators.append(("P2 reorder regions", reverse_regions))
    for name, operator in operators:
        changed, moved = operator(data, points)
        out = bytearray(changed)
        expected = {}
        usable = True
        for read in trace["reads"]:
            field = read["field"]
            if field in layout.lengths:
                target = len(out)
            elif field in layout.pointers and read["int"]:
                target = moved(read["int"] * layout.scale(field, index))
            else:
                continue
            new, remainder = divmod(target, layout.scale(field, index))
            sign, width, order = INTEGER_READ.match(read["method"]).groups()
            width = int(width)
            try:
                encoded = new.to_bytes(width, "little" if order == "le" else "big", signed=sign == "s")
            except OverflowError:
                usable = False
                break
            if remainder:
                usable = False  # a region left the block grid; this move cannot be expressed
                break
            at = moved(read["start"])
            out[at:at + width] = encoded
            expected[(field, read["start"])] = new
        if usable and bytes(out) != data:
            yield name, bytes(out), expected


def compare(before, after, expected):
    """First difference in parsed values, other than the updated offsets, or None."""

    def by_field(trace, rewrite):
        grouped = {}
        for read in trace["reads"]:
            if read["container"] or read["zero_fill"]:
                continue
            value = read["value"]
            if rewrite and (read["field"], read["start"]) in expected:
                value = repr(expected[(read["field"], read["start"])])
            grouped.setdefault(read["field"], []).append(value)
        return grouped

    old, new = by_field(before, True), by_field(after, False)
    for field in sorted(set(old) | set(new)):
        left, right = old.get(field, []), new.get(field, [])
        if len(left) != len(right):
            return f"{field} was read {len(left)} times, now {len(right)}"
        for number, (a, b) in enumerate(zip(left, right)):
            if a != b:
                return f"{field} value {number} changed from {a[:40]} to {b[:40]}"
    return None


def absorbed_padding(before, after, data: bytes, changed: bytes, gap: int, expected, pointed=()) -> bool:
    """Did inserted padding only end up at the end of raw regions, and change nothing else?

    That happens when a region's size follows from where the next region starts, as
    in a format that forbids padding. The move then cannot keep the meaning, and the
    schema is not wrong for it. Only a read that starts at a pointed offset qualifies:
    a block that is not itself pointed to, or that contains another pointed offset,
    swallows other regions instead.
    """

    def by_field(trace):
        grouped = {}
        for read in trace["reads"]:
            if not read["container"] and not read["zero_fill"]:
                grouped.setdefault(read["field"], []).append(read)
        return grouped

    old, new = by_field(before), by_field(after)
    grew = 0
    for field in set(old) | set(new):
        left, right = old.get(field, []), new.get(field, [])
        if len(left) != len(right):
            return False
        for a, b in zip(left, right):
            if (field, a["start"]) in expected:
                if b["value"] != repr(expected[(field, a["start"])]):
                    return False
                continue
            if a["value"] == b["value"]:
                continue
            if a["kind"] not in ("bounded", "unbounded"):
                return False
            if a["start"] not in pointed or any(a["start"] < point < a["end"] for point in pointed):
                return False
            if changed[b["start"]:b["end"]] != data[a["start"]:a["end"]] + bytes(gap):
                return False
            grew += 1
    return grew > 0
