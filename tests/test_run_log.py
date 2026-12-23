#!/usr/bin/env python3
"""Tests for run_log.py, the timed log of an unattended run (gogogo#360, #390).

Each test runs the script as a subprocess in a temporary git repo that has a
linked worktree, with fixed times given by --at, and with session files written
into a temporary Claude Code config folder.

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

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_run_steps import FULL, SESSION, SessionFile, stamp  # noqa: E402

SCRIPT = Path(__file__).resolve().parents[1] / "plugins" / "gogogo" / "scripts" / "run_log.py"
ENV = {**{k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_SESSION_ID"},
       "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
ALLOWED_KEYS = {"v", "t", "run", "ev", "kind", "queue", "count", "issue", "sha", "event", "session",
                "merged", "stopped", "skipped"}
PROFILE = """+++
[[lanes]]
name = "automated"
run = "python3 manage.py test --keepdb --parallel auto"
focused = "python3 manage.py test <module> --keepdb"
+++
"""
T = "2026-11-29T10:{:02d}:{:02d}Z"
OTHER = "33333333-aaaa-4bbb-8ccc-444444444444"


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
        (self.repo / ".agents").mkdir()
        (self.repo / ".agents" / "dev-process.md").write_text(PROFILE)
        self.runs = self.repo / ".git" / "gogogo" / "runs"
        self.config = self.tmp / "config"
        self.env = {**ENV, "CLAUDE_CONFIG_DIR": str(self.config)}

    def rl(self, *args, cwd=None, env=None, umask=None, session=None):
        env = env or {**self.env, **({"CLAUDE_CODE_SESSION_ID": session} if session else {})}
        return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=cwd or self.repo, env=env,
                              capture_output=True, text=True,
                              preexec_fn=(lambda: os.umask(umask)) if umask is not None else None)

    def start(self, at=T.format(0, 0), cwd=None, session=None):
        out = self.rl("start", "--kind", "auto-dev", "--at", at, cwd=cwd, session=session)
        self.assertEqual(out.returncode, 0, out.stderr)
        return out.stdout.strip()

    def mark(self, run, issue, event, at, session=None):
        out = self.rl("mark", "--run", run, "--issue", str(issue), "--event", event, "--at", at, session=session)
        self.assertEqual((out.returncode, out.stderr), (0, ""))

    def close(self, run, at, session=None):
        out = self.rl("close", "--run", run, "--at", at, session=session)
        self.assertEqual((out.returncode, out.stderr), (0, ""))
        return out.stdout.strip()

    def file(self, **kwargs):
        return SessionFile(self.config, **kwargs)

    def lines(self, run):
        return [json.loads(x) for x in (self.runs / f"{run}.jsonl").read_text().splitlines()]

    def kept(self, run):
        path = self.runs / f"{run}.steps.json"
        return json.loads(path.read_text()) if path.exists() else None

    def now(self, *args):
        out = self.rl("now", "--json", *args)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        return json.loads(out.stdout)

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


class TestReaders(RunLogCase):
    def test_6_now_shows_the_newer_run_and_run_names_the_older(self):
        older = self.start(T.format(0, 0))
        newer = self.start(T.format(5, 0))
        self.assertEqual(self.now("--at", T.format(6, 0))["run"], newer)
        self.assertEqual(self.now("--run", older, "--at", T.format(6, 0))["run"], older)

    def test_7_no_evidence_exits_3(self):
        out = self.rl("now")
        self.assertEqual((out.returncode, out.stdout.strip()), (3, "no run log here"))
        for args in ((), ("--json",)):
            out = self.rl("summary", *args)
            self.assertEqual((out.returncode, out.stdout.strip()), (3, "no timed steps"))

    def test_summary_last_must_be_positive(self):
        self.start()
        for value in ("0", "-1"):
            self.assertEqual(self.rl("summary", "--last", value).returncode, 2, value)

    def test_13_a_run_quiet_for_over_30_minutes_may_have_stopped(self):
        self.start()
        quiet = self.rl("now", "--at", "2026-11-29T10:31:00Z")
        self.assertIn("may have stopped", quiet.stdout)
        recent = self.rl("now", "--at", "2026-11-29T10:29:00Z")
        self.assertNotIn("may have stopped", recent.stdout)

    def test_a_log_of_steps_logged_by_hand_is_still_read(self):
        run = self.start(session=SESSION)
        with open(self.runs / f"{run}.jsonl", "a") as f:
            for ev in ("begin", "end"):
                f.write(json.dumps({"v": 1, "t": T.format(1, 0), "run": run, "ev": ev, "span": "abc123",
                                    "phase": "build", "issue": 9}) + "\n")
        self.file().bash(10, 40, f"cd /r/x-wt-1; {FULL}")
        self.assertEqual(list(self.summary()["issues"]), ["1"])
        self.assertEqual(self.now("--at", T.format(2, 0))["issue"], 1)
        shutil.rmtree(self.config)
        (self.runs / f"{run}.steps.json").unlink()
        self.assertEqual(json.loads(self.rl("summary", "--json").stdout)[0]["wall"], 0)
        self.assertEqual(self.now("--at", T.format(2, 0))["idle"], 120)


class TestKept(RunLogCase):
    """What was read outlives the session files, and a worse read never replaces it."""

    def closed_run(self):
        run = self.start(session=SESSION)
        self.file().bash(10, 40, f"cd /r/x-wt-1; {FULL}").bash(50, 55, f"cd /r/x-wt-2; {FULL} &")
        self.file(agent="agent-a").say(1, "x")
        return run, self.close(run, T.format(2, 0), session=SESSION)

    def test_13_close_keeps_the_steps_and_says_how_many(self):
        run, said = self.closed_run()
        self.assertEqual(said, "run_log: 2 steps read for 2 issues, 1 without an end")
        kept = self.kept(run)
        self.assertEqual((kept["v"], kept["run"], kept["complete"], len(kept["steps"])), (1, run, True, 2))
        self.assertEqual([f.name for f in self.runs.iterdir() if f.name.endswith(".tmp")], [])

    def test_13_the_steps_outlive_the_session_files(self):
        run, _ = self.closed_run()
        before = self.summary()
        shutil.rmtree(self.config)
        self.assertEqual(self.summary(), before)
        self.assertEqual(before["steps"], 2)
        self.assertEqual(before["steps_unread"], None)

    def test_13_a_read_that_finds_fewer_session_files_does_not_replace_it(self):
        run, _ = self.closed_run()
        before = self.kept(run)
        (self.config / "projects" / "-some-repo" / SESSION / "subagents" / "agent-a.jsonl").unlink()
        self.assertEqual(self.summary()["transcripts"], 2)
        self.assertEqual(self.kept(run), before)

    def test_14_a_failed_read_leaves_the_file_and_shows_its_reason(self):
        run, _ = self.closed_run()
        before = self.kept(run)
        self.file().path.write_text('{"type":"new"}\n')
        out = self.rl("summary")
        self.assertEqual(out.returncode, 3)
        self.assertIn("  steps not read: session files not understood (Claude Code 9.9.9)", out.stdout)
        self.assertEqual(self.kept(run), before)

    def test_close_of_a_run_that_cannot_be_read_says_why(self):
        run = self.start(session=SESSION)
        self.assertEqual(self.close(run, T.format(2, 0)), "run_log: steps not read: session files not found")
        self.assertIsNone(self.kept(run))
        run = self.start(T.format(3, 0))
        self.assertEqual(self.close(run, T.format(4, 0)), "run_log: steps not read: no session recorded")

    def test_14_a_read_with_no_steps_yet_never_replaces_the_file(self):
        run, _ = self.closed_run()
        before, shown = self.kept(run), self.summary()
        for path in (self.config / "projects").rglob("*.jsonl"):
            path.write_text("")
        self.file().bash(500, 501, "ls")
        self.file(agent="agent-a").say(1, "x")
        self.assertEqual(self.summary(), shown)
        self.assertEqual(self.kept(run), before)

    def test_close_before_any_other_tool_call_says_there_are_no_steps_yet(self):
        self.file().use(1, "ls")
        run = self.start(T.format(1, 0), session=SESSION)
        self.assertEqual(self.close(run, T.format(2, 0)), "run_log: steps not read: no steps yet")
        self.assertIsNone(self.kept(run))

    def test_a_steps_file_that_cannot_be_written_is_said_and_stops_nothing(self):
        run = self.start(session=SESSION)
        self.file().bash(10, 40, FULL)
        (self.runs / f"{run}.steps.json").mkdir()
        out = self.rl("close", "--run", run, "--at", T.format(2, 0))
        self.assertEqual((out.returncode, out.stdout.strip()),
                         (0, "run_log: 1 steps read for 0 issues, 0 without an end"))
        self.assertEqual(out.stderr, "run_log: not written: Is a directory\n")

    def test_the_session_files_are_in_the_home_folder_by_default(self):
        self.start(session=SESSION)
        SessionFile(self.tmp / ".claude").bash(10, 40, FULL)
        env = {**{k: v for k, v in ENV.items() if k != "CLAUDE_CONFIG_DIR"}, "HOME": str(self.tmp)}
        self.assertEqual(self.rl("summary", env=env).returncode, 0)

    def test_a_kept_file_that_cannot_be_read_is_replaced(self):
        run, _ = self.closed_run()
        for text in ("{", "[]", "{}"):
            (self.runs / f"{run}.steps.json").write_text(text)
            self.summary()
            self.assertEqual(len(self.kept(run)["steps"]), 2)

    def test_15_start_keeps_the_newest_earlier_run_nothing_closed(self):
        run = self.start(session=SESSION)
        self.file().bash(10, 40, FULL)
        self.assertEqual(self.summary()["steps"], 1)
        self.assertFalse(self.kept(run)["complete"])
        self.file().bash(50, 60, FULL).bash(310, 320, FULL)
        before = self.lines(run)
        out = self.rl("start", "--at", T.format(5, 0), session=SESSION)
        self.assertEqual(out.stderr, f"run_log: run {run} was never closed: 2 steps read for 0 issues, 0 without an end\n")
        self.assertRegex(out.stdout, r"^\d{8}T\d{6}Z-[0-9a-f]{4}\n$")
        self.assertEqual(self.lines(run), before)
        self.assertEqual((self.kept(run)["complete"], len(self.kept(run)["steps"])), (True, 2))

    def test_15_a_run_is_caught_up_once_also_after_a_summary(self):
        run = self.start(session=SESSION)
        self.file().bash(10, 40, FULL)
        (self.runs / f"{self.start(T.format(5, 0), session=SESSION)}.jsonl").unlink()
        self.assertEqual(self.summary("--run", run)["steps"], 1)
        self.assertTrue(self.kept(run)["complete"])
        self.assertEqual(self.rl("start", "--at", T.format(6, 0)).stderr, "")

    def test_15_a_closed_run_or_an_older_one_is_not_caught_up(self):
        self.start(session=SESSION)
        closed = self.start(T.format(1, 0), session=OTHER)
        self.close(closed, T.format(2, 0))
        self.start(T.format(9, 0), session=OTHER)          # newer than the run below, so not earlier
        out = self.rl("start", "--at", T.format(3, 0), session=OTHER)
        self.assertEqual(out.stderr, "")

    def test_15_a_run_whose_steps_cannot_be_read_is_said_in_one_line(self):
        run = self.start(session=SESSION)
        out = self.rl("start", "--at", T.format(5, 0))
        self.assertEqual(out.stderr, f"run_log: run {run} was never closed: steps not read: session files not found\n")


class TestWindows(RunLogCase):
    def steps(self, run):
        self.summary("--run", run)
        return [s["start"] for s in self.kept(run)["steps"]]

    def test_16_two_runs_in_one_session_show_only_their_own_steps(self):
        first = self.start(session=SESSION)
        second = self.start(T.format(5, 0), session=SESSION)
        third = self.start(T.format(10, 0), session=SESSION)
        self.file().bash(10, 20, FULL).bash(310, 320, FULL).bash(610, 620, FULL).bash(700, 710, FULL)
        self.close(third, T.format(11, 0), session=SESSION)
        self.assertEqual(self.steps(first), [stamp(10)])
        self.assertEqual(self.steps(second), [stamp(310)])
        self.assertEqual(self.steps(third), [stamp(610)])

    def test_16_two_starts_in_the_same_second_do_not_end_each_other(self):
        first = self.start(session=SESSION)
        self.start(session=SESSION)
        self.file().bash(10, 20, FULL)
        self.assertEqual(self.steps(first), [stamp(10)])

    def test_16_a_run_closed_twice_ends_at_its_last_close(self):
        run = self.start(session=SESSION)
        self.close(run, T.format(1, 0), session=SESSION)
        self.mark(run, 1, "merged", T.format(3, 0), session=SESSION)
        self.file().bash(10, 20, FULL).bash(120, 130, "git push")
        self.assertEqual(self.steps(run), [stamp(10)])
        self.close(run, T.format(5, 0), session=SESSION)
        self.assertEqual(self.steps(run), [stamp(10), stamp(120)])
        self.assertEqual(self.summary()["wall"], 300)

    def test_16_another_sessions_start_does_not_end_a_run(self):
        first = self.start(session=SESSION)
        self.start(T.format(5, 0), session=OTHER)
        self.file().bash(10, 20, FULL).bash(310, 320, FULL)
        self.assertEqual(self.steps(first), [stamp(10), stamp(310)])

    def test_16_a_run_of_two_sessions_shows_the_steps_of_both(self):
        run = self.start(session=SESSION)
        self.mark(run, 1, "merged", T.format(1, 0), session=OTHER)
        self.file().bash(10, 20, FULL)
        self.file(session=OTHER).bash(70, 80, FULL)
        self.assertEqual(self.steps(run), [stamp(10), stamp(70)])

    def test_16_a_session_is_named_for_a_log_that_records_none(self):
        run = self.start()
        self.file().bash(10, 20, FULL)
        self.assertEqual(self.rl("summary", "--run", run).returncode, 3)
        self.assertEqual(self.summary("--run", run, "--session", SESSION)["steps"], 1)
        self.assertEqual(self.summary("--run", run)["steps"], 1)


class TestWrites(RunLogCase):
    def test_11_every_line_is_one_json_object_of_known_keys(self):
        run = self.start(session=SESSION)
        self.rl("mark", "--run", run, "--issue", "7", "--event", "merged", "--sha", "abc", session=SESSION)
        self.rl("close", "--run", run, session=SESSION)
        lines = self.lines(run)
        self.assertEqual([x["ev"] for x in lines], ["run_start", "mark", "run_end"])
        for line in lines:
            self.assertLessEqual(set(line), ALLOWED_KEYS)
            self.assertEqual((line["v"], line["session"]), (1, SESSION))

    def test_12_eight_writers_at_once_lose_no_line(self):
        run = self.start()
        loop = (f"for i in 1 2 3 4 5 6 7 8 9 10; do {sys.executable} {SCRIPT} mark --run {run} "
                f"--issue 1 --event merged >/dev/null; done")
        procs = [subprocess.Popen(["sh", "-c", loop], cwd=self.repo, env=self.env) for _ in range(8)]
        for proc in procs:
            self.assertEqual(proc.wait(), 0)
        self.assertEqual(len(self.lines(run)), 81)


class TestArguments(RunLogCase):
    def test_choices_are_accepted(self):
        for kind in ("auto-dev", "dev"):
            run = self.rl("start", "--kind", kind).stdout.strip()
            self.assertEqual(self.lines(run)[0]["kind"], kind)
        for event in ("merged", "stopped", "skipped"):
            self.assertEqual(self.rl("mark", "--run", run, "--issue", "1", "--event", event).returncode, 0)
            self.assertEqual(self.lines(run)[-1]["event"], event)

    def test_a_bad_argument_exits_2_and_writes_nothing(self):
        run = self.start()
        bad = [("mark", "--run", run, "--event", "merged"),
               ("mark", "--run", run, "--issue", "1"),
               ("mark", "--run", run, "--issue", "1", "--event", "lost"),
               ("mark", "--run", run, "--issue", "x", "--event", "merged"),
               ("mark", "--run", run, "--issue", "1", "--event", "merged", "--at", "yesterday"),
               ("mark", "--run", "nope", "--issue", "1", "--event", "merged"),
               ("mark", "--issue", "1", "--event", "merged"),
               ("close",),
               ("start", "--kind", "weekly"),
               ("start", "--count", "x"),
               ("now", "--run", "nope"),
               ("summary", "--run", "nope"),
               ("summary", "--last", "x"),
               ("summary", "--session", SESSION),
               ("summary", "--run", run, "--session", "../x"),
               ("summary", "--run", run, "--last", "2"),
               ()]
        for args in bad:
            out = self.rl(*args)
            self.assertEqual(out.returncode, 2, args)
        self.assertEqual(len(self.lines(run)), 1)

    def test_20_the_commands_that_logged_steps_are_gone(self):
        run = self.start()
        for args in (("begin", "--run", run, "--phase", "build"), ("end", "--run", run, "--span", "abc123"),
                     ("wrap", "--run", run, "--phase", "build", "--", "true")):
            out = self.rl(*args)
            self.assertEqual(out.returncode, 2, args)
            self.assertIn("invalid choice", out.stderr)
        self.assertEqual(len(self.lines(run)), 1)

    def test_summary_last_one_and_two_are_accepted(self):
        self.start(session=SESSION)
        self.file().bash(10, 20, FULL)
        for value in ("1", "2"):
            self.assertEqual(self.rl("summary", "--last", value).returncode, 0, value)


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

    def test_12_start_records_the_session_and_prints_only_the_run_id(self):
        out = self.rl("start", "--at", T.format(0, 0), session=SESSION)
        self.assertRegex(out.stdout, r"^20261129T100000Z-[0-9a-f]{4}\n$")
        self.assertEqual(out.stderr, "")
        self.assertEqual(self.lines(out.stdout.strip())[0]["session"], SESSION)

    def test_a_session_value_that_is_no_id_is_not_written(self):
        run = self.start(session="a/b *")
        self.assertNotIn("session", self.lines(run)[0])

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
        for issue, event in ((1, "merged"), (2, "merged"), (3, "stopped")):
            self.mark(run, issue, event, T.format(0, 2))
        self.close(run, T.format(0, 9))
        self.assertEqual(self.lines(run)[-1], {"v": 1, "t": T.format(0, 9), "run": run, "ev": "run_end",
                                               "merged": 2, "stopped": 1, "skipped": 0})

    def test_a_time_is_written_in_utc(self):
        run = self.start()
        env = {**self.env, "TZ": "Asia/Tokyo"}
        for given in ("2026-11-29T10:00:00", "2026-11-29T10:00:00Z", "2026-11-29T12:00:00+02:00",
                      "2026-11-29T19:00:00+09:00"):
            before = len(self.lines(run))
            out = self.rl("mark", "--run", run, "--issue", "1", "--event", "merged", "--at", given, env=env)
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertEqual(len(self.lines(run)), before + 1, given)
            self.assertEqual(self.lines(run)[-1]["t"], "2026-11-29T10:00:00Z", given)

    def test_a_new_file_is_readable_by_all_and_writable_by_its_owner(self):
        run = self.rl("start", umask=0o022).stdout.strip()
        self.assertEqual((self.runs / f"{run}.jsonl").stat().st_mode & 0o777, 0o644)

    def test_a_line_that_cannot_be_read_does_not_hide_the_lines_after_it(self):
        run = self.start()
        with open(self.runs / f"{run}.jsonl", "a") as f:
            f.write("this is not json\n[]\n{}\n")
        with open(self.runs / f"{run}.jsonl", "ab") as f:
            f.write(b"\xff\n")
        self.mark(run, 1, "merged", T.format(0, 10))
        self.assertEqual(self.now("--at", T.format(1, 0))["merged"], 1)


class TestNotWritten(RunLogCase):
    def test_a_missing_file_is_said_once_with_the_reason_and_exits_0(self):
        out = self.rl("mark", "--run", "20261129T100000Z-abcd", "--issue", "1", "--event", "merged")
        self.assertEqual(out.returncode, 0)
        self.assertEqual((out.stdout, out.stderr), ("", "run_log: not written: No such file or directory\n"))
        self.assertFalse((self.runs / "20261129T100000Z-abcd.jsonl").exists())

    def test_outside_a_repo_nothing_is_written_and_the_readers_have_nothing(self):
        plain = self.tmp / "plain"
        plain.mkdir()
        out = self.rl("start", cwd=plain)
        self.assertEqual(out.returncode, 0)
        self.assertRegex(out.stdout.strip(), r"^\d{8}T\d{6}Z-[0-9a-f]{4}$")
        self.assertEqual(out.stderr, "run_log: not written: not a git repository\n")
        for args in (("mark", "--issue", "1", "--event", "merged"), ("close",)):
            out = self.rl(*args[:1], "--run", "20261129T100000Z-abcd", *args[1:], cwd=plain)
            self.assertEqual(out.returncode, 0, args)
            self.assertTrue(out.stderr.startswith("run_log: not written:"), args)
        self.assertEqual(out.stdout, "run_log: steps not read: no session recorded\n")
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
            env = {**self.env, "PATH": f"{shims}:{ENV['PATH']}"}
            out = self.rl("start", cwd=plain, env=env)
            self.assertEqual(out.returncode, 0, name)
            self.assertTrue(out.stderr.startswith("run_log: not written:"), name)
            self.assertEqual(list(plain.iterdir()), [], name)

    def test_a_repo_without_a_profile_still_reads_the_common_steps(self):
        (self.repo / ".agents" / "dev-process.md").unlink()
        run = self.start(session=SESSION)
        self.file().bash(10, 20, "git push").bash(30, 40, FULL)
        self.assertEqual(self.close(run, T.format(1, 0)), "run_log: 1 steps read for 0 issues, 0 without an end")


class TestNow(RunLogCase):
    def scenario(self):
        """A run with a review and a detached suite open on issue 7, and four outcomes."""
        run = self.start(T.format(0, 0), session=SESSION)
        main = self.file()
        main.bash(10, 60, f"cd /r/x-wt-7; {FULL}").bash(70, 71, f"cd /r/x-wt-7; nohup {FULL} &")
        main.bash(75, 80, "cd /r/x-wt-7; git push").bash(100, 101, f"cd /r/x-wt-7; {FULL} &")
        self.file(agent="agent-r", meta={"name": "code-review"}).say(90, "review /r/x-wt-7").say(3600, "still going")
        for issue, event, at in ((5, "merged", T.format(40, 0)), (6, "stopped", T.format(41, 0)),
                                 (8, "merged", T.format(42, 0)), (9, "skipped", T.format(43, 0))):
            self.mark(run, issue, event, at)
        return run

    def test_17_now_json_has_every_field(self):
        run = self.scenario()
        self.assertEqual(self.now("--at", "2026-11-29T11:02:05Z"), {
            "run": run, "kind": "auto-dev", "started": "2026-11-29T10:00:00Z", "elapsed": 3725,
            "merged": 2, "stopped": 1, "skipped": 1, "issue": 7,
            "open": [{"phase": "review", "issue": 7, "since": T.format(1, 30), "seconds": 3635, "detached": False},
                     {"phase": "suite_full", "issue": 7, "since": T.format(1, 40), "seconds": 3625, "detached": True}],
            "steps_unread": None, "idle": 125, "ended": False, "may_have_stopped": False})
        self.assertIsNone(self.kept(run))

    def test_17_now_prints_what_the_run_is_doing(self):
        run = self.scenario()
        out = self.rl("now", "--at", "2026-11-29T11:02:05Z")
        self.assertEqual((out.returncode, out.stdout.splitlines()), (0, [
            f"run {run} (auto-dev) started 2026-11-29T10:00:00Z, elapsed 1:02:05",
            "merged 2, stopped 1, skipped 1",
            "issue: 7",
            "step: review issue 7 since 2026-11-29T10:01:30Z (1:00:35)",
            "step: suite_full issue 7 since 2026-11-29T10:01:40Z (1:00:25), end unknown",
            "last sign of life 0:02:05 ago"]))

    def test_17_a_detached_suite_is_listed_until_its_own_issues_next_step(self):
        self.start(session=SESSION)
        main = self.file()
        main.bash(10, 11, f"cd /r/x-wt-7; {FULL} &").bash(20, 25, "cd /r/x-wt-8; git push")
        self.assertEqual([s["issue"] for s in self.now("--at", T.format(1, 0))["open"]], [7])
        self.assertEqual(self.now("--at", T.format(1, 0))["issue"], 8)
        main.bash(30, 35, "cd /r/x-wt-7; git push")
        self.assertEqual(self.now("--at", T.format(1, 0))["open"], [])

    def test_an_untold_background_step_is_listed_until_its_own_issues_next_step(self):
        self.start(session=SESSION)
        main = self.file()
        main.background(10, None, f"cd /r/x-wt-7; {FULL}").bash(20, 25, "cd /r/x-wt-8; git push")
        self.assertEqual([(s["phase"], s["issue"], s["detached"]) for s in self.now("--at", T.format(1, 0))["open"]],
                         [("suite_full", 7, False)])
        main.bash(30, 35, "cd /r/x-wt-7; git push")
        self.assertEqual(self.now("--at", T.format(1, 0))["open"], [])

    def test_a_foreground_step_still_open_is_listed_after_later_steps(self):
        self.start(session=SESSION)
        main = self.file()
        main.use(10, f"cd /r/x-wt-7; {FULL}")
        main.bash(20, 25, "cd /r/x-wt-7; git push")
        self.assertEqual([(s["phase"], s["detached"]) for s in self.now("--at", T.format(1, 0))["open"]],
                         [("suite_full", False)])

    def test_17_the_sessions_newest_line_is_the_sign_of_life(self):
        self.start(session=SESSION)
        main = self.file().say(1, "x")
        main.use(3600, "ls")
        self.assertEqual(self.now("--at", "2026-11-29T11:01:00Z")["may_have_stopped"], False)
        self.assertEqual(self.now("--at", "2026-11-29T11:01:00Z")["idle"], 60)
        self.assertEqual(self.now("--at", "2026-11-29T11:29:59Z")["may_have_stopped"], False)
        self.assertEqual(self.now("--at", "2026-11-29T11:30:00Z")["may_have_stopped"], True)
        self.assertEqual(self.now("--at", "2026-11-29T10:59:00Z")["idle"], 0)

    def test_a_run_with_no_issue_no_kind_and_no_session(self):
        run = self.rl("start", "--at", T.format(0, 0)).stdout.strip()
        data = self.now("--at", T.format(0, 5))
        self.assertEqual((data["kind"], data["issue"], data["open"], data["elapsed"], data["steps_unread"]),
                         (None, None, [], 5, "no session recorded"))
        out = self.rl("now", "--at", T.format(0, 5)).stdout
        self.assertIn(f"run {run} (unknown) started", out)
        self.assertIn("steps not read: no session recorded", out.splitlines())

    def test_quiet_for_30_minutes_to_the_second(self):
        self.start(T.format(0, 0))
        for at, stale in ((T.format(29, 59), False), (T.format(30, 0), True), (T.format(30, 59), True)):
            self.assertEqual(self.now("--at", at)["may_have_stopped"], stale, at)
        out = self.rl("now", "--at", T.format(30, 0))
        self.assertIn("no sign of life for 30 min: it may have stopped", out.stdout.splitlines())
        self.assertIn("no sign of life for 45 min: it may have stopped",
                      self.rl("now", "--at", T.format(45, 0)).stdout)
        self.assertEqual(self.rl("now", "--at", T.format(29, 59)).returncode, 0)

    def test_an_ended_run_says_so_is_never_quiet_and_reads_no_session_file(self):
        run = self.start(T.format(0, 0), session=SESSION)
        self.file().use(30, FULL)
        self.mark(run, 1, "merged", T.format(1, 0))
        self.rl("close", "--run", run, "--at", T.format(2, 0))
        later = "2026-11-29T13:00:00Z"
        data = self.now("--at", later)
        self.assertEqual((data["ended"], data["may_have_stopped"], data["merged"], data["idle"]),
                         (True, False, 1, 10680))
        self.assertEqual((data["open"], data["steps_unread"]), ([], None))
        out = self.rl("now", "--at", later)
        self.assertIn("run ended", out.stdout.splitlines())
        self.assertIn("merged 1, stopped 0, skipped 0", out.stdout.splitlines())
        self.assertIn("last sign of life 2:58:00 ago", out.stdout.splitlines())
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
    def whole(self):
        """Two issues, overlapping steps, a silence, a step with no issue and one with no end."""
        run = self.start(T.format(0, 0), session=SESSION)
        main = self.file()
        main.bash(100, 200, f"cd /r/x-wt-1; {FULL}")
        self.file(agent="agent-r", meta={"name": "code-review", "finished": True}
                  ).say(150, "review /r/x-wt-1").say(250, "done")
        agent = self.file(agent="agent-b")
        agent.bash(160, 220, f"cd /r/x-wt-1; {FULL}")
        main.bash(400, 410, "cd /r/x-wt-1; git push")
        self.mark(run, 1, "merged", T.format(7, 0))
        main.bash(450, 460, "git push").bash(480, 500, "cd /r/x-wt-2; git push")
        main.bash(2900, 2901, f"cd /r/x-wt-2; {FULL} &").raw("{broken")
        self.mark(run, 2, "stopped", "2026-11-29T10:49:00Z")
        self.close(run, "2026-11-29T10:50:00Z")
        return run

    def test_18_the_whole_summary(self):
        run = self.whole()
        want = {"run": run, "wall": 3000, "steps_unread": None,
                "issues": {"1": {"suite_full": 120, "push": 10, "review": 100, "other": 150, "idle": 0},
                           "2": {"suite_full": None, "push": 20, "other": 1, "idle": 2400}},
                "no_issue": {"push": 10}, "full_suites": 3,
                "full_suites_timed": 2, "full_suite_median": None, "full_suites_per_merged_issue": 3.0,
                "share": {"suite_full": 4.0, "push": 1.3, "review": 3.3}, "gap_after_merge": {"1": 60},
                "transcripts": 3, "unread_lines": 1, "steps": 7, "without_end": 1}
        self.assertEqual(self.summary(), want)
        out = self.rl("summary")
        self.assertEqual((out.returncode, out.stdout.splitlines()), (0, [
            f"run {run}: 0:50:00 wall",
            "  issue 1: suite_full 120s, push 10s, review 100s, other 150s, idle 0s",
            "  issue 2: suite_full unknown, push 20s, other 1s, idle 2400s",
            "  no issue: push 10s",
            "  full suites: 3 (2 timed), median n/a, per merged issue: 3.0",
            "  share of run: suite_full 4.0%, push 1.3%, review 3.3%",
            "  gap after issue 1 merged: 60s",
            "  3 session files read, 1 lines not understood, 1 steps without an end"]))

    def test_18_with_nothing_merged_the_suites_per_issue_are_not_a_number(self):
        run = self.start(session=SESSION)
        self.file().bash(10, 20, FULL)
        self.mark(run, 1, "stopped", T.format(1, 0))
        self.assertIsNone(self.summary()["full_suites_per_merged_issue"])
        self.assertIn("  full suites: 1 (1 timed), median n/a, per merged issue: n/a", self.rl("summary").stdout.splitlines())

    def test_21_a_median_needs_three_timed_suites_and_half_of_them(self):
        for lengths, untimed, timed, median in (((10, 20), 0, 2, None), ((10, 50, 20), 1, 3, 20),
                                                ((10, 50, 20), 3, 3, 20), ((10, 50, 20), 4, 3, None),
                                                ((10, 20, 30, 40), 0, 4, 25)):
            with self.subTest(lengths=lengths, untimed=untimed):
                shutil.rmtree(self.config, ignore_errors=True)
                shutil.rmtree(self.runs, ignore_errors=True)
                self.start(session=SESSION)
                main = self.file()
                for n, length in enumerate(lengths):
                    main.bash(100 * n, 100 * n + length, FULL)
                for n in range(untimed):
                    main.bash(1000 + n, 1000 + n, f"{FULL} &")
                data = self.summary()
                self.assertEqual((data["full_suites"], data["full_suites_timed"], data["full_suite_median"]),
                                 (len(lengths) + untimed, timed, median))
                shown = "n/a" if median is None else f"{median}s"
                self.assertIn(f"  full suites: {len(lengths) + untimed} ({timed} timed), median {shown}, "
                              "per merged issue: n/a", self.rl("summary").stdout.splitlines())

    def test_18_an_issue_marked_merged_twice_is_one(self):
        run = self.start(session=SESSION)
        self.file().bash(10, 20, FULL).bash(30, 40, FULL).bash(50, 60, FULL)
        for issue in (1, 1, 2):
            self.mark(run, issue, "merged", T.format(1, 0))
        self.assertEqual(self.summary()["full_suites_per_merged_issue"], 1.5)
        for issue in (3, 4, 5, 6, 7):
            self.mark(run, issue, "merged", T.format(1, 0))
        self.assertEqual(self.summary()["full_suites_per_merged_issue"], 0.4)

    def test_an_issue_that_is_one_step_has_no_other_time(self):
        self.start(session=SESSION)
        self.file().bash(10, 20, "cd /r/x-wt-1; git push")
        self.assertEqual(self.summary()["issues"], {"1": {"push": 10, "other": 0, "idle": 0}})

    def test_a_step_that_starts_as_the_merge_is_marked_leaves_no_gap(self):
        run = self.start(session=SESSION)
        self.mark(run, 1, "merged", T.format(1, 0))
        self.file().bash(60, 70, "cd /r/x-wt-2; git push")
        self.assertEqual(self.summary()["gap_after_merge"], {"1": 0})

    def test_a_run_that_took_no_time_has_a_share_of_zero(self):
        run = self.start(T.format(0, 0), session=SESSION)
        self.file().bash(0, 0, "git push")
        self.close(run, T.format(0, 0))
        data = self.summary()
        self.assertEqual((data["wall"], data["share"]), (0, {"push": 0.0}))

    def test_the_wall_time_of_a_run_nothing_closed_ends_at_its_last_sign(self):
        run = self.start(session=SESSION)
        self.file().bash(10, 40, FULL)
        self.assertEqual(self.summary()["wall"], 40)
        self.mark(run, 1, "merged", T.format(2, 0))
        self.assertEqual(self.summary()["wall"], 120)

    def test_the_gap_runs_to_the_first_step_of_an_issue_not_yet_begun(self):
        run = self.start(session=SESSION)
        main = self.file()
        main.bash(10, 20, "cd /r/x-wt-1; git push").bash(15, 20, "cd /r/x-wt-2; git push")
        self.mark(run, 1, "merged", T.format(1, 0))
        main.bash(70, 75, "cd /r/x-wt-1; git push").bash(80, 85, "cd /r/x-wt-2; git push").bash(85, 86, "git push")
        self.assertEqual(self.summary()["gap_after_merge"], {})
        main.bash(100, 101, "cd /r/x-wt-3; git push")
        self.assertEqual(self.summary()["gap_after_merge"], {"1": 40})

    def test_19_a_run_that_cannot_be_read_says_so_and_shows_no_zeros(self):
        run = self.start(session=SESSION)
        self.mark(run, 1, "merged", T.format(1, 0))
        out = self.rl("summary")
        self.assertEqual((out.returncode, out.stdout.splitlines()), (3, [
            f"run {run}: 0:01:00 wall", "  steps not read: session files not found", "no timed steps"]))
        out = self.rl("summary", "--json")
        self.assertEqual((out.returncode, out.stderr.strip()), (3, "no timed steps"))
        self.assertEqual(json.loads(out.stdout), [{"run": run, "wall": 60, "steps_unread": "session files not found"}])

    def test_19_one_readable_run_is_enough(self):
        self.start()
        self.start(T.format(5, 0), session=SESSION)
        self.file().bash(310, 320, FULL)
        out = self.rl("summary", "--last", "2")
        self.assertEqual(out.returncode, 0)
        self.assertIn("  steps not read: no session recorded", out.stdout.splitlines())
        self.assertNotIn("no timed steps", out.stdout)

    def test_last_and_run_choose_which_runs(self):
        older = self.start(T.format(0, 0), session=SESSION)
        newer = self.start(T.format(5, 0), session=SESSION)
        self.file().bash(10, 20, FULL).bash(310, 330, FULL)
        for args, want in (((), [newer]), (("--last", "2"), [older, newer]), (("--run", older), [older])):
            out = json.loads(self.rl("summary", "--json", *args).stdout)
            self.assertEqual([r["run"] for r in out], want)
        text = self.rl("summary", "--last", "2").stdout
        self.assertLess(text.index(older), text.index(newer))


if __name__ == "__main__":
    unittest.main()
