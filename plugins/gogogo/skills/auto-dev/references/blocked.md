# /gogogo:auto-dev: 1. Order, and rows blocked by another issue

Part of `/gogogo:auto-dev`. Read it in full. Section names and § numbers here are `SKILL.md`'s. `${CLAUDE_PLUGIN_ROOT}` below is not filled in for you: it is the plugin's folder, the one whose `scripts/` `SKILL.md` names in full.

## Contents

- What each row carries (rule 1)
- Passing a row over, and parking it at the close (rules 2 to 8)
- A blocker the spec waits on only for a named merge (rule 9)

GitHub's issue dependencies ("blocked by", "blocking") say which issue waits
for which. They show on both issues and on the board, and `tracker.py` reads
them in the same board read §1 already makes.

1. **What each row carries.** Every row of §1's `list --json` has a
   `blocked_by` list and a `blocking` list. Each `blocked_by` entry has the
   blocker's `number`, `repo`, `state`, its `column` on this board (null when
   it has no card here) and, for a blocker in a repo the profile's
   `related_repos` lists with a board, `related`: that `board`, its `column`
   there, and an `error` when that board could not be read; its `shipped`
   (true once its change is in production: closed as completed, its card in
   a stage column serving a production environment, or on that related
   board in that entry's `shipped_columns`); and its `blocker_state`:
   - `open`: it still blocks;
   - `merged`: it is closed as completed, or its card is in one of the
     profile's `stages` columns, or, for such a blocker, its card on that
     board is in that entry's `merged_columns` (absent: the profile's
     `stages` columns) or its `shipped_columns`;
   - `dropped`: it closed as not planned or as a duplicate.
2. **Any `open` blocker: pass the row over.** List it as
   `skip (blocked by <ref> (<where>))`, one ref per open blocker, where a
   ref is `#B`, or `owner/repo#B` for another repo, and `<where>` is its
   column on this board, or `<column> on <board>`, `not on <board>` or
   `<board> not readable` for a blocker with `related`, or `not on this board`.
   During the run, post no comment, move no card, write no marker and send
   no `issue_skipped`: the link on the card already says why. Show it in
   triage-only, and in §9's report under *blocked*. Keep the ready label
   until rule 8 hands the row back at the close.
3. **A `dropped` blocker and no `open` one: a skip** with reason `decision`,
   handed back by §2's *Hand back a skip*. Its Needs-you line names the
   blocker and how it closed (not planned, or a duplicate): whether the
   blocked work still stands is a person's question, and one they can answer
   now.
4. **Every blocker `merged`**, or none: the row is taken as any other.
   It goes on to §2, where one more check runs (rule 5).
5. **A blocker the spec waits on until shipped.** Once §2 has read the
   row's body, each ref on its `**Blocked by:**` line marked `(shipped)` is
   matched to its `blocked_by` entry (`#B` is `tracker.issues_repo`,
   `owner/repo#B` compared ignoring case). When that entry's `shipped` is
   false, the row is passed over as rule 2 does, listed
   `skip (blocked by <ref> (until shipped, <where>))`, with `<where>` as in
   rule 2. When the ref has no entry, it is listed
   `skip (blocked by <ref> (until shipped, no blocked-by link))`. No comment,
   no move, no marker and no `issue_skipped` during the run; the ready label is
   kept until rule 8, and rule 7 applies. In a run this rule, not `/gogogo:dev`'s blocked-issue
   question, decides the row.
6. **Order**, when the user gave none: the list's own order, the top of the
   column first, as the board shows it. A row rule 2 passes over is checked
   again under rule 7. Cards the board did not list (`list` names them as
   recovered from the issue side) are taken last, and the run report names
   them in one line: `<n> card(s) the board did not list, taken last: #a, #b`.

   **Open issues in no column.** The shared tool's `list` ends its stderr
   with a line `open issues: <k> read, …`. Put that line, and the issue
   lines under it, at the top of the run report, word for word, from the
   last time this run read §1's list. When it names any, add: "To place
   one, open the issue and set the board and a column under Projects; an
   archived card is restored from the board's archive." The run adds,
   moves, restores, archives and closes nothing for them, sends no
   message, and never stops for them. No such line (a repo's own tool):
   the report says "open issues not checked against the board: this
   repo's board tool does not report them". Triage-only does the same.
7. **Read again each time.** A row passed over as blocked is checked again
   every time §1's list is read in this run, and taken as soon as its
   blockers are out of the way: a blocker merged earlier in the same run
   unblocks it. "Not taken again in the same run" (§4) is about real skips,
   not these. Each read decides from the states it shows, never from what the
   run expects to merge later: a row whose blocker is `open` at this read is
   passed over now, even when that blocker is taken first. Triage-only merges
   nothing, so there every such row is a skip.
8. **Park what is still blocked at the close.** Outside triage-only, before
   §9 sends *run closed*, take each row the run's last list read still
   passes over under rule 2 or rule 5. It is never handed back: nothing in it
   needs a person. Read its card with `<tracker.tool> show <n>` immediately
   before, and decide from its `blocked by: <ref> (<state>, <place>)` lines
   as `/gogogo:spec`'s Posting step 9 item 4a does: a line whose ref the
   row's `**Blocked by:**` line marks `(shipped)` is ignored, and every other
   line with state `open` and a `<place>` other than `tracker.queue` keeps the
   card out of the queue.
   - None keeps it out: leave the card in `tracker.queue` with its ready
     label, post nothing. Rule 7 takes it in a later run once its blockers
     are out of the way.
   - One does: move it to the board's single column whose name contains
     `backlog` (ignoring case and emoji, from `<tracker.tool> fields`) with
     `move <n> --from "<tracker.queue>" --to "<that column>"`, keep the ready
     label, and post one comment: `Waits on <ref> (<place>)`, each blocker
     joined by `and`, then `Moved to <that column> at the close of an
     auto-dev run; nothing here needs a person. Run /gogogo:spec <n> once
     <each ref> is queued or merged: it moves the card back to
     <tracker.queue>.`
   - The card cannot be read, the move exits non-zero, or the board has no
     such column or several: leave the card where it is and say why.
   No skip marker, no `issue_skipped`, and it is not counted among the
   run's skips. §9's report lists each under *blocked*, as `#<n>: kept in
   <tracker.queue>, waits on <ref> (<place>)` or `#<n>: moved to <column>,
   waits on <ref> (<place>); run /gogogo:spec <n> once queued or merged`.
   In triage-only nothing moves, and the report heads the list `blocked (at
   its close a run would keep these in <tracker.queue> or move them to
   Backlog)`, each line saying which.
9. **A blocker the spec waits on only for a named merge.** A tracking issue
   stays open by design, so its `open` entry would pass over every row that
   waits on it for good. Before rule 2 passes a row over for an `open`
   `blocked_by` entry, read the row's body (as rule 5 does) and take each ref
   on its `**Blocked by:**` line marked `(merged: <what>)`, where `<what>` is
   `#<pr>` or a branch name; the ref is matched to its `blocked_by` entry as
   rule 5 matches one. For an `open` entry matched to such a ref that is not
   also marked `(shipped)`:
   - `#<pr>`: run the plugin's `scripts/verify_merged.py` as
     `verify_merged.py <pr> <integration.base> --repo <tracker.code_repo>`,
     with no `--open`: it reads a merge that already happened, not one this
     run made. Exit 0 (merged): this entry counts as `merged` for this row,
     in rules 2 to 5.
   - A branch name:
     `gh pr list --repo <tracker.code_repo> --head <branch> --base <integration.base> --state merged --json number`.
     Exactly one pull request: run the command above on its number. None or
     several: the entry stays `open`.
   - Any other exit of `verify_merged.py` (not merged, cannot tell), a failed
     `gh`, or a pull request that merged into another branch: the entry stays
     `open`, and rule 2's skip line says it:
     `skip (blocked by <ref> (<where>; merge <what> not on <base>))`.
   - A taken row's triage line is
     `take (blocker <ref> counts as merged: <what> is on <base>)`. Triage-only
     prints the same lines. Rule 7 applies: the check is made again at every
     read of the list.
   - An entry whose ref has no mark is read as before. The mark never changes
     `blocker_state` on the board and never moves a card.
