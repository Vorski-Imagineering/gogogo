# The run log

`scripts/run_log.py` keeps a timed record of a run on the machine that runs it,
so "what is the run doing now" and "where did the time go" can be read during a
run or after it. It adds no setting; it is always on.

## What each skill logs

Three things, and nothing per step:

- **The start.** `/gogogo:auto-dev`:
  `run_log.py start --kind auto-dev --queue <tracker.queue> --count <k>` once
  preflight has passed. `/gogogo:dev` run alone: `run_log.py start --kind dev`
  first. Keep the run id it prints in `<scratch>/run-id`.
- **Each issue's outcome**, as soon as it is known (§8):
  `run_log.py mark --run <id> --issue <n> --event merged|stopped|skipped`. A
  `/gogogo:dev` run marks `merged` when it merged and `stopped` when it did
  not, whoever has the card now.
- **The end.** `run_log.py close --run <id>`, at §9 or, for `/gogogo:dev`, on
  every exit, a stop at triage included. It prints one line saying how many
  steps were read; that line goes in the run's report as printed.

## Where step times come from

No agent logs a step. `close`, `summary`, `now` and the next run's `start` read
the times of test runs, reviews, spec checks, gates, pushes, CI waits, merges
and card moves from the session files Claude Code keeps on this machine
(`scripts/run_steps.py`). Do not time a step by hand, and do not change how a
command is run for the log's sake. A command detached in the shell (`nohup`,
`setsid`, a trailing `&`) is listed as a step without an end, because the
session files do not show when it finished. Long jobs are started with the shell
tool's background option instead, whose end is recorded
(`skills/auto-dev/SKILL.md`, *Claude-specific*).

## Rules

- The log holds numbers, phase names, times, session ids and short hashes only:
  no title, path, comment or command.
- It lives under the repo's git folder, `<git-common-dir>/gogogo/runs/`, shared
  by every worktree and never committed: `<run id>.jsonl` for what the run
  logged and `<run id>.steps.json` for the steps read.
- A log failure never stops a run. A command that prints `run_log: not written:`
  or `run_log: steps not read:` is said once in the next report, and the run
  goes on.
- Read it: `run_log.py now` (what the newest run is doing), `run_log.py summary`
  (seconds per phase per issue, and full test suites per merged issue).
