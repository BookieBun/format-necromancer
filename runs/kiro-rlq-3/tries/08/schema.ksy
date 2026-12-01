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
          switch-on: entry.entry_type
          cases:
            5: segmented_data
            6: segmented_data
            9: segmented_data
            10: segmented_data
            _: raw_block_data
  segmented_data:
    seq:
      - id: segments
        type: segment
        repeat: eos
  segment:
    seq:
      - id: len_byte
        type: u1
      - id: data
        size: len_byte
        if: len_byte > 0
  raw_block_data:
    seq:
      - id: data
        size-eos: true
