# /gogogo:auto-dev: 9. The IN PROGRESS block of the close report

Part of `/gogogo:auto-dev`. Read it in full. Section names and § numbers here are `SKILL.md`'s. `${CLAUDE_PLUGIN_ROOT}` below is not filled in for you: it is the plugin's folder, the one whose `scripts/` `SKILL.md` names in full.

1. **When.** At the close (§9), outside triage-only, when `tracker.tool` is
   `shared` and the profile has `tracker.columns.in_progress`. Otherwise no
   block and no word.
2. **The column.** Read it once, at the close (a card the run itself took and
   merged has already left it):
   `<tracker.tool> list --status "<tracker.columns.in_progress>" --issues-only --open-only --json`.
   A non-zero exit: the block is the one line
   `IN PROGRESS  unreadable: tracker.py exited <n>: <its last stderr line>`,
   and the run closes as before. No cards: no block.
3. **The merged claims.** `git fetch origin`, then
   `gh pr list --repo <tracker.code_repo> --state merged --base <integration.base> --limit 200 --json number,title,body,headRefName,mergedAt`,
   and the open ones with the same command and `--state open`, without
   `--base`. A read that returns 200 rows may be cut off: a card with no claim
   in it then ends `— no proposal`, whatever its labels say. A pull request claims issue `<n>` by
   `/gogogo:spec`'s *Is someone building it already?* step 2: its branch name
   carries `<n>` by that rule, its title has `#<n>` as a whole token, or a body
   line starts with `refs`, `close`, `closes`, `closed`, `fix`, `fixes`,
   `fixed`, `resolve`, `resolves` or `resolved` (any case) and names `#<n>`.
   A non-zero exit of either read: the line `IN PROGRESS  unreadable: gh exited <n>`
   in place of the block.
4. **The lines.**
   ```
   IN PROGRESS  <k> card(s) in <tracker.columns.in_progress>:
     #<n> <title> — merged: PR #<p> (<merged date>) — propose: move to <first stage column>
     #<n> <title> — open PR #<p>, being built — no proposal
     #<n> <title> — nothing merged, no open pull request — propose: move to <column>
   ```
   One line per card in the list's order, leaving out a card §9's report already
   names as taken this run or left half-done; `<k>` counts the lines printed,
   and with none left there is no block. A card with several merged claims
   shows the newest, followed by `+<j> more`. A card with a merged and an open
   claim shows the open one. `<column>` is `tracker.queue` when the card's
   `labels` carry `tracker.ready_marker` (compared ignoring case), else the
   board's column whose name contains `New` (ignoring case and any emoji, from
   `<tracker.tool> fields`), else the line ends `— no proposal`.
5. **Only a report.** The block moves no card, posts no comment, adds no label
   and sends no message. A person moves a card they agree with, or
   `/gogogo:auto-dev` takes it from the queue.
