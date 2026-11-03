---
name: explain
description: Explain in plain words what a piece of work is for and how each of its PRs contributes to that goal — the goal taken from the Linear ticket, or its parent ticket when the PRs belong to sub-issues — plus what's still missing. Read-only. Use when asked to explain, summarise or give an overview of a ticket's PRs, a stack's changes, or how a set of PRs fit together.
argument-hint: [Linear ticket ID | PR URLs… | stack] (default: what this session is working on)
---

Explain: $ARGUMENTS

The reader wants the big picture in a minute: what problem is being
solved, for whom, and which part of the solution each PR is. Not a code
review and not a changelog. Read-only: post, comment on or change
nothing.

## 1. Find the work

- **Starting point**: the arguments (ticket IDs, PR URLs or
  `owner/repo#number`, a stack name). With none, what this session is
  working on: the ticket, stack or PRs in the conversation, or the cwd's
  stack (`dex status --json` lists its PRs, `dex issue` its ticket, run
  as the global instructions describe) or branch.
- **The ticket each PR belongs to**: the ticket ID in its branch name or
  title, or the Linear link in its body.
- **The goal ticket**: if those tickets are sub-issues of one parent,
  the parent is the goal; otherwise the ticket itself. If the PRs span
  unrelated tickets, explain each group separately.
- **The full set**: from the goal ticket, every sub-issue and every PR
  linked to it or them (Linear `get_issue` attachments, or
  `gh pr list -R <repo> --search <ID> --state all`), not just the PRs
  named. Include local branches with no PR yet when a stack is the
  starting point.

## 2. Read

- **Goal ticket**: title, description and comments, for the problem,
  who has it and what done looks like. Skim linked docs or Slack threads
  only if the ticket's "why" is otherwise missing.
- **Each sub-issue**: title, description and state.
- **Each PR**: title, body, state, base branch (stacked PRs build on the
  one below) and `gh pr diff --name-only`. Skim the diff itself only
  where the body doesn't say what the PR does.

Several repos or many PRs: read the PRs in parallel with subagents,
each returning a few sentences on what its PR does and depends on.

## 3. Explain

Plain words, for someone who knows the product but not this code. No
function, field or file names unless the explanation needs one, and then
say what it is. Short sentences. If the ticket never says why the work
matters, say so rather than inventing a reason.

```
**<Goal ticket title>** [<ID>](<URL>)

**Goal** — 2–3 sentences: the problem, who it affects, what changes for
them when this is done.

**How it fits together** — one short paragraph on the shape of the
solution: the pieces and how they connect (e.g. "store the setting →
expose it in the API → show it in the app"). Add a small diagram only if
the flow has more than three steps or branches.

**PRs**, in the order they build on each other:
1. [<repo>#<n>](<URL>) (<state>, <sub-issue ID if any>) — what it does,
   then what part of the goal it delivers and what it needs or unlocks.
2. …

**Not covered yet** — parts of the goal no PR addresses, sub-issues
without a PR, rollout steps (flags, migrations, backfills) still to do.
Omit if nothing.

**Doesn't fit** — PRs or changes that don't serve the goal (unrelated
fixes, scope creep). Omit if nothing.
```

Keep each PR to one or two sentences. Present it in the terminal; offer
in one line to turn it into a page or doc only if it looks like it's
meant for someone else.
