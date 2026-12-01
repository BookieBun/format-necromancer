meta:
  id: rlq
  endian: le
  bit-endian: le
  title: RLQ format
  file-extension: rlq
  encoding: UTF-8
  ks-version: 0.11
seq:
  - id: magic
    contents: [0x52, 0x4c, 0x51, 0x07]
  - id: version
    type: u2
  - id: flags
    type: u2
  - id: num_entries
    type: u4
  - id: data_offset
    type: u4
  - id: timestamp
    type: u8
  - id: string_count
    type: u4
  - id: hash_value
    type: u4
  - id: data_section
    size: data_offset - 36
instances:
  entries:
    pos: data_offset
    type: entry
    repeat: expr
    repeat-expr: num_entries
types:
  entry:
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
      - id: field7
        type: u4