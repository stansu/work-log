"""Unit tests for the pure helpers in tools/wl.py.

The tool is intentionally a single zero-dependency file. Tests import it by
path and cover time arithmetic, month boundaries and configuration parsing;
no network access or company account is required.
"""

import datetime as dt
import importlib.util
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("work_log_wl", ROOT / "tools" / "wl.py")
wl = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(wl)

CFG = {
    "workHours": 8,
    "earliestIn": "08:00",
    "lunchStart": "12:00",
    "lunchEnd": "13:30",
}


class MonthTests(unittest.TestCase):
    def test_normal_month(self):
        self.assertEqual(wl.month_bounds("2026-02"), ("2026-02-01", "2026-02-28"))

    def test_leap_february(self):
        self.assertEqual(wl.month_bounds("2024-02"), ("2024-02-01", "2024-02-29"))

    def test_december_rolls_over(self):
        self.assertEqual(wl.month_bounds("2026-12"), ("2026-12-01", "2026-12-31"))

    def test_month_is_first_seven_chars(self):
        self.assertEqual(wl.month_of("2026-11-05"), "2026-11")


class TimeParsingTests(unittest.TestCase):
    def test_hm_parses_valid(self):
        self.assertEqual(wl._hm("08:45", dt.time(0, 0)), dt.time(8, 45))

    def test_hm_falls_back(self):
        self.assertEqual(wl._hm("bad", dt.time(8, 0)), dt.time(8, 0))
        self.assertEqual(wl._hm(None, dt.time(8, 0)), dt.time(8, 0))

    def test_fmt_ts_passthrough_and_empty(self):
        self.assertIsNone(wl.fmt_ts(None))
        self.assertEqual(wl.fmt_ts("08:00"), "08:00")


class ComputeOutTests(unittest.TestCase):
    day = dt.date(2026, 1, 5)

    def test_documented_examples(self):
        cases = {
            "07:30": dt.time(17, 30),  # early arrival is not counted
            "08:00": dt.time(17, 30),
            "08:45": dt.time(18, 15),
            "11:00": dt.time(20, 30),  # crosses lunch
            "13:30": dt.time(21, 30),
        }
        for clock_in, expected in cases.items():
            with self.subTest(clock_in=clock_in):
                self.assertEqual(wl.compute_out(clock_in, CFG, self.day), expected)

    def test_lunch_is_not_counted(self):
        # 4 hours of work starting at 11:00: 1h before lunch, 3h after 13:30.
        cfg = dict(CFG, workHours=4)
        self.assertEqual(wl.compute_out("11:00", cfg, self.day), dt.time(16, 30))

    def test_custom_settings(self):
        cfg = {"workHours": 7.5, "earliestIn": "09:00", "lunchStart": "12:00", "lunchEnd": "12:30"}
        self.assertEqual(wl.compute_out("09:00", cfg, self.day), dt.time(17, 0))


if __name__ == "__main__":
    unittest.main()
