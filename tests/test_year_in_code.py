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


if __name__ == "__main__":
    unittest.main()
