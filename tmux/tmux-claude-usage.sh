#!/bin/sh
# tmux status-right segment (see tmux.conf) showing the claude.ai subscription
# usage limits that Claude Code's status line command caches (see
# claude/statusline.sh), e.g. "5h 23% 2h14m 7d 41% 3d5h": percentage used per
# window and time until it resets. The percentage is colored by how much of
# the window would be used by its reset at the current pace: yellow from 70%,
# red from 90% (on track to run out, or nearly). Pace only counts awake time
# (outside the sleep hours below), so nights don't make usage look lighter
# than it is. The first quarter of a window counts as a quarter elapsed, so an
# early burst doesn't extrapolate wildly. A window past its reset time (or
# missing from the cache) has nothing used yet, so it shows as full and
# untouched, e.g. "5h 0% 5h0m", rather than vanishing.
# Nothing is printed when there is no cache.

cache="${XDG_CACHE_HOME:-$HOME/.cache}/claude-usage.json"
[ -f "$cache" ] || exit 0

# Local hours (0-23) when no usage is expected; may wrap past midnight. These
# and the current time can be overridden, which tmux-claude-usage-test.sh uses.
sleep_from="${CLAUDE_USAGE_SLEEP_FROM:-0}"
sleep_to="${CLAUDE_USAGE_SLEEP_TO:-7}"
now="${CLAUDE_USAGE_NOW:-$(date +%s)}"

jq -r --argjson sleep_from "$sleep_from" --argjson sleep_to "$sleep_to" \
  --argjson now "$now" '
  def left($t):
    ($t - $now | floor) as $s
    | if $s >= 86400 then "\($s / 86400 | floor)d\($s % 86400 / 3600 | floor)h"
      elif $s >= 3600 then "\($s / 3600 | floor)h\($s % 3600 / 60 | floor)m"
      else "\($s / 60 | floor)m"
      end;
  # Awake seconds from the epoch to $t, in local time.
  def awake($t):
    (($now | localtime | mktime) - $now) as $offset
    | (($sleep_to - $sleep_from + 24) % 24 * 3600) as $sleep
    | ($t + $offset - $sleep_from * 3600 | floor) as $l
    | ($l / 86400 | floor) * (86400 - $sleep)
      + ([$l % 86400 - $sleep, 0] | max);
  def color($p; $t; $length):
    (awake($t) - awake($t - $length)) as $total
    | (if $total > 0
        then (awake($now) - awake($t - $length)) / $total
        else ($length - ($t - $now)) / $length
        end) as $fraction
    | ([$fraction, 0.25] | max) as $elapsed
    | ($p / $elapsed) as $projected
    | if $projected >= 90 then "red"
      elif $projected >= 70 then "yellow"
      else "default"
      end;
  def window($label; $length; $placeholder):
    (if . != null and .resets_at > $now
      then [(.used_percentage | round), left(.resets_at),
        color(.used_percentage; .resets_at; $length)]
      else [0, $placeholder, "default"]
      end) as [$p, $left, $color]
    | "#[fg=#d77757]\($label) #[fg=\($color)]\($p)%#[fg=default] #[dim]\($left)#[nodim]";
  " \(.five_hour | window("5h"; 18000; "5h0m")) \(.seven_day | window("7d"; 604800; "7d0h")) "
' "$cache"
