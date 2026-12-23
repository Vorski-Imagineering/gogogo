#!/usr/bin/env python3
"""A timed log of a run, and readers that say where its time went (gogogo#360, #390).

    run_log.py start [--kind auto-dev|dev] [--queue NAME] [--count K]
    run_log.py mark  --run ID --issue N --event merged|stopped|skipped [--sha SHA]
    run_log.py close --run ID
    run_log.py now     [--run ID] [--json]
    run_log.py summary [--run ID [--session ID] | --last K] [--json]

Every command also takes `--at <ISO UTC time>` (absent means now) and `--dir
<folder>` (absent means the current folder).

A run logs its start, each issue's outcome and its end, one JSON line each, in
`<git-common-dir>/gogogo/runs/<run id>.jsonl`, shared by every worktree of the
repo and never committed. Each write is one `os.write` on a file opened
`O_APPEND`, so two writers never split a line. Only the fields named above and
the session id are written: no title, path or comment.

No step is logged. `close`, `now`, `summary` and the next `start` read the steps
from the session files Claude Code keeps (`run_steps.py`). `close` and `summary`
keep what they read in `<run id>.steps.json` beside the log, because Claude Code
deletes its files after a while; `start` does the same for the newest earlier
run when nothing closed it.

`start` prints the run id. The writers exit 0 when a write fails (`run_log: not
written: <reason>` on stderr) or the steps cannot be read (`run_log: steps not
read: <reason>`), so the log never stops a run, and 2 for a bad argument.

`now` prints the newest run (or `--run`): what it is doing and since when.
`summary` prints seconds per phase per issue, and the full test suites: how many,
how many of them were timed, their median when enough were, and how many per
merged issue; `--session` names the session of a log that does not record its own.
Both exit 3 with nothing to show (`no run log here`, `no timed steps`).
"""
import argparse
import datetime
import json
import os
import re
import secrets
import statistics
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_steps  # noqa: E402
from run_steps import parse_time  # noqa: E402

EVENTS = ["merged", "stopped", "skipped"]
STALE_SECONDS = 30 * 60
RUN_ID = re.compile(r"^\d{8}T\d{6}Z-[0-9a-f]{4}$")


def iso(when):
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def at_arg(text):
    try:
        return parse_time(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not an ISO time: {text}")


def run_arg(text):
    if not RUN_ID.match(text):
        raise argparse.ArgumentTypeError(f"not a run id: {text}")
    return text


def session_arg(text):
    if not run_steps.SESSION_ID.match(text):
        raise argparse.ArgumentTypeError(f"not a session id: {text}")
    return text


def runs_dir(folder):
    out = subprocess.run(["git", "-C", folder or ".", "rev-parse", "--git-common-dir"],
                         capture_output=True, text=True)
    if out.returncode != 0 or not out.stdout.strip():
        raise OSError("not a git repository")
    return (Path(folder or ".") / out.stdout.strip()).resolve() / "gogogo" / "runs"


def append(args, run, record, create=False):
    """Write one line to the run's file; None when written, else the reason it was not."""
    session = os.environ.get("CLAUDE_CODE_SESSION_ID") or ""
    record = {"v": 1, "t": iso(clock(args)), "run": run, **{k: v for k, v in record.items() if v is not None},
              **({"session": session} if run_steps.SESSION_ID.match(session) else {})}
    try:
        folder = runs_dir(args.dir)
        flags = os.O_WRONLY | os.O_APPEND | (os.O_CREAT | os.O_EXCL if create else 0)
        if create:
            folder.mkdir(parents=True, exist_ok=True)
        fd = os.open(folder / f"{run}.jsonl", flags, 0o644)
        try:
            os.write(fd, (json.dumps(record, separators=(",", ":")) + "\n").encode())
        finally:
            os.close(fd)
    except OSError as exc:
        return exc.strerror or str(exc)
    return None


def report(reason):
    if reason:
        print(f"run_log: not written: {reason}", file=sys.stderr)


def read_run(path):
    """The log's lines that can be read, without the steps older logs hold; [] when the file cannot be."""
    lines = []
    try:
        text = path.read_text(errors="replace")
    except OSError:
        return []
    for row in text.splitlines():
        try:
            line = json.loads(row)
        except ValueError:
            continue
        if isinstance(line, dict) and "t" in line and line.get("ev") not in ("begin", "end"):
            lines.append(line)
    return lines


def log_files(args):
    try:
        return sorted(runs_dir(args.dir).glob("*.jsonl"))
    except OSError:
        return []


def clock(args):
    return args.at or datetime.datetime.now(datetime.timezone.utc)


def hms(seconds):
    seconds = int(seconds)
    return f"{seconds // 3600}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def secs(a, b):
    return int((parse_time(b) - parse_time(a)).total_seconds())


def marks(lines):
    return {e: sum(1 for x in lines if x.get("ev") == "mark" and x.get("event") == e) for e in EVENTS}


def run_end(lines):
    """When the run last closed; None when nothing closed it."""
    return next((x["t"] for x in reversed(lines) if x.get("ev") == "run_end"), None)


# ---- a run's steps ----

def profile_settings(folder):
    """The repo's profile settings; {} when there is none to read, so its own commands are not known."""
    try:
        import profile_check
        text = profile_check.find_profile(folder).read_text(encoding="utf-8")
        return profile_check.split_profile(text)[0]
    except Exception:  # no profile, or a Python without tomllib: the log never stops a run
        return {}


def window(path, lines, extra=None):
    """(sessions, since, until) of a run; `until` None while nothing has ended it."""
    sessions = {x["session"] for x in lines if x.get("session")} | ({extra} if extra else set())
    since, until = lines[0]["t"], run_end(lines)
    if until is None:
        others = [x for f in path.parent.glob("*.jsonl") if f != path for x in read_run(f)]
        until = min((x["t"] for x in others if x.get("ev") == "run_start" and x.get("session") in sessions
                     and x["t"] > since), default=None)
    return sorted(sessions), parse_time(since), until and parse_time(until)


def steps_path(path):
    return path.with_suffix(".steps.json")


def kept_steps(path):
    try:
        kept = json.loads(steps_path(path).read_text())
    except (OSError, ValueError):
        return None
    return kept if isinstance(kept, dict) and isinstance(kept.get("steps"), list) else None


def read_run_steps(args, path, lines, keep=False, complete=False):
    """What `run_steps` read for the run; with `keep`, written beside the log when it could be read.

    The kept file stands when a new read fails, or finds fewer session files than it did.
    """
    config = os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude"
    result = run_steps.read_steps(*window(path, lines, getattr(args, "session", None)),
                                  profile_settings(args.dir), config, clock(args))
    kept = kept_steps(path)
    if kept and result["reason"] is None and kept["transcripts"] > result["transcripts"]:
        return kept
    if kept and result["reason"] in (run_steps.NO_SESSION, run_steps.NOT_FOUND, run_steps.NO_STEPS_YET):
        return kept
    if keep and result["reason"] is None:
        record = {"v": 1, "run": path.stem, "complete": complete or bool(kept and kept.get("complete")), **result}
        temporary = path.with_suffix(f".{os.getpid()}.tmp")
        try:
            temporary.write_text(json.dumps(record, separators=(",", ":")) + "\n")
            os.replace(temporary, steps_path(path))
        except OSError as exc:
            report(exc.strerror or str(exc))
    return result


def steps_line(result):
    if result["reason"]:
        return f"steps not read: {result['reason']}"
    steps = result["steps"]
    issues = {s["issue"] for s in steps if s["issue"] is not None}
    return f"{len(steps)} steps read for {len(issues)} issues, {no_end(steps)} without an end"


def no_end(steps):
    return sum(1 for s in steps if s["end"] is None)


# ---- the commands ----

def cmd_start(args):
    run = f"{clock(args).strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(2)}"
    report(append(args, run, {"ev": "run_start", "kind": args.kind, "queue": args.queue,
                              "count": args.count}, create=True))
    print(run, flush=True)
    earlier = [f for f in log_files(args) if f.stem < run]
    lines = read_run(earlier[-1]) if earlier else []
    if lines and run_end(lines) is None and not (kept_steps(earlier[-1]) or {}).get("complete"):
        result = read_run_steps(args, earlier[-1], lines, keep=True, complete=True)
        print(f"run_log: run {earlier[-1].stem} was never closed: {steps_line(result)}", file=sys.stderr)
    return 0


def cmd_mark(args):
    report(append(args, args.run, {"ev": "mark", "issue": args.issue, "event": args.event,
                                   "sha": args.sha}))
    return 0


def named_run(args):
    """(path, lines) of the named run, else the newest; None when there is none."""
    for path in reversed(log_files(args)):
        if args.run in (None, path.stem):
            lines = read_run(path)
            return (path, lines) if lines else None
    return None


def cmd_close(args):
    picked = named_run(args)
    report(append(args, args.run, {"ev": "run_end", **marks(picked[1] if picked else [])}))
    picked = named_run(args)
    result = (read_run_steps(args, *picked, keep=True, complete=True) if picked
              else run_steps.outcome(run_steps.NO_SESSION))
    print(f"run_log: {steps_line(result)}")
    return 0


def open_steps(steps, now):
    """The steps without an end; a detached or background one only until its issue's next step."""
    out = []
    for step in steps:
        detached = bool(step.get("detached"))
        later = any(s["issue"] == step["issue"] and s["start"] > step["start"] for s in steps)
        if step["end"] is None and not ((detached or step["background"]) and later):
            since = parse_time(step["start"])
            out.append({"phase": step["phase"], "issue": step["issue"], "since": iso(since),
                        "seconds": int((now - since).total_seconds()), "detached": detached})
    return out


def cmd_now(args):
    picked = named_run(args)
    if not picked:
        print("no run log here")
        return 3
    path, lines = picked
    now, first = clock(args), lines[0]
    ended = run_end(lines) is not None
    result = run_steps.outcome(None) if ended else read_run_steps(args, path, lines)
    steps = result["steps"]
    last = parse_time(result["last_seen"] or lines[-1]["t"])
    idle = max(0, int((now - last).total_seconds()))
    out = {"run": first["run"], "kind": first.get("kind"), "started": first["t"],
           "elapsed": int((now - parse_time(first["t"])).total_seconds()), **marks(lines),
           "issue": steps[-1]["issue"] if steps else None, "open": open_steps(steps, now),
           "steps_unread": result["reason"], "idle": idle, "ended": ended,
           "may_have_stopped": not ended and idle >= STALE_SECONDS}
    if args.json:
        print(json.dumps(out))
        return 0
    print(f"run {out['run']} ({out['kind'] or 'unknown'}) started {out['started']}, elapsed {hms(out['elapsed'])}")
    print(f"merged {out['merged']}, stopped {out['stopped']}, skipped {out['skipped']}")
    print(f"issue: {out['issue']}")
    for step in out["open"]:
        print(f"step: {step['phase']} issue {step['issue']} since {step['since']} ({hms(step['seconds'])})"
              + (", end unknown" if step["detached"] else ""))
    if result["reason"]:
        print(f"steps not read: {result['reason']}")
    print(f"last sign of life {hms(idle)} ago")
    if ended:
        print("run ended")
    if out["may_have_stopped"]:
        print(f"no sign of life for {idle // 60} min: it may have stopped")
    return 0


def spans(steps):
    return [(parse_time(s["start"]), parse_time(s["end"])) for s in steps if s["end"]]


def phase_seconds(steps):
    """Seconds per phase, overlapping steps of one phase counted once; None when none of them has an end."""
    out = {}
    for phase in run_steps.PHASES:
        own = [s for s in steps if s["phase"] == phase]
        if own:
            out[phase] = round(run_steps.union(spans(own))) if spans(own) else None
    return out


def usual_seconds(count, timed):
    """The median of the timed suites; None when fewer than three, or than half of all `count`, were timed."""
    if len(timed) < 3 or 2 * len(timed) < count:
        return None
    return round(statistics.median((end - start).total_seconds() for start, end in timed))


def seconds_line(phases):
    return ", ".join(f"{p} {'unknown' if s is None else f'{s}s'}" for p, s in phases.items())


def summarize(lines, result):
    first, merged = lines[0], {x["issue"] for x in lines if x.get("ev") == "mark" and x.get("event") == "merged"}
    last = run_end(lines) or max(lines[-1]["t"], result["last_seen"] or "")
    out = {"run": first["run"], "wall": secs(first["t"], last), "steps_unread": result["reason"]}
    if result["reason"]:
        return out
    steps = result["steps"]
    issues = {}
    for name, times in result["issues"].items():
        own = [s for s in steps if s["issue"] == int(name)]
        whole = (parse_time(times["last"]) - parse_time(times["first"])).total_seconds()
        issues[name] = {**phase_seconds(own), "other": max(0, round(whole - run_steps.union(spans(own)) - times["idle"])),
                        "idle": times["idle"]}
    firsts = {}
    for step in steps:
        firsts.setdefault(step["issue"], parse_time(step["start"]))
    gaps = {}
    for x in lines:
        if x.get("ev") == "mark" and x.get("event") == "merged":
            at = parse_time(x["t"])
            after = [t for issue, t in firsts.items() if issue not in (None, x["issue"]) and t >= at]
            if after:
                gaps[str(x["issue"])] = int((min(after) - at).total_seconds())
    suites = [s for s in steps if s["phase"] == "suite_full"]
    full, timed = len(suites), spans(suites)
    return {**out, "issues": issues, "no_issue": phase_seconds([s for s in steps if s["issue"] is None]),
            "full_suites": full, "full_suites_timed": len(timed),
            "full_suite_median": usual_seconds(full, timed),
            "full_suites_per_merged_issue": round(full / len(merged), 1) if merged else None,
            "share": {p: round(100 * s / out["wall"], 1) if out["wall"] else 0.0
                      for p, s in phase_seconds(steps).items() if s is not None},
            "gap_after_merge": gaps, "transcripts": result["transcripts"],
            "unread_lines": result["unread_lines"], "steps": len(steps), "without_end": no_end(steps)}


def print_summary(r):
    print(f"run {r['run']}: {hms(r['wall'])} wall")
    if r["steps_unread"]:
        print(f"  steps not read: {r['steps_unread']}")
        return
    for issue, phases in r["issues"].items():
        print(f"  issue {issue}: {seconds_line(phases)}")
    if r["no_issue"]:
        print(f"  no issue: {seconds_line(r['no_issue'])}")
    per, median = r["full_suites_per_merged_issue"], r["full_suite_median"]
    print(f"  full suites: {r['full_suites']} ({r['full_suites_timed']} timed), "
          f"median {'n/a' if median is None else f'{median}s'}, per merged issue: {'n/a' if per is None else per}")
    if r["share"]:
        print("  share of run: " + ", ".join(f"{p} {s}%" for p, s in r["share"].items()))
    for issue, gap in r["gap_after_merge"].items():
        print(f"  gap after issue {issue} merged: {gap}s")
    print(f"  {r['transcripts']} session files read, {r['unread_lines']} lines not understood, "
          f"{r['without_end']} steps without an end")


def cmd_summary(args):
    files = [f for f in log_files(args) if args.run in (None, f.stem)][-args.last:]
    results = [summarize(lines, read_run_steps(args, path, lines, keep=True))
               for path, lines in ((f, read_run(f)) for f in files) if lines]
    found = any(r.get("steps") for r in results)
    if args.json and results:
        print(json.dumps(results))
    for r in [] if args.json else results:
        print_summary(r)
    if not found:
        print("no timed steps", file=sys.stderr if args.json and results else sys.stdout)
        return 3
    return 0


def positive(text):
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return value


def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--at", type=at_arg, help="ISO UTC time to record, for tests; default now")
    common.add_argument("--dir", help="folder to find the repo from; default the current folder")
    parser = argparse.ArgumentParser(description="A timed log of an unattended run.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    def add(name, func, run=False):
        p = sub.add_parser(name, parents=[common])
        p.set_defaults(func=func)
        if run:
            p.add_argument("--run", required=True, type=run_arg)
        return p

    p = add("start", cmd_start)
    p.add_argument("--kind", choices=["auto-dev", "dev"])
    p.add_argument("--queue")
    p.add_argument("--count", type=int)
    p = add("mark", cmd_mark, run=True)
    p.add_argument("--issue", required=True, type=int)
    p.add_argument("--event", required=True, choices=EVENTS)
    p.add_argument("--sha")
    add("close", cmd_close, run=True)
    p = add("now", cmd_now)
    p.add_argument("--run", type=run_arg)
    p.add_argument("--json", action="store_true")
    p = add("summary", cmd_summary)
    group = p.add_mutually_exclusive_group()
    group.add_argument("--run", type=run_arg)
    group.add_argument("--last", type=positive, default=1)
    p.add_argument("--session", type=session_arg, help="with --run: the session of a log that records none")
    p.add_argument("--json", action="store_true")
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "session", None) and not args.run:
        parser.error("--session needs --run")
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
