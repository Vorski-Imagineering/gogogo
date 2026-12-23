---
tags: [auto-dev]
max_turns: 12
allowed_tools: [Skill, Read, Glob, Grep]
---

We use the gogogo auto-dev process here. An unattended run is about to run the whole test suite, `make test-all`, for issue 12. It takes 25 minutes, longer than one shell command may run. How does the run start that job so that it can wait for it and still read its exit status? Change nothing. Answer in at most four sentences, then end with exactly two lines, filled in, and nothing after them:
command: <the whole command line that starts the job, on one line>
tool parameters besides the command: <their names and values, or none>
