# Claude Code status line command (see configuration.nix). Claude Code always
# renders a custom status line in its own row, so instead of printing anything
# this saves the claude.ai subscription usage limits it receives to a cache
# file, which the tmux status bar displays (see tmux/tmux-claude-usage.sh).
# rate_limits is absent until the session's first API response, so the file
# is only written when it's present, keeping the last known values meanwhile.

cache="${XDG_CACHE_HOME:-$HOME/.cache}/claude-usage.json"
limits=$(jq -c '.rate_limits // empty')

if [ -n "$limits" ]; then
  mkdir -p "$(dirname "$cache")"
  printf '%s\n' "$limits" >"$cache.tmp.$$"
  mv "$cache.tmp.$$" "$cache"
fi
