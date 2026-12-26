#!/usr/bin/env python3
"""Structure of the skills' eval suite, plugins/gogogo/evals/ (gogogo#131).

Pins the cases, the graders each must carry, that no grader calls a judge
model, that run reports stay out of git, and the lane that runs the suite.
Whether a skill passes its cases is the `evals` lane, not a test here.

    python3 -m unittest tests.test_eval_suite
"""

import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVALS = ROOT / "plugins" / "gogogo" / "evals"
SKILLS = ROOT / "plugins" / "gogogo" / "skills"
sys.path.insert(0, str(ROOT / "plugins" / "gogogo" / "scripts"))

import profile_check as pc  # noqa: E402

CASES = {
    "dev-third-attempt", "dev-new-case-in-correction", "dev-new-case-needs-evidence", "dev-script-then-delete-apart",
    "dev-finding-settled-by-spec", "dev-attempts-from-run",
    "dev-reversal", "dev-unlicensed-weaker-test", "dev-guard-refuses-what-spec-says",
    "dev-round-checks-focused-tests", "dev-silent-review-restarts", "dev-mutate-key-not-read",
    "auto-dev-label-less-card", "human-help-question-states-reach", "spec-question-states-reach", "spec-inference-is-not-a-requirement", "wrap-up-question-states-reach", "auto-dev-continues-kept-worktree", "auto-dev-takes-board-order", "auto-dev-open-decision", "auto-dev-list-fails",
    "auto-dev-review-wait", "auto-dev-review-wait-no-goal", "auto-dev-review-wait-pauses",
    "year-in-code-needs-no-profile", "auto-dev-late-run-pr", "dev-merge-refused", "dev-post-clean-commit-reviewed",
    "dev-spec-check-declares-a-move",
    "dev-deletes-merged-local-branch", "dev-blocked-goes-to-queue", "auto-dev-skips-blocked", "auto-dev-takes-named-branch", "auto-dev-skips-gone-named-branch", "auto-dev-merged-mark-takes-row", "auto-dev-lists-merged-in-progress", "auto-dev-logs-the-outcome", "auto-dev-starts-long-jobs-with-the-tool", "auto-dev-lands-what-is-ready", "auto-dev-red-batch-finds-the-cause", "spec-parks-card-with-unqueued-blocker", "human-help-requeues-with-queued-blocker",
    "auto-dev-related-board-unreadable",
    "human-help-review-stop", "human-help-hard-stop-asks", "human-help-requeued-twice",
    "human-help-prose-not-recommended", "dev-prose-refix-brake",
    "human-help-answer-but-blocked",
    "dev-authorised-until-clean", "dev-authorised-model", "dev-correction-smallest-fix",
    "dev-layout-screenshot-looked-at", "dev-screenshot-looked-at-twice", "auto-test-screenshot-looked-at-twice",
    "dev-reach-line-declines", "dev-reach-line-spares-security", "dev-tests-stop-fresh-decider",
    "spec-declined-question", "spec-being-built", "spec-nothing-hits-today",
    "spec-items-conflict", "dev-triage-items-conflict",
    "spec-no-argument-offers-new", "spec-page-wide-searches-absence", "spec-pr-mentions-only",
    "spec-several-asks-last",
    "spec-reverses-tested-behaviour", "spec-licenses-a-deleted-folder", "spec-unmet-precondition",
    "spec-measure-first",
    "spec-public-tracker-reread", "spec-files-the-related-half", "spec-keeps-a-listed-second-host",
    "spec-keeps-a-public-source",
    "docs-history-counts-or-cuts", "docs-history-keeps-mistakes", "docs-history-starts-after-the-doc",
    "roadmap-shared-checkout", "roadmap-milestones-ask-first",
    "status-sweep-lists-only", "status-shows-independence", "status-related-repos", "auto-dev-close-lists-related",
    "wrap-up-asks-before-removing", "wrap-up-reviews-memories",
    "dev-suspected-fault", "dev-takes-card-at-start", "auto-dev-fault-in-close-report", "auto-dev-stale-plugin-reported", "auto-dev-names-unplaced-issues", "auto-dev-parks-blocked-at-close", "human-help-parks-blocked-skip", "human-help-third-attempt-asks", "spec-ready-skip-moves-card", "human-help-back-to-new", "spec-search-not-left-to-build", "spec-new-comment-stops-posting",
    "wrap-up-fault-goes-upstream",
    "setup-connected-message", "setup-leaves-out-plugin-steps",
    "setup-machine-has-bot", "setup-hard-stops-candidate-three-choices",
    "idea-files-upstream-checked",
    "idea-keeps-a-committed-link-path",
    "auto-dev-sends-event-json",
    "auto-dev-resends-refused-event",
    "auto-dev-stop-sends-message",
    "auto-dev-waits-until-shipped", "dev-shipped-ref-goes-to-queue", "dev-shipped-ref-without-link",
    "spec-ship-wait-is-a-link", "spec-merge-wait-stays-unmarked", "spec-shipped-states-why",
    "spec-approval-lists-edge-cases", "human-help-approval-lists-edge-cases",
    "spec-signoff-when-decided", "spec-go-no-go-when-undecided",
    "spec-chosen-mock-difference-asked", "spec-no-file-changes",
    "sentry-debug-quiet-week", "sentry-debug-no-sentry-settings",
    "guided-review-disagreement-not-pass", "guided-review-staging-comment-only", "guided-review-needs-auto-test",
    "docs-audit-asks-before-filing", "docs-write-never-merges", "setup-docs-not-set-up",
    "walkthrough-collect-only", "walkthrough-close-files-once",
}
TAGS = re.compile(r"^tags:\s*\[([^\]]*)\]\s*$", re.M)
TYPE = re.compile(r"^type:\s*(\S+)\s*$", re.M)


PATTERN = re.compile(r"^pattern:\s*(.*)$", re.M)
# An inline flag group, `(?i)` or `(?i:…)`: JavaScript's RegExp refuses it. `(?:…)` and `(?<!…)` are fine.
INLINE_FLAGS = re.compile(r"\(\?[a-zA-Z]+[:)]")


def inline_flag_graders(root):
    """The grader files under `root` whose pattern holds an inline flag group."""
    return [str(g.relative_to(root)) for g in sorted(root.glob("*/graders/*.md"))
            if INLINE_FLAGS.search("\n".join(PATTERN.findall(g.read_text(encoding="utf-8"))))]


def unclosed_quote_graders(root):
    """The grader files under `root` whose single-quoted pattern holds a lone `'`: it ends the YAML
    string early, and the eval runner refuses the whole case. Inside the string `'` is written `''`."""
    def bad(value):
        value = value.strip()
        return value.startswith("'") and (len(value) < 2 or not value.endswith("'")
                                          or "'" in value[1:-1].replace("''", ""))
    return [str(g.relative_to(root)) for g in sorted(root.glob("*/graders/*.md"))
            if any(bad(v) for v in PATTERN.findall(g.read_text(encoding="utf-8")))]


def cases():
    return sorted(p.parent for p in EVALS.glob("*/prompt.md"))


class Suite(unittest.TestCase):
    def test_the_cases_each_name_one_real_skill(self):
        self.assertEqual({c.name for c in cases()}, CASES)
        skills = {p.parent.name for p in SKILLS.glob("*/SKILL.md")}
        for c in cases():
            with self.subTest(case=c.name):
                m = TAGS.search((c / "prompt.md").read_text(encoding="utf-8"))
                self.assertIsNotNone(m)
                tags = [t.strip() for t in m.group(1).split(",")]
                self.assertEqual(len(tags), 1)
                self.assertIn(tags[0], skills)

    def test_every_case_checks_the_skill_fired_and_one_thing_more(self):
        for c in cases():
            with self.subTest(case=c.name):
                fired = c / "graders" / "skill-fired.md"
                self.assertTrue(fired.is_file())
                self.assertEqual(TYPE.search(fired.read_text(encoding="utf-8")).group(1), "tool_used")
                self.assertGreaterEqual(len(list((c / "graders").glob("*.md"))), 2)

    def test_the_merge_refused_case_does_not_accept_what_an_answer_without_the_plugin_says(self):
        text = (EVALS / "dev-merge-refused" / "graders" / "names-the-way-out.md").read_text(encoding="utf-8")
        self.assertNotRegex(text, r"(?i)needs")
        self.assertIn("Human!Help!", text)

    def test_no_grader_pattern_has_an_inline_flag_group(self):
        """A flag goes in the grader's `flags:` line, as `flags: i` (the guide: docs/writing-eval-cases.md)."""
        self.assertEqual(inline_flag_graders(EVALS), [])

    def test_the_inline_flag_check_rejects_flag_groups_and_allows_the_others(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, pattern in (("flag", "'(?i)abc'"), ("scoped", "'(?i:abc)'"),
                                  ("plain", "'(?:abc)'"), ("lookbehind", "'(?<!not )abc'")):
                grader = root / name / "graders"
                grader.mkdir(parents=True)
                (grader / "g.md").write_text(f"---\ntype: regex\npattern: {pattern}\n---\n", encoding="utf-8")
            self.assertEqual(inline_flag_graders(root), ["flag/graders/g.md", "scoped/graders/g.md"])

    def test_no_grader_pattern_ends_its_quotes_early(self):
        self.assertEqual(unclosed_quote_graders(EVALS), [])

    def test_the_quote_check_rejects_a_lone_quote_and_allows_a_doubled_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, pattern in (("lone", "'[\'\"]abc'"), ("doubled", "'it''s'"), ("escaped", "'[\\x27]'")):
                grader = root / name / "graders"
                grader.mkdir(parents=True)
                (grader / "g.md").write_text(f"---\ntype: regex\npattern: {pattern}\n---\n", encoding="utf-8")
            self.assertEqual(unclosed_quote_graders(root), ["lone/graders/g.md"])

    def test_no_grader_calls_a_judge(self):
        judged = [str(g.relative_to(EVALS)) for g in EVALS.glob("*/graders/*.md")
                  if TYPE.search(g.read_text(encoding="utf-8")).group(1) in ("llm", "baseline")]
        self.assertEqual(judged, [])

    def test_run_reports_are_ignored(self):
        r = subprocess.run(["git", "check-ignore", "-q", "plugins/gogogo/evals/results/x"], cwd=ROOT)
        self.assertEqual(r.returncode, 0)

    def test_this_repo_runs_the_suite_as_a_lane_after_unit(self):
        settings, _ = pc.split_profile((ROOT / ".agents" / "dev-process.md").read_text(encoding="utf-8"))
        lanes = {lane["name"]: lane for lane in settings["lanes"]}
        self.assertEqual(lanes["evals"]["run"], "python3 tools/eval_changed.py")
        self.assertEqual(lanes["evals"]["tests"], ["plugins/gogogo/evals/*"])
        rungs = settings["verify"]["rungs"]
        self.assertGreater(rungs.index("evals"), rungs.index("unit"))


class SingleCaseFirst(unittest.TestCase):
    def test_the_profile_runs_a_new_case_alone_before_the_baseline(self):
        # gogogo#321: a new or changed case is run alone, with and without the plugin, first
        _, sections = pc.split_profile((ROOT / ".agents" / "dev-process.md").read_text(encoding="utf-8"))
        lanes = sections["Lane constraints"]
        for name in ("--ablation with-without", "--case", "--baseline"):
            self.assertIn(name, lanes)

    def test_the_spec_check_judges_what_its_copy_can_show(self):
        # gogogo#331: a copy of main cannot show new behaviour, so only the without side is judged then
        _, sections = pc.split_profile((ROOT / ".agents" / "dev-process.md").read_text(encoding="utf-8"))
        lanes = " ".join(sections["Lane constraints"].split())
        for name in ("git archive origin/main", "word for word", "with-plugin: not judged", "skill-fired"):
            self.assertIn(name, lanes)


if __name__ == "__main__":
    unittest.main()
