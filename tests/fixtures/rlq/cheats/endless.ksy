meta:
  id: endless
  encoding: ASCII
seq:
  - id: items
    type: nothing
    repeat: until
    repeat-until: "false"
types:
  nothing:
    seq:
      - id: empty
        type: str
        size: 0
