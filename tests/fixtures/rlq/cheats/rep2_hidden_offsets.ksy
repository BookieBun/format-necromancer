meta:
  id: rep2_hidden_offsets
  title: RLQ container (typed record graph with string pool, edge list and blob table)
  file-extension: rlq
  endian: le
  encoding: UTF-8
seq:
  - id: header
    type: header
  - id: sections
    type: section(footer.entries[_index].section_id, footer.entries[_index].byte_size, footer.entries[_index].item_count)
    repeat: expr
    repeat-expr: header.num_sections
instances:
  footer:
    pos: header.table_offset
    type: footer
types:
  header:
    seq:
      - id: magic
        contents: [0x52, 0x4c, 0x51, 0x07]
      - id: format_version
        type: u2
      - id: flags
        type: u2
      - id: num_sections
        type: u4
      - id: table_offset
        type: u4
      - id: timestamp_ms
        type: u8
      - id: record_count
        type: u4
      - id: header_crc32
        type: u4
    instances:
      records_have_timestamp:
        value: (flags & 1) != 0
  footer:
    seq:
      - id: entries
        type: table_entry
        repeat: expr
        repeat-expr: _root.header.num_sections
      - id: file_crc32
        type: u4
  table_entry:
    seq:
      - id: section_id
        type: u4
        enum: section_kind
      - id: unread
        size: 4
      - id: byte_size
        type: u4
      - id: item_count
        type: u4
  section:
    params:
      - id: section_id
        type: u4
        enum: section_kind
      - id: byte_size
        type: u4
      - id: item_count
        type: u4
    seq:
      - id: body
        size: byte_size
        type:
          switch-on: section_id
          cases:
            section_kind::strings: string_pool(item_count)
            section_kind::records: record_list(item_count)
            section_kind::edges: edge_list(item_count)
            section_kind::blobs: blob_list(item_count)
      - id: pad
        type: u1
        repeat: expr
        repeat-expr: (4 - (byte_size % 4)) % 4
  string_pool:
    params:
      - id: item_count
        type: u4
    seq:
      - id: strings
        type: pool_string
        repeat: expr
        repeat-expr: item_count
  pool_string:
    seq:
      - id: byte_len
        type: vlq
      - id: text
        type: str
        size: byte_len.value
  vlq:
    seq:
      - id: groups
        type: vlq_group
        repeat: until
        repeat-until: not _.has_next
    instances:
      value:
        value: >-
          groups[0].payload
          + (groups.size > 1 ? groups[1].payload << 7 : 0)
          + (groups.size > 2 ? groups[2].payload << 14 : 0)
          + (groups.size > 3 ? groups[3].payload << 21 : 0)
  vlq_group:
    seq:
      - id: raw
        type: u1
    instances:
      has_next:
        value: (raw & 0x80) != 0
      payload:
        value: raw & 0x7f
  record_list:
    params:
      - id: item_count
        type: u4
    seq:
      - id: records
        type: record
        repeat: expr
        repeat-expr: item_count
  record:
    seq:
      - id: record_id
        type: u4
      - id: label_string_index
        type: u2
      - id: kind
        type: u1
      - id: num_props
        type: u1
      - id: props
        type: prop
        repeat: expr
        repeat-expr: num_props
      - id: modified_ms
        type: u8
        if: _root.header.records_have_timestamp
  prop:
    seq:
      - id: key_string_index
        type: u2
      - id: value_type
        type: u1
        enum: value_kind
      - id: value
        type:
          switch-on: value_type
          cases:
            value_kind::int32: u4
            value_kind::float32: f4
            value_kind::string_ref: u2
            value_kind::bytes: sized_bytes
  sized_bytes:
    seq:
      - id: byte_len
        type: u2
      - id: data
        size: byte_len
  edge_list:
    params:
      - id: item_count
        type: u4
    seq:
      - id: edges
        type: edge
        repeat: expr
        repeat-expr: item_count
  edge:
    seq:
      - id: from_record_index
        type: u4
      - id: to_record_index
        type: u4
      - id: edge_value
        type: u1
  blob_list:
    params:
      - id: item_count
        type: u4
    seq:
      - id: blobs
        type: blob
        repeat: expr
        repeat-expr: item_count
  blob:
    seq:
      - id: byte_len
        type: u4
      - id: data
        size: byte_len
      - id: pad
        type: u1
        repeat: expr
        repeat-expr: (4 - ((byte_len + 4) % 4)) % 4
enums:
  section_kind:
    1: strings
    2: records
    3: edges
    4: blobs
  value_kind:
    0: int32
    1: float32
    2: string_ref
    3: bytes
