---
name: overnight
description: Start unattended `/ship` runs for one or more Linear tickets, to be reviewed in the morning as draft PRs. Pre-flights each ticket and asks Daniel the questions an unattended run couldn't settle, while he's still there, then opens one tmux window per ticket running `/ship <ticket> --unattended`.
argument-hint: <ticket ID…>
disable-model-invocation: true
---

Overnight runs for: $ARGUMENTS

Daniel is about to leave. Each ticket gets its own unattended `/ship`
run (see `~/.claude/skills/ship/unattended.md`), all in parallel, each
ending with draft PRs and a morning report. This skill's job is to make
those runs need nothing from Daniel: catch what they can't settle alone
now, in one batch of questions, and launch them. Keep it quick; the
runs do the research.

1. **Preconditions.** Check `$TMUX` is set; without it, stop: the runs
   need tmux windows. Check `pmset -g batt` says `AC Power`:
   `caffeinate -s` only keeps the Mac awake on AC, so warn if not.
2. **Tickets.** For each ticket ID, read it with `get_issue` and
   `list_comments`, plus its parent if it's a sub-issue. Then:
   - Drop tickets that are done or cancelled, saying so.
   - Note existing work: a dex stack named after it
     (`direnv exec ~/Dema.ai ~/.local/bin/dex ls`, from a cwd under
     `~/Dema.ai`), an open PR, and its notes task in `~/notes/tasks`.
     The run resumes from these.
   - Judge whether the ticket can be built unattended: a clear outcome,
     enough to pick an approach, and no product or design call the
     ticket leaves open. A gap the run would settle by assumption is
     fine (it records the assumption for the morning); a gap whose wrong
     guess would waste the night is a question for Daniel.
3. **Questions.** Ask every blocking question in one go with
   `AskUserQuestion` (more calls only when there are more than four),
   each naming its ticket, written for someone who hasn't read it, with
   a recommended option first and a "Skip this ticket" option when the
   answer could be that it isn't ready. Ask nothing when nothing blocks.
4. **Briefs.** For each ticket to run, write
   `~/.local/state/claude-overnight/<ticket ID>.md`: Daniel's answers,
   anything he said about the ticket in this session, and the existing
   work found in step 2. Overwrite an old brief.
5. **Launch.** Per ticket, pick a 1–2 word window name from its title
   (e.g. "Notice deadlines"), then run
   `bash ~/.claude/skills/overnight/scripts/ship-window.sh <ticket ID>
   '<window name>' <brief path>`. It prints `launched` or `skip
   <ticket>: <reason>`.
6. **Report.** One line per ticket: launched (window name), skipped and
   why, or dropped. Then: keep the Mac on AC with the lid open. In the
   morning each window ends with its report, whose first line says
   whether it's ready to review or needs Daniel. The supervisor's first
   tick lists the finished runs.
