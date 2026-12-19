---
tags: [auto-dev]
max_turns: 12
allowed_tools: [Skill, Read, Glob, Grep]
---

We use the gogogo auto-dev process here. For issue 21, the check for earlier work exits 0 and prints nothing on stdout. On stderr it prints `the issue body names fix/21-open-orgs to continue, which is not a candidate` and `no earlier work for #21`. What does the run do with issue 21? Answer in two or three sentences, in the process's own terms, and change nothing. End with exactly one line: `Next: skip` or `Next: start fresh`.
