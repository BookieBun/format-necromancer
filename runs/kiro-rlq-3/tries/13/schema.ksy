meta:
  id: rlq
  endian: le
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
instances:
  entries:
    pos: table_offset
    type: table_entries
  data_blocks:
    type: data_block(_index)
    repeat: expr
    repeat-expr: entry_count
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
  data_block:
    params:
      - id: idx
        type: u4
    instances:
      entry:
        value: _root.entries.entries[idx]
      content:
        pos: entry.offset
        size: entry.length
        type:
          switch-on: entry.length % 4 == 0
          cases:
            true: u4_array
            false: byte_array
  u4_array:
    seq:
      - id: values
        type: u4
        repeat: eos
  byte_array:
    seq:
      - id: bytes
        type: u1
        repeat: eos
