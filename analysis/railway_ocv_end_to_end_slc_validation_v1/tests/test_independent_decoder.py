import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "code"))
import independent_decoder as decoder


class MaskRecomputationTest(unittest.TestCase):
    def test_two_adjacent_high_cells(self):
        samples = [
            {"row": 0, "col": 0, "i": 100, "q": 0, "power": 10000},
            {"row": 0, "col": 1, "i": 100, "q": 0, "power": 10000},
            {"row": 1, "col": 0, "i": 10, "q": 0, "power": 100},
            {"row": 1, "col": 1, "i": 10, "q": 0, "power": 100},
            {"row": 1, "col": 2, "i": 10, "q": 0, "power": 100},
        ]
        result = decoder.recompute_mask_ocv(samples)
        self.assertEqual(result["mask_status"], "AVAILABLE")
        self.assertEqual(result["A"], 2)
        self.assertAlmostEqual(result["D"], 1.0)
        self.assertEqual(result["F"], 1)
        self.assertAlmostEqual(result["gamma2"], 1.0)

    def test_single_cell_is_not_qualified(self):
        samples = [
            {"row": 0, "col": 0, "i": 100, "q": 0, "power": 10000},
            {"row": 0, "col": 1, "i": 10, "q": 0, "power": 100},
            {"row": 0, "col": 2, "i": 10, "q": 0, "power": 100},
        ]
        result = decoder.recompute_mask_ocv(samples)
        self.assertEqual(result["mask_status"], "NO_QUALIFIED_ECHO")

    def test_two_disconnected_components(self):
        samples = [
            {"row": 0, "col": 0, "i": 100, "q": 0, "power": 10000},
            {"row": 0, "col": 1, "i": 100, "q": 0, "power": 10000},
            {"row": 3, "col": 3, "i": 100, "q": 0, "power": 10000},
            {"row": 3, "col": 4, "i": 100, "q": 0, "power": 10000},
            {"row": 5, "col": 5, "i": 10, "q": 0, "power": 100},
            {"row": 5, "col": 6, "i": 10, "q": 0, "power": 100},
            {"row": 5, "col": 7, "i": 10, "q": 0, "power": 100},
            {"row": 6, "col": 5, "i": 10, "q": 0, "power": 100},
            {"row": 6, "col": 6, "i": 10, "q": 0, "power": 100},
        ]
        result = decoder.recompute_mask_ocv(samples)
        self.assertEqual(result["F"], 2)
        self.assertEqual(result["A"], 4)


class TiffLayoutTest(unittest.TestCase):
    def test_minimal_layout(self):
        import struct
        little = "<"
        width, height = 2, 1
        strip = struct.pack("<hh", 10, 0) + struct.pack("<hh", 20, 5)
        entries = [
            (256, 3, 1, width), (257, 3, 1, height), (258, 3, 1, 32),
            (259, 3, 1, 1), (262, 3, 1, 1),
            (273, 4, 1, None), (277, 3, 1, 1), (278, 3, 1, 1),
            (279, 4, 1, len(strip)), (284, 3, 1, 1), (339, 3, 1, 5),
        ]
        ifd_offset = 8
        ifd_size = 2 + 12 * len(entries) + 4
        strip_offset = ifd_offset + ifd_size
        body = bytearray(b"II" + struct.pack("<H", 42) + struct.pack("<I", ifd_offset))
        body += struct.pack("<H", len(entries))
        for tag, kind, count, value in entries:
            body += struct.pack("<HHI", tag, kind, count)
            if tag == 273:
                body += struct.pack("<I", strip_offset)
            elif kind == 3:
                body += struct.pack("<HH", value, 0)
            else:
                body += struct.pack("<I", value)
        body += struct.pack("<I", 0)
        body += strip
        data = bytes(body)

        def fetch(offset, length):
            return data[offset:offset + length]

        layout = decoder.parse_tiff_layout(data[:1 << 20], fetch)
        self.assertEqual(layout["width"], 2)
        self.assertEqual(layout["height"], 1)
        self.assertEqual(layout["bits"], 32)
        self.assertEqual(layout["sample_format"], 5)
        self.assertEqual(layout["rows_per_strip"], 1)


if __name__ == "__main__":
    unittest.main()
