#!/usr/bin/env python3
"""Tests for run_steps.py, which reads a run's steps from Claude Code's session files (gogogo#390).

Each test writes session files into a temporary config folder.

    python3 -m unittest tests.test_run_steps
"""

import datetime
import json
import shutil
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins" / "gogogo" / "scripts"))
import run_steps  # noqa: E402

T0 = datetime.datetime(2026, 11, 29, 10, 0, 0, tzinfo=datetime.timezone.utc)
SESSION = "11111111-aaaa-4bbb-8ccc-222222222222"
FULL = "python3 manage.py test --noinput --parallel 3"
DJANGO = {"name": "automated", "run": "python3 manage.py test --keepdb --parallel auto",
          "focused": "python3 manage.py test <module> --keepdb"}
PYTHON = {"name": "unit", "run": "python3 -m unittest discover -s tests", "focused": "python3 -m unittest tests.<module>"}
SETTINGS = {"lanes": [DJANGO], "tracker": {"tool": "shared"}}


def at(seconds):
    return T0 + datetime.timedelta(seconds=seconds)


def stamp(seconds):
    return at(seconds).strftime("%Y-%m-%dT%H:%M:%S.000Z")


class SessionFile:
    """Writes a session's lines the way Claude Code does; `agent` names a subagent's file."""

    def __init__(self, config, session=SESSION, agent=None, meta=None, branch="main", project="-some-repo"):
        folder = Path(config) / "projects" / project
        self.path = folder / session / "subagents" / f"{agent}.jsonl" if agent else folder / f"{session}.jsonl"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.branch = branch
        self.count = len(self.path.read_text().splitlines()) if self.path.exists() else 0  # ids stay unique
        self.prefix = f"toolu_{session[:4]}_{agent or 'main'}_"
        if meta is not None:
            self.path.with_suffix(".meta.json").write_text(json.dumps(meta))

    def raw(self, text):
        with open(self.path, "a") as handle:
            handle.write(text + "\n")
        return self

    def line(self, seconds, **fields):
        return self.raw(json.dumps({"type": "user", "timestamp": stamp(seconds), "gitBranch": self.branch,
                                    "version": "9.9.9", **fields}))

    def say(self, seconds, text, **fields):
        return self.line(seconds, message={"role": "user", "content": text}, **fields)

    def use(self, seconds, command, name="Bash", key="command", **fields):
        self.count += 1
        call = f"{self.prefix}{self.count}"
        self.line(seconds, type="assistant", message={"role": "assistant", "content": [
            {"type": "tool_use", "id": call, "name": name, "input": {key: command}}]}, **fields)
        return call

    def result(self, seconds, call, background=False):
        return self.line(seconds, toolUseResult={"backgroundTaskId": "b1"} if background else {"stdout": ""},
                         message={"role": "user", "content": [{"type": "tool_result", "tool_use_id": call,
                                                               "content": "done"}]})

    def notify(self, seconds, call):
        text = f"<task-notification>\n<tool-use-id>{call}</tool-use-id>\n<status>completed</status>\n</task-notification>"
        return self.line(seconds, type="queue-operation", content=text)

    def bash(self, start, end, command, **fields):
        self.result(end, self.use(start, command, **fields))
        return self

    def background(self, start, end, command):
        call = self.use(start, command)
        self.result(start + 1, call, background=True)
        return self.notify(end, call) if end is not None else self


class StepsCase(unittest.TestCase):
    def setUp(self):
        self.config = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.config, ignore_errors=True)

    def file(self, **kwargs):
        return SessionFile(self.config, **kwargs)

    def read(self, sessions=(SESSION,), since=0, until=100000, settings=SETTINGS, now=100000):
        return run_steps.read_steps(list(sessions), at(since), None if until is None else at(until), settings,
                                    self.config, at(now))

    def steps(self, **kwargs):
        """(phase, issue, start, seconds or None) of each step read."""
        found = self.read(**kwargs)
        self.assertIsNone(found["reason"])
        return [(s["phase"], s["issue"], (run_steps.parse_time(s["start"]) - T0).total_seconds(),
                 s["end"] and (run_steps.parse_time(s["end"]) - run_steps.parse_time(s["start"])).total_seconds())
                for s in found["steps"]]

    def phase(self, command, settings=SETTINGS):
        return run_steps.Rules(settings).phase(run_steps.plain(command))


class TestTimes(StepsCase):
    def test_1_foreground_background_and_a_background_never_told(self):
        main = self.file()
        main.bash(10, 70, FULL).background(100, 700, FULL).background(800, None, FULL)
        self.assertEqual(self.steps(), [("suite_full", None, 10, 60), ("suite_full", None, 100, 600),
                                        ("suite_full", None, 800, None)])
        self.assertEqual([s["background"] for s in self.read()["steps"]], [False, True, True])

    def test_1_a_background_end_told_in_another_file_and_twice_is_the_first_one(self):
        agent = self.file(agent="agent-a")
        call = agent.use(100, FULL)
        agent.result(101, call, background=True)
        self.file().notify(500, call).notify(400, call).notify(900, call)
        self.assertEqual(self.steps(), [("suite_full", None, 100, 300)])

    def test_1_a_notification_for_another_call_ends_nothing(self):
        main = self.file()
        main.background(100, None, FULL)
        main.notify(200, "toolu_other")
        main.say(210, "<tool-use-id>" + f"{main.prefix}1" + "</tool-use-id>")
        self.assertEqual(self.steps(), [("suite_full", None, 100, None)])

    def test_1_a_call_with_no_result_yet_has_no_end(self):
        self.file().use(5, FULL)
        self.assertEqual(self.steps(), [("suite_full", None, 5, None)])

    def test_2_detached_suites_have_no_end(self):
        main = self.file()
        commands = [f"nohup {FULL} > log 2>&1 &", f"{FULL} &", f"setsid sh -c 'echo $$ > pid; {FULL}' &",
                    f"nohup {FULL} > log", f"setsid -f {FULL}"]
        for n, command in enumerate(commands):
            main.bash(n * 10, n * 10 + 1, command)
        found = self.read()["steps"]
        self.assertEqual([(s["phase"], s["end"], s.get("detached")) for s in found],
                         [("suite_full", None, True)] * len(commands))

    def test_2_a_redirection_a_pipe_or_an_and_does_not_detach(self):
        main = self.file()
        commands = [f"{FULL} 2>&1", f"cd x && {FULL}", f"{FULL} &> log", f"{FULL} |& tee log", f"{FULL} >& log",
                    f"tail nohup.out; {FULL} > nohup.log"]
        for n, command in enumerate(commands):
            main.bash(n * 10, n * 10 + 5, command)
        self.assertEqual(self.steps(), [("suite_full", None, n * 10, 5) for n in range(len(commands))])
        self.assertFalse(any("detached" in s for s in self.read()["steps"]))

    def test_2_a_detached_command_the_tool_also_put_in_the_background_ends_with_its_task(self):
        self.file().background(10, 90, f"nohup {FULL} & wait")
        self.assertEqual(self.steps(), [("suite_full", None, 10, 80)])
        self.assertNotIn("detached", self.read()["steps"][0])

    def test_13_an_ampersand_in_a_quoted_message_detaches_nothing(self):
        main = self.file()
        commands = ['git commit -m "a & b" && git push', "git commit -am 'a & b' && git push",
                    'git commit --message="say \\"a & b\\"\nc & d" && git push', "git commit -m'a & b'; git push",
                    'git push; gh pr create --title "a & b" --body \'c & "d" & e\'',
                    'git commit -m "$(cat <<\'EOF\'\nit\'s "a" & b\nEOF\n)" && git push']
        for n, command in enumerate(commands):
            main.bash(n * 10, n * 10 + 5, command)
        self.assertEqual(self.steps(), [("push", None, n * 10, 5) for n in range(len(commands))])

    def test_13_an_ampersand_in_a_quoted_command_still_detaches(self):
        commands = [f"sh -c '{FULL} & y'", f"git commit -m 'a' && {FULL} &", 'x-m "a & b"; git push',
                    f'gh pr edit --body-file "a" && {FULL} & echo "b"']
        main = self.file()
        for n, command in enumerate(commands):
            main.bash(n * 10, n * 10 + 5, command)
        self.assertEqual([s.get("detached") for s in self.read()["steps"]], [True] * 4)

    def test_8_only_steps_that_start_inside_the_window(self):
        main = self.file()
        for start in (0, 99, 100, 200, 201):
            main.bash(start, start + 5, FULL)
        self.assertEqual([s[2] for s in self.steps(since=100, until=200)], [100, 200])
        self.assertEqual([s[2] for s in self.steps(since=100, until=None)], [100, 200, 201])


class TestCommands(StepsCase):
    def test_3_full_and_focused(self):
        both = {"lanes": [DJANGO, PYTHON]}
        for command, want in ((FULL, "suite_full"),
                              ("python3 manage.py test", "suite_full"),
                              ("python3 manage.py test --keepdb --parallel auto > log 2>&1", "suite_full"),
                              ("python3 manage.py test \\\n  --noinput", "suite_full"),
                              ("python3 -m unittest discover -s tests", "suite_full"),
                              ("python3 manage.py test core.tests", "suite_focused"),
                              ("python3 -m unittest tests.test_x", "suite_focused"),
                              ("python3 manage.py migrate", None),
                              ("python3 manage.py", None),
                              ("python3 -m json.tool", None)):
            for form in ("{}", "timeout 600 {}", "timeout -k 5 -s KILL 10m {}", "cd x && {}", "sh -c '{}'",
                         "bash -lc \"{}\"", "A=1 B= env C=2 time {}", "nice -n 10 {}", "nice {}", "nice -5 {}",
                         "exec {}", "(cd x; {})", "git fetch; {}", "true || {}", "echo y | {}"):
                self.assertEqual(self.phase(form.format(command), both), want, form.format(command))

    def test_3_a_full_run_anywhere_in_the_call_makes_it_full(self):
        self.assertEqual(self.phase(f"python3 manage.py test core.tests && {FULL}"), "suite_full")

    def test_3_a_lane_without_focused_is_its_whole_run(self):
        lanes = {"lanes": [{"name": "e", "run": "CI=1 python3 tools/evals.py --all"}, {"name": "live", "env": "local"}]}
        self.assertEqual(self.phase("python3 tools/evals.py --all", lanes), "suite_full")
        self.assertEqual(self.phase("python3 tools/evals.py --all one", lanes), "suite_focused")
        self.assertEqual(self.phase("python3 tools/evals.py", lanes), "suite_full")  # options do not count
        self.assertIsNone(self.phase("python3 tools/other.py --all", lanes))

    def test_3_a_lane_whose_commands_share_nothing_is_its_whole_run(self):
        lanes = {"lanes": [{"run": "make check", "focused": "pytest <module>"}]}
        self.assertEqual(self.phase("make check", lanes), "suite_full")
        self.assertIsNone(self.phase("ls", lanes))

    def forms(self, lanes, wanted):
        for command, want in wanted.items():
            self.assertEqual(self.phase(command, {"lanes": lanes}), want, command)

    def test_12_a_lane_of_joined_commands_is_full_when_every_one_ran(self):
        self.forms([{"run": "npm run typecheck && npm test", "focused": "node --test <file>"}], {
            "npm run typecheck && npm test": "suite_full",
            "npm test > log 2>&1; npm run typecheck": "suite_full",
            "npm test": "suite_focused",
            "npm run typecheck": "suite_focused",
            "npm run typecheck && npm test one": "suite_focused",
            "node --test src/a.test.ts": "suite_focused",
            "node scripts/seed.js": None,
            "node scripts/bump.js && git push": "push",
            "npm install": None,
            "npm run build": None,
            "npm typecheck run": None})

    def test_12_a_lane_that_shares_only_its_launcher_with_focused(self):
        self.forms([{"run": "pnpm test", "focused": "pnpm vitest run <file>"}], {
            "pnpm test": "suite_full",
            "pnpm vitest run src/a.test.ts": "suite_focused",
            "pnpm test src/a.test.ts": "suite_focused",
            "pnpm install": None,
            "npm test": None})

    def test_12_a_quoted_marker_after_m_still_makes_a_run_focused(self):
        self.forms([{"run": "pytest", "focused": "pytest <module>"}], {
            "pytest": "suite_full",
            "pytest a.py": "suite_focused",
            "pytest -m 'not slow'": "suite_focused"})
        self.forms([{"run": "pytest -m 'not slow'"}], {
            'pytest -m "not slow"': "suite_full",
            "pytest -m 'not slow' a.py": "suite_focused",
            "pytest -m smoke": None,
            "pytest -m 'smoke'": None})

    def test_12_a_lane_of_one_word_needs_its_test_option_and_no_other(self):
        self.forms([{"run": "node --test", "focused": "node --test <file>"}], {
            "node --test": "suite_full",
            "node --test a.test.js": "suite_focused",
            "node --version": None,
            "node scripts/bump.js && git push": "push"})
        self.forms([{"run": "make test", "focused": "pytest -q -n auto <file>"}], {
            "pytest -x -n 4 a.py": "suite_focused",
            "pytest a.py": "suite_focused"})
        self.forms([{"run": "make test", "focused": 'pytest -m "<marker>"'}], {"pytest -m 'not slow'": "suite_focused"})

    def test_12_a_change_of_folder_in_a_lane_is_no_part_of_it(self):
        self.forms([{"run": "cd functions && npm test"}], {
            "cd functions && npm test": "suite_full",
            "npm test": "suite_full",
            "cd functions": None})

    def test_12_a_whole_word_with_a_placeholder_is_left_out_and_a_redirection_is_not_one(self):
        self.forms([{"run": "make check < in > out", "focused": "make one-<test name>.log quick"}], {
            "make check": "suite_full",
            "make quick": "suite_focused",
            "make in": None})

    def test_12_parts_of_two_lanes_are_not_one_suite_and_any_lane_can_be_full(self):
        lanes = [{"run": "make a && make b"}, {"run": "make c && make d"}, {"name": "live"}, {"run": 5}]
        self.forms(lanes, {"make a; make c": "suite_focused", "make d; make c": "suite_full", "ls": None})

    def test_4_a_comment_line_is_no_command_and_detaches_nothing(self):
        for command in (f"# earlier ({FULL}) passed\nls", "sleep 5\n  # wait (gh pr checks 12)"):
            self.assertIsNone(self.phase(command), command)
        for command in (f"{FULL}  # everything", f"bash -c '{FULL}  # everything'", f"# it's\n{FULL}",
                        f"echo a#b; {FULL}", f'git commit -m "x\n\n#390"; {FULL}',
                        f'echo "$(grep -c "^ # " notes)"; {FULL}'):
            self.assertEqual(self.phase(command), "suite_full", command)
        self.file().bash(10, 20, f"# build & test\n{FULL}")
        self.assertEqual(self.steps(), [("suite_full", None, 10, 10)])

    def test_4_naming_a_command_is_not_running_it(self):
        for command in ('grep "manage.py test" log', "grep 'python3 manage.py test' log",
                        f"cat > run.sh <<'EOF'\n{FULL}\nEOF", f"cat <<EOF > run.sh\n{FULL}\nEOF\nls",
                        f"cat <<-EOF\n\t{FULL}\n\tEOF", f"cat <<EOF\n{FULL}", "ls", ""):
            self.assertIsNone(self.phase(command), command)

    def test_4_what_follows_a_heredoc_still_counts(self):
        self.assertEqual(self.phase(f"cat > f <<'EOF'\nx\nEOF\n{FULL}"), "suite_full")
        self.assertEqual(self.phase(f"cat > f <<EOF && {FULL}\nx\nEOF"), "suite_full")
        self.assertEqual(self.phase(f"cat <<EOF\nEOF\n{FULL}"), "suite_full")
        self.assertEqual(self.phase(f"cat <<< word\n{FULL}"), "suite_full")

    def test_5_each_other_phase(self):
        settings = {"lanes": [DJANGO], "tracker": {"tool": "python3 tools/board.py"},
                    "integration": {"command": "./deploy/merge-to-main.sh --yes --issue <n>"},
                    "gates": {"always": ["python3 deploy/check_duplication.py", "the project-name grep in CLAUDE.md"]}}
        for command, want in (
                ("gh pr merge 5 --squash", "merge"),
                ("./deploy/merge-to-main.sh --yes --issue 5", "merge"),
                ("bash /r/deploy/merge-to-main.sh --yes", "merge"),
                ('python3 "/p/scripts/merge_ready.py" 5', "gates"),
                ("cd x; python3 deploy/check_duplication.py --all", "gates"),
                ("grep the project-name", None),
                ("gh pr checks 5 --watch --fail-fast", "ci"),
                ("sleep 30; gh run watch 7", "ci"),
                ("git push -u origin HEAD", "push"),
                ('git -C "/r/x-wt-5" push', "push"),
                ("git -C push status", None),
                ("git status", None),
                ('python3 "/p/scripts/spec_check.py" verify a b', "spec_check"),
                ("/p/scripts/test_guard.py list", "verify"),
                ('python3 "/p/gogogo/1f2e/scripts/tracker.py" move 5 --to in_progress', "card_move"),
                ("python3 tools/board.py move 5", "card_move"),
                ("python3 tools/board.py show 5", None),
                ("python3 /p/scripts/tracker.py show 5", None),
                ("gh pr view 5", None)):
            self.assertEqual(self.phase(command, settings), want, command)

    def test_5_the_first_rule_that_matches_any_segment_wins(self):
        order = [FULL, "gh pr merge 5", "python3 merge_ready.py 5", "gh pr checks 5", "git push",
                 "python3 spec_check.py items", "python3 test_guard.py list", "python3 tracker.py move 5"]
        want = ["suite_full", "merge", "gates", "ci", "push", "spec_check", "verify", "card_move"]
        for n, phase in enumerate(want):
            self.assertEqual(self.phase("; ".join(reversed(order[n:]))), phase)

    def test_5_a_merge_command_run_by_an_interpreter_is_its_script(self):
        for command in ("python3 tools/land.py --yes", "sh tools/land.py", "bash tools/land.py"):
            settings = {"integration": {"command": command}}
            self.assertEqual(self.phase("python3 /r/tools/land.py 5", settings), "merge")
            self.assertIsNone(self.phase("python3 other.py", settings))

    def test_5_a_profile_with_none_of_the_settings_still_finds_the_common_steps(self):
        self.assertEqual(self.phase("git push", {}), "push")
        self.assertIsNone(self.phase(FULL, {}))
        self.assertEqual(self.phase("python3 x/tracker.py move 1", {}), "card_move")


class TestSubagents(StepsCase):
    REVIEW = {"name": "code-review", "finished": True}

    def test_6_a_review_by_its_sidecar_runs_from_its_first_line_to_its_last(self):
        self.file().use(1, "ls")
        self.file(agent="agent-r", meta=self.REVIEW).say(20, "go").say(90, "x").say(320, "done")
        self.assertEqual(self.steps(), [("review", None, 20, 300)])

    def test_6_a_review_by_its_attribution_without_a_sidecar(self):
        self.file().use(1, "ls")
        self.file(agent="deep/agent-r").say(20, "go").say(50, "x", attributionSkill="tools:code-review").say(80, "y")
        self.assertEqual(self.steps(), [("review", None, 20, 60)])

    def test_6_a_spec_check_reader_by_its_description(self):
        self.file().use(1, "ls")
        self.file(agent="agent-s", meta={"description": "Spec Check for #7", "finished": True}).say(5, "a").say(65, "b")
        self.assertEqual(self.steps(), [("spec_check", 7, 5, 60)])

    def test_6_a_builder_is_no_step_and_its_suite_counts_once(self):
        self.file().use(1, "ls")
        builder = self.file(agent="agent-b", meta={"description": "Build issue 7", "finished": True})
        builder.say(5, "Build #7. Run the spec check with a reader.").bash(10, 70, FULL)
        self.assertEqual(self.steps(), [("suite_full", 7, 10, 60)])

    def test_6_a_review_still_going_has_no_end_until_ten_quiet_minutes(self):
        self.file().use(1, "ls")
        self.file(agent="agent-r", meta={"name": "code-review"}).say(20, "go").say(100, "x")
        self.assertEqual(self.steps(now=699), [("review", None, 20, None)])
        self.assertEqual(self.steps(now=700), [("review", None, 20, 80)])

    def test_6_a_finished_review_has_its_end_at_once(self):
        self.file().use(1, "ls")
        self.file(agent="agent-r", meta=self.REVIEW).say(20, "go").say(100, "x")
        self.assertEqual(self.steps(now=101), [("review", None, 20, 80)])

    def test_6_a_forked_subagents_copy_of_its_parents_call_is_not_a_second_step(self):
        main = self.file()
        main.bash(10, 70, FULL)
        fork = self.file(agent="agent-f")
        fork.path.write_text(main.path.read_text())
        self.assertEqual(self.steps(), [("suite_full", None, 10, 60)])


class TestIssues(StepsCase):
    def issues(self):
        return [s[1] for s in self.steps()]

    def test_7_the_worktree_folder_comes_before_the_branch(self):
        main = self.file(branch="fix/8-slug")
        main.bash(1, 2, f"cd /r/x-wt-7 && {FULL}").bash(3, 4, FULL)
        main.bash(5, 6, f"cd /r/x-wt-5; cp /r/x-wt-6/a /r/x-wt-6/b; {FULL}")
        main.bash(7, 8, "git push origin\nfix/9-other")
        self.assertEqual(self.issues(), [7, 8, 6, 9])

    def test_7_the_main_transcript_never_carries_an_issue_forward(self):
        self.file().bash(1, 2, f"cd /r/x-wt-7 && {FULL}").bash(3, 4, FULL)
        self.assertEqual(self.issues(), [7, None])

    def test_7_a_branch_that_only_contains_the_form_is_not_one(self):
        self.file(branch="old/fix/8-slug").bash(1, 2, FULL)
        self.assertEqual(self.issues(), [None])

    def test_7_a_subagent_carries_the_last_issue_found_then_the_one_it_was_given(self):
        self.file().use(0, "ls")
        agent = self.file(agent="agent-b", meta={"description": "Build #4"})
        agent.say(1, "Work on #4 only").bash(2, 3, FULL)
        agent.use(4, "/r/x-wt-7/file", name="Read", key="file_path")
        agent.bash(5, 6, FULL)
        agent.branch = "fix/9-x"
        agent.bash(7, 8, FULL)
        agent.branch = "main"
        agent.bash(9, 10, FULL)
        self.assertEqual(self.issues(), [4, 7, 9, 9])

    def test_7_a_subagent_given_two_numbers_has_no_issue(self):
        self.file().use(0, "ls")
        self.file(agent="agent-b", meta={"description": "Build #4"}).say(1, "after #5").say(2, "#4").bash(3, 4, FULL)
        self.assertEqual(self.issues(), [None])

    def test_7_a_reviews_issue_is_the_one_its_prompt_its_branch_or_its_own_commands_name(self):
        self.file().use(0, "ls")
        for n, (prompt, branch, command) in enumerate((("review /r/x-wt-7", "fix/8-a", "ls /r/x-wt-9"),
                                                       ("review", "fix/8-a", "ls /r/x-wt-9"),
                                                       ("review #5", "main", "ls /r/x-wt-9"),
                                                       ("review #5", "main", "ls"))):
            agent = self.file(agent=f"agent-{n}", meta={"name": "code-review", "finished": True}, branch=branch)
            agent.say(n + 1, prompt).use(n + 50, command)
        self.assertEqual(self.issues(), [7, 8, 9, 5])

    def test_11_idle_is_a_long_silence_with_no_step_open(self):
        main = self.file(branch="fix/7-x")
        main.say(0, "a").say(1200, "b").say(3600, "c")      # 20 quiet minutes, then 40
        main.bash(3600, 6000, FULL)                          # a suite of 40 minutes
        self.assertEqual(self.read()["issues"], {"7": {"first": stamp(0), "last": stamp(6000), "idle": 2400}})

    def test_11_exactly_thirty_minutes_is_not_idle(self):
        self.file(branch="fix/7-x").say(0, "a").use(1800, "ls")
        self.assertEqual(self.read()["issues"]["7"]["idle"], 0)

    def test_11_another_issues_step_does_not_hide_the_silence(self):
        self.file(branch="fix/7-x").say(0, "a").say(2400, "b")
        self.file(agent="agent-b", branch="fix/8-x").bash(0, 2400, FULL)
        found = self.read()["issues"]
        self.assertEqual((found["7"]["idle"], found["8"]["idle"]), (2400, 0))

    def test_11_the_result_of_a_call_is_a_sign_of_its_issue(self):
        main = self.file()
        main.bash(0, 1500, "sleep 1500; ls /r/x-wt-7").bash(3000, 3001, "ls /r/x-wt-7")
        self.assertEqual(self.read()["issues"], {"7": {"first": stamp(0), "last": stamp(3001), "idle": 0}})

    def test_11_lines_outside_the_window_are_not_the_issues(self):
        self.file(branch="fix/7-x").say(0, "a").bash(100, 101, "ls").say(200, "b").say(900, "c")
        self.assertEqual(self.read(since=50, until=300)["issues"],
                         {"7": {"first": stamp(100), "last": stamp(200), "idle": 0}})


class TestReasons(StepsCase):
    def test_9_no_session(self):
        found = self.read(sessions=())
        self.assertEqual(found, {"transcripts": 0, "unread_lines": 0, "versions": [], "reason": "no session recorded",
                                 "last_seen": None, "steps": [], "issues": {}})

    def test_9_no_files(self):
        self.assertEqual(self.read()["reason"], "session files not found")

    def test_9_an_empty_file_is_not_found_either(self):
        self.file().path.write_text("\n")
        self.assertEqual(self.read()["reason"], "session files not found")

    def test_9_lines_that_hold_no_tool_call_are_not_understood(self):
        self.file().say(5, "hello").line(6, version="9.10.0", action={"tool": "Bash", "command": FULL})
        found = self.read()
        self.assertEqual(found["reason"], "session files not understood (Claude Code 9.10.0, 9.9.9)")
        self.assertEqual((found["steps"], found["transcripts"]), ([], 1))

    def test_9_a_tool_call_whose_time_cannot_be_read_is_not_understood(self):
        for time in ("later", 5, None):
            file = self.file()
            file.path.write_text("")
            file.use(5, FULL, timestamp=time, version=None)
            self.assertEqual(self.read()["reason"], "session files not understood (Claude Code version unknown)")

    def test_9_a_tool_call_outside_the_window_does_not_count(self):
        self.file().use(5, "ls")
        self.assertIsNone(self.read()["reason"])
        self.assertEqual(self.read(since=6)["reason"], "no steps yet")
        self.assertEqual(self.read(until=4)["reason"], "no steps yet")

    def test_9_a_broken_line_is_counted_and_skipped(self):
        self.file().bash(1, 2, FULL).raw("{broken").raw("").bash(3, 4, FULL)
        found = self.read()
        self.assertEqual((found["reason"], found["unread_lines"], len(found["steps"])), (None, 1, 2))

    def test_9_odd_shapes_do_not_stop_the_read(self):
        main = self.file()
        main.raw("[]").line(1, message="text").line(1, message={"content": ["x", {"type": "tool_use"}, 5]})
        main.line(1, message={"content": [{"type": "tool_use", "id": "a", "name": "Bash", "input": "x"},
                                          {"type": "tool_use", "id": "b", "name": "Bash", "input": {"command": 5}},
                                          {"type": "tool_result", "tool_use_id": "zz"}]})
        self.file(agent="agent-x", meta=["not", "a", "dict"]).say(1, "x")
        self.file(agent="agent-y", meta={"description": 5}).say(1, "x")
        self.file(agent="agent-z").path.with_suffix(".meta.json").write_text("{")
        SessionFile(self.config, agent="agent-z").say(1, "x")
        main.bash(3, 4, FULL)
        found = self.read()
        self.assertEqual((found["reason"], found["unread_lines"], len(found["steps"])), (None, 1, 1))

    def test_9_an_unexpected_error_is_a_reason(self):
        self.file().bash(1, 2, FULL)
        self.assertEqual(self.read(settings={"lanes": 5})["reason"], "could not read: TypeError")

    def test_9_the_counts_the_versions_and_the_last_line_in_the_window(self):
        self.file().bash(1, 2, FULL).say(50, "x").say(200, "y")
        self.file(agent="agent-a").say(30, "x", version="9.8.0")
        found = self.read(until=100)
        self.assertEqual((found["transcripts"], found["versions"], found["last_seen"]),
                         (2, ["9.8.0", "9.9.9"], stamp(50)))

    def test_9_only_the_named_sessions_are_read(self):
        self.file().bash(1, 2, FULL)
        self.file(session="other").bash(3, 4, FULL)
        self.assertEqual([s[2] for s in self.steps()], [1])
        self.assertEqual([s[2] for s in self.steps(sessions=(SESSION, "other"))], [1, 3])
        self.assertEqual(self.read(sessions=("*",))["reason"], "session files not found")

    def test_10_nothing_a_person_wrote_is_returned(self):
        marker = "SECRETMARK"
        main = self.file(branch=f"fix/7-{marker}")
        main.bash(1, 2, f"cd /{marker}/x-wt-7 && {FULL} --tag={marker}").say(3, marker)
        main.background(4, 9, f"{FULL} --tag={marker}")
        main.bash(10, 11, f"nohup {FULL} --tag={marker} &")
        self.file(agent=f"agent-{marker}", meta={"name": "code-review", "description": marker, "finished": True}
                  ).say(5, marker).say(6, marker)
        found = self.read()
        self.assertEqual(len(found["steps"]), 4)
        self.assertNotIn(marker, json.dumps(found))
        self.assertEqual({k for s in found["steps"] for k in s},
                         {"phase", "issue", "start", "end", "background", "detached"})


class TestParts(StepsCase):
    def test_the_phases_and_what_a_session_id_is(self):
        self.assertEqual(run_steps.PHASES, ["suite_full", "suite_focused", "merge", "gates", "ci", "push",
                                            "spec_check", "verify", "card_move", "review"])
        self.assertTrue(run_steps.SESSION_ID.match(SESSION))
        self.assertFalse(run_steps.SESSION_ID.match("a/b"))

    def test_times(self):
        with unittest.mock.patch.dict("os.environ", {"TZ": "Asia/Tokyo"}):
            time.tzset()
            self.addCleanup(time.tzset)
            self.assertEqual(run_steps.parse_time("2026-11-29T10:00:00"), T0)
        self.assertEqual(run_steps.iso(T0.replace(microsecond=999000)), "2026-11-29T10:00:00.999Z")

    def test_commands(self):
        self.assertEqual(run_steps.plain("# x\nls"), "\nls")
        self.assertEqual(run_steps.plain("x -m 'a & b' y"), "x -m a_b y")
        self.assertEqual(run_steps.lane_parts(None), [])
        self.assertEqual(run_steps.script(["sh"]), ["sh"])
        self.assertIsNone(self.phase("shared move 5"))
        self.assertEqual(self.phase("git -C /r push origin HEAD"), "push")
        lanes = {"lanes": [{"run": "python3 'manage.py' test", "focused": 'python3 "manage.py" test <module>'}]}
        self.assertEqual(self.phase("python3 manage.py test --parallel auto", lanes), "suite_full")

    def test_a_plain_text_message_is_one_text_block(self):
        self.assertEqual(run_steps.blocks({"message": {"content": "hi"}}), [{"type": "text", "text": "hi"}])

    def test_bytes_that_are_no_text_broken_lines_and_lines_without_a_time_are_passed_over(self):
        main = self.file()
        with open(main.path, "wb") as handle:
            handle.write(b'\xff\n{"type":"mode"}\n{broken\n')
        main.bash(1, 2, FULL)
        found = self.read()
        self.assertEqual((len(found["steps"]), found["unread_lines"]), (1, 2))

    def test_nothing_in_the_window_was_seen(self):
        self.file().use(5, "ls")
        self.assertIsNone(self.read(since=6)["last_seen"])

    def test_a_subagents_lines_are_its_issues_before_it_names_a_folder(self):
        self.file().use(0, "ls")
        self.file(agent="agent-b").say(10, "Build #4").say(200, "reading")
        self.assertEqual(self.read()["issues"], {"4": {"first": stamp(10), "last": stamp(200), "idle": 0}})

    def test_the_folder_is_found_in_any_text_of_the_call(self):
        self.file().line(1, message={"content": [{"type": "tool_use", "id": "a", "name": "Bash", "input": {
            "command": "git push /r/x-wt-7", "description": "Run"}}]})
        self.assertEqual(self.steps(), [("push", 7, 1, None)])

    def test_a_reviews_step_is_not_in_the_background(self):
        self.file().use(0, "ls")
        self.file(agent="agent-r", meta={"name": "code-review", "finished": True}).say(1, "x").say(2, "y")
        self.assertIs(self.read()["steps"][0]["background"], False)

    def test_a_second_result_does_not_move_the_end(self):
        main = self.file()
        call = main.use(1, FULL)
        main.result(5, call).result(9, call)
        self.assertEqual(self.steps(), [("suite_full", None, 1, 4)])

    def test_a_silence_after_a_step_is_idle_from_one_second_over_thirty_minutes(self):
        self.file(branch="fix/7-x").bash(0, 100, FULL).say(1901, "x")
        self.assertEqual(self.read()["issues"]["7"]["idle"], 1801)

    def test_a_session_in_two_project_folders_is_read_once_and_every_sessions_subagents_are(self):
        self.file().bash(1, 2, FULL)
        self.file(agent="agent-a").bash(3, 4, FULL)
        self.file(session="other").bash(5, 6, FULL)
        self.file(session="other", agent="agent-a").bash(7, 8, FULL)
        copy = self.config / "projects" / "-another"
        copy.mkdir()
        (copy / f"{SESSION}.jsonl").write_text("{broken\n")
        found = self.read(sessions=(SESSION, "other"))
        self.assertEqual((len(found["steps"]), found["transcripts"]), (4, 4))


class TestTwoCopies(StepsCase):
    """A session with a file in two project folders; each test sets the order glob names them in."""

    def in_both_orders(self, read, want):
        real = run_steps.glob.glob
        for backwards in (False, True):
            def ordered(*args, **kwargs):
                return sorted(real(*args, **kwargs), reverse=backwards)
            with self.subTest(backwards=backwards), unittest.mock.patch.object(run_steps.glob, "glob", ordered):
                self.assertEqual(read(), want)

    def counts(self, *sessions):
        found = self.read(sessions=sessions)
        return len(found["steps"]), found["transcripts"]

    def test_the_copy_with_the_newest_entry_is_read_wherever_it_is(self):
        for session, newer, older in (("s1", "-a", "-b"), ("s2", "-b", "-a")):
            # The newest entry is not the last line, and lines with no time come before and after it.
            self.file(session=session, project=newer).raw("{broken").raw("[1]").bash(1, 2, FULL).bash(
                50, 60, FULL).say(3, "x").raw('{"type":"mode"}')
            with open(self.file(session=session, project=older).bash(1, 40, FULL).path, "ab") as handle:
                handle.write(b"\xff\n" * 50)
            self.in_both_orders(lambda: self.counts(session), (2, 1))

    def test_copies_that_end_together_or_hold_no_time_give_the_first_by_path(self):
        for session, line in (("s1", {"timestamp": stamp(9)}), ("s2", {})):
            first, _ = [self.file(session=session, project=project).raw(json.dumps(line)).path
                        for project in ("-a", "-b")]
            self.in_both_orders(lambda: run_steps.session_files([session], self.config), [(str(first), True)])

    def test_only_the_read_copys_subagents_are_read(self):
        for session, newer, older in (("s1", "-a", "-b"), ("s2", "-b", "-a")):
            paths = [self.file(session=session, project=newer).say(9, "x").path,
                     self.file(session=session, project=newer, agent="agent-a").say(2, "x").path]
            self.file(session=session, project=older).say(5, "x")
            self.file(session=session, project=older, agent="agent-b").say(20, "x")
            self.in_both_orders(lambda: run_steps.session_files([session], self.config),
                                [(str(paths[0]), True), (str(paths[1]), False)])

    def test_a_broken_copy_is_passed_over_in_both_orders(self):
        self.file().bash(1, 2, FULL)
        self.file(agent="agent-a").bash(3, 4, FULL)
        self.file(session="other").bash(5, 6, FULL)
        self.file(session="other", agent="agent-a").bash(7, 8, FULL)
        self.file(project="-another").raw("{broken")
        self.in_both_orders(lambda: self.counts(SESSION, "other"), (4, 4))

    def test_a_copy_that_cannot_be_opened_is_passed_over(self):
        path = self.file(project="-b").bash(1, 2, FULL).path
        gone = self.config / "projects" / "-a" / path.name
        gone.parent.mkdir()
        gone.symlink_to("nowhere")
        self.in_both_orders(lambda: self.counts(SESSION), (1, 1))

    def test_a_session_with_one_file_is_not_read_for_its_times(self):
        path = self.file().say(1, "x").path
        with unittest.mock.patch.object(run_steps, "newest_time", side_effect=AssertionError):
            self.assertEqual(run_steps.session_files([SESSION], self.config), [(str(path), True)])


class TestUnion(unittest.TestCase):
    def test_overlaps_count_once(self):
        for spans, want in (([], 0), ([(0, 10)], 10), ([(0, 10), (5, 15)], 15), ([(0, 20), (5, 10)], 20),
                            ([(30, 40), (0, 10)], 20), ([(0, 10), (10, 12)], 12)):
            self.assertEqual(run_steps.union([(at(a), at(b)) for a, b in spans]), want, spans)


if __name__ == "__main__":
    unittest.main()
