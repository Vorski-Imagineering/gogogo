#!/usr/bin/env python3
"""The script of secret-handover, collect-secrets.sh, run for real (gogogo#386).

It runs with a PATH of its own, holding only what a test puts there, so the
clipboard commands are missing or are stand-ins on any machine, CI included.

    python3 -m unittest tests.test_secret_handover
"""

import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "plugins" / "gogogo" / "skills" / "secret-handover" / "scripts" / "collect-secrets.sh"
SECRET = "xoxb-made-up-value"
STAND_INS = {"pbpaste": '#!/bin/sh\nexec /bin/cat "$CLIPBOARD"\n',
             "pbcopy": '#!/bin/sh\nexec /bin/cat > "$CLIPBOARD"\n'}


class CollectSecrets(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.bin = self.dir / "bin"
        self.bin.mkdir()
        for tool in ("tr", "python3"):
            (self.bin / tool).symlink_to(shutil.which(tool))
        self.clipboard = self.dir / "clipboard"
        self.env = self.dir / "scratch.env"
        self.spec = self.dir / "spec"
        self.spec.write_text("secret | BOT_TOKEN | xoxb- | click Copy\n", encoding="utf-8")

    def stand_in(self, *names):
        for name in names:
            path = self.bin / name
            path.write_text(STAND_INS[name], encoding="utf-8")
            path.chmod(0o755)

    def run_script(self, keys):
        """Exit status and all output, `keys` being what the person types."""
        try:
            r = subprocess.run([shutil.which("bash"), str(SCRIPT), str(self.spec), "--local", str(self.env)],
                               input=keys, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=5,
                               env={"PATH": str(self.bin), "CLIPBOARD": str(self.clipboard)})
        except subprocess.TimeoutExpired:
            self.fail("the script was still asking after 5 seconds")
        return r.returncode, r.stdout

    def assert_stops_before_step_1(self, missing):
        code, out = self.run_script("\n")
        self.assertEqual(code, 3, out)
        self.assertIn(f"{missing} not found", out)
        self.assertNotIn("Step 1", out)
        self.assertFalse(self.env.exists())

    def test_without_pbpaste_it_stops_instead_of_asking_for_ever(self):
        self.assert_stops_before_step_1("pbpaste")

    def test_without_pbcopy_it_stops_before_a_secret_it_could_not_clear(self):
        self.stand_in("pbpaste")
        self.clipboard.write_text(SECRET, encoding="utf-8")
        self.assert_stops_before_step_1("pbcopy")

    def test_one_enter_writes_the_value_and_never_prints_it(self):
        self.stand_in("pbpaste", "pbcopy")
        self.clipboard.write_text(SECRET, encoding="utf-8")
        self.env.write_text("KEPT=1\n", encoding="utf-8")
        self.env.chmod(0o644)
        code, out = self.run_script("\n")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.env.read_text(encoding="utf-8"), f"KEPT=1\nBOT_TOKEN={SECRET}\n")
        self.assertEqual(stat.S_IMODE(os.stat(self.env).st_mode), 0o600)
        self.assertEqual(self.clipboard.read_text(encoding="utf-8"), "")
        self.assertNotIn(SECRET, out)

    def test_a_value_with_the_wrong_prefix_is_not_saved_or_printed(self):
        self.stand_in("pbpaste", "pbcopy")
        wrong = "ghp_made-up-value"
        self.clipboard.write_text(wrong, encoding="utf-8")
        with self.spec.open("a", encoding="utf-8") as f:
            f.write("value | URL | https://example.com\n")
        code, out = self.run_script("\ns\n")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.env.read_text(encoding="utf-8"), "URL=https://example.com\n")
        self.assertNotIn(wrong, out)


if __name__ == "__main__":
    unittest.main()
