meta:
  id: rlq
  title: RLQ container (string table, records, edges, blobs)
  file-extension: rlq
  endian: le
  encoding: UTF-8
doc: |
  Little-endian container. 32-byte header, then up to four sections
  (each starting on a 4-byte boundary, zero padded), then a section
  directory (16 bytes per section, listed in physical order) and a final
  CRC32 of everything before it.
seq:
  - id: magic
    contents: [0x52, 0x4c, 0x51, 0x07]
  - id: version
    type: u2
    doc: always 2 in the samples
  - id: flags
    type: u2
    doc: bit 0 = every record carries a trailing u8 timestamp (ms); bit 1 meaning unknown
  - id: num_sections
    type: u4
    doc: number of directory entries
  - id: directory_offset
    type: u4
    doc: absolute offset of the section directory
  - id: created_ms
    type: u8
    doc: creation time, milliseconds since the Unix epoch
  - id: record_count
    type: u4
    doc: number of records in the record section (repeats the count of that section)
  - id: header_crc32
    type: u4
    doc: CRC32 (zlib) of bytes 0x00..0x1b of the file
instances:
  directory:
    pos: directory_offset
    type: dir_entry
    repeat: expr
    repeat-expr: num_sections
  file_crc32:
    pos: directory_offset + 16 * num_sections
    type: u4
    doc: CRC32 (zlib) of all bytes preceding this field
types:
  dir_entry:
    seq:
      - id: kind
        type: u4
        enum: section_kind
      - id: offset
        type: u4
        doc: absolute offset of the section body
      - id: length
        type: u4
        doc: byte length of the section body (without the alignment padding that follows it)
      - id: count
        type: u4
        doc: number of items in the section
    instances:
      body:
        pos: offset
        size: (length + 3) / 4 * 4
        type: section_body(kind, count, length)
  section_body:
    params:
      - id: kind
        type: u4
        enum: section_kind
      - id: count
        type: u4
      - id: length
        type: u4
    seq:
      - id: content
        size: length
        type:
          switch-on: kind
          cases:
            'section_kind::strings': string_table(count)
            'section_kind::records': record_table(count)
            'section_kind::edges': edge_table(count)
            'section_kind::blobs': blob_table(count)
      - id: pad
        type: u1
        repeat: eos
        valid: 0
        doc: zero bytes that align the next section to a 4-byte boundary
  string_table:
    params:
      - id: count
        type: u4
    seq:
      - id: items
        type: lp_string
        repeat: expr
        repeat-expr: count
  lp_string:
    seq:
      - id: len_bytes
        type: varuint
      - id: value
        type: str
        size: len_bytes.as_int
  varuint:
    doc: LEB128 style unsigned integer, 7 bits per byte, low group first; high bit set means another byte follows (up to 3 bytes, i.e. values below 2^21)
    seq:
      - id: b0
        type: u1
      - id: b1
        type: u1
        if: b0 >= 128
      - id: b2
        type: u1
        if: b0 >= 128 and b1 >= 128
    instances:
      as_int:
        value: 'b0 < 128 ? b0 : (b1 < 128 ? (b0 & 127) + b1 * 128 : (b0 & 127) + (b1 & 127) * 128 + b2 * 16384)'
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
      - id: record_id
        type: u4
        doc: unique identifier (always < 2^24 in the samples)
      - id: name_index
        type: u2
        doc: index into the string table
      - id: record_type
        type: u1
        doc: small category code 0..5
      - id: num_fields
        type: u1
      - id: fields
        type: field
        repeat: expr
        repeat-expr: num_fields
      - id: timestamp_ms
        type: u8
        if: (_root.flags & 1) != 0
        doc: present only when header flag bit 0 is set
  field:
    seq:
      - id: key_index
        type: u2
        doc: index into the string table (field name)
      - id: value_type
        type: u1
        enum: value_type
      - id: value
        type:
          switch-on: value_type
          cases:
            'value_type::int32': s4
            'value_type::float32': f4
            'value_type::string_ref': u2
            'value_type::bytes': short_bytes
  short_bytes:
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
      - id: from_record
        type: u4
        doc: index into the record table
      - id: to_record
        type: u4
        doc: index into the record table
      - id: weight
        type: u1
  blob_table:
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
      - id: pad
        type: u1
        repeat: expr
        repeat-expr: (4 - (len_data % 4)) % 4
        valid: 0
        doc: zero padding up to the next 4-byte boundary (relative to the section start)
enums:
  section_kind:
    1: strings
    2: records
    3: edges
    4: blobs
  value_type:
    0: int32
    1: float32
    2: string_ref
    3: bytes
