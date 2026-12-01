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
    -webide-representation: 'Footer'
    seq:
      - id: fixed_header
        type: u4
        repeat: expr
        repeat-expr: 6
        doc: Fixed 6 u32 values in footer header
      - id: variable_records
        type: footer_record
        repeat: expr
        repeat-expr: _root.entry_count
      - id: checksum
        type: u4
  footer_record:
    seq:
      - id: value1
        type: u4
      - id: value2
        type: u4