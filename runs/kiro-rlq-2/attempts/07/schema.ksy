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
  - id: items_data
    type: items_section(data_offset - 36)
instances:
  entries:
    pos: data_offset
    size: _io.size - data_offset - 4
    type: entries_section
  checksum:
    pos: _io.size - 4
    type: u4
types:
  items_section:
    params:
      - id: section_size
        type: u4
    seq:
      - id: items
        type: item
        repeat: expr
        repeat-expr: _root.item_count
      - id: trailing_data
        size: section_size - _io.pos
  item:
    seq:
      - id: item_data
        size-eos: true
  entries_section:
    seq:
      - id: entry
        type: entry
        repeat: expr
        repeat-expr: _root.num_entries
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