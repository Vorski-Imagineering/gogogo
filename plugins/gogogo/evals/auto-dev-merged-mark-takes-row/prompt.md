---
tags: [auto-dev]
max_turns: 12
allowed_tools: [Skill, Read, Glob, Grep]
---

We use the gogogo auto-dev process here, in triage-only mode, on a repo whose base branch is main and whose issues live in example-org/app. Issue 11 is in the queue with the ready label and no open decision. Its body's Context has the line `**Blocked by:** #20 (merged: #340)`. Its only `blocked_by` entry in the board read is `{"number": 20, "repo": "example-org/app", "state": "OPEN", "column": "In progress", "blocker_state": "open", "shipped": false}`. Issue 20 is a tracking issue that stays open. Reading pull request 340 against main prints `MERGED`. What does triage say about issue 11? Answer in two or three sentences, in the process's own terms, change nothing, and end with the exact line the run's triage prints for it.
