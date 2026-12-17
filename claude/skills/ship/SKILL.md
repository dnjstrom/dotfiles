---
name: ship
description: Run the full research → plan → validate → implement → review pipeline for a piece of work, keeping the PR description and Linear current. With `--unattended` (started by `overnight`) it runs to a draft PR without stopping for Daniel.
argument-hint: <topic, ticket ID, or feature to work on> [--unattended [--brief <path>]]
disable-model-invocation: true
---

Work through the following pipeline for: $ARGUMENTS

**Unattended:** `--unattended` among the arguments means the `overnight`
skill started this run in its own tmux window and nobody watches it
until morning. Follow [unattended.md](unattended.md) throughout: it
overrides every step below that asks, waits or stops for Daniel.

Every PR corresponds to a Linear issue (the ticket, or one sub-issue per
PR when the work spans several PRs), and its branch is that issue's Linear
branch name (`branchName` from the Linear `get_issue` tool). That's what
lets Linear's GitHub integration link the PR and move the ticket's status,
so no status updates are ever posted by hand.

The plan file (native plan mode's) is the pipeline's record. It starts
with a short **State** section: the current step and loop round, what
has been approved, the stack or branches, any sub-issues and PR URLs,
and the **Decisions taken** and deviations to raise at the next
checkpoint. Update it at every step, and hand the plan file's path, not a
pasted copy, to every subagent and skill that needs the plan.

Daniel reviews and approves at two checkpoints: when the plan is ready
(step 5) and when the draft PRs are pushed with CI green (step 9).
Between them, don't stop for approvals or confirmations. Questions are
different: ask rather than assume when the answer would change what
gets built in a way Daniel would notice reviewing the PR (behaviour,
scope, an interface, data or migrations) and the code, primer, ticket
and repo conventions don't settle it. Settle everything else yourself
and record it under **Decisions taken** in the State section, to raise
at the next checkpoint. Batch questions so the work stops once, not per
question. Besides these questions, the only reasons to stop early are
listed in steps 6 and 8 and in *Review loops*.

1. **Research** — first look for existing work: for dema, `dex ls` for a
   stack named after the ticket; elsewhere, a branch named after it
   (local or remote); and an open PR for it. If there is a plan file for
   it from an earlier `/ship` run, read its State and resume at the step
   it names instead of starting over. Otherwise invoke the
   `research-primer` subagent on this topic and wait for its primer.
   First make sure it reads current code:
   - Run `git fetch` in each repo likely involved (the stack's
     worktrees, or the clones in `~/Dema.ai/repositories`), since the
     subagent runs in plan mode and may not be able to.
   - Tell the primer which ref to read per repo: the existing stack's or
     branch's ref if there is one, otherwise `origin/<default>`. Check
     the primer's "Code researched" section matches before moving on.
   - Then read the key files the primer cites yourself before planning.
2. **Workspace** — follow [workspace.md](workspace.md). If the session is
   in plan mode, which blocks creating it, do this step right after
   approval in step 5 instead.
3. **Plan** — in native plan mode, write the implementation plan to the
   plan file. Do not start implementing yet. The plan states:
   - the phases, or, if the work is best shipped as several PRs, the PRs
     in merge order, each with its scope and what it depends on. Size
     them for the reviewer, as "Stacking and updating PRs" in the global
     instructions describes: each reviewable in one sitting, neither
     many tiny PRs nor one large one. Say which PRs build on which;
     the rest start from `main`
   - what's explicitly out of scope
   - per phase, success criteria split into **automated** (the exact
     commands: tests, type check, lint, `dex check`) and **manual** (what
     to exercise in the running app), and the test cases to add
   - for a large or contested change, the main alternative approach and
     why the plan doesn't take it
   - for a UI change (anything that changes what a user sees: pages,
     components, styles, layout, copy, UI states), a **Design** section:
     the screens and states affected (including loading, empty, error
     and long content), the Figma design if the ticket or primer links
     one (otherwise say there is none), the design-system components
     and patterns to reuse (for dema-app, its `design-ui` skill and
     `docs/design/`), the **reference screen**: the existing screen
     that's the best model to match in layout, density and feel (from
     the ticket if it names one, otherwise picked from the app, with
     why), whether the change gets design options in step 6 (see
     there), and the before/after screenshot cases to capture
   - **Open questions**: the primer's open questions and contradictions,
     plus any decision the plan would otherwise have to assume (scope,
     edge cases, error handling, backward compatibility), each with a
     recommended option and whether it's worth asking (see above). Write
     the plan assuming the recommendations.
4. **Validate** — run the plan through a review loop (see *Review loops*
   below) with the `plan-validator` subagent, still in plan mode. A round
   requests a major change when its verdict is "needs revision" or "needs
   more research"; revise the plan (doing the extra research if asked)
   and validate again. Missing decisions it raises go into the plan's
   Open questions rather than to Daniel. Report each round's verdict,
   assumptions, risks, and missing decisions plainly.
5. **Checkpoint: plan** — the first of the two checkpoints.
   - If there is no Linear ticket, invoke `admin` to draft one; if the
     plan splits the work into several PRs, have it draft one sub-issue
     of the ticket per PR.
   - Ask the Open questions worth asking with `AskUserQuestion`, at
     most five, each with its recommended option first. List the rest
     with the assumption taken, so Daniel can still overrule any. Fold
     the answers into the plan; if one changes the plan materially,
     rerun step 4 before going on.
   - If `admin` drafted tickets, add a question to that same
     `AskUserQuestion` call: "Create these N Linear tickets once the
     plan is approved?", listing each title. Auto mode only lets
     tickets be created on Daniel's own consent, and approving the plan
     text doesn't count as that. If it already holds five questions,
     move the least important one to the list of assumptions taken.
   - Present the plan and the ticket drafts with `ExitPlanMode` and stop.
     Do not implement until it's explicitly approved.
   Approval covers everything up to the next checkpoint: creating the
   drafted tickets, implementing, reviewing, pushing the branches, opening
   draft PRs and fixing CI. Once approved, create the tickets yourself
   with the Linear tools, exactly as `admin` drafted them; `admin` only
   drafts. Use each one as its PR's issue, and its Linear branch name as
   the PR's branch, from then on. Skip the ticket only if Daniel declines
   it.
6. **Implement** — work through the plan phase by phase:
   - For several PRs, one branch per PR, named after its sub-issue's
     Linear branch name. Branch a PR off the one it builds on, as the
     plan says, and everything else off `origin/<default>`. Steps 6–8
     run per PR, in merge order.
   - Write or extend tests alongside the code, test first where the
     behaviour is testable.
   - **Design options**, before any other work, for a UI change that
     adds a screen, panel or flow, or reworks a layout, and that has no
     Figma design to follow. Skip them for a small change whose shape
     an existing pattern settles (copy, one control, a style fix), and
     say so.
     - Build two or three genuinely different options (layout,
       hierarchy or interaction, not colour swaps) as throwaway
       prototypes with the repo's real components and tokens: a
       Storybook story or a temporary route, with mock data (dema-app:
       its `prototype-data` skill). Don't commit them.
     - Screenshot each at a narrow and a wide viewport, look at the
       screenshots next to the reference screen's, and refine each
       option once against what looks weakest.
     - Ask Daniel to pick one with `AskUserQuestion`, each option's
       screenshot paths and its trade-off in its description, the
       recommended one first, batched with any other open question.
       Record the choice under **Decisions taken**, then delete the
       prototypes and build the chosen option.
   - For a UI change, capture the **before** screenshots of each case in
     the Design section before editing, following the repo's
     visual-evidence workflow (dema-app: its `frontend-visual-evidence`
     skill), or else saving them to the scratchpad, never the repo.
   - **Look and fix**, for a UI change, once a phase renders: screenshot
     its cases at a narrow and a wide viewport and judge them as a user
     would, next to the reference screen and the Figma design or chosen
     option, if any. Name the three weakest things (hierarchy,
     alignment, spacing, density, states, copy), fix them, and look
     again; stop after three rounds or when nothing worth fixing is
     left. Then capture the matching **after** screenshots.
   - After each phase, run its automated criteria and report the commands
     and their results. A phase is done only on that fresh evidence, never
     on a subagent's say-so. Then commit, in small commits with short
     imperative messages matching `git log`.
   - If the code contradicts the plan, or the plan turns out wrong, record
     the deviation in the State section. A small one (a detail the plan
     didn't pin down, a different helper or file) is handled and raised at
     step 9. A material one (a change of approach, scope or behaviour
     Daniel would expect to sign off on) stops the pipeline: show it,
     take it back through step 4, and wait for approval.
   - Before the review: `git fetch`, bring in `origin/<default>` and
     rerun the automated criteria. Until the branch is pushed, rebasing
     onto it is fine; once pushed, merge it in, as "Stacking and
     updating PRs" in the global instructions describes. For stacked
     branches, update the bottom one and then each branch above from
     the one below, bottom up; keep them in sync the same way whenever
     a lower branch changes (once the PRs are open, as step 5 of
     `~/.claude/skills/update-prs/update-branch.md` describes), not
     with `gh stack rebase`, `sync` or `push`, which force-push. Then
     check the manual criteria in the running app (the `dex` skill for
     dema, otherwise the `run` skill). If that isn't possible, record why for step 9. For a UI change, leave the app
     running for the review.
7. **Review** — run the branch through a review loop, each round a run
   of the `review-pr` skill in local mode (see *Called from a review
   loop* in its `local-mode.md`), passing the round number, the plan
   file, from round 2 on the previous round's findings, and for a UI
   change the running app's URL (with how to sign in), the screenshot
   folder and the reference screen, so its design reviewer reviews the
   rendered UI and its polish. A round
   requests a major change when it reports any blockers (verdict
   "net-positive with required fixes" or "needs rework"); fix them and
   review again. Apply suggestions that fit the plan along the way, and
   record the rest for step 9; suggestions alone don't trigger another
   round. Report blockers and suggestions each round. After fixes that
   change the UI, recapture the affected **after** screenshots.
8. **Push and open draft PRs** — no pause here; the plan approval covers
   it.
   - Check the branch is the issue's Linear branch name. If it isn't
     (e.g. an existing branch was reused), put the issue ID in the PR
     description so the integration still links it.
   - `git push -u`, then open a draft PR with `gh pr create --draft`,
     its body written with the `write-pr-description` skill, given the
     review's "CI bot will raise this" explanations so the description
     pre-empts them. For a UI
     change, attach the current before/after screenshots as the repo's
     visual-evidence workflow, or else `write-pr-description`'s
     *Screenshots* section, describes; leave its Linear update to the
     `admin` drafts in step 9. When the PR already exists and the
     screenshots changed since, update its body the same way. Don't
     force-push, and never mark the PR ready.
   - Before opening the first PR, look for Daniel's other open PRs in
     the repo that change the same files as this work (`gh pr list
     --author @me --state open --json url,headRefName,files` against
     `git diff --name-only origin/<default>...`), other tickets' and
     other sessions' included. Shared files alone aren't a reason to
     stack: build on another PR only when this work needs its code, or
     both change so much of the same code that side by side they'd
     conflict at every merge, and each update after approval would
     cost a re-review. Then build on the GitHub stack holding it
     (with several, the one with the most overlap) instead of `main`,
     keeping the stack shallow:
     merge its top branch into this branch, resolve the conflicts, rerun
     the automated criteria, open the bottom PR with `--base` set to
     that branch, and append the PRs to the stack with `gh stack link
     <stack number> <PR URL>...` (`stack.number` in `gh api
     repos/<owner>/<repo>/pulls/<n>`; for an unstacked PR, pass its URL
     first instead). Record it under **Decisions taken**.
   - For several PRs, open each with `--base` set to the branch below
     it; once the top one is open, link them all into a GitHub stack,
     bottom to top, with
     `gh stack link <PR URL>...` (without `--open`, so they stay
     drafts). Plain `gh pr create` never creates the stack on GitHub,
     only PRs that GitHub then offers to stack. A stack merges from its
     top PR, everything below it in one go, and after a merge GitHub
     rebases the rest of the stack itself. Any push to an approved PR
     in a stack dismisses its approval.
   - After any later push to a PR with PRs above it in a stack, other
     tickets' included, carry it up to the first approved PR as step 5
     of `~/.claude/skills/update-prs/update-branch.md` describes.
   - Watch CI with `gh pr checks --watch`. If a check fails because of
     the change, fix it, rerun the automated criteria, push again, and,
     if the fix changes what the PR does, update its body with
     `write-pr-description`. If a failure looks unrelated (flaky,
     infrastructure), rerun it once; if it still fails, record it for
     step 9. Stop early only if CI won't go green after three fix
     attempts.
9. **Checkpoint: draft PRs** — the second checkpoint, once every PR is
   pushed and its CI is green (or the failure is recorded). Invoke
   `admin` with the ticket (and sub-issues), the PR URLs, the
   deviations and Decisions taken from the State section, and anything
   the work left that must not get lost: a known bug or risk left in
   place, a dropped requirement, a step after shipping, a deferral
   Daniel agreed to, or news someone else has to act on. It checks the
   ticket descriptions for drift against those and drafts only what
   clears its bar. Unapplied suggestions and ideas stay in this
   message, not in tickets. Run the `explain` skill on the ticket
   (or the PR URLs when there's no ticket). Then present, in one message:
   - each PR's URL and CI status
   - for a UI change, the design option picked in step 6 (or why there
     were none), the cases screenshotted, and the design review's
     unapplied suggestions, asking Daniel to sign off on the visuals in
     the draft PR's screenshots section (its URL), not in local files,
     with `AskUserQuestion`. First read the published body back and
     check it shows exactly the current pair per case, each a
     `github.com/user-attachments` image; fix it with step 8's upload
     if not
   - what wasn't verified (manual criteria that couldn't be run,
     unrelated CI failures)
   - the deviations and Decisions taken from the State section, asking
     about any Daniel may want changed with `AskUserQuestion`
   - review suggestions left unapplied
   - the `admin` drafts in full, or that there's nothing for Linear
   - the `explain` output, as it came
   Stop there. Daniel reviews the draft PRs; `request-review` then brings
   them up to date, marks them ready and posts the review request. Post
   the `admin` drafts yourself, exactly as approved, only once they're
   explicitly approved; nothing gets posted to Linear without that
   sign-off. Changes Daniel asks for go back through steps
   6–8. Finally, offer `request-review` for that.

## Review loops

Steps 4 and 7 loop between revising and re-reviewing until a round
requests no major changes. Count the rounds and say which one is running
("validation round 3"). Abort the pipeline if a 5th round still requests
major changes, or earlier if a blocker or concern that an earlier round
marked resolved comes back: don't start another round, and don't move on
to the next step. Tell the user why the work won't settle:

- what each round asked for, one line per round
- which concerns keep coming back, or which fixes keep undoing each other
- the underlying disagreement or open decision, as far as it can be named
  (e.g. the plan's approach conflicts with a constraint, or the reviewer
  and the plan want different things)
- what would unblock it: a decision from the user, more research, or a
  smaller scope

An aborted loop is one of the few early stops between the checkpoints.

Give a short update at each numbered step. If a step doesn't apply (e.g. no
Linear ticket exists for this work), say so explicitly rather than skipping
it silently.
