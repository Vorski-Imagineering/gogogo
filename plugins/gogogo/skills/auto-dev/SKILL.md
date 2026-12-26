---
name: auto-dev
description: Use when asked to work the ready queue autonomously — take each issue in the queue column in turn, branch, build, test, review, verify, merge, move the card, and go on to the next without stopping for approval on each step. Also for a triage-only preview of what such a run would take and skip. For one issue at a time, use dev.
---

# auto-dev: the ready queue, end to end

Takes every issue in the profile's queue column and carries each one as far as
the repo's merge path goes, **one at a time**, or several when the profile's `auto_dev.builders` is 2 or more: then read `references/parallel.md` in full before preflight. The per-issue craft (reading the
report, finding the real cause, verifying, the hand-back comment) is in
**`/gogogo:dev`**. Read it; this skill does not repeat it. What is here is the
loop around it, and the places where running unattended changes what you must
do.

The loop is: **select → triage → branch → change → test → review → verify →
gates → merge → verify the merge → report → next.**

## Triage-only mode

When invoked with `--triage-only` (or asked for a preview), do the preflight checks that read (not the
ones that need a browser or bypass mode), run §1 and §2, and stop. Report every issue in the queue with
**take** or **skip** and the reason, citing the Approvals row or the missing decision. A card without the
ready label whose spec passed the lint (§1) is `take (no ready label; spec lint passed; the label would be
added)`; one that failed is `skip` with §1's reason. When preflight 2 would stop the run, report that stop:
the run would take nothing. For each issue taken, also run §3's `issue_work.py` (after `git fetch origin`)
and report the outcome §3 would take: `continue on <branch>` (with its PR, if any), or §3's skip reason.
Per issue, name each comment `/gogogo:dev` §2 would fold in or stop on, with its link;
triage-only folds nothing. Started with `--attempts <n>` (a whole number of 1 or more), each issue's
review uses `n` attempts per finding (`/gogogo:dev` §5 rule 3); any other value stops the run before it
takes anything, naming the argument. Triage-only reports print `attempts: <n> (from run|profile|default)`.
Create no branch, move no card, add no label, post nothing, send no message.

## Before anything: preflight

Read the profile first, as `/gogogo:dev` does:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/profile_check.py" --for auto-dev --show
```

Any `warning:` line the check printed goes, verbatim, at the top of your report to the person; if it printed none, the report says so.

`<tracker.tool>` below means the profile's `tracker.tool`; when that is
`shared`, it is `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/tracker.py"`.

Then confirm all of these before touching an issue: a gap found mid-run leaves finished work unverified while you go and ask. A stop here is a stop of the whole run: *Stop the whole run and ask when* says what is sent before the question.

1. **The tree is clean.** Uncommitted changes are not yours to commit or
   discard. Stop and ask.
2. **Where each issue's work goes is decided.** When the profile has no
   `integration.workspace` and its `## Lane constraints` mention a worktree
   (in any case), stop the whole run before any issue, moving no card: the
   profile mentions a worktree but sets no `integration.workspace`; run
   `/gogogo:setup` to record the choice. Otherwise `worktree` puts each issue
   in a git worktree of its own and `checkout` (or absent) branches here, as
   §3 says.
3. **Say which branch the session was on.** Running this skill **is** the
   authorisation for the branch switching it describes; any `CLAUDE.md` rule
   against switching branches still holds for anything outside this loop.
4. **The base is healthy.** Run the profile's lanes that are cheap enough, or
   read the base branch's CI. A red base makes every verdict in the run
   meaningless. An empty CI result is **not** a pass: it means nothing ran.
5. **What a merge deploys.** Read the profile's `stages`. A merge is a release
   when the stage it reaches has an environment whose roles include
   `production`: the first stage for `pr-squash` and `merge-script`; for
   `run-branch-pr`, the stage `integration.final_target` reaches, so only the
   run's final PR is a release. The run still releases, but only issues that
   §4 and §5 did not stop and, for a merge through a PR, whose PR's checks
   cleared §6. Any other issue stays unmerged, on its branch or open PR, and
   the run report says which gate it failed. Say in the run report which
   merges released.
6. **Unattended mode.** Every run that may merge runs this,
   straight-to-production repos included. If the profile sets
   `integration.mode_check`, run it and stop the whole run on a non-zero exit;
   otherwise run the plugin's check:
   ```bash
   sh "${CLAUDE_PLUGIN_ROOT}/scripts/require_unattended.sh"
   ```
   It fails closed. Do not look for a way around it. On a failure, stop before
   any issue and give the user the check's last lines: switch the mode once with
   Shift+Tab and run again, or restart a background job with `claude --permission-mode bypassPermissions`.
7. **The board has the columns this run moves cards into:**
   `<tracker.tool> fields --check` must exit 0, and every column in the
   profile's `stages` and `tracker.columns` must be in its output. A missing
   column would make every hand-back fail after its merge.
8. **Messages.**
   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/notify.py" status
   ```
   Exit 0 with `notify: off`: say nothing. Exit 0 otherwise: messages will
   send. Any other exit: put its line once at the top of the run report and
   go on. Messages are a convenience, never a reason to stop.
9. **A logged-in browser on the pre-merge environment** (`verify.session_url`,
   or the first `verify.agent` environment's `session_url`). A redirect to a
   login page → stop the whole run and ask. Do not decide that other coverage
   stands in for it; that decision belongs to whoever answers. Note which user
   the session is.
10. **Stranded work, reported, not acted on:**
   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/stranded_work.py" --base <integration.base>
   ```
   List what it prints at the top of the run report. Never delete, merge or
   rebase any of it.
11. **Shipped fixes since reverted**, when the profile has `stages` and
   `tracker.tool` is `shared`:
   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/stage_sync.py" --profile <profile> reverts --apply
   ```
   `<profile>` is the path `profile_check.py` printed at the top of this preflight.
   Each card it names gets a comment with a `reverted` stop marker and goes to
   `tracker.columns.needs_human`. Put its lines at the top of the run report.
   Exit 2: put its last line there and go on; it never stops the run. With
   `--triage-only` run it without `--apply`: it names the cards, moves none.
12. **Finished worktrees, removed:** from the main worktree,
   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/worktree_sweep.py" --apply
   ```
   It removes leftover worktrees whose pull request merged or whose issue is
   closed, and keeps any with uncommitted changes, commits on no remote, or an
   open issue whose work has not merged. Put its lines at the top of the run
   report. Exit 1 means it kept a worktree, which is not a failure: the run
   goes on. Each issue's own worktree is removed after its merge, by
   `/gogogo:dev` §8.
13. **Branch rules, reported, not acted on:**
   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/setup_check.py" --branch-rules
   ```
   Put every FAIL and WARN row it prints at the top of the run report and go
   on. A missing rule never stops the run; `/gogogo:setup` is where it is
   fixed. Triage-only mode runs it too, since it only reads.
14. **The profile's `preflight.extra`**, each as it says. A check that says
   "report only" is reported and never acted on.
15. **The installed plugin is current, reported, not acted on:** `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/plugin_freshness.py"`.
   A line it prints goes at the top of the run report; it never stops the run. Triage-only runs it too.
16. **Run PRs merged after their run** (only when `integration.strategy` is
   `run-branch-pr` and the profile has `tracker.tool`): move the cards a
   late-merged run PR carried, as `references/merge.md` *Cards a late-merged
   run PR carried* says, and no others. Its lines go at the top of the run
   report. It never stops the run. With `--triage-only` it moves nothing and
   reports what it would move.

## The loop never waits on chat

- Inside the loop, never put a question about an issue to the person, with
  `AskUserQuestion` or in chat. A fork this skill's rules settle is settled by
  them; one they do not is a hand-back to `tracker.columns.needs_human`
  (`/gogogo:dev` §8), and the loop goes on. Only *Stop the whole run and ask
  when* waits on a person.
- A message from the person mid-run is answered in a few lines from the run
  log (issues taken, merged, handed back, skipped, the one in hand, what is
  left), and the loop goes on in the same turn. It is not a reason to pause.
- A side request the person makes (another skill) runs as that skill says;
  when it ends, the loop goes on.

## 1. Select the queue

```bash
<tracker.tool> list --status "<tracker.queue>" --issues-only --open-only --json
```

A non-zero exit is a **stop**, never an empty column: the tool refuses to print
a list it could not reconcile. Outside triage-only mode, the first time this
list is read successfully in a run, start the run log (`scripts/run_log.py` and `references/run-log.md` in this plugin) and send the *run started* message (§8),
counting every row, labelled or not. Work only rows that are issues. Their order, and the
rows skipped as blocked by another issue, are in `references/blocked.md` (read it in full).

Each row's `labels` decides its path. A row carrying `tracker.ready_marker`
(compared without regard to case) goes on to §2. A row without it was put in
the column without passing through `/gogogo:spec`'s lint, so lint it now:

```bash
gh issue view <n> --repo <tracker.issues_repo> --json body -q .body > <scratch>/issue-<n>-body.md
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/spec_lint.py" <scratch>/issue-<n>-body.md
```

- Exit 0 and a last line `label: apply`: on to §2, marked *label-less, lint
  passed*.
- Exit 1, or a last line `label: withhold (<reason>)`: **skip**, with the
  reason `no ready label; spec lint: <its first error: line, or the withhold
  reason>`. Outside triage-only mode, hand it back as §2's *Hand back a skip*
  says, with reason `lint`.
- Exit 2: **stop the whole run** with the line it printed. Preflight already
  read the profile, so this is the environment, not the issue.

## 2. Triage each issue before touching it

Per `/gogogo:dev` §2. That includes folding in comments (§2 *Fold in comments
the description does not hold yet*), after `/gogogo:dev` §1's two reads; an
issue whose answer sits in such a comment is taken, not skipped. Here a fold
that stops the issue is a skip: reason `decision`, or `lint` when the folded
body fails the lint. An issue is workable here only if every
decision it depends on of a kind the level asks about is answered **in the
body**, once folded in. Skip and record, never guess, when it has an open decision
of a kind the profile's `independence` asks about (§ *Who decides* in `/gogogo:spec`),
not answered in the body, two spec items that certainly cannot both hold (`/gogogo:dev`
§2), a Hard Stop no Approvals row names, or a two-licence change whose apply row is
missing (that one is buildable: build and test it, then stop that issue before applying).

**Hand back a skip.** Every skip from §1's lint and from this section, outside
triage-only mode, once per issue per run: a later pass that reads the issue
again reports the skip and writes nothing more. Never the *could not add the
ready label* skip below (the tracker failing, not the spec: reported, nothing
written, the card left for the next run), and never a two-licence change whose
apply row is missing, which is built and then stopped (§4), not skipped:

1. Post one comment on the issue:
   `gh issue comment <n> --repo <tracker.issues_repo> --body-file <scratch>/skip-<n>.md`.
   Its first line is `**Needs you:**` and one sentence saying what is missing
   and what the person does next (for example: re-spec with `/gogogo:spec`,
   then put the card back in `<tracker.queue>` with the ready label).
   Directly under it, on its own line:

   `<!-- gogogo:skip v=1 reason=<lint|nospec|decision|hard-stop|blocked> session=<id|unknown> -->`

   | reason | when |
   |---|---|
   | `lint` | no ready label, and `spec_lint.py` failed or withheld it (§1); or a body §2 folded comments into failed it |
   | `nospec` | a feature with no analysis pass (`/gogogo:dev` §2) |
   | `decision` | an open decision of a kind the level asks about, not answered in the body, or two spec items that certainly cannot both hold (a pair whose item is a Hard Stop no row approves stays `hard-stop`) |
   | `hard-stop` | a Hard Stop no Approvals row names |

   No review record and no stop marker on this comment: a skip is not a stop. The comment names no hostname.
2. Then remove `tracker.ready_marker` when the issue has it
   (`gh issue edit <n> --repo <tracker.issues_repo> --remove-label "<tracker.ready_marker>"`).
3. Then `<tracker.tool> move <n> --to needs_human` (the role key, so the card
   moves to `tracker.columns.needs_human`). Moving last means a card is never
   there without the comment that says why.

A non-zero exit from any of the three: say so in the next report to the
person, with the command's line, and go on. Do not retry blind.

Autonomy is over *approved* work, never over the approval. A skipped issue is a
reported outcome, not a failure. Record which row licensed each Hard Stop you
proceed with, so a reader can check the call.

**Label what was taken.** For an issue marked *label-less, lint passed* that
§2 takes, outside triage-only mode, before §3 branches: run
`gh issue edit <n> --repo <tracker.issues_repo> --add-label "<tracker.ready_marker>"`,
then read it back with `gh issue view <n> --repo <tracker.issues_repo> --json labels`.
A non-zero exit, or a read-back without the label: **skip** that issue with
`could not add the ready label: <the message>`. Otherwise record *label added
by the run* for §8 and §9.

## 3. Branch from a fresh base

**REQUIRED REFERENCE:** read `references/branch.md` (in this skill's folder) in full before anything else in this step. It holds the whole of this step.

## 4. Change, test, review, verify

`/gogogo:dev` §3–6, with these differences because nobody is watching:

- **Every rung in `verify.rungs` is mandatory** for every issue.
- **An authorisation** (`/gogogo:dev` §1) is read for every issue and obeyed;
  §8's between-issues report names it.
- The regression test must be seen failing, then the whole suite green once,
  on the final commit (by exit status, `/gogogo:dev` §6). Each correction
  round runs the focused commands `/gogogo:dev` review rule 1 names. Record
  how many new tests went red.
- **The spec check** as `/gogogo:dev` §5 says, before the review. When it
  stops the issue: commit everything the change produced, and nothing else,
  to its branch and push it, leave it unmerged, hand the card back to
  `tracker.columns.needs_human` as `/gogogo:dev` §8 says with the items left
  under the Needs-you line, record the stop for the run report, and carry on
  with the next.
- Review as `/gogogo:dev` §5 says. The run commits, so each correction
  round's target is the correction commits' range. The number of rounds
  never stops an issue except through §5's own endings. The size
  (`/gogogo:dev` §5 rule 11) is measured in the issue's worktree against
  `origin/<base>`, and a cut is committed with the round's corrections before
  the next round's range is taken.
- **When the review stops an issue** (one of `/gogogo:dev` §5 rule 8's
  endings for a person: `third-attempt`, `reversal`, `unfixable`, `prose` or
  `breaker`): commit
  everything the change produced, and nothing else, to its branch and push it,
  leave the branch unmerged, hand the card back to
  `tracker.columns.needs_human` as `/gogogo:dev` §8 says (the Needs-you line,
  and the ready label removed), and carry on with the next. The
  commit message
  says each that applies: *unreviewed* for a fix no round has reviewed, and
  *known defect* with the finding for one you could not fix. Name the finding
  in the issue's `/gogogo:dev` §7 report, within its rule for a public
  tracker, and record the stop for the run report.
- A Hard Stop, or a decision of a kind the level asks about and is not in the
  body, discovered mid-change → stop **that issue**: commit what the change has so
  far, and nothing else, to its branch, marked as stopped and naming the
  question in the commit message within the rule for a public tracker, push it, leave it unmerged, hand the card back to
  `tracker.columns.needs_human` as `/gogogo:dev` §8 says, record it, carry on
  with the next. At `product-owner`, a product decision the body does not settle
  is taken, and recorded under *Decided without asking* in the issue's
  `/gogogo:dev` §7 report.
- **When verification fails, fix forward, bounded.** Up to three attempts, and
  each must name a hypothesis that differs from the last. If you cannot say what
  is different about an attempt, stop there, whatever budget remains. After the
  bound: commit the attempts, and nothing else, to the branch, marked
  abandoned in the commit message, push it and leave it unmerged. Hand the
  card back to `tracker.columns.needs_human` as `/gogogo:dev` §8 says, with
  what each attempt ruled out in the issue report under the Needs-you line,
  and go on to the next issue. One stubborn issue does not end the run. **An issue abandoned or
  skipped in this run is not taken again in the same run**, even when §1 lists
  it again.
  A row passed over as blocked (`references/blocked.md`) is not skipped in this sense, at the close either (rule 8 parks it).
- **A weakened test** that `/gogogo:dev` §6 cannot restore within its bound
  stops **that issue**, as for verification that gave up: commit the attempts
  to its branch, marked stopped in the commit message, push it, leave it
  unmerged, hand the card back as `/gogogo:dev` §8 says, and go on.
- A change that needs a two-licence apply (for example a migration on a shared
  environment) is applied only with its apply row, by the profile's procedure
  for it, never improvised.
- **Never end a turn to wait for background work**: a shell job or the spec
  check's reader, in any run, interactive or headless. Ending the turn hands
  control back, and a job that hangs never sends the notice that would resume
  it. Wait for it in the foreground until it has finished
  (*Claude-specific*).
- **The review is the one place a turn may end**, and only when a `/goal` is
  active in this run (the launch's condition, *Claude-specific*) and the
  review was started in the background. Print
  exactly one line,
  `Waiting on the review (started <HH:MM>); the run resumes when it reports.`,
  and end the turn there and nowhere else. Take the issue up again at the
  review's result when it arrives. When the review returns its findings in the
  same turn, go on with them. With no goal active (the plain
  `"/gogogo:auto-dev"` launch), read `references/review-wait.md` before starting
  the review: print that line and wait in the foreground, not ending the turn.

## 5. Gates

Run the profile's `gates.always`, and each `gates.when` entry whose pattern the
change touches, before merging. A gate passes on its exit status, read as
`/gogogo:dev` §6 says, never on filtered output. A gate failure is a finding:
fix it rather than raise a budget, or stop the issue and hand its card back to
`tracker.columns.needs_human` as `/gogogo:dev` §8 says.

## 6. Merge, by the profile's integration strategy

**REQUIRED REFERENCE:** read `references/merge.md` (in this skill's folder) in full before anything else in this step. It holds the whole of this step.

## 7. Report and hand back

`/gogogo:dev` §7–8. Move the card to the stage the code has **actually**
reached, read from the profile's `stages`:

- merged into a run branch that no site serves → that stage's column;
- merged into the base that an environment serves → that stage's column;
- the next stage (a deploy, a promotion) is someone else's move: the deploy's,
  or a person's. Never move a card there yourself. A stage with a `tag` is
  moved by the repo's stage sync when a matching tag is pushed, never by this
  run.

For `run-branch-pr`: when the run's final PR has **merged** (check its state,
not the merge command's exit), first check that every issue it landed is still
open, with one `--open` for each, and treat its exits as in *Verify the
merge landed*:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/verify_merged.py" <final pr> <integration.final_target> [--repo <code_repo>] --open <tracker.issues_repo>#<n> ...
```

Then move every card the run landed to the next stage's column and read the
board back. An opened-but-unmerged PR leaves the
cards where they are.

## 8. Between issues

Report before starting the next one, a few lines: issue, what changed, how many
new tests went red, what review found, what the real run showed, the merge
commit, the card's new column, the authorisation it ran under (§4), and *label added by the run* when §2 added it. The user is not watching every step; this log is
how they stay able to stop you. Then return to §1: the board may have moved.

Send one short message per change of state, only **after** the thing is true.
Each is one JSON event on stdin through a quoted heredoc; `notify.py` formats it
(status mark, the repo in bold, issue numbers as links, the board's counts on the
first line of *run started* and *run closed*), so write no markup. The heredoc
expands nothing: fill in every value (the hostname from `hostname`, the counts,
the titles) before writing it, and write each as JSON text (a `"` or `\` in a
title is escaped).

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/notify.py" send --event <<'MSG'
{"event": "issue_merged", "issue": <n>, "title": "<title>", "sha": "<short sha>", "column": "<column>"}
MSG
```

The script does nothing when the profile's `notify` is off or this machine has
no credentials, so call it the same way in every repo. The events (`run_stopped` is in *Stop the whole run and ask when*):

- `run_started`, once preflight has passed and §1 has read the queue: `{"event": "run_started", "host": "<hostname>", "count": <k>, "queue": "<tracker.queue>"}`;
- `issue_skipped`, the first time an issue is skipped in this run, not on later passes: `{"event": "issue_skipped", "issue": <n>, "title": "<title>", "reason": "<reason>", "column": "<tracker.columns.needs_human>"}`, with `column` only when *Hand back a skip* moved the card (leave it out for the label failure or a failed move).
  A row passed over as blocked by another issue sends no `issue_skipped`, at the close either;
- `issue_started`: `{"event": "issue_started", "issue": <n>, "title": "<title>"}`;
- `issue_merged`, after the issue's merge is verified: `{"event": "issue_merged", "issue": <n>, "title": "<title>", "sha": "<short sha>", "column": "<the column the card moved to>"}`;
- `needs_you`, for an issue taken and then stopped, never for a triage skip (its skip event says it): `{"event": "needs_you", "issue": <n>, "title": "<title>", "reason": "<the Needs-you line>", "column": "<tracker.columns.needs_human>"}`;
- `run_closed`, from §9 only: `{"event": "run_closed", "merged": <a>, "need_you": <b>, "skipped": <c>}`, where `<b>` counts issues taken and stopped, and `<c>` the triage skips and §3's skips, each issue once.

In each event a value in quotes is text, and a bare one (`<n>`, `<k>`, `<a>`, `<b>`, `<c>`) is a whole number: a count, never a list.

A `send` that exits 2 refused the event, and its line names every wrong field and the fields the event takes: correct the event from that line and send it once more. A second refusal, or any other non-zero exit (never resent), is a `notify failed: <its line>`, and the run
goes on. Each is given once, in the next report to the person in this session
(a between-issues report, §9's report, or a stop's question), never in a
tracker comment. Never put a token on a command line or in a report.

## 9. Close the run

In a run that tried to send *run started*, first send *run closed* (§8). Then
one report, opening with the notify line preflight item 8 put there and the
branch-rules FAIL and WARN rows from preflight item 13, if any:
every issue taken with its outcome and merge commit (and *label added by
the run* for each one §2 labelled), every issue skipped with the reason and its column, anything left half-done with its branch, every other card
moved to `tracker.columns.needs_human` (taken, then stopped) with its Needs-you line, the reverted
fixes and the stranded
work from preflight, anything the profile's `stop.extra` checks raised, the `IN PROGRESS` block (`references/in-progress.md`), and
the `notify failed` lines §8 says are due. It also lists every
`**Suspected gogogo fault:**` line written in this run (form and rules in
`references/gogogo-faults.md` in this plugin), each with its issue's link; a
fault seen outside any issue gets the same line with where it was seen
(`preflight item <n>`, `triage of #<n>`) in place of the link. With none, the
report says "Suspected gogogo faults: none". No notify message and no stop.

When the run's final PR is still open at the close, the report also gives its
*After merging* list (§6, `run-branch-pr`): each card the run landed and where
to move it once that PR is merged.

When the profile sets `related_repos` and `tracker.tool` is `shared`, the report ends with the RELATED block as
`/gogogo:status` draws it (`skills/status/SKILL.md` in this plugin, § *Shape*, *Related repos*; per related repo, a `waiting there:` line for cards here that wait on that repo
and a `waiting here:` line for that repo's issues that wait on cards here), from one close read, whose exit 0
stands for status's `fields` and `list`: `<tracker.tool> list --issues-only --open-only --json`. A non-zero exit puts `RELATED  unreadable:
tracker.py exited <n>: <its last stderr line>` in its place, and the run closes as before. No read and no block otherwise.

## Stop the whole run and ask when

- the unattended-mode check fails, at the start or before any merge;
- the base is red before you start, or the run branch goes red mid-run, or
  a `run-branch-pr` final PR that is a release fails §6's checks step;
- the merge check cannot tell (after the reopen *Verify the merge landed* asks
  for). A refused or conflicting merge, and one that did not land, are not
  here: they stop that issue (stop reason `merge`) and the run goes on;
- a two-licence apply fails or half-applies;
- the same change fails verification after the bound on two issues in a row
  (the environment, not the issues, is the likely cause);
- anything the profile's `stop.extra` names;
- anything wants to touch production data or an environment whose `writes`
  forbids it.

**REQUIRED REFERENCE:** before you ask, at any stop of the whole run, preflight's included, read `references/run-stop.md` (in this skill's folder) in full and send the message it gives. Then ask, and also give the `notify failed` lines §8 says are due.

A Hard Stop with no approval stops **that issue**, not the run.

## Working alongside superpowers

Do not use `superpowers:using-git-worktrees`,
`superpowers:subagent-driven-development` or
`superpowers:finishing-a-development-branch` in this loop: branching,
integration and merging follow this skill and the profile. See the profile's
`## superpowers boundary`.

## Claude-specific

- `require_unattended.sh` reads the session transcript for `bypassPermissions`.
- **Launching.** A skill cannot name the session it runs in; only `-n` at
  launch does. Start an unattended run with:
  ```bash
  claude -n "$(basename "$(git rev-parse --show-toplevel)")-autodev" --permission-mode bypassPermissions "/goal Run /gogogo:auto-dev on this repo. Met when /gogogo:auto-dev has printed its run report, or has stopped the whole run and said why."
  ```
  The name is what `/resume` and the terminal title show. `/goal` keeps the
  session taking turns until that condition holds, and shows `◎ /goal active`.
  An interactive session starts a run the same way by typing the quoted
  `/goal …` text. Where `/goal` is unavailable (it says why, for example hooks
  are disabled), start with `"/gogogo:auto-dev"` as before.
- The review command and its level for each coverage, and the
  `claude-in-chrome` tools, as in `/gogogo:dev`'s `## Claude-specific`.
- In the skip marker (§2, *Hand back a skip*), `session` is
  `$CLAUDE_CODE_SESSION_ID`, as in `/gogogo:dev`'s record, and `unknown`
  when it is unset.
- **Polling background work** (§4): `rm -f <scratch>/job.pid`, then start the job with the shell tool's
  `run_in_background`, never with `&`, `nohup` or `setsid` (they hide its end from the run log), so it records a pid that lives as long as it does,
  `sh -c 'echo $$ > <scratch>/job.pid.tmp && mv <scratch>/job.pid.tmp <scratch>/job.pid; <command>; echo "exit=$?"' > <output file> 2>&1`
  (the background tool's task id is not a pid), and once `<scratch>/job.pid`
  exists use its number as `<pid>`. The output file's last line, `exit=<n>`, is
  the job's own exit status; no `exit=` last line means the job failed. Then one foreground command at a time, each
  under the shell tool's 10-minute limit, for example
  ```bash
  timeout 540 sh -c 'while kill -0 <pid> 2>/dev/null; do sleep 15; done'; kill -0 <pid> 2>/dev/null && echo running || echo finished
  ```
  then read the job's output file, and repeat until it says `finished`. Where
  there is no `timeout` command (macOS), bound the loop itself:
  `sh -c 'n=0; while [ $n -lt 36 ] && kill -0 <pid> 2>/dev/null; do sleep 15; n=$((n+1)); done'`.
- **Waiting for the spec check's reader** (§4): note the start time, run
  `rm -f <answers file>.done` before every start of the reader (the first run
  and each re-run), and tell the reader to create `<answers file>.done` as its
  very last action, after writing every line. Then wait in foreground steps of
  at most 540 seconds,
  `sh -c 'n=0; while [ $n -lt 36 ] && [ ! -f <answers file>.done ]; do sleep 15; n=$((n+1)); done'; [ -f <answers file>.done ] && echo finished || echo waiting`,
  repeated until it says `finished`, then read the answers file. After 30
  minutes in all without the marker, answer the list yourself and record
  `reader=self`, as when no reader can be started.
- Never `AskUserQuestion` inside the loop (*The loop never waits on chat*).
- At `tech-lead` or `product-owner`, when your model is not Opus-class or above,
  say in one line that this level is recommended for an Opus-class model at
  medium effort or higher, then carry on. Say it once, at the start of the
  run, in the run's first report line.
