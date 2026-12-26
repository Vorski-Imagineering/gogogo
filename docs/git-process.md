# Branches, pull requests and merges

How the gogogo skills use git in a repo that adopts them: where a branch is
cut from, what it is called, who commits and pushes, how a change becomes a
pull request and a merge, and how a merge is checked and traced to a release.

The rules here are the same in every repo. What differs is a few settings in
the repo's profile, `.agents/dev-process.md`
([`profile-schema.md`](../plugins/gogogo/references/profile-schema.md)):

| Setting | What it decides |
|---|---|
| `integration.base` | The branch every issue branch is cut from. |
| `integration.strategy` | How a finished issue reaches the base: `pr-squash`, `run-branch-pr` or `merge-script`. |
| `integration.final_target` | For `run-branch-pr`: the branch the run's final PR targets. |
| `integration.command` | For `merge-script`: the repo's own merge command. |
| `integration.ci_before_merge` | Whether a PR on which no CI check ran may not merge (always so for a release and under `run-branch-pr`). Checks that exist are always awaited. |
| `integration.mode_check` | A command that proves the session can run without prompts, in place of the plugin's check. |
| `auto_dev.builders` | How many issues an unattended run builds at once (absent: one). See [Several issues at once](#several-issues-at-once). |
| `gates.always`, `gates.when` | Checks run before every merge, and extra ones by path. |
| `stages` | Where a merged change goes next, and which board column says so. |
| `independence` | Which decisions Claude asks about and which it takes itself: `junior-dev` (default), `tech-lead` or `product-owner`. |

## The shape

```
 main ─────●──────────────────●──────────────────●────────► (integration.base)
            \                / squash            \
             fix/42-empty-state                   fix/57-login-loop ──► …
             (branch → PR → checks → merge → verify → card moves)
```

One issue, one branch, one pull request, one squash commit on the base. The
next issue starts from the base that now holds the previous merge, unless the
run builds [several issues at once](#several-issues-at-once).

## Branches

**Cut from a fresh base, every time.**

```bash
git switch <integration.base> && git pull --ff-only
git switch -c fix/<issue-number>-<short-slug>
```

A branch cut from a stale base silently reverts the previous issue's work when
it is squashed back. `--ff-only` refuses a base that has diverged rather than
merging into it.

**In the checkout, or in a worktree per issue.** The profile's
`integration.workspace` says where the branch goes, and `/gogogo:setup` asks
you, recommending the checkout. With `checkout` (or no setting), the commands
above run in the folder you work in, so the work in progress is where you
look. With `worktree`, each issue gets its own folder beside the main one,
cut from a freshly fetched base, and the main folder never switches branches:

```bash
git fetch origin && git worktree add -b fix/<issue-number>-<short-slug> ../<repo>-wt-<n> origin/<integration.base>
```

That is for several sessions working one repo at once, or a checkout that
something live runs from (a plugin sessions load with `--plugin-dir`, a hook
that runs a file inside it). Setup recommends moving the live thing to an
installed copy first, so the checkout stays possible. Worktree support is in
development. A profile that sets nothing while its `## Lane constraints`
mention a worktree makes dev and auto-dev stop before branching and point at
`/gogogo:setup`.

**Unless the issue already has work.** Before cutting a branch,
`issue_work.py <n>` looks for an open pull request that claims the issue (its branch carries the number, `#<n>` is in its title, or a body line starts with `Refs`, `Fixes`, `Closes` or `Resolves` and names it; a pull request that only mentions it is noted, not continued),
a local or `origin` branch named for it that is ahead of the base, and the
branch its stop-marker comment names. With exactly one, the skills continue on
it instead, updated with `git merge origin/<base>` (never a rebase or a force
push), and reuse its pull request. `/gogogo:dev` asks first; `/gogogo:auto-dev`
continues without asking. With two or more, it continues on the one a
`**Continue on:**` line in the issue body names, and otherwise skips the
issue. Whatever the number of candidates, `/gogogo:auto-dev` skips an issue
whose body names a branch that is not a candidate, or names more than one,
and one with a pull request from a fork.

**The name carries the issue number**: `fix/<n>-<slug>`, for a bug or a
feature alike. The number is what ties the branch back to the tracker:

- `stranded_work.py` reports a branch or worktree, local or on `origin`, that
  is ahead of `origin`'s base and names no open issue, or names an open issue
  but has no open pull request and no stop marker naming it (a local branch
  only when it holds work on no remote or sits in a worktree);
- `/gogogo:status` links each branch to its issue by that number;
- `worktree_sweep.py` removes an issue's worktree once its pull request has
  merged or its issue is closed, and keeps any with uncommitted changes or
  commits on no remote (it leaves the folder that batches are tested in alone);
  dev runs it after each verified merge, and auto-dev
  at the start of each run. It also deletes a local branch whose merged pull
  request's head is exactly the branch's tip (never the base, the current
  branch, one checked out in a worktree, or a remote branch), and dev deletes
  the branch of work done in the checkout once its merge is verified. In a
  clone's first whole sweep with `--apply` (not `--only`), what a merged pull
  request alone would remove is listed as `hold` and kept, until a person
  runs it once with `--apply --confirm-merged`; after that, sweeps remove it;
- `stage_sync.py trailer --branch fix/<n>-<slug>` reads the issue from it.

A branch whose name has no issue number is, to the process, work nobody owns.

**Pushed early.** `/gogogo:auto-dev` pushes the branch as soon as it has its
first commit, so the work survives a run that dies.

**One issue at a time, unless the profile says more.** With
`auto_dev.builders` absent or 1, the loop does not keep several branches in
flight. It finishes an issue (merged, or stopped and handed back), returns to
the base and cuts the next. With 2 or more, see
[Several issues at once](#several-issues-at-once).

**A checkout of its own.** An unattended run with
`integration.workspace = "checkout"` switches branches in the folder it runs
in. Don't work in that folder while the run goes; give the run a clone of its
own if you need to.

**Branches left behind on purpose.** An issue that stops before its merge
keeps its branch, pushed and unmerged, and its card moves to the
`needs_human` column with a link to it. The last commit message says why:

- *unreviewed*: a fix no review round has looked at;
- *known defect*: a finding that meets `/gogogo:dev` §5's tests 1 to 4 and that the agent could not fix, named;
- *stopped*: a Hard Stop or a missing decision found mid-change, with the
  question;
- *abandoned*: verification failed three times, each attempt on a different
  theory.

No skill deletes, merges or rebases these. A person reads the branch and
decides.

## Who commits, pushes and merges

`/gogogo:auto-dev` branches, commits, pushes and merges on its own
([§3 to §6](../plugins/gogogo/skills/auto-dev/SKILL.md#3-branch-from-a-fresh-base));
`/gogogo:dev` creates the issue's `fix/<n>-<slug>` branch before its first edit,
and commits, pushes or merges only when asked
([§4](../plugins/gogogo/skills/dev/SKILL.md#4-change),
[§8](../plugins/gogogo/skills/dev/references/hand-back.md#name-the-issue-without-closing-it));
the other skills say in their own text what, if anything, they write.

## Before a PR merges

Every issue goes through the same checks, in this order, before its merge
(where [several issues are built at once](#several-issues-at-once), the full
lanes and the gates run once for a whole batch):

1. **Tests.** The new regression test is seen failing first (stash the change,
   run the one test, see red, pop), then every lane in the profile passes.
2. **Spec check.** Before the review, a reader that has not seen how the
   change was made answers every numbered item of the spec against it
   (`spec_check.py`). A missing piece is built, a difference is matched or,
   when small, declared in the report, and anything larger goes to a person.
3. **Review.** `/code-review`, applying a finding only on evidence, with three
   attempts per finding by default (`review.attempts`), each correction the smallest fix, and two rounds per prose file, and one more for a fix made in the second, until a round applies
   nothing (a person after 13 rounds); a commit made after that round (a
   restored test, a fix, a regenerated file) gets one more round of its own
   before the merge. See
   [when-is-enough-enough.md](when-is-enough-enough.md).
4. **Verify.** The path the issue describes is run on real data in the
   pre-merge environment. A green suite alone counts as "written", not "done".
5. **Gates.** The profile's `gates.always`, and each `gates.when` whose path
   pattern the change touches.
6. **Unattended mode**, re-checked immediately before every merge and chained
   to it, so the merge cannot run if the check fails.
7. **The PR's CI checks**, awaited before every pull-request merge. The loop
   watches them, then asks `merge_ready.py`, which reads the PR's state, never
   the watch command's exit code. A failed, cancelled or still-pending check
   is a failure. No checks at all means nothing ran: a failure when the merge
   is a release, the strategy is `run-branch-pr`, or `integration.ci_before_merge`
   is true, otherwise the PR merges on the suite the agent ran.
8. **The base, as it is now.** When the base moved during the issue, it is
   merged into the branch (no rebase, no force push) and the lanes, gates and
   CI run again; review and verification run again only when the
   base's changes touch files the issue changed. The merge is pinned to the
   commit that was checked (`--match-head-commit`).

A failure at any step stops that issue at its branch or open PR and hands it
back. So does a merge GitHub refuses (a draft, a required review, a branch
rule, a merge queue, a permission check): the card goes to the needs-a-person
column with the reason and the PR link, and the loop goes on. It never merges
with `--admin` or `--auto`. The loop never hand-rolls a merge around a failed step.

## Adopting a new gate on a repo with pre-existing, ungated code

A profile's `gates.always`/`gates.when` can name a check that was never
really run on this repo before — a linter whose config drifted out of sync
with the language the repo actually writes, a formatter nobody wired into
CI, a build step that only ran on demand. Turning it on as a blocking,
whole-tree gate the same day breaks every open PR and the next ordinary
push, for reasons that have nothing to do with what that PR changed.

**Scope the new gate to the files the push or PR actually touched, not the
whole tree, until a separate cleanup closes the gap.** Diff against the
merge base (`git diff --name-only --diff-filter=ACMR <base>`, falling back
to the empty tree when there is no real base — a first push to a new
branch, or a force-push whose `before` sha is all zeros) and run the check
only on that file list. New and touched code is held to the standard
immediately; a file nobody is editing doesn't block someone else's
unrelated PR for a problem that predates both of them.

Done this way, `gates.when` still names the whole tree to the profile — the
scoping lives in the command it runs, not in the profile setting, so
nothing about the mechanism in `## Before a PR merges` step 5 changes.

A worked example: one adopting repo found its lint config had silently
never parsed its own source files — the parser hadn't kept up with a
JS→TypeScript migration, so every file would have failed to even parse,
not just the ones with real findings. The fix was two steps: fix the
parser config itself, then gate the newly-correct linter and a formatter
check on the diff only, via a small script invoked from CI with the PR's
base sha. The same script runs with no arguments, or over the whole tree,
for a person doing a one-time cleanup pass later — it differs only in
which files it's given, not in the check it runs.

## Three ways to merge

`integration.strategy` picks one.

### `pr-squash`: one PR per issue, squashed into the base

```
fix/42-… ──PR──► main      (squash, branch deleted)
fix/57-… ──PR──► main
```

Open a PR from the issue branch to `integration.base`, wait for its checks
when they are required, then
`gh pr merge <pr> --squash --delete-branch --match-head-commit <sha>`, the
commit that was checked. Each issue becomes one commit on
the base. gogogo itself uses it.

### `run-branch-pr`: issues collect on a run branch, one PR carries the run

```
fix/42-… ──PR──► run branch (dated) ──┐
fix/57-… ──PR──► run branch (dated) ──┤
                                      └──final PR──► integration.final_target  (merge commit)
```

The run's first issue creates the run branch from the main line, named from
`integration.base` with the date; issue branches are cut from it. Each
issue merges into it by its own PR, squashed and its branch deleted, and **a
PR with zero checks is a failure**, not a pass. At the end, one PR from the run
branch to `integration.final_target` carries the whole run.

- When that final PR is a release, the loop merges it once its checks pass. A
  failure there stops the run and leaves every card where it is.
- When it is not a release, it waits for a person. Its description ends with
  an *After merging* list: the cards it carries and how to move them. If the
  person merges it after the run, the next run's preflight moves the cards
  that PR carried and only those, when the PR merged with a merge commit and
  the issues are still open.
- It is merged with a **merge commit, never squashed**: a squash would leave
  the issue commits, and the `Ships-issue` links in them, out of the target's
  history. The PR's description says so.

It suits a repo where a person reviews a whole run as one PR before it
reaches the main line.

### `merge-script`: the repo's own command

The loop runs `integration.command` for the issue. The script owns the merge,
and writes the `Ships-issue` link itself; the skills never write one around
it. If the script does not run the test suite, the loop's own test step was
the only thing between a broken suite and the base, and the profile should
say so.

## Several issues at once

Off unless the profile sets `auto_dev.builders` to 2 or more (at most 8), with
`integration.workspace = "worktree"` and `integration.strategy` `pr-squash` or
`merge-script`. An unattended run then works like this:

```
 fix/42-… ─┐ built side by side,         ┌─ merge #42 ─┐
 fix/57-… ─┼─► combined in ──► one full ─┼─ merge #57 ─┼─► base = what was tested?
 fix/61-… ─┘   <repo>-wt-landing  suite  └─ merge #61 ─┘
```

1. **Build.** Each issue has its own worktree and its own builder, which runs
   only the tests near its change. Two issues whose specs name the same file are
   not built at the same time.
2. **Combine.** The run takes whatever is finished, oldest first and at most
   six, and never waits to fill a batch. `landing.py combine` merges the pushed
   branches, one after another, in a worktree of its own beside the main one. A
   branch that conflicts is left out and goes back to its builder.
3. **Test once.** Every lane and gate runs on the combined files. If the base
   or a branch moved meanwhile (`landing.py check`), they are combined and
   tested again.
4. **Merge each one separately**, by the repo's own strategy, with its own
   commit, link, report and card move. `landing.py verify` then compares the
   base's files with the tested ones. Commits cannot be compared: a squash
   makes new ones.

When the suite fails, only the failing tests are run again: on the base, then on
each issue alone, then on the issues combined one more at a time. The issue that
causes the failure goes back to its builder once, and to a person the second
time; the rest are combined and tested again.

The combined commits are never pushed or merged. They exist only to be tested.
The full rules are in
[`parallel.md`](../plugins/gogogo/skills/auto-dev/references/parallel.md).

## The squash commit carries the link

When a skill merges a PR itself with `gh`, and the profile uses the link
(`handback.reporter = "trailer"`, or any stage has a `tag`), the squash
commit's body ends with a `Ships-issue` trailer naming the issue, and the
reporter who should confirm the fix:

```
Show a message when the dashboard is empty (#58)

* show a message when there is nothing yet
* test it

Ships-issue: owner/issues-repo#42 reporter=jdoe
Co-Authored-By: Someone <someone@example.org>
```

The body is the branch's commit subjects, a blank line, and the trailer
paragraph that `stage_sync.py trailer` builds, with nothing after it:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/stage_sync.py" --profile <profile> trailer \
  --issue <n>[=<reporter>] --verify --co-authors-from origin/<base>..HEAD > trailers.txt
{ git log --reverse --format='* %s' origin/<base>..HEAD; echo; cat trailers.txt; } > squash-body.txt
gh pr merge <pr> --squash --delete-branch --match-head-commit <sha> --body-file squash-body.txt
```

- Git reads trailers only from the final paragraph, and only when every line
  in it is a trailer. One prose line after it and the link is silently lost,
  so the paragraph is always generated, never typed.
- It is `Ships-issue`, not `Fixes` or `Closes`: those are GitHub's closing
  keywords, and would close the issue at merge, before anyone has seen the fix
  running.

The trailer is how a tag later finds the issues it ships
([stage-sync.md](../plugins/gogogo/references/stage-sync.md)).

## After the merge

**Check that it landed.** A merge command's exit code is not proof.
`verify_merged.py` reads the PR's merge commit back from the remote base, and
can also confirm the `Ships-issue` link and that the issue is still open;
nothing is commented and no card moves until it prints `MERGED`. What each
exit means, and what the loop does next, is in
[`/gogogo:auto-dev` § Verify the merge landed](../plugins/gogogo/skills/auto-dev/references/merge.md#verify-the-merge-landed-never-trust-an-exit-code-alone).

**Move the card only as far as the code has got.** A verified merge moves the
card to the first of the profile's `stages`: for example "In Dev" when the base
is served by a dev site, or "Released" when the base is production. Under
`run-branch-pr`, when the loop sees the run's final PR merge, it moves every
card the run landed to the next stage; a final PR merged later is caught by
the next run's preflight, which moves the cards it carried. Any other later stage is reached by a
deploy or a promotion. The issue stays open. No skill that writes code moves a
card to Done: a person confirms the fix, or, where the repo runs
`/gogogo:auto-test`, a PASS moves the card to `auto_test.pass_column` (Done, in
some repos) and closes the issue when `auto_test.pass_closes` is true.

**When a shipped fix is reverted.** A revert leaves the original commit in the
history, so nothing that asks "is this commit in the tag?" can see it.
`stage_sync.py reverts` reads the base branch instead: for each open card in a
stage column, it looks for a commit saying `This reverts commit <sha>` (what
`git revert` and GitHub's Revert button write) of a commit linked to that
issue, by its `Ships-issue` trailer or the `Refs #<n>` in its subject. With
`--apply`, which `/gogogo:auto-dev` runs in its preflight, it comments on the
issue naming the revert, with a `reverted` stop marker, and moves the card to
`tracker.columns.needs_human`. A person decides whether to fix it again or close
it. A hand-written revert without that line, and a rollback by redeploying an
older tag, are not detected.

**Closed as not planned.** `tracker.py tidy` files every issue closed as
completed under Done and archives every issue closed as not planned: it leaves
the board and can be restored from the board's archive, so Done holds only work
that was done.

## Releases and tags

**A merge is a release** when the stage it reaches has an environment with the
`production` role. For `pr-squash` and `merge-script` that is the first stage;
for `run-branch-pr`, the stage `integration.final_target` reaches, so only the
run's final PR is a release. A repo with no `pre-production` environment ships
straight to production: every merge to the base is a release, and the agent
verifies before the merge only.

A release merge goes ahead only when the issue cleared every check above,
including its PR's CI. Anything else stays unmerged at its branch or open PR,
and the run report says which gate it failed.

**Tags.** A repo with a `[release]` table in its profile tags each production
deploy with an annotated `deploy-<build>` tag, the build being the commit count
on the base ([versioning.md](../plugins/gogogo/references/versioning.md)):

- `release.py tag` cuts it after the deploy succeeds, only on a commit that is
  on `origin/<integration.base>`, and never from a shallow clone;
- the tag's message lists the issues shipped since the previous `deploy-*`
  tag, read from the `Ships-issue` trailers;
- the deploy job then runs `release.py announce`, whose sync job moves each
  card whose linked commits are all in the tag to the next stage and comments
  where the fix is live (a repo that still runs `stage_sync.py sync` on the
  tag push instead takes `deploy-*` out of that trigger when it adopts
  `announce`).

## What stops the whole run

The loop stops and asks for the reasons in
[`/gogogo:auto-dev` § Stop the whole run and ask when](../plugins/gogogo/skills/auto-dev/SKILL.md#stop-the-whole-run-and-ask-when),
and before the first issue when its preflight fails, a browser not logged in to the pre-merge environment among them; a missing approval, a failed review or a verification that gave up stops only that issue.
Each of these stops sends one message before it asks, where messages are set up ([`run-stop.md`](../plugins/gogogo/skills/auto-dev/references/run-stop.md)).

## In this repo

gogogo runs its own process, with `pr-squash` onto `main`
([`.agents/dev-process.md`](../.agents/dev-process.md)):

- **A change to skill behaviour, the profile format or what a script writes**
  (the Hard Stops in [`CLAUDE.md`](../CLAUDE.md)) goes through a PR. Docs and
  evidence are small PRs too: `main` refuses a direct push until its `tests`
  check has passed.
- **CI** (`.github/workflows/tests.yml`) runs the unit tests and the
  project-name grep on every PR and every push to `main`;
  `ci_before_merge` is on.
- **`main` is production.** A merge reaches every adopting repo on its next
  plugin update, so a merge here is always a release.
- **Tags.** The profile has `[release]` with `major = 1`, so every push to
  `main` that passes the tests is tagged `deploy-<build>` and versioned
  `1.0.<build>` by `.github/workflows/release.yml`, which runs
  `release.py tag --push origin` after the `tests` workflow succeeds.
- **`/gogogo:auto-dev` on this repo** runs the plugin from this checkout, so it
  never switches branches or pulls in that tree. The profile sets
  `integration.workspace = "worktree"` (the owner's choice, 2026-10-03), so
  each issue gets its own worktree, `../gogogo-wt-<n>`, from a freshly fetched
  base.
