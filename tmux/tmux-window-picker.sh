# Cmd+K's window picker (see tmux.conf): every window in every session,
# those that need Daniel first, each with its Claude session's state and note
# (claude/agent-state-hook.sh) and a preview of its active pane.

# Rank, glyph and color (ANSI) per @claude-state; windows without Claude
# come last.
windows=$(tmux list-windows -a -F "#{@claude-state}	#{session_name}	#{window_index}	#{window_id}	#{window_name}	#{@claude-note}" |
  awk -F '\t' '
    BEGIN {
      rank["needs"] = 1;    glyph["needs"] = "●";    color["needs"] = "33"
      rank["asking"] = 1;   glyph["asking"] = "●";   color["asking"] = "33"
      rank["finished"] = 2; glyph["finished"] = "●"; color["finished"] = "32"
      rank["working"] = 3;  glyph["working"] = "◐";  color["working"] = "34"
      rank["waiting"] = 4;  glyph["waiting"] = "◌";  color["waiting"] = "90"
      rank["idle"] = 5;     glyph["idle"] = "○";     color["idle"] = "90"
    }
    {
      state = $1
      r = (state in rank) ? rank[state] : 6
      g = (state in glyph) ? "\033[" color[state] "m" glyph[state] "\033[0m" : " "
      # Index within each session for a stable order inside a rank.
      printf "%d\t%s\t%05d\t%s\t%s\t%s %-24s\t\033[90m%s\033[0m\n", \
        r, $2, $3, $4, $2, g, $3 ":" $5, $6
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
