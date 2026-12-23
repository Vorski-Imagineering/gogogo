# The process profile: `.agents/dev-process.md`

Every repo that uses `gogogo` has one profile. The shared skills hold
the rules that are the same everywhere; the profile holds what differs in this
repo. A skill checks the profile before it does anything else and stops,
naming the field, if something it needs is missing.

## Shape

The file starts with a settings block: TOML between two `+++` lines. After it
come `## ` sections of project knowledge that the skills point to.

```
+++
profile = 1

[tracker]
kind = "github-project"
issues_repo = "owner/repo"
...
+++

## Recon traps
...

## Lane constraints
...

## superpowers boundary
...
```

Settings are values: names, commands, URLs. Keep rules and explanations out of
them. Rules that apply to every task stay in `CLAUDE.md`, and the profile
points at them (`hard_stops.source`) without copying them.

## Check it

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/profile_check.py"                        # everything
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/profile_check.py" --for spec    # one skill
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/profile_check.py" --show                 # settings as JSON
```

Exit 0 is ok, 2 means there is no profile, 3 means it is unreadable or
incomplete. Each problem is one line on stderr that starts with the field.
With no `--for` it checks every skill, `auto-test` and `guided-review` only
when the profile has an `[auto_test]` table, and `sentry-debug` only when it has a `[sentry]` table,
so a repo that never adopted either still passes.

## Versions and defaults

The profile format changes under repos that have already adopted it, and a
plugin update reaches all of them at once. So a change to the format follows
one rule:

- **A new setting ships with a default.** It is optional, and
  `profile_check.py` has a `DEFAULTS` entry for it naming the gogogo issue
  that added it. A profile without it passes with a warning such as
  `tracker.columns.needs_human: missing; using 'In progress' (default since
  gogogo#32)`, and `--show` prints the default, so every skill and script
  reads the same value. `/gogogo:setup` offers to write it into the profile.
- **A change with no safe default** (a setting removed, renamed, or given a
  new meaning) raises `profile`. The checker accepts the previous version,
  warning about each change, until the version after that.

Every skill puts the check's `warning:` lines at the top of its report, so a
default in use reaches a person. A test pins what each version requires: a
change that makes a setting required, or requires it for another skill, fails
it unless it follows the rule.

Defaults today:

| Setting | Absent means | Since |
|---|---|---|
| `tracker.columns.needs_human` | the `tracker.columns.in_progress` column | gogogo#32 |
| `handback.reporter` | `none` | gogogo#9 |

## Settings

"Required by" lists the skills that stop without the field. "optional" means
no skill requires it; a skill that finds it uses it.

| Setting | Type | Required by | Meaning |
|---|---|---|---|
| `profile` | int | all | Profile format version. |
| `tracker.kind` | str | all | github-project / todo-file. |
| `tracker.issues_repo` | str | all | owner/repo that holds the issues. |
| `tracker.code_repo` | str | all | owner/repo that holds the code. |
| `tracker.public` | bool | all | True if the tracker is readable by the public. |
| `tracker.ready_marker` | str | `spec`, `auto-dev`, `human-help` | Label that marks an issue as specced and pickable. |
| `tracker.tool` | str | `dev`, `auto-dev`, `auto-test`, `guided-review`, `roadmap`, `human-help` | 'shared' for the plugin's tracker.py, or a command for the repo's own tool meeting references/tracker-contract.md. |
| `tracker.project_owner` | str | optional | Owner of the GitHub project board. |
| `tracker.project_number` | int | optional | Number of the GitHub project board. |
| `tracker.queue` | str | `auto-dev`, `human-help` | Board column the loop works. A set a run can build: a card with an open blocker is in it only when that blocker is in it too, or has merged. |
| `tracker.columns.in_progress` | str | `dev`, `auto-dev` | Column of an issue being worked now. |
| `tracker.columns.needs_human` | str | optional | Column of an issue stopped for a person: an unreviewed fix, a decision or Hard Stop found mid-change, or verification that gave up. Optional; absent means the `in_progress` column. |
| `environments` | list | all | Where code runs: name, roles, and url/other_urls/serves/reached_by/data/writes. |
| `stages` | list | `dev`, `auto-dev`, `auto-test`, `guided-review` | The path a change takes after it merges: code_is, column, environment. |
| `related_repos` | list | optional | Other repos one product is built with: repo, board, merged_columns, shipped_columns, half. |
| `hard_stops.source` | str | all | Where the repo's Hard Stop rules live (file#anchor). |
| `hard_stops.form` | str | `spec`, `dev`, `auto-dev` | categories / questions. |
| `hard_stops.items` | list | `spec`, `dev`, `auto-dev` | Names of the categories or questions, in order. |
| `hard_stops.two_licence` | list | optional | Changes that need a design approval and an apply approval. |
| `design.placement_rule` | str | optional | Where the repo says which layer or folder new code belongs in. |
| `technology.register` | str | optional | Path of the technology decisions register, from the repo root. |
| `roadmap.file` | str | optional | Path of the roadmap document, from the folder holding `.agents/`; it may sit in another git repo checked out inside this one. |
| `release.major` | int | optional | Hand-set major version. A production release is tagged `deploy-<build>` and versioned `<major>.0.<build>`; see `references/versioning.md`. |
| `lanes` | list | `spec`, `dev`, `auto-dev` | Test lanes: name, plus run/focused/tests/env/ci. |
| `verify.agent` | list | `dev`, `auto-dev` | Environments where the implementing agent checks its work. |
| `verify.human` | str | `spec`, `auto-test`, `guided-review` | Environment where a person confirms a fix. |
| `verify.rungs` | list | `dev`, `auto-dev` | Ordered verification steps. |
| `state.read` | str | optional | How to read a safe copy of real state. |
| `state.forbidden` | list | `dev`, `auto-dev` | What must never be written or run. |
| `report.staleness_source` | str | optional | How to tell which build a report came from. |
| `observability` | str | optional | Error tracker to consult before reading code. |
| `gates.always` | list | `auto-dev` | Checks run before every merge. |
| `gates.when` | dict | optional | Path pattern -> extra checks. |
| `integration.strategy` | str | `auto-dev` | merge-script / run-branch-pr / pr-squash. |
| `integration.base` | str | `auto-dev` | Branch issue branches are cut from. |
| `integration.command` | str | optional | Merge command, for merge-script. |
| `integration.final_target` | str | optional | Branch the run's PR targets, for run-branch-pr. |
| `integration.mode_check` | str | optional | Command that proves unattended mode is on. |
| `integration.ci_before_merge` | bool | `auto-dev` | True if a PR with no CI checks at all must not merge. Checks that exist are always awaited. |
| `integration.workspace` | str | optional | checkout / worktree; absent means checkout. Worktree support is in development. |
| `handback.reporter` | str | optional | trailer / assign / none. Optional; absent means none. trailer: each merge writes a Ships-issue trailer naming the reporter, and stage sync assigns them when the card enters a stage with a tag. |
| `preflight.extra` | list | optional | Extra checks before a run. |
| `stop.extra` | list | optional | Extra conditions that stop a whole run. |
| `notify` | str | optional | none / telegram. Optional; absent means telegram when this machine has credentials, else off. Credentials come from TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in the environment, the repo's git-ignored .claude/gogogo/notify.env, or the per-user notify.env, never the profile. |
| `review.coverage` | str | optional | precise / broad / exhaustive. Optional; absent means broad. How wide a net the first review round casts; correction rounds are always precise. |
| `review.attempts` | int | optional | Optional; absent means 3. Attempts a review finding gets before the issue stops for a person; a whole number of 1 or more. An issue's review=until-clean authorisation and an auto-dev run's --attempts take precedence. |
| `auto_dev.builders` | int | optional | Optional; absent means 1. How many issues an unattended run builds at once. 2 or more needs integration.workspace worktree and integration.strategy merge-script or pr-squash. |
| `independence` | str | optional | junior-dev / tech-lead / product-owner. Optional; absent means junior-dev. Which decisions Claude asks about and which it takes itself; see docs/independence-mode.md. |
| `publish.private_names` | list | optional | Optional; absent means []. Extra names the name check removes before filing on gogogo's tracker. |
| `auto_test.pass_column` | str | `auto-test`, `guided-review` | Column a card moves to on PASS. |
| `auto_test.fail_column` | str | `auto-test`, `guided-review` | Column a card moves to on FAIL. |
| `auto_test.fail_label` | str | `auto-test`, `guided-review` | Label added on FAIL. |
| `auto_test.human_label` | str | `auto-test`, `guided-review` | Label added on NEEDS HUMAN. |
| `auto_test.pass_closes` | bool | `auto-test`, `guided-review` | True if PASS closes the issue. |
| `sentry.org` | str | `sentry-debug` | Sentry organisation slug. |
| `sentry.region_url` | str | `sentry-debug` | Sentry region URL: https://sentry.io, or the regional host the org lives on. |
| `sentry.projects` | list | `sentry-debug` | Sentry project slugs this repo reports to. |
| `sentry.release_format` | str | `sentry-debug` | How a release string maps to a commit, such as 'the full commit SHA' or 'name@version+sha'. |
| `sentry.report_dir` | str | optional | Folder for the weekly report. Optional; absent means the skill asks. |
| `sentry.evidence_command` | str | optional | Command that writes the repo's own evidence brief. Optional. |
| `docs.dir` | str | optional | Folder of the repo's docs. Optional; absent means docs. |
| `docs.index` | str | optional | Page that links every doc in docs.dir. Optional; absent means no index check. |
| `docs.public` | str | optional | Folder of the docs outsiders read. Optional; absent means no public-detail check. |
| `docs.nav` | str | optional | Menu of the public docs, a Markdown list of links. Optional; needs docs.public; absent means no menu check. |
| `docs.tags` | str | optional | Tags file of the public docs (vocabulary and pages). Optional; needs docs.public; absent means no tag check. |

### Lanes

`lanes` is a list of tables. Each needs a `name`, and either `run` (a command)
or `env` (where the lane is checked). Optional: `focused` (the command for one
test or module, used for the seen-failing step), `tests` (a list of file
patterns naming the lane's test files) and `ci` (true if CI runs it).

`tests` patterns are matched against repo-relative paths, with `*` matching `/`
as well. `/gogogo:dev` §6 compares the test files they match before and after a
change (`test_guard.py`). A lane without `tests` is "not checked", never
passed; when no lane has it, the report says "tests not checked".

```toml
[[lanes]]
name = "automated"
run = "make test"
focused = "make test TEST=<module>"
tests = ["tests/*"]
ci = false

[[lanes]]
name = "browser"
env = "https://dev.example.org"
```

### Environments

`environments` lists where this repo's code runs. The shared skills never say
"dev" or "staging". They say one of three **roles**, and the profile says what
each is called here.

| Role | Meaning |
|---|---|
| `pre-merge` | Where a change is exercised before it merges. |
| `pre-production` | Where merged work is live for the team, not for users. A repo may have none. |
| `production` | What users use. |

Each environment needs a `name` (this repo's word for it) and `roles`. One
environment may fill two roles. Optional: `url`, `serves` (what code it runs),
`reached_by` (how code gets there), `data`, and `writes` (what may be written
there, and by whom). A skill takes its safety rules for an environment from
`writes`; it does not assume them. `other_urls`, a list of further addresses
the same environment serves (a second app on its own host), accepted wherever
a link must be under the environment's `url`; everything that opens the
environment still uses `url`.

```toml
[[environments]]
name = "dev"
roles = ["pre-merge", "pre-production"]
url = "https://dev.example.org"
other_urls = ["https://admin.dev.example.org"]
serves = "the checked-out branch; main between runs"
data = "restore of production"
writes = "allowed, except restores"

[[environments]]
name = "production"
roles = ["production"]
url = "https://app.example.org"
reached_by = "a person runs the deploy script"
writes = "only through the app's own UI"
```

`verify.agent` lists the environments where the implementing agent checks its
work. `verify.human` names the one where a person confirms a fix; a spec's
"Verify by hand" points there.

### Straight to production

A repo where a merge to the main branch is the release has no
`pre-production` environment. The rule `/gogogo:setup` and `setup_check.py`
use: **no environment has the role `pre-production` ⇒ straight to production.**
It then has one stage, and the agent verifies before the merge only.

```toml
[[environments]]
name = "local"
roles = ["pre-merge"]

[[environments]]
name = "production"
roles = ["production"]

[[stages]]
code_is = "merged to main"
environment = "production"
column = "Released"

[verify]
agent = ["local"]
human = "production"
```

### Stages

`stages` is the path a change takes after it merges, in order. Each stage says
where the code is (`code_is`), the board `column` that says so, and optionally
the `environment` that now serves it and who moves the card (`moved_by`). A
stage with no `environment` is one where no site serves the code yet.

```toml
[[stages]]
code_is = "merged into the run branch"
column = "Merged to run"
moved_by = "the loop, after the merge is verified"

[[stages]]
code_is = "merged into staging"
environment = "staging"
column = "In Staging"
moved_by = "the loop, once the run PR shows MERGED"
```

A card moves only as far as the code has. A skill checks the code is at a stage
before it moves the card there, and names the column, never a stored id.

A stage may also have a `tag`: a glob such as `deploy-*`. A card enters that
stage when every commit linked to its issue (by a `Ships-issue` trailer) is in
a pushed tag matching the glob, and it comes from the stage before it. The
repo's CI runs `stage_sync.py` on each such tag; see
`references/stage-sync.md`. A `tag` is optional, never on the first stage (a
merge puts a card there, not a tag), needs an `environment` (the comment says
where the fix is now live), must not contain `/`, and is used by one stage
only.

```toml
[[stages]]
code_is = "merged to main"
environment = "dev"
column = "In Dev"
moved_by = "the loop, after the merge is verified"

[[stages]]
code_is = "every linked commit is in a deploy tag"
environment = "production"
column = "In Production"
moved_by = "stage_sync.py, run by CI on each deploy tag"
tag = "deploy-*"
```

`profile_check.py` warns on any other key in a stage (a typo there would
otherwise be silent), and when `handback.reporter` is `trailer` but no stage
has a `tag`.

### Related repos

`related_repos` lists the other repos one product is built with, such as a
backend and its client, each with its own board and session. It is optional;
absent means there are none. The profile check validates each entry but does
not look the repos or boards up: it runs offline.

```toml
[[related_repos]]
repo = "example-org/client-repo"
board = "example-org#7"
merged_columns = ["In Dev"]
shipped_columns = ["Released"]
half = "client's half"
```

- `repo` (required): the other repo, as `owner/name`; never this repo itself.
- `board` (optional): that repo's project board, as `owner#number`. Absent:
  its blockers are read as today.
- `merged_columns` (optional): that board's columns meaning the change is
  merged to its base branch, not that it is in production. Absent: the same
  names as this profile's `stages` columns.
- `shipped_columns` (optional): that board's columns meaning the change is in
  production; a card in one also counts as merged. A `**Blocked by:**` ref
  marked `(shipped)` waits for one of them.
  Absent: only closing the issue as completed counts as shipped. On this
  repo's own board the same wait uses the columns of `stages` whose
  `environment` has the `production` role.
- `half` (optional): the phrase a spec here uses for the part of a change
  built in that repo.

Read by: `tracker.py` reads `board`, `merged_columns` and `shipped_columns` for blocker states; `/gogogo:status` and auto-dev's close report group waits by repo; `/gogogo:spec` and `spec_lint.py` read `half`.

### Release

A repo adopts the release standard by having a `[release]` table: each
production deploy is then tagged `deploy-<build>` and versioned
`<major>.0.<build>`, the build being the commit count. `release.major` is set
by a person and never raised automatically. The standard, and where a deploy
calls `release.py tag`, is `references/versioning.md`.

```toml
[release]
major = 1
```

### Two-licence changes

`hard_stops.two_licence` lists changes where approving the design and approving
its application to a shared environment are separate questions. Each entry has
`change`, `apply`, and optionally `procedure` (a section of this profile).

```toml
[[hard_stops.two_licence]]
change = "migration"
apply = "migrate on the dev DB"
procedure = "Applying a migration to dev"
```

### Auto-test

`/gogogo:auto-test` tests the cards in one column: the `column` of the one
stage whose `environment` is `verify.human`. That environment needs a `url`
(where the tests run) and `writes` (the whole of what a test may write there).
The `[auto_test]` table says what each outcome does:

```toml
[auto_test]
pass_column = "Done"
fail_column = "Backlog"
fail_label = "test fail"
human_label = "test needs human"
pass_closes = true
```

The table is the opt-in. A profile without it is not checked for `auto-test`
when `profile_check.py` runs with no `--for`, and `/gogogo:setup` reports it
as not set up rather than as a failure. A profile with it also needs a
`## Test data` section (below). The `[auto_test]` table and `## Test data` also
opt a repo into `/gogogo:guided-review`, which reads `environments[].writes`
for the environment it walks.

### Sentry

`/gogogo:sentry-debug` debugs and reports on a repo's Sentry errors through the
Sentry MCP, read-only. The `[sentry]` table holds the values it needs:

```toml
[sentry]
org = "my-org"
region_url = "https://sentry.io"
projects = ["my-project"]
release_format = "the full commit SHA"
report_dir = "reports"                 # optional; absent means the skill asks
evidence_command = "make evidence"     # optional
```

The table is the opt-in, as `[auto_test]` is: a profile without it is not
checked for `sentry-debug` when `profile_check.py` runs with no `--for`. A
profile with it also needs a `## Sentry` section (below).

### Docs

`/gogogo:docs` audits a repo's docs against its code, and updates the docs a
shipped issue touched. The optional `[docs]` table says where they are:

```toml
[docs]
dir = "docs"              # absent: docs/, plus README.md at the root
index = "docs/README.md"  # absent: no check that the index links every doc
public = "docs/public"    # absent: no check for internal detail in public docs
nav = "docs/public/SUMMARY.md"  # absent: no menu check; needs public
tags = "docs/public/tags.yml"   # absent: no tag check; needs public
```

Each key, when present, names a path from the repo root and may not be empty.
The table is not an opt-in: a profile without it still passes `--for docs`, and
the skill uses the defaults. `/gogogo:setup` offers to write it from what it
finds.

**Public docs are for outsiders**: people using the product or adopting the
repo. They hold no host names, infrastructure or credentials, which is what
`docs_check.py`'s `public` check looks for. A doc written for both outsiders
and the people working in the repo is split in two, one under `public`.

**The menu** (`nav`) is a Markdown list of relative links, read from the menu's
own folder, the `SUMMARY.md` form the mkdocs literate-nav plugin reads. Section
lines without a link and nested lists are fine; a name with a space is written
`%20`. Any other menu file is refused, never half-read. The check refuses a
public page the menu leaves out or lists twice, an entry whose page is gone,
and a first entry that is not the public folder's `README.md` or `index.md`.

```markdown
- [Home](README.md)
- Guides
    - [Getting started](getting-started.md)
    - [Using the API](using%20the%20api.md)
```

**The tags file** (`tags`) is two top-level keys: `vocabulary`, the allowed
tags, and `pages`, each page's tags, by path from the public folder. Comment
and blank lines are skipped; any other line is refused, naming it. The check
refuses a tag not in the vocabulary and a page that does not exist.

```yaml
vocabulary:
  api: Using the API
  setup: Installing and configuring
pages:
  getting-started.md: [setup]
  using the api.md: [api, setup]
```

**A link that leaves the public folder** (`public-link`) is refused too, even
when it resolves: the published site has only the public folder.

**Checking public docs before merge.** No shared skill runs these checks
before a merge; a repo adds them to its own merge checks. Copy
`docs_check.py` and `profile_check.py`, which it imports, from one gogogo
commit into the repo (as `references/stage-sync.md` § Vendoring copies
scripts), then add a `gates.when` entry for the public folder, and the same
command to the repo's CI:

```toml
[gates]
when = { "docs/public/**" = ["python3 tools/gogogo/docs_check.py --public"] }
```

`--public` reads only the public folder, and runs only its checks (`public`,
`nav`, `public-link`, `tags`), so an internal doc never blocks the merge.
`${CLAUDE_PLUGIN_ROOT}` is not filled in inside a profile, which is why the
command names the repo's own copy.

**Docs that must change with code** are a `gates.when` entry too: the path that
changes, and the command that regenerates or checks its doc. For example, a
diagram regenerated from the models:

```toml
[gates]
when = { "app/models/**" = ["python3 tools/diagrams.py --check docs/models.md"] }
```

### Roadmap

`roadmap.file` is read only by `/gogogo:roadmap`, which keeps a roadmap
document's state marks in step with the board. That skill also needs
`tracker.kind = "github-project"` and `tracker.tool = "shared"`: it reads
columns through the plugin's own `tracker.py`, in-process. It needs
`tracker.ready_marker` when the document's legend uses `ready label`. What each
mark means lives in the document's own legend (its `Covers` column), not in the
profile. Unset, the repo has no roadmap document and the skill stops.

```toml
[roadmap]
file = "docs/roadmap.md"
```

### Review

`review.coverage` sets how wide a net the first review round of
`/gogogo:dev` §5 casts. `precise` reports only what it is sure of; `broad`
(the default) also reports what it judges likely; `exhaustive` reports
everything it can find, uncertain findings included. Only the first round,
which reviews the whole change, uses it: every correction round reviews only
what the previous round changed, at `precise`. Which findings are then
applied does not depend on the setting; §5 decides that. What a repo treats as
serious (its own rules a review must hold the change to) belongs in its
`CLAUDE.md`, not here.

`review.attempts` sets how many attempts a review finding gets before the
issue stops for a person (`/gogogo:dev` §5 rule 3). Absent means 3. An issue
authorised `review=until-clean` has no limit, and an `/gogogo:auto-dev` run
started with `--attempts <n>` uses `n` for every issue it takes.

```toml
[review]
coverage = "broad"
attempts = 3
```

### Several builders

`auto_dev.builders` sets how many issues an unattended `/gogogo:auto-dev` run
builds at once, from 1 to 8. Absent means 1: one issue after another. With 2 or
more, each issue is built in its own worktree and runs only the tests near its
change; the run combines what is finished, at most six issues, tests that once
and merges each issue on its own
(`skills/auto-dev/references/parallel.md` in this plugin). It needs
`integration.workspace` `worktree`, and `integration.strategy` `merge-script`
or `pr-squash`. Four builders use a plan's limit about as fast as four sessions.

```toml
[integration]
workspace = "worktree"
strategy = "pr-squash"

[auto_dev]
builders = 4
```

### Independence

`independence` says which decisions `/gogogo:spec`, `/gogogo:dev` and
`/gogogo:auto-dev` bring to a person and which they take themselves. There are
three kinds of decision: an **approval** (a Hard Stop item, or applying a
two-licence change), a **product** decision (what a person sees, gets or has
to do) and an **engineering** decision (how it is built, where a later change
could undo it without anyone noticing a difference).

| Level | Claude asks about | Claude decides, and records under *Decided without asking* |
|---|---|---|
| `junior-dev` | approvals, product, engineering | nothing |
| `tech-lead` | approvals, product | engineering |
| `product-owner` | approvals | product, engineering |

Approvals are asked at every level: no level lets a skill approve its own Hard
Stop or apply row. Absent means `junior-dev`. `/gogogo:setup` asks which level a repo wants.
`tech-lead` and `product-owner` are recommended for an Opus-class model at medium
effort or higher. The reasons are in
[`docs/independence-mode.md`](https://github.com/Vorski-Imagineering/gogogo/blob/main/docs/independence-mode.md).

It is a top-level key, so it goes above the profile's first `[table]`:

```toml
independence = "tech-lead"
```

## Sections

| Section | Read by |
|---|---|
| `## Recon traps` | `spec`, `dev` |
| `## Lane constraints` | `spec`, `dev` |
| `## superpowers boundary` | all |
| `## Technology evaluation` | `tech-eval` (optional) |
| `## Wrap-up checks` | `wrap-up` (optional) |
| `## Test data` | `auto-test`, `guided-review` |
| `## Sentry` | `sentry-debug` |

- **Recon traps**: what this codebase hides. The table of traps and the worked
  examples.
- **Lane constraints**: what each test lane can and cannot reach here, and what
  a spec must therefore specify.
- **superpowers boundary**: the three rules that keep tracker work in the
  tracker.
- **Technology evaluation**: this repo's stack facts for `/gogogo:tech-eval`:
  paths to leave out of counts, how to read installed versions, rules about new
  infrastructure, what runs only in production, and worked examples.
- **Wrap-up checks** (optional): what `/gogogo:wrap-up` checks here on top of
  its own list, as a `| Check | How |` table (other repos this one depends on,
  a database a session may have changed, a docs site a push deploys), which of
  them block closing, and where this repo's learnings go.
- **Test data**: what the repo's live environment holds that
  `/gogogo:auto-test` may touch, and what it must never touch. It has six
  `### ` headings, each of which may say "None":
  - **Running build**: how to read the build the environment runs, and the
    git ref it names.
  - **Finding the change**: how this repo links a commit to an issue, before
    the shared fallbacks.
  - **Sandbox and fixtures**: where test data may be created, the fixtures and
    their baseline, and where planned fixtures are listed.
  - **Optional lanes**: lanes beyond the browser, and how preflight decides
    each is READY.
  - **Extra step rules**: exceptions to the default step classes.
  - **Never call**: routes and actions never used, on any lane.
- **Sentry**: what this repo's Sentry signals mean, for `/gogogo:sentry-debug`:
  which events are failures (the tags that mark one), which `info` or
  `warning` events are measurements such as a session denominator, where each
  is captured, and anything the weekly report carries in this repo's own form.

A profile may add more sections (for example a procedure that
`two_licence.procedure` names). Unknown sections are fine; unknown settings
produce a warning, because a typo in a setting name would otherwise be silent.
