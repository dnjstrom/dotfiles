#!/usr/bin/env bash
# Marks each PR URL given ready for review, skipping ones that already are.
# The permission rules ask before every `gh pr ready`; this skill's
# allowed-tools lets this script through instead, since asking for
# /request-review is Daniel's sign-off on the drafts. Usage:
#   mark-ready.sh <PR URL>...
# Prints `<url> ready` or `<url> already ready` per PR.
set -euo pipefail

if [ $# -eq 0 ]; then
  echo "usage: mark-ready.sh <PR URL>..." >&2
  exit 2
fi

for url in "$@"; do
  if ! [[ $url =~ ^https://github.com/[^/]+/[^/]+/pull/[0-9]+ ]]; then
    echo "not a PR URL: $url" >&2
    exit 2
  fi
  if [ "$(gh pr view "$url" --json isDraft --jq .isDraft)" = true ]; then
    gh pr ready "$url" >/dev/null
    echo "$url ready"
  else
    echo "$url already ready"
  fi
done
