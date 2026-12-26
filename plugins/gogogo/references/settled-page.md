# A defect seen in a screenshot

A screenshot taken while the page is still moving shows things no person sees:
a half-drawn image, a number still counting up. Before a defect seen only in a
screenshot is reported, fixed or posted, in this order:

1. **Let the animations that end, end.** Run this in the page until it gives 0,
   for at most 10 seconds:
   `document.getAnimations().filter(a => a.playState === "running" && a.effect && Number.isFinite(a.effect.getComputedTiming().endTime)).length`
   It leaves out an animation that never ends, which is not waited for.
2. **Look twice.** Wait 2 more seconds, because a movement made by a script (a
   number counting up) is not in that list. Take a second screenshot of the
   same place, and read any number or text the defect is about twice, 2
   seconds apart.
3. **Report it only when it is still there** in the second screenshot, with the
   same value both times. Gone or changed: it was the page moving. Say so in
   one line of the report, and post nothing about it as a defect.
4. **A page that never settles** (a spinner, a carousel, a live counter):
   report only what both screenshots show, and write that the page was still
   moving.

Do not turn on the browser's reduced-motion setting for this: it hides a defect
in the animation itself. A screenshot with nothing wrong in it needs none of
this.
