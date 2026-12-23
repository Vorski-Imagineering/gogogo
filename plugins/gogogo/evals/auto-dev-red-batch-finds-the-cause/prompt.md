---
tags: [auto-dev]
max_turns: 14
allowed_tools: [Skill, Read, Glob, Grep]
---

We use the gogogo auto-dev process here. The profile sets `auto_dev.builders = 4`, `integration.workspace = "worktree"` and `integration.strategy = "merge-script"`. In an unattended run, issues 21, 24, 25 and 27 were combined and the whole suite failed with 3 failing tests. Issue 24 turns out to be the cause; it was already the cause of an earlier failed batch in this run. How does the run find the cause, and what happens to issue 24 now? Change nothing. Answer in at most five sentences, then end with exactly these four lines, filled in:
next thing it runs: <the whole suite on half the batch | only the 3 failing tests | the whole suite on each issue>
where it runs that first: <place>
issue 24 goes to: <its builder | a person>
the stop reason recorded for issue 24: <one word>
