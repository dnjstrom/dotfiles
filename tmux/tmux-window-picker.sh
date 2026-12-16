# Cmd+K's window picker (see tmux.conf): every window in every session,
# those that need Daniel first, each with its Claude session's state and note
# (claude/window_state.py) and a preview of its active pane.

# Derive every window's state now rather than wait for the minute's refresh,
# so a window Daniel just answered isn't listed first and one whose PRs
# moved on shows what they wait for now.
claude-window-state refresh --all || true

# Rank, glyph and color (ANSI) per @claude-state, in the order of what
# Daniel has to do. Windows without Claude get a dash and come after the
# Claude ones, and sessions still working come last: they need nothing
# until their turn ends. asking is the dialog state of sessions started
# before window_state.py.
windows=$(tmux list-windows -a -F "#{@claude-state}	#{session_name}	#{window_index}	#{window_id}	#{window_name}	#{@claude-note}" |
  awk -F '\t' '
    BEGIN {
      rank["needs"] = 1;    glyph["needs"] = "●";    color["needs"] = "33"
      rank["asking"] = 1;   glyph["asking"] = "●";   color["asking"] = "33"
      rank["unsent"] = 2;   glyph["unsent"] = "✎";   color["unsent"] = "33"
      rank["draft"] = 3;    glyph["draft"] = "◆";    color["draft"] = "36"
      rank["finished"] = 4; glyph["finished"] = "◆"; color["finished"] = "39"
      rank["review"] = 5;   glyph["review"] = "◇";   color["review"] = "32"
      rank["waiting"] = 6;  glyph["waiting"] = "◷";  color["waiting"] = "90"
      rank["idle"] = 7;     glyph["idle"] = "○";     color["idle"] = "90"
      rank["working"] = 9;  glyph["working"] = "◐";  color["working"] = "34"
    }
    {
      state = $1
      r = (state in rank) ? rank[state] : 8
      g = (state in glyph) ? "\033[" color[state] "m" glyph[state] "\033[0m" : "\033[90m–\033[0m"
      # Index within each session for a stable order inside a rank.
      printf "%d\t%s\t%05d\t%s\t%s\t%s %-24s\t\033[90m%s\033[0m\n", \
        r, $2, $3, $4, $2, g, $3 ": " $5, $6
    }' |
  sort -t "$(printf '\t')" -k1,1n -k2,2 -k3,3n | cut -f 4-)

# An empty query keeps the order above; typing ranks by how well the window
# name matches (notes are shown but not searched).
selected=$(fzf --ansi --reverse --tiebreak index --delimiter '\t' \
  --with-nth 3,4 --nth 1 \
  --preview 'tmux capture-pane -ep -t {1}' --preview-window 'right,45%,follow' \
  <<<"$windows") || exit 0

IFS=$'\t' read -r window_id session _ <<<"$selected"
tmux switch-client -t "=$session"
tmux select-window -t "$window_id"
