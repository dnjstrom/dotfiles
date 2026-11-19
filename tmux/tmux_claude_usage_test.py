"""Tests for tmux_claude_usage.py, run by `nix flake check` (see flake.nix)
or directly: `python3 -m unittest tmux/tmux_claude_usage_test.py`.

Time, timezone and sleep hours are pinned, so results don't depend on when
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
from tmux_claude_usage import asleep, segment, windows  # noqa: E402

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


def one_day(now, used, resets_at, tz=UTC, sleep_from=0, sleep_to=7):
    """The 24h window's (label, percent, left, color) for this reading."""
    usage = {"one_day": window(used, resets_at)}
    return windows(
        usage, now, tz=tz, sleep_from=sleep_from, sleep_to=sleep_to
    )[0]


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
    # The 24h window from Monday 07:00 has 17 awake hours, and is halfway
    # through them at 15:30: projected = 2 × used.
    DAY_END = NOON + 19 * HOUR
    HALF = NOON + 3 * HOUR + 1800

    def test_below_70_percent_projected_is_uncolored(self):
        self.assertEqual(one_day(self.HALF, 34.9, self.DAY_END)[3], "default")

    def test_from_70_percent_projected_is_yellow(self):
        self.assertEqual(one_day(self.HALF, 35, self.DAY_END)[3], "yellow")

    def test_from_90_percent_projected_is_red(self):
        self.assertEqual(one_day(self.HALF, 45, self.DAY_END)[3], "red")

    # 10 minutes in counts as a quarter elapsed: projected = 4 × used.
    EARLY = NOON - 5 * HOUR + 600

    def test_early_burst_counts_as_a_quarter_elapsed(self):
        self.assertEqual(one_day(self.EARLY, 20, self.DAY_END)[3], "yellow")
        self.assertEqual(one_day(self.EARLY, 23, self.DAY_END)[3], "red")


class Sleep(unittest.TestCase):
    MIDNIGHT = datetime(2026, 11, 2, tzinfo=UTC).timestamp()

    def test_counts_sleep_hours(self):
        self.assertEqual(
            asleep(self.MIDNIGHT, self.MIDNIGHT + 2 * DAY, UTC, 0, 7),
            14 * HOUR,
        )

    def test_counts_sleep_hours_wrapping_past_midnight(self):
        # 00:00-06:00, 22:00-06:00 and 22:00-24:00.
        self.assertEqual(
            asleep(self.MIDNIGHT, self.MIDNIGHT + 2 * DAY, UTC, 22, 6),
            16 * HOUR,
        )

    def test_counts_partial_nights(self):
        self.assertEqual(
            asleep(self.MIDNIGHT + 5 * HOUR, self.MIDNIGHT + 23 * HOUR, UTC,
                   22, 6),
            2 * HOUR,
        )

    def test_sleep_hours_dont_count_as_elapsed(self):
        # Monday 01:00, in a 24h window from Sunday 07:00 to Monday 07:00.
        # Its only awake hours, 07:00-24:00, are behind us, so the pace is
        # the final usage (by clock time, 18h of 24h elapsed would make it
        # 80% projected).
        self.assertEqual(
            one_day(NOON - 11 * HOUR, 60, NOON - 5 * HOUR)[3], "default"
        )

    def test_sleep_hours_may_wrap_past_midnight(self):
        # Monday 05:00 in the same window. Sleeping 00:00-07:00, all 17 awake
        # hours have passed (66% projected); sleeping 22:00-06:00, 15 of 16
        # have (70.4%).
        now, resets_at = NOON - 7 * HOUR, NOON - 5 * HOUR
        self.assertEqual(one_day(now, 66, resets_at)[3], "default")
        self.assertEqual(
            one_day(now, 66, resets_at, sleep_from=22, sleep_to=6)[3],
            "yellow",
        )

    def test_all_asleep_window_falls_back_to_clock_time(self):
        # Sleeping round the clock, 6h of 24h elapsed: 4 × used.
        self.assertEqual(
            one_day(NOON, 20, NOON + 18 * HOUR, sleep_from=0, sleep_to=0)[3],
            "yellow",
        )

    def test_7d_pace_counts_only_awake_hours(self):
        # Started Thursday 17:00 UTC: 63 of its 7 × 17 = 119 awake hours
        # have passed by Monday noon.
        resets_at = NOON + 3 * DAY + 5 * HOUR
        for used, expected in [(37, "default"), (38, "yellow")]:
            usage = {"seven_day": window(used, resets_at)}
            self.assertEqual(
                windows(usage, NOON, tz=UTC, sleep_from=0, sleep_to=7)[1][3],
                expected,
            )

    def test_sleep_hours_follow_the_timezone(self):
        # Monday 23:30 UTC, in a 24h window from Monday 07:00 UTC: 16.5 of
        # its 17 awake hours have passed in UTC (68% projected), but sleep
        # starts at 23:00 UTC in UTC+1, leaving 16 of 17 (70.1%).
        now, resets_at = NOON + 11 * HOUR + 1800, NOON + 19 * HOUR
        self.assertEqual(one_day(now, 66, resets_at)[3], "default")
        self.assertEqual(one_day(now, 66, resets_at, tz=UTC1)[3], "yellow")

    def test_nights_follow_dst_changes(self):
        # Sweden leaves DST on 2026-10-25 at 03:00, so 00:00-07:00 that night
        # lasts 8 hours.
        stockholm = ZoneInfo("Europe/Stockholm")
        start = datetime(2026, 10, 24, 12, tzinfo=stockholm).timestamp()
        end = datetime(2026, 10, 25, 12, tzinfo=stockholm).timestamp()
        self.assertEqual(
            asleep(start, end, stockholm, sleep_from=0, sleep_to=7), 8 * HOUR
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
