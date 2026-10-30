#!/bin/sh
# tmux status-right segment (see tmux.conf) showing the claude.ai subscription
# usage limits that Claude Code's status line command caches (see
# claude/statusline.sh), e.g. "5h 23% 2h14m 7d 41% 3d5h": percentage used per
# window and time until it resets. The percentage turns yellow from 50% and
# red from 80%. Windows past their reset time are dropped, and nothing is
# printed when none are left.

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
  def window($label):
    select(. != null and .resets_at > now)
    | (.used_percentage | round) as $p
    | "#[fg=#d77757]\($label) #[fg=\(color($p))]\($p)%#[fg=default] #[dim]\(left(.resets_at))#[nodim]";
  [(.five_hour | window("5h")), (.seven_day | window("7d"))]
  | select(length > 0)
  | " \(join(" ")) "
' "$cache"
