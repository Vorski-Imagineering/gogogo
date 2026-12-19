#!/usr/bin/env python3
"""Structure of the /gogogo:human-help skill (gogogo#159): every stop reason has a rule, and the
settings the skill names are the ones the profile checker requires for it.

    python3 -m unittest tests.test_human_help_skill
"""

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "plugins" / "gogogo" / "scripts"))
import profile_check  # noqa: E402
import tracker  # noqa: E402

SKILL = ROOT / "plugins" / "gogogo" / "skills" / "human-help"
SKILL_MD = (SKILL / "SKILL.md").read_text(encoding="utf-8")
REASONS_MD = (SKILL / "references" / "reasons.md").read_text(encoding="utf-8")


class ReasonsHaveRules(unittest.TestCase):
    def test_every_stop_reason_has_a_heading(self):
        headings = set(re.findall(r"^## `([a-z-]+)`", REASONS_MD, re.M))
        for reason in tracker.STOP_REASONS:
            with self.subTest(reason=reason):
                self.assertIn(reason, headings, f"no rule for stop reason {reason!r}")

    def test_the_two_marker_only_reasons_have_rules_too(self):
        headings = set(re.findall(r"^## `([a-z-]+)`", REASONS_MD, re.M))
        self.assertTrue({"skip", "none"} <= headings, headings)


class SkillNamesTheSettingsItDependsOn(unittest.TestCase):
    def test_the_skill_names_each_setting_it_reads(self):
        for name in ("tracker.columns.needs_human", "tracker.queue", "tracker.ready_marker", "independence"):
            with self.subTest(name=name):
                self.assertIn(name, SKILL_MD)

    def test_the_skill_names_its_scripts_and_the_requeue_marker(self):
        for name in ("spec_lint.py", "human_help.py", "gogogo:requeue v=1"):
            with self.subTest(name=name):
                self.assertIn(name, SKILL_MD)

    def test_profile_check_requires_the_settings_the_skill_names(self):
        for path in ("tracker.ready_marker", "tracker.tool", "tracker.queue"):
            with self.subTest(path=path):
                self.assertIn(profile_check.HUMAN, profile_check.FIELDS[path][1])
        self.assertIn(profile_check.HUMAN, profile_check.SKILLS)


class ReasonsIsNamedFromSkillOnly(unittest.TestCase):
    def test_skill_names_the_reasons_file(self):
        self.assertIn("references/reasons.md", SKILL_MD)

    def test_no_other_reference_names_it(self):
        for path in (ROOT / "plugins" / "gogogo").rglob("*.md"):
            if path.parent.name == "references" and path.parent.parent.name == "human-help":
                continue
            with self.subTest(path=str(path)):
                self.assertNotIn("human-help/references/reasons", path.read_text(encoding="utf-8"))


class SkillSize(unittest.TestCase):
    def test_skill_md_is_within_the_line_budget(self):
        self.assertLessEqual(len(SKILL_MD.splitlines()), 500)


class AuthorisedEffort(unittest.TestCase):
    def test_a_prose_card_is_not_recommended_keep_at_it(self):
        # gogogo#259: the question reads the review record's kind.
        part = SKILL_MD.split("\n## Authorised effort")[1].split("\n## ")[0]
        self.assertIn("kind=prose", part)


class AnswerButBlocked(unittest.TestCase):
    def test_step_1_reads_blockers_and_comments_carry_the_marker(self):
        # gogogo#261 case 5
        for name in ("blocked_by", "<!-- gogogo:human-help v=1 outcome="):
            self.assertIn(name, SKILL_MD)

    def test_a_merged_mark_is_read(self):
        # gogogo#348
        step = " ".join(SKILL_MD.split("1. **An answer already given")[1].split("2. **Otherwise")[0].split())
        for name in ("rule 9", "(merged:"):
            self.assertIn(name, step)


class QueuedBlocker(unittest.TestCase):
    """gogogo#359: human-help reads a blocker's place and does not requeue a card the queue would keep out."""

    def test_step_1_2_and_requeue_read_the_place(self):
        step = " ".join(SKILL_MD.split("1. **An answer already given")[1].split("2. **Otherwise")[0].split())
        for name in ("tracker.queue", "show"):
            self.assertIn(name, step)
        requeue = " ".join(SKILL_MD.split("- **Requeue.**")[1].split("- **Close as not planned.**")[0].split())
        self.assertIn("4a", requeue)
        self.assertIn("tracker.queue", REASONS_MD.split("A `blocked` skip", 1)[1].split("\n## ", 1)[0])


class ParkedBlocker(unittest.TestCase):
    """gogogo#373: a blocked skip whose blocker is still out of the queue goes to Backlog without a question."""

    def test_the_blocked_paragraph_parks_the_card(self):
        para = REASONS_MD.split("A `blocked` skip", 1)[1].split("\n\n", 1)[0]
        for name in ("outcome=backlog", "label: apply", "--from needs_human", "tracker.queue"):
            self.assertIn(name, para)


class Outcomes(unittest.TestCase):
    def test_back_to_new_is_an_outcome(self):
        outcomes = SKILL_MD.split("## Outcomes")[1].split("\n## ")[0]
        marker = re.search(r"outcome=<([^>]*)>", outcomes)
        self.assertIn("new", marker.group(1).split("|"))
        item = " ".join(outcomes.split("- **Back to New**")[1].split("- **Re-spec.**")[0].split())
        for name in ("--from needs_human", "New", "spec_lint.py", "label: withhold"):
            self.assertIn(name, item)


if __name__ == "__main__":
    unittest.main()
