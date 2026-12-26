# Year in code

`/gogogo:year-in-code` reports one repository's coding work for a year, from
git alone (and `gh` for pull requests and issues): how many lines written that
year are still there, how many were added and removed, how active the year was,
who wrote it, and what was delivered. It reads only, needs no gogogo profile,
and works in any repository.

## Use it

In the repo, ask "how much coding work did we do in 2026?" or run the script:

```bash
python3 plugins/gogogo/scripts/year_in_code.py --year 2026 --markdown report.md --json report.json
```

`--year all` counts every date. `--no-gh` skips pull requests and issues; when
`gh` is not signed in the report says so and prints the rest. A repo leaves out
more with a `.year-in-code-ignore` file (one glob per line).

The Markdown report has Highlights, by month, by language, people, delivered and
what was left out. The JSON has the same numbers in a fixed shape (`schema: 1`)
for adding several repos together.

## What the numbers mean

- **Lines that survive** is the headline: lines `git blame` dates in the year,
  still on the default branch. Rewritten and deleted code is not in it.
- **Lines added and removed** counts every change the year's commits made. A
  rewrite counts twice, so it overstates the work.
- **First commit** appears when a commit without a parent brings in 3,000 lines
  of code or more, which may be code from an earlier repo. The totals include
  those lines; the line shows them without it. Lines changed since that commit
  are counted as written since.
- **The AI marker** counts commits carrying a co-author trailer for Claude,
  Codex, Copilot or Cursor. It marks the commit, not who typed the code.
- **Left out**, with sizes: dependencies, build output, minified, generated and
  binary files, duplicates, and saved web pages.

## What it cannot tell you

- **Lines added and removed** apply only the folder and file-name rules, not the
  long-line, binary or duplicate rules, so bulk saved or minified files inflate
  them. Trust the surviving lines for size.
- **Not on the branch** counts commits on local branches and on `origin`'s
  branches that the default branch lacks. Work merged by squash still shows
  there, so read it as an upper bound.
- **Pull requests and issues** come from `gh`, and stop at 1,000 of each. When
  `gh` returns that many the report says "not available" rather than a low
  number. Issues closed as not planned or as duplicates are not counted.
- **A shallow clone** is refused: its history is cut off, so every line would
  be dated to the cut.
- A file that `git blame` cannot read counts as zero lines. A line from a
  commit with no non-merge commit by its author in the year (a conflict fix,
  say) counts in the totals but in no person's row.
- **Files shared with another repo.** Adding two repos' Markdown reports
  together counts the files they share twice. The JSON's blob ids avoid that.
- The ignore file matches each glob against the whole path from the root
  (`data/*`, not `data/`).
- One `git blame` runs per file, so a repo of tens of thousands of files takes
  minutes.

## Why it is built this way

A count of the code that exists today answers a different question from the
work done in a year, and the usual line counters cannot say who wrote a line or
when. Blame can, so the headline comes from blame and the churn figure is kept
beside it with its limit stated. Saved web pages committed in bulk once made a
repo look ten times larger than the code in it, so they are excluded by folder
and listed rather than dropped. Because the report is for looking back, it never
ranks people and states the AI marker as a marker.

Several repos can be combined: each `survive` row in the JSON carries its
file's blob id, so a file cloned into two repos is counted once.
