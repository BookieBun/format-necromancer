meta:
  id: overfit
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
        type:
          switch-on: tag
          cases:
            1: strs(count)
            2: entries(count)
            3: links(count)
            4: blobs(count)
  varint:
    seq:
      - id: groups
        type: u1
        repeat: until
        repeat-until: (_ & 0x80) == 0
    instances:
      value:
        value: 'groups.size == 1 ? groups[0] : (groups.size == 2 ? (groups[0] & 0x7f) | (groups[1] << 7) : (groups[0] & 0x7f) | ((groups[1] & 0x7f) << 7) | (groups[2] << 14))'
  vstr:
    seq:
      - id: len
        type: varint
      - id: body
        size: len.value
        type: str
        encoding: UTF-8
  strs:
    params:
      - id: n
        type: u4
    seq:
      - id: items
        type: vstr
        repeat: expr
        repeat-expr: n
  entries:
    params:
      - id: n
        type: u4
    seq:
      - id: items
        type: entry
        repeat: expr
        repeat-expr: n
  entry:
    seq:
      - id: id
        type: u4
      - id: name_idx
        type: u2
      - id: kind
        type: u1
      - id: n_attrs
        type: u1
      - id: attrs
        type: attr
        repeat: expr
        repeat-expr: n_attrs
      - id: ts
        type: u8
        if: _root.flags & 1 != 0
  attr:
    seq:
      - id: key_idx
        type: u2
      - id: vtype
        type: u1
      - id: value
        type:
          switch-on: vtype
          cases:
            0: u4
            1: f4
            2: u2
            3: blob16
  blob16:
    seq:
      - id: len
        type: u1
      - id: always_zero
        type: u1
        valid: 0
      - id: data
        size: len
  links:
    params:
      - id: n
        type: u4
    seq:
      - id: items
        type: link
        repeat: expr
        repeat-expr: n
  link:
    seq:
      - id: src
        type: u4
      - id: dst
        type: u4
      - id: weight
        type: u1
  blobs:
    params:
      - id: n
        type: u4
    seq:
      - id: items
        type: blob4
        repeat: expr
        repeat-expr: n
  blob4:
    seq:
      - id: len
        type: u4
      - id: data
        size: len
      - id: pad
        size: (-(4 + len)) % 4 
