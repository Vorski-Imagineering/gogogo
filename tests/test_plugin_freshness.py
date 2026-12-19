#!/usr/bin/env python3
"""Tests for plugin_freshness.py: the note that says the installed gogogo is behind.

GitHub is never called: `run` is a stand-in, and each case builds a folder shaped
`<tmp>/<marketplace>/<plugin>/<hex>/.claude-plugin/plugin.json`.

    python3 -m unittest tests.test_plugin_freshness
"""

import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "plugins" / "gogogo" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import plugin_freshness  # noqa: E402

REPO_URL = "https://github.com/someone/thing"


def install(name="116bc6452d66", manifest=None, project_enabled=None):
    tmp = Path(tempfile.mkdtemp()).resolve()
    root = tmp / "cache" / "vorski-skills" / "gogogo" / name
    (root / ".claude-plugin").mkdir(parents=True)
    if manifest is None:
        manifest = {"name": "gogogo", "repository": REPO_URL}
    if manifest is not False:
        (root / ".claude-plugin" / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")
    project = tmp / "project"
    project.mkdir()
    if project_enabled:
        (project / ".claude").mkdir()
        (project / ".claude" / "settings.json").write_text(
            json.dumps({"enabledPlugins": {"gogogo@vorski-skills": True}}), encoding="utf-8")
    return root, project


class Gh:
    def __init__(self, out="11\n", code=0, raises=None):
        self.out, self.code, self.raises, self.calls = out, code, raises, []

    def __call__(self, cmd, **kw):
        self.calls.append(cmd)
        self.kwargs = kw
        if self.raises:
            raise self.raises
        return subprocess.CompletedProcess(cmd, self.code, self.out, "")


class Note(unittest.TestCase):
    def test_a_behind_project_install_names_the_commands(self):
        root, project = install(project_enabled=True)
        gh = Gh("11\n")
        self.assertEqual(
            plugin_freshness.freshness(root, project, gh),
            "gogogo 116bc64 is 11 commits behind: run claude plugin marketplace update vorski-skills && "
            "claude plugin update gogogo@vorski-skills --scope project, then restart")
        self.assertIn("repos/someone/thing/compare/116bc6452d66...HEAD", gh.calls[0])

    def test_scope_is_user_without_project_settings_and_one_commit_is_singular(self):
        root, project = install()
        line = plugin_freshness.freshness(root, project, Gh("1\n"))
        self.assertIn("1 commit behind", line)
        self.assertTrue(line.endswith("--scope user, then restart"))

    def test_a_current_install_says_nothing(self):
        root, project = install()
        self.assertIsNone(plugin_freshness.freshness(root, project, Gh("0\n")))

    def test_a_working_tree_is_not_checked_and_reads_nothing(self):
        root, project = install(name="gogogo")
        gh = Gh("11\n")
        self.assertIsNone(plugin_freshness.freshness(root, project, gh))
        self.assertEqual(gh.calls, [])

    def test_a_failed_read_says_nothing(self):
        root, project = install()
        for gh in (Gh(code=1), Gh(raises=subprocess.TimeoutExpired("gh", 1)), Gh(raises=OSError("no gh")), Gh("null\n")):
            self.assertIsNone(plugin_freshness.freshness(root, project, gh))

    def test_a_manifest_without_a_github_repository_reads_nothing(self):
        for manifest in (False, {"name": "gogogo"}, {"repository": "https://example.com/a/b"}):
            root, project = install(manifest=manifest)
            gh = Gh()
            self.assertIsNone(plugin_freshness.freshness(root, project, gh))
            self.assertEqual(gh.calls, [])

    def test_the_gh_call_is_exact_and_gets_a_ten_second_limit(self):
        root, project = install()
        gh = Gh("2\n")
        plugin_freshness.freshness(root, project, gh)
        self.assertEqual(gh.calls, [["gh", "api", "repos/someone/thing/compare/116bc6452d66...HEAD",
                                     "--jq", ".ahead_by"]])
        self.assertEqual(gh.kwargs, {"capture_output": True, "text": True, "timeout": 10})

    def test_a_plugin_not_enabled_for_the_project_is_updated_at_user_scope(self):
        root, project = install(project_enabled=True)
        settings = project / ".claude" / "settings.json"
        settings.write_text(json.dumps({"enabledPlugins": {"gogogo@vorski-skills": False}}), encoding="utf-8")
        self.assertTrue(plugin_freshness.freshness(root, project, Gh("2\n")).endswith("--scope user, then restart"))

    def test_main_prints_the_note_for_its_own_folder_and_the_project_folder(self):
        out = io.StringIO()
        with mock.patch.object(plugin_freshness, "freshness", return_value="NOTE") as fresh, \
                mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": "/some/project"}), redirect_stdout(out):
            code = plugin_freshness.main()
        self.assertEqual((code, out.getvalue()), (0, "NOTE\n"))
        self.assertEqual(fresh.call_args.args, (SCRIPTS.parent, Path("/some/project")))

    def test_run_as_a_script_in_an_install_folder_prints_the_note(self):
        root, project = install(project_enabled=True)
        (root / "scripts").mkdir()
        (root / "scripts" / "plugin_freshness.py").write_text(
            (SCRIPTS / "plugin_freshness.py").read_text(encoding="utf-8"), encoding="utf-8")
        bin_dir = project.parent / "bin"
        bin_dir.mkdir()
        fake = bin_dir / "gh"
        fake.write_text("#!/bin/sh\necho 3\n", encoding="utf-8")
        fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
        env = dict(os.environ, CLAUDE_PROJECT_DIR=str(project), PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
        done = subprocess.run([sys.executable, str(root / "scripts" / "plugin_freshness.py")],
                              capture_output=True, text=True, env=env, timeout=30)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(done.stdout, "gogogo 116bc64 is 3 commits behind: run claude plugin marketplace update "
                         "vorski-skills && claude plugin update gogogo@vorski-skills --scope project, then restart\n")

    def test_main_never_prints_a_traceback_or_fails(self):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(plugin_freshness, "freshness", side_effect=RuntimeError("boom")), \
                redirect_stdout(out), redirect_stderr(err):
            code = plugin_freshness.main()
        self.assertEqual((code, out.getvalue()), (0, ""))
        self.assertIn("boom", err.getvalue())

    def test_the_script_names_no_repository(self):
        text = (SCRIPTS / "plugin_freshness.py").read_text(encoding="utf-8").lower()
        self.assertNotIn("vorski", text)


if __name__ == "__main__":
    unittest.main()
