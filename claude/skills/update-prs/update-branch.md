# Bring a PR's branch up to date

The one procedure for updating a PR's branch with its base, used by
`update-prs`, `address-pr-comments` (steps 5 and 8) and
`request-review`. Run it in a checkout on the PR's head branch with no
uncommitted work; never switch branches in a checkout that has some.

A push dismisses an approval when it brings anything new: new commits
(a fix in step 3 too), a merge that resolves conflicts, and any push at
all to a PR above the bottom of a GitHub stack (the ruleset is
evaluated against the stack's base), even a clean merge of the branch
below. A clean merge of the default branch into a PR based on it keeps
the approval, and so, usually, does GitHub's own rebase after a stack
merge. Whether to update at all, and whether losing an approval is
acceptable, is the caller's decision, made before this runs, under
"Stacking and updating PRs" in the global instructions: take base
changes in once, right before landing, unless a conflict or a fix the
PR needs forces it sooner.

## 1. Sync with the remote

`git fetch origin`. If the local branch is behind its remote, pull with
`--ff-only`. If it has diverged, stop and ask, unless GitHub rewrote
it: after a PR lower in its GitHub stack merged, GitHub rebases the
rest of the stack onto the base and force-pushes it
(`head_ref_force_pushed` in the PR's timeline right after that merge).
Then, with no local commits missing from the remote, reset to the
remote. When the merged PR's changes conflict with this branch,
GitHub only retargets it (`automatic_base_change_succeeded`, no
force-push) and leaves it conflicting, its diff showing the merged
PR's changes too: update it with step 2 right away, so reviewers see
only its own changes again.

## 2. Merge the base

`git merge origin/<base>`, where the base is the PR's base branch: the
branch below it for a stacked PR. On a pushed branch, merge rather than
rebase, so the push needs no force, review comments keep their anchors
and commit SHAs cited in replies stay valid. Rebase instead when none
of that is at stake: the branch has commits nobody has seen (unpushed),
or repo guidance requires a linear history. A rebase of pushed commits
needs a force-push, which prompts for Daniel's go-ahead.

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

Plain `git push`. If the push is rejected because the remote moved, go
back to step 1 rather than force-pushing.

## 5. Carry it up the stack, up to the first approved PR

GitHub refuses to merge a stack from a PR whose branch doesn't contain
the one below it, but merging the stack up to this PR still works, and
GitHub then rebases the PRs above onto the base itself, usually keeping
their approvals (merge commits from carrying updates up are dropped).
So for the PRs above this one in a GitHub stack (the `stack` field of
`gh api repos/<owner>/<repo>/pulls/<n>`), bottom up, run steps 1–4 in
each branch with the branch below as the base, as long as the PR isn't
approved: that keeps the stack mergeable in one go and costs no
approval. Stop below the first approved PR, since the push would
dismiss its approval, unless it needs the change (its code or tests
depend on it, or it conflicts with it): it takes the change when the
stack lands up to this PR. Don't use `gh stack rebase`, `sync` or
`push` for this: they rebase and force-push every branch.

## 6. Watch CI

`gh pr checks <url> --watch`, in the background (`run_in_background`
or `Monitor`) when other work can go on meanwhile. Fix a failure the
update caused, rerun the checks and push. Rerun a failure unrelated to
the change once (`gh run rerun <run id> --failed`); if it fails again,
report it with the check's URL.
