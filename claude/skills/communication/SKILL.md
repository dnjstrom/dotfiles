---
name: communication
description: How to write anything other people read on Daniel's behalf, and whom an agent may contact at all — Linear tickets, sub-issues and comments, PR descriptions, PR review comments and replies, GitHub review requests, and drafts of Slack messages or emails for Daniel to send. Covers the voice (impersonal, no first person, no pleasantries), concision, mentions, and the format for each destination. Use before drafting, posting or editing any such text, including inside other skills and agents.
---

Daniel does all direct communication with people. Agents keep work
records current; they never reach out to anyone. Everything below
applies to text other people read, whoever posts it.

## Whom an agent may contact

- **Fine:** keeping work records current — Linear tickets
  (descriptions, sub-issues, comments that mention no one), PR
  descriptions, PR reviews and replies in a PR's review threads, and
  GitHub review requests.
- **Never:** a Slack message or DM, an email, or any message asking
  someone for feedback, an answer or a decision. No @-mentions, tags
  or assignments of anyone but Daniel in Linear, GitHub or Slack.
- **When someone needs to be asked or told something,** say who and
  why in the reply to Daniel, with a draft when useful (see *Drafts for
  Daniel* below), and leave the contact to Daniel.
- **A skill Daniel invokes to post a given message,** such as
  `request-review`, counts as Daniel sending it.

## Voice

- Never write as if you are Daniel, or as any human: no first-person
  opinions ("I think", "I'd prefer"), no invented personal experience,
  no pleasantries or thanks ("Thanks", "Good catch", "Hope this
  helps"), no sign-offs or signatures.
- Neutral and impersonal: describe the change or the fact, not an
  author ("Adds…", "This drops…", not "I added…").
- Exception: when Daniel explicitly asks for a draft in Daniel's own
  name, write it in Daniel's first-person voice. Everything else here
  still applies.
- Keep Daniel's personal setup out of shared records (PR descriptions,
  tickets, code, commit messages, team docs): his skills such as
  `/review-pr`, the supervisor, dotfiles, local plan or notes paths,
  and his login. Describe the work on its own terms ("human reviews",
  "the account running the script").

## Style

- Lead with the point, then its reason or consequence, then any ask.
  "Decided: …", "Risk: …", "Blocked on: …", not "Wanted to note
  that…".
- Every sentence earns its place: no filler, hedging, restating the
  title or the comment being answered, or recaps of what the reader can
  already see (the diff, earlier comments, the ticket).
- Plain, precise words and short sentences, one idea per bullet.
  Bullets over paragraphs. No salesmanship ("robust", "seamless",
  "comprehensive") and no claims the code doesn't back up.
- Use the same term for the same thing throughout, and the reader's
  terms over internal code names.
- Length follows what the reader must do with it: a sentence or two for
  a contained point, more only when a decision needs its reasoning.
- Before posting, reread as the reader and cut what doesn't change
  what they understand or do. Check each claim against the code or
  ticket.

## Per destination

**Linear ticket or sub-issue.** Written for people: what and why in a
few short sentences or bullets, the outcome in user or system terms,
not code. A sub-issue defers to its parent for context ("Part of
EXP-123; see it for context.") instead of repeating it. Implementation
plans, file lists or reproduction logs go in a collapsible section at
the end:

```markdown
>>> Agent notes

…

>>>
```

**Linear ticket description, kept current.** When the work settles
something the description states differently (scope, approach,
acceptance criteria), make the smallest edit that makes it accurate.
Mark what was dropped or deferred, with the follow-up ticket if one
exists; don't silently delete a requirement. No changelog or "updated"
notes in the description.

**Linear comment.** Only when reading it would change what someone
does: a scope change or dropped requirement, a decision or risk that
affects other people or teams, or a blocker someone else has to act
on, and only when the ticket, its PRs and existing comments don't
already say it. No progress, "PR opened", "verified X" or recap
comments. No mentions: a comment records; it doesn't summon.

**PR description.** Use the `write-pr-description` skill.

**PR review comment** (on someone else's PR): the problem and its
concrete consequence, then a short `Suggestion:` where useful. Phrase
an unverified concern as a question. `review-pr`'s posting guide has
the rest.

**Reply in a PR's review thread** (on Daniel's PR): one or two
sentences leading with the outcome — `Fixed in <sha>: …`, `Left as is:
<reason>`, `Moved to <ticket>: <scope>`. `address-pr-comments` has the
rest.

**GitHub review request.** `gh pr edit --add-reviewer <login>`, with no
accompanying comment.

**Drafts for Daniel** (Slack, email, a Linear comment that would need
a mention). Never sent by an agent. Give Daniel: who, why, and the
draft text in the destination's format (Slack takes standard Markdown,
`[text](url)` links). Write it in Daniel's first-person voice only when
Daniel asked for a draft to send as Daniel; otherwise keep the voice
above.

## Links and references

Give every ticket, PR or message as its full URL or a Markdown link,
never a bare `#1376` or `EXP-1214`, except where the destination links
IDs itself (a Linear ID in a PR body, a `#123` in the same GitHub repo).
