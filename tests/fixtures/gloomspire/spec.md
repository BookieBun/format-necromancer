# Gloomspire saved game (`.gsv`)

An invented container for the saved progress of a 1990s-style dungeon crawler.

## 1. Conventions

- All multi-byte integers are little-endian. `u8`, `u16`, `u32` are unsigned;
  `s8`, `s16` are two's complement.
- Bit 0 is the least significant bit.
- All text is printable ASCII (0x20 to 0x7E).
- "Must" is a validity rule. A file that breaks one is invalid.
- A file is at most 102 400 bytes.
- Reserved bits must be 0.

## 2. File layout

A file is a 32-byte header followed by the **body**. The body holds exactly:

- one **directory**, `num_entries` x 10 bytes, starting at `ofs_directory`, and
- one **slot** per directory entry, covering
  `[ofs_slot, ofs_slot + len_slot)`.

All offsets count from the start of the file. The directory and the slots must
tile the body: every byte from offset 32 to the end of the file belongs to
exactly one of them. There are no gaps, overlaps or trailing bytes. The order in
which they appear is not fixed.

## 3. Header (32 bytes)

| Offset | Type | Field | Meaning |
|---:|---|---|---|
| 0 | 5 bytes | magic | `47 53 50 52 1A` ("GSPR", DOS end-of-file) |
| 5 | u8 | version | 1 or 2 |
| 6 | u16 | flags | bit 0 hardcore, bit 1 cheated, bits 2-15 reserved |
| 8 | u16 | checksum | sum of all bytes from offset 32 to the end, mod 65536 |
| 10 | u32 | ofs_directory | at least 32 |
| 14 | u8 | num_entries | 3 to 255 |
| 15 | u8 | current_map | **id** of the map chunk the hero is on |
| 16 | u16 | save_count | any value |
| 18 | 14 bytes | name | hero name buffer |

The name buffer holds 0 to 13 characters, then a 0x00 terminator, then residue:
the remaining bytes up to 14. The residue may hold **any** byte values; it has
no meaning.

`current_map` must equal the id of one map entry. It is not a position in the
directory.

## 4. Directory entry (10 bytes)

| Offset | Type | Field | Meaning |
|---:|---|---|---|
| 0 | u8 | kind | chunk kind, see below |
| 1 | u8 | id | map number for `M` and `B`; ignored for other kinds |
| 2 | u32 | ofs_slot | start of the slot |
| 6 | u16 | len_payload | bytes of chunk content |
| 8 | u16 | len_slot | bytes reserved; at least 1 and at least len_payload |

A slot is `len_payload` bytes of content followed by
`len_slot - len_payload` bytes of **slack**, which may have any value.

| kind | Name | Number per file | id rule |
|---|---|---|---|
| 0x00 | free (deleted) slot | any | any |
| 0x48 `H` | hero | exactly 1 | any |
| 0x4D `M` | map | at least 1 | distinct among maps |
| 0x42 `B` | bestiary | 0 or 1 per map | id of an existing map, distinct among bestiaries |
| 0x4A `J` | journal | 0 or 1 | any |
| 0x4F `O` | options | 0 or 1 | any |
| 0x54 `T` | string table | exactly 1 | any |

No other kinds exist. Directory entries may be listed in any order. For every
kind but free, the content must use exactly `len_payload` bytes. A free slot's
content is arbitrary.

A **string reference** is a u16: either an index (from 0) into the string table,
which must be in range, or 0xFFFF for "no string".

## 5. Hero (`H`) and items

| Type | Field | Rule |
|---|---|---|
| u8 | class | 0 warrior, 1 mage, 2 thief, 3 cleric |
| u8 | level | |
| u16 | hp | |
| u16 | max_hp | no relation to hp is required |
| u16 | mana | |
| u32 | gold | |
| u16 | gems | **present only if version is 2** |
| u32 | turns | |
| 5 x u8 | strength, intellect, wisdom, dexterity, constitution | |
| u8, u8 | x, y | inside the current map |
| u8 | facing | 0 north, 1 east, 2 south, 3 west |
| u8 | num_items | |
| | items | num_items item records |

### Item record

| Type | Field |
|---|---|
| u8 | category: 0 weapon, 1 armor, 2 potion, 3 scroll, 4 wand, 5 ring, 6 key, 7 relic |
| u8 | proto: item type within the category, any value |
| u8 | flags |
| s8 | enchant, if flag bit 3 |
| u8 | charges, if flag bit 2 |
| u8 | quantity, if flag bit 6 |
| u16 | name reference (custom name), if flag bit 4 |

Flags: bit 0 identified, 1 cursed, 2 has charges, 3 has enchant, 4 has name,
5 equipped, 6 has quantity, 7 reserved. Note the field order above, which is not
the bit order. **Any category may carry any combination of flags.** Optional
fields are controlled by the flags alone.

## 6. Map (`M`)

| Type | Field | Rule |
|---|---|---|
| u8 | width | 1 to 128 |
| u8 | height | 1 to 128 |
| u8 | theme | 0 crypt, 1 cavern, 2 sewer, 3 keep, 4 forge |
| u8 | flags | bit 0 has fog, 1 has triggers, 2 dark, 3-7 reserved |
| u16 | name | string reference |
| u16 | len_tiles | bytes in the tile stream |
| len_tiles | tile stream | |
| ceil(width x height / 8) | fog | if flag bit 0 |
| u8 + records | num_triggers, triggers | if flag bit 1 |

### Tile stream

Tiles, in row-major order: 0 floor, 1 wall, 2 door, 3 water, 4 lava,
5 stairs up, 6 stairs down, 7 chest, 8 altar, 9 rubble.

The stream is a sequence of tokens, each starting with a control byte `c`:

- `c` bit 7 set: a **run**. One tile byte follows, repeated `(c & 0x7F) + 2`
  times (2 to 129).
- `c` bit 7 clear: **literals**. `c + 1` tile bytes follow (1 to 128).

The tokens must decode to exactly width x height tiles and use exactly
`len_tiles` bytes. Tokens may cross row ends. Any tokenisation that decodes
correctly is valid.

### Fog

One bit per tile, row-major, bit 0 of the first byte first; 1 means seen. The
unused high bits of the last byte may have any value.

### Triggers

Each is `u8 x, u8 y, u8 kind`, then a body chosen by kind. x and y must be
inside the map.

| kind | Name | Body |
|---:|---|---|
| 0 | teleport | u8 dest_map (an existing map id), u8 dest_x, u8 dest_y (any) |
| 1 | door | u8 key_proto, u8 lock_strength |
| 2 | message | string reference |
| 3 | trap | u8 damage, u8 armed (non-zero means armed) |

`num_triggers` may be 0.

## 7. Bestiary (`B`)

`u16 num_monsters`, then that many records:

| Type | Field | Rule |
|---|---|---|
| u8 | species | 0 rat, 1 bat, 2 skeleton, 3 ghoul, 4 kobold, 5 slime, 6 wraith, 7 troll, 8 mimic, 9 warden |
| u8 | mood | 0 asleep, 1 wandering, 2 hunting, 3 fleeing, 4 dead |
| u8, u8 | x, y | inside the map with the same id |
| **s16** | hp | any value; negative values record overkill |
| u8, u8 | home_x, home_y | inside the map |
| u8 | status | bit 0 poisoned, 1 stunned, 2 invisible, 3 has loot, 4-7 reserved |
| u8 | poison_turns | if status bit 0 |
| item | loot | an item record (section 5), if status bit 3 |

## 8. Journal, options, string table

### Journal (`J`)

`u8 num_entries`, then per entry:

| Type | Field |
|---|---|
| u32 | turn |
| u8 | topic: 0 note, 1 quest, 2 lore, 3 omen |
| u8 | len_short |
| u16 | len_long, **only if len_short is 255** |
| bytes | text, of length len_long if present, else len_short |

A length of 255 or more must use the long form. A shorter length may use either
form.

### Options (`O`)

`u8 music_volume`, `u8 sound_volume`, `u8 difficulty` (0 gentle, 1 normal,
2 grim), 8 x `u8` key codes, `u8 num_scores`, then per score: 8 characters
(name, padded on the right with spaces), `u32 points`, `u8 depth`,
`u8 class` (as for the hero).

### String table (`T`)

`u16 num_strings` (at most 65535), then per string `u8 length` and that many
characters. Strings may be empty, repeated or unreferenced.

## 9. Degrees of freedom

Everything that may differ between two valid files:

**Header**

1. version (1 or 2), which also decides whether the hero has gems.
2. The hardcore and cheated flags; save_count.
3. Name length (0 to 13) and characters.
4. Name residue after the terminator: any bytes.
5. current_map: any existing map id.

(The checksum and magic are fixed by the rest of the file.)

**Layout**

6. Where the directory sits: before, between or after the slots.
7. The physical order of the slots, independent of directory order.
8. The order of directory entries, including where maps appear.
9. Slot size beyond the content (slack length) and the slack bytes.
10. Free slots: number, id, content and sizes.
11. Which optional chunks exist: bestiaries (per map), journal, options.
12. The number of maps and their ids (any distinct values 0 to 255).
13. The id of any `H`, `J`, `O` or `T` entry.

**Content**

14. Every field value within the ranges above, including negative monster hp.
15. All counts: items, monsters, triggers, journal entries, scores, strings.
16. Item flag combinations on any category; the optional fields follow.
17. Map dimensions, flags and tiles.
18. Tile tokenisation: how tiles are split into runs and literals.
19. Fog bits, including the unused bits of the last byte.
20. Presence of the trigger list (it may be present and empty) and its records.
21. Journal text lengths (including 255 bytes or more), and the length form
    used for texts under 255 bytes.
22. String references: any valid index or 0xFFFF; several fields may share one
    string, and equal strings may be stored more than once.
23. String table contents and order.
24. Monster poison and loot presence.
