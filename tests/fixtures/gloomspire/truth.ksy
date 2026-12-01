meta:
  id: gloomspire_save
  title: Gloomspire saved game
  file-extension: gsv
  endian: le
  bit-endian: le
  encoding: ASCII
doc: |
  Correct description of the format in spec.md. The header locates a directory,
  and each directory entry locates one slot. Slots and the directory together
  cover the whole file after the header.
seq:
  - id: header
    type: header
instances:
  directory:
    pos: header.ofs_directory
    type: dir_entry
    repeat: expr
    repeat-expr: header.num_entries
types:
  header:
    seq:
      - id: magic
        contents: [0x47, 0x53, 0x50, 0x52, 0x1a]
      - id: version
        type: u1
        valid:
          any-of: [1, 2]
      - id: hardcore
        type: b1
      - id: cheated
        type: b1
      - id: reserved_flags
        type: b14
        valid: 0
      - id: checksum
        type: u2
        doc: Sum of all bytes from offset 32 to the end of the file, modulo 65536.
      - id: ofs_directory
        type: u4
        valid:
          min: 32
      - id: num_entries
        type: u1
      - id: current_map
        type: u1
        doc: The id (not the directory position) of the map the hero is on.
      - id: save_count
        type: u2
      - id: name
        type: name_buffer
        size: 14
  name_buffer:
    seq:
      - id: text
        type: str
        terminator: 0
      - id: residue
        size-eos: true
        doc: Whatever was left in the buffer after the terminator.
  dir_entry:
    seq:
      - id: kind
        type: u1
        enum: chunk_kind
      - id: id
        type: u1
        doc: Map id for maps and bestiaries, otherwise meaningless.
      - id: ofs_slot
        type: u4
      - id: len_payload
        type: u2
      - id: len_slot
        type: u2
        valid:
          min: len_payload
    instances:
      slot:
        pos: ofs_slot
        io: _root._io
        size: len_slot
        type: slot
      is_current_map:
        value: kind == chunk_kind::map and id == _root.header.current_map
  slot:
    seq:
      - id: body
        size: _parent.len_payload
        type:
          switch-on: _parent.kind
          cases:
            'chunk_kind::free': free_data
            'chunk_kind::hero': hero
            'chunk_kind::map': level_map
            'chunk_kind::bestiary': bestiary
            'chunk_kind::journal': journal
            'chunk_kind::options': options
            'chunk_kind::strings': string_table
      - id: slack
        size-eos: true
  free_data:
    seq:
      - id: data
        size-eos: true
  hero:
    seq:
      - id: hero_class
        type: u1
        enum: hero_class
      - id: level
        type: u1
      - id: hp
        type: u2
      - id: max_hp
        type: u2
      - id: mana
        type: u2
      - id: gold
        type: u4
      - id: gems
        type: u2
        if: _root.header.version >= 2
      - id: turns
        type: u4
      - id: strength
        type: u1
      - id: intellect
        type: u1
      - id: wisdom
        type: u1
      - id: dexterity
        type: u1
      - id: constitution
        type: u1
      - id: x
        type: u1
      - id: y
        type: u1
      - id: facing
        type: u1
        enum: direction
      - id: num_items
        type: u1
      - id: items
        type: item
        repeat: expr
        repeat-expr: num_items
  item:
    seq:
      - id: category
        type: u1
        enum: item_category
      - id: proto
        type: u1
      - id: identified
        type: b1
      - id: cursed
        type: b1
      - id: has_charges
        type: b1
      - id: has_enchant
        type: b1
      - id: has_name
        type: b1
      - id: equipped
        type: b1
      - id: has_quantity
        type: b1
      - id: reserved
        type: b1
        valid: false
      - id: enchant
        type: s1
        if: has_enchant
      - id: charges
        type: u1
        if: has_charges
      - id: quantity
        type: u1
        if: has_quantity
      - id: name_ref
        type: u2
        if: has_name
        doc: String table index, 0xffff for none.
  level_map:
    seq:
      - id: width
        type: u1
        valid:
          min: 1
          max: 128
      - id: height
        type: u1
        valid:
          min: 1
          max: 128
      - id: theme
        type: u1
        enum: theme
      - id: has_fog
        type: b1
      - id: has_triggers
        type: b1
      - id: dark
        type: b1
      - id: reserved
        type: b5
        valid: 0
      - id: name_ref
        type: u2
      - id: len_tiles
        type: u2
      - id: tiles
        type: tile_stream
        size: len_tiles
      - id: fog_seen
        type: b1
        repeat: expr
        repeat-expr: width * height
        if: has_fog
        doc: One bit per tile in row-major order, least significant bit first.
      - id: fog_padding
        type: b1
        repeat: expr
        repeat-expr: (8 - (width * height) % 8) % 8
        if: has_fog
      - id: num_triggers
        type: u1
        if: has_triggers
      - id: triggers
        type: trigger
        repeat: expr
        repeat-expr: num_triggers
        if: has_triggers
  tile_stream:
    seq:
      - id: tokens
        type: tile_token
        repeat: eos
  tile_token:
    seq:
      - id: is_run_and_count
        type: u1
      - id: run_tile
        type: u1
        enum: tile
        if: is_run
      - id: literal_tiles
        type: u1
        enum: tile
        repeat: expr
        repeat-expr: num_literal_tiles
        if: not is_run
    instances:
      is_run:
        value: (is_run_and_count & 0x80) != 0
      run_length:
        value: (is_run_and_count & 0x7f) + 2
        if: is_run
      num_literal_tiles:
        value: is_run_and_count + 1
        if: not is_run
  trigger:
    seq:
      - id: x
        type: u1
      - id: y
        type: u1
      - id: kind
        type: u1
        enum: trigger_kind
      - id: body
        type:
          switch-on: kind
          cases:
            'trigger_kind::teleport': teleport
            'trigger_kind::door': door
            'trigger_kind::message': message
            'trigger_kind::trap': trap
  teleport:
    seq:
      - id: dest_map
        type: u1
      - id: dest_x
        type: u1
      - id: dest_y
        type: u1
  door:
    seq:
      - id: key_proto
        type: u1
      - id: lock_strength
        type: u1
  message:
    seq:
      - id: text_ref
        type: u2
  trap:
    seq:
      - id: damage
        type: u1
      - id: armed
        type: u1
  bestiary:
    seq:
      - id: num_monsters
        type: u2
      - id: monsters
        type: monster
        repeat: expr
        repeat-expr: num_monsters
  monster:
    seq:
      - id: species
        type: u1
        enum: species
      - id: mood
        type: u1
        enum: mood
      - id: x
        type: u1
      - id: y
        type: u1
      - id: hp
        type: s2
        doc: Signed. Negative values record how far past death a blow went.
      - id: home_x
        type: u1
      - id: home_y
        type: u1
      - id: is_poisoned
        type: b1
      - id: stunned
        type: b1
      - id: invisible
        type: b1
      - id: has_loot
        type: b1
      - id: reserved
        type: b4
        valid: 0
      - id: poison_turns
        type: u1
        if: is_poisoned
      - id: loot
        type: item
        if: has_loot
  journal:
    seq:
      - id: num_entries
        type: u1
      - id: entries
        type: journal_entry
        repeat: expr
        repeat-expr: num_entries
  journal_entry:
    seq:
      - id: turn
        type: u4
      - id: topic
        type: u1
        enum: topic
      - id: len_text_short
        type: u1
      - id: len_text_long
        type: u2
        if: len_text_short == 0xff
      - id: text
        type: str
        size: len_text
    instances:
      len_text:
        value: 'len_text_short == 0xff ? len_text_long : len_text_short'
  options:
    seq:
      - id: music_volume
        type: u1
      - id: sound_volume
        type: u1
      - id: difficulty
        type: u1
        enum: difficulty
      - id: key_codes
        type: u1
        repeat: expr
        repeat-expr: 8
      - id: num_scores
        type: u1
      - id: scores
        type: score
        repeat: expr
        repeat-expr: num_scores
  score:
    seq:
      - id: who
        type: str
        size: 8
        doc: Padded on the right with spaces.
      - id: points
        type: u4
      - id: depth
        type: u1
      - id: hero_class
        type: u1
        enum: hero_class
  string_table:
    seq:
      - id: num_strings
        type: u2
      - id: strings
        type: pstring
        repeat: expr
        repeat-expr: num_strings
  pstring:
    seq:
      - id: len_text
        type: u1
      - id: text
        type: str
        size: len_text
enums:
  chunk_kind:
    0x00: free
    0x42: bestiary
    0x48: hero
    0x4a: journal
    0x4d: map
    0x4f: options
    0x54: strings
  hero_class:
    0: warrior
    1: mage
    2: thief
    3: cleric
  direction:
    0: north
    1: east
    2: south
    3: west
  item_category:
    0: weapon
    1: armor
    2: potion
    3: scroll
    4: wand
    5: ring
    6: key
    7: relic
  theme:
    0: crypt
    1: cavern
    2: sewer
    3: keep
    4: forge
  tile:
    0: floor
    1: wall
    2: door
    3: water
    4: lava
    5: stairs_up
    6: stairs_down
    7: chest
    8: altar
    9: rubble
  trigger_kind:
    0: teleport
    1: door
    2: message
    3: trap
  species:
    0: rat
    1: bat
    2: skeleton
    3: ghoul
    4: kobold
    5: slime
    6: wraith
    7: troll
    8: mimic
    9: warden
  mood:
    0: asleep
    1: wandering
    2: hunting
    3: fleeing
    4: dead
  topic:
    0: note
    1: quest
    2: lore
    3: omen
  difficulty:
    0: gentle
    1: normal
    2: grim
