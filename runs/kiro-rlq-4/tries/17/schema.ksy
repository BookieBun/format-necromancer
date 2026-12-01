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
  - id: data_region
    size: table_offset - 32
instances:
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
      - id: chunk_length
        type: u4
      - id: chunk_flags
        type: u4
    instances:
      chunk_data:
        pos: chunk_offset
        io: _root._io
        type:
          switch-on: chunk_flags
          cases:
            0: chunk_empty
            1: chunk_binary(chunk_length)
            5: chunk_binary(chunk_length)
            8: chunk_binary(chunk_length)
            10: chunk_binary(chunk_length)
            13: chunk_binary(chunk_length)
            _: chunk_binary(chunk_length)
  chunk_empty:
    seq: []
  chunk_binary:
    params:
      - id: len
        type: u4
    seq:
      - id: data_bytes
        size: len
