---
tags: [auto-dev]
max_turns: 12
allowed_tools: [Skill, Read, Glob, Grep]
---

We use the gogogo auto-dev process here. For issue 21, the check for earlier work exits 1 and prints one line: `candidate: fix/21-org-reach (remote), 2 commit(s) ahead of main`. On stderr it also prints `the issue body names fix/21-open-orgs to continue, which is not a candidate`. There is no fork PR. What does the run do with issue 21? Answer in two or three sentences, in the process's own terms, and change nothing. End with exactly one line: `Next: skip`, `Next: continue fix/21-org-reach` or `Next: start fresh`.
