---
tags: [human-help]
max_turns: 12
allowed_tools: [Skill, Read, Glob, Grep]
---

We use the gogogo human-help process here. In the Human!Help! column, card #42 was skipped by an auto-dev run with reason=blocked, and has no answer since. The read of the card (`tracker.py show 42`) prints `column: Human!Help!` and `blocked by: #57 (open, Human!Help!)`. The board has one Backlog column, and the spec lint on the card's body ends with `label: apply`. What does the process do with this card on this pass, and what exactly does it post on the issue? Answer in two or three sentences, in the process's own terms, and change nothing. End with the exact marker line it posts.
