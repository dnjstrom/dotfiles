#!/bin/sh
# Tests for tmux-claude-usage.sh, run by `nix flake check` (see flake.nix) or
# directly: `sh tmux/tmux-claude-usage-test.sh [path/to/tmux-claude-usage.sh]`.
# Time, timezone and sleep hours are pinned, so results don't depend on when or
# where this runs. Output is compared with the tmux markup reduced to
# "<label> <percent>%:<color> <left>" per window, except in the markup test.

script="${1:-$(dirname "$0")/tmux-claude-usage.sh}"
cache_dir="$(mktemp -d)"
trap 'rm -rf "$cache_dir"' EXIT

# Monday 2026-11-02 12:00 UTC.
noon=1793620800
hour=3600
failed=0

export XDG_CACHE_HOME="$cache_dir"
export CLAUDE_USAGE_SLEEP_FROM=0
export CLAUDE_USAGE_SLEEP_TO=7

# usage <now> <cache json>: prints the simplified status segment.
usage() {
  CLAUDE_USAGE_NOW="$1"
  export CLAUDE_USAGE_NOW
  printf '%s' "$2" > "$cache_dir/claude-usage.json"
  sh "$script" | sed -E \
    -e 's/#\[fg=#d77757\]//g' \
    -e 's/#\[fg=([a-z]+)\]([0-9]+%)#\[fg=default\]/\2:\1/g' \
    -e 's/#\[(no)?dim\]//g' \
    -e 's/^ //; s/ $//'
}

# window <used> <resets_at>: one window's cache entry.
window() {
  printf '{"used_percentage":%s,"resets_at":%s}' "$1" "$2"
}

check() {
  if [ "$2" = "$3" ]; then
    echo "ok: $1"
  else
    echo "FAIL: $1"
    echo "  expected: $3"
    echo "  actual:   $2"
    failed=1
  fi
}

export TZ=UTC0

rm -f "$cache_dir/claude-usage.json"
check "no cache prints nothing" \
  "$(CLAUDE_USAGE_NOW=$noon sh "$script")" ""

printf '{"five_hour":%s}' "$(window 10 $((noon + 8040)))" \
  > "$cache_dir/claude-usage.json"
check "keeps tmux markup" \
  "$(CLAUDE_USAGE_NOW=$noon sh "$script")" \
  " #[fg=#d77757]5h #[fg=default]10%#[fg=default] #[dim]2h14m#[nodim] #[fg=#d77757]7d #[fg=default]0%#[fg=default] #[dim]7d0h#[nodim] "

check "missing windows show as untouched" \
  "$(usage $noon '{}')" \
  "5h 0%:default 5h0m 7d 0%:default 7d0h"

check "expired windows show as untouched" \
  "$(usage $noon "{\"five_hour\":$(window 95 $((noon - 1))),\"seven_day\":$(window 95 $noon)}")" \
  "5h 0%:default 5h0m 7d 0%:default 7d0h"

check "formats time left as d+h, h+m or m" \
  "$(usage $noon "{\"five_hour\":$(window 10 $((noon + 59 * 60))),\"seven_day\":$(window 10.4 $((noon + 3 * 24 * hour + 5 * hour + 59 * 60)))}")" \
  "5h 10%:default 59m 7d 10%:default 3d5h"

# Halfway through a fully awake 5h window, so projected = 2 × used.
half=$((noon + 9000))
check "below 70% projected is uncolored" \
  "$(usage $noon "{\"five_hour\":$(window 34.9 $half)}")" \
  "5h 35%:default 2h30m 7d 0%:default 7d0h"
check "from 70% projected is yellow" \
  "$(usage $noon "{\"five_hour\":$(window 35 $half)}")" \
  "5h 35%:yellow 2h30m 7d 0%:default 7d0h"
check "from 90% projected is red" \
  "$(usage $noon "{\"five_hour\":$(window 45 $half)}")" \
  "5h 45%:red 2h30m 7d 0%:default 7d0h"

# 10 minutes into a 5h window counts as a quarter elapsed: projected = 4 × used.
early=$((noon + 5 * hour - 600))
check "early burst counts as a quarter elapsed (yellow)" \
  "$(usage $noon "{\"five_hour\":$(window 20 $early)}")" \
  "5h 20%:yellow 4h50m 7d 0%:default 7d0h"
check "early burst counts as a quarter elapsed (red)" \
  "$(usage $noon "{\"five_hour\":$(window 23 $early)}")" \
  "5h 23%:red 4h50m 7d 0%:default 7d0h"

# 01:00, in a 5h window from 22:00 to 03:00. Its only awake hours,
# 22:00-24:00, are behind us, so the pace is the final usage (by clock time,
# 3h of 5h elapsed would make it 100% projected).
check "sleep hours don't count as elapsed" \
  "$(usage $((noon - 11 * hour)) "{\"five_hour\":$(window 60 $((noon - 9 * hour)))}")" \
  "5h 60%:default 2h0m 7d 0%:default 7d0h"

# The same, sleeping 22:00-06:00 instead: no awake hours, so clock time.
check "sleep hours may wrap past midnight" \
  "$(CLAUDE_USAGE_SLEEP_FROM=22 CLAUDE_USAGE_SLEEP_TO=6 usage $((noon - 11 * hour)) "{\"five_hour\":$(window 60 $((noon - 9 * hour)))}")" \
  "5h 60%:red 2h0m 7d 0%:default 7d0h"

# 03:00, in a 5h window from 01:00 to 06:00 with no awake hours: falls back to
# clock time, 2h of 5h elapsed.
night=$((noon - 9 * hour))
check "all-asleep window falls back to clock time" \
  "$(usage $night "{\"five_hour\":$(window 30 $((night + 3 * hour)))}")" \
  "5h 30%:yellow 3h0m 7d 0%:default 7d0h"

# 7d window started Thursday 17:00 UTC: 63 of its 7 × 17 = 119 awake hours
# have passed by Monday noon.
week=$((noon + 3 * 24 * hour + 5 * hour))
check "7d pace counts only awake hours (uncolored)" \
  "$(usage $noon "{\"seven_day\":$(window 37 $week)}")" \
  "5h 0%:default 5h0m 7d 37%:default 3d5h"
check "7d pace counts only awake hours (yellow)" \
  "$(usage $noon "{\"seven_day\":$(window 38 $week)}")" \
  "5h 0%:default 5h0m 7d 38%:yellow 3d5h"

# 06:30 UTC, in a 5h window from 02:30 to 07:30 UTC. In UTC nothing awake has
# passed yet (quarter floor: 4 × used); in UTC+1 it's 07:30 local, with 0.5h
# of the window's 1.5 awake hours passed (3 × used).
dawn=$((noon - 5 * hour - 1800))
dawn_cache="{\"five_hour\":$(window 20 $((dawn + hour)))}"
check "sleep hours follow the local timezone (UTC)" \
  "$(usage $dawn "$dawn_cache")" \
  "5h 20%:yellow 1h0m 7d 0%:default 7d0h"
check "sleep hours follow the local timezone (UTC+1)" \
  "$(TZ=CET-1 usage $dawn "$dawn_cache")" \
  "5h 20%:default 1h0m 7d 0%:default 7d0h"

exit "$failed"
