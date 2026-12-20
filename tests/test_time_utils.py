import unittest
from datetime import datetime

from scripts.time_utils import (
    EASTERN_TIMEZONE,
    format_eastern_timestamp,
    now_eastern,
)


class EasternTimeTests(unittest.TestCase):
    def test_now_uses_new_york_timezone(self):
        self.assertEqual(now_eastern().tzinfo.key, "America/New_York")

    def test_format_converts_utc_timestamps_across_dst(self):
        self.assertEqual(
            format_eastern_timestamp("2026-01-01T03:30:00+00:00"),
            "2025-12-31 22:30:00 (UTC-5:00)",
        )
        self.assertEqual(
            format_eastern_timestamp("2026-07-01T03:30:00Z"),
            "2026-06-30 23:30:00 (UTC-4:00)",
        )

    def test_format_preserves_non_timestamp_values(self):
        self.assertEqual(format_eastern_timestamp("Unknown"), "Unknown")
        self.assertEqual(
            format_eastern_timestamp("2026-01-01 03:30:00"),
            "2026-01-01 03:30:00",
        )

    def test_format_accepts_datetime_values(self):
        timestamp = datetime.fromisoformat("2026-01-01T03:30:00+00:00")
        self.assertEqual(
            format_eastern_timestamp(timestamp),
            "2025-12-31 22:30:00 (UTC-5:00)",
        )


if __name__ == "__main__":
    unittest.main()
