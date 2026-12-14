# Bring a PR's branch up to date

The one procedure for updating a PR's branch with its base, used by
`update-prs`, `address-pr-comments` (steps 5 and 8) and
`request-review`. Run it in a checkout on the PR's head branch with no
uncommitted work; never switch branches in a checkout that has some.

A push to a PR into the repo's default branch dismisses its approval; a
push to a PR higher in a GitHub stack (base isn't the default branch)
keeps it. Whether losing an approval is acceptable is the caller's
decision, made before this runs.

## 1. Sync with the remote

`git fetch origin`. If the local branch is behind its remote, pull with
`--ff-only`. If it has diverged, stop and ask, unless GitHub rewrote
it: after a PR lower in its GitHub stack merged, GitHub rebases the
rest of the stack onto the base and force-pushes it
(`head_ref_force_pushed` in the PR's timeline right after that merge).
Then, with no local commits missing from the remote, reset to the
remote.

## 2. Merge the base

`git merge origin/<base>`, where the base is the PR's base branch: the
branch below it for a stacked PR. Merging, not rebasing, so the push
never needs force, review comments keep their anchors and commit SHAs
cited in replies stay valid. Rebase only if repo guidance requires a
linear history, and then ask before force-pushing.

Resolve conflicts that have one clear answer: both sides' changes kept
(imports, neighbouring edits), lockfiles and generated files
regenerated with the repo's tool rather than merged by hand. A conflict
that needs a judgement call (two behaviours that can't both hold, a
refactor on one side and new logic on the other) is the PR author's:
stop and ask. When nobody can be asked in time (a delegated or
unattended run), `git merge --abort` and report the conflicting files
and why.

## 3. Check

Run the repo's checks: `dex check` in a dex stack, otherwise the lint,
type check and test commands from the repo's `CLAUDE.md`/`AGENTS.md`,
or the ones its CI workflow runs. Fix what the merge broke (a renamed
function the branch still calls, a changed signature) in a separate
commit with a short imperative message. A failure that also happens on
the base isn't the branch's: leave it and report it.

## 4. Push

Plain `git push`; never force-push. If the push is rejected because
the remote moved, go back to step 1.

## 5. Carry it up the stack

If PRs sit above this one in a GitHub stack (the `stack` field of
`gh api repos/<owner>/<repo>/pulls/<n>`), then in each PR's branch
above it, bottom up, run steps 1–4 with the branch below as the base.
GitHub refuses to merge a stack in which a branch doesn't contain the
one below it. Never use `gh stack rebase`, `sync` or `push` for this:
they rebase and force-push.

## 6. Watch CI

`gh pr checks <url> --watch`, in the background (`run_in_background`
or `Monitor`) when other work can go on meanwhile. Fix a failure the
update caused, rerun the checks and push. Rerun a failure unrelated to
the change once (`gh run rerun <run id> --failed`); if it fails again,
report it with the check's URL.
