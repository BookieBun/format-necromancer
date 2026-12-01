meta:
  id: rlq
  title: RLQ container (header, sectioned tables, trailing directory, CRC32 trailer)
  file-extension: rlq
  endian: le
  encoding: UTF-8
doc: |
  32-byte header, then a run of 4-byte-aligned sections (string pool, record
  table, edge table, blob pool, in any order), then a directory of sections
  located by header.dir_offset, then a CRC32 of everything before it.
seq:
  - id: header
    type: header
instances:
  directory:
    pos: header.dir_offset
    type: directory
    doc: Section directory plus file CRC trailer; placed after all sections.
  has_timestamps:
    value: (header.flags & 1) != 0
    doc: Flag bit 0 - every record carries a trailing u8 millisecond timestamp.
  flag_bit1:
    value: (header.flags & 2) != 0
    doc: Flag bit 1 - meaning not determined from the samples.
types:
  header:
    seq:
      - id: magic
        contents: [0x52, 0x4c, 0x51, 0x07]
      - id: version
        type: u1
        doc: Format version, 2 in all samples.
      - id: reserved
        type: u1
        doc: Always 0.
      - id: flags
        type: u2
        doc: bit0 = records have timestamps; bit1 = unknown.
      - id: num_sections
        type: u4
        doc: Number of directory entries.
      - id: dir_offset
        type: u4
        doc: Absolute offset of the directory (= end of the last padded section).
      - id: created_ms
        type: u8
        doc: Creation time, milliseconds since the Unix epoch.
      - id: record_count
        type: u4
        doc: Number of records in the record table (kind 2); 0 if absent.
      - id: header_crc32
        type: u4
        doc: CRC32 (zlib) of header bytes 0..27.
  directory:
    seq:
      - id: entries
        type: dir_entry
        repeat: expr
        repeat-expr: _root.header.num_sections
      - id: file_crc32
        type: u4
        doc: CRC32 (zlib) of all file bytes before this field.
  dir_entry:
    seq:
      - id: kind
        type: u4
        enum: section_kind
      - id: offset
        type: u4
        doc: Absolute offset of the section; sections are stored in directory order, back to back.
      - id: length
        type: u4
        doc: Unpadded byte length of the section body.
      - id: count
        type: u4
        doc: Number of items in the section (strings, records, edges or blobs).
    instances:
      body:
        pos: offset
        size: length
        type:
          switch-on: kind
          cases:
            section_kind::string_pool: string_pool(count)
            section_kind::records: record_table(count)
            section_kind::edges: edge_table(count)
            section_kind::blobs: blob_pool(count)
            _: raw_section
      padding:
        pos: offset + length
        type: u1
        repeat: expr
        repeat-expr: (4 - (length % 4)) % 4
        doc: Zero bytes aligning the section end to 4 bytes.
  raw_section:
    seq:
      - id: data
        size-eos: true
  vlq:
    doc: LEB128 style unsigned varint, 7 bits per byte, low group first, high bit = continuation (up to 4 groups used by the value expression).
    seq:
      - id: groups
        type: u1
        repeat: until
        repeat-until: (_ & 0x80) == 0
    instances:
      number:
        value: '(groups[0] & 0x7f) + (groups.size > 1 ? (groups[1] & 0x7f) * 128 : 0) + (groups.size > 2 ? (groups[2] & 0x7f) * 16384 : 0) + (groups.size > 3 ? (groups[3] & 0x7f) * 2097152 : 0)'
  string_pool:
    params:
      - id: count
        type: u4
    seq:
      - id: strings
        type: pool_string
        repeat: expr
        repeat-expr: count
  pool_string:
    seq:
      - id: len_bytes
        type: vlq
      - id: value
        type: str
        size: len_bytes.number
        encoding: UTF-8
  record_table:
    params:
      - id: count
        type: u4
    seq:
      - id: records
        type: record
        repeat: expr
        repeat-expr: count
  record:
    seq:
      - id: key
        type: u4
        doc: Random record id, always < 2^24.
      - id: type_name
        type: u2
        doc: Index into the string pool; the record's type/name.
      - id: category
        type: u1
        doc: Small enumeration 0..5 (meaning unknown).
      - id: num_fields
        type: u1
      - id: fields
        type: field
        repeat: expr
        repeat-expr: num_fields
      - id: timestamp_ms
        type: u8
        if: _root.has_timestamps
        doc: Milliseconds since the Unix epoch (only when header flag bit 0 is set).
  field:
    seq:
      - id: name
        type: u2
        doc: Index into the string pool giving the field name.
      - id: value_type
        type: u1
        enum: value_type
      - id: value
        type:
          switch-on: value_type
          cases:
            value_type::u32: u4
            value_type::f32: f4
            value_type::string_ref: u2
            value_type::bytes: inline_bytes
  inline_bytes:
    seq:
      - id: len_data
        type: u2
      - id: data
        size: len_data
  edge_table:
    params:
      - id: count
        type: u4
    seq:
      - id: edges
        type: edge
        repeat: expr
        repeat-expr: count
  edge:
    seq:
      - id: src
        type: u4
        doc: Index into the record table.
      - id: dst
        type: u4
        doc: Index into the record table.
      - id: weight
        type: u1
        doc: Per-edge byte (looks random; meaning unknown).
  blob_pool:
    params:
      - id: count
        type: u4
    seq:
      - id: blobs
        type: blob
        repeat: expr
        repeat-expr: count
  blob:
    seq:
      - id: len_data
        type: u4
      - id: data
        size: len_data
      - id: padding
        type: u1
        repeat: expr
        repeat-expr: (4 - (len_data % 4)) % 4
        doc: Zero bytes aligning the blob to 4 bytes.
enums:
  section_kind:
    1: string_pool
    2: records
    3: edges
    4: blobs
  value_type:
    0: u32
    1: f32
    2: string_ref
    3: bytes
