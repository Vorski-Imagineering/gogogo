#!/usr/bin/env python3
"""Tests for notify.py, the sender behind auto-dev's and stage sync's messages.

Telegram is never called: `urlopen` is patched, the credentials file is a temp
file, the environment is cleared of the two keys, and each case writes its own
profile in its own temp folder, which is the repo root the repo file is read from.

    python3 -m unittest tests.test_notify
"""

import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
import http.client
import urllib.error
import urllib.parse
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "plugins" / "gogogo" / "scripts"))

import notify  # noqa: E402

TOKEN = "123456:SECRET-token-ABC"
CHAT = "4242"


class Answer:
    def __init__(self, body):
        self.body = json.dumps(body).encode()

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def ok(result=True):
    return Answer({"ok": True, "result": result})


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.creds = self.tmp / "gogogo" / "notify.env"
        patches = [
            mock.patch.object(notify, "CREDENTIALS", self.creds),
            mock.patch.dict(os.environ, {}, clear=False),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        for key in (notify.TOKEN_KEY, notify.CHAT_KEY):
            os.environ.pop(key, None)
        self.urlopen = mock.patch("urllib.request.urlopen").start()
        self.addCleanup(mock.patch.stopall)

    def profile(self, notify_value="telegram"):
        line = f'notify = "{notify_value}"\n' if notify_value is not None else ""
        path = self.tmp / ".agents" / "dev-process.md"
        path.parent.mkdir(exist_ok=True)
        path.write_text(f"+++\nprofile = 1\n{line}+++\n\n## superpowers boundary\nx\n")
        return str(path)

    def write_creds(self, token=TOKEN, chat=CHAT, extra=""):
        self.creds.parent.mkdir(parents=True, exist_ok=True)
        self.creds.write_text(f"{extra}{notify.TOKEN_KEY}={token}\n{notify.CHAT_KEY}={chat}\n")

    def git_repo(self, ignored=True):
        """Make the temp folder a git repo, with `.claude/gogogo/` ignored or not."""
        subprocess.run(["git", "init", "-q", str(self.tmp)], check=True)
        (self.tmp / ".gitignore").write_text(".claude/gogogo/\n" if ignored else "*.pem\n")

    def write_repo(self, text):
        self.repo_file.parent.mkdir(parents=True, exist_ok=True)
        self.repo_file.write_text(text)

    @property
    def repo_file(self):
        return self.tmp / ".claude" / "gogogo" / "notify.env"

    def run_main(self, *argv, stdin=None):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err), \
                mock.patch("sys.stdin", io.StringIO(stdin or "")):
            code = notify.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def posted(self, call):
        request = call.args[0]
        return request.full_url, dict(urllib.parse.parse_qsl(request.data.decode()))


EVENT_PROFILE = """+++
profile = 1
{notify}[tracker]
issues_repo = "o/issues"
code_repo = "o/code"
queue = "Dev Ready"
columns = {{ in_progress = "In progress", needs_human = "Human!Help!" }}

[[stages]]
code_is = "merged to main"
environment = "main"
column = "Released"
+++

## superpowers boundary
x
"""

EVENTS = {
    "run_started": {"event": "run_started", "host": "box", "count": 3, "queue": "Dev Ready"},
    "issue_skipped": {"event": "issue_skipped", "issue": 7, "reason": "lint", "title": "T", "column": "Human!Help!"},
    "issue_started": {"event": "issue_started", "issue": 7, "title": "Fix it"},
    "issue_merged": {"event": "issue_merged", "issue": 7, "title": "Fix it", "sha": "abc1234", "column": "Released"},
    "needs_you": {"event": "needs_you", "issue": 7, "title": "Fix it", "reason": "decide", "column": "Human!Help!"},
    "run_stopped": {"event": "run_stopped", "host": "box", "session": "s-1", "reason": "sign in"},
    "run_closed": {"event": "run_closed", "merged": 2, "need_you": 1, "skipped": 0},
    "deployed": {"event": "deployed", "tag": "deploy-9", "environment": "production",
                 "issues": [{"repo": "o/issues", "issue": 7, "title": "Fix it"},
                            {"repo": "x/other", "issue": 8, "title": None}], "more": 4, "unlinked_commits": 2},
    "connected": {"event": "connected", "host": "box", "scope": "every repo on this machine"},
}

FAKE_TRACKER = """#!/usr/bin/env python3
import json, os, sys
if os.environ.get("FAKE_BOARD") == "fail":
    sys.exit(1)
if not os.path.isfile(sys.argv[sys.argv.index("--profile") + 1]):
    sys.exit(2)  # as tracker.py does for a profile it cannot find from its folder
print(json.dumps([{"status": s} for s in json.loads(os.environ["FAKE_BOARD"])]))
"""


class Events(Case):
    def event_profile(self, notify_value="telegram"):
        line = f'notify = "{notify_value}"\n' if notify_value is not None else ""
        path = self.tmp / ".agents" / "dev-process.md"
        path.parent.mkdir(exist_ok=True)
        path.write_text(EVENT_PROFILE.format(notify=line))
        return str(path)

    def send(self, event, notify_value="telegram", raw=None, board=None):
        tracker = self.tmp / "tracker.py"
        tracker.write_text(FAKE_TRACKER)
        env = {"FAKE_BOARD": json.dumps(board) if board is not None else "fail"}
        with mock.patch.object(notify, "TRACKER", tracker), mock.patch.dict(os.environ, env):
            return self.run_main("send", "--event", "--profile", self.event_profile(notify_value),
                                 stdin=raw if raw is not None else json.dumps(event))

    def render(self, name, summary=None):
        settings, _ = notify.profile_check.split_profile(
            EVENT_PROFILE.format(notify=""))
        return notify.render(EVENTS[name], settings, summary)

    def test_1_each_event_renders_html_and_plain(self):
        marks = {"run_started": "▶️", "issue_skipped": "🆘", "issue_started": "🟡", "issue_merged": "🟢",
                 "needs_you": "🆘", "run_stopped": "🆘", "run_closed": "🏁", "deployed": "🚀", "connected": "✅"}
        for name in EVENTS:
            html, plain = self.render(name, "SUMMARY" if name in ("run_started", "run_closed") else None)
            self.assertIn("<b>code</b>", html, name)
            self.assertIn(marks[name], html, name)
            self.assertNotIn("<b>", plain, name)
            self.assertNotIn("<a ", plain, name)
            self.assertIn("code", plain, name)
        for name in ("issue_skipped", "issue_started", "issue_merged", "needs_you"):
            self.assertIn('<a href="https://github.com/o/issues/issues/7">#7</a>', self.render(name)[0], name)
        html, plain = self.render("issue_merged")
        self.assertEqual(plain.splitlines()[0], "🟢 code #7 merged (abc1234) → Released")
        self.assertEqual(plain.splitlines()[1], "Fix it")
        html, plain = self.render("run_started", "🔵 3 ready")
        self.assertEqual(plain, '🔵 3 ready\n▶️ code auto-dev: run started on box, 3 issues in "Dev Ready"')
        html, plain = self.render("run_closed", "S")
        self.assertEqual(plain, "S\n🏁 code auto-dev: run closed: 2 merged, 1 need you, 0 skipped")
        html, plain = self.render("deployed")
        self.assertIn("🚀 code deployed deploy-9 to production", plain)
        self.assertIn("• #7 Fix it", plain)
        self.assertIn("• x/other#8", plain)
        self.assertIn("… and 4 more", plain)
        self.assertIn("+ 2 commit(s) with no linked issue", plain)
        self.assertIn('<a href="https://github.com/x/other/issues/8">x/other#8</a>', html)
        html, plain = self.render("connected")
        self.assertEqual(plain, "✅ code is connected on box for every repo on this machine. auto-dev runs there "
                                "will report here: when a run starts and ends, and when each issue starts, is "
                                "skipped, merges or needs you.")

    def test_1_the_other_deployed_forms(self):
        settings, _ = notify.profile_check.split_profile(EVENT_PROFILE.format(notify=""))
        _, plain = notify.render({"event": "deployed", "tag": "d1", "unavailable": True}, settings, None)
        self.assertEqual(plain, "🚀 code deployed d1 (issue list unavailable)")
        _, plain = notify.render({"event": "deployed", "tag": "d1", "environment": "production", "first": True},
                                 settings, None)
        self.assertIn("🚀 code deployed d1 to production", plain)
        self.assertIn("nothing to compare with", plain)

    def test_2_values_are_escaped_in_html_and_kept_in_plain(self):
        settings, _ = notify.profile_check.split_profile(EVENT_PROFILE.format(notify=""))
        event = {**EVENTS["issue_merged"], "title": 'a <b>&</b> "q"'}
        html, plain = notify.render(event, settings, None)
        self.assertIn('a &lt;b&gt;&amp;&lt;/b&gt; "q"', html)
        self.assertIn('a <b>&</b> "q"', plain)

    def test_3_the_mark_follows_the_column(self):
        settings, _ = notify.profile_check.split_profile(EVENT_PROFILE.format(notify=""))
        for column, mark in (("Released", "🟢"), ("Human!Help!", "🆘"), ("In progress", "🟡"),
                             ("Dev Ready", "🔵"), ("Elsewhere", "⛔")):
            _, plain = notify.render({**EVENTS["issue_merged"], "column": column}, settings, None)
            self.assertTrue(plain.startswith(mark), (column, plain))
        _, plain = notify.render({"event": "issue_skipped", "issue": 7, "reason": "r"}, settings, None)
        self.assertTrue(plain.startswith("⛔ code #7 skipped: r"), plain)
        _, plain = notify.render(EVENTS["issue_started"], settings, None)
        self.assertTrue(plain.startswith("🟡"), plain)

    def test_4_an_event_posts_html_and_text_still_posts_none(self):
        self.write_creds()
        self.urlopen.return_value = ok({"message_id": 1})
        code, out, _ = self.send(EVENTS["issue_merged"])
        self.assertEqual((code, out.strip()), (0, "sent"))
        self.assertEqual(self.urlopen.call_count, 1)
        _, params = self.posted(self.urlopen.call_args)
        self.assertEqual(params["parse_mode"], "HTML")
        self.assertIn("<b>code</b>", params["text"])
        self.assertEqual(params["disable_web_page_preview"], "true")
        self.urlopen.reset_mock()
        self.run_main("send", "--profile", self.event_profile(), "--text", "hello")
        self.assertNotIn("parse_mode", self.posted(self.urlopen.call_args)[1])

    def test_5_a_refused_html_send_is_retried_once_as_plain_text(self):
        self.write_creds()
        refused = Answer({"ok": False, "description": "Bad Request: can't parse entities"})
        self.urlopen.side_effect = [refused, ok({"message_id": 1})]
        code, out, err = self.send(EVENTS["issue_merged"])
        self.assertEqual((code, out.strip()), (0, "sent"))
        self.assertEqual(self.urlopen.call_count, 2)
        _, params = self.posted(self.urlopen.call_args)
        self.assertNotIn("parse_mode", params)
        self.assertNotIn("<b>", params["text"])
        self.assertIn("notify: sent as plain text: Bad Request: can't parse entities\n", err)
        self.urlopen.reset_mock()
        self.urlopen.side_effect = [refused, refused]
        code, _, err = self.send(EVENTS["issue_merged"])
        self.assertEqual(code, 1)
        self.assertIn("notify failed", err)

    def test_review_board_is_not_read_when_nothing_will_send(self):
        with mock.patch.object(notify, "board_summary", side_effect=AssertionError("read the board")):
            code, out, _ = self.send(EVENTS["run_started"], notify_value="none")
            self.assertEqual((code, out.strip()), (0, "notify: off"))
            code, out, _ = self.send(EVENTS["run_closed"])  # no credentials written
            self.assertEqual(code, 0)
            self.assertIn("no bot credentials", out)

    def test_review_a_relative_profile_still_reads_the_board(self):
        self.write_creds()
        self.urlopen.return_value = ok({"message_id": 1})
        self.event_profile()
        tracker = self.tmp / "tracker.py"
        tracker.write_text(FAKE_TRACKER)
        here = os.getcwd()
        os.chdir(self.tmp)
        self.addCleanup(os.chdir, here)
        with mock.patch.object(notify, "TRACKER", tracker), mock.patch.dict(os.environ, {"FAKE_BOARD": '["Dev Ready"]'}):
            code, _, _ = self.run_main("send", "--event", "--profile", ".agents/dev-process.md",
                                       stdin=json.dumps(EVENTS["run_started"]))
        self.assertEqual(code, 0)
        self.assertTrue(self.posted(self.urlopen.call_args)[1]["text"].startswith("🔵 1 ready"))

    def test_review_only_a_refusal_is_retried_and_said_after_it_lands(self):
        self.write_creds()
        self.urlopen.side_effect = [urllib.error.URLError("timed out")]
        code, _, err = self.send(EVENTS["issue_merged"])
        self.assertEqual((code, self.urlopen.call_count), (1, 1))
        self.assertNotIn("sent as plain text", err)
        self.urlopen.reset_mock()
        refused = Answer({"ok": False, "description": "Bad Request: can't parse entities"})
        self.urlopen.side_effect = [refused, urllib.error.URLError("timed out")]
        code, _, err = self.send(EVENTS["issue_merged"])
        self.assertEqual((code, self.urlopen.call_count), (1, 2))
        self.assertNotIn("sent as plain text", err)
        self.assertIn("notify failed", err)

    def test_review_an_event_name_that_is_not_a_string_is_a_usage_error(self):
        for raw in ('{"event": []}', '{"event": {}}'):
            code, out, err = self.send(None, raw=raw)
            self.assertEqual((code, out), (2, ""), raw)
            self.assertTrue(err.startswith("notify: unknown event"), err)

    def test_review_columns_match_without_regard_to_case(self):
        settings, _ = notify.profile_check.split_profile(EVENT_PROFILE.format(notify=""))
        html, _ = notify.render({**EVENTS["issue_merged"], "column": "released"}, settings, None)
        self.assertTrue(html.startswith("🟢"), html)
        html, _ = notify.render({**EVENTS["needs_you"], "column": "human!help!"}, settings, None)
        self.assertTrue(html.startswith("🆘"), html)
        self.assertEqual(notify.count_line(settings, ["dev ready", "DEV READY", "in progress"]),
                         "🔵 2 ready · 🟡 1 in progress · 🆘 0 need you")

    def test_review_a_deployed_issue_repo_is_escaped_in_its_link(self):
        settings, _ = notify.profile_check.split_profile(EVENT_PROFILE.format(notify=""))
        event = {**EVENTS["deployed"], "issues": [{"repo": 'x/"y<z', "issue": 3, "title": None}]}
        html, _ = notify.render(event, settings, None)
        self.assertIn('href="https://github.com/x/&quot;y&lt;z/issues/3"', html)

    def test_review_html_of_exactly_the_limit_goes_as_html(self):
        self.write_creds()
        self.urlopen.return_value = ok({"message_id": 1})
        settings, _ = notify.profile_check.split_profile(EVENT_PROFILE.format(notify=""))
        base = notify._units(notify.render({**EVENTS["issue_merged"], "title": ""}, settings, None)[0])
        code, _, _ = self.send({**EVENTS["issue_merged"], "title": "x" * (notify.LIMIT - base)})
        self.assertEqual(code, 0)
        self.assertEqual(self.posted(self.urlopen.call_args)[1].get("parse_mode"), "HTML")

    def test_review_the_send_usage_messages(self):
        code, _, err = self.run_main("send", "--event", "--text", "x", "--profile", self.event_profile(),
                                     stdin=json.dumps(EVENTS["issue_merged"]))
        self.assertEqual((code, err.strip()), (2, "notify: --event reads the event from stdin; it takes no --text"))
        path = self.event_profile()
        Path(path).write_text(EVENT_PROFILE.format(notify="").replace('code_repo = "o/code"\n', ""))
        code, _, err = self.run_main("send", "--event", "--profile", path, stdin=json.dumps(EVENTS["issue_merged"]))
        self.assertEqual((code, err.strip()), (2, f"notify: profile {path}: no tracker.code_repo to name the repo with"))

    def test_6_an_html_message_over_the_limit_goes_as_cut_plain_text(self):
        self.write_creds()
        self.urlopen.return_value = ok({"message_id": 1})
        code, _, _ = self.send({**EVENTS["issue_merged"], "title": "x" * 5000})
        self.assertEqual(code, 0)
        self.assertEqual(self.urlopen.call_count, 1)
        _, params = self.posted(self.urlopen.call_args)
        self.assertNotIn("parse_mode", params)
        self.assertLessEqual(notify._units(params["text"]), notify.LIMIT)
        self.assertTrue(params["text"].endswith("…"))

    def test_7_a_bad_event_sends_nothing_and_exits_2(self):
        self.write_creds()
        bad = ["not json", json.dumps({"event": "nope"}), json.dumps({k: v for k, v in EVENTS["issue_merged"].items()
                                                                       if k != "sha"}),
               json.dumps({**EVENTS["issue_merged"], "issue": "7"}), json.dumps({**EVENTS["issue_merged"], "issue": True}),
               json.dumps([1]), json.dumps({**EVENTS["deployed"], "more": "4"})]
        for raw in bad:
            for value in ("telegram", "none"):
                code, out, err = self.send(None, notify_value=value, raw=raw)
                self.assertEqual((code, out), (2, ""), (raw, value))
                self.assertTrue(err.startswith("notify: "), err)
        self.urlopen.assert_not_called()

    def test_7_a_refusal_prints_the_whole_line_and_sends_nothing(self):
        self.write_creds()
        code, out, err = self.send({"event": "run_closed", "merged": 1, "need_you": [41, 44]})
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, "notify: run_closed: need_you must be int; missing skipped. "
                              "run_closed takes merged (int), need_you (int), skipped (int)\n")
        self.urlopen.assert_not_called()

    def test_7_a_valid_event_with_notify_off_says_off(self):
        self.write_creds()
        code, out, _ = self.send(EVENTS["issue_merged"], notify_value="none")
        self.assertEqual((code, out.strip()), (0, "notify: off"))
        self.urlopen.assert_not_called()

    def test_8_the_summary_counts_the_board_and_a_failed_read_costs_nothing(self):
        self.write_creds()
        self.urlopen.return_value = ok({"message_id": 1})
        board = ["Dev Ready"] * 3 + ["In progress"] + ["Human!Help!"] * 2 + ["Released"] * 4
        code, _, _ = self.send(EVENTS["run_started"], board=board)
        self.assertEqual(code, 0)
        text = self.posted(self.urlopen.call_args)[1]["text"]
        self.assertTrue(text.startswith("🔵 3 ready · 🟡 1 in progress · 🆘 2 need you\n▶️ <b>code</b>"), text)
        code, _, _ = self.send(EVENTS["run_closed"], board=board)
        self.assertTrue(self.posted(self.urlopen.call_args)[1]["text"].startswith("🔵 3 ready"))
        self.urlopen.reset_mock()
        code, _, _ = self.send(EVENTS["run_started"], board=None)
        self.assertEqual(code, 0)
        self.assertTrue(self.posted(self.urlopen.call_args)[1]["text"].startswith("board: could not be read\n"))
        self.urlopen.reset_mock()
        with mock.patch.object(notify, "board_summary", side_effect=AssertionError("read the board")):
            self.send(EVENTS["issue_merged"], board=board)
        self.assertEqual(self.urlopen.call_count, 1)

    def test_a_stopped_run_never_reads_the_board(self):
        """Guards a stop that waits on the board that stopped it (gogogo#403 case 5)."""
        self.write_creds()
        self.urlopen.return_value = ok({"message_id": 1})
        with mock.patch.object(notify, "board_summary", return_value="board: could not be read") as read:
            code, out, _ = self.send(EVENTS["run_stopped"], board=None)
        self.assertEqual((code, out.strip()), (0, "sent"))
        read.assert_not_called()
        self.assertEqual(self.urlopen.call_count, 1)

    def test_a_stopped_run_with_no_host_or_reason_sends_nothing(self):
        """Guards a message with no reason or place; no session is accepted (gogogo#403 case 4)."""
        self.write_creds()
        self.urlopen.return_value = ok({"message_id": 1})
        for field in ("host", "reason"):
            code, _, err = self.send({k: v for k, v in EVENTS["run_stopped"].items() if k != field})
            self.assertEqual(code, 2, field)
            self.assertIn(f"missing {field}. run_stopped takes host (str), session (str, optional), reason (str)", err)
        self.urlopen.assert_not_called()
        code, _, _ = self.send({k: v for k, v in EVENTS["run_stopped"].items() if k != "session"})
        self.assertEqual((code, self.urlopen.call_count), (0, 1))

    def test_8_a_missing_setting_leaves_its_count_out(self):
        settings = {"tracker": {"queue": "Dev Ready"}}
        self.assertEqual(notify.count_line(settings, ["Dev Ready", "Dev Ready", "In progress"]), "🔵 2 ready")


class Send(Case):
    def test_1_sends_once_with_chat_and_text_and_no_parse_mode(self):
        self.write_creds()
        self.urlopen.return_value = ok({"message_id": 1})
        code, out, _ = self.run_main("send", "--profile", self.profile(), "--text", "hello")
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), "sent")
        self.assertEqual(self.urlopen.call_count, 1)
        url, params = self.posted(self.urlopen.call_args)
        self.assertTrue(url.endswith(f"/bot{TOKEN}/sendMessage"), url)
        self.assertEqual(params["chat_id"], CHAT)
        self.assertEqual(params["text"], "hello")
        self.assertNotIn("parse_mode", params)

    def test_2_off_sends_nothing(self):
        self.write_creds()
        for value in ("none",):
            code, out, _ = self.run_main("send", "--profile", self.profile(value), "--text", "x")
            self.assertEqual((code, out.strip()), (0, "notify: off"), value)
        self.urlopen.assert_not_called()

    def test_3_no_credentials_is_off_not_a_failure(self):
        code, out, _ = self.run_main("send", "--profile", self.profile(), "--text", "x")
        self.assertEqual(code, 0)
        self.assertIn("no bot credentials", out)
        self.assertIn(notify.TOKEN_KEY, out)
        self.write_creds(chat="")
        code, out, _ = self.run_main("send", "--profile", self.profile(), "--text", "x")
        self.assertEqual(code, 0)
        self.assertIn(notify.CHAT_KEY, out)
        self.assertNotIn(notify.TOKEN_KEY, out)
        self.urlopen.assert_not_called()

    def test_4_file_used_and_environment_wins(self):
        self.write_creds()
        self.urlopen.return_value = ok({})
        self.run_main("send", "--profile", self.profile(), "--text", "x")
        url, params = self.posted(self.urlopen.call_args)
        self.assertIn(TOKEN, url)
        self.assertEqual(params["chat_id"], CHAT)
        os.environ[notify.TOKEN_KEY] = "999:ENV"
        os.environ[notify.CHAT_KEY] = "77"
        self.run_main("send", "--profile", self.profile(), "--text", "x")
        url, params = self.posted(self.urlopen.call_args)
        self.assertIn("999:ENV", url)
        self.assertEqual(params["chat_id"], "77")

    def test_5_telegram_refusal_is_a_failed_send(self):
        self.write_creds()
        self.urlopen.return_value = Answer({"ok": False, "description": "Bad Request: chat not found"})
        code, _, err = self.run_main("send", "--profile", self.profile(), "--text", "x")
        self.assertEqual(code, 1)
        self.assertIn("chat not found", err)

    def test_6_the_token_never_leaks_through_an_error(self):
        self.write_creds()
        url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
        errors = [
            urllib.error.HTTPError(url, 502, f"Bad Gateway at {url}", {}, io.BytesIO(b"<html>")),
            urllib.error.URLError(f"cannot reach {url}"),
            http.client.InvalidURL(f"URL can't contain control characters. '/bot{TOKEN}/sendMessage'"),
        ]
        for error in errors:
            self.urlopen.side_effect = error
            code, out, err = self.run_main("send", "--profile", self.profile(), "--text", "x")
            self.assertEqual(code, 1, error)
            self.assertNotIn(TOKEN, out + err, error)
            self.assertIn("<token>", out + err, error)

    def test_6_a_token_with_a_control_character_is_refused_unsent(self):
        self.write_creds(token="12:AB\tCD")
        code, out, err = self.run_main("send", "--profile", self.profile(), "--text", "x")
        self.assertEqual(code, 1)
        self.assertNotIn("AB", out + err)
        self.urlopen.assert_not_called()

    def test_6_a_token_with_other_characters_is_refused_everywhere(self):
        for token in ("123:SECRÉT", "12:ab\\cd", "12:ab # mine", "AAHsecretonly", "12:", "１２:abcd"):
            self.write_creds(token=token)
            for argv in (("send", "--profile", self.profile(), "--text", "x"),
                         ("status", "--profile", self.profile()), ("chat-id",)):
                code, out, err = self.run_main(*argv)
                self.assertEqual(code, 1, (token, argv))
                self.assertNotIn(token[-4:], out + err, (token, argv))
        self.urlopen.assert_not_called()

    def test_6_an_answer_that_is_not_an_object_is_a_failed_send(self):
        self.write_creds()
        self.urlopen.return_value = Answer([])
        code, _, err = self.run_main("send", "--profile", self.profile(), "--text", "x")
        self.assertEqual(code, 1)
        self.assertIn("not a JSON object", err)

    def test_7_long_text_is_cut_to_the_limit(self):
        self.write_creds()
        self.urlopen.return_value = ok({})
        self.run_main("send", "--profile", self.profile(), "--text", "a" * 5000)
        _, params = self.posted(self.urlopen.call_args)
        self.assertEqual(len(params["text"]), 4096)
        self.assertTrue(params["text"].endswith("…"))

    def test_7_the_limit_is_in_utf16_units(self):
        self.write_creds()
        self.urlopen.return_value = ok({})
        self.run_main("send", "--profile", self.profile(), "--text", "😀" * 3000)
        _, params = self.posted(self.urlopen.call_args)
        self.assertLessEqual(len(params["text"].encode("utf-16-le")) // 2, 4096)
        self.assertTrue(params["text"].endswith("…"))

    def test_8_usage_errors_make_no_call(self):
        self.write_creds()
        code, _, _ = self.run_main("send", "--profile", self.profile(), "--text", "  ")
        self.assertEqual(code, 2)
        code, _, err = self.run_main("send", "--profile", self.profile("slack"), "--text", "x")
        self.assertEqual(code, 2)
        self.assertIn("slack", err)
        self.urlopen.assert_not_called()

    def test_text_from_stdin(self):
        self.write_creds()
        self.urlopen.return_value = ok({})
        code, _, _ = self.run_main("send", "--profile", self.profile(), stdin="from stdin\n")
        self.assertEqual(code, 0)
        self.assertEqual(self.posted(self.urlopen.call_args)[1]["text"], "from stdin")


class Status(Case):
    def methods(self):
        return [self.posted(c)[0].rsplit("/", 1)[1] for c in self.urlopen.call_args_list]

    def test_9_each_state_and_never_sends(self):
        code, out, _ = self.run_main("status", "--profile", self.profile("none"))
        self.assertEqual((code, out.strip()), (0, "notify: off"))
        code, out, _ = self.run_main("status", "--profile", self.profile())
        self.assertEqual(code, 3)
        self.assertIn("no bot credentials", out)
        self.write_creds()
        self.urlopen.side_effect = [ok({"username": "gobot"}), ok({"first_name": "Vic"})]
        code, out, _ = self.run_main("status", "--profile", self.profile())
        self.assertEqual(code, 0)
        self.assertIn("@gobot", out)
        self.assertIn("Vic", out)
        self.urlopen.side_effect = [ok({"username": "gobot"}),
                                    Answer({"ok": False, "description": "Bad Request: chat not found"})]
        code, out, _ = self.run_main("status", "--profile", self.profile())
        self.assertEqual(code, 1)
        self.assertIn("chat not found", out)
        self.urlopen.side_effect = [ok({}), ok({"first_name": "Vic"})]
        self.assertEqual(self.run_main("status", "--profile", self.profile())[0], 1)
        self.assertNotIn("sendMessage", self.methods())


class Init(Case):
    def test_10_creates_private_file_and_never_overwrites(self):
        code, out, _ = self.run_main("init")
        self.assertEqual(code, 0)
        self.assertEqual(stat.S_IMODE(self.creds.stat().st_mode), 0o600)
        text = self.creds.read_text()
        self.assertIn(f"{notify.TOKEN_KEY}=\n", text)
        self.assertIn(f"{notify.CHAT_KEY}=\n", text)
        self.write_creds()
        before = self.creds.read_bytes()
        code, _, _ = self.run_main("init")
        self.assertEqual(code, 0)
        self.assertEqual(self.creds.read_bytes(), before)


class ChatId(Case):
    def updates(self, *chats):
        return ok([{"update_id": i, "message": {"chat": chat}} for i, chat in enumerate(chats)])

    def test_11_lists_each_chat_once_and_saves_the_newest(self):
        self.write_creds(chat="", extra="# my comment\n")
        os.chmod(self.creds, 0o600)
        a, b = {"id": 1, "first_name": "Ann"}, {"id": 2, "title": "Team"}
        self.urlopen.return_value = self.updates(a, a, b)
        code, out, _ = self.run_main("chat-id")
        self.assertEqual(code, 0)
        self.assertEqual([line.split()[0] for line in out.strip().splitlines()], ["1", "2"])
        self.urlopen.return_value = self.updates(a, b)
        code, _, _ = self.run_main("chat-id", "--save")
        self.assertEqual(code, 0)
        text = self.creds.read_text()
        self.assertIn(f"{notify.CHAT_KEY}=2", text)
        self.assertIn(f"{notify.TOKEN_KEY}={TOKEN}", text)
        self.assertIn("# my comment", text)
        self.assertEqual(stat.S_IMODE(self.creds.stat().st_mode), 0o600)

    def test_11_save_a_chosen_chat_and_refuse_an_unlisted_one(self):
        self.write_creds(chat="")
        a, b = {"id": 1, "first_name": "Ann"}, {"id": 2, "title": "Team"}
        self.urlopen.return_value = self.updates(a, b)
        self.assertEqual(self.run_main("chat-id", "--save", "1")[0], 0)
        self.assertIn(f"{notify.CHAT_KEY}=1\n", self.creds.read_text())
        self.urlopen.return_value = self.updates(a, b)
        self.assertEqual(self.run_main("chat-id", "--save", "9")[0], 1)
        self.assertIn(f"{notify.CHAT_KEY}=1\n", self.creds.read_text())

    def test_11_save_follows_a_symlink_and_refuses_an_empty_id(self):
        real = self.tmp / "dotfiles" / "notify.env"
        real.parent.mkdir()
        real.write_text(f"{notify.TOKEN_KEY}={TOKEN}\n{notify.CHAT_KEY}=\n")
        self.creds.parent.mkdir(parents=True, exist_ok=True)
        self.creds.symlink_to(real)
        self.urlopen.return_value = self.updates({"id": 5, "first_name": "Ann"})
        self.assertEqual(self.run_main("chat-id", "--save", "5")[0], 0)
        self.assertTrue(self.creds.is_symlink())
        self.assertIn(f"{notify.CHAT_KEY}=5", real.read_text())
        self.assertEqual(self.run_main("chat-id", "--save", "")[0], 2)

    def test_11_malformed_updates_are_skipped(self):
        self.write_creds(chat="")
        self.urlopen.return_value = ok([1, {"message": {"chat": {"first_name": "no id"}}},
                                        {"message": {"chat": {"id": None}}}, {"message": {"chat": {"id": [1]}}},
                                        {"message": {"chat": {"id": "5\nTELEGRAM_BOT_TOKEN=x"}}},
                                        {"message": {"chat": {"id": " "}}},
                                        {"message": {"chat": {"id": 3, "first_name": "Cy"}}}])
        code, out, _ = self.run_main("chat-id")
        self.assertEqual(code, 0)
        self.assertEqual(out.split()[0], "3")

    def test_11_no_messages_and_no_token(self):
        self.write_creds(chat="")
        self.urlopen.return_value = self.updates()
        code, out, _ = self.run_main("chat-id")
        self.assertEqual(code, 1)
        self.assertIn("no messages yet", out)
        self.creds.unlink()
        self.assertEqual(self.run_main("chat-id")[0], 2)


class ByDefault(Case):
    """An absent `notify` sends when this machine has credentials; "none" opts out."""

    def test_1_absent_with_credentials_is_telegram_by_default(self):
        self.write_creds()
        self.urlopen.side_effect = [ok({"username": "gobot"}), ok({"first_name": "Vic"})]
        state, line, _ = notify.status(self.profile(None))
        self.assertEqual(state, notify.READY)
        self.assertIn("(by default)", line)
        self.urlopen.side_effect = None
        self.urlopen.return_value = ok({})
        code, out, _ = self.run_main("send", "--profile", self.profile(None), "--text", "x")
        self.assertEqual((code, out.strip()), (0, "sent"))
        self.assertEqual(self.urlopen.call_count, 3)
        self.assertTrue(self.posted(self.urlopen.call_args)[0].endswith("/sendMessage"))

    def test_2_absent_without_credentials_is_off(self):
        code, out, _ = self.run_main("status", "--profile", self.profile(None))
        self.assertEqual((code, out.strip()), (0, "notify: off"))
        code, out, _ = self.run_main("send", "--profile", self.profile(None), "--text", "x")
        self.assertEqual((code, out.strip()), (0, "notify: off"))
        self.write_creds(chat="")
        self.assertEqual(self.run_main("status", "--profile", self.profile(None))[1].strip(), "notify: off")
        self.urlopen.assert_not_called()

    def test_3_none_stays_off_with_credentials(self):
        self.write_creds()
        code, out, _ = self.run_main("status", "--profile", self.profile("none"))
        self.assertEqual((code, out.strip()), (0, "notify: off"))
        code, out, _ = self.run_main("send", "--profile", self.profile("none"), "--text", "x")
        self.assertEqual((code, out.strip()), (0, "notify: off"))
        self.urlopen.assert_not_called()

    def test_explicit_telegram_prints_as_before(self):
        self.write_creds()
        self.urlopen.side_effect = [ok({"username": "gobot"}), ok({"first_name": "Vic"})]
        code, out, _ = self.run_main("status", "--profile", self.profile())
        self.assertEqual((code, out.strip()), (0, "notify: telegram: bot @gobot -> Vic"))


class MachineBot(Case):
    """`machine_bot`: does this machine already have a working bot? Reads only (getMe, getChat)."""

    def no_call(self, *a, **k):
        self.fail("Telegram was called")

    def test_1_no_credentials_is_none_and_calls_nothing(self):
        with mock.patch.object(notify, "_call", side_effect=self.no_call):
            self.assertIsNone(notify.machine_bot(self.profile("none")))

    def test_2_half_the_credentials_is_none(self):
        self.creds.parent.mkdir(parents=True, exist_ok=True)
        self.creds.write_text(f"{notify.TOKEN_KEY}={TOKEN}\n")
        with mock.patch.object(notify, "_call", side_effect=self.no_call):
            self.assertIsNone(notify.machine_bot(self.profile("none")))

    def test_3_working_credentials_name_the_bot_and_chat(self):
        self.write_creds()
        with mock.patch.object(notify, "_call", side_effect=[{"username": "b"}, {"first_name": "Vic"}]):
            self.assertEqual(notify.machine_bot(self.profile("none")), (True, "bot @b -> Vic"))

    def test_4_failing_credentials_give_the_reason_and_raise_nothing(self):
        self.write_creds()
        with mock.patch.object(notify, "_call", side_effect=notify.SendError("Unauthorized")):
            self.assertEqual(notify.machine_bot(self.profile("none")), (False, "Unauthorized"))


class RepoFile(Case):
    """<root>/.claude/gogogo/notify.env: read key by key, only when git-ignored."""

    def test_4_each_key_from_the_first_source_that_has_it(self):
        self.git_repo()
        self.write_creds(chat="111")
        self.write_repo(f"{notify.CHAT_KEY}=222\n")
        self.assertEqual(notify.credentials(self.tmp)[:2], (TOKEN, "222"))
        self.assertEqual(notify.credentials()[:2], (TOKEN, "111"))

    def test_5_the_environment_wins_over_the_repo_file(self):
        self.git_repo()
        self.write_creds(chat="111")
        self.write_repo(f"{notify.CHAT_KEY}=222\n")
        os.environ[notify.CHAT_KEY] = "333"
        self.assertEqual(notify.credentials(self.tmp)[:2], (TOKEN, "333"))

    def test_6_a_file_that_is_not_ignored_is_never_read(self):
        self.git_repo(ignored=False)
        self.write_creds(chat="111")
        self.write_repo(f"{notify.TOKEN_KEY}=999:REPO\n{notify.CHAT_KEY}=222\n")
        self.assertEqual(notify.credentials(self.tmp)[:2], (TOKEN, "111"))
        code, out, _ = self.run_main("status", "--profile", self.profile())
        self.assertEqual(code, 1)
        self.assertIn("not git-ignored", out)
        self.assertIn(".claude/gogogo/", out)
        self.urlopen.assert_not_called()
        self.urlopen.return_value = ok({})
        code, out, err = self.run_main("send", "--profile", self.profile(), "--text", "x")
        self.assertEqual((code, out.strip()), (0, "sent"))
        self.assertIn("not git-ignored", err)
        url, params = self.posted(self.urlopen.call_args)
        self.assertIn(TOKEN, url)
        self.assertEqual(params["chat_id"], "111")

    def test_6_outside_a_git_repo_the_file_is_not_read(self):
        self.write_creds(chat="111")
        self.write_repo(f"{notify.CHAT_KEY}=222\n")
        self.assertEqual(notify.credentials(self.tmp)[:2], (TOKEN, "111"))

    def test_an_app_env_file_is_never_read(self):
        self.git_repo()
        (self.tmp / ".env").write_text(f"{notify.TOKEN_KEY}=999:APP\n{notify.CHAT_KEY}=222\n")
        self.assertEqual(notify.credentials(self.tmp)[:2], ("", ""))

    def test_7_init_repo_refuses_unless_ignored(self):
        self.git_repo(ignored=False)
        code, out, err = self.run_main("--profile", self.profile(), "init", "--repo")
        self.assertEqual(code, 2)
        self.assertIn("not git-ignored", out + err)
        self.assertFalse(self.repo_file.exists())
        self.git_repo()
        code, out, _ = self.run_main("--profile", self.profile(), "init", "--repo")
        self.assertEqual(code, 0)
        self.assertIn(str(self.repo_file), out)
        self.assertEqual(stat.S_IMODE(self.repo_file.stat().st_mode), 0o600)
        self.assertEqual(self.repo_file.read_text(), notify.TEMPLATE)
        self.assertFalse(self.creds.exists())

    def test_7_init_repo_outside_a_git_repo_writes_nothing(self):
        code, _, _ = self.run_main("--profile", self.profile(), "init", "--repo")
        self.assertEqual(code, 2)
        self.assertFalse(self.repo_file.exists())

    def test_8_chat_id_save_repo_writes_only_the_repo_file(self):
        self.git_repo()
        self.write_creds(chat="111")
        before = self.creds.read_bytes()
        self.urlopen.return_value = ok([{"update_id": 1, "message": {"chat": {"id": 5, "first_name": "Ann"}}}])
        code, _, _ = self.run_main("--profile", self.profile(), "chat-id", "--save", "5", "--repo")
        self.assertEqual(code, 0)
        self.assertIn(f"{notify.CHAT_KEY}=5\n", self.repo_file.read_text())
        self.assertEqual(stat.S_IMODE(self.repo_file.stat().st_mode), 0o600)
        self.assertEqual(self.creds.read_bytes(), before)

    def test_8_chat_id_save_repo_refuses_unless_ignored(self):
        self.git_repo(ignored=False)
        self.write_creds(chat="")
        code, out, err = self.run_main("--profile", self.profile(), "chat-id", "--save", "5", "--repo")
        self.assertEqual(code, 2)
        self.assertIn("not git-ignored", out + err)
        self.assertFalse(self.repo_file.exists())
        self.urlopen.assert_not_called()

    def test_9_no_new_line_prints_the_token(self):
        self.git_repo(ignored=False)
        self.write_creds()
        self.write_repo(f"{notify.TOKEN_KEY}={TOKEN}\n")
        self.urlopen.side_effect = urllib.error.URLError(f"cannot reach /bot{TOKEN}/getMe")
        for argv in (("status", "--profile", self.profile(None)),
                     ("send", "--profile", self.profile(None), "--text", "x"),
                     ("--profile", self.profile(), "init", "--repo"),
                     ("--profile", self.profile(), "chat-id", "--save", "5", "--repo")):
            code, out, err = self.run_main(*argv)
            self.assertNotIn(TOKEN, out + err, argv)
        self.git_repo()
        code, out, err = self.run_main("status", "--profile", self.profile(None))
        self.assertEqual(code, 1)
        self.assertIn("(by default)", out)
        self.assertIn("<token>", out)
        self.assertNotIn(TOKEN, out + err)


class RepoFileLines(Case):
    """The exact lines Design 3 and the --repo commands print, and how the ignore test is asked."""

    def unread_line(self):
        path = self.tmp.resolve() / ".claude" / "gogogo" / "notify.env"
        return f"notify: {path} is not git-ignored, so it is not read: add .claude/gogogo/ to .gitignore"

    def test_status_and_init_print_the_not_ignored_line(self):
        self.git_repo(ignored=False)
        self.write_repo(f"{notify.CHAT_KEY}=222\n")
        code, out, _ = self.run_main("status", "--profile", self.profile())
        self.assertEqual((code, out.strip()), (1, self.unread_line()))
        code, out, err = self.run_main("init", "--repo", "--profile", self.profile())
        self.assertEqual((code, out, err.strip()), (2, "", self.unread_line()))

    def test_the_not_ignored_line_is_scrubbed_on_send_and_init(self):
        root = self.tmp / TOKEN
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        (root / ".gitignore").write_text("*.pem\n")
        (root / ".claude" / "gogogo").mkdir(parents=True)
        (root / ".claude" / "gogogo" / "notify.env").write_text(f"{notify.CHAT_KEY}=222\n")
        (root / ".agents").mkdir()
        profile = root / ".agents" / "dev-process.md"
        profile.write_text('+++\nprofile = 1\nnotify = "telegram"\n+++\n\n## superpowers boundary\nx\n')
        self.write_creds()
        self.urlopen.return_value = ok({"message_id": 1})
        _, out, err = self.run_main("send", "--profile", str(profile), "--text", "hello")
        self.assertIn("not git-ignored", err)
        self.assertNotIn(TOKEN, out + err)
        code, out, err = self.run_main("init", "--repo", "--profile", str(profile))
        self.assertEqual(code, 2)
        self.assertIn("not git-ignored", err)
        self.assertNotIn(TOKEN, out + err)

    def test_by_default_lines_name_the_default(self):
        self.git_repo()
        self.write_creds()
        self.urlopen.side_effect = [ok({"username": "gobot"}), ok({"first_name": "Vic"})]
        code, out, _ = self.run_main("status", "--profile", self.profile(None))
        self.assertEqual((code, out.strip()), (0, "notify: telegram (by default): bot @gobot -> Vic"))
        self.urlopen.side_effect = [ok({"username": "gobot"}),
                                    Answer({"ok": False, "description": "Bad Request: chat not found"})]
        code, out, _ = self.run_main("status", "--profile", self.profile(None))
        self.assertEqual((code, out.strip()), (1, "notify: telegram (by default): Bad Request: chat not found"))

    def test_init_repo_names_the_repo_file_and_never_overwrites(self):
        self.git_repo()
        code, out, _ = self.run_main("init", "--repo", "--profile", self.profile())
        self.assertEqual((code, out.strip()), (0, f"created: {self.tmp.resolve() / '.claude/gogogo/notify.env'}"))
        code, out, _ = self.run_main("init", "--repo", "--profile", self.profile())
        self.assertEqual((code, out.strip()),
                         (0, f"already there: {self.tmp.resolve() / '.claude/gogogo/notify.env'}"))

    def test_chat_id_repo_lines_name_the_repo_file(self):
        self.git_repo()
        repo_file = self.tmp.resolve() / ".claude" / "gogogo" / "notify.env"
        code, out, _ = self.run_main("chat-id", "--repo", "--profile", self.profile())
        self.assertEqual((code, out.strip()), (2, f"no bot token: put it after {notify.TOKEN_KEY}= in "
                                                  f"{repo_file} (`notify.py init --repo` creates the file)"))
        code, out, _ = self.run_main("chat-id")
        self.assertEqual((code, out.strip()), (2, f"no bot token: put it after {notify.TOKEN_KEY}= in "
                                                  f"{self.creds} (`notify.py init` creates the file)"))
        self.write_repo(f"{notify.TOKEN_KEY}={TOKEN}\n")
        self.urlopen.return_value = ok([{"update_id": 1, "message": {"chat": {"id": 5, "first_name": "Ann"}}}])
        code, out, _ = self.run_main("chat-id", "--save", "5", "--repo", "--profile", self.profile())
        self.assertEqual((code, out.strip().splitlines()[-1]),
                         (0, f"saved {notify.CHAT_KEY}=5 in {repo_file}"))

    def test_the_ignore_test_is_a_quiet_git_check_ignore(self):
        with mock.patch("subprocess.run", return_value=mock.Mock(returncode=0)) as run:
            self.assertTrue(notify._ignored(self.tmp))
        run.assert_called_once_with(["git", "-C", str(self.tmp), "check-ignore", "-q",
                                     str(Path(".claude") / "gogogo" / "notify.env")], capture_output=True)
        with mock.patch("subprocess.run", side_effect=FileNotFoundError("git")):
            self.assertFalse(notify._ignored(self.tmp))

    def test_help_names_the_repo_option(self):
        for argv, pattern in ((["--help"], r"init\s+create "),
                              (["init", "--help"], r"--repo\s+the repo's git-ignored <root>/"),
                              (["chat-id", "--help"], r"--repo\s+the repo's git-ignored <root>/")):
            out = io.StringIO()
            with redirect_stdout(out), mock.patch.dict(os.environ, {"COLUMNS": "400"}), \
                    self.assertRaises(SystemExit):
                notify.main(argv)
            self.assertRegex(out.getvalue(), pattern, argv)


LINK7 = '<a href="https://github.com/o/issues/issues/7">#7</a>'
RENDERED = {
    "run_started": ('S\n▶️ <b>code</b> auto-dev: run started on box, 3 issues in "Dev Ready"',
                    'S\n▶️ code auto-dev: run started on box, 3 issues in "Dev Ready"'),
    "issue_skipped": (f"🆘 <b>code</b> {LINK7} skipped → Human!Help!: lint\nT", "🆘 code #7 skipped → Human!Help!: lint\nT"),
    "issue_started": (f"🟡 <b>code</b> {LINK7} started\nFix it", "🟡 code #7 started\nFix it"),
    "issue_merged": (f"🟢 <b>code</b> {LINK7} merged (abc1234) → Released\nFix it",
                     "🟢 code #7 merged (abc1234) → Released\nFix it"),
    "needs_you": (f"🆘 <b>code</b> {LINK7} needs you → Human!Help!: decide\nFix it",
                  "🆘 code #7 needs you → Human!Help!: decide\nFix it"),
    "run_stopped": ("🆘 <b>code</b> auto-dev: run stopped, it needs you: sign in\nAnswer on box, in session s-1",
                    "🆘 code auto-dev: run stopped, it needs you: sign in\nAnswer on box, in session s-1"),
    "run_closed": ("S\n🏁 <b>code</b> auto-dev: run closed: 2 merged, 1 need you, 0 skipped",
                   "S\n🏁 code auto-dev: run closed: 2 merged, 1 need you, 0 skipped"),
    "deployed": (f"🚀 <b>code</b> deployed deploy-9 to production\n• {LINK7} Fix it\n"
                 '• <a href="https://github.com/x/other/issues/8">x/other#8</a>\n… and 4 more\n'
                 "+ 2 commit(s) with no linked issue",
                 "🚀 code deployed deploy-9 to production\n• #7 Fix it\n• x/other#8\n… and 4 more\n"
                 "+ 2 commit(s) with no linked issue"),
    "connected": ("✅ <b>code</b> is connected on box for every repo on this machine. auto-dev runs there will report "
                  "here: when a run starts and ends, and when each issue starts, is skipped, merges or needs you.",
                  "✅ code is connected on box for every repo on this machine. auto-dev runs there will report "
                  "here: when a run starts and ends, and when each issue starts, is skipped, merges or needs you."),
}
NO_SESSION = ("🆘 <b>code</b> auto-dev: run stopped, it needs you: sign in\nAnswer on box, in the run's session",
              "🆘 code auto-dev: run stopped, it needs you: sign in\nAnswer on box, in the run's session")
MORE = {
    "skipped, no column or title": ({"event": "issue_skipped", "issue": 7, "reason": "lint"},
                                    (f"⛔ <b>code</b> {LINK7} skipped: lint", "⛔ code #7 skipped: lint")),
    "run stopped, no session": ({"event": "run_stopped", "host": "box", "reason": "sign in"}, NO_SESSION),
    "run stopped, empty session": ({"event": "run_stopped", "host": "box", "session": "", "reason": "sign in"},
                                   NO_SESSION),
    "deployed, unavailable": ({"event": "deployed", "tag": "deploy-9", "unavailable": True},
                              ("🚀 <b>code</b> deployed deploy-9 (issue list unavailable)",
                               "🚀 code deployed deploy-9 (issue list unavailable)")),
    "deployed, first": ({"event": "deployed", "tag": "deploy-9", "environment": "production", "first": True},
                        ("🚀 <b>code</b> deployed deploy-9 to production\n… nothing to compare with",
                         "🚀 code deployed deploy-9 to production\n… nothing to compare with")),
    "deployed, one more": ({"event": "deployed", "tag": "deploy-9", "environment": "production", "issues": [],
                            "more": 1, "unlinked_commits": 1},
                           ("🚀 <b>code</b> deployed deploy-9 to production\n… and 1 more\n+ 1 commit(s) with no linked issue",
                            "🚀 code deployed deploy-9 to production\n… and 1 more\n+ 1 commit(s) with no linked issue")),
    "deployed, none more": ({"event": "deployed", "tag": "deploy-9", "environment": "production", "issues": [],
                             "more": 0, "unlinked_commits": 0},
                            ("🚀 <b>code</b> deployed deploy-9 to production", "🚀 code deployed deploy-9 to production")),
}


class Exact(Case):
    """Mutation run 1's survivors on the #157 merge: each event's text, its checks, and the board read."""

    def settings(self, text=None):
        return notify.profile_check.split_profile(text or EVENT_PROFILE.format(notify=""))[0]

    def test_every_event_renders_exactly(self):
        for name, expected in RENDERED.items():
            summary = "S" if name in ("run_started", "run_closed") else None
            self.assertEqual(notify.render(EVENTS[name], self.settings(), summary), expected, name)
        for label, (event, expected) in MORE.items():
            self.assertEqual(notify.render(event, self.settings(), None), expected, label)
        self.assertEqual(notify.render(EVENTS["issue_merged"], self.settings(), "S"), RENDERED["issue_merged"],
                         "only run_started and run_closed carry the summary")

    def test_the_issue_line_escapes_its_column_and_reason(self):
        event = {**EVENTS["needs_you"], "column": "A&B", "reason": "x < y"}
        html, plain = notify.render(event, self.settings(), None)
        self.assertEqual(html.splitlines()[0], f"⛔ <b>code</b> {LINK7} needs you → A&amp;B: x &lt; y")
        self.assertEqual(plain.splitlines()[0], "⛔ code #7 needs you → A&B: x < y")

    def test_a_stopped_run_escapes_its_host_session_and_reason(self):
        """Guards a stop's message Telegram refuses as bad HTML (gogogo#403 case 3)."""
        event = {"event": "run_stopped", "host": "h<1>", "session": "s&1", "reason": "a <b> & c"}
        html, plain = notify.render(notify.parse_event(json.dumps(event)), self.settings(), None)
        self.assertEqual(html, "🆘 <b>code</b> auto-dev: run stopped, it needs you: a &lt;b&gt; &amp; c\n"
                               "Answer on h&lt;1&gt;, in session s&amp;1")
        self.assertEqual(plain, "🆘 code auto-dev: run stopped, it needs you: a <b> & c\nAnswer on h<1>, in session s&1")

    def test_every_valid_event_parses(self):
        for event in [*EVENTS.values(), *(e for e, _ in MORE.values())]:
            self.assertEqual(notify.parse_event(json.dumps(event)), event)

    def test_each_missing_or_mistyped_field_is_named(self):
        optional = {"issue_skipped": {"title", "column"}, "run_stopped": {"session"}}
        takes = {
            "run_started": "host (str), count (int), queue (str)",
            "issue_skipped": "issue (int), reason (str), title (str, optional), column (str, optional)",
            "issue_started": "issue (int), title (str)",
            "issue_merged": "issue (int), title (str), sha (str), column (str)",
            "needs_you": "issue (int), title (str), reason (str), column (str)",
            "run_stopped": "host (str), session (str, optional), reason (str)",
            "run_closed": "merged (int), need_you (int), skipped (int)",
            "deployed": "tag (str), environment (str), issues (list), more (int), unlinked_commits (int)",
            "connected": "host (str), scope (str)",
        }
        self.assertEqual(set(takes), set(EVENTS))
        for name, event in EVENTS.items():
            for field in [k for k in event if k != "event"]:
                if field in optional.get(name, ()):
                    continue
                with self.assertRaises(notify.UsageError) as raised:
                    notify.parse_event(json.dumps({k: v for k, v in event.items() if k != field}))
                self.assertEqual(str(raised.exception), f"{name}: missing {field}. {name} takes {takes[name]}")
        with self.assertRaises(notify.UsageError) as raised:
            notify.parse_event(json.dumps({"event": "issue_skipped", "issue": 7, "reason": "r", "column": 5}))
        self.assertEqual(str(raised.exception), "issue_skipped: column must be str. issue_skipped takes issue (int), "
                         "reason (str), title (str, optional), column (str, optional)",
                         "a missing optional field does not end the checks")
        with self.assertRaises(notify.UsageError) as raised:
            notify.parse_event(json.dumps({"event": "deployed", "tag": "t", "first": True}))
        self.assertEqual(str(raised.exception), "deployed: missing environment. deployed takes tag (str), environment (str)")

    def test_every_problem_is_named_at_once(self):
        with self.assertRaises(notify.UsageError) as raised:
            notify.parse_event(json.dumps({"event": "run_closed", "merged": 1, "need_you": [41, 44]}))
        self.assertEqual(str(raised.exception), "run_closed: need_you must be int; missing skipped. "
                         "run_closed takes merged (int), need_you (int), skipped (int)")
        with self.assertRaises(notify.UsageError) as raised:
            notify.parse_event(json.dumps({"event": "issue_merged"}))
        self.assertTrue(str(raised.exception).startswith(
            "issue_merged: missing issue; missing title; missing sha; missing column. issue_merged takes "),
            str(raised.exception))

    def test_a_bool_is_not_an_int_in_the_list(self):
        with self.assertRaises(notify.UsageError) as raised:
            notify.parse_event(json.dumps({"event": "run_closed", "merged": True, "need_you": 0, "skipped": "0"}))
        self.assertEqual(str(raised.exception), "run_closed: merged must be int; skipped must be int. "
                         "run_closed takes merged (int), need_you (int), skipped (int)")

    def test_deployed_issues_are_each_checked(self):
        base = {"event": "deployed", "tag": "t", "environment": "e", "more": 0, "unlinked_commits": 0}
        for issues in ([1], [{"issue": 1, "title": None}], [{"repo": "o/r", "title": None}],
                       [{"repo": "o/r", "issue": "1", "title": None}], [{"repo": "o/r", "issue": 1, "title": 3}]):
            with self.assertRaises(notify.UsageError) as raised:
                notify.parse_event(json.dumps({**base, "issues": issues}))
            self.assertEqual(str(raised.exception), "deployed: each issue needs repo, issue and a title or null", issues)
        self.assertEqual(notify.parse_event(json.dumps({**base, "issues": [{"repo": "o/r", "issue": 1}]}))["issues"],
                         [{"repo": "o/r", "issue": 1}], "a title left out is a null title")

    def test_the_usage_messages(self):
        for raw, message in (("nope", "the event is not JSON: "), ("[1]", "the event must be a JSON object"),
                             ('{"event": "x"}', "unknown event 'x' (known: " + ", ".join(notify.EVENTS) + ")")):
            with self.assertRaises(notify.UsageError) as raised:
                notify.parse_event(raw)
            self.assertTrue(str(raised.exception).startswith(message), str(raised.exception))

    def test_the_board_read_is_one_exact_call(self):
        seen = []

        def run(cmd, **kw):
            seen.append((cmd, kw))
            return subprocess.CompletedProcess(cmd, 0, json.dumps([{"status": "Dev Ready"}]), "")

        with mock.patch.object(notify.subprocess, "run", side_effect=run):
            line = notify.board_summary("x/.agents/dev-process.md", self.settings())
        self.assertEqual(line, "🔵 1 ready · 🟡 0 in progress · 🆘 0 need you")
        self.assertEqual(notify.TRACKER, notify.HERE / "tracker.py")
        self.assertTrue(notify.TRACKER.is_file())
        (cmd, kw), = seen
        self.assertEqual(cmd, [sys.executable, str(notify.TRACKER), "--profile",
                               str(Path("x/.agents/dev-process.md").resolve()), "list", "--open-only",
                               "--issues-only", "--json"])
        self.assertEqual(kw, {"capture_output": True, "text": True, "timeout": 120, "cwd": notify.HERE})

    def test_a_board_it_cannot_count_is_said(self):
        bare = EVENT_PROFILE.format(notify="").replace('queue = "Dev Ready"\n', "").replace(
            'columns = { in_progress = "In progress", needs_human = "Human!Help!" }\n', "")
        for stdout, settings in (("[]", self.settings(bare)), ("not json", self.settings())):
            with mock.patch.object(notify.subprocess, "run",
                                   return_value=subprocess.CompletedProcess([], 0, stdout, "")):
                self.assertEqual(notify.board_summary("p", settings), "board: could not be read", stdout)


if __name__ == "__main__":
    unittest.main()
