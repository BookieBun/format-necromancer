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
  - id: item_count
    type: u4
  - id: hash1
    type: u4
  - id: data_before_entries
    type: data_section(data_offset - 36)
instances:
  entries:
    pos: data_offset
    type: entry
    repeat: expr
    repeat-expr: num_entries
  checksum:
    pos: _io.size - 4
    type: u4
types:
  data_section:
    params:
      - id: len
        type: u4
    seq:
      - id: bytes
        size: len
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