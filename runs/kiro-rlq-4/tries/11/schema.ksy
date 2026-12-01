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
  - id: initial_structs
    type: data_struct
    repeat: expr
    repeat-expr: data_count
  - id: remaining_payload
    size: table_offset - _io.pos
instances:
  table_entries:
    pos: table_offset
    type: table_entry
    repeat: expr
    repeat-expr: entry_count
  checksum:
    pos: table_offset + entry_count * 16
    type: u4
types:
  data_struct:
    seq:
      - id: value1
        type: u4
      - id: value2
        type: u4
      - id: value3
        type: u4
      - id: value4
        type: u4
  table_entry:
    seq:
      - id: entry_id
        type: u4
      - id: data_offset
        type: u4
      - id: data_size
        type: u4
      - id: entry_type
        type: u4
