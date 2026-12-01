meta:
  id: soup_wrapped
seq:
  - id: items
    type: outer
    repeat: eos
types:
  outer:
    seq:
      - id: inner
        type: inner
  inner:
    seq:
      - id: value
        type: u1
