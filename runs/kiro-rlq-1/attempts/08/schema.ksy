meta:
  id: rlq
  endian: le
  encoding: UTF-8
  ks-version: 0.11
  ks-opaque-types: true
seq:
  - id: magic
    contents: [0x52, 0x4c, 0x51, 0x07, 0x02, 0x00]
  - id: format_flags
    type: u2
  - id: data_type
    type: u4
  - id: metadata_offset
    type: u4
    doc: Absolute offset where metadata section begins
  - id: timestamp
    type: u8
  - id: entry_count
    type: u4
    doc: Number of entries in data_blob section
  - id: checksum_header
    type: u4
  - id: data_blob
    size: metadata_offset - 28
    doc: Variable binary data from offset 28 to metadata_offset
instances:
  metadata_body:
    pos: metadata_offset
    io: _root._io
    type: metadata_footer
    doc: Metadata section at the end of file
types:
  metadata_footer:
    seq:
      - id: footer_field1
        type: u4
      - id: footer_field2
        type: u4
      - id: footer_field3
        type: u4
      - id: footer_field4
        type: u4
      - id: footer_field5
        type: u4
      - id: footer_field6
        type: u4
      - id: index_records
        type: index_record
        repeat: until
        repeat-until: _io.pos == _io.size - 4
      - id: checksum
        type: u4
  index_record:
    seq:
      - id: index1
        type: u4
      - id: index2
        type: u4