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
  - id: metadata_count
    type: u4
  - id: header_hash
    type: u4
instances:
  data_region:
    pos: 32
    size: table_offset - 32
  directory:
    pos: table_offset
    type: directory_table
types:
  directory_table:
    seq:
      - id: entries
        type: directory_entry
        repeat: expr
        repeat-expr: _root.entry_count
      - id: file_checksum
        type: u4
  directory_entry:
    seq:
      - id: entry_id
        type: u4
      - id: chunk_offset
        type: u4
      - id: chunk_size
        type: u4
      - id: chunk_flags
        type: u4
    instances:
      payload:
        pos: chunk_offset
        size: chunk_size
        io: _root._io
