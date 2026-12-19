# /gogogo:walkthrough: close the round

Part of `/gogogo:walkthrough`. Read it in full. Section names here are `SKILL.md`'s.

The log becomes issues. Filing reuses `/gogogo:idea`'s steps by their section
numbers (`skills/idea/SKILL.md` in this plugin); this file says only where the
walkthrough differs. Every target is `tracker.issues_repo`.

1. **Group the items** that have no `Filed:` line (none left: go to step 7). One issue per screen or concern. An item that cuts
   across screens is an issue of its own. Items that are questions for the
   owner, not defects, form one issue together, titled as such. Every item
   lands in exactly one group.
2. **Look for issues that already cover a group**, by `/gogogo:idea` §1's
   search, once per group. A group an open issue already covers becomes a
   comment on that issue, never a duplicate; the search asks nothing here, as
   step 5 asks once for all. A search that fails is said on that group's
   draft, and the person decides at step 5.
3. **Flag clashes.** Read the body of each issue step 2's search returned
   (`gh issue view <n> --repo <tracker.issues_repo> --json body`). An item that contradicts a spec or
   decision found there (its `## Approvals` rows or *Decided without asking*
   lines) is flagged on its draft, naming that issue.
4. **Draft** each new issue in `/gogogo:idea` §2's shape, and each comment as
   that section's body without a title. Under *Request*, the person's words
   from the log, verbatim. Under *What is there today*, the `Seen:` and
   `Code:` fields. Each `Direction:` goes under *Things the spec will need to
   settle*, marked as the person's or the agent's. When `tracker.public` is
   true, clean every draft by `/gogogo:idea` §3, and again after every change.
   Write the drafts to files in the scratchpad.
5. **Show the whole list once:** each new issue's title, each comment's target
   issue, the flags from step 3, the failed searches from step 2, and what
   step 4's cleaning removed, by kind (never the removed text). Then ask one
   `AskUserQuestion`: **file all**, **change something**, or **file none**.
   - *Change something*: take the person's words, redraft, clean again, and
     ask again.
   - *File none*, a decline, or no person to ask: file nothing, say where the
     drafts are, and leave the log open.
6. **File all**: post each new issue and each comment by `/gogogo:idea` §5,
   with no label of any kind, then read each new issue's card by
   `/gogogo:idea` §6. As each post succeeds, add `Filed: <issue or comment
   link>` under its items in `log.md` at once, so a close cut short never files
   them twice. A comment whose target is no longer open is not posted
   and asks nothing (never idea §4): it is reported, like a post that fails,
   and the rest go on.
7. **Close the log**, only after step 6. When every group was posted, add a last
   line `Closed: <date -u +%Y-%m-%dT%H:%MZ>`; otherwise leave the log open,
   so a later close files only the items with no `Filed:` line. Report the list: each link, each
   card's column, what was removed, and any post that failed. Next, for each
   new issue: `/gogogo:spec <n>` when someone is ready to design it.
