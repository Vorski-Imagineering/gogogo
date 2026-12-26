# /gogogo:spec: how an approval question is asked

Part of `/gogogo:spec`. Read it in full. Section names and § numbers here are `SKILL.md`'s.

A person who approves only the change as described is surprised later by what
it does at its edges, or by what it leaves as it was. The question says both
before they answer.

## Before asking: a decision already made

Once per approval question, before it is put to anyone:

- **Check its premise.** Every fact the question rests on (what the code does,
  what cannot be done) was read in this run at a `file:line`. A question whose
  premise is wrong is not asked.
- **Search.** `git fetch origin`, then take two or three words of the change:
  `git grep -n -i -E '<word>|<word>' origin/<base> -- '*.md'` in the checkout
  (`<base>` is `integration.base`, else the default branch), and
  `gh search issues --repo <tracker.issues_repo> --match body <word> <word> --limit 100 --json number,title,url`
  (each word on its own: quoted together they match only as a phrase; 100
  results means some were cut off, so read those and also search with a word
  added),
  then read the `## Approvals` table of each issue that fits. A search that
  fails is said in the reply, and the question is asked. Finding nothing is
  not a failure.
- **What counts.** A person's own answer with its date: an Approvals row whose
  Chosen approves or refuses, put in the issue by someone with write
  access, or a dated line in a doc that says a person decided it.
  An agent's statement, a *Decided without asking* bullet, a
  `delegated —` row, a "Post first" row and an undated line never count. The
  newest decision wins. Who put the row in is what this prints:
  `gh api graphql -f query='{repository(owner:"<owner>",name:"<name>"){issue(number:<n>){author{login} userContentEdits(first:100){nodes{editor{login} diff}}}}}' -q '.data.repository.issue | ([.userContentEdits.nodes[] | select((.diff // "") | contains("<the row, from its date to its first few words>"))] | last | .editor.login) // .author.login'`;
  write access is `admin`, `maintain` or `write` from
  `gh api repos/<tracker.issues_repo>/collaborators/<login>/permission -q .permission`.
- **It settles the question** only when it is about the same change to the same
  thing, it covers this question's edge cases, and
  `git log --since='<its date> 00:00' --oneline origin/<base> -- <the files it is about>`
  shows nothing that changes what it rested on.
- **Settled: do not ask.** Write it as the Approvals row: its own date, the
  question as it was put then, with `Decided earlier: <link or path>` at the
  end of that cell, its Chosen and its Rejected. It licenses the Hard Stop it
  approved. A refusal settles too: the design follows it, except when this run
  is on the issue that holds the refusal: ask again. The reply after posting
  names each row taken this way and each test the Design rewrites under it, so
  the person can overturn it.
- **Not settled:** ask, and open the question with what was decided, when, and
  what is different now.

The apply row of a two-licence change is always asked.

## Asking

1. **When.** A question that asks for an approval: a Hard Stop row, or the
   apply row of a two-licence change. Product and engineering questions, and
   the menu after a declined question, carry no list.
2. **The shape.** Under the recommendation, a list headed `Edge cases:`, one
   line per case:

   `<what happens> — <how the design handles it> — stays unfixed: <what is left, or "nothing">`

3. **At most four lines.** Keep the four most able to surprise a person who
   approved only the described change. List the rest in the issue's
   `## Context`.
4. **No real edge case.** One line: `Edge cases: none found (<what was checked>)`.
5. **Plain words.** Like the rest of the question: no file names, flags or exit
   codes. Each line reads as something that could happen to a person using the
   repo.
6. **In the issue too.** The same list goes into that Approvals row's question
   cell, so what stays unfixed is in the issue body and not only in the chat.
   A table row is one line: write it there as `Edge cases: <case>; <case>`,
   with no line break and no `|`.
7. **A sign-off or a go/no-go.** The question is a sign-off only when the
   person has decided the feature, in their own words on record: in this
   session, or in the issue's report as their own request to build it. An
   agent-filed follow-up is not, and neither is a report saying a person
   agreed to file it. A change that adds run time is never a sign-off: the
   time is the decision. Nor is the apply question of a two-licence change.
   Anything else is a go/no-go, with "don't approve" as a choice, and rules 8
   to 10 do not apply.
8. **The sign-off's opening and choices.** It opens: "Formal sign-off this
   repo's rules require, not whether to build <the feature>." Then the
   decided design, then the edge cases as above. The first choice approves.
   The second is "Post the spec first, I'll approve after reading". A third
   may offer a real alternative in the design. None offers not building;
   a person can still type that.
9. **Post first.** Its row's Chosen says "Post first, not approved yet". The
   verdict is the proposal form, the item's Why cell does not use the word
   "row", and `Not approved:` names the item. Posting then withholds the
   label and leaves the card. The reply says to run `/gogogo:spec <N>` after
   reading.
10. **The return.** A person who chose rule 9 approves by running
    `/gogogo:spec <N>` again. It specs the issue as any run does, reading
    it again and correcting what changed, and its approval question is the
    sign-off of rule 8. The earlier "post first" row is not a decline and
    licenses nothing.
