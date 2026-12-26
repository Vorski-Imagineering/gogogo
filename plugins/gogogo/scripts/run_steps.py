"""Read a run's step times from the session files Claude Code keeps (gogogo#390).

`run_log.py` imports this; it has no command line of its own. Claude Code writes
a timestamped line for every tool call and every result, in
`<config>/projects/<folder>/<session>.jsonl` and, for each subagent, in
`<session>/subagents/`. `read_steps` turns those lines into steps: test runs,
reviews, spec checks, gates, pushes, CI waits, merges and card moves.

The entry format is internal to Claude Code and can change in any release, so a
read says why it found nothing (`reason`) and never reports that as "nothing
happened". What it returns holds phase names, issue numbers and times only: no
command, path, prompt or description.
"""
import datetime
import glob
import json
import re
from collections import Counter
from pathlib import Path

PHASES = ["suite_full", "suite_focused", "merge", "gates", "ci", "push", "spec_check", "verify",
          "card_move", "review"]
NO_SESSION = "no session recorded"
NOT_FOUND = "session files not found"
NO_STEPS_YET = "no steps yet"
IDLE_SECONDS = 30 * 60
UNFINISHED_SECONDS = 10 * 60
SESSION_ID = re.compile(r"^[\w-]+$")

WORKTREE_OR_BRANCH = re.compile(r"-wt-(\d+)\b|\bfix/(\d+)-")
BRANCH = re.compile(r"fix/(\d+)-")
NAMED = re.compile(r"#(\d+)\b")
NOTIFICATION = re.compile(r"<task-notification>.*?</task-notification>", re.S)
NOTIFIED_ID = re.compile(r"<tool-use-id>([\w-]+)</tool-use-id>")

HEREDOC = re.compile(r"(?<!<)<<-?[ \t]*(['\"]?)([A-Za-z_]\w*)\1([^\n]*)(?=\n)"
                     r"(?:.*?\n[ \t]*\2[ \t]*(?=\n|\)|$)|.*)", re.S)
# One `&` that ends a command: not `&&`, `|&`, `2>&1` or `&>file`.
AMPERSAND = r"(?<![&|<>])&(?![&>])"
SPLIT = re.compile(rf"\n|;|&&|\|\||\|&?|{AMPERSAND}|[()]")
DETACHED = re.compile(rf"{AMPERSAND}|(?<![\w./-])(?:nohup|setsid)(?![\w./-])")
LEADING = re.compile(r"(?:[A-Za-z_]\w*=\S*|nohup|env|exec|setsid(?:\s+-\S+)*|time(?:\s+-p)?"
                     r"|nice(?:\s+(?:-n\s*-?\d+|-\d+|--adjustment=-?\d+))?|(?:sh|bash)\s+-\w*c"
                     r"|timeout(?:\s+(?:-[ks]\s+\S+|-\S+))*\s+\d[\d.]*[smhd]?)(?:\s+|$)")
COMMENT_LINE = re.compile(r"""(?m)^[ \t]*#[^'"\n]*$""")  # one with a quote may end a quoted text
COMMENT = re.compile(r"(?:^|\s)#.*")
MESSAGE = re.compile(r"""(?<!\S)(-a?m|--message|--title|--body)[ \t=]*("(?:[^"\\]|\\.)*"|'[^']*')""", re.S)
PLACEHOLDER = re.compile(r"\S*<(?!\s)[^<>\n]*(?<!\s)>\S*")
REDIRECTION = re.compile(r"(?:(?<!\S)\d+|&)?(?:>>?|<)&?\s*\S*")


def parse_time(text):
    when = datetime.datetime.fromisoformat(text.replace("Z", "+00:00"))
    if when.tzinfo is None:
        when = when.replace(tzinfo=datetime.timezone.utc)
    return when.astimezone(datetime.timezone.utc)


def line_time(record):
    """The line's own time, or None when it has none that can be read."""
    try:
        return parse_time(record["timestamp"])
    except (KeyError, AttributeError, ValueError):
        return None


def iso(when):
    return when and when.strftime("%Y-%m-%dT%H:%M:%S.") + f"{when.microsecond // 1000:03d}Z"


def union(spans):
    """Seconds covered by the (start, end) spans, overlaps counted once."""
    total, reached = 0.0, None
    for start, end in sorted(spans):
        if reached is None or start > reached:
            reached = start
        if end > reached:
            total += (end - reached).total_seconds()
            reached = end
    return total


# ---- which command is which step ----

def strip_leading(text):
    text = text.strip()
    while match := LEADING.match(text):
        text = text[match.end():]
    return text


def plain(command):
    """The command without heredoc bodies, line continuations, comment lines and quote characters.

    A quoted message becomes one word, so nothing in it splits or detaches the command.
    """
    text = HEREDOC.sub(lambda m: m[3], command.replace("\\\n", " "))
    text = MESSAGE.sub(lambda m: f"{m[1]} " + re.sub(r"\W+", "_", m[2][1:-1]), text)
    return re.sub(r"['\"]", "", COMMENT_LINE.sub("", text))


def segments(text):
    """The words of each shell segment, without what only wraps or redirects it."""
    for part in SPLIT.split(text):
        words = REDIRECTION.sub(" ", COMMENT.sub("", strip_leading(part))).split()
        if words:
            yield words


def setting_words(text):
    return strip_leading(re.sub(r"['\"]", "", text)).split() if isinstance(text, str) else []


def core(words):
    """The words that say what a command is: no options, numbers or `auto`."""
    return [w for w in words if not (w.startswith("-") or w.isdigit() or w == "auto")]


def lane_parts(setting):
    """The core words of each command a lane's `run` or `focused` is made of.

    A command of one word keeps its `--test`: `node` alone would match every script.
    """
    text = plain(PLACEHOLDER.sub("", setting)) if isinstance(setting, str) else ""
    parts = [(s, core(s)) for s in segments(text) if s[0] != "cd"]
    return [words + ["--test"] if len(words) == 1 and "--test" in s else words for s, words in parts if words]


def matches(part, words):
    """Whether the `words` start as the part does and hold all its words in order."""
    rest = iter(words)
    return part[:1] == words[:1] and all(word in rest for word in part)


def script(words):
    """The words from the script a command runs, by file name, whatever runs it and wherever it is."""
    if len(words) > 1 and words[0] in ("python3", "sh", "bash"):
        words = words[1:]
    return [words[0].rsplit("/", 1)[-1], *words[1:]] if words else [None]


class Rules:
    """The repo's own commands, from its profile."""

    def __init__(self, settings):
        self.lanes = [(lane_parts(lane.get("run")), lane_parts(lane.get("focused")))
                      for lane in settings.get("lanes") or []]
        always = (settings.get("gates") or {}).get("always") or []
        self.gates = [words for words in map(setting_words, always) if words]
        self.merge = script(setting_words((settings.get("integration") or {}).get("command")))[0]
        tool = (settings.get("tracker") or {}).get("tool")
        self.trackers = {"tracker.py"} | ({script(setting_words(tool))[0]} if tool != "shared" else set())

    def suite(self, commands):
        """`suite_full` when the call runs every part of a lane's `run` whole, else whether it runs any part."""
        for run, _ in self.lanes:
            if run and all(any(matches(part, c) and set(core(c)) <= set(part) for c in commands) for part in run):
                return "suite_full"
        parts = [part for lane in self.lanes for own in lane for part in own]
        return "suite_focused" if any(matches(part, c) for part in parts for c in commands) else None

    def phase(self, text):
        """The phase of a command already made `plain`; None when it is no step."""
        parts = list(segments(text))
        if suite := self.suite(parts):
            return suite
        scripts = [script(words) for words in parts]
        names = {words[0] for words in scripts}
        starts = [words[:3] for words in parts]
        if ["gh", "pr", "merge"] in starts or (self.merge and self.merge in names):
            return "merge"
        if "merge_ready.py" in names or any(w[:len(gate)] == gate for w in parts for gate in self.gates):
            return "gates"
        if ["gh", "pr", "checks"] in starts or ["gh", "run", "watch"] in starts:
            return "ci"
        if any(w[:2] == ["git", "push"] or (w[:2] == ["git", "-C"] and w[3:4] == ["push"]) for w in parts):
            return "push"
        if "spec_check.py" in names:
            return "spec_check"
        if "test_guard.py" in names:
            return "verify"
        if any(w[0] in self.trackers and w[1:2] == ["move"] for w in scripts):
            return "card_move"
        return None


# ---- which issue a line belongs to ----

def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, (list, dict)):
        for item in value.values() if isinstance(value, dict) else value:
            yield from strings(item)


def issue_in(text):
    """The issue most often named by a worktree folder or a branch in the text."""
    found = Counter(int(a or b) for a, b in WORKTREE_OR_BRANCH.findall(text))
    return found.most_common(1)[0][0] if found else None


def blocks(record):
    """The content blocks of a message line; a plain text is one text block."""
    message = record.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


class Reader:
    def __init__(self, since, until, settings, now):
        self.since, self.until, self.now = since, until, now
        self.rules = Rules(settings)
        self.calls = {}       # tool call id -> its issue, and its step when it is one
        self.notified = {}    # tool call id -> when a background command's end was told
        self.steps, self.seen = [], {}
        self.versions, self.unread, self.lines = set(), 0, 0
        self.timed, self.found = False, False  # a tool call with a time, and one in the window
        self.last_seen = None

    def inside(self, when):
        return self.since <= when and (self.until is None or when <= self.until)

    def saw(self, issue, when):
        if issue is not None and self.inside(when):
            self.seen.setdefault(issue, set()).add(when)

    def read_file(self, path, main):
        meta = {} if main else read_meta(path)
        description = meta.get("description") if isinstance(meta.get("description"), str) else ""
        review = meta.get("name") == "code-review"
        intro, named, branch_first, last, first_time, last_time = None, None, None, None, None, None
        with open(path, encoding="utf-8", errors="replace") as handle:
            for raw in handle:
                if not raw.strip():
                    continue
                self.lines += 1
                try:
                    record = json.loads(raw)
                except ValueError:
                    record = None
                if not isinstance(record, dict):
                    self.unread += 1
                    continue
                if isinstance(record.get("version"), str):
                    self.versions.add(record["version"])
                review = review or str(record.get("attributionSkill")).endswith("code-review")
                when = line_time(record)
                if when is None:
                    continue
                if "<task-notification>" in raw:
                    for block in NOTIFICATION.findall(raw):
                        for call in NOTIFIED_ID.findall(block):
                            self.notified[call] = min(when, self.notified.get(call, when))
                if self.inside(when):
                    self.last_seen = max(when, self.last_seen or when)
                first_time, last_time = min(when, first_time or when), max(when, last_time or when)
                content = blocks(record)
                if not main and intro is None and content:
                    intro = "\n".join([description, *(b["text"] for b in content if isinstance(b.get("text"), str))])
                    numbers = set(NAMED.findall(intro))
                    named = int(numbers.pop()) if len(numbers) == 1 else None
                match = BRANCH.match(str(record.get("gitBranch")))
                branch = int(match[1]) if match else None
                branch_first = branch_first or branch
                last = branch or last
                issue = branch or (None if main else last or named)
                for block in content:
                    if block.get("type") == "tool_use":
                        own = issue_in("\n".join(strings(block.get("input")))) or branch
                        last = own or last
                        issue = own or (None if main else last or named)
                        self.call(block, when, issue)
                    elif block.get("type") == "tool_result":
                        issue = self.result(block, record, when) or issue
                self.saw(issue, when)
        checker = "spec check" in description.lower()
        if first_time and not main and (review or checker):
            running = meta.get("finished") is not True and (self.now - last_time).total_seconds() < UNFINISHED_SECONDS
            self.steps.append({"phase": "review" if review else "spec_check",
                               "issue": issue_in(intro or "") or branch_first or last or named,
                               "start": first_time, "end": None if running else last_time, "background": False})

    def call(self, block, when, issue):
        self.timed, self.found = True, self.found or self.inside(when)
        call = block.get("id")
        # A forked subagent's file repeats its parent's lines: the first copy is the call.
        if not isinstance(call, str) or call in self.calls:
            return
        step, data = None, block.get("input")
        if block.get("name") == "Bash" and isinstance(data, dict) and isinstance(data.get("command"), str):
            text = plain(data["command"])
            phase = self.rules.phase(text)
            if phase:
                step = {"phase": phase, "issue": issue, "start": when, "end": None, "background": False}
                if DETACHED.search(text):
                    step["detached"] = True
                self.steps.append(step)
        self.calls[call] = {"issue": issue, "step": step, "ended": False}

    def result(self, block, record, when):
        call = self.calls.get(block.get("tool_use_id"))
        if call is None:
            return None
        step, result = call["step"], record.get("toolUseResult")
        if step and not call["ended"]:
            call["ended"] = True
            if isinstance(result, dict) and result.get("backgroundTaskId"):
                step.update(background=True, call=block["tool_use_id"])
                step.pop("detached", None)
            elif "detached" not in step:
                step["end"] = when
        return call["issue"]

    def finish(self):
        for step in self.steps:
            call = step.pop("call", None)
            if call:
                step["end"] = self.notified.get(call)
        self.steps = sorted((s for s in self.steps if self.inside(s["start"])), key=lambda s: s["start"])
        issues = {}
        for step in self.steps:
            if step["issue"] is not None:
                self.seen.setdefault(step["issue"], set()).update(t for t in (step["start"], step["end"]) if t)
        for issue, times in sorted(self.seen.items()):
            spans = [(s["start"], s["end"]) for s in self.steps if s["issue"] == issue and s["end"]]
            times = sorted(times)
            idle = sum((b - a).total_seconds() for a, b in zip(times, times[1:])
                       if (b - a).total_seconds() > IDLE_SECONDS
                       and not any(start < b and end > a for start, end in spans))
            issues[str(issue)] = {"first": iso(times[0]), "last": iso(times[-1]), "idle": int(idle)}
        steps = [{**s, "start": iso(s["start"]), "end": iso(s["end"])} for s in self.steps]
        return steps, issues


def read_meta(path):
    try:
        meta = json.loads(Path(path).with_suffix(".meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return meta if isinstance(meta, dict) else {}


def newest_time(path):
    """The latest time among the file's lines, or the earliest possible one when none can be read."""
    newest = datetime.datetime.min.replace(tzinfo=datetime.timezone.utc)
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            for raw in handle:
                try:
                    record = json.loads(raw)
                except ValueError:
                    continue
                if isinstance(record, dict):
                    newest = max(newest, line_time(record) or newest)
    except OSError:  # the other copy may open
        pass
    return newest


def session_files(sessions, config_dir):
    """(path, is the session's own file) for each file of the sessions, their own files first.

    Of a session's copies in two project folders, the one with the newest entry is read.
    """
    own, agents = [], []
    for session in sessions:
        copies = sorted(glob.glob(f"{glob.escape(str(config_dir))}/projects/*/{glob.escape(session)}.jsonl"))
        if len(copies) > 1:
            copies = [max(copies, key=newest_time)]  # the first by path of those that end together
        for path in copies:
            own.append((path, True))
            agents += [(p, False) for p in sorted(glob.glob(f"{glob.escape(path[:-len('.jsonl')])}/subagents/**/*.jsonl",
                                                            recursive=True))]
    return own + agents


def outcome(reason, **found):
    return {"transcripts": 0, "unread_lines": 0, "versions": [], "reason": reason, "last_seen": None,
            "steps": [], "issues": {}, **found}


def read_steps(sessions, since, until, profile_settings, config_dir, now):
    """The steps of the sessions that started in [since, until]; `until` None means still going."""
    try:
        if not sessions:
            return outcome(NO_SESSION)
        files = session_files(sessions, config_dir)
        if not files:
            return outcome(NOT_FOUND)
        reader = Reader(since, until, profile_settings, now)
        for path, main in files:
            reader.read_file(path, main)
        steps, issues = reader.finish()
        versions = sorted(reader.versions)
        reason = None
        if not reader.found and reader.timed:
            reason = NO_STEPS_YET
        elif not reader.found:
            reason = (f"session files not understood (Claude Code {', '.join(versions) or 'version unknown'})"
                      if reader.lines else NOT_FOUND)
        return outcome(reason, transcripts=len(files), unread_lines=reader.unread, versions=versions,
                       last_seen=iso(reader.last_seen), steps=steps, issues=issues)
    except Exception as exc:  # the log never stops a run, whatever a new format holds
        return outcome(f"could not read: {type(exc).__name__}")
