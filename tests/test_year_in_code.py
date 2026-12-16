#!/usr/bin/env python3
"""Tests for plugins/gogogo/scripts/year_in_code.py, the one-repository year report.

    python3 -m unittest tests.test_year_in_code
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "plugins" / "gogogo" / "scripts" / "year_in_code.py"
sys.path.insert(0, str(ROOT / "plugins" / "gogogo" / "scripts"))

import year_in_code as yic  # noqa: E402

SHAPE_KEYS = {"schema", "year", "repo", "first_commit", "started_in_year", "months", "activity",
              "survive", "churn", "people", "ai_marker", "unmerged", "delivered", "excluded"}


def git(repo, *args, env=None, check=True):
    e = dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null")
    e.update(env or {})
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, env=e, check=check).stdout


def make_repo(tmp, commits, branch="main"):
    """A git repo whose commits are given as dicts: date (ISO, UTC), author 'Name <email>',
    files {path: str|bytes (None deletes)}, message, optional branch (a side branch off the current tip)."""
    repo = Path(tmp)
    git(repo, "init", "-q", "-b", branch)
    for c in commits:
        side = c.get("branch")
        if side:
            git(repo, "checkout", "-q", "-B", side)
        for path, body in c["files"].items():
            f = repo / path
            if body is None:
                git(repo, "rm", "-q", "-f", path)
                continue
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(body if isinstance(body, bytes) else body.encode())
            git(repo, "add", "-f", path)
        name, email = c.get("author", "Ada Lovelace <ada@example.org>").rstrip(">").split(" <")
        env = {"GIT_AUTHOR_DATE": c["date"], "GIT_COMMITTER_DATE": c["date"],
               "GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": email,
               "GIT_COMMITTER_NAME": name, "GIT_COMMITTER_EMAIL": email}
        git(repo, "commit", "-q", "--allow-empty", "-m", c.get("message", "change"), env=env)
        if side:
            git(repo, "checkout", "-q", branch)
    return repo


class Classify(unittest.TestCase):
    def test_python_is_code(self):
        self.assertEqual(yic.classify("src/app.py"), ("Python", "code"))

    def test_test_paths_are_tests(self):
        for p in ("tests/foo.py", "pkg/__tests__/a.ts", "foo.test.ts", "foo.spec.js", "foo_test.go"):
            self.assertEqual(yic.classify(p)[1], "test", p)

    def test_markdown_is_not_code(self):
        self.assertIsNone(yic.classify("README.md"))

    def test_vendor_build_minified_generated_are_skipped_with_a_reason(self):
        for p in ("node_modules/x.js", "dist/a.js", "a.min.js", "types.d.ts", "x_pb2.py", "vendor/lib.py"):
            self.assertIsNotNone(yic.exclusion_reason(p), p)
            self.assertIsNone(yic.classify(p), p)

    def test_ordinary_source_has_no_exclusion_reason(self):
        self.assertIsNone(yic.exclusion_reason("src/app.py"))


class Shape(unittest.TestCase):
    def test_build_report_has_every_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp, [{"date": "2026-03-01T10:00:00Z", "files": {"a.py": "x = 1\n"}}])
            report = yic.build_report(repo, 2026)
        self.assertEqual(report["schema"], 1)
        self.assertEqual(SHAPE_KEYS - set(report), set())
        self.assertEqual(len(report["months"]), 12)


if __name__ == "__main__":
    unittest.main()
