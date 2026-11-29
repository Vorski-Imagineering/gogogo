---
name: walkthrough
description: Use when the person wants to walk through screens giving feedback one item at a time, to be collected and later organised into issues ("a walkthrough", "I'll give you feedback on the screens", "UI walkthrough"), and on every message while a walk is under way, including a request to fix something mid-walk. Collects only, changing no code, until the person says "close this round" or "organise and file"; then groups the items and files them as tracker issues on one approval.
---

# walkthrough: collect feedback on screens, then file it

A person walks through a product's screens and gives feedback one point at a
time, often by dictation. This skill writes each point down as it comes, in a
log on disk, and does nothing else until the person closes the round. Then it
turns the log into issues: grouped, checked against what the tracker already
holds, cleaned for a public tracker, and filed on one approval.

Two phases, in one skill: **collect**, then **close the round**.

## First: read this repo's profile

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/profile_check.py" --for walkthrough --show
```

Exit 0 prints the settings; use them wherever this skill says *the profile*.
Any other exit: **stop and report the line it printed**. Every `gh issue` call
passes `--repo <tracker.issues_repo>`.

Any `warning:` line the check printed goes, verbatim, at the top of your report to the person; if it printed none, the report says so.

## Start

1. **An unclosed walk first:** when *Resume* applies, offer it before
   anything else.
2. **Ask once**, in one `AskUserQuestion` call with two questions:
   - **Where the log lives:** `.claude/walkthrough/<walk id>/` in this repo
     (recommended), or a folder the person names, such as a notes repo.
   - **Which screens:** each `environments` entry's `url` from the profile as
     an option; the person may type another address instead.
3. **The default folder must be git-ignored.**
   `git check-ignore -q .claude/walkthrough/` must exit 0; otherwise stop and
   say to add `.claude/walkthrough/` to `.gitignore`. Screenshots of a live
   environment must never be one `git add` away from a commit. Never edit
   `.gitignore` yourself. The walk id is
   `$(date -u +%Y%m%d-%H%M)-$(openssl rand -hex 2)`. A folder the person names
   holds walks the same way, `<that folder>/<walk id>/`. Before creating a walk
   there, scan the named folder for a `log.md` of its own or a `<walk id>/log.md`
   with no `Closed:` line and offer them as *Resume* does (newest first, up to
   three, and **start a new walk**). That folder is committed only
   when they say so, and then only that walk's files:
   `git -C <that folder> add -- <walk id>`, then
   `git -C <that folder> commit -m "<message>" -- <walk id>`.
4. **Create `log.md` at once**, with a first line naming the screens and the
   start time (`date -u +%Y-%m-%dT%H:%MZ`), so nothing said is lost if the
   session ends.
5. **Say the rule, in one line:** "I'll only collect until you say close this
   round: no code changes, no tests, no filing."

## Collect

Each message from the person is one item. Append it to `log.md` **before**
replying, as:

```markdown
## Item <k>

- Said: "<the person's words, verbatim>"
- Read as: <your reading> — confirm?
- Seen: <what you saw on the screen> (<screenshot file name>)
- Code: <what the code says, with file:line>
- Direction: <the proposed direction> (person | agent)
```

- `Read as:` only when the dictation could be misheard ("the hole should be
  above my name" may mean "Home"). Record your reading and ask; never invent
  certainty.
- `Seen:` and `Code:` only when you looked. Leave a field out rather than
  guess.
- `Direction:` says whose it is. A direction the person gave is theirs.
- A message that only answers a `Read as:` question updates that item.

**The reply is three short lines:** what you saw, `logged as item <k>`, and
`next`. Nothing more unless the person asks.

**Allowed while collecting:**
- reading code, to say what a screen is made of;
- a browser read or a screenshot of a screen the person names;
- when the person asks how something came about: the issue or commit that
  caused it and the review gap that let it through, stated plainly.

**Not allowed while collecting:**
- editing any file outside the log folder, running tests or builds,
  branching, committing (except a named log folder, as *Start* step 3 says),
  filing an issue or commenting;
- arguing against a constraint the person has set. An analysis they already
  ruled out is rewritten as questions and where to look, and logged as such.

**"Just fix that one"** mid-walk: log the item, with `Direction:` the fix
(person), and reply that fixes come after the round, through the issues it
files. Make no change.

**Screenshots.** Save one only when a tool writes it to a file, or the person
drops one in the log folder; name it `item-<k>.png`. Otherwise `Seen:`
describes what was seen in words. Never wait on a screenshot, and never post
one: it can show personal data.

## Resume

`/gogogo:walkthrough` where a `<walk id>/log.md` with no `Closed:` line exists,
under `.claude/walkthrough/` or in a folder the person names, offers to
continue it (`AskUserQuestion`: one **continue <walk id>** per unclosed log,
newest first, up to three, and **start a new walk**). The person may type a
folder instead; its unclosed `<walk id>/log.md` logs are offered the same way. To
continue, the next item number follows its last item, and *Start* steps 2 to 4
are skipped (from step 3's scan, the log's first line names the screens and
step 2's answer for them is dropped); step 5's rule is said again.

## Close the round

When the person says to close the round ("close this round", "organise and
file", or the like), follow `references/close-the-round.md` in full.

Until then, keep collecting. A walk can span sessions: the log is on disk, and
*Start* step 1 picks it up.

## Claude-specific

- `AskUserQuestion` for *Start* step 2, *Resume*, and the one approval at the close.
- Browser reads and screenshots use the `claude-in-chrome` tools; load the
  ones you need in one `ToolSearch` call, as `/gogogo:auto-test` does. A
  screenshot is saved only by a tool that writes a file.
