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
  - id: items
    type: item
    repeat: expr
    repeat-expr: item_count
  - id: padding
    size: data_offset - _io.pos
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
  item:
    seq:
      - id: len
        type: u1
      - id: data
        size: len
  entry:
    seq:
      - id: val1
        type: u4
      - id: val2
        type: u4
      - id: val3
        type: u4
      - id: val4
        type: u4
      - id: val5
        type: u4
      - id: val6
        type: u4
      - id: val7
        type: u4