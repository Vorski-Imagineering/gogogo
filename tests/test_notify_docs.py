#!/usr/bin/env python3
"""The places that tell an agent or a person how messages are sent.

Structure, not sentences: each names the sender and the commands it relies on,
and the README carries the launch line that names a run's session.

    python3 -m unittest tests.test_notify_docs
"""

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "gogogo"
sys.path.insert(0, str(PLUGIN / "scripts"))

import notify  # noqa: E402


def text(path):
    return path.read_text(encoding="utf-8")


def section(doc, heading):
    """The text under a `### ` or `## ` heading, up to the next heading of that level or above."""
    level = heading.split(" ", 1)[0]
    start = doc.index(heading + "\n")
    rest = doc[start + len(heading):]
    stop = re.search(rf"(?m)^#{{1,{len(level)}}} ", rest)
    return rest[:stop.start()] if stop else rest


class NotifyDocs(unittest.TestCase):
    def test_13_auto_dev_sends_and_checks_through_the_script(self):
        doc = text(PLUGIN / "skills" / "auto-dev" / "SKILL.md")
        self.assertIn('scripts/notify.py" send', doc)
        self.assertIn('scripts/notify.py" status', doc)

    def test_18_auto_dev_events_name_every_field(self):
        doc = section(text(PLUGIN / "skills" / "auto-dev" / "SKILL.md"), "## 8. Between issues")
        self.assertIn('notify.py" send --event', doc)
        for name in ("run_started", "issue_skipped", "issue_started", "issue_merged", "needs_you", "run_closed"):
            line = next(ln for ln in doc.splitlines() if f'"event": "{name}"' in ln)
            for field in notify.EVENTS[name]:
                self.assertIn(f'"{field}":', line, name)

    def test_the_stopped_run_event_names_every_field(self):
        """Guards the stop's reference and the script drifting apart (gogogo#403 case 6)."""
        doc = text(PLUGIN / "skills" / "auto-dev" / "references" / "run-stop.md")
        self.assertIn('notify.py" send --event', doc)
        line = next(ln for ln in doc.splitlines() if '"event": "run_stopped"' in ln)
        for field in notify.EVENTS["run_stopped"]:
            self.assertIn(f'"{field}":', line)

    def test_14_setup_walks_through_the_script(self):
        doc = text(PLUGIN / "skills" / "setup" / "SKILL.md")
        self.assertIn('notify.py" init', doc)
        self.assertIn('notify.py" chat-id --save', doc)
        self.assertIn("INFO notify: off", doc)

    def test_12_setup_offers_this_repo_and_no_messages(self):
        doc = text(PLUGIN / "skills" / "setup" / "SKILL.md")
        notifications = doc.split("- **Notifications**", 1)[1].split("\n## ", 1)[0]
        self.assertIn('notify.py" init --repo', notifications)
        self.assertIn(".claude/gogogo/", notifications)
        self.assertIn('notify = "none"', notifications)
        self.assertNotIn('notify = "telegram"', notifications)

    def test_17_setup_and_its_check_share_the_machine_has_bot_wording(self):
        doc = text(PLUGIN / "skills" / "setup" / "SKILL.md")
        notifications = doc.split("- **Notifications**", 1)[1].split("\n## ", 1)[0]
        self.assertIn("already has bot", notifications)
        self.assertIn("already has bot", text(PLUGIN / "scripts" / "setup_check.py"))

    def test_15_stage_sync_uses_the_same_sender(self):
        doc = text(PLUGIN / "references" / "stage-sync.md")
        self.assertIn("notify.py", section(doc, "### Notification"))
        self.assertIn("notify.py", section(doc, "### Vendoring"))
        self.assertNotIn("repo's own transport", doc)

    def test_16_readme_launch_line_names_the_session(self):
        lines = [line for line in text(ROOT / "README.md").splitlines()
                 if "claude -n" in line and '-autodev"' in line and "/gogogo:auto-dev" in line]
        self.assertTrue(lines)


if __name__ == "__main__":
    unittest.main()
