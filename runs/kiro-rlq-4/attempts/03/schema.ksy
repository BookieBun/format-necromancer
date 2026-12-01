meta:
  id: rlq
  title: RLQ binary format
  endian: le
  bit-endian: le
doc: |
  File format with magic RLQ\x07, containing timestamped data chunks indexed by a directory table.
  The directory table is at a variable offset and indexes chunks in the data region.
seq:
  - id: magic
    contents: [0x52, 0x4c, 0x51, 0x07]
    doc: Magic signature 'RLQ' followed by version byte 0x07
  - id: version
    type: u2
    doc: Format version, observed as 2
  - id: format_variant
    type: u2
    doc: Format variant (0-3), appears to affect data region structure
  - id: num_entries
    type: u4
    doc: Number of entries in the directory table
  - id: directory_offset
    type: u4
    doc: File offset where the directory table begins
  - id: file_timestamp
    type: u8
    doc: Timestamp in milliseconds since epoch
  - id: metadata_count
    type: u4
    doc: Count field, purpose unclear - may relate to data region structure
  - id: header_crc
    type: u4
    doc: CRC or hash of header fields
instances:
  directory:
    pos: directory_offset
    type: directory_table
    doc: Directory table indexing data chunks
types:
  directory_table:
    doc: Directory table with entries followed by file checksum
    seq:
      - id: entries
        type: directory_entry
        repeat: expr
        repeat-expr: _root.num_entries
      - id: file_checksum
        type: u4
        doc: CRC or checksum for entire file
  directory_entry:
    doc: Directory entry pointing to a data chunk in the file
    seq:
      - id: entry_id
        type: u4
        doc: Entry identifier
      - id: chunk_offset
        type: u4
        doc: File offset where this chunk's data begins
      - id: chunk_size
        type: u4
        doc: Size of this chunk in bytes
      - id: chunk_type
        type: u4
        doc: Type or flags field, observed values include 0, 1, 5, 8, 10, 13
    instances:
      chunk:
        pos: chunk_offset
        io: _root._io
        size: chunk_size
        doc: |
          The data chunk. Structure varies by chunk_type and format_variant.
          May contain: length-prefixed strings, binary records, timestamps, or mixed data.
