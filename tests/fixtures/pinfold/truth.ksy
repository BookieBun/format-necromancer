meta:
  id: pinfold
  title: Pinfold Notebook document
  file-extension: pfn
  endian: le
  bit-endian: le
doc: |
  Reference schema for spec.md. Every byte of a valid file, including slack,
  spare directory slots, row padding and free extents, belongs to a field.
seq:
  - id: header
    type: file_header
  - id: header_slack
    size: (23 / header.unit_size + 1) * header.unit_size - 24
instances:
  directory:
    pos: header.directory_unit * header.unit_size
    type: dir_segment
enums:
  object_kind:
    0: free
    1: text
    2: picture
    3: sketch
    4: table
    5: font_list
    6: doc_info
  alignment:
    0: left
    1: centre
    2: right
    3: justified
  row_order:
    0: top_down
    1: bottom_up
  shape_type:
    1: line
    2: rectangle
    3: ellipse
    4: polyline
    5: label
  cell_type:
    1: integer
    2: money
    3: text
    4: date
    5: boolean
    6: real
  font_family:
    0: unknown
    1: roman
    2: swiss
    3: modern
    4: script
types:
  file_header:
    seq:
      - id: magic
        contents: [0x50, 0x46, 0x4e, 0x42, 0x1a, 0x00]
      - id: version
        type: u1
        valid:
          min: 1
          max: 2
      - id: unit_shift
        type: u1
        valid:
          min: 4
          max: 9
      - id: is_stamped
        type: b1
      - id: is_fast_saved
        type: b1
      - id: reserved_flags
        type: b14
        valid: 0
      - id: next_id
        type: u2
      - id: directory_unit
        type: u4
      - id: num_units
        type: u4
      - id: save_count
        type: u4
    instances:
      unit_size:
        value: 1 << unit_shift
      len_dir_entry:
        value: 'is_stamped ? 16 : 12'
  dir_segment:
    seq:
      - id: magic
        contents: "DR"
      - id: num_slots
        type: u2
      - id: num_used
        type: u2
        valid:
          max: num_slots
      - id: next_unit
        type: u4
      - id: entries
        type: dir_entry
        repeat: expr
        repeat-expr: num_used
      - id: spare_slots
        size: _root.header.len_dir_entry
        repeat: expr
        repeat-expr: num_slots - num_used
      - id: slack
        size: (_root.header.unit_size - (10 + num_slots * _root.header.len_dir_entry) % _root.header.unit_size) % _root.header.unit_size
    instances:
      next_segment:
        pos: next_unit * _root.header.unit_size
        type: dir_segment
        if: next_unit != 0
  dir_entry:
    seq:
      - id: object_id
        type: u2
      - id: kind
        type: u1
        enum: object_kind
      - id: is_hidden
        type: b1
      - id: is_locked
        type: b1
      - id: reserved_attr
        type: b6
        valid: 0
      - id: start_unit
        type: u4
      - id: len_body
        type: u4
        valid:
          min: 1
      - id: modified
        type: u4
        if: _root.header.is_stamped
        doc: Seconds since 1970-01-01.
    instances:
      extent:
        pos: start_unit * _root.header.unit_size
        type: extent
  extent:
    seq:
      - id: body
        size: _parent.len_body
        type:
          switch-on: _parent.kind
          cases:
            'object_kind::free': free_body
            'object_kind::text': text_body
            'object_kind::picture': picture_body
            'object_kind::sketch': sketch_body
            'object_kind::table': table_body
            'object_kind::font_list': font_list_body
            'object_kind::doc_info': doc_info_body
      - id: slack
        size: (_root.header.unit_size - _parent.len_body % _root.header.unit_size) % _root.header.unit_size
  free_body:
    seq:
      - id: stale_data
        size-eos: true
  pstr:
    seq:
      - id: len_short
        type: u1
      - id: len_long
        type: u2
        if: len_short == 255
        valid:
          min: 255
      - id: value
        type: str
        size: 'len_short == 255 ? len_long : len_short'
        encoding: IBM437
  text_body:
    seq:
      - id: num_paragraphs
        type: u2
      - id: paragraphs
        type: paragraph
        repeat: expr
        repeat-expr: num_paragraphs
  paragraph:
    seq:
      - id: align
        type: u1
        enum: alignment
      - id: first_indent_twips
        type: u2
      - id: text
        type: pstr
      - id: num_runs
        type: u1
      - id: runs
        type: style_run
        repeat: expr
        repeat-expr: num_runs
  style_run:
    seq:
      - id: start
        type: u2
      - id: font_index
        type: u1
      - id: is_bold
        type: b1
      - id: is_italic
        type: b1
      - id: is_underline
        type: b1
      - id: is_strikeout
        type: b1
      - id: reserved_face
        type: b4
        valid: 0
  picture_body:
    seq:
      - id: width
        type: u2
        valid:
          min: 1
          max: 1024
      - id: height
        type: u2
        valid:
          min: 1
          max: 1024
      - id: depth
        type: u1
        valid:
          any-of: [1, 4, 8]
      - id: order
        type: u1
        enum: row_order
      - id: num_colors
        type: u2
        valid:
          max: 256
      - id: palette
        type: rgb
        repeat: expr
        repeat-expr: num_colors
      - id: rows
        type: pixel_row
        repeat: expr
        repeat-expr: height
    instances:
      len_row_pixels:
        value: (width * depth + 7) / 8
      stride:
        value: (width * depth + 15) / 16 * 2
  rgb:
    seq:
      - id: red
        type: u1
      - id: green
        type: u1
      - id: blue
        type: u1
  pixel_row:
    seq:
      - id: pixels_1bpp
        type: b1be
        repeat: expr
        repeat-expr: _parent.width
        if: _parent.depth == 1
      - id: pixels_4bpp
        type: b4be
        repeat: expr
        repeat-expr: _parent.width
        if: _parent.depth == 4
      - id: pixels_8bpp
        type: u1
        repeat: expr
        repeat-expr: _parent.width
        if: _parent.depth == 8
      - id: unused_bits
        type: b1be
        repeat: expr
        repeat-expr: _parent.len_row_pixels * 8 - _parent.width * _parent.depth
      - id: row_pad
        size: _parent.stride - _parent.len_row_pixels
  sketch_body:
    seq:
      - id: num_shapes
        type: u2
      - id: shapes
        type: shape
        repeat: expr
        repeat-expr: num_shapes
  shape:
    seq:
      - id: type
        type: u1
        enum: shape_type
      - id: pen
        type: u1
      - id: len_geometry
        type: u2
      - id: geometry
        size: len_geometry
        type:
          switch-on: type
          cases:
            'shape_type::line': line_geometry
            'shape_type::rectangle': rectangle_geometry
            'shape_type::ellipse': ellipse_geometry
            'shape_type::polyline': polyline_geometry
            'shape_type::label': label_geometry
  point:
    seq:
      - id: x
        type: s2
      - id: y
        type: s2
  line_geometry:
    seq:
      - id: start
        type: point
      - id: end
        type: point
  rectangle_geometry:
    seq:
      - id: origin
        type: point
      - id: width
        type: u2
      - id: height
        type: u2
      - id: fill
        type: u1
  ellipse_geometry:
    seq:
      - id: centre
        type: point
      - id: radius_x
        type: u2
      - id: radius_y
        type: u2
  polyline_geometry:
    seq:
      - id: is_closed
        type: u1
        valid:
          max: 1
      - id: num_points
        type: u2
        valid:
          min: 2
      - id: points
        type: point
        repeat: expr
        repeat-expr: num_points
  label_geometry:
    seq:
      - id: anchor
        type: point
      - id: text
        type: pstr
  table_body:
    seq:
      - id: num_rows
        type: u2
        valid:
          min: 1
      - id: num_cols
        type: u1
        valid:
          min: 1
      - id: col_widths
        type: u2
        repeat: expr
        repeat-expr: num_cols
      - id: num_cells
        type: u2
      - id: cells
        type: cell
        repeat: expr
        repeat-expr: num_cells
  cell:
    seq:
      - id: row
        type: u2
      - id: col
        type: u1
      - id: type
        type: u1
        enum: cell_type
      - id: value
        type:
          switch-on: type
          cases:
            'cell_type::integer': integer_value
            'cell_type::money': money_value
            'cell_type::text': pstr
            'cell_type::date': date_value
            'cell_type::boolean': boolean_value
            'cell_type::real': real_value
  integer_value:
    seq:
      - id: number
        type: s4
  money_value:
    seq:
      - id: hundredths
        type: s4
  date_value:
    seq:
      - id: day
        type: b5
      - id: month
        type: b4
      - id: years_since_1980
        type: b7
    instances:
      year:
        value: 1980 + years_since_1980
  boolean_value:
    seq:
      - id: flag
        type: u1
        valid:
          max: 1
  real_value:
    seq:
      - id: number
        type: f8
  font_list_body:
    seq:
      - id: num_fonts
        type: u1
        valid:
          min: 1
      - id: fonts
        type: font
        repeat: expr
        repeat-expr: num_fonts
  font:
    seq:
      - id: family
        type: u1
        enum: font_family
      - id: size_half_points
        type: u1
        valid:
          min: 2
      - id: name
        type: pstr
  doc_info_body:
    seq:
      - id: has_title
        type: b1
      - id: has_author
        type: b1
      - id: has_created
        type: b1
      - id: has_comment
        type: b1
      - id: reserved_present
        type: b4
        valid: 0
      - id: title
        type: pstr
        if: has_title
      - id: author
        type: pstr
        if: has_author
      - id: created
        type: u4
        if: has_created
        doc: Seconds since 1970-01-01.
      - id: comment
        type: pstr
        if: has_comment
