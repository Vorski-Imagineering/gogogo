---
name: year-in-code
description: Use when asked how much coding work a repo has seen in a year (or ever) - commits, the lines written that are still there, lines added and removed, languages, who wrote them, pull requests merged, issues closed. Reads git (and gh when it is signed in) only, needs no gogogo profile so it runs in any repository, and writes a Markdown report and a JSON file.
---

# year-in-code: one repository's year of coding work

A year of work is not the same as the size of the code today. This reports
both sides of it from git: the lines written that year and **still there**, the
lines **added and removed** (every rewrite counts again), how active the year
was, who wrote it, and what was delivered. It reads only: it writes nothing to
the repo, a board or a tracker.

It needs no profile and no setup. **Do not run the profile check** (the one every other gogogo skill starts with): the repo
may never have used gogogo.

## Run it

From the repository, for the year the person asked about (this year when they
did not say):

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/year_in_code.py" \
  --repo "$(git rev-parse --show-toplevel)" --year <YYYY> \
  --markdown <report.md> --json <report.json>
```

- `--year all` counts every date, not one year.
- `--no-gh` skips pull requests and issues. Without it the script asks `gh`;
  when `gh` is missing or not signed in the report says "not available" for
  those two lines and everything else still prints.
- With neither `--markdown` nor `--json` it prints the JSON.
- Write the reports somewhere outside the repo (a scratch folder) unless the
  person names a place. Never add them to the repo unasked.

Then give the person the **Highlights** block and the by-month table as they
are, and offer the rest. Say plainly what each number is (next section); add
no verdict and no comparison between people.

## What each number is

| Number | What it counts | What it does not tell you |
|---|---|---|
| **Lines that survive** | non-blank lines on the default branch's tip that `git blame` dates in the year | work that was rewritten or deleted before the tip |
| **Lines added / removed** | what the year's commits changed, by `git log --numstat` | effort: it overstates, a rewrite counts twice |
| **Commits, active days, streak** | non-merge commits by author date, UTC | size or difficulty of the work |
| **Pull requests, issues** | merged pull requests and issues closed as completed, by date (`gh`) | anything done off GitHub |
| **Tags** | tags made in the year (annotated by tag date) | whether each was a release |
| **AI marker** | commits whose message carries an AI co-author trailer | who typed the code: it marks the commit only |

The branch is `origin/HEAD`; without it `main` or `master`; without those, the
one checked out. Commits in the year on other branches are listed on their own
line and never counted. People are merged through the repo's `.mailmap`; bots
are marked. The report holds names, never email addresses.

## Limits to say when they matter

Lines added and removed ignore the long-line and duplicate rules, so they run
high on repos with bulk saved files; the surviving lines are the size to quote.
Pull requests and issues are "not available" when `gh` is off or returns 1,000
or more. A shallow clone is refused. The commits "not on the branch" include
squash-merged work. Details: `docs/year-in-code.md`.

## What is left out

Counted: files with a code extension, as of the branch tip. Left out, and
listed with their size under **Left out**: dependency and build folders,
minified, generated and type-declaration files, binary files, files whose
lines average over 300 characters, a file whose identical copy is already
counted, and saved web pages and their assets under folders such as
`research/`, `scraped/` or `saved/`. Documentation, data and other non-code
files are not counted at all.

A repo can leave out more with a `.year-in-code-ignore` file at its root: one
glob per line, matched against the whole path (`data/*`), `#` for a comment. The skill never writes it. When the report
shows something that is not the person's own work, suggest the lines and let
them add the file.

## Many repositories

The JSON is the same for every repo (`schema: 1`), so a folder of repos can run
the script on each and add the results up. Each `survive` row carries the blob
id of its file, so the same file in two clones is counted once.
