import unittest

from necro.accounting import classify, summarise
from necro.sites import Loop, Site

NUMBER = Site("read_u1", "number")


class Classification(unittest.TestCase):
    def test_single_number_is_typed(self):
        self.assertEqual(classify(NUMBER, 1, None, False), "typed")

    def test_repeating_to_the_end_of_the_file_is_unbounded(self):
        self.assertEqual(classify(NUMBER, 4, Loop("eos"), False), "unbounded")

    def test_repeating_to_the_end_of_a_sized_region_is_bounded(self):
        self.assertEqual(classify(NUMBER, 1, Loop("eos"), True), "bounded")
        # R1b: multi-byte primitives repeated to EOS in a sized region are raw (bounded)
        self.assertEqual(classify(NUMBER, 4, Loop("eos"), True), "bounded")

    def test_large_literal_array_is_unbounded(self):
        self.assertEqual(classify(NUMBER, 2, Loop("literal", 4), False), "typed")
        self.assertEqual(classify(NUMBER, 2, Loop("literal", 4000), False), "unbounded")

    def test_literal_raw_sizes(self):
        self.assertEqual(classify(Site("read_bytes", "const", 16), 16, None, False), "fixed")
        self.assertEqual(classify(Site("read_bytes", "const", 17), 17, None, False), "unbounded")

    def test_size_from_a_parsed_field_is_bounded(self):
        self.assertEqual(classify(Site("read_bytes", "field"), 900, None, False), "bounded")
    
    def test_repeat_eos_multi_byte_in_bounded_stream_is_raw(self):
        """R1b: repeat-eos of multi-byte primitives counts as raw data."""
        # Single-byte arrays stay bounded
        self.assertEqual(classify(Site("read_u1", "number"), 1, Loop("eos"), True), "bounded")
        # Multi-byte arrays become bounded (raw) instead of typed
        self.assertEqual(classify(Site("read_u2", "number"), 2, Loop("eos"), True), "bounded")
        self.assertEqual(classify(Site("read_u4", "number"), 4, Loop("eos"), True), "bounded")
        self.assertEqual(classify(Site("read_u8", "number"), 8, Loop("eos"), True), "bounded")
        # In unbounded streams, still unbounded
        self.assertEqual(classify(Site("read_u4", "number"), 4, Loop("eos"), False), "unbounded")


class Summary(unittest.TestCase):
    def test_overlaps_are_counted_once(self):
        result = summarise(bytes(8), [(0, 4, "typed"), (0, 4, "typed"), (2, 6, "unbounded")])
        self.assertEqual(result["counts"]["typed"], 4)
        self.assertEqual(result["counts"]["unbounded"], 2)
        self.assertEqual(result["counts"]["undeclared"], 2)
        self.assertEqual(sum(result["counts"].values()), 8)
        self.assertEqual(result["overlapping"], 4)

    def test_undescribed_zero_bytes_are_told_apart_from_data(self):
        result = summarise(b"\x01\x00\x00\x07", [(0, 1, "typed")])
        self.assertEqual(result["undeclared_nonzero"], 1)
        self.assertEqual(result["first_undeclared_nonzero"], 3)


if __name__ == "__main__":
    unittest.main()
