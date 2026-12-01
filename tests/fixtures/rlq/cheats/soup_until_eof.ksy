meta:
  id: soup_until_eof
seq:
  - id: values
    type: u1
    repeat: until
    repeat-until: _io.eof
