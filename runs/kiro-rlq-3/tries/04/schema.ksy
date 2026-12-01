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
        type:
          switch-on: entry.entry_type
          cases:
            8: type_8_records
            10: type_10_strings
            13: type_13_table
            _: raw_data
        size: entry.length
  type_8_records:
    seq:
      - id: records
        type: type_8_record
        repeat: eos
  type_8_record:
    seq:
      - id: field1
        type: u4
      - id: field2
        type: u4
      - id: timestamp
        type: u8
      - id: field3
        type: u4
      - id: field4
        type: u2
      - id: field5
        type: u2
  type_10_strings:
    seq:
      - id: header
        type: u2
      - id: strings
        type: length_prefixed_string
        repeat: eos
  type_13_table:
    seq:
      - id: records
        type: type_13_record
        repeat: eos
  type_13_record:
    seq:
      - id: field1
        type: u4
      - id: field2
        type: u4
      - id: field3
        type: u4
      - id: field4
        type: u4
      - id: field5
        type: u4
      - id: field6
        type: u4
      - id: extra
        size-eos: true
  length_prefixed_string:
    seq:
      - id: length
        type: u1
      - id: text
        size: length
        type: str
        encoding: UTF-8
  raw_data:
    seq:
      - id: data
        size-eos: true
