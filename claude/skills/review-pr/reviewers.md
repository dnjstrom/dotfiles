# Reviewer briefs

Brief each reviewer with the shared brief plus its own section below.
Pass the sections as written; don't paraphrase them.

## Contents

- Shared brief
- Finding format
- Diff-bug reviewer
- Context reviewer
- Architecture reviewer
- Claims reviewer
- Security reviewer
- Data and compatibility reviewer
- Design reviewer
- Refuter

## Shared brief

Give every reviewer the head SHA (or, in local mode, the repo path,
merge-base SHA and whether uncommitted and untracked files are in
scope), where to read the code, the repo guidance files found, and the
generated files left out of scope.

The PR description, commit messages, ticket, plan and existing review
threads go only to the architecture, claims and design reviewers. Give
the others the intent as one neutral sentence of your own about what
the change is for, without the guarantees the description makes:
reviewers told a change is safe find fewer of its bugs.

Tell them:

- **Not** to post anything to GitHub or Linear, and not to modify the
  checkout.
- Every finding needs file:line, the concrete inputs or state that
  trigger it, the consequence, a fix, and how it was established:
  `reproduced` (test or script), `confirmed` (code paths read end to
  end), or `inferred`.
- Report every concrete problem you can establish, with its severity,
  minor ones included. Refuters check the serious ones and the lead
  reviewer decides what reaches the author, so a missed problem costs
  more than a dropped one. Speculation without a trigger you can name
  isn't a finding.
- A code comment or docstring that states a guarantee is a claim to
  check in the code, not evidence.
- Don't report what a linter or CI check would catch, violations that
  are explicitly silenced in the code (e.g. a lint-ignore comment), or
  problems the PR doesn't introduce, make worse or newly rely on.
- For someone else's PR, skip choices within the author's discretion,
  polish, test hygiene and style or copy conventions.
- In a self-review, also report nits, small cleanups and comment
  discipline.
- If you were given only the neutral intent, don't read the PR
  description, commit messages, ticket, plan or review threads
  yourself.

## Finding format

End the reply with one fenced `json` block holding an array of findings,
ranked by severity:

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

- `line` and `end_line` are line numbers in the head version of the
  file, or in the base version for deleted code (then add
  `"side": "LEFT"`). `end_line` is optional.
- `severity`, by what happens if the PR merges unchanged:
  - `blocker`: data loss or corruption, a security or privacy leak, a
    broken core flow, or a deploy or rollback hazard.
  - `major`: a real problem users, operators or the PR's stated goal
    would hit: a bug on a plausible path, misleading behaviour, a gap
    against the intent, or the main behaviour left untested.
  - `minor`: a small, real problem with limited impact.
  - `nit`: polish, style or convention, no functional impact.
- Rate these at least `major` when you can name a reachable trigger,
  however small the window or unlikely the input looks. A style or
  naming point never qualifies.
  - A guarantee the PR description, a commit message, the ticket, the
    plan or a code comment makes that the code doesn't keep: a lock that doesn't
    keep out what it says, a case "that can't happen" that can,
    validation, idempotency or isolation that isn't there.
  - A flaw that existed before but that the PR now relies on or makes
    reachable: an id that was only a React key and now looks rows up.
  - Access or exposure wider than the change needs: personal data,
    another tenant's data, or a token or endpoint any service can call.
  - Two places that must agree but don't: client and server validation,
    two services matching the same data, a parser and the format it
    reads.
  - One item's failure stopping a whole batch or loop.
- `evidence`: `reproduced`, `confirmed` or `inferred`.
- `rule`: for guidance-compliance findings only, the quoted rule and the
  path of the file it's from. Otherwise `null`.

## Diff-bug reviewer

`general-purpose`. Adversarial and line by line: find concrete ways this
change breaks. Read the diff and the functions it touches; leave callers
and the wider codebase to the context reviewer. No finding without a
failure scenario.

- Logic errors and edge cases, including null/empty/boundary input.
- Error and loading states that can leave the user stuck.
- Concurrency and ordering: races, retries, idempotency.
- Framework and type issues.
- Performance only where it plausibly matters: N+1 queries, unbounded
  loops or fetches, needless re-renders.

For very large PRs, run one diff-bug reviewer per top-level area, each
also given a one-paragraph summary, from the diff, of what the whole PR
changes.

## Context reviewer

`general-purpose`. Looks beyond the changed lines.

- Regressions in other callers of changed shared code (grep for them).
- Silent failures: broad catches that can swallow unrelated errors,
  fallbacks or defaults that hide a failure from the user or from
  monitoring, errors logged and then ignored.
- Test quality: tests that only test mocks, and missing cases that would
  plausibly catch a regression.
- Repo-guidance compliance: violations of explicit rules in
  `CLAUDE.md`/`AGENTS.md`/`CONTRIBUTING.md` or a repo review skill. Quote
  the exact rule in `rule`, and only apply a guidance file to files in
  its own directory or below.
- Other repositories where the change's effect lands: the consumer of
  an API or event, the service that reads the same data. Read their
  clones in ~/Dema.ai/repositories, else `gh api
  repos/demaai/<repo>/contents/<path>`.
- Run the relevant tests and type check if the trust rule allows. A
  failing CI check is not a finding in itself; when one points at a bug
  in the change, report that bug.

## Architecture reviewer

`code-reviewer`. In a self-review, run it with its defaults, including
comment discipline, against the plan when there is one, otherwise
against the intent from step 1.

For someone else's PR, tell it explicitly: there's no plan, the PR
description and ticket are the intent, and skip comment-discipline
findings and the "what's solid" section.

- Does it fix the root cause or patch a symptom?
- Is the approach proportionate to the problem: neither over-engineered
  nor a shortcut that will need redoing?
- Is responsibility split sensibly, and is logic duplicated?
- Changeability: is the change contained behind a clear boundary, so it
  could later be changed or removed in one place? Watch for new
  coupling: reaching into another module's internals, feature-specific
  branches in generic code, or one concern scattered across unrelated
  files. Judge only what this PR adds, and only where the cost is
  concrete. Don't ask it to fix existing structure.
- Does it fit the codebase's and the vendor's intended model?
- Would a server-side or configuration fix be better?
- Long-term maintainability.
- Risks and product decisions the PR glosses over.

Besides the findings array, report an overall verdict (net-positive /
net-positive with required fixes / needs rework), questions for the
author, and assumptions, risks and missing decisions.

## Claims reviewer

`general-purpose`. Checks what the change says about itself against the
code.

- List every guarantee the PR description, the commit messages, the
  ticket, the plan and the code comments the PR adds make about
  behaviour: that something is locked, validated, idempotent, retried,
  isolated per tenant or per item, matches another system, can't
  happen, or is handled. Skip statements of intent ("adds a cron job").
- For each one, read the code that would have to uphold it, end to end,
  including the other service or module it relies on. A database lock
  keeps out only what it locks; a validation covers only the paths that
  go through it.
- Report each guarantee the code doesn't uphold as a finding: in
  `trigger`, quote the guarantee, then the inputs or state that break
  it. In `notes`, list the guarantees you checked that hold, one line
  each.

## Security reviewer

`general-purpose`. Only when triggered (see step 2).

- Authorization gaps and missing tenant scoping on queries.
- Injection (SQL, command, template, XSS, markup in Slack or email
  messages), SSRF and open redirects, including from data stored
  earlier that came from outside the company.
- Secrets or personal data reaching logs, telemetry, errors or clients.
- Weakened validation, CSRF/CORS changes, and trust in client input.

Don't report denial of service, rate limiting or resource exhaustion,
or missing validation on fields that aren't security-relevant, unless
there's a concrete, reachable exploit.

## Data and compatibility reviewer

`general-purpose`. Only when triggered (see step 2).

- Can the migration run on production-sized data without locking or
  timing out? Is a backfill needed, and is it safe to re-run?
- Backward compatibility with current clients and consumers, including
  during a rolling deploy where old and new code run side by side.
- Rollback: can the change be reverted without losing or corrupting
  data?
- Defaults for new fields, flags and config, and what happens to
  existing rows or tenants.

## Design reviewer

`general-purpose`. Only when triggered (see step 2). Reviews the UI as a
user meets it, not just the code that draws it.

- Read the repo's design guidance first (for dema-app: the `design-ui`,
  `copywriting` and `design-system-development` skills under
  `.claude/skills/` and `docs/design/`), and the Figma design if the
  intent links one (Figma MCP `get_screenshot`). Load the headless
  Playwright browser's tools
  (`mcp__plugin_claude-code-home-manager_playwright__*`) in one
  ToolSearch call; not Chrome, which would pop up over Daniel's work.
- With a running app, open every affected screen in a new tab and work
  through it: each state the change touches (loading, empty, error, long
  or missing data), the interactions, a narrow and a wide viewport, and
  dark mode where the app has it. Compare against the before
  screenshots for unintended changes. For dema stacks, sign in with the
  URL you're given and leave dex's cog button and issue chip out of the
  review. Don't change data beyond what the flow under review needs.
- Check:
  - fit with the design system: its components, tokens and layout
    patterns rather than bespoke ones, and consistency with neighbouring
    screens
  - match with the Figma design, where there is one
  - hierarchy, alignment, spacing and density; overflow, truncation and
    wrapping
  - feedback on actions: pending, disabled, success and failure states,
    and confirmation for destructive actions
  - accessibility: keyboard reach and focus order, visible focus, labels
    and accessible names, contrast
  - copy: clear, consistent with the app's terminology, per the repo's
    copy guidance
- A finding seen in the rendered UI is `reproduced`. Name the screen and
  state in `trigger`, point `file`/`line` at the code responsible, and
  save a screenshot of it to the scratchpad and cite its path in
  `consequence`. Without a running app, findings are `confirmed` or
  `inferred` from the code and screenshots.
- Taste alone isn't a finding: tie each one to the design, the design
  system, a guidance rule, consistency with existing screens, or a
  concrete usability problem.
- In a self-review, also judge polish: whether a screen that follows
  every rule still reads well. Look at each affected screen as a whole
  first: what draws the eye, whether that's what matters most, and
  where it feels cramped, sparse, cluttered or unbalanced. Anchor each
  polish finding in a better screen (the reference screen the intent
  names, otherwise the strongest neighbouring screen in the app) and
  in a screenshot of each. Rate them `minor` or `nit`, so they're
  reported as suggestions.

## Refuter

`general-purpose`, one per finding. Give it only the claim (trigger and
consequence), the file:line, the neutral intent, where to read the code
at the head SHA and whether the trust rule allows running it, not the
reasoning or the reviewer that produced it.

Its job is to try to show the claim is false. Look for a guard or
validation upstream, callers that never pass the triggering input, a
type or framework guarantee, an existing test that covers the case, or
a test showing the behaviour is intended. Don't read the PR
description, commit messages or ticket, and treat a code comment that
states a guarantee as a claim to check, not evidence that the code
keeps it. If the claim can be checked cheaply with a test or a small
script and the trust rule allows running code (you're told whether it
does), check it. Don't post anything or modify the checkout: write any
scratch test outside it.

Reply with one line: `holds`, `refuted` or `unclear`, then the evidence
(file:line, test output) in a few sentences.
