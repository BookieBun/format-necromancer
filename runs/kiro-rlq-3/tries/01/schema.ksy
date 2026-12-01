meta:
  id: rlq
  endian: le
  bit-endian: le
seq:
  - id: magic
    contents: [0x52, 0x4c, 0x51, 0x07]
  - id: version
    type: u2
  - id: flags
    type: u2
  - id: entry_count
    type: u4
  - id: table_offset
    type: u4
  - id: timestamp
    type: u8
  - id: field1
    type: u4
  - id: field2
    type: u4
  - id: data_region
    size: table_offset - 32
  - id: table
    type: table_entries
types:
  table_entries:
    seq:
      - id: entries
        type: table_entry
        repeat: expr
        repeat-expr: _root.entry_count
      - id: checksum
        type: u4
  table_entry:
    seq:
      - id: entry_id
        type: u4
      - id: offset
        type: u4
      - id: length
        type: u4
      - id: entry_type
        type: u4
