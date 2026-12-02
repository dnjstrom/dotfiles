---
name: ff
description: Open the pull requests this session created in Firefox, Daniel's review browser. Use when asked to open, show or pull up PRs (or other URLs) in Firefox or "in the browser" for review.
argument-hint: [PR URLs, numbers or other URLs…] (default: PRs this session created)
---

Open in Firefox: $ARGUMENTS

## 1. Collect the URLs

- With arguments, use them: a full URL as is, a bare PR number as a PR
  of the current repo (`gh pr view <n> --json url -q .url`).
- Without, take only the PRs this session created (`gh pr create`),
  as full GitHub URLs. Leave out PRs it only pushed to, reviewed or
  mentioned. If it created none, fall back to the open PR of the cwd's
  current branch (`gh pr view --json url -q .url`).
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
