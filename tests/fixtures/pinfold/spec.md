# Pinfold Notebook document format (`.PFN`)

An invented container for a fictional 1990s desktop notebook program. A document
holds text, bitmap pictures, line drawings ("sketches"), small tables, a font
list and a document information record. The program allocates the file in fixed
units and finds everything through a chain of directory segments, so it can save
by appending and leaving old space behind.

## 1. Conventions

* All multi-byte integers are little-endian. `u1/u2/u4` are unsigned,
  `s2/s4` are two's-complement signed, `f8` is an IEEE 754 double.
* In a flag byte or word, **bit 0 is the least significant bit**.
* Reserved bits MUST be zero.
* "Arbitrary" bytes may hold any value. Readers ignore them. A program that
  rewrites a document byte for byte must preserve them.

### 1.1 Units

The header gives `unit_shift`. The allocation unit is `U = 1 << unit_shift`
bytes. A *unit number* `n` denotes file offset `n * U`.

For a structure of `L` bytes, `units(L) = ceil(L / U)` and its *slack* is the
`units(L) * U - L` bytes (0 to U-1) that follow it up to the next unit boundary.
Slack bytes are arbitrary.

### 1.2 Strings (`pstr`)

A counted string with no terminator:

| field | type | notes |
|---|---|---|
| `len_short` | u1 | 0..254: the byte length. 255: escape |
| `len_long` | u2 | present only if `len_short == 255`; MUST be 255..65535 |
| `chars` | bytes | exactly the byte length, code page 437 |

Lengths 0..254 MUST use the short form, so every string has one encoding.
Allowed character bytes are `0x09`, `0x20..0x7E` and `0x80..0xFF`.

## 2. Whole-file layout

    unit 0 ...          header (24 bytes) + header slack
    any later units     directory segments and extents, in any order

* The header occupies the first `units(24)` units (2 units when `U = 16`,
  otherwise 1).
* The file length is exactly `num_units * U`.
* Every unit after the header belongs to **exactly one** directory segment or
  **exactly one** extent (live or free). There are no unowned units and no
  overlaps.

## 3. Header (offset 0, 24 bytes)

| off | field | type | rule |
|---|---|---|---|
| 0 | `magic` | 6 bytes | `50 46 4E 42 1A 00` (`"PFNB"`, 0x1A, 0x00) |
| 6 | `version` | u1 | 1 or 2: release of the program that saved the file. Informational only; it changes no layout |
| 7 | `unit_shift` | u1 | 4..9 (U = 16..512) |
| 8 | `flags` | u2 | bit 0 `stamped`: directory entries carry a modification time. bit 1 `fast_saved`: informational. bits 2..15 reserved |
| 10 | `next_id` | u2 | >= 1 and greater than every live object id |
| 12 | `directory_unit` | u4 | unit number of the first directory segment |
| 16 | `num_units` | u4 | file length in units |
| 20 | `save_count` | u4 | any value |

`stamped` and `version` are independent: all four combinations are valid.
(Release 2 switched stamping on by default, but both releases honour the option.)

## 4. Directory segments

A segment starts on a unit boundary:

| off | field | type | rule |
|---|---|---|---|
| 0 | `magic` | 2 bytes | `44 52` (`"DR"`) |
| 2 | `num_slots` | u2 | capacity of this segment, 0..65535 |
| 4 | `num_used` | u2 | 0..`num_slots` |
| 6 | `next_unit` | u4 | unit number of the next segment, or 0 for the last |
| 10 | entries | `num_used` x E | used slots come first |
| | spare slots | (`num_slots - num_used`) x E | arbitrary bytes |
| | slack | | to the next unit boundary |

`E`, the entry size, is **16 if `stamped` is set, otherwise 12**. The segment
occupies `units(10 + num_slots * E)` units.

The chain begins at `directory_unit`, follows `next_unit`, must not revisit a
segment, holds **at most 64 segments**, and may run forwards or backwards in the
file. The document's directory is the concatenation of the used entries of all
segments in the chain.

### 4.1 Directory entry

| off | field | type | rule |
|---|---|---|---|
| 0 | `object_id` | u2 | live: 1..`next_id - 1`, unique. free: 0 |
| 2 | `kind` | u1 | see below |
| 3 | `attr` | u1 | bit 0 `hidden`, bit 1 `locked`, bits 2..7 reserved. free: 0 |
| 4 | `start_unit` | u4 | first unit of the extent |
| 8 | `len_body` | u4 | body length in bytes, >= 1 |
| 12 | `modified` | u4 | **only if `stamped`**: seconds since 1970-01-01, below 2^31 (any value in a free entry) |

| kind | meaning | how many |
|---|---|---|
| 0 | free (deleted space) | any |
| 1 | text | any |
| 2 | picture | any |
| 3 | sketch | any |
| 4 | table | any |
| 5 | font list | at most one |
| 6 | document information | at most one |

### 4.2 Extents

The extent of an entry is `units(len_body)` units starting at `start_unit`: the
body of exactly `len_body` bytes, then slack. The body of a live object is
completely used by the structure in section 5 (no bytes left over). The body of
a free entry is arbitrary.

## 5. Object bodies

### 5.1 Text (kind 1)

`u2 num_paragraphs`, then that many paragraphs:

| field | type | rule |
|---|---|---|
| `align` | u1 | 0 left, 1 centre, 2 right, 3 justified |
| `indent` | u2 | first-line indent in twips |
| `text` | pstr | |
| `num_runs` | u1 | 0..255; MUST be 0 if the text is empty |
| runs | `num_runs` x 4 | see below |

A style run is `u2 start` (byte index into the text; strictly increasing within
a paragraph and less than the text length), `u1 font_index`, `u1 face`
(bit 0 bold, 1 italic, 2 underline, 3 strike-out, 4..7 reserved).
`font_index` is below the number of fonts in the font list; with no font list it
MUST be 0.

### 5.2 Picture (kind 2)

| field | type | rule |
|---|---|---|
| `width` | u2 | 1..1024 pixels |
| `height` | u2 | 1..1024 pixels |
| `depth` | u1 | bits per pixel: 1, 4 or 8 |
| `row_order` | u1 | 0 first stored row is the top, 1 it is the bottom |
| `num_colors` | u2 | 0..2^depth; 0 means "use the default grey ramp" |
| palette | `num_colors` x 3 | red, green, blue (u1 each) |
| rows | `height` x `stride` | |

`row_bytes = ceil(width * depth / 8)`, `stride = 2 * ceil(width * depth / 16)`
(rows are padded to 16 bits). Within a row the leftmost pixel is in the most
significant bits. The `row_bytes * 8 - width * depth` unused low bits of the last
pixel byte, and the `stride - row_bytes` pad bytes, are arbitrary. Pixel values
at or beyond a non-zero `num_colors` are legal (drawn black).

### 5.3 Sketch (kind 3)

`u2 num_shapes`, then that many shapes: `u1 type`, `u1 pen` (any),
`u2 len_geometry`, then exactly `len_geometry` bytes of geometry. A *point* is
`s2 x, s2 y` in twips from the top-left corner of the page; negative values are
legal (a shape hanging off the page).

| type | shape | geometry |
|---|---|---|
| 1 | line | point start, point end |
| 2 | rectangle | point origin, u2 width, u2 height, u1 fill (any) |
| 3 | ellipse | point centre, u2 radius_x, u2 radius_y |
| 4 | polyline | u1 closed (0/1), u2 num_points (>= 2), points |
| 5 | label | point anchor, pstr text |

`len_geometry` MUST equal the size of the geometry (it must fit in u2).

### 5.4 Table (kind 4)

`u2 num_rows` (>= 1), `u1 num_cols` (>= 1), `num_cols` x `u2` column widths
(any), `u2 num_cells`, then the cells. Only non-empty cells are stored. A cell is
`u2 row` (< num_rows), `u1 col` (< num_cols), `u1 type`, value. Cells are sorted
by (row, col) with no duplicates.

| type | value |
|---|---|
| 1 | integer: s4 |
| 2 | money: s4, hundredths |
| 3 | text: pstr |
| 4 | date: u2, bits 0..4 day, bits 5..8 month, bits 9..15 year - 1980 (a real calendar date) |
| 5 | boolean: u1, 0 or 1 |
| 6 | real: f8, finite |

### 5.5 Font list (kind 5)

`u1 num_fonts` (>= 1), then per font: `u1 family` (0 unknown, 1 roman, 2 swiss,
3 modern, 4 script), `u1 size_half_points` (>= 2), `pstr name` (1..31 bytes).

### 5.6 Document information (kind 6)

`u1 present` (bit 0 title, 1 author, 2 created, 3 comment, 4..7 reserved), then
only the fields whose bit is set, in this order: `pstr title`, `pstr author`,
`u4 created` (seconds since 1970-01-01, below 2^31), `pstr comment`.

## 6. Writer's degrees of freedom

Everything below may differ between two valid files. Nothing else may.

**Header**
1. `version` (1 or 2).
2. `unit_shift` (4..9).
3. `stamped` and `fast_saved`, independently of each other and of `version`.
4. `next_id`: any value above the largest live id (gaps allowed).
5. `save_count`.
6. Contents of the header slack.

**Allocation**
7. The physical order of directory segments and extents, interleaved in any way.
   The first segment need not come first in the file. `directory_unit`,
   `next_unit`, `start_unit` and `num_units` follow from the placement.

**Directory**
8. The number of segments in the chain (1..64) and their chain order.
9. `num_slots` of each segment (>= `num_used`); `num_used` may be 0 in any
   segment, including the first.
10. How entries are distributed over segments and ordered within them. Entry
    order need not follow ids or file positions.
11. Contents of spare slots and of segment slack.

**Entries**
12. Which objects exist: any number (including zero) of text, picture, sketch and
    table objects; zero or one font list; zero or one information record.
13. The live ids (unique, any order).
14. `hidden` and `locked` on live entries.
15. `modified` values, when `stamped`.
16. The number of free entries, their `len_body` (>= 1), their body bytes and
    their `modified` values. Two free extents may be adjacent.
17. Contents of extent slack (live and free).

**Text**
18. Number of paragraphs; each paragraph's `align`, `indent`, text length
    (0..65535) and characters.
19. Number of runs, their start positions, font indexes and face bits.

**Picture**
20. `width`, `height`, `depth`, `row_order`.
21. `num_colors` and palette colours.
22. Pixel values, unused row bits and row pad bytes.

**Sketch**
23. Number of shapes, their order, types and `pen`.
24. All coordinates, sizes and radii; `fill`; `closed`; point counts; label text.

**Table**
25. `num_rows`, `num_cols`, column widths.
26. Which cells are filled, their types and values.

**Font list and information**
27. Number of fonts; family, size and name of each.
28. Which information fields are present, and their values.

Body lengths (`len_body`, `len_geometry`) follow from the content.
The only practical size limits are the field widths above (a body must fit the
file's u4 unit addressing).
