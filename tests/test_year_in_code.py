#!/usr/bin/env python3
"""Tests for plugins/gogogo/scripts/year_in_code.py, the one-repository year report.

    python3 -m unittest tests.test_year_in_code
"""

import datetime
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "plugins" / "gogogo" / "scripts" / "year_in_code.py"
sys.path.insert(0, str(ROOT / "plugins" / "gogogo" / "scripts"))

import year_in_code as yic  # noqa: E402

SHAPE_KEYS = {"schema", "year", "repo", "first_commit", "started_in_year", "months", "activity", "days",
              "survive", "churn", "people", "ai_marker", "unmerged", "delivered", "excluded", "imported"}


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
            if git(repo, "rev-parse", "--verify", "-q", side, check=False).strip():
                git(repo, "checkout", "-q", side)
            else:
                git(repo, "checkout", "-q", "-b", side)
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


def lines_of(n, prefix="x"):
    return "".join(f"{prefix}{i} = {i}\n" for i in range(n))


def total(rows, key="lines"):
    return sum(r[key] for r in rows)


class Surviving(unittest.TestCase):
    def report(self, commits, year=2026, **kw):
        with tempfile.TemporaryDirectory() as tmp:
            return yic.build_report(make_repo(tmp, commits, **kw), year)

    def test_counts_only_lines_blamed_to_the_year(self):
        r = self.report([
            {"date": "2025-06-01T10:00:00Z", "files": {"a.py": "a = 1\n"}},
            {"date": "2026-02-01T10:00:00Z", "files": {"a.py": "a = 1\nb = 2\nc = 3\n"}},
        ])
        self.assertEqual(total(r["survive"]), 2)
        self.assertEqual({(x["language"], x["kind"]) for x in r["survive"]}, {("Python", "code")})

    def test_year_all_counts_every_line(self):
        r = self.report([
            {"date": "2025-06-01T10:00:00Z", "files": {"a.py": "a = 1\n"}},
            {"date": "2026-02-01T10:00:00Z", "files": {"a.py": "a = 1\nb = 2\n"}},
        ], year="all")
        self.assertEqual(total(r["survive"]), 2)

    def test_year_boundary_is_utc(self):
        commits = [
            {"date": "2026-12-31T23:30:00Z", "files": {"b.py": "b = 1\n"}},
            {"date": "2027-01-01T00:00:00Z", "files": {"c.py": "c = 1\n"}},
        ]
        self.assertEqual(total(self.report(commits, 2026)["survive"]), 1)
        self.assertEqual(total(self.report(commits, 2027)["survive"]), 1)

    def test_blank_lines_are_not_counted(self):
        r = self.report([{"date": "2026-02-01T10:00:00Z", "files": {"a.py": "a = 1\n\n\nb = 2\n"}}])
        self.assertEqual(total(r["survive"]), 2)

    def test_test_files_are_kind_test(self):
        r = self.report([{"date": "2026-02-01T10:00:00Z", "files": {"tests/t.py": "t = 1\n", "a.py": "a = 1\n"}}])
        self.assertEqual({x["kind"] for x in r["survive"]}, {"test", "code"})

    def test_each_row_carries_its_blob(self):
        r = self.report([{"date": "2026-02-01T10:00:00Z", "files": {"a.py": "a = 1\n"}}])
        self.assertRegex(r["survive"][0]["blob"], r"^[0-9a-f]{40}$")

    def test_minified_and_duplicate_files_are_listed_as_excluded_not_counted(self):
        long_line = "var a=" + "1+" * 300 + "1;\n"
        r = self.report([{"date": "2026-02-01T10:00:00Z", "files": {
            "app.js": long_line, "x/one.py": "a = 1\nb = 2\n", "x/two.py": "a = 1\nb = 2\n",
            "node_modules/dep.js": "var d = 1;\n"}}])
        self.assertEqual(total(r["survive"]), 2)
        reasons = {e["reason"]: e for e in r["excluded"]}
        self.assertEqual(reasons["minified (very long lines)"]["files"], 1)
        self.assertEqual(reasons["duplicate files"]["lines"], 2)
        self.assertEqual(reasons["dependencies and build output"]["files"], 1)

    def test_saved_or_scraped_content_is_excluded_by_folder(self):
        r = self.report([{"date": "2026-02-01T10:00:00Z", "files": {
            "research/page1.html": "<p>x</p>\n", "src/index.html": "<p>y</p>\n"}}])
        self.assertEqual(total(r["survive"]), 1)
        self.assertIn("saved or scraped content", {e["reason"] for e in r["excluded"]})

    def test_ignore_file_excludes_matching_paths(self):
        r = self.report([{"date": "2026-02-01T10:00:00Z", "files": {
            ".year-in-code-ignore": "# data\ndata/*\n", "data/big.py": "a = 1\n", "a.py": "a = 1\nb = 2\n"}}])
        self.assertEqual(total(r["survive"]), 2)
        self.assertIn("ignored by .year-in-code-ignore", {e["reason"] for e in r["excluded"]})

    def test_binary_and_non_utf8_files_do_not_raise(self):
        r = self.report([{"date": "2026-02-01T10:00:00Z", "files": {
            "bad.py": b"x = '\xff\xfe'\ny = 2\n", "blob.js": b"\x00\x01\x02\n", "ok.py": "a = 1\n"}}])
        self.assertGreaterEqual(total(r["survive"]), 1)

    def test_no_commits_in_the_year_gives_zeros(self):
        r = self.report([{"date": "2025-06-01T10:00:00Z", "files": {"a.py": "a = 1\n"}}])
        self.assertEqual(r["survive"], [])
        self.assertEqual(r["activity"]["commits"], 0)
        self.assertIsNone(r["activity"]["busiest_month"])
        self.assertEqual(r["first_commit"], "2025-06-01")
        self.assertFalse(r["started_in_year"])


class ChurnAndActivity(unittest.TestCase):
    def report(self, commits, year=2026, **kw):
        with tempfile.TemporaryDirectory() as tmp:
            return yic.build_report(make_repo(tmp, commits, **kw), year)

    def test_churn_counts_added_and_removed_in_the_year(self):
        r = self.report([
            {"date": "2025-06-01T10:00:00Z", "files": {"a.py": lines_of(3)}},
            {"date": "2026-02-01T10:00:00Z", "files": {"a.py": lines_of(3).replace("x0 = 0", "y = 9") + "z = 1\n"}},
        ])
        self.assertEqual((total(r["churn"], "added"), total(r["churn"], "removed")), (2, 1))
        self.assertEqual(r["months"][1]["added"], 2)

    def test_started_in_year_and_first_commit(self):
        r = self.report([{"date": "2026-02-01T10:00:00Z", "files": {"a.py": "a = 1\n"}}])
        self.assertTrue(r["started_in_year"])
        self.assertEqual(r["first_commit"], "2026-02-01")

    def test_longest_streak_and_busiest_month(self):
        days = ["2026-03-01", "2026-03-02", "2026-03-03", "2026-03-10", "2026-04-01"]
        r = self.report([{"date": f"{d}T10:00:00Z", "files": {"a.py": f"a = {i}\n"}} for i, d in enumerate(days)])
        self.assertEqual(r["activity"], {"commits": 5, "active_days": 5, "longest_streak": 3, "busiest_month": "2026-03"})
        self.assertEqual(r["months"][2]["commits"], 4)
        self.assertEqual(r["months"][2]["active_days"], 4)

    def test_mailmap_merges_two_emails_into_one_person(self):
        r = self.report([
            {"date": "2026-02-01T10:00:00Z", "author": "Ada <ada@home.example>", "files": {
                ".mailmap": "Ada Lovelace <ada@example.org> <ada@home.example>\nAda Lovelace <ada@example.org> <ada@work.example>\n",
                "a.py": "a = 1\n"}},
            {"date": "2026-02-02T10:00:00Z", "author": "Ada <ada@work.example>", "files": {"b.py": "b = 1\n"}},
        ])
        self.assertEqual([p["name"] for p in r["people"]], ["Ada Lovelace"])
        self.assertEqual(r["people"][0]["commits"], 2)
        self.assertEqual({x["person"] for x in r["survive"]}, {"Ada Lovelace"})

    def test_bots_are_marked(self):
        r = self.report([
            {"date": "2026-02-01T10:00:00Z", "author": "dependabot[bot] <1+d@users.noreply.github.com>", "files": {"a.py": "a = 1\n"}},
            {"date": "2026-02-02T10:00:00Z", "files": {"b.py": "b = 1\n"}},
        ])
        self.assertEqual({p["name"]: p["bot"] for p in r["people"]},
                         {"dependabot[bot]": True, "Ada Lovelace": False})

    def test_report_holds_no_email_address(self):
        r = self.report([{"date": "2026-02-01T10:00:00Z", "files": {"a.py": "a = 1\n"}}])
        self.assertNotIn("@", json.dumps(r))

    def test_without_origin_head_prefers_main_over_a_checked_out_feature_branch(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp, [{"date": "2026-02-01T10:00:00Z", "files": {"a.py": "a = 1\n"}},
                                   {"date": "2026-02-02T10:00:00Z", "files": {"b.py": "b = 1\n"}, "branch": "feature"}])
            git(repo, "checkout", "-q", "feature")
            r = yic.build_report(repo, 2026)
        self.assertEqual(r["repo"]["branch"], "main")
        self.assertEqual(r["activity"]["commits"], 1)
        self.assertEqual(r["unmerged"]["commits"], 1)

    def test_no_origin_falls_back_to_the_current_branch(self):
        r = self.report([{"date": "2026-02-01T10:00:00Z", "files": {"a.py": "a = 1\n"}}], branch="trunk")
        self.assertEqual(r["repo"]["branch"], "trunk")
        self.assertIsNone(r["repo"]["remote"])
        self.assertRegex(r["repo"]["head"], r"^[0-9a-f]{40}$")


TAG_ENV = {"GIT_COMMITTER_NAME": "Ada", "GIT_COMMITTER_EMAIL": "ada@example.org"}


class AiMarkerUnmergedDelivered(unittest.TestCase):
    def test_ai_marker_counts_co_author_trailers_in_the_year(self):
        marked = ["x\n\nCo-Authored-By: Claude Opus 5 <noreply@anthropic.com>",
                  "x\n\nCo-authored-by: Codex <a@b.example>", "x\n\nCo-Authored-By: GitHub Copilot <c@d.example>",
                  "x\n\nCo-Authored-By: Cursor Agent <e@f.example>", "x\n\n\U0001F916 Generated with [Claude Code](https://claude.com/claude-code)"]
        commits = [{"date": f"2026-02-0{i + 1}T10:00:00Z", "message": m, "files": {f"f{i}.py": "a = 1\n"}}
                   for i, m in enumerate(marked)]
        commits += [{"date": "2026-03-01T10:00:00Z", "message": "plain", "files": {"p.py": "a = 1\n"}},
                    {"date": "2025-03-01T10:00:00Z", "message": "Co-Authored-By: Claude <n@a.example>", "files": {"q.py": "a = 1\n"}}]
        with tempfile.TemporaryDirectory() as tmp:
            r = yic.build_report(make_repo(tmp, commits), 2026)
        self.assertEqual(r["ai_marker"], {"commits": 5, "of": 6})

    def test_unmerged_branch_commits_are_listed_not_counted(self):
        commits = [
            {"date": "2026-02-01T10:00:00Z", "files": {"a.py": "a = 1\n"}},
            {"date": "2026-02-02T10:00:00Z", "files": {"b.py": "b = 1\n"}, "branch": "feature"},
            {"date": "2026-02-03T10:00:00Z", "files": {"c.py": "c = 1\n"}, "branch": "feature"},
            {"date": "2025-02-03T10:00:00Z", "files": {"d.py": "d = 1\n"}, "branch": "feature"},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            r = yic.build_report(make_repo(tmp, commits), 2026)
        self.assertEqual(r["unmerged"], {"commits": 2})
        self.assertEqual(r["activity"]["commits"], 1)

    def test_releases_are_the_tags_made_in_the_year(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp, [{"date": "2026-02-01T10:00:00Z", "files": {"a.py": "a = 1\n"}}])
            git(repo, "tag", "-a", "v1", "-m", "v1", env=dict(TAG_ENV, GIT_COMMITTER_DATE="2025-12-31T23:00:00Z"))
            git(repo, "tag", "-a", "v2", "-m", "v2", env=dict(TAG_ENV, GIT_COMMITTER_DATE="2026-06-01T10:00:00Z"))
            r = yic.build_report(repo, 2026)
        self.assertEqual(r["delivered"], {"available": False, "prs_merged": None, "issues_closed": None, "releases": 1})

    def gh_runner(self, answers):
        def run(repo, args):
            return answers.get(args[0])
        return run

    def delivered(self, runner):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp, [{"date": "2026-02-01T10:00:00Z", "files": {"a.py": "a = 1\n"}}])
            return yic.build_report(repo, 2026, use_gh=True, runner=runner)["delivered"]

    def test_delivered_parses_gh_json(self):
        d = self.delivered(self.gh_runner({
            "pr": json.dumps([{"mergedAt": "2026-03-01T10:00:00Z"}, {"mergedAt": "2025-12-31T23:59:59Z"}]),
            "issue": json.dumps([{"closedAt": "2026-04-01T00:00:00Z", "stateReason": "COMPLETED"},
                                 {"closedAt": "2026-04-02T00:00:00Z", "stateReason": "NOT_PLANNED"},
                                 {"closedAt": "2025-01-01T00:00:00Z", "stateReason": "COMPLETED"}])}))
        self.assertEqual((d["available"], d["prs_merged"], d["issues_closed"]), (True, 1, 1))

    def test_delivered_not_available_when_gh_fails(self):
        d = self.delivered(self.gh_runner({}))
        self.assertEqual((d["available"], d["prs_merged"], d["issues_closed"]), (False, None, None))

    def test_delivered_not_available_with_no_gh_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp, [{"date": "2026-02-01T10:00:00Z", "files": {"a.py": "a = 1\n"}}])
            r = yic.build_report(repo, 2026, use_gh=False, runner=lambda *_: self.fail("gh must not run"))
        self.assertFalse(r["delivered"]["available"])


class Output(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        folder = Path(self.tmp.name) / "r"
        folder.mkdir()
        self.repo = make_repo(folder, [
            {"date": "2026-02-01T10:00:00Z", "message": "x\n\nCo-Authored-By: Claude <n@a.example>",
             "files": {"a.py": lines_of(4), "tests/t.py": "t = 1\n", "node_modules/d.js": "var d;\n"}}])

    def test_markdown_has_its_sections_and_no_email(self):
        md = yic.render_markdown(yic.build_report(self.repo, 2026))
        for heading in ("# Year in code: r, 2026", "## Highlights", "## By month", "## By language",
                        "## People", "## Delivered", "## Left out"):
            self.assertIn(heading, md)
        self.assertNotIn("@", md)
        self.assertIn("trailer", md)
        self.assertIn("overstates", md)

    def test_markdown_for_a_year_with_no_activity_says_so(self):
        md = yic.render_markdown(yic.build_report(self.repo, 2024))
        self.assertIn("No commits in 2024", md)

    def run_cli(self, *args):
        return subprocess.run([sys.executable, str(SCRIPT), "--repo", str(self.repo), "--no-gh", *args],
                              capture_output=True, text=True)

    def test_cli_prints_json_to_stdout_by_default(self):
        done = self.run_cli("--year", "2026")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout)["year"], 2026)

    def test_cli_writes_json_and_markdown_files(self):
        out = Path(self.tmp.name)
        done = self.run_cli("--year", "all", "--json", str(out / "r.json"), "--markdown", str(out / "r.md"))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads((out / "r.json").read_text())["year"], "all")
        self.assertTrue((out / "r.md").read_text().startswith("# Year in code"))

    def test_cli_rejects_a_year_that_is_not_a_number_or_all(self):
        self.assertNotEqual(self.run_cli("--year", "soon").returncode, 0)


# --- what the tables and thresholds say, pinned independently of the module ------------

LANGUAGE_BY_EXTENSION = {
    "py": "Python", "js": "JavaScript", "mjs": "JavaScript", "cjs": "JavaScript", "jsx": "JavaScript",
    "ts": "TypeScript", "tsx": "TypeScript", "go": "Go", "rs": "Rust", "swift": "Swift", "java": "Java",
    "kt": "Kotlin", "c": "C/C++", "cc": "C/C++", "cpp": "C/C++", "h": "C/C++", "hpp": "C/C++",
    "cs": "C#", "rb": "Ruby", "php": "PHP", "sh": "Shell", "bash": "Shell", "zsh": "Shell",
    "sql": "SQL", "html": "HTML", "htm": "HTML", "css": "CSS", "scss": "CSS", "vue": "Vue",
    "svelte": "Svelte", "astro": "Astro", "dart": "Dart", "tf": "Terraform", "sol": "Solidity",
    "lua": "Lua", "pl": "Perl", "r": "R", "m": "Objective-C", "ps1": "PowerShell",
    "liquid": "Templates", "j2": "Templates", "njk": "Templates", "twig": "Templates", "hbs": "Templates",
}
SAVED_FOLDERS = ["research", "scraped", "scrape", "saved", "saved-pages", "snapshots", "mirror",
                 "crawl", "crawled", "wayback"]


class Tables(unittest.TestCase):
    def test_every_extension_maps_to_its_language(self):
        for ext, language in LANGUAGE_BY_EXTENSION.items():
            self.assertEqual(yic.classify(f"src/x.{ext}"), (language, "code"), ext)

    def test_extension_rules(self):
        self.assertEqual(yic.classify("src/X.PY"), ("Python", "code"))
        self.assertEqual(yic.classify("a.b.py"), ("Python", "code"))
        self.assertIsNone(yic.classify("Makefile"))
        self.assertIsNone(yic.classify("dir.py/Makefile"))
        self.assertIsNone(yic.classify("notes.txt"))

    def test_every_saved_folder_leaves_out_its_markup_and_only_its_markup(self):
        for folder in SAVED_FOLDERS:
            for ext in ("html", "htm", "css", "js"):
                self.assertEqual(yic.exclusion_reason(f"{folder}/p.{ext}"), "saved or scraped content", f"{folder} {ext}")
            self.assertIsNone(yic.exclusion_reason(f"{folder}/analysis.py"), folder)
        self.assertIsNone(yic.exclusion_reason("src/p.html"))
        self.assertEqual(yic.exclusion_reason("src/deep/research/p.html"), "saved or scraped content")

    def test_test_folders_and_file_names(self):
        for path in ("test/a.py", "tests/a.py", "x/__tests__/a.ts", "a_test.go", "a.test.ts", "a.spec.js", "test_a.py"):
            self.assertEqual(yic.classify(path)[1], "test", path)
        for path in ("a.py", "latest/a.py", "contest.py", "x/test_data/a.py"):
            self.assertEqual(yic.classify(path)[1], "code", path)

    def test_exclusion_reasons(self):
        for path, reason in (("node_modules/x.js", "dependencies and build output"), ("a.min.js", "minified files"),
                             ("a-bundle.js", "minified files"), ("types.d.ts", "type declaration files"),
                             ("x_pb2.py", "generated files"), ("src/generated/a.py", "generated files")):
            self.assertEqual(yic.exclusion_reason(path), reason, path)
        self.assertEqual(yic.exclusion_reason("data/a.py", ["data/*"]), "ignored by .year-in-code-ignore")
        self.assertIsNone(yic.exclusion_reason("src/a.py", ["data/*"]))

    def test_bots(self):
        for name in ("dependabot[bot]", "renovate", "github-actions", "Copilot", "claude[bot]"):
            self.assertTrue(yic.is_bot(name), name)
        for name in ("Ada Lovelace", "Robot Ross"):
            self.assertFalse(yic.is_bot(name), name)


def snapshot(tmp, commits, year=2026, **kw):
    return yic.build_report(make_repo(tmp, commits), year, **kw)


class Thresholds(unittest.TestCase):
    def counted(self, length):
        with tempfile.TemporaryDirectory() as tmp:
            r = snapshot(tmp, [{"date": "2026-02-01T10:00:00Z", "files": {"a.js": "x" * length + "\n"}}])
        return total(r["survive"]), r["excluded"]

    def test_a_mean_line_of_300_characters_is_counted_and_301_is_minified(self):
        self.assertEqual(self.counted(300), (1, []))
        lines, excluded = self.counted(301)
        self.assertEqual((lines, excluded), (0, [{"reason": "minified (very long lines)", "files": 1, "lines": 1}]))

    def test_a_binary_file_is_listed_with_its_line_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = snapshot(tmp, [{"date": "2026-02-01T10:00:00Z", "files": {"b.js": b"\x00\x01\x02\nfoo\n\n"}}])
        self.assertEqual((r["survive"], r["excluded"]), ([], [{"reason": "binary files", "files": 1, "lines": 2}]))

    def test_a_binary_file_does_not_stop_the_files_after_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = snapshot(tmp, [{"date": "2026-02-01T10:00:00Z", "files": {
                "a.js": b"\x00\x01\n", "b.py": "a = 1\nb = 2\n", "c.py": "c = 1\n"}}])
        self.assertEqual(total(r["survive"]), 3)
        self.assertEqual(r["excluded"], [{"reason": "binary files", "files": 1, "lines": 1}])

    def test_the_mean_line_length_is_over_all_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = snapshot(tmp, [{"date": "2026-02-01T10:00:00Z", "files": {
                "even.js": ("x" * 200 + "\n") * 3, "skewed.js": "y" * 1000 + "\nz\nz\n"}}])
        self.assertEqual(total(r["survive"]), 3)
        self.assertEqual(r["excluded"], [{"reason": "minified (very long lines)", "files": 1, "lines": 3}])

    def test_each_excluded_file_adds_to_its_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = snapshot(tmp, [{"date": "2026-02-01T10:00:00Z", "files": {
                "node_modules/a.js": "1\n2\n", "node_modules/b.js": "3\n"}}])
        self.assertEqual(r["excluded"], [{"reason": "dependencies and build output", "files": 2, "lines": 3}])

    def test_symlinks_are_skipped_and_executables_counted(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp, [{"date": "2026-02-01T10:00:00Z", "files": {"b.py": "b = 1\n", "c.py": "c = 1\n"}}])
            (repo / "a_link.py").symlink_to("b.py")
            git(repo, "add", "a_link.py")
            git(repo, "update-index", "--chmod=+x", "c.py")
            git(repo, "-c", "user.name=A", "-c", "user.email=a@x", "commit", "-q", "-m", "x",
                env={"GIT_AUTHOR_DATE": "2026-02-02T10:00:00Z", "GIT_COMMITTER_DATE": "2026-02-02T10:00:00Z"})
            r = yic.build_report(repo, 2026)
        self.assertEqual(total(r["survive"]), 2)

    def test_an_ignore_file_that_is_not_utf8_is_still_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = snapshot(tmp, [{"date": "2026-02-01T10:00:00Z", "files": {
                ".year-in-code-ignore": b"# caf\xe9\ndata/*\n", "data/x.py": "a = 1\n", "a.py": "a = 1\nb = 2\n"}}])
        self.assertEqual(total(r["survive"]), 2)

    def test_an_excluded_file_that_is_not_utf8_is_still_sized(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = snapshot(tmp, [{"date": "2026-02-01T10:00:00Z", "files": {"node_modules/b.js": b"\xff\xfe\nx\n"}}])
        self.assertEqual(r["excluded"], [{"reason": "dependencies and build output", "files": 1, "lines": 2}])

    def test_a_file_in_an_ignored_comment_line_is_not_an_ignore_rule(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = snapshot(tmp, [{"date": "2026-02-01T10:00:00Z", "files": {
                ".year-in-code-ignore": "#*\n\n", "#note.py": "a = 1\n"}}])
        self.assertEqual(total(r["survive"]), 1)

    def test_exclusions_are_listed_largest_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = snapshot(tmp, [{"date": "2026-02-01T10:00:00Z", "files": {
                "app.js": "x" * 400 + "\n", "a/one.py": "a = 1\nb = 2\n", "a/two.py": "a = 1\nb = 2\n",
                "node_modules/d.js": "1\n2\n3\n4\n5\n"}}])
        self.assertEqual([e["reason"] for e in r["excluded"]],
                         ["dependencies and build output", "duplicate files", "minified (very long lines)"])
        self.assertEqual([e["lines"] for e in r["excluded"]], [5, 2, 1])


class Counting(unittest.TestCase):
    def test_churn_accumulates_by_language_kind_and_person(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = snapshot(tmp, [
                {"date": "2026-02-01T10:00:00Z", "files": {"a.py": lines_of(3), "tests/t.py": "t = 1\n"}},
                {"date": "2026-02-02T10:00:00Z", "files": {"a.py": lines_of(3).replace("x0 = 0", "y = 9") + "z = 1\n" + "w = 1\n"}},
            ])
        self.assertEqual(r["churn"], [
            {"language": "Python", "kind": "code", "person": "Ada Lovelace", "added": 6, "removed": 1},
            {"language": "Python", "kind": "test", "person": "Ada Lovelace", "added": 1, "removed": 0}])
        self.assertEqual((r["months"][1]["added"], r["months"][1]["removed"]), (7, 1))
        self.assertEqual(r["days"], ["2026-02-01", "2026-02-02"])

    def test_the_month_with_most_commits_is_the_busiest_even_when_it_is_the_later_one(self):
        commits = [{"date": f"{d}T10:00:00Z", "files": {"a.py": f"a = {i}\n"}} for i, d in enumerate(
            ["2026-03-01", "2026-03-02", "2026-04-01", "2026-04-02", "2026-04-03"])]
        with tempfile.TemporaryDirectory() as tmp:
            r = snapshot(tmp, commits)
        self.assertEqual(r["activity"]["busiest_month"], "2026-04")
        self.assertEqual((r["months"][2]["commits"], r["months"][3]["commits"]), (2, 3))

    def test_a_run_needs_consecutive_days(self):
        commits = [{"date": f"{d}T10:00:00Z", "files": {"a.py": f"a = {i}\n"}}
                   for i, d in enumerate(["2026-03-01", "2026-03-03", "2026-03-05"])]
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(snapshot(tmp, commits)["activity"]["longest_streak"], 1)

    def test_people_are_listed_by_commits_then_name(self):
        commits = [
            {"date": "2026-02-01T10:00:00Z", "author": "Zed <z@example.org>", "files": {"a.py": "a = 1\n"}},
            {"date": "2026-02-02T10:00:00Z", "author": "Zed <z@example.org>", "files": {"b.py": "b = 1\n"}},
            {"date": "2026-03-02T10:00:00Z", "author": "Amy <a@example.org>", "files": {"c.py": "c = 1\n"}},
            {"date": "2026-03-03T10:00:00Z", "author": "Bob <b@example.org>", "files": {"d.py": "d = 1\n"}},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            r = snapshot(tmp, commits)
        self.assertEqual([(p["name"], p["commits"]) for p in r["people"]], [("Zed", 2), ("Amy", 1), ("Bob", 1)])

    def test_commits_outside_the_year_do_not_hide_the_ones_inside_it(self):
        commits = [{"date": "2025-06-01T10:00:00Z", "files": {"a.py": "a = 1\n"}},
                   {"date": "2026-06-01T10:00:00Z", "files": {"b.py": "b = 1\n"}},
                   {"date": "2027-02-01T10:00:00Z", "files": {"c.py": "c = 1\n", "d.py": "d = 1\n"}}]
        with tempfile.TemporaryDirectory() as tmp:
            r = snapshot(tmp, commits)
        self.assertEqual((r["activity"]["commits"], total(r["churn"], "added"), total(r["survive"])), (1, 1, 1))

    def test_files_that_are_not_code_do_not_hide_the_code_after_them(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = snapshot(tmp, [{"date": "2026-02-01T10:00:00Z", "files": {"README.md": "# x\n", "src/a.py": "a = 1\n"}}])
        self.assertEqual(total(r["churn"], "added"), 1)

    def test_a_name_with_a_tab_in_it_is_kept_whole(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = snapshot(tmp, [{"date": "2026-02-01T10:00:00Z", "author": "Ada\tLovelace <a@x.example>", "files": {"a.py": "a = 1\n"}}])
        self.assertEqual([p["name"] for p in r["people"]], ["Ada\tLovelace"])

    def test_started_in_year_is_false_for_all_years_and_for_an_older_repo(self):
        commits = [{"date": "2026-02-01T10:00:00Z", "files": {"a.py": "a = 1\n"}}]
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp, commits)
            self.assertTrue(yic.build_report(repo, 2026)["started_in_year"])
            self.assertFalse(yic.build_report(repo, "all")["started_in_year"])
            self.assertFalse(yic.build_report(repo, 2027)["started_in_year"])

    def test_all_years_has_one_row_of_months_and_counts_everything(self):
        commits = [{"date": "2025-02-01T10:00:00Z", "files": {"a.py": "a = 1\n"}},
                   {"date": "2026-02-01T10:00:00Z", "files": {"b.py": "b = 1\n"}}]
        with tempfile.TemporaryDirectory() as tmp:
            r = snapshot(tmp, commits, "all")
        self.assertEqual(r["months"], [{"month": "all", "commits": 2, "active_days": 2, "added": 2, "removed": 0}])
        self.assertEqual(r["activity"]["busiest_month"] in ("2025-02", "2026-02"), True)

    def test_a_year_without_commits_is_all_zeros(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = snapshot(tmp, [{"date": "2025-06-01T10:00:00Z", "files": {"a.py": "a = 1\n"}}])
        self.assertEqual(r["activity"], {"commits": 0, "active_days": 0, "longest_streak": 0, "busiest_month": None})
        self.assertEqual(r["months"][0], {"month": "2026-01", "commits": 0, "active_days": 0, "added": 0, "removed": 0})
        self.assertEqual((r["ai_marker"], r["unmerged"], r["days"]), ({"commits": 0, "of": 0}, {"commits": 0}, []))

    def test_a_repository_with_no_commits_reports_the_empty_shape(self):
        with tempfile.TemporaryDirectory() as tmp:
            git(tmp, "init", "-q", "-b", "main")
            r = yic.build_report(Path(tmp), 2026)
        months = [{"month": f"2026-{m:02d}", "commits": 0, "active_days": 0, "added": 0, "removed": 0} for m in range(1, 13)]
        self.assertEqual(r, {
            "schema": 1, "year": 2026, "repo": {"name": Path(tmp).name, "remote": None, "branch": "main", "head": None},
            "first_commit": None, "started_in_year": False, "months": months,
            "activity": {"commits": 0, "active_days": 0, "longest_streak": 0, "busiest_month": None},
            "days": [], "survive": [], "churn": [], "people": [], "ai_marker": {"commits": 0, "of": 0},
            "unmerged": {"commits": 0},
            "delivered": {"available": False, "prs_merged": None, "issues_closed": None, "releases": None},
            "excluded": [], "imported": []})
        self.assertEqual(yic.build_report(Path(tmp), "all")["months"],
                         [{"month": "all", "commits": 0, "active_days": 0, "added": 0, "removed": 0}])


class FirstCommit(unittest.TestCase):
    """A commit without a parent that brings in a lot of code is named, and the totals keep its lines."""

    ADDING = "Adding this report to another repository's counts the files they share twice.\n"
    KEPT = "Not left out: the lines of the first commit named under Highlights are counted above."

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name

    def roots(self):
        """The branch's commits without a parent, by date."""
        out = git(self.dir, "log", "main", "--max-parents=0", "--format=%as %H").decode()
        return {line.split()[0]: line.split()[1] for line in out.splitlines()}

    def imported_then_changed(self):
        first = lines_of(3000)
        later = first.splitlines(keepends=True)[10:]
        return snapshot(self.dir, [
            {"date": "2026-02-01T10:00:00Z", "files": {"a.py": first}},
            {"date": "2026-03-01T10:00:00Z", "files": {"a.py": lines_of(10, "y") + "".join(later) + lines_of(5, "z")}}])

    def test_a_large_first_commit_is_named_and_stays_in_the_totals(self):
        r = self.imported_then_changed()
        self.assertEqual(r["imported"], [{"commit": self.roots()["2026-02-01"], "date": "2026-02-01",
                                          "added": 3000, "surviving": 2990}])
        self.assertEqual((total(r["churn"], "added"), total(r["churn"], "removed")), (3015, 10))
        self.assertEqual([m["added"] for m in r["months"][1:3]], [3000, 15])
        self.assertEqual([(x["person"], x["lines"]) for x in r["survive"]], [("Ada Lovelace", 3005)])
        self.assertEqual(set(r["survive"][0]), {"blob", "language", "kind", "person", "lines"})

    def test_a_first_commit_is_counted_over_all_its_files(self):
        r = snapshot(self.dir, [
            {"date": "2026-02-01T10:00:00Z", "files": {"a.py": lines_of(2000), "tests/t.py": lines_of(1000, "t")}},
            {"date": "2026-03-01T10:00:00Z", "files": {"b.py": lines_of(7, "b")}}])
        self.assertEqual([(i["added"], i["surviving"]) for i in r["imported"]], [(3000, 3000)])
        self.assertIn("Without it: 7 lines added and 7 surviving; 3,000 of", yic.render_markdown(r))

    def test_a_first_commit_under_the_limit_is_not_named(self):
        r = snapshot(self.dir, [{"date": "2026-02-01T10:00:00Z", "files": {"a.py": lines_of(2999)}}])
        self.assertEqual(r["imported"], [])

    def test_left_out_files_do_not_make_a_first_commit_large(self):
        for path in ("node_modules/dep.js", "notes.md"):
            with self.subTest(path), tempfile.TemporaryDirectory() as tmp:
                r = snapshot(tmp, [{"date": "2026-02-01T10:00:00Z",
                                    "files": {"a.py": lines_of(1000), path: lines_of(2000)}}])
                self.assertEqual(r["imported"], [])

    def test_only_commits_without_a_parent_are_named_and_every_one_of_them(self):
        make_repo(self.dir, [
            {"date": "2026-02-01T10:00:00Z", "files": {"a.py": "a = 1\n"}},
            {"date": "2026-02-02T10:00:00Z", "files": {"big.py": lines_of(3000, "big")}}])
        self.other_beginning("2026-04-01", "april", 3100)
        self.other_beginning("2026-03-01", "march", 3000)
        r = yic.build_report(Path(self.dir), 2026)
        roots = self.roots()
        self.assertEqual(r["imported"], [
            {"commit": roots["2026-03-01"], "date": "2026-03-01", "added": 3000, "surviving": 3000},
            {"commit": roots["2026-04-01"], "date": "2026-04-01", "added": 3100, "surviving": 3100}])
        md = yic.render_markdown(r)
        self.assertEqual(md.count("- **First commit:**"), 2)
        self.assertIn("Without it: 6,101 lines added and 6,101 surviving; 3,000 of", md)
        self.assertIn("Without it: 6,001 lines added and 6,001 surviving; 3,100 of", md)

    def other_beginning(self, day, name, n):
        env = {"GIT_AUTHOR_DATE": f"{day}T10:00:00Z", "GIT_COMMITTER_DATE": f"{day}T10:00:00Z",
               "GIT_AUTHOR_NAME": "Ada", "GIT_AUTHOR_EMAIL": "ada@example.org",
               "GIT_COMMITTER_NAME": "Ada", "GIT_COMMITTER_EMAIL": "ada@example.org"}
        git(self.dir, "checkout", "-q", "--orphan", name)
        git(self.dir, "rm", "-q", "-r", "-f", ".")
        (Path(self.dir) / f"{name}.py").write_text(lines_of(n, name))
        git(self.dir, "add", f"{name}.py")
        git(self.dir, "commit", "-q", "-m", name, env=env)
        git(self.dir, "checkout", "-q", "main")
        git(self.dir, "merge", "-q", "--allow-unrelated-histories", "-m", "join", name, env=env)

    def test_a_first_commit_is_named_only_in_the_report_of_its_year(self):
        make_repo(self.dir, [{"date": "2025-06-01T10:00:00Z", "files": {"a.py": lines_of(3000)}},
                             {"date": "2026-02-01T10:00:00Z", "files": {"b.py": "b = 1\n"}}])
        self.assertEqual(yic.build_report(Path(self.dir), 2026)["imported"], [])
        self.assertEqual([i["date"] for i in yic.build_report(Path(self.dir), "all")["imported"]], ["2025-06-01"])

    def test_the_markdown_names_a_large_first_commit(self):
        md = yic.render_markdown(self.imported_then_changed())
        lines = md.splitlines()
        at = next(i for i, line in enumerate(lines) if line.startswith("- **Churn:**"))
        self.assertEqual(lines[at + 1], f"- **First commit:** `{self.roots()['2026-02-01'][:7]}` on 2026-02-01 brought in "
                         "3,000 lines at once, which may be code from an earlier repository. Without it: 15 lines added "
                         "and 15 surviving; 2,990 of the surviving lines came with it.")
        self.assertTrue(md.endswith(f"\n\n{self.KEPT}\n\n{self.ADDING}"), md[-400:])

    def test_the_markdown_of_a_small_start_names_no_first_commit(self):
        r = snapshot(self.dir, [{"date": "2026-02-01T10:00:00Z", "files": {"a.py": lines_of(2999)}}])
        md = yic.render_markdown(r)
        self.assertNotIn("**First commit:**", md)
        self.assertNotIn("Not left out", md)
        self.assertTrue(md.endswith("\n\n" + self.ADDING), md[-400:])
        self.assertNotIn(self.ADDING, yic.render_markdown(yic.build_report(Path(self.dir), 2024)))


class BranchAndRemote(unittest.TestCase):
    def clone(self, tmp, branch="main"):
        src = Path(tmp) / "src"
        src.mkdir()
        make_repo(src, [{"date": "2026-02-01T10:00:00Z", "files": {"a.py": "a = 1\n"}}], branch=branch)
        dst = Path(tmp) / "dst"
        subprocess.run(["git", "clone", "-q", str(src), str(dst)], check=True, capture_output=True)
        return src, dst

    def test_origin_head_is_the_branch_and_local_unpushed_work_is_unmerged(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = self.clone(tmp)
            self.assertEqual(yic.Repo(dst).branch(), ("origin/main", True))
            make_repo_commit = {"date": "2026-03-01T10:00:00Z", "files": {"b.py": "b = 1\n"}}
            env = {"GIT_AUTHOR_DATE": make_repo_commit["date"], "GIT_COMMITTER_DATE": make_repo_commit["date"],
                   "GIT_AUTHOR_NAME": "Ada", "GIT_AUTHOR_EMAIL": "a@x", "GIT_COMMITTER_NAME": "Ada", "GIT_COMMITTER_EMAIL": "a@x"}
            (dst / "b.py").write_text("b = 1\n")
            git(dst, "add", "b.py")
            git(dst, "commit", "-q", "-m", "local", env=env)
            r = yic.build_report(dst, 2026)
        self.assertEqual((r["repo"]["branch"], r["activity"]["commits"], r["unmerged"]["commits"]), ("origin/main", 1, 1))
        self.assertEqual(r["repo"]["remote"], str(src))

    def test_without_origin_head_the_order_is_origin_main_origin_master_main_master_checked_out(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, dst = self.clone(tmp)
            git(dst, "remote", "set-head", "origin", "-d")
            self.assertEqual(yic.Repo(dst).branch(), ("origin/main", False))
        with tempfile.TemporaryDirectory() as tmp:
            _, dst = self.clone(tmp, branch="master")
            git(dst, "remote", "set-head", "origin", "-d")
            self.assertEqual(yic.Repo(dst).branch(), ("origin/master", False))
        with tempfile.TemporaryDirectory() as tmp:
            make_repo(tmp, [{"date": "2026-02-01T10:00:00Z", "files": {"a.py": "a = 1\n"}}], branch="master")
            self.assertEqual(yic.Repo(tmp).branch(), ("master", False))
            git(tmp, "branch", "main")
            self.assertEqual(yic.Repo(tmp).branch(), ("main", False))
        with tempfile.TemporaryDirectory() as tmp:
            make_repo(tmp, [{"date": "2026-02-01T10:00:00Z", "files": {"a.py": "a = 1\n"}},
                            {"date": "2026-02-02T10:00:00Z", "files": {"b.py": "b = 1\n"}, "branch": "feature"}], branch="master")
            git(tmp, "checkout", "-q", "feature")
            self.assertEqual(yic.Repo(tmp).branch(), ("master", False))
        with tempfile.TemporaryDirectory() as tmp:
            make_repo(tmp, [{"date": "2026-02-01T10:00:00Z", "files": {"a.py": "a = 1\n"}}], branch="trunk")
            self.assertEqual(yic.Repo(tmp).branch(), ("trunk", False))
            git(tmp, "checkout", "-q", "--detach")
            self.assertEqual(yic.Repo(tmp).branch(), ("HEAD", False))

    def test_a_remote_url_loses_its_credentials(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_repo(tmp, [{"date": "2026-02-01T10:00:00Z", "files": {"a.py": "a = 1\n"}}])
            git(tmp, "remote", "add", "origin", "https://user:secret@github.com/o/r.git")
            r = yic.build_report(Path(tmp), 2026)
        self.assertEqual(r["repo"]["remote"], "https://github.com/o/r.git")
        self.assertNotIn("secret", json.dumps(r))


class GhAndDelivered(unittest.TestCase):
    PR = ["pr", "list", "--state", "merged", "--limit", "1000", "--json", "mergedAt"]
    ISSUE = ["issue", "list", "--state", "closed", "--limit", "1000", "--json", "closedAt,stateReason"]

    def test_gh_is_asked_for_exactly_these_two_lists(self):
        calls = []

        def runner(path, args):
            calls.append(args)
            return "[]"
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp, [{"date": "2026-02-01T10:00:00Z", "files": {"a.py": "a = 1\n"}}])
            d = yic.build_report(repo, 2026, use_gh=True, runner=runner)["delivered"]
        self.assertEqual(calls, [self.PR, self.ISSUE])
        self.assertEqual((d["available"], d["prs_merged"], d["issues_closed"]), (True, 0, 0))

    def test_gh_is_off_unless_asked_for(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp, [{"date": "2026-02-01T10:00:00Z", "files": {"a.py": "a = 1\n"}}])
            d = yic.build_report(repo, 2026, runner=lambda *_: self.fail("gh must not run"))["delivered"]
        self.assertFalse(d["available"])

    def test_issues_closed_as_not_planned_are_left_out_and_the_rest_counted(self):
        answers = {"pr": "[]", "issue": json.dumps([
            {"closedAt": "2026-04-01T00:00:00Z", "stateReason": "COMPLETED"},
            {"closedAt": "2026-04-02T00:00:00Z", "stateReason": "COMPLETED"},
            {"closedAt": "2026-04-03T00:00:00Z", "stateReason": "NOT_PLANNED"}])}
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp, [{"date": "2026-02-01T10:00:00Z", "files": {"a.py": "a = 1\n"}}])
            d = yic.build_report(repo, 2026, use_gh=True, runner=lambda path, args: answers[args[0]])["delivered"]
        self.assertEqual(d["issues_closed"], 2)

    def test_run_gh_passes_what_it_was_given_and_returns_only_good_output(self):
        with mock.patch.object(yic.subprocess, "run") as run:
            run.return_value = mock.Mock(returncode=0, stdout="[1]")
            self.assertEqual(yic.run_gh("/r", ["pr", "list"]), "[1]")
            run.assert_called_once_with(["gh", "pr", "list"], cwd="/r", capture_output=True, text=True, timeout=120)
            run.return_value = mock.Mock(returncode=1, stdout="[1]")
            self.assertIsNone(yic.run_gh("/r", ["pr", "list"]))
            run.return_value = mock.Mock(returncode=2, stdout="[1]")
            self.assertIsNone(yic.run_gh("/r", ["pr", "list"]))
            run.side_effect = FileNotFoundError
            self.assertIsNone(yic.run_gh("/r", ["pr", "list"]))
            run.side_effect = subprocess.TimeoutExpired("gh", 120)
            self.assertIsNone(yic.run_gh("/r", ["pr", "list"]))

    def test_each_answer_must_be_a_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp, [{"date": "2026-02-01T10:00:00Z", "files": {"a.py": "a = 1\n"}}])
            for prs, issues in (("{}", "[]"), ("[]", "{}")):
                d = yic.build_report(repo, 2026, use_gh=True, runner=lambda p, a, prs=prs, issues=issues: prs if a[0] == "pr" else issues)["delivered"]
                self.assertFalse(d["available"], (prs, issues))

    def test_unreadable_gh_output_means_not_available(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp, [{"date": "2026-02-01T10:00:00Z", "files": {"a.py": "a = 1\n"}}])
            for answer in ("not json", "{}", '[{"x": 1}]'):
                d = yic.build_report(repo, 2026, use_gh=True, runner=lambda p, a, answer=answer: answer)["delivered"]
                self.assertFalse(d["available"], answer)




# --- Markdown goldens ------------------------------------------------------

FULL_REPORT = {
    "schema": 1,
    "year": 2026,
    "repo": {
        "name": "demo",
        "remote": None,
        "branch": "main",
        "head": "abc"
    },
    "first_commit": "2026-01-05",
    "started_in_year": True,
    "months": [
        {
            "month": "2026-01",
            "commits": 3,
            "active_days": 2,
            "added": 1200,
            "removed": 30
        },
        {
            "month": "2026-02",
            "commits": 1,
            "active_days": 1,
            "added": 5,
            "removed": 0
        }
    ],
    "activity": {
        "commits": 4,
        "active_days": 3,
        "longest_streak": 2,
        "busiest_month": "2026-01"
    },
    "days": [],
    "survive": [
        {
            "blob": "b1",
            "language": "Python",
            "kind": "code",
            "person": "Ada Lovelace",
            "lines": 1000
        },
        {
            "blob": "b2",
            "language": "Python",
            "kind": "test",
            "person": "Ada Lovelace",
            "lines": 5
        },
        {
            "blob": "b3",
            "language": "Go",
            "kind": "code",
            "person": "dependabot[bot]",
            "lines": 2
        },
        {
            "blob": "b4",
            "language": "Go",
            "kind": "test",
            "person": "Ada Lovelace",
            "lines": 2000
        },
        {
            "blob": "b5",
            "language": "Ruby",
            "kind": "code",
            "person": "Ada Lovelace",
            "lines": 3000
        }
    ],
    "churn": [
        {
            "language": "Python",
            "kind": "code",
            "person": "Ada Lovelace",
            "added": 1100,
            "removed": 30
        },
        {
            "language": "Go",
            "kind": "test",
            "person": "Ada Lovelace",
            "added": 100,
            "removed": 0
        },
        {
            "language": "Go",
            "kind": "code",
            "person": "dependabot[bot]",
            "added": 5,
            "removed": 0
        },
        {
            "language": "Ruby",
            "kind": "code",
            "person": "Ada Lovelace",
            "added": 10,
            "removed": 0
        }
    ],
    "people": [
        {
            "name": "Ada Lovelace",
            "bot": False,
            "commits": 3
        },
        {
            "name": "dependabot[bot]",
            "bot": True,
            "commits": 1
        }
    ],
    "ai_marker": {
        "commits": 3,
        "of": 4
    },
    "unmerged": {
        "commits": 2
    },
    "delivered": {
        "available": True,
        "prs_merged": 7,
        "issues_closed": 1234,
        "releases": 2
    },
    "excluded": [
        {
            "reason": "minified (very long lines)",
            "files": 1,
            "lines": 1
        },
        {
            "reason": "dependencies and build output",
            "files": 4,
            "lines": 5000
        }
    ]
}

SPARSE_REPORT = {
    "schema": 1,
    "year": 2026,
    "repo": {
        "name": "demo",
        "remote": None,
        "branch": "main",
        "head": "abc"
    },
    "first_commit": "2026-01-05",
    "started_in_year": False,
    "months": [
        {
            "month": "2026-01",
            "commits": 3,
            "active_days": 2,
            "added": 1200,
            "removed": 30
        },
        {
            "month": "2026-02",
            "commits": 1,
            "active_days": 1,
            "added": 5,
            "removed": 0
        }
    ],
    "activity": {
        "commits": 4,
        "active_days": 3,
        "longest_streak": 2,
        "busiest_month": "2026-01"
    },
    "days": [],
    "survive": [
        {
            "blob": "b1",
            "language": "Python",
            "kind": "code",
            "person": "Ada Lovelace",
            "lines": 3
        }
    ],
    "churn": [],
    "people": [
        {
            "name": "Ada Lovelace",
            "bot": False,
            "commits": 4
        }
    ],
    "ai_marker": {
        "commits": 3,
        "of": 4
    },
    "unmerged": {
        "commits": 0
    },
    "delivered": {
        "available": False,
        "prs_merged": None,
        "issues_closed": None,
        "releases": 0
    },
    "excluded": []
}

FULL_MARKDOWN = (
    '# Year in code: demo, 2026\n'
    '\n'
    '## Highlights\n'
    '\n'
    '- **Lines that survive:** 6,007 non-blank lines written in 2026 are still on `main` (4,002 code, 2,005 tests).\n'
    '- **Activity:** 4 commits on 3 days; longest run 2 days in a row; busiest month 2026-01.\n'
    '- **Churn:** 1,215 lines added and 30 removed. This overstates the work: every rewrite counts again.\n'
    '- **New repository:** first committed on 2026-01-05.\n'
    '- **AI marker:** 3 of 4 commits carry an AI co-author trailer in their message. That marks the commit, not who typed the code.\n'
    '- **Not on the branch:** 2 commits on other branches, not counted above.\n'
    '\n'
    '## By month\n'
    '\n'
    '| Month | Commits | Active days | Added | Removed |\n'
    '|---|---:|---:|---:|---:|\n'
    '| 2026-01 | 3 | 2 | 1,200 | 30 |\n'
    '| 2026-02 | 1 | 1 | 5 | 0 |\n'
    '\n'
    '## By language\n'
    '\n'
    '| Language | Surviving code | Surviving tests | Added | Removed |\n'
    '|---|---:|---:|---:|---:|\n'
    '| Ruby | 3,000 | 0 | 10 | 0 |\n'
    '| Go | 2 | 2,000 | 105 | 0 |\n'
    '| Python | 1,000 | 5 | 1,100 | 30 |\n'
    '\n'
    '## People\n'
    '\n'
    '| Person | Commits | Surviving lines | Added | Removed |\n'
    '|---|---:|---:|---:|---:|\n'
    '| Ada Lovelace | 3 | 6,005 | 1,210 | 30 |\n'
    '| dependabot[bot] (bot) | 1 | 2 | 5 | 0 |\n'
    '\n'
    '## Delivered\n'
    '\n'
    '- Pull requests merged: 7\n'
    '- Issues closed as completed: 1,234\n'
    '- Tags made: 2\n'
    '\n'
    '## Left out\n'
    '\n'
    'Counted as of the branch tip. Documentation, data and other files that are not code are not counted at all.\n'
    '\n'
    '| Reason | Files | Lines |\n'
    '|---|---:|---:|\n'
    '| minified (very long lines) | 1 | 1 |\n'
    '| dependencies and build output | 4 | 5,000 |\n'
    '\n'
    'Adding this report to another repository\'s counts the files they share twice.\n'
)

SPARSE_MARKDOWN = (
    '# Year in code: demo, 2026\n'
    '\n'
    '## Highlights\n'
    '\n'
    '- **Lines that survive:** 3 non-blank lines written in 2026 are still on `main` (3 code, 0 tests).\n'
    '- **Activity:** 4 commits on 3 days; longest run 2 days in a row; busiest month 2026-01.\n'
    '- **Churn:** 0 lines added and 0 removed. This overstates the work: every rewrite counts again.\n'
    '- **AI marker:** 3 of 4 commits carry an AI co-author trailer in their message. That marks the commit, not who typed the code.\n'
    '\n'
    '## By month\n'
    '\n'
    '| Month | Commits | Active days | Added | Removed |\n'
    '|---|---:|---:|---:|---:|\n'
    '| 2026-01 | 3 | 2 | 1,200 | 30 |\n'
    '| 2026-02 | 1 | 1 | 5 | 0 |\n'
    '\n'
    '## By language\n'
    '\n'
    '| Language | Surviving code | Surviving tests | Added | Removed |\n'
    '|---|---:|---:|---:|---:|\n'
    '| Python | 3 | 0 | 0 | 0 |\n'
    '\n'
    '## People\n'
    '\n'
    '| Person | Commits | Surviving lines | Added | Removed |\n'
    '|---|---:|---:|---:|---:|\n'
    '| Ada Lovelace | 4 | 3 | 0 | 0 |\n'
    '\n'
    '## Delivered\n'
    '\n'
    '- Pull requests and issues: not available (`gh` was off or not signed in for this repository).\n'
    '- Tags made: 0\n'
    '\n'
    '## Left out\n'
    '\n'
    'Counted as of the branch tip. Documentation, data and other files that are not code are not counted at all.\n'
    '\n'
    'Nothing code-like was left out.\n'
    '\n'
    'Adding this report to another repository\'s counts the files they share twice.\n'
)


class Markdown(unittest.TestCase):
    def test_a_full_report(self):
        self.assertEqual(yic.render_markdown(FULL_REPORT), FULL_MARKDOWN)

    def test_a_sparse_report(self):
        self.assertEqual(yic.render_markdown(SPARSE_REPORT), SPARSE_MARKDOWN)

    def test_no_commits(self):
        none = dict(SPARSE_REPORT, year=2024, activity={"commits": 0, "active_days": 0, "longest_streak": 0, "busiest_month": None})
        self.assertEqual(yic.render_markdown(none), "# Year in code: demo, 2024\n\nNo commits in 2024.\nThe first commit was on 2026-01-05.\n")
        none = dict(none, year="all", first_commit=None)
        self.assertEqual(yic.render_markdown(none), "# Year in code: demo, all years\n\nNo commits.\n")


class Cli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        (self.dir / "r").mkdir()
        self.repo = make_repo(self.dir / "r", [{"date": f"{datetime.datetime.now(datetime.timezone.utc).year}-01-02T10:00:00Z",
                                                "files": {"a.py": "a = 1\n"}}])
        fake = self.dir / "bin"
        fake.mkdir()
        gh = fake / "gh"
        gh.write_text('#!/bin/sh\ncase "$1" in\n  pr) echo \'[{"mergedAt":"%s-03-01T10:00:00Z"}]\';;\n'
                      '  issue) echo \'[]\';;\nesac\n' % datetime.datetime.now(datetime.timezone.utc).year)
        gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
        self.env = dict(os.environ, PATH=f"{fake}:{os.environ['PATH']}")

    def run_cli(self, *args, cwd=None):
        return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, cwd=cwd, env=self.env)

    def test_the_year_defaults_to_this_year_and_the_repo_to_the_current_folder(self):
        done = self.run_cli("--no-gh", cwd=self.repo)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout)["year"], datetime.datetime.now(datetime.timezone.utc).year)

    def test_gh_is_used_unless_told_not_to(self):
        used = json.loads(self.run_cli("--repo", str(self.repo)).stdout)["delivered"]
        self.assertEqual((used["available"], used["prs_merged"], used["issues_closed"]), (True, 1, 0))
        skipped = json.loads(self.run_cli("--repo", str(self.repo), "--no-gh").stdout)["delivered"]
        self.assertFalse(skipped["available"])

    def test_a_folder_that_is_not_a_repository_is_refused(self):
        done = self.run_cli("--repo", str(self.dir / "bin"))
        self.assertEqual(done.returncode, 2)
        self.assertTrue(done.stderr.endswith(f"error: {self.dir / 'bin'} is not a git repository\n"), done.stderr)

    def test_a_year_that_is_neither_a_number_nor_all_is_refused_with_a_reason(self):
        done = self.run_cli("--repo", str(self.repo), "--year", "soon")
        self.assertEqual(done.returncode, 2)
        self.assertTrue(done.stderr.endswith("error: argument --year: 'soon' is not a year or 'all'\n"), done.stderr)

    def test_asking_for_a_file_prints_nothing_to_stdout(self):
        for flag in ("--json", "--markdown"):
            done = self.run_cli("--repo", str(self.repo), "--no-gh", flag, str(self.dir / "out.txt"))
            self.assertEqual((done.returncode, done.stdout), (0, ""), flag)
            self.assertTrue((self.dir / "out.txt").read_text())
            (self.dir / "out.txt").unlink()


class ReviewFindings(unittest.TestCase):
    """What a fresh reviewer found on the first branch: each broke a number or a promise."""

    def test_a_file_with_a_non_ascii_name_counts_in_churn(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = snapshot(tmp, [{"date": "2026-02-01T10:00:00Z", "files": {"caf\u00e9.py": "a = 1\nb = 2\n", "my file.py": "c = 1\n"}}])
        self.assertEqual((total(r["survive"]), total(r["churn"], "added")), (3, 3))

    def test_a_remote_url_loses_every_secret_and_every_at_sign(self):
        for url, kept in (("https://user:p@ss@github.com/o/r.git", "https://github.com/o/r.git"),
                          ("https://github.com/o/r.git?token=abc#x", "https://github.com/o/r.git"),
                          ("https://github.com/o/r.git#frag?x", "https://github.com/o/r.git"),
                          ("git@github.com:o/r.git", "github.com:o/r.git")):
            with tempfile.TemporaryDirectory() as tmp:
                make_repo(tmp, [{"date": "2026-02-01T10:00:00Z", "files": {"a.py": "a = 1\n"}}])
                git(tmp, "remote", "add", "origin", url)
                report = yic.build_report(Path(tmp), 2026)
            self.assertEqual(report["repo"]["remote"], kept, url)
            self.assertNotIn("@", report["repo"]["remote"], url)

    def test_a_shallow_clone_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src"
            src.mkdir()
            make_repo(src, [{"date": "2026-02-01T10:00:00Z", "files": {"a.py": "a = 1\n"}},
                            {"date": "2026-03-01T10:00:00Z", "files": {"b.py": "b = 1\n"}}])
            dst = Path(tmp) / "dst"
            subprocess.run(["git", "clone", "-q", "--depth", "1", f"file://{src}", str(dst)], check=True, capture_output=True)
            done = subprocess.run([sys.executable, str(SCRIPT), "--repo", str(dst), "--no-gh"], capture_output=True, text=True)
        self.assertEqual(done.returncode, 2)
        self.assertIn("shallow clone", done.stderr)

    def test_a_timestamp_ending_in_z_is_read_without_python_311(self):
        self.assertEqual(yic._epoch("2026-04-01T00:00:00Z"), yic._epoch("2026-04-01T00:00:00+00:00"))

    def test_the_script_starts_where_annotations_are_not_evaluated(self):
        self.assertIn("from __future__ import annotations", SCRIPT.read_text(encoding="utf-8")[:700])

    def test_a_full_gh_answer_is_not_trusted(self):
        full = json.dumps([{"mergedAt": "2026-04-01T00:00:00Z"}] * yic.GH_LIMIT)
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp, [{"date": "2026-02-01T10:00:00Z", "files": {"a.py": "a = 1\n"}}])
            d = yic.build_report(repo, 2026, use_gh=True, runner=lambda p, a: full if a[0] == "pr" else "[]")["delivered"]
        self.assertFalse(d["available"])

    def test_a_full_issue_answer_is_not_trusted_either(self):
        full = json.dumps([{"closedAt": "2026-04-01T00:00:00Z", "stateReason": "COMPLETED"}] * yic.GH_LIMIT)
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp, [{"date": "2026-02-01T10:00:00Z", "files": {"a.py": "a = 1\n"}}])
            d = yic.build_report(repo, 2026, use_gh=True, runner=lambda p, a: "[]" if a[0] == "pr" else full)["delivered"]
        self.assertFalse(d["available"])

    def test_duplicate_issues_are_not_completed_work(self):
        answers = {"pr": "[]", "issue": json.dumps([
            {"closedAt": "2026-04-01T00:00:00Z", "stateReason": "COMPLETED"},
            {"closedAt": "2026-04-02T00:00:00Z", "stateReason": "DUPLICATE"}])}
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp, [{"date": "2026-02-01T10:00:00Z", "files": {"a.py": "a = 1\n"}}])
            d = yic.build_report(repo, 2026, use_gh=True, runner=lambda p, a: answers[a[0]])["delivered"]
        self.assertEqual(d["issues_closed"], 1)

    def test_output_folders_are_left_out_only_at_the_top(self):
        for path in ("build/a.py", "dist/a.py", "out/a.py", "target/a.py"):
            self.assertEqual(yic.exclusion_reason(path), "dependencies and build output", path)
        for path in ("cmd/build/a.go", "src/out/a.py", "src/target/a.py"):
            self.assertIsNone(yic.exclusion_reason(path), path)

    def test_only_origin_branches_count_as_not_on_the_branch(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src"
            src.mkdir()
            make_repo(src, [{"date": "2026-02-01T10:00:00Z", "files": {"a.py": "a = 1\n"}},
                            {"date": "2026-02-02T10:00:00Z", "files": {"b.py": "b = 1\n"}, "branch": "side"}])
            other = Path(tmp) / "other"
            subprocess.run(["git", "clone", "-q", str(src), str(other)], check=True, capture_output=True)
            git(other, "remote", "remove", "origin")
            git(other, "remote", "add", "elsewhere", str(src))
            git(other, "fetch", "-q", "elsewhere")
            report = yic.build_report(other, 2026)
        self.assertEqual(report["unmerged"]["commits"], 0)


if __name__ == "__main__":
    unittest.main()
