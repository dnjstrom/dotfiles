---
name: ship
description: Run the full research → plan → validate → implement → review pipeline for a piece of work, keeping the PR description and Linear current.
argument-hint: <topic, ticket ID, or feature to work on>
disable-model-invocation: true
---

Work through the following pipeline for: $ARGUMENTS

Every PR corresponds to a Linear issue (the ticket, or one sub-issue per
PR when the work spans several PRs), and its branch is that issue's Linear
branch name (`branchName` from the Linear `get_issue` tool). That's what
lets Linear's GitHub integration link the PR and move the ticket's status,
so no status updates are ever posted by hand.

The plan file (native plan mode's) is the pipeline's record. It starts
with a short **State** section: the current step and loop round, what
has been approved, the stack or branches, and any sub-issues and PR
URLs. Update it at every step, and hand the plan file's path, not a
pasted copy, to every subagent and skill that needs the plan.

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
2. **Clarify** — collect the primer's open questions and contradictions,
   plus any decision the plan would otherwise have to assume (scope, edge
   cases, error handling, backward compatibility). Ask at most five, with
   `AskUserQuestion`, each with a recommended option. If nothing is open,
   say so and move on.
3. **Workspace** — follow [workspace.md](workspace.md). If the session is
   in plan mode, which blocks creating it, do this step right after
   approval in step 6 instead.
4. **Plan** — in native plan mode, write the implementation plan to the
   plan file. Do not start implementing yet. The plan states:
   - the phases, or, if the work is best shipped as several PRs, the PRs
     in merge order, each with its scope and what it depends on
   - what's explicitly out of scope
   - per phase, success criteria split into **automated** (the exact
     commands: tests, type check, lint, `dex check`) and **manual** (what
     to exercise in the running app), and the test cases to add
   - for a large or contested change, the main alternative approach and
     why the plan doesn't take it
5. **Validate** — run the plan through a review loop (see *Review loops*
   below) with the `plan-validator` subagent, still in plan mode. A round
   requests a major change when its verdict is "needs revision" or "needs
   more research"; revise the plan (doing the extra research if asked)
   and validate again. Report each round's verdict, assumptions, risks,
   and missing decisions plainly.
6. **Pause for approval** — present the (possibly revised) plan with
   `ExitPlanMode` and stop. Do not implement until it's explicitly
   approved. If there is no Linear ticket, first invoke `admin` to draft
   one; if the plan splits the work into several PRs, have it draft one
   sub-issue of the ticket per PR. Present the drafts with the plan. Once
   the plan and drafts are approved, re-invoke `admin` in send mode to
   create them, and use each one as its PR's issue, and its Linear branch
   name as the PR's branch, from then on. Skip the ticket only if Daniel
   declines it.
7. **Implement** — work through the plan phase by phase:
   - For several PRs, one branch per PR, named after its sub-issue's
     Linear branch name and stacked in merge order with `gh stack`. Steps 7–9 run per PR, in merge order.
   - Write or extend tests alongside the code, test first where the
     behaviour is testable.
   - After each phase, run its automated criteria and report the commands
     and their results. A phase is done only on that fresh evidence, never
     on a subagent's say-so. Then commit, in small commits with short
     imperative messages matching `git log`.
   - If the code contradicts the plan, or the plan turns out wrong, stop
     and show the deviation. A material change goes back through step 5
     and approval; never absorb it silently.
   - Before the review: `git fetch`, merge `origin/<default>` (merge, not
     rebase, as `address-pr-comments` does), and rerun the automated
     criteria. Then check the manual criteria in the running app (the
     `dex` skill for dema, otherwise the `run` skill). If that isn't
     possible, say so.
8. **Review** — run the branch through a review loop, each round a run
   of the `review-pr` skill in local mode (see *Called from a review
   loop* in its `local-mode.md`), passing the round number, the plan file, and from round 2
   on the previous round's findings. A round requests a major change
   when it reports any blockers (verdict "net-positive with required
   fixes" or "needs rework"); fix them and review again. Apply agreed
   suggestions along the way, but suggestions alone don't trigger
   another round. Report blockers and suggestions each round.
9. **Pause for manual review, then push** — present the final
   diff/summary and stop. Do not run `git push`, do not force-push, and
   do not create or update a GitHub PR until this has been explicitly
   approved. This applies regardless of permission mode and even if
   earlier steps ran unattended — nothing reaches the remote before this
   checkpoint. Once approved:
   - Check the branch is the issue's Linear branch name. If it isn't
     (e.g. an existing branch was reused), put the issue ID in the PR
     description so the integration still links it.
   - `git push -u`, then open a draft PR with `gh pr create --draft`,
     its body written with the `write-pr-description` skill. Never mark it
     ready.
   - Watch CI with `gh pr checks --watch`. If a check fails because of
     the change, fix it, rerun the automated criteria, push again (the
     approval covers fixes for CI), and report what changed.
10. **Sync** — invoke `admin` to draft the PR description update (what
    was actually built, remaining to-dos) and any follow-up tickets. A
    Linear comment is drafted only when reading it would change what
    someone does (a scope change, a decision affecting others, a blocker
    or question for someone else); never status changes or progress
    comments, which Linear's integration and the PR description cover. If
    there's nothing for Linear, say so. Present
    the draft in full and only re-invoke `admin` in send mode — with the
    exact approved content — once it's explicitly approved. Nothing gets
    posted to Linear or GitHub without that explicit sign-off, same as
    the push gate above. Finally, offer the `request-review` skill.

## Review loops

Steps 5 and 8 loop between revising and re-reviewing until a round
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

Give a short update at each numbered step. If a step doesn't apply (e.g. no
Linear ticket exists for this work), say so explicitly rather than skipping
it silently.
