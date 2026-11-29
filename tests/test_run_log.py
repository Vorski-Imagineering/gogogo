#!/usr/bin/env python3
"""Tests for run_log.py, the timed log of an unattended run (gogogo#360).

Each test runs the script as a subprocess in a temporary git repo that has a
linked worktree, with fixed times given by --at.

    python3 -m unittest tests.test_run_log
"""

import importlib.util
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

    def rl(self, *args, cwd=None, env=None, umask=None):
        return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=cwd or self.repo, env=env or ENV,
                              capture_output=True, text=True,
                              preexec_fn=(lambda: os.umask(umask)) if umask is not None else None)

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


ALL_PHASES = ["preflight", "triage", "branch", "locate", "build", "suite_focused", "suite_full", "spec_check",
              "review", "verify", "gates", "push", "ci", "merge", "card_move"]
HEX6 = r"^[0-9a-f]{6}$"


class TestArguments(RunLogCase):
    def test_every_phase_is_accepted_and_recorded(self):
        run = self.start()
        for phase in ALL_PHASES:
            out = self.rl("begin", "--run", run, "--phase", phase)
            self.assertEqual(out.returncode, 0, phase)
            self.assertEqual(self.lines(run)[-1]["phase"], phase)
        self.assertEqual(len(self.lines(run)), 16)
        for phase in ("nap", "Build", ""):
            self.assertEqual(self.rl("begin", "--run", run, "--phase", phase).returncode, 2, phase)
        self.assertEqual(len(self.lines(run)), 16)

    def test_every_phase_is_accepted_by_wrap(self):
        run = self.start()
        for phase in ALL_PHASES:
            out = self.rl("wrap", "--run", run, "--phase", phase, "--", "true")
            self.assertEqual(out.returncode, 0, phase)
        self.assertEqual(len(self.lines(run)), 31)

    def test_choices_are_accepted(self):
        run = self.start()
        for scope in ("full", "focused"):
            self.assertEqual(self.rl("begin", "--run", run, "--phase", "build", "--scope", scope).returncode, 0)
            self.assertEqual(self.lines(run)[-1]["scope"], scope)
            self.assertEqual(self.rl("wrap", "--run", run, "--phase", "build", "--scope", scope, "--",
                                     "true").returncode, 0)
            self.assertEqual(self.lines(run)[-2]["scope"], scope)
        for kind in ("auto-dev", "dev"):
            run = self.rl("start", "--kind", kind).stdout.strip()
            self.assertEqual(self.lines(run)[0]["kind"], kind)
        for event in ("merged", "stopped", "skipped"):
            self.assertEqual(self.rl("mark", "--run", run, "--issue", "1", "--event", event).returncode, 0)
            self.assertEqual(self.lines(run)[-1]["event"], event)

    def test_a_bad_argument_exits_2_and_writes_nothing(self):
        run = self.start()
        bad = [("begin", "--phase", "build"),
               ("begin", "--run", run),
               ("begin", "--run", "nope", "--phase", "build"),
               ("begin", "--run", run, "--phase", "build", "--scope", "wide"),
               ("begin", "--run", run, "--phase", "build", "--issue", "x"),
               ("begin", "--run", run, "--phase", "build", "--at", "yesterday"),
               ("end", "--span", "abc123"),
               ("end", "--run", run),
               ("mark", "--run", run, "--event", "merged"),
               ("mark", "--run", run, "--issue", "1"),
               ("mark", "--run", run, "--issue", "1", "--event", "lost"),
               ("mark", "--issue", "1", "--event", "merged"),
               ("close",),
               ("start", "--kind", "weekly"),
               ("start", "--count", "x"),
               ("now", "--run", "nope"),
               ("summary", "--run", "nope"),
               ("summary", "--last", "x"),
               ()]
        for args in bad:
            out = self.rl(*args)
            self.assertEqual(out.returncode, 2, args)
        self.assertEqual(len(self.lines(run)), 1)

    def test_wrap_with_a_bad_argument_still_runs_and_writes_nothing(self):
        run = self.start()
        for args in (("--run", run), ("--phase", "build"), ("--run", "nope", "--phase", "build")):
            out = self.rl("wrap", *args, "--", "sh", "-c", "echo ran; exit 6")
            self.assertEqual((out.returncode, out.stdout), (6, "ran\n"), args)
            self.assertNotIn("not written", out.stderr)
        self.assertEqual(len(self.lines(run)), 1)

    def test_summary_last_one_and_two_are_accepted(self):
        run = self.start()
        self.end(run, self.begin(run, "build", T.format(0, 10)), T.format(0, 20))
        for value in ("1", "2"):
            self.assertEqual(self.rl("summary", "--last", value).returncode, 0, value)


class TestWrap(RunLogCase):
    def test_wrap_needs_a_command(self):
        run = self.start()
        for tail in (("--",), ()):
            out = self.rl("wrap", "--run", run, "--phase", "build", *tail)
            self.assertEqual(out.returncode, 2, tail)
        out = self.rl("wrap", "--run", run, "--phase", "build", "--", "true")
        self.assertEqual(out.returncode, 0)
        self.assertEqual(len(self.lines(run)), 3)

    def test_a_command_that_cannot_start_exits_127(self):
        run = self.start()
        for command in (["no-such-command-xyz"], ["no-such-command-xyz", "arg"]):
            out = self.rl("wrap", "--run", run, "--phase", "build", "--", *command)
            self.assertEqual(out.returncode, 127, command)
            self.assertIn("no-such-command-xyz: No such file or directory", out.stderr)
            self.assertNotIn("arg:", out.stderr)
            self.assertEqual(self.lines(run)[-1]["exit"], 127)

    def test_a_command_killed_by_a_signal_exits_128_plus_the_signal(self):
        run = self.start()
        out = self.rl("wrap", "--run", run, "--phase", "build", "--", "sh", "-c", "kill -TERM $$")
        self.assertEqual(out.returncode, 143)
        self.assertEqual(self.lines(run)[-1]["exit"], 143)

    def test_a_command_that_succeeds_exits_0_and_its_end_says_so(self):
        run = self.start()
        out = self.rl("wrap", "--run", run, "--phase", "build", "--issue", "4", "--", "true")
        self.assertEqual(out.returncode, 0)
        begin, end = self.lines(run)[-2:]
        self.assertEqual((begin["ev"], begin["phase"], begin["issue"]), ("begin", "build", 4))
        self.assertEqual((end["ev"], end["span"], end["exit"]), ("end", begin["span"], 0))
        self.assertRegex(begin["span"], HEX6)

    def test_wrap_records_the_commit_it_ran_on_unless_given_one(self):
        head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=self.repo, env=ENV,
                              capture_output=True, text=True).stdout.strip()
        run = self.start()
        self.rl("wrap", "--run", run, "--phase", "suite_full", "--", "true")
        self.assertEqual(self.lines(run)[-2]["sha"], head)
        self.rl("wrap", "--run", run, "--phase", "suite_full", "--sha", "zzz9999", "--", "true")
        self.assertEqual(self.lines(run)[-2]["sha"], "zzz9999")
        self.rl("wrap", "--run", run, "--phase", "suite_full", "--dir", str(self.tree), "--", "true",
                cwd=self.tmp)
        self.assertEqual(self.lines(run)[-2]["sha"], head)

    def test_wrap_outside_a_repo_runs_the_command_and_records_no_commit(self):
        plain = self.tmp / "plain"
        plain.mkdir()
        out = self.rl("wrap", "--run", "20261129T100000Z-abcd", "--phase", "build", "--", "sh", "-c", "exit 7",
                      cwd=plain)
        self.assertEqual(out.returncode, 7)
        self.assertIn("run_log: not written:", out.stderr)
        self.assertEqual(list(plain.iterdir()), [])


class TestFields(RunLogCase):
    def test_start_writes_its_options_and_a_run_id_from_the_time(self):
        out = self.rl("start", "--kind", "dev", "--queue", "ready", "--count", "3", "--at", T.format(0, 0))
        self.assertEqual(out.returncode, 0)
        run = out.stdout.strip()
        self.assertRegex(run, r"^20261129T100000Z-[0-9a-f]{4}$")
        self.assertEqual(self.lines(run), [{"v": 1, "t": T.format(0, 0), "run": run, "ev": "run_start",
                                            "kind": "dev", "queue": "ready", "count": 3}])
        bare = self.rl("start", "--at", T.format(0, 0)).stdout.strip()
        self.assertEqual(self.lines(bare), [{"v": 1, "t": T.format(0, 0), "run": bare, "ev": "run_start"}])

    def test_begin_writes_every_option(self):
        run = self.start()
        out = self.rl("begin", "--run", run, "--phase", "review", "--issue", "7", "--round", "2", "--job", "rev",
                      "--scope", "focused", "--sha", "abc", "--at", T.format(0, 5))
        span = out.stdout.strip()
        self.assertRegex(span, HEX6)
        self.assertEqual(self.lines(run)[-1], {"v": 1, "t": T.format(0, 5), "run": run, "ev": "begin",
                                               "span": span, "phase": "review", "issue": 7, "round": 2,
                                               "job": "rev", "scope": "focused", "sha": "abc"})
        out = self.rl("begin", "--run", run, "--phase", "ci", "--at", T.format(0, 6))
        self.assertEqual(self.lines(run)[-1], {"v": 1, "t": T.format(0, 6), "run": run, "ev": "begin",
                                               "span": out.stdout.strip(), "phase": "ci"})

    def test_end_writes_every_option_and_keeps_a_zero(self):
        run = self.start()
        out = self.rl("end", "--run", run, "--span", "abc123", "--exit", "0", "--tests", "4", "--applied", "2",
                      "--declined", "3", "--at", T.format(0, 5))
        self.assertEqual(out.returncode, 0)
        self.assertEqual(self.lines(run)[-1], {"v": 1, "t": T.format(0, 5), "run": run, "ev": "end",
                                               "span": "abc123", "exit": 0, "tests": 4, "applied": 2,
                                               "declined": 3})
        self.rl("end", "--run", run, "--span", "abc123", "--at", T.format(0, 6))
        self.assertEqual(self.lines(run)[-1], {"v": 1, "t": T.format(0, 6), "run": run, "ev": "end",
                                               "span": "abc123"})

    def test_mark_writes_its_options(self):
        run = self.start()
        out = self.rl("mark", "--run", run, "--issue", "7", "--event", "stopped", "--sha", "abc",
                      "--at", T.format(0, 5))
        self.assertEqual(out.returncode, 0)
        self.assertEqual(self.lines(run)[-1], {"v": 1, "t": T.format(0, 5), "run": run, "ev": "mark",
                                               "issue": 7, "event": "stopped", "sha": "abc"})
        self.rl("mark", "--run", run, "--issue", "8", "--event", "skipped", "--at", T.format(0, 6))
        self.assertEqual(self.lines(run)[-1], {"v": 1, "t": T.format(0, 6), "run": run, "ev": "mark",
                                               "issue": 8, "event": "skipped"})

    def test_close_counts_each_outcome(self):
        run = self.start()
        self.begin(run, "build", T.format(0, 1))
        for issue, event in ((1, "merged"), (2, "merged"), (3, "stopped")):
            self.rl("mark", "--run", run, "--issue", str(issue), "--event", event, "--at", T.format(0, 2))
        out = self.rl("close", "--run", run, "--at", T.format(0, 9))
        self.assertEqual(out.returncode, 0)
        self.assertEqual(self.lines(run)[-1], {"v": 1, "t": T.format(0, 9), "run": run, "ev": "run_end",
                                               "merged": 2, "stopped": 1, "skipped": 0})

    def test_a_time_is_written_in_utc(self):
        run = self.start()
        env = {**ENV, "TZ": "Asia/Tokyo"}
        for given in ("2026-11-29T10:00:00", "2026-11-29T10:00:00Z", "2026-11-29T12:00:00+02:00",
                      "2026-11-29T19:00:00+09:00"):
            before = len(self.lines(run))
            out = self.rl("begin", "--run", run, "--phase", "build", "--at", given, env=env)
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertEqual(len(self.lines(run)), before + 1, given)
            self.assertEqual(self.lines(run)[-1]["t"], "2026-11-29T10:00:00Z", given)

    def test_a_new_file_is_readable_by_all_and_writable_by_its_owner(self):
        run = self.rl("start", umask=0o022).stdout.strip()
        self.assertEqual((self.runs / f"{run}.jsonl").stat().st_mode & 0o777, 0o644)

    def test_a_line_that_cannot_be_read_does_not_hide_the_lines_after_it(self):
        run = self.start()
        with open(self.runs / f"{run}.jsonl", "a") as f:
            f.write("this is not json\n")
        self.begin(run, "build", T.format(0, 10))
        self.assertEqual([s["phase"] for s in json.loads(self.now("--at", T.format(1, 0)).stdout)["open"]],
                         ["build"])


class TestNotWritten(RunLogCase):
    def test_a_missing_file_is_said_once_with_the_reason_and_exits_0(self):
        out = self.rl("begin", "--run", "20261129T100000Z-abcd", "--phase", "build")
        self.assertEqual(out.returncode, 0)
        self.assertEqual(out.stderr, "run_log: not written: No such file or directory\n")
        self.assertEqual(out.stdout.strip().__len__(), 6)
        self.assertFalse((self.runs / "20261129T100000Z-abcd.jsonl").exists())

    def test_outside_a_repo_nothing_is_written_and_the_readers_have_nothing(self):
        plain = self.tmp / "plain"
        plain.mkdir()
        out = self.rl("start", cwd=plain)
        self.assertEqual(out.returncode, 0)
        self.assertRegex(out.stdout.strip(), r"^\d{8}T\d{6}Z-[0-9a-f]{4}$")
        self.assertTrue(out.stderr.startswith("run_log: not written:"))
        for args in (("end", "--span", "a"), ("mark", "--issue", "1", "--event", "merged"), ("close",)):
            out = self.rl(*args[:1], "--run", "20261129T100000Z-abcd", *args[1:], cwd=plain)
            self.assertEqual(out.returncode, 0, args)
            self.assertTrue(out.stderr.startswith("run_log: not written:"), args)
        out = self.rl("now", cwd=plain)
        self.assertEqual((out.returncode, out.stdout.strip()), (3, "no run log here"))
        out = self.rl("summary", cwd=plain)
        self.assertEqual((out.returncode, out.stdout.strip()), (3, "no timed steps"))
        self.assertEqual(list(plain.iterdir()), [])

    def test_a_git_that_prints_nothing_or_fails_is_not_a_repository(self):
        shims = self.tmp / "shims"
        shims.mkdir()
        for name, body in (("empty", "exit 0"), ("failed", "echo somewhere; exit 1")):
            plain = self.tmp / name
            plain.mkdir()
            shim = shims / "git"
            shim.write_text(f"#!/bin/sh\n{body}\n")
            shim.chmod(0o755)
            env = {**ENV, "PATH": f"{shims}:{ENV['PATH']}"}
            out = self.rl("start", cwd=plain, env=env)
            self.assertEqual(out.returncode, 0, name)
            self.assertTrue(out.stderr.startswith("run_log: not written:"), name)
            self.assertEqual(list(plain.iterdir()), [], name)


class TestNow(RunLogCase):
    def scenario(self):
        run = self.start(T.format(0, 0))
        self.rl("begin", "--run", run, "--phase", "build", "--issue", "7", "--round", "2", "--job", "rev",
                "--at", T.format(0, 10))
        self.rl("begin", "--run", run, "--phase", "review", "--issue", "7", "--at", T.format(30, 0))
        for issue, event, at in ((5, "merged", T.format(40, 0)), (6, "stopped", T.format(41, 0)),
                                 (8, "merged", T.format(42, 0))):
            self.rl("mark", "--run", run, "--issue", str(issue), "--event", event, "--at", at)
        self.rl("begin", "--run", run, "--phase", "verify", "--issue", "7", "--job", "j", "--at", "2026-11-29T11:00:00Z")
        self.rl("mark", "--run", run, "--issue", "9", "--event", "skipped", "--at", "2026-11-29T11:00:30Z")
        return run

    def test_now_json_has_every_field(self):
        run = self.scenario()
        out = self.rl("now", "--json", "--at", "2026-11-29T11:02:05Z")
        self.assertEqual(out.returncode, 0)
        d = lambda phase, round_, job, since, seconds: {"phase": phase, "round": round_, "job": job,
                                                        "since": since, "seconds": seconds}
        self.assertEqual(json.loads(out.stdout), {
            "run": run, "kind": "auto-dev", "started": "2026-11-29T10:00:00Z", "elapsed": 3725,
            "merged": 2, "stopped": 1, "skipped": 1, "issue": 7,
            "open": [d("build", 2, "rev", "2026-11-29T10:00:10Z", 3715),
                     d("review", None, None, "2026-11-29T10:30:00Z", 1925),
                     d("verify", None, "j", "2026-11-29T11:00:00Z", 125)],
            "idle": 95, "ended": False, "may_have_stopped": False})

    def test_now_prints_what_the_run_is_doing(self):
        run = self.scenario()
        out = self.rl("now", "--at", "2026-11-29T11:02:05Z")
        self.assertEqual(out.returncode, 0)
        lines = out.stdout.splitlines()
        for want in (f"run {run} (auto-dev) started 2026-11-29T10:00:00Z, elapsed 1:02:05",
                     "merged 2, stopped 1, skipped 1",
                     "issue: 7",
                     "step: build round 2 job rev since 2026-11-29T10:00:10Z (1:01:55)",
                     "step: review since 2026-11-29T10:30:00Z (0:32:05)",
                     "step: verify job j since 2026-11-29T11:00:00Z (0:02:05)",
                     "last line 0:01:35 ago"):
            self.assertIn(want, lines)
        self.assertNotIn("run ended", out.stdout)
        self.assertNotIn("may have stopped", out.stdout)

    def test_a_run_with_no_issue_and_no_kind(self):
        run = self.rl("start", "--at", T.format(0, 0)).stdout.strip()
        data = json.loads(self.now("--at", T.format(0, 5)).stdout)
        self.assertEqual((data["kind"], data["issue"], data["open"], data["elapsed"]), (None, None, [], 5))
        self.assertIn(f"run {run} (unknown) started", self.rl("now", "--at", T.format(0, 5)).stdout)

    def test_the_last_begin_with_an_issue_is_the_issue(self):
        run = self.start()
        self.rl("begin", "--run", run, "--phase", "build", "--issue", "3", "--at", T.format(0, 1))
        self.rl("begin", "--run", run, "--phase", "build", "--issue", "4", "--at", T.format(0, 2))
        self.rl("begin", "--run", run, "--phase", "build", "--at", T.format(0, 3))
        self.rl("mark", "--run", run, "--issue", "9", "--event", "merged", "--at", T.format(0, 4))
        self.assertEqual(json.loads(self.now("--at", T.format(0, 9)).stdout)["issue"], 4)

    def test_quiet_for_30_minutes_to_the_second(self):
        self.start(T.format(0, 0))
        for at, stale in ((T.format(29, 59), False), (T.format(30, 0), True), (T.format(30, 59), True)):
            self.assertEqual(json.loads(self.now("--at", at).stdout)["may_have_stopped"], stale, at)
        out = self.rl("now", "--at", T.format(30, 0))
        self.assertIn("no line for 30 min: it may have stopped", out.stdout.splitlines())
        self.assertIn("no line for 45 min: it may have stopped", self.rl("now", "--at", T.format(45, 0)).stdout)
        self.assertEqual(self.rl("now", "--at", T.format(29, 59)).returncode, 0)

    def test_an_ended_run_says_so_and_is_never_quiet(self):
        run = self.start(T.format(0, 0))
        self.rl("mark", "--run", run, "--issue", "1", "--event", "merged", "--at", T.format(1, 0))
        self.rl("close", "--run", run, "--at", T.format(2, 0))
        later = "2026-11-29T13:00:00Z"
        data = json.loads(self.now("--at", later).stdout)
        self.assertEqual((data["ended"], data["may_have_stopped"], data["merged"], data["idle"]),
                         (True, False, 1, 10680))
        out = self.rl("now", "--at", later)
        self.assertIn("run ended", out.stdout.splitlines())
        self.assertIn("merged 1, stopped 0, skipped 0", out.stdout.splitlines())
        self.assertIn("last line 2:58:00 ago", out.stdout.splitlines())
        self.assertNotIn("may have stopped", out.stdout)

    def test_hms(self):
        spec = importlib.util.spec_from_file_location("run_log_under_test", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        for seconds, want in ((0, "0:00:00"), (59, "0:00:59"), (60, "0:01:00"), (3599, "0:59:59"),
                              (3600, "1:00:00"), (3660, "1:01:00"), (3725, "1:02:05"), (45296, "12:34:56"),
                              (86399, "23:59:59"), (360000, "100:00:00"), (61.9, "0:01:01")):
            self.assertEqual(module.hms(seconds), want, seconds)


class TestSummary(RunLogCase):
    def span(self, run, phase, issue, begin_at, end_at, *extra):
        span = self.rl("begin", "--run", run, "--phase", phase, *(("--issue", str(issue)) if issue else ()),
                       "--at", begin_at, *extra).stdout.strip()
        if end_at:
            self.end(run, span, end_at)
        return span

    def test_the_whole_summary(self):
        run = self.start(T.format(0, 0))
        self.span(run, "build", 1, T.format(0, 10), T.format(0, 20))
        self.span(run, "review", 1, T.format(0, 20), T.format(0, 50))
        self.rl("mark", "--run", run, "--issue", "1", "--event", "merged", "--at", T.format(0, 55))
        self.span(run, "build", 2, T.format(1, 0), T.format(1, 25))
        self.rl("mark", "--run", run, "--issue", "2", "--event", "stopped", "--at", T.format(1, 26))
        self.span(run, "verify", 2, T.format(1, 30), None)
        want = {"run": run, "wall": 90, "issues": {"1": {"build": 10, "review": 30}, "2": {"build": 25}},
                "unfinished": [{"issue": 2, "phase": "verify"}], "gap_after_merge": {"1": 5},
                "share": {"build": 38.9, "review": 33.3}, "repeat_suite_runs": 0}
        self.assertEqual(self.summary(), want)
        out = self.rl("summary")
        self.assertEqual(out.returncode, 0)
        lines = out.stdout.splitlines()
        for text in (f"run {run}: 0:01:30 wall", "issue 1: build 10s, review 30s", "issue 2: build 25s",
                     "unfinished: issue 2 verify", "gap after issue 1 merged: 5s",
                     "share of run: build 38.9%, review 33.3%",
                     "repeat suite runs on an unchanged commit: 0"):
            self.assertTrue(any(text in x for x in lines), text)

    def test_a_run_that_took_no_time_has_a_share_of_zero(self):
        run = self.start(T.format(0, 0))
        self.span(run, "build", 1, T.format(0, 0), T.format(0, 0))
        self.assertEqual(self.summary(), {"run": run, "wall": 0, "issues": {"1": {"build": 0}},
                                          "unfinished": [], "gap_after_merge": {},
                                          "share": {"build": 0.0}, "repeat_suite_runs": 0})

    def test_an_open_span_gets_no_seconds(self):
        run = self.start(T.format(0, 0))
        self.span(run, "build", 1, T.format(0, 10), T.format(0, 20))
        self.span(run, "review", 1, T.format(0, 30), None)
        self.span(run, "suite_full", 1, T.format(0, 40), T.format(0, 50))
        data = self.summary()
        self.assertEqual(data["issues"], {"1": {"build": 10, "suite_full": 10}})
        self.assertEqual(data["unfinished"], [{"issue": 1, "phase": "review"}])

    def test_an_end_with_no_begin_is_ignored(self):
        run = self.start(T.format(0, 0))
        self.span(run, "build", 1, T.format(0, 10), T.format(0, 20))
        self.end(run, "deadbe", T.format(0, 30))
        span = self.span(run, "review", 1, T.format(0, 40), T.format(0, 50))
        self.end(run, span, T.format(0, 55))
        self.assertEqual(self.summary()["issues"], {"1": {"build": 10, "review": 10}})

    def test_repeat_suite_runs_are_per_issue_and_each_counts(self):
        run = self.start(T.format(0, 0))
        self.span(run, "suite_full", 1, T.format(1, 0), T.format(1, 30), "--sha", "aaa")
        self.span(run, "suite_full", 2, T.format(2, 0), T.format(2, 30), "--sha", "aaa")
        self.assertEqual(self.summary()["repeat_suite_runs"], 0)
        self.span(run, "suite_full", 1, T.format(3, 0), T.format(3, 30), "--sha", "aaa")
        self.assertEqual(self.summary()["repeat_suite_runs"], 1)
        self.span(run, "suite_full", 1, T.format(4, 0), T.format(4, 30), "--sha", "aaa")
        self.assertEqual(self.summary()["repeat_suite_runs"], 2)

    def test_the_gap_belongs_to_a_merge_and_the_next_issues_begin(self):
        run = self.start(T.format(0, 0))
        self.span(run, "build", 1, T.format(4, 0), T.format(4, 30))
        self.rl("mark", "--run", run, "--issue", "1", "--event", "merged", "--at", T.format(5, 0))
        self.rl("mark", "--run", run, "--issue", "3", "--event", "stopped", "--at", T.format(5, 10))
        self.span(run, "branch", 2, T.format(5, 40), T.format(5, 50))
        self.assertEqual(self.summary()["gap_after_merge"], {"1": 40})

    def test_a_begin_before_the_merge_is_not_after_it(self):
        run = self.start(T.format(0, 0))
        self.span(run, "build", 1, T.format(3, 0), T.format(3, 30))
        span = self.span(run, "build", 2, T.format(4, 0), None)
        self.rl("mark", "--run", run, "--issue", "1", "--event", "merged", "--at", T.format(5, 0))
        self.end(run, span, T.format(5, 30))
        self.assertEqual(self.summary()["gap_after_merge"], {})

    def test_last_and_run_choose_which_runs(self):
        older = self.start(T.format(0, 0))
        self.span(older, "build", 1, T.format(0, 10), T.format(0, 20))
        newer = self.start(T.format(5, 0))
        self.span(newer, "build", 1, T.format(5, 10), T.format(5, 30))
        out = json.loads(self.rl("summary", "--json").stdout)
        self.assertEqual([r["run"] for r in out], [newer])
        out = json.loads(self.rl("summary", "--json", "--last", "2").stdout)
        self.assertEqual([r["run"] for r in out], [older, newer])
        out = json.loads(self.rl("summary", "--json", "--run", older).stdout)
        self.assertEqual([r["run"] for r in out], [older])
        text = self.rl("summary", "--last", "2").stdout
        self.assertLess(text.index(older), text.index(newer))


if __name__ == "__main__":
    unittest.main()
