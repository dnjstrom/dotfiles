# Unattended runs

`--unattended` means the `overnight` skill started this run before
Daniel left, in its own tmux window, and he reviews the result in the
morning. Nobody answers questions or approves anything until then, so
the run goes from research to draft PRs in one go. These rules override
`SKILL.md` wherever it asks, waits or stops for Daniel.

## Throughout

- Never call `AskUserQuestion`, `EnterPlanMode` or `ExitPlanMode`, and
  never wait for an answer. The window's name says which ticket it is
  (`tmux display-message -p -t "$TMUX_PANE" '#W'`); leave the name as
  it is until step 9.
- The plan file is `~/.claude/plans/ship-<ticket ID>.md`, written
  directly with no plan mode. Step 1 resumes from it like any plan file
  from an earlier run.
- `--brief <path>` names the brief `overnight` wrote: Daniel's answers
  and notes for this ticket. Read it before step 1; its answers settle
  the questions they cover, and they override the ticket where the two
  disagree.
- Wherever `SKILL.md` says to ask (a question, an Open question worth
  asking, a design option to pick, a Decision taken to confirm), take
  the recommended option and record it under **Decisions taken**,
  marked *unattended*, with the alternative and why it lost. The
  morning report lists these first.
- Don't do anything `SKILL.md` leaves to Daniel's explicit approval:
  creating Linear tickets, posting to Linear or Slack, marking a PR
  ready, force-pushing. When a permission check denies an action, don't
  look for another way to do the same thing; record it and treat the run
  as stuck (below) if the work can't go on without it.

## Per step

- **Step 1:** the ticket must exist (`overnight` checks); if it doesn't,
  stop and report. Read the notes task for the ticket, if any.
- **Step 5:** don't stop; go straight to step 6, the workspace (step 2)
  included. Create no Linear tickets. If the plan splits the work into
  several PRs, name their branches `<ticket's Linear branch
  name>-<n>-<short slug>`, stacked in merge order with `gh stack`, and put
  the ticket ID in each PR body so the integration links them. Still have
  `admin` draft the sub-issues; the drafts go in the morning report.
- **Step 6:** for design options, build only the recommended option, no
  prototypes, and record why it was picked. A material deviation doesn't
  stop the run: revise the plan, take it back through step 4, carry on,
  and put the deviation at the top of the report.
- **Step 9:** see *Morning report*.

## Stuck runs

A run is stuck when a review loop aborts (*Review loops* in `SKILL.md`),
CI stays red after three fix attempts, or a denied action blocks the work.

- In step 4 (the plan never validates): write no code. Go to the morning
  report.
- Later: push the branch and open the draft PR anyway, as step 8 does.
  Its description opens with an **Unresolved** section: each open
  blocker, failing check or blocked action, and what deciding it would
  take. Then go to the morning report.

## Morning report

Step 9 runs as written, except that nothing is asked: present it as the
session's final message, with no question to answer, so a supervisor
doesn't take it for one. Order it as:

1. one line: ready to review, or stuck and why
2. the *unattended* Decisions taken and deviations, each as an item to
   review ("Took X over Y because Z"), not a question
3. the rest of step 9's list: PR URLs and CI status, what wasn't
   verified, unapplied suggestions, the `admin` drafts in full (not
   posted), and the `explain` output

Also record it in the ticket's notes task in `~/notes/tasks` (read
`~/notes/AGENTS.md` first; create the task if there is none): the
status, the PR URLs, and under `## Next` what Daniel needs to review or
decide.

Finally, if the run is stuck or anything wasn't verified, rename the
window so it stands out:
`tmux rename-window -t "$TMUX_PANE" "⚑ <current name>"`. Leave the
window open either way: Daniel continues in this session.
