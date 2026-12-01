meta:
  id: shallow_container
  endian: le
seq:
  - id: magic
    contents: [0x52, 0x4c, 0x51, 0x07]
  - id: version
    type: u2
  - id: flags
    type: u2
  - id: section_count
    type: u4
  - id: dir_offset
    type: u4
  - id: created_ms
    type: u8
  - id: record_count
    type: u4
  - id: header_crc
    type: u4
instances:
  directory:
    pos: dir_offset
    type: dir_entry
    repeat: expr
    repeat-expr: section_count
  trailer_crc:
    pos: _io.size - 4
    type: u4
types:
  dir_entry:
    seq:
      - id: tag
        type: u2
      - id: sflags
        type: u2
      - id: offset
        type: u4
      - id: length
        type: u4
      - id: count
        type: u4
    instances:
      body:
        pos: offset
        size: length
