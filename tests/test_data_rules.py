import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from analyze import canonical_city, is_night_timestamp, parse_local_timestamp


class TimestampCleaningTests(unittest.TestCase):
    def test_utc_timestamp_is_converted_before_night_classification(self):
        local = parse_local_timestamp("2026-09-27T18:30:00Z")
        self.assertEqual(local, pd.Timestamp("2026-09-28 00:00:00"))
        self.assertTrue(is_night_timestamp(local))

    def test_naive_timestamp_is_interpreted_as_ist(self):
        local = parse_local_timestamp("2026-09-28 04:00:00")
        self.assertEqual(local, pd.Timestamp("2026-09-28 04:00:00"))
        self.assertFalse(is_night_timestamp(local))

    def test_night_window_ends_at_four_am(self):
        self.assertTrue(is_night_timestamp(pd.Timestamp("2026-09-28 03:59:59")))
        self.assertFalse(is_night_timestamp(pd.Timestamp("2026-09-28 04:00:00")))


class CityCleaningTests(unittest.TestCase):
    def test_city_aliases_are_canonicalized(self):
        self.assertEqual(canonical_city(" bengaluru "), "Bengaluru")
        self.assertEqual(canonical_city("BLR"), "Bengaluru")
        self.assertEqual(canonical_city("Bombay"), "Mumbai")
        self.assertEqual(canonical_city("Gurgaon"), "Gurugram")
        self.assertEqual(canonical_city("Hyd"), "Hyderabad")

    def test_unknown_city_fails_explicitly(self):
        with self.assertRaises(ValueError):
            canonical_city("Unknown City")


if __name__ == "__main__":
    unittest.main()
