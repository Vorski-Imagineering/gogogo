# /gogogo:human-help: the rule for each stop reason

Part of `/gogogo:human-help`. Read it in full before a card's reason decides
anything. Section names here are `SKILL.md`'s.

## Contents

- Before any reason's rule
- `review`
- `ci`
- `gate`
- `verify`
- `mutation`
- `tests`
- `decision`
- `spec`
- `hard-stop`
- `skip`
- `none`
- `merge`
- `reverted`

Every reason in `tracker.py`'s `STOP_REASONS`, plus `skip` (an auto-dev triage
skip) and `none` (no marker at all), has a rule below. A new stop reason with no
rule here is a failing test, not a silent gap.

## Before any reason's rule

- A card with an answer already given is settled by that answer (*Work the
  cards*, step 1). The rules below apply only to a card without one.
- A card whose `requeued` count is at least 1 for its same reason is asked,
  whatever the rule below says.

## `review`

The review ended for a person: the Needs-you names a commit that has had no
review round after it, or a defect the review could not fix.

0. **The review already ended on an open defect:** the list's `end` is
   `third-attempt` or `unfixable`. Run no round; go to step 3. The question
   says no round was run because the review ended `<end>`, and the Needs-you
   names the findings still open.
1. Run one review round on the commit the Needs-you names, by `/gogogo:dev`
   §5's rules (`plugins/gogogo/skills/dev/references/review.md`), in a worktree
   of the branch.
2. **No defect:** requeue. The requeue comment names the round's result.
3. **A defect:** a question. Offer to fix it on the next run, or to leave the
   card.

## `ci`

The pull request's checks failed and the Needs-you says so.

1. Re-run the failed jobs once: `gh run rerun <run> --failed`, for the PR's
   failed run.
2. Wait for the run. **Green:** requeue. **Still red, or unreadable:** a
   question.

## `gate`

A gate gave up. Requeue once. The requeue comment says the card was requeued
for a second attempt. A second stop for the same reason is a question (*Before
any reason's rule*).

## `verify`

Verification gave up. Requeue once, with the same comment and the same rule for
a second stop as `gate`.

## `mutation`

An engineering decision: decline or keep a mutation survivor. Decided as `tests`
below is.

## `tests`

An engineering decision: accept or refuse a weakened test.

- When `independence` lets the skill decide engineering (`tech-lead` or
  `product-owner`), decide it, and record it under *Decided without asking* in
  the issue body with its reason.
- Otherwise, a question.

## `decision`

A product or engineering decision the body did not settle. Decide it or ask,
by the kind named in the Needs-you text and the profile's `independence`. A kind
the skill cannot tell apart is asked.

## `spec`

The spec check stopped: the spec and the change disagree, or items were left
after the third reading. A question offering a re-spec with `/gogogo:spec <n>`
in this session, then a requeue.

## `hard-stop`

A Hard Stop approval is needed. **Always a question**, at every `independence`
level. The question names the approval and recommends an answer.

Under the recommendation, the question lists the change's edge cases, headed
`Edge cases:`, one line each: what happens, how the change handles it, and
what stays unfixed (or "nothing"). At most four lines, the ones most able to
surprise a person who approves only the change as described. With no real edge
case, one line: `Edge cases: none found (<what was checked>)`. In plain words,
like the rest of the question: no file names, flags or exit codes.

## `skip`

An auto-dev triage skip: the issue was not workable at triage (a missing
decision, a lint failure, or a Hard Stop with no approval row). Always a
question. For a Hard Stop, it lists the change's edge cases as `hard-stop` says.

A `blocked` skip (auto-dev's `references/blocked.md` rule 8, before it parked such cards): read each blocker its Needs-you names with `<tracker.tool> show <n>`. Requeue only when every one is merged or open in `tracker.queue`, or for an `until shipped` blocker, in production. Otherwise ask nothing: when the body's lint ends `label: apply`, add the ready label back, move the card with `tracker.py move <n> --from needs_human --to "<column>"` to the board's single column whose name contains `backlog`, and comment naming each open blocker and its place, that the card needs no person, and to run `/gogogo:spec <n>` once each is queued or merged, ending with `<!-- gogogo:human-help v=1 outcome=backlog -->`. A lint that withholds, or no such column or several: a question, its first choice to leave the card.

## `none`

The card has no stop marker, so nothing says why it stopped. Always a question,
naming the card.

## `merge`

A merge was refused, conflicted, or did not land, and the Needs-you says so.
Always a question: the skill does not retry a merge on its own.

## `reverted`

A fix that had shipped was reverted, and the card was handed back for it.
Always a question, naming the reverting commit.
