# Claude Code status line command (see configuration.nix). Claude Code always
# renders a custom status line in its own row, so instead of printing anything
# this saves the claude.ai subscription usage limits it receives to a cache
# file, which the tmux status bar displays (see tmux/tmux-claude-usage.sh).
# rate_limits is absent until the session's first API response, so the file
# is only written when it's present, keeping the last known values meanwhile.
# Every running session writes the cache, including idle ones whose values
# date from their last API response, so each window is merged with what's
# cached rather than overwritten: the later reset time is the newer window,
# and within the same window the higher percentage is the newer reading.

cache="${XDG_CACHE_HOME:-$HOME/.cache}/claude-usage.json"
limits=$(jq -c '.rate_limits // empty')

if [ -n "$limits" ]; then
  mkdir -p "$(dirname "$cache")"
  cached=$(cat "$cache" 2>/dev/null || echo null)
  jq -c --argjson cached "$cached" '
    def newer($a; $b):
      if $a == null then $b
      elif $b == null then $a
      elif $a.resets_at != $b.resets_at then [$a, $b] | max_by(.resets_at)
      else $a + {used_percentage: ([$a, $b] | map(.used_percentage) | max)}
      end;
    . + {
      five_hour: newer(.five_hour; $cached.five_hour),
      seven_day: newer(.seven_day; $cached.seven_day)
    }
  ' <<<"$limits" >"$cache.tmp.$$"
  mv "$cache.tmp.$$" "$cache"
fi
