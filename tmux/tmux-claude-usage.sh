#!/bin/sh
# tmux status-right segment (see tmux.conf) showing the claude.ai subscription
# usage limits that Claude Code's status line command caches (see
# claude/statusline.sh), e.g. "5h 23% 2h14m 7d 41% 3d5h": percentage used per
# window and time until it resets. The percentage turns yellow from 50% and
# red from 80%. A window past its reset time (or missing from the cache) has
# nothing used yet, so it shows as full and untouched, e.g. "5h 0% 5h0m",
# rather than vanishing. Nothing is printed when there is no cache.

cache="${XDG_CACHE_HOME:-$HOME/.cache}/claude-usage.json"
[ -f "$cache" ] || exit 0

jq -r '
  def left($t):
    ($t - now | floor) as $s
    | if $s >= 86400 then "\($s / 86400 | floor)d\($s % 86400 / 3600 | floor)h"
      elif $s >= 3600 then "\($s / 3600 | floor)h\($s % 3600 / 60 | floor)m"
      else "\($s / 60 | floor)m"
      end;
  def color($p):
    if $p >= 80 then "red" elif $p >= 50 then "yellow" else "default" end;
  def window($label; $placeholder):
    (if . != null and .resets_at > now
      then [(.used_percentage | round), left(.resets_at)]
      else [0, $placeholder]
      end) as [$p, $left]
    | "#[fg=#d77757]\($label) #[fg=\(color($p))]\($p)%#[fg=default] #[dim]\($left)#[nodim]";
  " \(.five_hour | window("5h"; "5h0m")) \(.seven_day | window("7d"; "7d0h")) "
' "$cache"
