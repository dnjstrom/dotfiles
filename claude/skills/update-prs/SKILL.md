---
name: update-prs
description: Bring Daniel's open PRs in the demaai org (or the PR URLs given) up to date with their base and free of conflicts — merge the base in (no force-push), resolve conflicts, run the repo's checks, push, carry updates up GitHub stacks to the first approved PR and watch CI — while leaving approved PRs that are only behind alone, since a push dismisses their approval. Hands each PR to the Claude session that opened it when that session is still running. Ends with a table of every PR's session, review status and what Daniel can do next. Use when asked to update PRs, bring them up to date with main, sync them with their base, or make them conflict free.
argument-hint: [PR URLs…]
---

Bring these PRs up to date: $ARGUMENTS (none: all of Daniel's open PRs
in the demaai org).

Asking for this skill is Daniel's approval to merge each PR's base into
its branch and push, plainly, under the rules below and "Stacking and
updating PRs" in the global instructions. Don't force-push.
Leave Daniel's personal repos (`dnjstrom/*`) out, even when named.

## 1. Find each PR's state

```sh
bash ~/.claude/skills/update-prs/scripts/status.sh [PR URLs…]
```

It prints one JSON line per PR, stacked PRs bottom first: `base`,
`head`, `draft`, `decision` (`reviewDecision`), `mergeable`,
`behindBy` (base commits the branch lacks), `stack` (`id`, `position`,
`size`, or null), `sync` (`conflicting`, `behind` or `up to date`) and
`approvalAtStake`: approved and into the default branch or in a GitHub
stack, so a push can dismiss the approval (any push above a stack's
bottom; on a PR into the default branch, anything beyond a clean merge
of it). For the report it also gives
`status`, `ci`, `requested` (people), `requestedTeams` and
`unresolvedThreads`. Report a PR given as an argument that isn't open,
and drop it.

## 2. Decide what to update

- **Up to date:** nothing to do.
- **Approved and only behind** (`approvalAtStake`, `sync` `behind`):
  leave it. No demaai repo requires up-to-date branches to merge, so an
  update gains nothing, and in a stack, or when the merge breaks a
  check that needs a fix, it costs the approval.
- **Approved and conflicting:** update it. The conflict has to be
  resolved before it can merge anyway, so the approval is lost either
  way. Afterwards re-request review from everyone whose approval the
  push dismissed (`latestReviews` with state `APPROVED` in
  `gh pr view <url> --json latestReviews`):
  `gh pr edit <url> --add-reviewer <login>`.
- **Everything else behind or conflicting**, drafts included: update
  it.
- **Approved, behind, and `mergeable` still `UNKNOWN`:** GitHub hasn't
  worked out yet whether it conflicts. Run `status.sh <url>` again once
  the others are done, and report it as unknown if that doesn't settle
  it. (A branch that lacks no base commits can't conflict.)

In a GitHub stack any push to an approved PR above the bottom one
dismisses its approval, even a clean merge of the branch below. Treat a stack as one unit, from its lowest PR to update up to
its first approved PR above that, as step 5 of update-branch.md
describes: every unapproved PR in between merges the one below, even
when it showed up to date, so the stack stays mergeable in one go. An
approved PR above is left alone unless it conflicts with the branch
below; it takes the update when the stack lands up to the PR below it
and GitHub rebases the rest. When the bottom PR is left alone, the
unapproved PRs above it still get updated where they're behind or
conflict with the branch below.

## 3. Hand each unit to its owner, or do it here

A unit is a single PR, or a stack's PRs from its lowest one to update
up to its first approved one. Run
`bash ~/.claude/skills/supervisor/scripts/sessions.sh`: a session owns
a PR when the PR's URL is in its `prs`. Skip sessions whose
`unattendedReview` is true.

- **One live session owns every PR in the unit:** it has the branch
  checked out and the context to resolve conflicts, so hand the unit to
  it with `SendMessage`. Say, first line self-contained: Daniel asked to
  bring these PRs up to date (his words and their time); the PR URLs,
  bottom up; to follow `~/.claude/skills/update-prs/update-branch.md`;
  for an approved, conflicting PR, to re-request review from its
  approvers afterwards; and to reply to you by `SendMessage`, once CI
  finishes, with one line per PR: updated with CI's result, or failed
  and why. An idle session acts on it at once; a busy one, or one
  waiting on a dialog, when its current turn ends: report which.
- **This session owns them:** do it here.
- **Otherwise:** do it yourself, in this order of checkouts:
  1. the dex stack or workspace worktree that already has the PR's
     head branch checked out with no uncommitted work (`dex ls`, then
     `dex path <stack> <repo>`; `git -C ~/Dema.ai/repositories/<repo>
     worktree list`)
  2. a new stack: `dex new <PR URL> -d`, run as the global
     instructions describe. Repos dex doesn't run get a worktree only.
     Clone a repo missing from `~/Dema.ai/repositories` there first
     (`gh repo clone demaai/<repo> ~/Dema.ai/repositories/<repo>`).

  Never use a primary clone in `~/Dema.ai/repositories`, or a checkout
  with uncommitted work or on another branch. With several units to do
  yourself, run each in its own background `general-purpose` subagent,
  given the unit's PR URLs, its checkout and
  `~/.claude/skills/update-prs/update-branch.md`, so the CI waits run
  side by side.

  When a live session owns some of the PRs you updated (a stack split
  across sessions), tell it afterwards by `SendMessage` which of its
  branches moved, so it pulls with `--ff-only` before its next change.

Per unit, follow [update-branch.md](update-branch.md), steps 1–6. A
conflict that needs a judgement call goes to Daniel with
`AskUserQuestion`: the files, both sides' intent and a recommended
resolution. If nobody answers in time, abort the merge and report it.

Once a unit's PRs are pushed and green, delete the stack this run
created for it with `dex delete --stack <name> -y`: it holds nothing
unpushed. Keep a checkout that already existed.

## 4. Report

Once every unit you did yourself has finished, run `status.sh` again
for the PRs' current state, and end with a table that gets Daniel up
to speed at a glance: one row per PR, in `status.sh` order, so stacked
PRs sit together.

| PR | Title | Session | Status | Next |
| --- | --- | --- | --- | --- |
| [merchant-health#121](https://github.com/demaai/merchant-health/pull/121) | Dismiss a churn signal | Churn dismiss | open | — |

- **PR:** `[<repo>#<n>](<url>)`.
- **Title:** the PR's title, shortened to a few words.
- **Session:** the tmux window name of the session that owns the PR
  (`window` in `sessions.sh`, e.g. `Churn dismiss`), not a ticket ID
  or session name, so Daniel can switch to it; `—` when no live
  session owns it.
- **Status:** the `status` field: `draft`, `open` (ready, with no
  request to a person pending), `review requested` (from a person by
  name), `re-approval requested` (from someone whose approval a push
  dismissed), `changes requested` or `approved`. Add the stack
  position for a stacked PR (`draft, stack 2/4`).
- **Next:** what Daniel can do to move the PR forward, in a few words,
  such as:
  - decide a conflict the update couldn't resolve (the files)
  - look at a failing check that isn't the update's (its URL)
  - address unresolved threads or requested changes
    (`unresolvedThreads`, `changes requested`): with
    `address-pr-comments`, or in the owning session
  - review a green draft, then run `request-review`
  - merge an approved, green PR (an approved PR that's only behind
    can merge as it is)

  `—` when the PR only waits on reviewers: Daniel follows up on those
  himself. `updating` while its owner hasn't replied yet.

Owners' replies arrive as messages, maybe after this turn. When one
arrives, print the table again with its rows filled in.
