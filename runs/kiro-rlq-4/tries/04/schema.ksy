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
  - id: checksum1
    type: u4
  - id: data_blocks
    type: data_block
    repeat: expr
    repeat-expr: data_count
  - id: remaining_data
    size: table_offset - _io.pos
  - id: table_entries
    type: table_entry
    repeat: expr
    repeat-expr: entry_count
  - id: checksum
    type: u4
types:
  data_block:
    seq:
      - id: field1
        type: u4
      - id: field2
        type: u4
      - id: field3
        type: u4
      - id: field4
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
