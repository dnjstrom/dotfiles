# Local mode and review loops

Read from `SKILL.md` step 1 when the argument is empty, a local branch
name or a repo path, or when a review loop calls this skill.

## Local mode

Local mode is always a self-review: nothing goes to GitHub or Linear.

- Resolve the repo (the given path, else the current directory) and the
  branch (the given name, else the current branch). Find the base: the
  default branch from `git symbolic-ref refs/remotes/origin/HEAD`, after
  `git fetch origin <default>` so the base isn't stale. The diff base is
  `git merge-base origin/<default> <branch>`. If the branch is the
  default branch itself, review only uncommitted changes plus commits
  not yet on `origin/<default>`.
- Scope:
  - **Branch is checked out:** review commits since the merge base
    *plus* uncommitted work: `git diff <merge-base>` (staged and
    unstaged) and untracked files from
    `git ls-files --others --exclude-standard`. Read code straight from
    the working tree.
  - **Branch isn't checked out:** review only its commits, in a
    scratchpad worktree
    (`git worktree add --detach <scratchpad>/review-<branch> <branch>`),
    removed when done.
  - Tell the user the scope: commit count, whether uncommitted changes
    are included, and the base.
- If the branch has an open PR, or an upstream, check that the local
  branch includes the remote head: after `git fetch`,
  `git merge-base --is-ancestor <remote head> <branch>`. If it doesn't,
  the remote has commits that aren't local (pushed from elsewhere, or
  by a bot). Tell the user and ask whether to pull first or review the
  local state as it is. Don't pull on your own.
- Never modify the user's checkout: no staging, committing, stashing,
  checkout, or reformatting. Reviewers get the same rule.
- Gather intent from commit messages, a Linear ticket referenced by the
  branch name or commits, and this conversation. If an open PR already
  exists for the branch (`gh pr view <branch>`), use its description
  and existing threads too, but still review the local state. If the
  intent is still unclear, ask before reviewing rather than guessing.
  Route it as SKILL.md step 2 routes a PR description: the commit
  messages, ticket and a caller's plan go only to the architecture,
  claims and design reviewers. The CI bot keeps its own inputs, as in
  CI.
- Find repo review guidance and skip generated files as in PR mode.
- The code is Daniel's, so the trust rule doesn't apply: run the
  relevant tests, type check and linters in place. Note any failures.
- Give reviewers the repo path, the merge-base SHA, and whether
  uncommitted and untracked files are in scope, instead of a head SHA.
  When a ticket's branch spans several repos (a stack's worktrees),
  review them together: give each repo's path and merge base, and one
  `ciBot` entry per repo.

## Called from a review loop

The Review steps of `/ship` and `address-pr-comments` run this skill once per
round of a review loop (`/ship`, *Review loops*). The caller passes the
round number, the intent (the approved plan, or the comments being
addressed), the diff base if it isn't the merge base, and, from round 2
on, the previous round's findings. In that case:

- Use local mode, with the caller's diff base if given. Don't ask about
  scope or intent; the caller has settled both. Still stop and ask if the
  remote has commits that aren't local.
- **Round 1** runs every reviewer step 2 calls for.
- **Later rounds** review only the changes since the previous round,
  plus whether its blockers were resolved. Rerun only the reviewers that
  raised blockers, giving each its own earlier findings. Hand the rest
  of the new changes to one Agent-tool agent with `model: "opus"`, the
  neutral intent, and the shared brief, finding format and diff-bug and
  context checklists in [reviewers.md](reviewers.md). Then re-check
  yourself the plan's guarantees the new changes touch, and any new
  guarantee the new commits' messages make, for *Claims checked*. Run
  the full set again only if the changes since the previous round go
  beyond fixing its findings.
- Skip the `explain` summary (step 2) and the offer to apply fixes at
  the end of step 4: return the findings to the caller, which fixes
  them and starts the next round.
