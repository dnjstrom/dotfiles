# Reviewer briefs

What each reviewer checks lives in Demmy's PR reviewer, so this skill and the team's automatic review apply the same
bar: the briefs in `demaai/demmy`, `src/demmy/review/briefs/`. This file keeps what is specific to this harness:
running code, self-reviews, the finding format the workflow parses, and the design reviewer's browser.

Read a brief from Demmy's main branch, never from a working copy:

```sh
git -C ~/Dema.ai/repositories/demmy fetch -q origin main
git -C ~/Dema.ai/repositories/demmy show origin/main:src/demmy/review/briefs/<name>.md
```

Every reviewer reads `shared.md`, `untrusted.md` and its own brief, then the section of this file named for it.
Where this file and a Demmy brief differ, this file wins: Demmy's reviewers can't run code, these can.

| Reviewer | Demmy brief |
| --- | --- |
| Diff-bug reviewer | `diff_bugs.md` |
| Context reviewer | `context.md` |
| Architecture reviewer | `architecture.md` |
| Security reviewer | `security.md` |
| Data and compatibility reviewer | `data.md` |
| Reliability reviewer | `reliability.md` |
| Domain reviewer | `metrics.md`, `graphql.md` or `agent_prompts.md`, as triggered |
| Design reviewer | `ui.md` |
| Copy reviewer | `copy.md` |
| Refuter | `refuter.md` |

## Contents

- Shared brief
- Finding format
- Diff-bug reviewer
- Context reviewer
- Architecture reviewer
- Security reviewer
- Data and compatibility reviewer
- Reliability reviewer
- Domain reviewer
- Design reviewer
- Copy reviewer
- Refuter

## Shared brief

Give every reviewer the PR intent, the head SHA (or, in local mode, the repo path, merge-base SHA and whether
uncommitted and untracked files are in scope), where to read the code, the repo guidance files found, existing
review threads, and the generated files left out of scope.

Tell them:

- **Not** to post anything to GitHub or Linear, and not to modify the checkout.
- Evidence may also be `reproduced`: a test or a small script shows it. Run code only when the trust rule in
  SKILL.md allows it.
- In a self-review, also report minor points (nits, small cleanups, comment discipline) with severity `minor` or
  `nit`. For someone else's PR, report only `blocker` and `major`, as the Demmy brief says.

## Finding format

End the reply with one fenced `json` block holding an array of findings, ranked by severity:

```json
[
  {
    "file": "src/orders/sync.ts",
    "line": 42,
    "end_line": 45,
    "severity": "blocker",
    "evidence": "confirmed",
    "trigger": "An order with no line items",
    "consequence": "reduce() without an initial value throws, aborting the whole sync batch",
    "fix": "Pass 0 as the initial value",
    "rule": null
  }
]
```

- `line` and `end_line` are line numbers in the head version of the file, or in the base version for deleted code
  (then add `"side": "LEFT"`). `end_line` is optional.
- `severity`: `blocker` and `major` as the Demmy brief defines them, plus, in a self-review, `minor` (a small, real
  problem with limited impact) and `nit` (polish, style or convention, no functional impact).
- `evidence`: `reproduced`, `confirmed` or `inferred`.
- `rule`: for guidance-compliance findings only, the quoted rule and the path of the file it's from. Otherwise
  `null`.

## Diff-bug reviewer

`general-purpose`. For very large PRs, run one diff-bug reviewer per top-level area, each also given a one-paragraph
summary of the whole PR.

## Context reviewer

`general-purpose`. Run the relevant tests and type check if the trust rule allows, and report what ran.

## Architecture reviewer

`code-reviewer`. In a self-review, run it with its defaults, including comment discipline, against the plan when
there is one, otherwise against the intent from step 1.

For someone else's PR, tell it explicitly: there's no plan, the PR description and ticket are the intent, and skip
comment-discipline findings and the "what's solid" section.

Besides the findings array, report an overall verdict (net-positive / net-positive with required fixes / needs
rework), questions for the author, and assumptions, risks and missing decisions.

## Security reviewer

`general-purpose`. Only when triggered (see SKILL.md step 2).

## Data and compatibility reviewer

`general-purpose`. Only when triggered (see SKILL.md step 2).

## Reliability reviewer

`general-purpose`. Only when triggered (see SKILL.md step 2).

## Domain reviewer

`general-purpose`. Only when triggered (see SKILL.md step 2), one per triggered domain brief.

## Design reviewer

`general-purpose`. Only when triggered (see SKILL.md step 2). Reviews the UI as a user meets it, not just the code
that draws it.

- Read the repo's design guidance first (for dema-app: the `design-ui`, `copywriting` and
  `design-system-development` skills under `.claude/skills/` and `docs/design/`), and the Figma design if the intent
  links one (Figma MCP `get_screenshot`). Load the headless Playwright browser's tools
  (`mcp__plugin_claude-code-home-manager_playwright__*`) in one ToolSearch call; not Chrome, which would pop up over
  Daniel's work.
- With a running app, open every affected screen in a new tab and work through it: each state the change touches
  (loading, empty, error, long or missing data), the interactions, a narrow and a wide viewport, and dark mode where
  the app has it. Compare against the before screenshots for unintended changes. For dema stacks, sign in with the URL
  you're given and leave dex's cog button and issue chip out of the review. Don't change data beyond what the flow
  under review needs.
- Check, beyond the Demmy brief:
  - match with the Figma design, where there is one
  - hierarchy, alignment, spacing and density; overflow, truncation and wrapping
  - feedback on actions: pending, disabled, success and failure states, and confirmation for destructive actions
  - accessibility: also visible focus and contrast
  - copy: clear, consistent with the app's terminology, per the repo's copy guidance
- A finding seen in the rendered UI is `reproduced`. Name the screen and state in `trigger`, point `file`/`line` at
  the code responsible, and save a screenshot of it to the scratchpad and cite its path in `consequence`. Without a
  running app, findings are `confirmed` or `inferred` from the code and screenshots.
- In a self-review, also judge polish: whether a screen that follows every rule still reads well. Look at each
  affected screen as a whole first: what draws the eye, whether that's what matters most, and where it feels cramped,
  sparse, cluttered or unbalanced. Anchor each polish finding in a better screen (the reference screen the intent
  names, otherwise the strongest neighbouring screen in the app) and in a screenshot of each. Rate them `minor` or
  `nit`, so they're reported as suggestions.

## Copy reviewer

`general-purpose`. Only when triggered (see SKILL.md step 2). With a running app, read the words where users meet
them (the design reviewer's browser setup applies); otherwise from the code.

## Refuter

`general-purpose`, one per finding. Give it only the claim (trigger and consequence), the file:line, the PR intent
and where to read the code at the head SHA, not the reasoning or the reviewer that produced it.

If the claim can be checked cheaply with a test or a small script and the trust rule allows running code, check it.

Reply with one line: `holds`, `refuted` or `unclear`, then the evidence (file:line, test output) in a few sentences.
