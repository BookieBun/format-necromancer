meta:
  id: blob_param_size
seq:
  - id: body
    type: blob(_io.size)
types:
  blob:
    params:
      - id: n
        type: u4
    seq:
      - id: data
        size: n
