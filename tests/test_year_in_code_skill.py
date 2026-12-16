#!/usr/bin/env python3
"""Structure of the shared /gogogo:year-in-code skill.

The skill is prose, so these pin what a reader of it depends on: that it can start,
that it runs without a profile, that every option of the script it runs is named,
that it names no write, and that the repo's README and docs list it.

    python3 -m unittest tests.test_year_in_code_skill
"""

import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "gogogo"
SKILL = PLUGIN / "skills" / "year-in-code" / "SKILL.md"
SCRIPT = PLUGIN / "scripts" / "year_in_code.py"


class YearInCodeSkill(unittest.TestCase):
    text = SKILL.read_text(encoding="utf-8")

    def test_it_can_start(self):
        head = self.text.split("---")[1]
        self.assertRegex(head, r"(?m)^name: year-in-code$")
        self.assertRegex(head, r"(?m)^description: Use when ")

    def test_it_runs_without_a_profile_and_says_not_to_check_one(self):
        self.assertIn("Do not run `profile_check.py`", self.text)
        self.assertNotIn("--for year-in-code", self.text)

    def test_it_runs_the_plugins_script(self):
        self.assertIn('${CLAUDE_PLUGIN_ROOT}/scripts/year_in_code.py', self.text)
        self.assertTrue(SCRIPT.is_file())

    def test_every_option_of_the_script_is_named(self):
        helptext = subprocess.run([sys.executable, str(SCRIPT), "--help"], capture_output=True, text=True).stdout
        options = set(re.findall(r"--[a-z][a-z-]+", helptext)) - {"--help"}
        self.assertGreaterEqual(len(options), 5)
        for option in options:
            self.assertIn(option, self.text, f"the skill does not name {option}")

    def test_it_names_no_write(self):
        self.assertIsNone(re.search(
            r"git (commit|push|add|checkout|reset|branch -[dD])|gh (issue|pr|release) (create|edit|close|comment|merge)",
            self.text))

    def test_it_never_writes_the_ignore_file(self):
        self.assertIn("The skill never writes it", self.text)

    def test_the_readme_and_docs_list_it(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertRegex(readme, r"(?m)^\| `/gogogo:year-in-code` \|")
        self.assertRegex(readme, r"(?m)^- `year_in_code\.py`:")
        self.assertIn("(year-in-code.md)", (ROOT / "docs" / "README.md").read_text(encoding="utf-8"))
        self.assertTrue((ROOT / "docs" / "year-in-code.md").is_file())


if __name__ == "__main__":
    unittest.main()
