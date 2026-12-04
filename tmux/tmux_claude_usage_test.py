"""Tests for tmux_claude_usage.py, run by `nix flake check` (see flake.nix)
or directly: `python3 -m unittest tmux/tmux_claude_usage_test.py`.

Time, timezone and active hours are pinned, so results don't depend on when
or where this runs.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tmux_claude_usage import WEEKEND, active, segment, windows  # noqa: E402

UTC = timezone.utc
UTC1 = timezone(timedelta(hours=1))
HOUR = 3600
DAY = 24 * HOUR

# Monday 2026-11-02 12:00 UTC.
NOON = datetime(2026, 11, 2, 12, tzinfo=UTC).timestamp()

UNTOUCHED_24H = ("24h", 0, None, "default")
UNTOUCHED_7D = ("7d", 0, "7d0h", "default")


def window(used, resets_at):
    return {"used_percentage": used, "resets_at": resets_at}


def one_day(now, used, resets_at, tz=UTC, active=(8, 17)):
    """The 24h window's (label, percent, left, color) for this reading."""
    usage = {"one_day": window(used, resets_at)}
    return windows(usage, now, tz=tz, active_hours={"one_day": active})[0]


class Display(unittest.TestCase):
    def test_keeps_tmux_markup(self):
        usage = {"one_day": window(10, NOON + 8040)}
        self.assertEqual(
            segment(usage, NOON, tz=UTC),
            " #[fg=#d77757]24h #[fg=default]10%#[fg=default]"
            " #[fg=#d77757]7d #[fg=default]0%#[fg=default]"
            " #[dim]7d0h#[nodim] ",
        )

    def test_missing_windows_show_as_untouched(self):
        self.assertEqual(
            windows({}, NOON, tz=UTC), [UNTOUCHED_24H, UNTOUCHED_7D]
        )

    def test_expired_windows_show_as_untouched(self):
        usage = {
            "one_day": window(95, NOON - 1),
            "seven_day": window(95, NOON),
        }
        self.assertEqual(
            windows(usage, NOON, tz=UTC), [UNTOUCHED_24H, UNTOUCHED_7D]
        )

    def test_formats_time_left(self):
        usage = {
            "five_hour": window(10, NOON + 59 * 60),
            "seven_day": window(10.4, NOON + 3 * DAY + 5 * HOUR + 59 * 60),
        }
        self.assertEqual(
            windows(usage, NOON, tz=UTC),
            [
                ("5h", 10, "59m", "default"),
                UNTOUCHED_24H,
                ("7d", 10, "3d5h", "default"),
            ],
        )

    def test_shows_5h_while_reported(self):
        usage = {"five_hour": window(4, NOON + 4 * HOUR)}
        self.assertEqual(
            windows(usage, NOON, tz=UTC),
            [("5h", 4, "4h0m", "default"), UNTOUCHED_24H, UNTOUCHED_7D],
        )

    def test_hides_5h_once_reset(self):
        usage = {"five_hour": window(4, NOON)}
        self.assertEqual(
            windows(usage, NOON, tz=UTC), [UNTOUCHED_24H, UNTOUCHED_7D]
        )

    def test_rounds_halves_up(self):
        self.assertEqual(one_day(NOON, 10.5, NOON + 4 * HOUR)[1], 11)

    def test_over_budget_shows_past_100(self):
        self.assertEqual(
            one_day(NOON, 140, NOON + 4 * HOUR)[1:], (140, None, "red")
        )


class Pace(unittest.TestCase):
    # The 24h window from Monday 00:00 has 9 work hours, 08:00-17:00, and is
    # halfway through them at 12:30: projected = 2 × used.
    DAY_END = NOON + 12 * HOUR
    HALF = NOON + 1800

    def test_below_70_percent_projected_is_uncolored(self):
        self.assertEqual(one_day(self.HALF, 34.9, self.DAY_END)[3], "default")

    def test_from_70_percent_projected_is_yellow(self):
        self.assertEqual(one_day(self.HALF, 35, self.DAY_END)[3], "yellow")

    def test_from_90_percent_projected_is_red(self):
        self.assertEqual(one_day(self.HALF, 45, self.DAY_END)[3], "red")

    # 10 minutes in counts as a quarter elapsed: projected = 4 × used.
    EARLY = NOON - 4 * HOUR + 600

    def test_early_burst_counts_as_a_quarter_elapsed(self):
        self.assertEqual(one_day(self.EARLY, 20, self.DAY_END)[3], "yellow")
        self.assertEqual(one_day(self.EARLY, 23, self.DAY_END)[3], "red")

    def test_after_work_pace_is_the_usage(self):
        # Monday 18:00: by clock time, 18h of 24h elapsed would make it 80%
        # projected.
        now = NOON + 6 * HOUR
        self.assertEqual(one_day(now, 60, self.DAY_END)[3], "default")
        self.assertEqual(one_day(now, 70, self.DAY_END)[3], "yellow")

    def test_24h_paces_over_work_hours_by_default(self):
        # 5 of 10 work hours (07:00-17:00) have passed by noon: projected =
        # 2 × used. By awake hours (5 of 17) 34.9% would be red.
        for used, expected in [(34.9, "default"), (35, "yellow")]:
            usage = {"one_day": window(used, self.DAY_END)}
            self.assertEqual(windows(usage, NOON, tz=UTC)[0][3], expected)

    def test_7d_paces_over_awake_hours_by_default(self):
        # Started Thursday 17:00 UTC: by Monday noon, its awake hours
        # (07:00-24:00) have passed but for Monday 12:00-24:00, Tuesday,
        # Wednesday and Thursday 07:00-17:00: 35.8 of 91.8 weighted hours.
        # Unweighted, 63 of 119 would leave 37% uncolored.
        resets_at = NOON + 3 * DAY + 5 * HOUR
        for used, expected in [(27.2, "default"), (27.3, "yellow")]:
            usage = {"seven_day": window(used, resets_at)}
            self.assertEqual(windows(usage, NOON, tz=UTC)[1][3], expected)

    def test_7d_expects_little_use_at_the_weekend(self):
        # A week from Monday 07:00 UTC: 85 of its 91.8 weighted hours have
        # passed by Friday 24:00. Unweighted, 85 of 119 would make 65% red.
        resets_at = NOON + 7 * DAY - 5 * HOUR
        friday_end = NOON + 4 * DAY + 12 * HOUR
        for used, expected in [(64, "default"), (65, "yellow")]:
            usage = {"seven_day": window(used, resets_at)}
            self.assertEqual(
                windows(usage, friday_end, tz=UTC)[1][3], expected
            )

    def test_24h_paces_over_work_hours_at_weekends(self):
        # Saturday noon: 5 of 10 work hours, both weighted alike.
        now, day_end = NOON + 5 * DAY, NOON + 5 * DAY + 12 * HOUR
        self.assertEqual(one_day(now, 34.9, day_end, active=(7, 17))[3],
                         "default")
        self.assertEqual(one_day(now, 35, day_end, active=(7, 17))[3],
                         "yellow")


class ActiveHours(unittest.TestCase):
    MIDNIGHT = datetime(2026, 11, 2, tzinfo=UTC).timestamp()

    def test_counts_active_hours(self):
        self.assertEqual(
            active(self.MIDNIGHT, self.MIDNIGHT + 2 * DAY, UTC, (7, 0)),
            34 * HOUR,
        )

    def test_counts_active_hours_wrapping_past_midnight(self):
        # Tuesday 00:00-06:00, 22:00-06:00 and 22:00-24:00.
        tuesday = self.MIDNIGHT + DAY
        self.assertEqual(
            active(tuesday, tuesday + 2 * DAY, UTC, (22, 6)),
            16 * HOUR,
        )

    def test_counts_partial_active_hours(self):
        self.assertEqual(
            active(self.MIDNIGHT + 5 * HOUR, self.MIDNIGHT + 23 * HOUR, UTC,
                   (6, 22)),
            16 * HOUR,
        )

    def test_same_hour_twice_is_never_active(self):
        self.assertEqual(
            active(self.MIDNIGHT, self.MIDNIGHT + 2 * DAY, UTC, (0, 0)), 0
        )

    def test_weekend_hours_count_less(self):
        # Friday 07:00-24:00 and Saturday's.
        friday = self.MIDNIGHT + 4 * DAY
        self.assertAlmostEqual(
            active(friday, friday + 2 * DAY, UTC, (7, 0)),
            (17 + 17 * WEEKEND) * HOUR,
        )

    def test_hours_count_by_the_day_they_start(self):
        # Sunday 22:00-Monday 06:00 is Sunday's, Monday 22:00-24:00 Monday's.
        self.assertAlmostEqual(
            active(self.MIDNIGHT, self.MIDNIGHT + DAY, UTC, (22, 6)),
            (6 * WEEKEND + 2) * HOUR,
        )

    def test_active_hours_may_wrap_past_midnight(self):
        # Tuesday 05:00, in a 24h window from Monday 07:00 to Tuesday 07:00.
        # Active 07:00-24:00, all 17 active hours have passed (66%
        # projected); active 06:00-22:00, 15 of 16 have (70.4%).
        now, resets_at = NOON + 17 * HOUR, NOON + 19 * HOUR
        self.assertEqual(
            one_day(now, 66, resets_at, active=(7, 0))[3], "default"
        )
        self.assertEqual(
            one_day(now, 66, resets_at, active=(6, 22))[3], "yellow"
        )

    def test_all_idle_window_falls_back_to_clock_time(self):
        # Idle round the clock, 6h of 24h elapsed: 4 × used.
        self.assertEqual(
            one_day(NOON, 20, NOON + 18 * HOUR, active=(0, 0))[3], "yellow"
        )

    def test_active_hours_follow_the_timezone(self):
        # Monday 16:30 UTC, in a 24h window from Monday 00:00 UTC: 8.5 of its
        # 9 work hours have passed in UTC (73.1% projected), but work ends
        # at 16:00 UTC in UTC+1, so all 9 have (69%).
        now, resets_at = NOON + 4 * HOUR + 1800, NOON + 12 * HOUR
        self.assertEqual(one_day(now, 69, resets_at)[3], "yellow")
        self.assertEqual(one_day(now, 69, resets_at, tz=UTC1)[3], "default")

    def test_active_hours_follow_dst_changes(self):
        # Sweden leaves DST on Sunday 2026-10-25 at 03:00, so 00:00-07:00
        # that night lasts 8 hours.
        stockholm = ZoneInfo("Europe/Stockholm")
        start = datetime(2026, 10, 24, 12, tzinfo=stockholm).timestamp()
        end = datetime(2026, 10, 25, 12, tzinfo=stockholm).timestamp()
        self.assertAlmostEqual(
            active(start, end, stockholm, (0, 7)), 8 * HOUR * WEEKEND
        )


class Main(unittest.TestCase):
    SCRIPT = os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "tmux_claude_usage.py"
    )

    def run_script(self, cache_home):
        return subprocess.run(
            [sys.executable, self.SCRIPT],
            env={**os.environ, "XDG_CACHE_HOME": cache_home},
            capture_output=True, text=True, check=True,
        ).stdout

    def test_no_cache_prints_nothing(self):
        with tempfile.TemporaryDirectory() as cache_home:
            self.assertEqual(self.run_script(cache_home), "")

    def test_prints_segment_from_cache(self):
        with tempfile.TemporaryDirectory() as cache_home:
            with open(os.path.join(cache_home, "claude-usage.json"), "w") as f:
                json.dump({}, f)
            self.assertEqual(
                self.run_script(cache_home),
                " #[fg=#d77757]24h #[fg=default]0%#[fg=default]"
                " #[fg=#d77757]7d #[fg=default]0%#[fg=default]"
                " #[dim]7d0h#[nodim] \n",
            )


if __name__ == "__main__":
    unittest.main()
