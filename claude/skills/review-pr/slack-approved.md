# Marking a review request approved in Slack

Read from `SKILL.md` step 5, and by `supervisor` when one of Daniel's
own PRs is approved or merged. The team reacts `approved` on a review
request once its PRs are approved, so nobody else picks it up. Daniel
has authorised these reactions; don't ask.

1. Read #mission-experience-internal (`C0BSM9QAUUF`) and
   #mission-experience (`C0BSTDWDGUS`) with `slack_read_channel`,
   `oldest` set a day before the PR's `createdAt`.
2. The request messages are those linking the PR
   (`github.com/<owner>/<repo>/pull/<n>`, not followed by another
   digit). Skip bot posts and digests, such as Linear's "PR
   follow-ups".
3. React with `slack_add_reaction`, emoji `approved`, on each request
   message whose linked PRs are all approved or merged:
   `gh pr view <url> --json state,latestReviews --jq '.state == "MERGED"
   or any(.latestReviews[]; .state == "APPROVED")'`. A message asking
   for several PRs waits for the last of them. Reacting again on a
   message that already has it is harmless.

No request message is fine: the review was asked for elsewhere. If
Slack fails, report it, but don't escalate over it.
