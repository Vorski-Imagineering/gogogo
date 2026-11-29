# The run log

`scripts/run_log.py` writes a timed log of a run on the machine that runs it,
so "what is the run doing now" and "where did the time go" can be read after or
during a run. It is local: one file per run under the repo's git folder,
`<git-common-dir>/gogogo/runs/<run id>.jsonl`, shared by every worktree of the
repo and never committed. It adds no setting; it is always on.

## What each skill logs

- **`/gogogo:auto-dev`.** `start --kind auto-dev --queue <tracker.queue> --count <k>`
  once preflight has passed; keep the run id it prints in `<scratch>/run-id`.
  Then `begin` and `end` around triage (§2) and branch (§3); per issue around
  `locate`, `build`, `spec_check`, `review` (one span per round, with `--round`,
  and `--applied` and `--declined` on its `end`), `verify`, `gates` (§5),
  `push`, `ci` and `merge` (§6), and `card_move` (§7). `mark --issue <n> --event
  merged|stopped|skipped` after each outcome (§8) and `close` at §9.
- **`/gogogo:dev` run alone.** `start --kind dev` first, then the same steps
  for its one issue, `mark` for its outcome after the hand-back (§8) (`merged`
  when it merged, `stopped` when it did not, whoever has the card now), and
  `close` on every exit, a stop at triage included, so `/gogogo:status` stops
  showing it as running.
- **A test run or a gate.** `suite_full` and `suite_focused` go through `wrap`,
  which times the command and returns its exit status:
  `run_log.py wrap --run <id> --phase suite_full --issue <n> --scope full -- <command>`.
  `wrap` never pipes or filters the command's output.
- **A background job or a subagent** (a review, a spec-check reader, a long
  suite) is started with `begin --job <label>` and ended when it is read back.

## Rules

- The phases are exactly: `preflight`, `triage`, `branch`, `locate`, `build`,
  `suite_focused`, `suite_full`, `spec_check`, `review`, `verify`, `gates`,
  `push`, `ci`, `merge`, `card_move`.
- No title, path, comment or other free text goes in an argument: the log holds
  numbers, phase names, times and short hashes only.
- A log failure never stops a run. A command that prints `run_log: not written:`
  is said once in the next report, and the run goes on. `wrap` runs its command
  whatever happens to the log.
- Read it: `run_log.py now` (what the newest run is doing), `run_log.py summary`
  (seconds per phase per issue, repeat suite runs on an unchanged commit).
