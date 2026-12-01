meta:
  id: soup_substream
seq:
  - id: body
    size-eos: true
    type: inner
types:
  inner:
    seq:
      - id: values
        type: u1
        repeat: eos
