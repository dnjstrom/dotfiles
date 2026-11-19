# Claude Code hook wrapping tmux-agent-indicator's agent-state.sh (see
# configuration.nix), taking the indicator state as its only argument plus
# two internal ones, subagent-start/subagent-stop.
#
# Claude ends its turn (firing Stop) while background subagents are still
# running, then resumes when they finish. To not mark the pane "done" while
# it's only waiting on its own subagents, subagent-start/stop keep a marker
# file per running subagent, and "done" is skipped while any exist. Markers
# older than a few hours are ignored, in case a subagent died without firing
# SubagentStop.
#
# needs-input and done also ring the bell in Claude's tmux pane, so tmux flags
# the window and Alacritty plays its bell sound. Like the plugin's window tab
# coloring, only when that window isn't the one being looked at.
#
# Before marking a turn done, the turn's final message gets a quick Haiku
# judgement (claude -p in safe mode, so no hooks or MCP servers load), given
# Daniel's last few prompts from the transcript so that an offer to build
# something Daniel only asked about isn't taken as routine. Every message is
# judged, since a question can sit anywhere in it and needn't end in "?": when
# it waits on something routine Claude should have decided itself, the hook
# tells Claude to go ahead with its own recommendation and the turn continues,
# without marking the pane done or ringing the bell. Skipped for the
# supervisor session and its unattended reviews (see claude/skills/supervisor),
# and when a Stop hook already continued this turn, so it can't loop.
#
# The supervisor session's turns are routine ticks: its done state is cleared
# instead of shown, and it rings the bell itself when it needs Daniel.
#
# Every other session's running, done and needs-input states are also logged
# to the supervisor's events.jsonl, which its watcher streams to it (see
# claude/skills/supervisor/scripts/watch.sh).

read -r -d '' judge_prompt <<'EOF' || true
You check the final message of a coding agent's turn, given Daniel's most
recent messages to it. The agent works for Daniel, who wants it to make
reasonable assumptions and keep going, and to stop only for decisions that
are genuinely Daniel's.

The agent may ask or wait for a decision anywhere in the message, not only
at the end, and not always phrased as a question (e.g. "Let me know if I
should go ahead with B", "I'll wait for your go-ahead").

Answer proceed=true only when Daniel asked for work to be done and the
message asks or waits for something the agent should have decided itself
while doing it, such as: which of its own options to take when it recommended one
and the choice is technical and local; whether to run tests, checks or a
review; whether to continue with the next step of the work Daniel asked for;
whether to fix a problem it found within that work's scope.

Answer proceed=false when Daniel's messages ask questions, explore options
or discuss ideas rather than ask for the work, and the agent asks whether to
start building, implementing or changing something: Daniel is still deciding.
Also false when the message asks about any of: product or design trade-offs,
scope changes, anything outward-facing or hard to undo (pushing, opening,
merging or marking PRs ready, posting to Slack, Linear or GitHub, deploys,
deleting data or branches), credentials or permissions, or anything needing
information only Daniel has. Also false when the message is a final summary
or report that asks nothing (even if it offers further work), or when
unsure.

reason: one sentence; when proceed=true, the instruction for the agent, e.g.
"Proceed with your recommended option B."
EOF

judge_schema='{"type":"object","properties":{"proceed":{"type":"boolean"},"reason":{"type":"string"}},"required":["proceed","reason"]}'

input=$(cat)
session=$(jq -r '.session_id' <<<"$input")
markers="${TMPDIR:-/tmp}/claude-running-subagents/$session"

log_event() {
  local dir="${XDG_STATE_HOME:-$HOME/.local/state}/claude-supervisor"
  if [ -n "${CLAUDE_SUPERVISOR:-}" ] || [ ! -d "$dir" ]; then
    return
  fi
  jq -n -c --arg event "$1" --arg session "$session" --arg pane "${TMUX_PANE:-}" \
    '{ts: (now | floor), event: $event, sessionId: $session, pane: $pane}' >>"$dir/events.jsonl"
}

ring_bell() {
  if [ -z "${TMUX_PANE:-}" ] ||
    [ "$(tmux display-message -p -t "$TMUX_PANE" '#{window_id}')" = "$(tmux display-message -p '#{window_id}')" ]; then
    return
  fi
  printf '\a' >"$(tmux display-message -p -t "$TMUX_PANE" '#{pane_tty}')" || true
}

case "$1" in
  subagent-start)
    mkdir -p "$markers"
    touch "$markers/$(jq -r '.agent_id' <<<"$input")"
    ;;
  subagent-stop)
    rm -f "$markers/$(jq -r '.agent_id' <<<"$input")"
    ;;
  done)
    if [ -n "$(jq -r '.agent_id // empty' <<<"$input")" ]; then
      exit 0 # Stop fired inside a subagent, not the main session
    fi
    if [ -d "$markers" ] && [ -n "$(find "$markers" -type f -mmin -240)" ]; then
      exit 0
    fi
    rm -rf "$markers"
    if [ -n "${CLAUDE_SUPERVISOR:-}" ]; then
      @agentState@ --agent claude --state off
      exit 0
    fi
    message=$(jq -r '.last_assistant_message // ""' <<<"$input")
    if [ -z "${CLAUDE_UNATTENDED_REVIEW:-}" ] &&
      [ "$(jq -r '.stop_hook_active' <<<"$input")" != true ] &&
      [ -n "$message" ]; then
      # Daniel's last few prompts, skipping slash command records and
      # interruption notices, each cut short.
      requests=$(jq -c 'select(.type == "user" and (.isMeta | not)) | .message.content
        | if type == "string" then . else map(select(.type == "text") | .text) | join("\n") end
        | select(length > 0 and (test("^(<command-name>|<local-command|\\[Request interrupted)") | not))
        | .[0:1500]' "$(jq -r '.transcript_path' <<<"$input")" 2>/dev/null |
        tail -n 3 | jq -r '"- " + .' || true)
      verdict=$(timeout 60 claude -p --safe-mode --model haiku --no-session-persistence \
        --tools "" --system-prompt "$judge_prompt" --output-format json \
        --json-schema "$judge_schema" \
        "Daniel's recent messages, oldest first:"$'\n\n'"${requests:-(unavailable)}"$'\n\n'"Final message:"$'\n\n'"$message" |
        jq -c '.structured_output // empty' 2>/dev/null || true)
      if [ -n "$verdict" ] && [ "$(jq -r '.proceed' <<<"$verdict")" = true ]; then
        jq -n -c --arg reason "$(jq -r '.reason' <<<"$verdict")" '{
          hookSpecificOutput: {
            hookEventName: "Stop",
            additionalContext: "Routine question, so no need to wait for Daniel: \($reason)"
          }
        }'
        exit 0
      fi
    fi
    @agentState@ --agent claude --state "$1"
    log_event "$1"
    ring_bell
    ;;
  needs-input)
    @agentState@ --agent claude --state "$1"
    log_event "$1"
    ring_bell
    ;;
  running)
    @agentState@ --agent claude --state "$1"
    log_event "$1"
    ;;
  *)
    @agentState@ --agent claude --state "$1"
    ;;
esac
