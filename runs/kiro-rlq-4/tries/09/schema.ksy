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
  - id: preflight_table
    type: preflight_entry
    repeat: expr
    repeat-expr: entry_count
instances:
  checksum:
    pos: table_offset + entry_count * 16
    type: u4
types:
  preflight_entry:
    seq:
      - id: entry_id
        type: u4
      - id: data_offset
        type: u4
      - id: data_size
        type: u4
      - id: entry_type
        type: u4
    instances:
      data_chunk:
        pos: data_offset
        size: data_size
        io: _root._io
