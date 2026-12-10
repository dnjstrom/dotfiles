# Drafting and posting a review on someone else's PR

Read from `SKILL.md` step 4. Never used for a self-review.

## Inline comments

All feedback goes in inline comments. The review body stays empty.

- **Voice:** per the `communication` skill — professional, concise and
  neutral. Don't write as if you are Daniel: no "I think" and no
  personal opinions, and no @-mentions.
- **Content:** lead with the problem and its concrete consequence. When
  appropriate, finish with a short `Suggestion:`.
- **Length follows the ask:** a contained fix gets a sentence or two plus
  the suggestion. A problem that needs a design decision may need an
  example and the reasoning behind it. Leave out anything the author
  can see in the code themselves.
- **Suggestion blocks:** when the fix is self-contained, under about 6
  lines, and committing it fully resolves the issue, give it as a GitHub
  ```` ```suggestion ```` block replacing exactly the commented lines.
  Otherwise describe the fix in prose, with a small code snippet only
  where it's clearer than prose.
- **Questions:** phrase unverified concerns as questions ("Has this been
  checked with …?"). If an issue is real but reasonably out of scope,
  say a follow-up ticket is acceptable.
- **Anchoring:** comment only on lines that appear in the PR diff:
  changed lines plus the unchanged context lines GitHub shows in each
  hunk. Use `side: "RIGHT"` for added or context lines (new line
  numbers) and `side: "LEFT"` for deleted lines (old line numbers).
  Multi-line comments must stay within one hunk. `check_anchors.py`
  enforces this.
- **Issues outside the diff:** anchor the comment to the nearest related
  line in the diff, start with "Not changed here, but related:", and
  name the file that needs the change.
- **Nits:** only if Daniel asked for them, prefixed with "Nit:".

## Draft file

Write the draft to the scratchpad as `review-<n>.json`:

```json
{
  "commit_id": "<head SHA reviewed>",
  "comments": [
    {"path": "src/a.ts", "line": 12, "side": "RIGHT", "body": "..."},
    {"path": "src/b.ts", "start_line": 3, "start_side": "RIGHT",
     "line": 8, "side": "RIGHT", "body": "..."}
  ]
}
```

Then check every anchor before posting:

```sh
python3 ~/.claude/skills/review-pr/scripts/check_anchors.py <owner/repo> <n> <draft.json>
```

It prints `OK`, or each invalid comment with the nearest valid lines.
Move invalid comments to a valid line (adding "Not changed here, but
related:" if needed) and run it again until it passes.

## Post

Comments are posted without asking. An approval is posted only after
Daniel confirms it, or unattended when `SKILL.md` step 4's rule allows it
(`SKILL.md` step 5).

```sh
python3 ~/.claude/skills/review-pr/scripts/post_review.py <owner/repo> <n> <draft.json> [--event COMMENT]
```

The script aborts without posting if the head SHA no longer matches
`commit_id`, if Daniel already has a pending review on the PR (GitHub
allows only one), or if any anchor is invalid. Otherwise it posts one
review with no body and prints its URL. Use `--dry-run` to print the
payload without posting.

- `--event`: `COMMENT` (default) or `APPROVE` (with an empty
  `comments` list), the latter only if Daniel said yes to "Approve the
  PR?" (steps 4–5), asked for it in this conversation, or the review is
  unattended and step 4's rule says to approve. Never post
  `REQUEST_CHANGES`; the script doesn't accept it.
- **Head moved:** re-check that each comment still applies at the new
  head, update `commit_id` and the anchors, and run it again.
- **Pending review exists:** ask the user how to proceed. Unattended,
  escalate instead (`SKILL.md` step 6).
- **Rejected anchors** (422): fix them and retry. Don't drop comments
  silently.

Report the review URL, and note any comment that had to be anchored
somewhere other than the line in the draft.
