---
name: cleanup
description: Clean up after a finished piece of work — check nothing is left undone, then delete its dex stack or workspace in ~/Dema.ai/workspaces (worktrees, branches, DBs) and kill its tmux window. Use only when Daniel asks to clean up, including "/cleanup" written inside a message, never on your own initiative.
argument-hint: [stack, ticket ID, branch or PR…] (default: what this session worked on)
---

Clean up: $ARGUMENTS

Run every `dex` command as the global instructions describe, from
`~/Dema.ai` with `--stack <name>` (not from inside the workspace, which
is about to go). Use absolute paths and `git -C` throughout; if this
session's cwd is inside the workspace, don't `cd` back into it.

## 1. Find the target

- **Workspace**: with no argument, what this session worked on: the
  stack or workspace in the conversation (a `/ship` plan file's State,
  `dex` commands run, `review-pr`'s workspace) or the cwd if it's inside
  `~/Dema.ai/workspaces`. Otherwise match each argument against
  `dex ls --json` and the folders in `~/Dema.ai/workspaces` (stack names
  are the lowercased ticket ID, possibly with a slug; review workspaces
  are the PR's head branch with `/` as `-`). Several arguments are
  several targets, each run through steps 2–4. If a target matches
  nothing or more than one folder, ask.
- **Kind**: a dex stack if `dex ls --json` lists it; otherwise a plain
  workspace (from `~/Dema.ai/scripts/ws` or `ws-worktrees`). List its
  contents: the git worktrees in it (each repo's branch, and its primary
  clone from `git rev-parse --git-common-dir`) and anything else
  (`REVIEW.md`, `review-drafts/`, `.context/`, `.ticket.json`, notes).
- **tmux window**: with no argument, this session's own window
  (`tmux display -p -t "$TMUX_PANE" '#{window_id} #{window_name}'`).
  Otherwise the window whose panes' `pane_current_path` is inside the
  workspace, or whose name or pane titles name the ticket, stack or
  branch (`tmux list-panes -a -F '#{window_id} #{window_name}
  #{pane_current_command} #{pane_current_path} #{pane_title}'`). One
  clear match is the window; none means no window to kill; several, or a
  loose name match, go into step 3's question. Outside tmux, skip it.
  Note any pane running something other than a shell or Claude (a dev
  server, an editor), since killing the window ends it.

## 2. Classify and check

Find the Linear ticket (the stack's `dex issue`, the ticket ID in the
name or branch, `.ticket.json`) and the PRs for each worktree's branch
(`gh pr list -R <owner/repo> --head <branch> --state all --json
number,url,state,isDraft,author,headRefOid`; for a stack, `dex status
--json` has them too). Then it's one of:

- **Daniel's own ticket** — the ticket is assigned to Daniel, or the
  PRs are his. Check there's no work left:
  - every worktree is clean and has no commits missing from a remote
    (`git status --porcelain`, `git log <branch> --not --remotes`),
    unless they're in a merged PR (its `headRefOid` contains them)
  - no open PR for any branch, drafts included
  - the ticket is in a completed or canceled state, and so are its
    sub-issues; an open ticket with every PR merged usually means
    unfinished scope or a rollout step, so say which
  - notes in the workspace (`.context/`, plan files) don't list
    follow-ups that have no ticket yet
- **A review of someone else's work** — the PR's author isn't Daniel
  (`gh api user -q .login`), or the workspace holds review files. Check:
  - the review was posted: Daniel has a submitted review on the PR
    (`gh api repos/<owner>/<repo>/pulls/<n>/reviews`), and no `PENDING`
    one or unposted drafts in `review-drafts/` or `REVIEW.md`; saved
    drafts with nothing posted mean the review is unfinished
  - the worktree has no local changes or commits (a review shouldn't
    have any; if it does, show them)
  - the PR's state, for the summary
- **Anything else** (a spike, an exploration, someone else's branch
  without a PR) — check the worktrees for uncommitted changes, untracked
  files and commits missing from a remote, and summarise any notes or
  other files in the workspace.

Don't change the ticket or post anything: Linear's GitHub integration
keeps status in sync. If a check turns up a follow-up worth a ticket,
offer to have `admin` draft one.

## 3. Confirm only when needed

If every check passed and the window match is clear, go straight to
step 4. Otherwise ask once per target with `AskUserQuestion`, listing
each finding (with the diff stat, commits, PR URLs or file names it
concerns) and the window that would be killed with its panes' commands.
Options: keep everything (recommended when work would be lost), clean up
anyway, or clean up but keep the window. Uncommitted or unpushed work is
only ever deleted on an explicit "clean up anyway".

## 4. Clean up

In this order, so a failure leaves the window to work in:

1. **Dex stack**: `dex delete --stack <name>`, adding `-y` only when
   step 2 found nothing unpushed or Daniel chose "clean up anyway" (it
   otherwise keeps worktrees it can't ask about). It stops the stack,
   drops its DBs and state, and deletes the worktrees it made and their
   branches.
2. **Plain workspace worktrees**, and any dex left behind: per worktree,
   `git -C <primary clone> worktree remove <path>` (`--force` only with
   "clean up anyway"), then `git -C <primary clone> branch -D <branch>`
   if every commit on it is on a remote or in a merged PR and it isn't
   the default branch. Never touch remote branches.
3. **The folder**: once no git worktree is left in it, remove
   `~/Dema.ai/workspaces/<name>` with what's left (the files step 1
   listed and step 2 checked). Then `git worktree prune` in each primary
   clone involved.
4. **Report** what was deleted and what was kept, and why (one line
   each): stack, worktrees, branches, folder, window.
5. **tmux window**, last: for another window, `tmux kill-window -t <id>`.
   For this session's own window, the report above must already be
   written, since killing it ends this session: schedule it with
   `tmux run-shell -b 'sleep 5; tmux kill-window -t <id>'` as the final
   tool call, and end with one line saying the window closes in 5
   seconds.
