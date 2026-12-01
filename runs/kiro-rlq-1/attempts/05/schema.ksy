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
  - id: metadata_blob
    type: metadata_footer
types:
  metadata_footer:
    seq:
      - id: footer_data
        size: _root._io.size - _root.metadata_offset - 4
        doc: Metadata section excluding final checksum
      - id: checksum
        type: u4