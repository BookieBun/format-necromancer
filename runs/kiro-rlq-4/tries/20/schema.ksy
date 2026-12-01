meta:
  id: rlq
  endian: le
  bit-endian: le
  encoding: UTF-8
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
        type: chunk_payload(chunk_length, chunk_flags)
  chunk_payload:
    params:
      - id: size_bytes
        type: u4
      - id: flags
        type: u4
    seq:
      - id: content
        type:
          switch-on: flags
          cases:
            5: text_chunk
            8: text_chunk
            10: text_chunk
            _: binary_chunk(size_bytes)
        size: size_bytes
  text_chunk:
    seq:
      - id: strings
        type: prefixed_string
        repeat: eos
  prefixed_string:
    seq:
      - id: length
        type: u1
      - id: text
        type: str
        size: length
        encoding: UTF-8
  binary_chunk:
    params:
      - id: len
        type: u4
    seq:
      - id: data
        size: len
