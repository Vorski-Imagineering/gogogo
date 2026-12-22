# gogogo's docs

Every document about gogogo, in two groups by who is reading, with what each holds and when to read it.

## Adopting gogogo

- [Branches, pull requests and merges](git-process.md): how the skills use git in your repo, from the branch to the merge and the release it reaches. Read it when you set up a repo, or when a branch or merge did something you did not expect.
- [Independence](independence-mode.md): the `independence` setting, which decisions Claude asks you about and which it takes. Read it when you choose a level, or when Claude asked too much or too little.
- [Year in code](year-in-code.md): what `/gogogo:year-in-code` reports about a repo's year of coding work, what each number means and what it leaves out. Read it when you want to look back on a year, or to know how to read the numbers.
- [What changed](changes.md): what changed in the plugin each month, grouped by what it means for your repo. Read it when you update the plugin.
- [Where gogogo came from](history.md): the products it grew out of and the rules that earned their place. Read it when you want to know why a rule exists.
- [gogogo: process skills for when Human Ideas Move Faster Than Coding Agents](gogogo%20process%20skills%20for%20when%20Human%20Ideas%20move%20faster%20than%20Coding%20Agents.md): the essay on why gogogo exists and how it splits human thinking from agent work. Read it when you are deciding whether gogogo's way of working is yours, before you adopt it.

## Changing gogogo

- [Writing an eval case](writing-eval-cases.md): how to write a case that checks a skill does what it should because of the plugin, and how to show it. Read it when a change to a skill needs a case.
- [Mutation testing gogogo's own scripts](mutation.md): how `tools/mutate.py` checks a script change's tests, and what to do with each survivor. Read it when you change a script under `plugins/gogogo/scripts`.
- [When is enough enough? Ending the review loop](when-is-enough-enough.md): why the review loop stops where it does, with what was measured and decided. Read it when you change how a review ends.
- [Process measures](process-measures.md): what to measure about the process (quality, speed, tokens), how, and where the data is. Read it when you want to judge a process change by numbers.
- [Process review, October 2026](process-review-2026-10.md): the whole process checked once against current practice, every merge shape traced, and the ranked findings. Read it when you look for what to change next.
- [Building in parallel, December 2026](parallel-development-2026-12.html): how teams run several coding agents without the tests becoming the bottleneck, where they disagree, and what it means for gogogo. A web page: download it or open it from a checkout, since GitHub shows its source. Read it before changing how issues are built, tested or merged side by side.
