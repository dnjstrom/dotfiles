---
name: ff
description: Open this session's pull requests in Firefox, Daniel's review browser. Use when asked to open, show or pull up PRs (or other URLs) in Firefox or "in the browser" for review.
argument-hint: [PR URLs, numbers or other URLs…] (default: this session's PRs)
---

Open in Firefox: $ARGUMENTS

## 1. Collect the URLs

- With arguments, use them: a full URL as is, a bare PR number as a PR
  of the current repo (`gh pr view <n> --json url -q .url`).
- Without, take every PR this session created, pushed to, reviewed or
  discussed, from the conversation, as full GitHub URLs. If the
  conversation names none, fall back to the open PR of the current
  branch (`gh pr view --json url -q .url`) in the cwd's repo and in any
  worktree this session worked in.
- No PR found: say so in one line and stop; don't guess.

## 2. Open them

Open them all with one command, in the order they came up, so each gets
a tab in the running Firefox window:

```sh
open -a Firefox <url> [<url>…]
```

Don't use Chrome (`claude-in-chrome`) for this: Firefox is where Daniel
reviews.

## 3. Report

List the opened URLs, one per line, with each PR's title. Nothing else.
