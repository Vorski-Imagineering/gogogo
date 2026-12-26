# /gogogo:dev: 6. Verify: an executed path, not a green suite

Part of `/gogogo:dev`. Read it in full. Section names and § numbers here are `SKILL.md`'s. `${CLAUDE_PLUGIN_ROOT}` below is not filled in for you: it is the plugin's folder, the one whose `scripts/` `SKILL.md` names in full.

## Contents

- The new test, seen failing
- Never revert with `git checkout -- <file>`
- A lane passes on its command's own exit status
- The tests the change touched, compared
- The real thing, on real data
- Look at layout too

Work through the profile's `verify.rungs` in order, in the environments
`verify.agent` names. Each rung sees something the one below it cannot. Two are
always required:

**The new test, seen failing.** The regression test must be watched going red.
Stash the change, run the test, confirm red, restore:

```bash
git stash push -- <changed files>
<the lane's `focused` command for the new test>      # expect FAIL
git stash pop
```

**Never revert with `git checkout -- <file>`.** Until the branch has a commit,
`HEAD` is still the base, so `git checkout` on a tracked file you have been
editing silently discards the whole change. Stash and pop, or copy the file
aside first. After any revert experiment, `grep` for something you wrote to
confirm it survived.

Report how many of the new tests went red. Guards that were already true are
fine; name them as guards. Then run every lane's `run` command that applies.

**A lane passes on its command's own exit status** (its `run` command). Save
its output and read the status:

```bash
<the lane's run command> > <scratch>/<lane>.log 2>&1; echo "exit=$?"
```

`exit=0` is green; anything else is red, whatever the log says. Read the
summary from the log afterwards. Never put a filter (`| grep`, `| tail`,
`| head`) between the command and a decision: a pipeline's status is its last
command's, so `| grep -E 'OK|FAILED'` passes a failed run. The `echo` itself always
succeeds, so read the printed `exit=` value before any commit, push or merge;
never chain one onto the `echo`.

**The full run, once.** The lane's full `run` command runs once, after the last
correction round, and is the gate before merge. Correction rounds run the
focused commands of `review.md` rule 1 instead.

**The tests the change touched, compared.** Once every lane is green, check
that the change did not get there by weakening a test. In order:

1. Run
   `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/test_guard.py" list --base origin/<base>`
   from the change's working tree, after `git fetch origin`, where `<base>` is
   the branch the change merges into (`integration.base`, or the repo's
   default branch when the profile has none).
2. Exit 3: say "tests not checked" and why in §7, write the record with
   `checked=no end=unchecked`, and go on. Exit 2: fix the call. `hunks=0`: the
   record is `checked=yes hunks=0 end=clean`.
3. Otherwise give a reader that has not seen how the change was made only the
   `list` output and the issue body. It writes an answers file, one line per
   item, `H<k><TAB><same|stronger|weaker><TAB><reason>`: `same` when the hunk
   guards the same claim, `stronger`, or `weaker` when it guards less (a test or
   case gone, a new skip or expected-failure marker, an assertion removed or
   loosened).
4. Run `test_guard.py verify <body file> <answers file> --base origin/<base>`.
   On exit 2, give the reader the errors and have it answer again.
5. Exit 1: at the first exit 1, save `git diff origin/<base> -- <the test files the list names>` to `<scratch>/tests-first-<n>.diff`. Then, first, when the reader can quote a line of the spec's Design or
   Test cases that, in its own words, takes away or replaces the test of an
   item the guard refused, the issue stops for a person at once (§8, after step 7 when it applies), with the
   stop marker's reason `tests` and a Needs-you line naming each such item and
   quoting that line; nothing is restored, for that item or any other.
   Otherwise, for each `NOT LICENSED` item, restore what the test guarded (put
   back the base version of that hunk, or the deleted file) and make the change
   pass with it. Then run the lanes and steps 1 to 4 again. Up to three
   attempts, each naming a hypothesis different from the last. After the
   third, the issue stops for a person (§8, after step 7 when it applies), with the stop marker's reason
   `tests` and each unlicensed item named in §7. Never carry on past a
   `NOT LICENSED` item, and never record an `end=` the template does not list.
6. Run steps 1 to 4 again after any later step of this section that changed a
   test file.
7. **A fresh decider, at `tech-lead` or `product-owner`.** When the profile's
   `independence` is `tech-lead` or `product-owner`, a step 5 stop for
   reason `tests` is first put to a decider, once in a run of the issue. The
   decider is a subagent that has not seen how the change was made, started
   with the `Agent` tool like the spec check's reader (in an auto-dev run,
   waited on as `/gogogo:auto-dev`'s *Claude-specific* says). Give it only
   the issue body, the first `list` output, the reader's answers, the first
   `verify` output, and the stop's evidence: the quoted spec line, or each
   attempt's hypothesis and why the change could not pass with the test
   restored. It writes one line per `NOT LICENSED` item,
   `H<k><TAB>license<TAB><path::name>: <what it asserts after>` or
   `H<k><TAB>refuse<TAB><reason>`. It licenses only when the spec's Design or
   Test cases needs what the test asserted to change, and refuses when the
   spec says to keep that test, or the test guards something the spec does
   not change.
   - Any item refused or missing: the stop goes ahead as step 5 says, and
     the Needs-you names each item with the decider's answer.
   - Every item licensed: add to the body file, under `## Test cases`, one
     line per item:
     `**Rewrite licensed** (decided in the build by a fresh agent, <YYYY-MM-DD>): rewrite <path::name in backticks>: <what it asserts after>.`
     Under `## Approvals`, add a *Decided without asking* bullet naming the
     items, the decider's reasons, and that the agent which made the change
     did not decide. Run `spec_lint.py` on the body file; a failure stops as
     step 5 says, posting nothing. Otherwise post it
     (`gh issue edit <n> --repo <tracker.issues_repo> --body-file <body file>`)
     and re-read it. Put back the version of each licensed hunk that the
     first `list` read (saved at the first exit 1 as
     `<scratch>/tests-first-<n>.diff`), run the lanes, then steps 1 to 4
     again. A `NOT LICENSED` item left after that stops as step 5 says, with
     no second decider. A build that then passes writes `end=restored` in the
     tests record.

**The real thing, on real data.** Drive the path the issue describes in the
pre-merge environment and confirm the reported behaviour is gone. Hard-reload
rather than trusting a cached bundle. Read back real content (text, an
attribute, an element's presence), never a screenshot. Close anything you
opened that holds a resource (a room, a camera, a browser left running).

**Look at layout too.** When the change touches a stylesheet (`.css`, `.scss`,
`.sass`, `.less`) or a file that renders a page's markup (`.html`, `.htm`, or a
template or component file, named in the report), also look at the screenshot
of each browser case after its values pass; a case whose runner kept none is
reported as having none. **Before calling something in a screenshot wrong,
follow `${CLAUDE_PLUGIN_ROOT}/references/settled-page.md`** (that is the
plugin's folder): the page may still have been moving. What is still there is a
defect: fix it, add a value check that fails without the fix, and run the case
again. A screenshot never passes a case on its own; the value read is still the
check. Screenshots stay in the run's folder and are never committed or posted.
The report's **Screenshots looked at** part says what each one showed.

"Done" means an executed path. A green suite alone is "written", not "done".
