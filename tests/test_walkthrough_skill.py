#!/usr/bin/env python3
"""Structure of /gogogo:walkthrough (gogogo#350).

These pin the settings, commands and files the skill depends on, never its
sentences (CLAUDE.md § Tests); whether it behaves is its eval cases.

    python3 -m unittest tests.test_walkthrough_skill
"""

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "gogogo"
SKILL_DIR = PLUGIN / "skills" / "walkthrough"
SKILL = SKILL_DIR / "SKILL.md"
CLOSE = SKILL_DIR / "references" / "close-the-round.md"
sys.path.insert(0, str(PLUGIN / "scripts"))

import profile_check as pc  # noqa: E402


class Registered(unittest.TestCase):
    def test_it_is_a_skill_the_profile_check_knows(self):
        self.assertIn(pc.WALK, pc.SKILLS)


class SkillNamesWhatItDependsOn(unittest.TestCase):
    def test_names_its_check_folder_reference_and_question_tool(self):
        body = SKILL.read_text(encoding="utf-8")
        for word in ('profile_check.py" --for walkthrough', "references/close-the-round.md",
                     "git check-ignore", ".claude/walkthrough/", "AskUserQuestion"):
            self.assertIn(word, body)
        self.assertTrue(CLOSE.is_file())

    def test_every_setting_it_names_is_known(self):
        roots = {path.split(".")[0] for path in pc.FIELDS}
        for path in (SKILL, CLOSE):
            for token in re.findall(r"`([a-z_]+(?:\.[a-z_]+)+)`", path.read_text(encoding="utf-8")):
                if token.split(".")[0] in roots and token.rsplit(".", 1)[1] not in {"md", "py", "png"}:
                    self.assertIn(token, pc.FIELDS, f"{path.name}: {token} is not a setting")


class CloseTheRound(unittest.TestCase):
    def test_steps_run_one_to_seven_and_reuse_idea(self):
        text = CLOSE.read_text(encoding="utf-8")
        self.assertEqual([int(n) for n in re.findall(r"^(\d+)\. ", text, re.M)], list(range(1, 8)))
        self.assertIn("/gogogo:idea", text)
        for part in ("§1", "§2", "§3", "§5", "§6"):
            self.assertIn(part, text)
        self.assertIn("tracker.public", text)


class NamedFolderIsScanned(unittest.TestCase):
    """The person's own folder is scanned for an unclosed walk at the start, not only inside the continue question."""

    def test_start_scans_a_named_folder_before_a_new_walk(self):
        body = SKILL.read_text(encoding="utf-8")
        start = body.split("\n## Start", 1)[1].split("\n## ", 1)[0]
        self.assertRegex(" ".join(start.split()), r"scan the (?:named|typed) folder.*?Closed:")


if __name__ == "__main__":
    unittest.main()
