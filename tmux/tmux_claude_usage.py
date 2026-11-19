"""tmux status-right segment showing Claude subscription usage.

Shows the claude.ai subscription usage limits that Claude Code's status line
command caches (see claude/statusline.sh), e.g. "5h 4% 4h12m 24h 23% 7d 41%
3d5h": percentage used per window and time until it resets. The 24h window
is today's usage as a share of a 7th of the weekly limit, so it can pass
100%; it resets at midnight, so it has no countdown. The 5h limit only
applies to Ultra accounts until Anthropic verifies them, so it's only shown
while it's reported and hasn't reset. Deployed by
configuration.nix as ~/.config/tmux/tmux-claude-usage and run by tmux.conf.

The percentage is colored by how much of the window would be used by its
reset at the current pace: yellow from 70%, red from 90% (on track to run
out, or nearly). Pace only counts awake time (outside SLEEP_FROM-SLEEP_TO),
so nights don't make usage look lighter than it is. The first quarter of a
window counts as a quarter elapsed, so an early burst doesn't extrapolate
wildly. A window past its reset time (or missing from the cache) has nothing
used yet, so it shows as full and untouched, e.g. "7d 0% 7d0h", rather than
vanishing. Nothing is printed when there is no cache.
"""

import json
import os
import time
from datetime import datetime, timedelta
from datetime import time as clock

# Local hours (0-23) when no usage is expected; may wrap past midnight.
SLEEP_FROM = 0
SLEEP_TO = 7

HOUR = 3600
DAY = 24 * HOUR

# Cache key, label and length in seconds of each window, whether it's only
# shown while it's reported and hasn't reset, and whether it shows the time
# until it resets.
WINDOWS = [
    ("five_hour", "5h", 5 * HOUR, True, True),
    ("one_day", "24h", DAY, False, False),
    ("seven_day", "7d", 7 * DAY, False, True),
]


def asleep(start, end, tz=None, sleep_from=SLEEP_FROM, sleep_to=SLEEP_TO):
    """Seconds between timestamps start and end spent in sleep hours.

    Sleep hours are wall-clock hours in tz (None for the system's local
    time), so a night spanning a DST change is an hour shorter or longer.
    """
    total = 0
    day = datetime.fromtimestamp(start, tz).date() - timedelta(days=1)
    last = datetime.fromtimestamp(end, tz).date()
    while day <= last:
        wake_day = day if sleep_to > sleep_from else day + timedelta(days=1)
        night_start = datetime.combine(day, clock(sleep_from), tz)
        night_end = datetime.combine(wake_day, clock(sleep_to), tz)
        total += max(
            0,
            min(end, night_end.timestamp())
            - max(start, night_start.timestamp()),
        )
        day += timedelta(days=1)
    return total


def color(used, resets_at, length, now, **sleep):
    """tmux color for a window's percentage, by its projected usage."""
    start = resets_at - length
    awake = (resets_at - start) - asleep(start, resets_at, **sleep)
    if awake > 0:
        elapsed = ((now - start) - asleep(start, now, **sleep)) / awake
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


def windows(usage, now, **sleep):
    """(label, percent used, time left or None, color) for each window."""
    result = []
    for key, label, length, optional, countdown in WINDOWS:
        window = usage.get(key)
        if window and window["resets_at"] > now:
            used = window["used_percentage"]
            resets_at = window["resets_at"]
            result.append((
                label,
                int(used + 0.5),
                left(resets_at - now) if countdown else None,
                color(used, resets_at, length, now, **sleep),
            ))
        elif not optional:
            result.append(
                (label, 0, left(length) if countdown else None, "default")
            )
    return result


def segment(usage, now, **sleep):
    """The status-right segment, in tmux format."""
    return "".join(
        f" #[fg=#d77757]{label} #[fg={fg}]{used}%#[fg=default]"
        + (f" #[dim]{time_left}#[nodim]" if time_left else "")
        for label, used, time_left, fg in windows(usage, now, **sleep)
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
