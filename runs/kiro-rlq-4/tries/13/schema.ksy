meta:
  id: rlq
  endian: le
  bit-endian: le
seq:
  - id: magic
    contents: [0x52, 0x4c, 0x51, 0x07]
  - id: version
    type: u2
  - id: format_type
    type: u2
  - id: entry_count
    type: u4
  - id: table_offset
    type: u4
  - id: timestamp
    type: u8
  - id: data_count
    type: u4
  - id: header_hash
    type: u4
  - id: data_header_structs
    type: data_header_entry
    repeat: expr
    repeat-expr: data_count
  - id: data_payload_remainder
    size: table_offset - _io.pos
instances:
  directory:
    pos: table_offset
    type: directory_table
types:
  data_header_entry:
    seq:
      - id: field_a
        type: u4
      - id: field_b
        type: u4
      - id: field_c
        type: u4
      - id: field_d
        type: u4
  directory_table:
    seq:
      - id: entries
        type: directory_entry
        repeat: expr
        repeat-expr: _root.entry_count
      - id: file_checksum
        type: u4
  directory_entry:
    seq:
      - id: entry_id
        type: u4
      - id: chunk_offset
        type: u4
      - id: chunk_size
        type: u4
      - id: chunk_type
        type: u4
    instances:
      chunk_data:
        pos: chunk_offset
        size: chunk_size
        io: _root._io
