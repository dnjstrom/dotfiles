#!/usr/bin/env bash
# Reads the last 2 hours of the review channels and prints one line per
# message with GitHub PR links not printed before:
#   slack {"channel", "ts", "from", "urls", "text"}
# The shell has no Slack token, so Haiku (claude -p) makes the reads through
# the claude.ai Slack connector; the PR links are parsed here from the raw
# tool output, not from Haiku's reply. An edit that adds a PR to a message
# is caught by the 2-hour window. When the reads fail, prints
#   slack-error {"error"}
# once, until a poll succeeds again. Run by watch.sh every few minutes.
set -euo pipefail

state_dir="${XDG_STATE_HOME:-$HOME/.local/state}/claude-supervisor"
seen="$state_dir/slack-seen"
failing="$state_dir/slack-poll-failing"
channels="C0BSM9QAUUF C0BSTDWDGUS"
mkdir -p "$state_dir"
touch "$seen"

oldest=$(($(date +%s) - 7200))
# CLAUDE_SUPERVISOR keeps this run's Stop hook from marking or logging the
# supervisor's pane.
out=$(CLAUDE_SUPERVISOR=1 claude -p --model haiku --no-session-persistence \
  --allowedTools mcp__claude_ai_Slack__slack_read_channel \
  --output-format stream-json --verbose \
  "Call slack_read_channel once for each of these channels, in parallel: $channels. Pass oldest=$oldest and limit=100. Then reply OK." \
  2>&1 || true)

messages=$(jq -s -c '
  [.[] | select(.type == "assistant") | .message.content[]?
    | select(.type == "tool_use" and (.name | endswith("slack_read_channel"))) | .id] as $reads
  | [.[] | select(.type == "user") | .message.content[]?
      | select(.type == "tool_result" and (.tool_use_id | IN($reads[])))
      | (.content | if type == "array" then map(.text // "") | join("") else . end)] as $results
  | if ($results | length) == 0 then {error: "no slack_read_channel result"}
    else $results[] | . as $raw | (fromjson? // null) as $r
      | if ($r | type) != "object" or ($r.messages | type) != "string" then {error: $raw[:300]}
        else ($r.messages | capture("\\((?<c>C[A-Z0-9]+)\\)").c) as $channel
          | $r.messages | split("\n=== Message from ")[1:][]
          | capture("^(?<from>[^\\n]*?) at [^\\n]*===[^\\n]*\\nMessage TS: (?<ts>[0-9.]+)\\n(?<text>(?s:.*))$")
          | {channel: $channel, ts, from: (.from | sub(" <[^>]*> \\(U[A-Z0-9]+\\)$"; "")),
             urls: ([.text | scan("https://github\\.com/[^/|> ]+/[^/|> ]+/pull/[0-9]+")] | unique),
             text: .text[:600]}
          | select(.urls | length > 0)
        end
    end' <<<"$out" 2>/dev/null || echo '{"error":"unreadable claude -p output"}')

error=$(jq -r 'select(.error) | .error' <<<"$messages" | head -1)
if [ -n "$error" ]; then
  if [ ! -e "$failing" ]; then
    jq -n -c --arg e "$error" '{error: $e}' | sed 's/^/slack-error /'
    touch "$failing"
  fi
  exit 0
fi
rm -f "$failing"

jq -c 'select(.urls)' <<<"$messages" | while IFS= read -r message; do
  key=$(jq -r '"\(.channel) \(.ts)"' <<<"$message")
  new=$(jq -r '.urls[]' <<<"$message" | while read -r url; do
    if ! grep -qxF "$key $url" "$seen"; then
      echo "$key $url" >>"$seen"
      echo "$url"
    fi
  done)
  [ -n "$new" ] || continue
  jq -c --arg new "$new" '.urls = ($new | split("\n"))' <<<"$message" | sed 's/^/slack /'
done
