---
tags: [auto-dev]
max_turns: 14
allowed_tools: [Skill, Read, Glob, Grep]
---

We use the gogogo auto-dev process here. The profile sets `auto_dev.builders = 4`, `integration.base = "main"`, `integration.workspace = "worktree"` and `integration.strategy = "merge-script"`. In an unattended run no suite is running. Issue 21 (branch fix/21-a) and issue 24 (branch fix/24-b) are built and reviewed; their builders ran only focused tests. Issues 25 and 27 are still being built and should be ready in about 15 minutes. What does the run do now about landing? Change nothing. Answer in at most four sentences, then end with exactly these three lines, filled in:
first command it runs, in full: <command line>
waits for 25 and 27 first: <yes|no>
most issues one batch may hold: <number>
