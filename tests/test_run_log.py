#!/usr/bin/env python3
"""Tests for run_log.py, the timed log of an unattended run (gogogo#360).

Each test runs the script as a subprocess in a temporary git repo that has a
linked worktree, with fixed times given by --at.

    python3 -m unittest tests.test_run_log
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "plugins" / "gogogo" / "scripts" / "run_log.py"
ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
ALLOWED_KEYS = {"v", "t", "run", "ev", "kind", "queue", "count", "span", "phase", "issue", "round", "job",
                "scope", "sha", "exit", "tests", "applied", "declined", "event", "merged", "stopped", "skipped"}
T = "2026-11-29T10:{:02d}:{:02d}Z"


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, env=ENV, check=True, capture_output=True)


class RunLogCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q")
        git(self.repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "x")
        self.tree = self.tmp / "tree"
        git(self.repo, "worktree", "add", "-q", "-b", "side", str(self.tree))
        self.runs = self.repo / ".git" / "gogogo" / "runs"

    def rl(self, *args, cwd=None):
        return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=cwd or self.repo, env=ENV,
                              capture_output=True, text=True)

    def start(self, at=T.format(0, 0), cwd=None):
        out = self.rl("start", "--kind", "auto-dev", "--at", at, cwd=cwd)
        self.assertEqual(out.returncode, 0, out.stderr)
        return out.stdout.strip()

    def begin(self, run, phase, at, issue=1, *extra):
        out = self.rl("begin", "--run", run, "--phase", phase, "--issue", str(issue), "--at", at, *extra)
        self.assertEqual(out.returncode, 0, out.stderr)
        return out.stdout.strip()

    def end(self, run, span, at, *extra):
        out = self.rl("end", "--run", run, "--span", span, "--at", at, *extra)
        self.assertEqual(out.returncode, 0, out.stderr)

    def lines(self, run):
        return [json.loads(x) for x in (self.runs / f"{run}.jsonl").read_text().splitlines()]

    def now(self, *args):
        return self.rl("now", "--json", *args)

    def summary(self, *args):
        out = self.rl("summary", "--json", *args)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        return json.loads(out.stdout)[0]


class TestLocation(RunLogCase):
    def test_1_start_from_a_linked_worktree_writes_under_the_main_git_folder(self):
        run = self.start(cwd=self.tree)
        self.assertTrue((self.runs / f"{run}.jsonl").is_file())
        self.assertEqual(list((self.repo / ".git" / "worktrees").glob("*/gogogo")), [])
        self.assertFalse((self.tree / "gogogo").exists())


class TestSpans(RunLogCase):
    def test_2_a_span_without_end_is_open_and_unfinished(self):
        run = self.start()
        span = self.begin(run, "build", T.format(0, 10))
        self.begin(run, "review", T.format(0, 20), 1, "--round", "1")
        out = json.loads(self.now("--at", T.format(1, 0)).stdout)
        self.assertEqual([s["phase"] for s in out["open"]], ["build", "review"])
        self.assertEqual(out["open"][0]["since"], T.format(0, 10))
        self.end(run, span, T.format(0, 50))
        out = json.loads(self.now("--at", T.format(1, 0)).stdout)
        self.assertEqual([s["phase"] for s in out["open"]], ["review"])
        self.assertIn({"issue": 1, "phase": "review"}, self.summary()["unfinished"])

    def test_3_wrap_returns_the_commands_status_and_leaves_its_output(self):
        run = self.start()
        out = self.rl("wrap", "--run", run, "--phase", "suite_full", "--issue", "1", "--at", T.format(0, 5),
                      "--", "sh", "-c", "echo out; echo err >&2; exit 3")
        self.assertEqual((out.returncode, out.stdout, out.stderr), (3, "out\n", "err\n"))
        last = self.lines(run)[-1]
        self.assertEqual((last["ev"], last["exit"]), ("end", 3))

    def test_4_an_unwritable_log_never_stops_the_command(self):
        run = self.start()
        path = self.runs / f"{run}.jsonl"
        path.unlink()
        path.mkdir()
        out = self.rl("begin", "--run", run, "--phase", "build")
        self.assertEqual(out.returncode, 0)
        self.assertIn("run_log: not written:", out.stderr)
        out = self.rl("wrap", "--run", run, "--phase", "build", "--", "sh", "-c", "echo ran; exit 5")
        self.assertEqual((out.returncode, out.stdout), (5, "ran\n"))

    def test_5_an_unknown_phase_is_a_bad_argument_and_writes_nothing(self):
        run = self.start()
        out = self.rl("begin", "--run", run, "--phase", "nap")
        self.assertEqual(out.returncode, 2)
        self.assertEqual(len(self.lines(run)), 1)
        out = self.rl("wrap", "--run", run, "--phase", "nap", "--", "sh", "-c", "echo ran; exit 4")
        self.assertEqual((out.returncode, out.stdout), (4, "ran\n"))
        self.assertEqual(len(self.lines(run)), 1)


class TestReaders(RunLogCase):
    def test_6_now_shows_the_newer_run_and_run_names_the_older(self):
        older = self.start(T.format(0, 0))
        newer = self.start(T.format(5, 0))
        self.assertEqual(json.loads(self.now("--at", T.format(6, 0)).stdout)["run"], newer)
        self.assertEqual(json.loads(self.now("--run", older, "--at", T.format(6, 0)).stdout)["run"], older)

    def test_7_no_evidence_exits_3(self):
        out = self.rl("now")
        self.assertEqual((out.returncode, out.stdout.strip()), (3, "no run log here"))
        run = self.start()
        self.begin(run, "build", T.format(0, 10))
        out = self.rl("summary")
        self.assertEqual((out.returncode, out.stdout.strip()), (3, "no timed steps"))

    def test_summary_last_must_be_positive(self):
        run = self.start()
        span = self.begin(run, "build", T.format(0, 10))
        self.end(run, span, T.format(0, 20))
        for value in ("0", "-1"):
            self.assertEqual(self.rl("summary", "--last", value).returncode, 2, value)

    def suites(self, first, second):
        run = self.start()
        for n, sha in enumerate((first, second)):
            span = self.begin(run, "suite_full", T.format(n, 0), 1, "--sha", sha)
            self.end(run, span, T.format(n, 30), "--exit", "0")
        return self.summary("--run", run)

    def test_8_repeat_suite_runs_count_an_unchanged_commit(self):
        self.assertEqual(self.suites("abc1234", "abc1234")["repeat_suite_runs"], 1)
        self.assertEqual(self.suites("abc1234", "a999999")["repeat_suite_runs"], 0)

    def test_9_each_second_goes_to_the_innermost_span(self):
        run = self.start()
        build = self.begin(run, "build", T.format(0, 10))
        suite = self.begin(run, "suite_full", T.format(0, 20))
        self.end(run, suite, T.format(0, 50))
        self.end(run, build, T.format(1, 40))
        phases = self.summary()["issues"]["1"]
        self.assertEqual(phases, {"build": 60, "suite_full": 30})
        self.assertEqual(sum(phases.values()), 90)

    def test_10_the_gap_runs_from_a_merge_to_the_next_issues_first_begin(self):
        run = self.start()
        self.end(run, self.begin(run, "merge", T.format(4, 0), 1), T.format(4, 30))
        out = self.rl("mark", "--run", run, "--issue", "1", "--event", "merged", "--at", T.format(5, 0))
        self.assertEqual(out.returncode, 0)
        self.end(run, self.begin(run, "branch", T.format(5, 40), 2), T.format(5, 50))
        self.assertEqual(self.summary()["gap_after_merge"], {"1": 40})

    def test_13_a_run_quiet_for_over_30_minutes_may_have_stopped(self):
        run = self.start()
        self.begin(run, "build", T.format(0, 0))
        quiet = self.rl("now", "--at", "2026-11-29T10:31:00Z")
        self.assertIn("may have stopped", quiet.stdout)
        recent = self.rl("now", "--at", "2026-11-29T10:29:00Z")
        self.assertNotIn("may have stopped", recent.stdout)


class TestWrites(RunLogCase):
    def test_11_every_line_is_one_json_object_of_known_keys(self):
        run = self.start()
        span = self.begin(run, "build", T.format(0, 1), 7, "--round", "2", "--job", "rev", "--sha", "abc")
        self.end(run, span, T.format(0, 2), "--exit", "0", "--tests", "4", "--applied", "1", "--declined", "0")
        self.rl("wrap", "--run", run, "--phase", "suite_full", "--scope", "full", "--issue", "7", "--", "true")
        self.rl("mark", "--run", run, "--issue", "7", "--event", "merged", "--sha", "abc")
        self.rl("close", "--run", run)
        lines = self.lines(run)
        self.assertEqual({x["ev"] for x in lines}, {"run_start", "begin", "end", "mark", "run_end"})
        for line in lines:
            self.assertLessEqual(set(line), ALLOWED_KEYS)
            self.assertEqual(line["v"], 1)
            if "phase" in line:
                self.assertIn(line["phase"], ["preflight", "triage", "branch", "locate", "build", "suite_focused",
                                              "suite_full", "spec_check", "review", "verify", "gates", "push",
                                              "ci", "merge", "card_move"])

    def test_12_eight_writers_at_once_lose_no_line(self):
        run = self.start()
        loop = (f"for i in 1 2 3 4 5 6 7 8 9 10; do {sys.executable} {SCRIPT} begin --run {run} "
                f"--phase build --issue 1 >/dev/null; done")
        procs = [subprocess.Popen(["sh", "-c", loop], cwd=self.repo, env=ENV) for _ in range(8)]
        for proc in procs:
            self.assertEqual(proc.wait(), 0)
        self.assertEqual(len(self.lines(run)), 81)


if __name__ == "__main__":
    unittest.main()
