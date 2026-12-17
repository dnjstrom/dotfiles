---
name: request-review
description: Mark one or more draft PRs for a Linear ticket ready (up to date with their base, CI green; the GitHub team that owns the destination mission-* channel added as reviewer) and draft a Slack message that requests reviews on them, in the format used in #mission-experience-internal, and post it to that channel straight away, without asking for approval. Use when asked to request reviews, announce PRs for review, or write a review-request Slack message.
argument-hint: [Linear ticket ID] [PR URLs…]
allowed-tools: Bash(bash ~/.claude/skills/request-review/scripts/mark-ready.sh:*)
---

Request reviews for: $ARGUMENTS

## Destination

#mission-experience-internal (Slack channel ID `C0BSM9QAUUF`), unless
Daniel names another channel.

## Gather

- The Linear ticket: its ID, title and URL.
- Each PR: repo, number and URL, and what it does. Read the PR title and
  description (`gh pr view <url> --json title,body`) rather than guessing.

## Prepare the PRs

Asking for this skill is Daniel's sign-off on the drafts, so get each PR
ready before posting, in merge order:

- Sync it with the remote (step 1 of
  `~/.claude/skills/update-prs/update-branch.md`). Only if it conflicts
  with its base, or a PR below it in its stack changed since it last
  took that branch in, bring it up to date as steps 2–5 describe,
  pushing only if that added commits; a PR that's only behind `main`
  stays behind, as "Stacking and updating PRs" in the global
  instructions describes. Stop and report on a conflict that needs a
  judgement call. Get it mergeable now: once a PR is approved, a push
  of anything new, or any push above a stack's bottom, dismisses the
  approval.
- First recheck what `/ship` step 8 checks when it opens a PR: if a PR
  into `main` now builds on another of Daniel's open PRs in the repo,
  or overlaps it so much they'd conflict at every merge (one opened
  since, say), build it on that PR's stack as described there. Shared
  files alone aren't enough. And check PRs that build on each other
  are one GitHub stack (the same `stack.id` in `gh api
  repos/<owner>/<repo>/pulls/<n>`); link them bottom to top with
  `gh stack link <PR URL>...` if not.
- Wait for CI with `gh pr checks --watch`. Fix a failure the merge
  caused and push; rerun an unrelated one once. Don't post while a PR
  is red: report which check fails instead.
- Mark it ready with
  `bash ~/.claude/skills/request-review/scripts/mark-ready.sh <PR URL>`,
  which skips a PR that isn't a draft. Run it exactly so, not
  `gh pr ready`: the permission rules ask before every `gh pr ready`,
  and this skill is allowed to run the script without asking.
- Add the GitHub team that owns the destination channel as a reviewer
  on every PR, unless it's already in the PR's `reviewRequests`:

  | Channel | Team |
  | --- | --- |
  | #mission-experience, #mission-experience-internal | `demaai/experience` |
  | #mission-foundation | `demaai/foundation` |
  | #mission-flow | `demaai/flow` |
  | #mission-customer-success | `demaai/customersuccess-developers` |

  Run `gh pr edit <number> -R <owner>/<repo> --add-reviewer <team>`,
  then check the team shows under `reviewRequests` in `gh pr view
  <number> -R <owner>/<repo> --json reviewRequests`. Teams track
  reviews through GitHub's notifications, so the Slack post alone
  doesn't reach everyone. Don't post until every PR has the team; if
  GitHub refuses the request (e.g. the team has no access to the
  repo), stop and report it. For a channel not in the table (e.g.
  #mission-forward-deployment, which has no GitHub team), add no team.
- Add `demaai/foundation` as well on every `argocd-demaai-apps` PR,
  whatever the channel: Foundation owns that repo.
- Add `demaai/experience` as well on every `merchant-health` and
  `customer-message-scanner` PR, whatever the channel: Experience owns
  those repos.

## Format

```
:pr-opened: [<TICKET-ID>](<Linear issue URL>) **<Ticket title>**
- <What the PR does> [<repo>#<number>](<PR URL>)
- <What the PR does> [<repo>#<number>](<PR URL>)
```

Example:

```
:pr-opened: [EXP-927](https://linear.app/demaai/issue/EXP-927/visible-order-types-and-statuses) **Visible order types and statuses**
- Lets admins change which order types and statuses count in their reports [dema-api#1515](https://github.com/demaai/dema-api/pull/1515)
- Shows the setting on a new read-only Settings page [dema-app#2244](https://github.com/demaai/dema-app/pull/2244)
- Counts orders by type and status, including orders the setting hides [statistics-api#1535](https://github.com/demaai/statistics-api/pull/1535)
```

Rules:

- **First line:** `:pr-opened:`, then the ticket ID as a Markdown link,
  then the ticket title in bold with double asterisks (`**…**`):
  `slack_send_message` takes standard Markdown, where single asterisks
  are italic. Only the title is bold. No parentheses or colon around the
  ID.
- **One bullet per PR** (`-`, an unordered list), with no leading repo
  name. Each bullet says in plain words what the PR does for its users,
  starting with a capitalised verb ("Lets…", "Shows…", "Counts…"). Keep
  it to one short clause, with no implementation detail (no field,
  scope or function names).
- **A single PR's bullet** adds something to the title rather than
  restating it: say what the PR changes, not the ticket's goal again.
- **PR tag at the end** of each bullet: `[<repo>#<number>](<PR URL>)`.
  The description itself is plain text, not a link, and no raw URLs
  appear.
- **Links use Markdown** (`[text](url)`), not Slack's `<url|text>`.
- **No mentions** of reviewers or anyone else (see the `communication`
  skill), and no extra lines: no
  "Background:" line, no notes on dependencies or merge order, no
  judgements about the PRs (e.g. "short and self-contained"), and no
  "reviews welcome".

## Send

Asking for this skill is Daniel's approval to post, so don't show a
draft or ask before sending. Check the message against the rules above,
then post it with `slack_send_message` to the destination channel (for
a channel other than the default, find its ID with
`slack_search_channels`). Don't schedule it or save it as a Slack draft
instead. Report back with the posted text and the link to the message.
