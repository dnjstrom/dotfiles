"""tmux status-right segment showing Claude subscription usage.

Shows the claude.ai subscription usage limits that Claude Code's status line
command caches (see claude/statusline.sh), e.g. "5h 4% 4h12m 24h 23% 7d 41%
3d5h": percentage used per window and time until it resets. The 24h window
is today's usage as a share of today's part of the weekly limit, so it can
pass 100%; it resets at midnight, so it has no countdown. The 5h limit only
applies to Ultra accounts until Anthropic verifies them, so it's only shown
while it's reported and hasn't reset. Deployed by
configuration.nix as ~/.config/tmux/tmux-claude-usage and run by tmux.conf.

The percentage is colored by how much of the window would be used by its
reset at the current pace: yellow from 70%, red from 90% (on track to run
out, or nearly). Pace only counts a window's active hours, so idle hours
don't make usage look lighter than it is: work hours (WORK) for the 24h
window, as its budget is spent at work, and awake hours (AWAKE) for the
others. A weekend day's hours count WEEKEND times as much as a weekday's,
as less is used then, so a week's pace doesn't assume the weekdays' rate
carries on through the weekend. After work, the 24h window's pace is its
usage. The first quarter of a window counts as a quarter elapsed, so an
early burst doesn't extrapolate wildly. A window past its reset time (or
missing from the cache) has nothing used yet, so it shows as full and
untouched, e.g. "7d 0% 7d0h", rather than vanishing. Nothing is printed
when there is no cache.
"""

import json
import os
import time
from datetime import datetime, timedelta
from datetime import time as clock

# Local hours (0-23) from and to which usage is expected; may wrap past
# midnight, and the same hour twice means never.
AWAKE = (7, 0)
WORK = (7, 17)

# Weight of a Saturday's or Sunday's active hours relative to a weekday's.
# claude/statusline.sh splits the weekly limit into days by the same weight.
WEEKEND = 0.2

HOUR = 3600
DAY = 24 * HOUR

# Cache key, label and length in seconds of each window, whether it's only
# shown while it's reported and hasn't reset, whether it shows the time
# until it resets, and its active hours.
WINDOWS = [
    ("five_hour", "5h", 5 * HOUR, True, True, AWAKE),
    ("one_day", "24h", DAY, False, False, WORK),
    ("seven_day", "7d", 7 * DAY, False, True, AWAKE),
]


def active(start, end, tz, hours):
    """Seconds between timestamps start and end inside active hours.

    Active hours are wall-clock hours in tz (None for the system's local
    time), so those spanning a DST change are an hour shorter or longer.
    Hours starting on a Saturday or Sunday count WEEKEND times as much.
    """
    active_from, active_to = hours
    if active_from == active_to:
        return 0
    total = 0
    day = datetime.fromtimestamp(start, tz).date() - timedelta(days=1)
    last = datetime.fromtimestamp(end, tz).date()
    while day <= last:
        end_day = day if active_to > active_from else day + timedelta(days=1)
        active_start = datetime.combine(day, clock(active_from), tz)
        active_end = datetime.combine(end_day, clock(active_to), tz)
        seconds = max(
            0,
            min(end, active_end.timestamp())
            - max(start, active_start.timestamp()),
        )
        total += seconds * (WEEKEND if day.weekday() >= 5 else 1)
        day += timedelta(days=1)
    return total


def color(used, resets_at, length, now, tz, hours):
    """tmux color for a window's percentage, by its projected usage."""
    start = resets_at - length
    active_total = active(start, resets_at, tz, hours)
    if active_total > 0:
        elapsed = active(start, now, tz, hours) / active_total
    else:
        elapsed = (now - start) / length
    projected = used / max(elapsed, 0.25)
    if projected >= 90:
        return "red"
    if projected >= 70:
        return "yellow"
    return "default"


def left(seconds):
    """Time left as days+hours, hours+minutes or minutes, e.g. "2h14m"."""
    seconds = int(seconds)
    if seconds >= DAY:
        return f"{seconds // DAY}d{seconds % DAY // HOUR}h"
    if seconds >= HOUR:
        return f"{seconds // HOUR}h{seconds % HOUR // 60}m"
    return f"{seconds // 60}m"


def windows(usage, now, tz=None, active_hours=None):
    """(label, percent used, time left or None, color) for each window.

    active_hours overrides windows' active hours, by cache key.
    """
    result = []
    for key, label, length, optional, countdown, hours in WINDOWS:
        hours = (active_hours or {}).get(key, hours)
        window = usage.get(key)
        if window and window["resets_at"] > now:
            used = window["used_percentage"]
            resets_at = window["resets_at"]
            result.append((
                label,
                int(used + 0.5),
                left(resets_at - now) if countdown else None,
                color(used, resets_at, length, now, tz, hours),
            ))
        elif not optional:
            result.append(
                (label, 0, left(length) if countdown else None, "default")
            )
    return result


def segment(usage, now, tz=None):
    """The status-right segment, in tmux format."""
    return "".join(
        f" #[fg=#d77757]{label} #[fg={fg}]{used}%#[fg=default]"
        + (f" #[dim]{time_left}#[nodim]" if time_left else "")
        for label, used, time_left, fg in windows(usage, now, tz)
    ) + " "


def main():
    cache_home = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser(
        "~/.cache"
    )
    try:
        with open(os.path.join(cache_home, "claude-usage.json")) as f:
            usage = json.load(f)
    except FileNotFoundError:
        return
    print(segment(usage, time.time()))


if __name__ == "__main__":
    main()
