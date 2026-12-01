meta:
  id: rlq
  endian: le
  encoding: UTF-8
  bit-endian: le
  ks-version: 0.11
  ks-opaque-types: true
seq:
  - id: magic
    contents: [0x52, 0x4c, 0x51, 0x07, 0x02, 0x00]
  - id: format_flags
    type: u2
  - id: data_type
    type: u4
  - id: data_size
    type: u4
    doc: Size of main data section
  - id: timestamp
    type: u8
  - id: entry_count
    type: u4
  - id: checksum_header
    type: u4
  - id: data_blob
    size: data_size
    doc: Variable binary data section
  - id: footer_records
    type: footer_entry
    repeat: expr
    repeat-expr: entry_count
  - id: checksum_footer
    type: u4
types:
  footer_entry:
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