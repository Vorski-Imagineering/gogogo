# Recon: finding the blocker, and what to distrust

Reference for `## Context`. Recon ends by listing the traps you found. A spec
whose Context contains no traps usually means nobody looked.

This file holds the method. What this particular codebase hides is in the
profile's `## Recon traps`; read both.

## Contents

- Hunt for data already on the wire before proposing new state
- Distrust what looks live
- Hunt non-atomic transitions
- Correct the ticket where it is wrong
- Trace each requirement
- Tests a Design reverses

## Hunt for data already on the wire before proposing new state

Highest-leverage step, most skipped, because the ticket's framing points
elsewhere. Grep for the **field**, not the feature. Ask: what does the system
already store, send or render that is *implied* by the thing I want to show?

A feature that looks like it needs new shared state often collapses to one
derived predicate over values that are already written and already read
everywhere. When it does, a change that would have been a Hard Stop becomes one
that needs no approval at all.

Check the repo's placement rule (`design.placement_rule` in the profile) before
proposing where new state lives. Proposing it in the wrong layer or folder is
itself a trap: it either duplicates something the right place already has, or
it breaks the direction dependencies are allowed to point.

The reverse is also worth stating: if you *cannot* find it, say so explicitly.
"Every Hard Stop item is no" is a real finding, and it is what tells the
implementing agent not to stop and ask.

## Distrust what looks live

General shapes. The profile's table has this codebase's own instances and the
check for each.

| Trap | How it bites |
|---|---|
| **Dead code that looks like the path** | You spec against a file or view that nothing routes to or imports. |
| **Validation that exists on one side only** | The spec claims "the server rejects X" when only the client does. Read the enforcing layer before any "enforced" claim. |
| **A value that looks like code but is data** | The label the reporter quotes is user-editable content, and no string in the tree matches it. |
| **A write that silently overwrites** | A blind write to a shared record destroys someone else's. Find who else writes the same place. |
| **A reader with no writer, or a writer with no reader** | Removing one half orphans the other. |

## Hunt non-atomic transitions

Any place two writes represent one logical change is a visible transient and a
flaky test. Found ones need a **decided mitigation that is an input to the
logic under test**, so a test covers it. A comment saying "watch out" is not a
mitigation.

Two common shapes:

- **Two writes for one edit.** A reader between them sees a half-applied
  change. Mitigation: make it one write, or one transaction, or give the
  decision an explicit "in between" input.
- **"Write the record, then render the list."** If the list renders before the
  write lands, the user acts on stale emptiness and creates a duplicate.
  Mitigation: render from the same operation that did the write, or carry an
  in-flight flag that suppresses the empty state.

## Correct the ticket where it is wrong

Tickets state wrong details confidently. Reporters describe what they *saw*, in
their own words; the words in the title are rarely the string in the codebase.
Implemented literally, a wrong sentence puts the change on the wrong element.

State the correction in the spec, design the correct behaviour, and say so in
your reply to the user. Do not spec a sentence you know to be wrong, and do not
silently drop it either.

## Trace each requirement

A requirement is something the result must have or do. Before a question
or a Design item rests on one, find its source:

- the person's own words, quoted, with where they said them (the report,
  their comment, this session); or
- an Approvals row.

A sentence an agent wrote into the issue (its *What is there today*, a
filed follow-up, a summary of a wrap-up) is not a source on its own; the
person's words it quotes are. A fact the code forces is not a requirement:
it needs a `file:line`, not a quote.

A requirement with neither source is an inference. Leave it out of the
Design, and list it in `## Context` as `**Not asked for:** <the
inference> (<where it was written>)`. When the design cannot do without
it, it is a product question (`SKILL.md` § *Who decides*): at a level that
asks product questions, ask it with "don't build it" as the first choice;
otherwise decide it as not built, under *Decided without asking*. Never
ask *when* or *how* to build something before anyone has said to build it.

Loose words ("something like files") are quoted as they are; their reading
is a product question in the same way.

## Tests a Design reverses

A Design that changes what existing code does can leave a test asserting the
old behaviour. The build cannot pass that test and cannot weaken it unlicensed,
so it is handed back after the whole build. Find these tests while you write
the spec and name them.

1. For each Design item that changes behaviour, grep the files the profile's
   lanes' `tests` patterns name for every name the changed value goes by: the
   function that reads or writes it, the views or commands that call it, the
   setting or flag key, every constant that holds that key, the message, and
   the column. A test that asserts the old behaviour through a constant
   matches none of the others.
2. Read each hit's assertion. Keep the test only when it asserts the old
   behaviour.
3. Write one `**Rewrite licensed**` line per kept test in `## Test cases`,
   naming it `path::name` (`path::Class::name` for a method). Never a bare
   path: that licenses every hunk in the file. Two exceptions. A test file
   the Design deletes is named by its path alone; the word `delete` licenses
   as `remove` does. A folder the Design
   removes or rewrites whole is one line naming the folder with a trailing
   slash (`<folder>/`), from the repo root, which licenses every test file
   beneath it; never a folder at or above a lane's `tests` pattern (`tests/`
   when the pattern is `tests/*`), which the guard refuses as too wide.
   Put each test in the Hard Stop approval question for that Design; the line
   cites that Approvals row, or row 1 when no Hard Stop is triggered.
   Put no other backticked text on that line: the guard reads every backticked
   token, and a bare path licenses every change to that file. A bare test name
   (no path) licenses only when it is the only changed test with that name, so
   name the path and test whenever it might not be. Describe what it asserts.
4. `test_guard.py` reads licences only from `## Design` and `## Test cases`,
   so a licence in Approvals alone is never read. The build cannot license its
   own rewrite.
5. Say in `## Context` which patterns were searched. List none when none are
   found. A test the search misses still stops the run. A spec that leaves the search to the build ("the build re-runs the search", "if a test exists, the build stops") has not finished it: finish it before posting.
6. **A Design that adds to every page or response.** When a Design item puts
   something where every page, view or response passes (a shared layout or
   template, a wrapper, a hook every request runs), step 1's search finds
   the tests that name the new code, not the tests that will notice it.
   Also search the lanes' `tests` patterns for:
   - checks that a page does **not** contain something, naming what the
     Design adds (its markup, text, class or mark), in the negative form of
     the test framework's assertions; and
   - tests that count or bound the work of a page or request (queries,
     calls, time) on any page the change reaches.
   Name each one found as step 3 says. For a budget, either license its
   rewrite with a bound and its reason ("may rise by at most 1, for the
   lookup the badge makes"), or state in the Design the cost the change
   must stay within. Say in `## Context` which forms were searched; the
   forms this codebase uses belong in the profile's `## Recon traps`.
