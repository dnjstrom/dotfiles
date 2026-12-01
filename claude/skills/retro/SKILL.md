---
name: retro
description: Look back over Daniel's recent Claude Code sessions for recurring friction — corrections, redirections, interrupts, rejected tool calls, repeated tool errors, steps done by hand — and turn each recurring pattern into a fix in the right place (permission or hook, script, skill, global instructions, a repo's AGENTS.md, auto-memory, or a kb note), and audit the kb notes for stale claims. Proposes; applies only what Daniel approves.
argument-hint: [since: ISO date or "<n>d"] [--projects DIR] (default: since the last run, or 30 days)
disable-model-invocation: true
---

Retro: $ARGUMENTS

Every mistake Claude repeats is a fix not yet made. This skill finds the
repeats in the session transcripts, and routes each to where a fix stops
it happening again. Run it now and then, e.g. monthly; not right after a
big edit to the instructions, whose fallout would dominate.

State lives in `~/.local/state/claude-retro/` (`$STATE` below).

## 1. Extract

- **Window:** the argument if given (an ISO date, or `<n>d` for the last
  n days); otherwise the date in `$STATE/last-run`; otherwise 30 days
  ago.
- Run the extractor into a fresh folder in the scratchpad (`$OUT`):

  ```sh
  python3 -I <this skill's base directory>/scripts/extract.py $OUT --since <date>
  ```

  It prints the sessions scanned and digested and the number of
  batches. `--projects <dir>` among the arguments (used by the evals)
  reads transcripts from that folder instead: pass it on to the
  extractor, leave `kbNotes` empty in step 2, and skip step 5. Each digest in `$OUT/sessions/` holds a session's task and
  its signals; `$OUT/usage.json` counts skill invocations.
- No digests: say so, record the run (step 5) and stop.

## 2. Mine and route

Read the [workflow](workflow.js) (the Workflow tool only loads a
`scriptPath` this session has read), then run it with the Workflow tool,
`scriptPath` `<this skill's base directory>/workflow.js`, and `args`:

```json
{"dir": "<$OUT>", "batches": <batch count>, "kbNotes": ["<absolute path of each ~/notes/kb/*.md>"]}
```

It mines each batch of digests for behaviour patterns, merges them,
keeps the ones that recur (or cost a lot once, or record an approach
Daniel confirmed), and for each one checks whether it's already fixed
and proposes the narrowest fix and where it belongs. Alongside, it
audits each kb note. Wait for its notification; don't do the work
yourself meanwhile.

## 3. Check the proposals

Treat them as claims. For each `proposal`:

- Read its target file and the evidence digests. Drop it if the change
  is already there, the evidence doesn't show the pattern, or the fix
  wouldn't reach the cause.
- Check it against the rest of the setup: no rule contradicting an
  existing one, no near-duplicate of text elsewhere, and the narrowest
  place (a skill's step over a global rule when only that skill is
  involved; a permission rule or script over prose when the rule must
  never be broken).
- Group proposals that edit the same file.

Also, from `usage.json`: Daniel's own skills (`~/dotfiles/claude/skills`)
not invoked once in the window are candidates to retire or merge; list
them, don't propose deleting them outright.

## 4. Present, then apply what's approved

Show, in this order:

1. **Proposals,** numbered: the pattern, how many sessions and the cost,
   the target file, and the change in a sentence (the full text on
   request).
2. **kb audit:** notes that aren't `ok`, each with its issues and fix.
3. **Already addressed** and **one-offs,** one line each.
4. **Unused skills,** dropped and unrouted patterns, one line each.

Ask which to apply ("all", numbers, or none). Then apply each approved
item where it lives:

- `~/dotfiles`: edit, then `nix fmt <changed .nix files>` and
  `nix flake check`; commit straight to main with a short imperative
  message, as `git log` does.
- `~/notes`: follow `~/notes/AGENTS.md`, including its commit rule.
- Auto-memory: write or update the memory file and its `MEMORY.md`
  line, as the memory instructions describe.
- A repo's `AGENTS.md`/`CLAUDE.md`: a branch from the default branch and
  a draft PR, its description written with `write-pr-description`.

## 5. Record the run

```sh
mkdir -p ~/.local/state/claude-retro && date +%F >~/.local/state/claude-retro/last-run
```

End with what was applied (commits, PRs), what was declined, and the
numbers: sessions scanned, patterns found, proposals made and applied.
