# Claude Code hook that keeps each Claude window's attention state for the
# tmux tab colors and the Cmd+K window picker (see tmux/tmux.conf and
# tmux/tmux-window-picker.sh). Takes the hook's role as its only argument:
#   prompt    UserPromptSubmit: a turn starts
#   asking    PermissionRequest, or PreToolUse on AskUserQuestion
#   answered  PostToolUse or PostToolUseFailure: a tool finished, so any
#             dialog for it was answered
#   stop      Stop: the turn ended
#   end       SessionEnd: Claude exited
#   refresh   no hook: the Cmd+K picker runs it on working, needs, draft and
#             review windows before listing them, with no input
#
# The state is the window's @claude-state option, with a line of context in
# @claude-note:
#   working   a turn is running
#   asking    a permission or question dialog waits for Daniel
#   needs     the session ran needs-daniel this turn (claude/needs-daniel.sh)
#   draft     the turn ended and a PR the session opened is still a draft,
#             so it waits for Daniel's review rather than on anything else
#   review    the turn ended and the session's PRs are out of draft but not
#             yet approved, so they wait for other reviewers
#   waiting   the turn ended, but background tasks or scheduled wakeups will
#             resume it
#   finished  the turn ended with nothing pending
#   idle      Daniel has looked at the window since (tmux.conf's focus hook
#             turns finished into idle)
#
# draft outranks review, and both outrank waiting, finished and idle. They
# stay until the session's PRs move on: drafts marked ready, PRs approved,
# merged or closed.
#
# asking and needs stay until Daniel answers the dialog or writes in the
# session, so looking at a window doesn't clear them. A message Daniel sends
# while a turn runs fires UserPromptSubmit when it's queued, but the session
# only reads it once its current tool call ends, and may run needs-daniel
# before then. So needs also clears when the transcript shows Daniel's message
# queued or delivered after the flag: checked after each tool, at the turn's
# end, and by the picker.
#
# Interrupting a turn (Esc) doesn't fire Stop, so the picker also ends a
# working state whose transcript shows the turn's interruption, as Stop would,
# except that Daniel interrupted it so has seen it.
#
# Only interactive sessions (entrypoint cli) mark their window: a `claude -p`
# run from a session's shell, like the supervisor's Slack poll
# (claude/skills/supervisor/scripts/slack-poll.sh), inherits the pane but
# reports sdk-cli, and would otherwise clear the window's state on exit.

if [ -z "${TMUX_PANE:-}" ] || [ "${CLAUDE_CODE_ENTRYPOINT:-cli}" != cli ]; then
  exit 0
fi

input=$(cat)

state() {
  tmux show-option -wqv -t "$TMUX_PANE" "@claude-$1"
}

# The subagent the hook fired in, or "main" for the session itself.
agent() {
  jq -r '.agent_id // "main"' <<<"$input"
}

log_event() {
  local dir="${XDG_STATE_HOME:-$HOME/.local/state}/claude-supervisor"
  if [ -n "${CLAUDE_SUPERVISOR:-}" ] || [ ! -d "$dir" ]; then
    return
  fi
  jq -n -c --arg event "$1" --arg session "$(jq -r '.session_id' <<<"$input")" \
    --arg pane "$TMUX_PANE" \
    '{ts: (now | floor), event: $event, sessionId: $session, pane: $pane}' >>"$dir/events.jsonl"
}

set_state() {
  tmux set-option -w -t "$TMUX_PANE" @claude-state "$1"
  # Tabs would split the picker's fields.
  tmux set-option -w -t "$TMUX_PANE" @claude-note "${2//$'\t'/ }"
}

# The session's transcript, remembered for the hooks and roles whose input
# lacks it.
transcript() {
  local path
  path=$(jq -r '.transcript_path // empty' <<<"$input")
  if [ -n "$path" ]; then
    tmux set-option -w -t "$TMUX_PANE" @claude-transcript "$path"
    echo "$path"
  else
    state transcript
  fi
}

# What the PRs the session opened (the transcript's pr-link entries) wait for,
# as "<state>\t<PRs>": draft while any is an open draft, else review while any
# is open and not yet approved, with those PRs as "<repo>#<number> <title>"
# joined by "; ". Prints nothing when none waits. Their state comes from the
# supervisor's record of Daniel's PRs (claude/skills/supervisor/scripts/prs.sh,
# polled every 90 s). Sessions open every PR as a draft, so one it hasn't
# recorded yet counts as a draft for its first hour.
pr_wait() {
  local transcript prs
  transcript=$(transcript)
  prs="${XDG_STATE_HOME:-$HOME/.local/state}/claude-supervisor/prs.json"
  if [ ! -f "$transcript" ]; then
    return 0
  fi
  { grep -F '"type":"pr-link"' "$transcript" || true; } |
    jq -r -s --argjson prs "$(cat "$prs" 2>/dev/null || echo '{}')" '
      [group_by(.prUrl)[] | max_by(.timestamp) as $link | $prs[$link.prUrl] as $pr
        | {
            state: (if $pr == null then
                (if ($link.timestamp | sub("\\.[0-9]+Z$"; "Z") | fromdateiso8601) > now - 3600
                  then "draft" else null end)
              elif $pr.state != "OPEN" then null
              elif $pr.draft then "draft"
              elif $pr.decision != "APPROVED" then "review"
              else null end),
            name: "\($link.prRepository | sub(".*/"; ""))#\($link.prNumber)\(if $pr then " \($pr.title)" else "" end)"
          }]
      | (map(select(.state == "draft")) | select(length > 0))
        // (map(select(.state == "review")) | select(length > 0))
      | "\(.[0].state)\t\(map(.name) | join("; "))"'
}

# Sets the state pr_wait found, or idle when the PRs no longer wait.
set_pr_wait() {
  case "$1" in
    draft) set_state draft "draft to review: $2" ;;
    review) set_state review "in review: $2" ;;
    *) set_state idle "" ;;
  esac
}

# Whether Daniel wrote in the session after needs-daniel flagged it. The
# transcript logs a message sent mid-turn as a queue-operation twice: enqueue
# when it's sent, remove when the session reads it. Other queued input (task
# notifications, subagent hand-backs) starts with a tag. Only the transcript's
# tail is read: a reply is among its last lines.
replied() {
  local transcript since
  transcript=$(transcript)
  since=$(state needs-since)
  if [ -z "$since" ] || [ ! -f "$transcript" ]; then
    return 1
  fi
  tail -n 200 "$transcript" | jq -R -n -e --argjson since "$since" '
    [inputs | fromjson? // empty
      | select(.type == "queue-operation" and (.operation == "enqueue" or .operation == "remove"))
      | select(.content | type == "string" and (startswith("<") | not))
      | .timestamp | sub("\\.[0-9]+Z$"; "Z") | fromdateiso8601
      | select(. > $since)]
    | length > 0' >/dev/null
}

# Whether Daniel interrupted the turn that started at @claude-turn-since: the
# transcript's last message is the interruption marker, logged after it.
interrupted() {
  local transcript since
  transcript=$(transcript)
  since=$(state turn-since)
  if [ -z "$since" ] || [ ! -f "$transcript" ]; then
    return 1
  fi
  tail -n 50 "$transcript" | jq -R -n -e --argjson since "$since" '
    [inputs | fromjson? // empty | select(.type == "user" or .type == "assistant")]
    | last // {}
    | (.message.content | if type == "array" then .[0].text // "" else . // "" end
        | tostring | startswith("[Request interrupted by user"))
      and ((.timestamp // "1970-01-01T00:00:00Z") | sub("\\.[0-9]+Z$"; "Z") | fromdateiso8601) > $since' >/dev/null
}

looked_at() {
  [ "$(tmux display-message -p -t "$TMUX_PANE" '#{window_id}')" = "$(tmux display-message -p '#{window_id}')" ]
}

ring_bell() {
  printf '\a' >"$(tmux display-message -p -t "$TMUX_PANE" '#{pane_tty}')" || true
}

case "$1" in
  prompt)
    set_state working ""
    tmux set-option -w -t "$TMUX_PANE" @claude-turn-since "$(date +%s)"
    transcript >/dev/null
    log_event running
    ;;
  asking)
    log_event needs-input
    if [ "$(state state)" = asking ]; then
      exit 0
    fi
    set_state asking "$(jq -r '
      if .tool_name == "AskUserQuestion" then "question: \(.tool_input.questions[0].question // "")"
      else "permission: \(.tool_name)" end' <<<"$input")"
    # Only the same agent's next finished tool answers this dialog.
    tmux set-option -w -t "$TMUX_PANE" @claude-asker "$(agent)"
    looked_at || ring_bell
    ;;
  answered)
    # Runs after every tool call, so it leaves at once unless a dialog is open
    # or the window is flagged.
    case "$(state state)" in
      asking)
        if [ "$(state asker)" = "$(agent)" ]; then
          set_state working ""
        fi
        ;;
      needs)
        if replied; then
          set_state working ""
        fi
        ;;
    esac
    ;;
  refresh)
    case "$(state state)" in
      working)
        if interrupted; then
          IFS=$'\t' read -r wait prs < <(pr_wait) || true
          set_pr_wait "${wait:-}" "${prs:-}"
        fi
        ;;
      needs)
        if replied; then
          set_state working ""
        fi
        ;;
      draft | review)
        IFS=$'\t' read -r wait prs < <(pr_wait) || true
        if [ "${wait:-}" != "$(state state)" ]; then
          set_pr_wait "${wait:-}" "${prs:-}"
        fi
        ;;
    esac
    ;;
  stop)
    if [ "$(agent)" != main ]; then
      exit 0 # a subagent's turn, not the session's
    fi
    log_event "done"
    if [ "$(state state)" = needs ] && ! replied; then
      looked_at || ring_bell
      exit 0
    fi
    if [ -n "${CLAUDE_SUPERVISOR:-}" ]; then
      set_state idle ""
      exit 0
    fi
    pending=$(jq -r '
      [(.background_tasks // [])[] | .description // .type]
      + [(.session_crons // [])[] | "scheduled wakeup"]
      | join("; ")' <<<"$input")
    IFS=$'\t' read -r wait prs < <(pr_wait) || true
    if [ -n "${wait:-}" ]; then
      set_pr_wait "$wait" "$prs"
      exit 0
    fi
    if [ -n "$pending" ]; then
      set_state waiting "waiting: $pending"
      exit 0
    fi
    # The message's last line is usually its question or outcome.
    last=$(jq -r '.last_assistant_message // ""' <<<"$input" |
      sed -e 's/\*\*//g' -e 's/^[-#>* ]*//' | awk 'NF { line = $0 } END { print line }')
    if looked_at; then
      set_state idle "$last"
    else
      set_state finished "$last"
    fi
    ;;
  end)
    tmux set-option -wu -t "$TMUX_PANE" @claude-state
    tmux set-option -wu -t "$TMUX_PANE" @claude-note
    tmux set-option -wu -t "$TMUX_PANE" @claude-asker
    tmux set-option -wu -t "$TMUX_PANE" @claude-needs-since
    tmux set-option -wu -t "$TMUX_PANE" @claude-turn-since
    tmux set-option -wu -t "$TMUX_PANE" @claude-transcript
    ;;
esac
