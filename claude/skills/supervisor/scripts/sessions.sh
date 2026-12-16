#!/usr/bin/env bash
# Prints a JSON array with one entry per live Claude Code session on this
# machine, other than the supervisor itself: its name, status, what it
# waits for, its tmux pane and window, minutes since its transcript last
# changed, its last assistant text (trimmed to its start and end, so both
# a report's status line and a closing question survive), the PRs it
# opened, and its window's attention state and note (claude/window_state.py).
set -euo pipefail

panes=$(tmux list-panes -a -F '#{pane_pid} #{pane_id} #{window_name}' 2>/dev/null || true)

# The tmux pane a process runs in: claude is either the pane's own process
# or a child of the pane's shell.
pane_of() {
  local pid=$1 ppid
  ppid=$(ps -o ppid= -p "$pid" 2>/dev/null | tr -d ' ')
  awk -v a="$pid" -v b="$ppid" '$1 == a || $1 == b {
    id = $2; $1 = $2 = ""; sub(/^ +/, ""); print id "\t" $0; exit
  }' <<<"$panes"
}

claude agents --json | jq -c '.[]' | while read -r session; do
  name=$(jq -r '.name // ""' <<<"$session")
  [ "$name" = supervisor ] && continue
  id=$(jq -r '.sessionId' <<<"$session")
  pid=$(jq -r '.pid' <<<"$session")

  # A session that changed directory keeps writing to the transcript in the
  # project folder it started in; other folders only hold a stub.
  transcript=$(command ls -S "$HOME"/.claude/projects/*/"$id".jsonl 2>/dev/null | head -1 || true)
  idle_minutes=null
  last_text=""
  prs="[]"
  if [ -n "$transcript" ]; then
    # BSD stat and tail by full path: a nix dev shell (direnv) can put GNU
    # coreutils first on PATH, and those lack `stat -f` and `tail -r`.
    idle_minutes=$((($(date +%s) - $(/usr/bin/stat -f %m "$transcript")) / 60))
    last_text=$(/usr/bin/tail -r "$transcript" | head -400 | jq -s -r '
      [.[] | select(.type == "assistant")
        | [.message.content[]? | select(.type == "text") | .text] | join("\n")
        | select(. != "")] | first // ""' 2>/dev/null || true)
    prs=$({ grep '"type":"pr-link"' "$transcript" || true; } | jq -s -c '[.[].prUrl] | unique')
  fi

  IFS=$'\t' read -r pane window < <(pane_of "$pid") || true
  window_state=$(cat "${XDG_STATE_HOME:-$HOME/.local/state}/claude-window-state/$id/state.json" 2>/dev/null || echo '{}')

  jq -n -c \
    --argjson s "$session" \
    --arg pane "${pane:-}" \
    --arg window "${window:-}" \
    --argjson idle "$idle_minutes" \
    --arg text "$last_text" \
    --argjson prs "$prs" \
    --argjson ws "$window_state" \
    '{
      name: $s.name, sessionId: $s.sessionId, status: $s.status,
      waitingFor: $s.waitingFor, windowState: $ws.state, note: $ws.note,
      cwd: $s.cwd,
      pane: ($pane | select(. != "")), window: ($window | select(. != "")),
      unattendedReview: ($s.name // "" | startswith("rv-")),
      unattendedShip: ($s.name // "" | startswith("ship-")),
      idleMinutes: $idle, prs: $prs,
      lastText: ($text | if length > 800 then .[:200] + " … " + .[-600:] else . end)
    }'
done | jq -s '.'
