# Claude Code status line command (see configuration.nix). Claude Code always
# renders a custom status line in its own row, so instead of printing anything
# this saves the claude.ai subscription usage limits it receives to a cache
# file, which the tmux status bar displays (see tmux/tmux_claude_usage.py).
# rate_limits is absent until the session's first API response, so the file
# is only written when it's present, keeping the last known values meanwhile.
# Every running session writes the cache, including idle ones whose values
# date from their last API response, so each window is merged with what's
# cached rather than overwritten: the later reset time is the newer window,
# and within the same window the higher percentage is the newer reading.
#
# Ultra has no 5h limit once the account is verified, so as a daily budget
# the cache also holds a one_day window: today's usage, until local midnight,
# as a share of today's part of the weekly limit. The limit is split into
# days with a Saturday or Sunday getting $weekend of a weekday's part, as
# less is used then (tmux/tmux_claude_usage.py paces by the same weight). It
# starts from the last weekly reading cached before the day began, so usage
# only Claude Code doesn't report (e.g. claude.ai) since that reading counts
# towards the day. A new weekly window restarts the day too: from 0 when it
# follows the cached week, and otherwise from the current reading.

cache="${XDG_CACHE_HOME:-$HOME/.cache}/claude-usage.json"
weekend=0.2
limits=$(jq -c '.rate_limits // empty')

if [ -n "$limits" ]; then
  mkdir -p "$(dirname "$cache")"
  cached=$(cat "$cache" 2>/dev/null || echo null)
  jq -c --argjson cached "$cached" \
    --argjson day_end "$(date -d 'tomorrow 00:00' +%s)" \
    --argjson weekday "$(date +%u)" --argjson weekend "$weekend" '
    def newer($a; $b):
      if $a == null then $b
      elif $b == null then $a
      elif $a.resets_at != $b.resets_at then [$a, $b] | max_by(.resets_at)
      else $a + {used_percentage: ([$a, $b] | map(.used_percentage) | max)}
      end;
    (5 + 2 * $weekend) / (if $weekday > 5 then $weekend else 1 end) as $days
    | newer(.seven_day; $cached.seven_day) as $week
    | {five_hour: newer(.five_hour; $cached.five_hour), seven_day: $week}
    + if $week != null and $week.resets_at > now then
        (if $cached.seven_day.resets_at == $week.resets_at then
           if $cached.one_day.resets_at == $day_end
           then $cached.one_day.start_percentage
           else $cached.seven_day.used_percentage
           end
         elif $cached.seven_day.resets_at == $week.resets_at - 7 * 86400
         then 0
         else $week.used_percentage
         end) as $start
        | {one_day: {
            used_percentage:
              ([$days * ($week.used_percentage - $start), 0] | max),
            resets_at: $day_end,
            start_percentage: $start
          }}
      else {}
      end
  ' <<<"$limits" >"$cache.tmp.$$"
  mv "$cache.tmp.$$" "$cache"
fi
