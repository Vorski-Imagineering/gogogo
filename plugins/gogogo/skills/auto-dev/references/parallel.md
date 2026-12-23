# /gogogo:auto-dev: several builders, landing in batches

Part of `/gogogo:auto-dev`. Read it in full when the profile sets `auto_dev.builders` to 2 or more. Section names and § numbers here are `SKILL.md`'s. `${CLAUDE_PLUGIN_ROOT}` below is not filled in for you: it is the plugin's folder, the one whose `scripts/` `SKILL.md` names in full.

## Contents

- When it applies
- Who does what
- Filling the slots
- The builder's brief
- When a builder comes back
- Landing a batch
- A red batch
- Waiting, and what to write down
- Stops and the close

## When it applies

`auto_dev.builders` is how many issues are built at once. It needs
`integration.workspace` `worktree` and `integration.strategy` `merge-script` or
`pr-squash`. With either missing, stop the run in preflight, before any issue,
and name the setting. Triage-only prints `builders: <n>` and builds nothing.

What is not written here is as `SKILL.md` says for one issue at a time.

## Who does what

- **The run** is this session. It alone selects and triages, moves cards, posts,
  labels, edits issues, sends notifications, tests batches and merges.
- **A builder** is one background subagent with one issue, in that issue's
  worktree. It does §4 and §5 for its issue and nothing else.

## Filling the slots

Whenever fewer builders are working than `auto_dev.builders`, take the next
row: §1, §2 and §3, then start its builder. Read the queue again each time. An
issue sent back to its builder (*Returning an issue*) takes the next free slot
before any new row, and waits for one when all are busy.

Pass over, for now, a row whose spec's `## Files` names a path that an issue
being built or waiting to land also names, leaving out documentation and test
files. It is not a skip: nothing is posted, and it is looked at again when a
slot frees. When every row left is passed over, let the slots stay empty.

## The builder's brief

Write it to `<scratch>/builder-brief.md` once and give each builder its path
with the issue number, worktree, branch and attempts limit. It says:

- Follow `/gogogo:dev` §1 to §6 and this skill's §4 and §5, with the profile
  and the repo's rules. The branch and the card are already done.
- Work only in your worktree. Touch no other checkout, branch or process.
- **Never run a lane's whole `run` command.** Run the lane's `focused` command
  for what you changed; a lane without one runs only in the batch. The whole
  suite runs once, in the batch. In your report the `full-suite` rung is `in the
  batch`.
- **Never use `git stash`.** Every worktree of the repo shares one stash, so
  another builder could take your change. To see a test fail, copy the changed
  files to `<scratch>/b<n>/`, put the old version back, and copy them in again.
- Post nothing, label nothing, move no card, open and merge no pull request,
  send no notification. Write what should be posted, the issue body edits
  included, to files in `<scratch>/b<n>/`.
- Pass these limits on, word for word, to every agent you start.
- Commit and push each round. At the end merge `origin/<base>`, run the focused
  tests again, commit the change's headline last, push, and leave the tree clean.
- Write the issue's report (`/gogogo:dev` §7) to `<scratch>/b<n>/report.md`, then
  the outcome to `<scratch>/b<n>/outcome` as its very last action: `ready <sha>`,
  or `stopped <reason>` with the Needs-you sentence on the next line.

An authorisation for a higher effort or another model (`/gogogo:dev` §1) decides
the builder's agent type and model for that issue.

## When a builder comes back

- `ready <sha>`: check that the branch on `origin` is at that commit and the
  worktree is clean. The issue is now *waiting to land*.
- `stopped`: hand the issue back as `/gogogo:dev` §8 says, with its reason.
- Finished with no `outcome` file, or no new transcript line for 60 minutes:
  send it one message asking it to finish. If that brings nothing in 20 minutes,
  hand the issue back with reason `verify`, saying its builder went silent, its
  branch left as pushed.

## Landing a batch

One batch at a time. As soon as none is being tested and any issue is waiting,
take what is waiting, oldest first, at most six. **Never wait to fill a batch:**
one is enough. An issue that needs a two-licence apply lands in a batch of its
own, after that apply.

1. **Combine:**
   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/landing.py" combine --base <integration.base> --issue <n>=<branch> ...
   ```
   It builds the combined tree in the worktree `<repo>-wt-landing` and prints
   what went in. A branch it leaves out conflicts with the ones before it:
   return it (below) once this batch has landed.
2. **Test, once, on that tree:** every lane's `run` command and
   `gates.always`, started and polled as *Polling background work* says. Only
   exit status 0 of the command itself is a pass. A job that was stopped, or
   whose last line is not `exit=0`, did not pass, whatever its notice says.
3. **Check nothing moved:** `landing.py check`. Exit 1 means the base or a
   branch moved: combine and test again. After the third time, land one issue.
4. **Merge each issue on its own**, in the order they were combined, as
   §6 says, with its own commit, link and report. A base that
   moved only by this batch's own merges has not moved: bring a pull request
   that needs it up to date and wait for its checks, but run no suite again.
   A merge that is refused is a `merge` stop for that issue; the issues after
   it were tested with it, so combine and test those again.
5. **Prove it:** `landing.py verify`. Exit 0 means the base's files are exactly
   the ones tested. Exit 1 means something else landed in between: before the
   next batch, run the lanes on the base itself. Red there is a red base
   (*Stop the whole run*).
6. Report and move each card (§7, §8). Read a builder's prepared posts before
   posting them. Each issue's report names the batch it was tested in.

## A red batch

Find the cause before running any suite again.

1. Take the failing tests' names from the suite's output, at most 50.
2. Run only those with the lane's `focused` command (a lane without one: that
   whole lane and no other): on `origin/<base>`, then
   in each batch issue's own worktree.
   - They fail on the base: the base is red (*Stop the whole run*).
   - They fail in some issues' worktrees: those issues are the cause.
   - They fail in none: `landing.py combine` the issues again one more at a
     time, running only the failing tests after each. The first that turns them
     red is the cause.
   - They pass everywhere, the combined tree included: a flaky test. Run the
     batch's suite once more and name the test in the run report. Red again:
     land these issues one at a time.
3. Return each cause (below), then combine and test the rest as a new batch.

**Returning an issue.** Send its builder the failing tests or the conflicting
files, and which issue it clashed with. It merges `origin/<base>` once that
issue has landed, fixes, reviews the fix and reports `ready` again. Each issue
is returned **once** in a run. The second time, hand it back: reason `verify`
for a failing test, `merge` for a conflict.

## Waiting, and what to write down

Never end a turn to wait (§4). Wait in the foreground, in steps under the shell
tool's limit, for the first of: a new `<scratch>/b*/outcome` file, or the
batch's job finishing. Fill slots and land between steps.

Keep `<scratch>/parallel.md` up to date at every change, one line per issue:
number, worktree, branch, state (*building*, *waiting to land*, *in batch*,
*returned*, *merged*, *handed back*) and times returned, and the batch in hand
with its commit. Read it again after the conversation was compacted, before
doing anything else.

## Stops and the close

- *Stop the whole run*: start no builder and no batch, tell the builders to
  push and stop, and wait for them before asking.
- The rule that the same failure on two issues in a row stops the run counts
  the issues handed back for `verify` in the order they were handed back.
- Close (§9) when no row can be taken, no builder works and nothing waits to
  land. Then `landing.py clean`. The run report lists each batch: its issues,
  how long its suite took, and its result.
