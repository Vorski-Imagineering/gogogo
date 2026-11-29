#!/usr/bin/env python3
"""A timed log of what an unattended run is doing, and readers for it (gogogo#360).

    run_log.py start [--kind auto-dev|dev] [--queue NAME] [--count K]
    run_log.py begin --run ID --phase P [--issue N] [--round K] [--job LABEL]
                     [--scope full|focused] [--sha SHA]
    run_log.py end   --run ID --span SID [--exit N] [--tests N] [--applied N] [--declined N]
    run_log.py wrap  --run ID --phase P [--issue N] [--scope full|focused] -- COMMAND...
    run_log.py mark  --run ID --issue N --event merged|stopped|skipped [--sha SHA]
    run_log.py close --run ID
    run_log.py now     [--run ID] [--json]
    run_log.py summary [--run ID | --last K] [--json]

Every command also takes `--at <ISO UTC time>` (absent means now) and `--dir
<folder>` (absent means the current folder).

One file per run, `<git-common-dir>/gogogo/runs/<run id>.jsonl`, shared by every
worktree of the repo and never committed. `start` prints the run id, `begin` the
span id. Each write is one `os.write` of one JSON line on a file opened
`O_APPEND`, so two writers never split a line. Only the fields named above are
written: no title, path or comment.

Phases: preflight triage branch locate build suite_focused suite_full spec_check
review verify gates push ci merge card_move.

`wrap` times COMMAND with the caller's stdin, stdout and stderr untouched and
exits with the command's own status, whatever happens to the log. The other
writers exit 0 when the write fails (`run_log: not written: <reason>` on
stderr), so the log never stops a run, and 2 for a bad argument.

`now` prints the newest run (or `--run`): what it is doing and since when;
`summary` prints seconds per phase per issue, each second given to the
innermost open span. Both exit 3 with nothing to show (`no run log here`, `no
timed steps`).
"""
import argparse
import datetime
import json
import os
import re
import secrets
import subprocess
import sys
from pathlib import Path

PHASES = ["preflight", "triage", "branch", "locate", "build", "suite_focused", "suite_full",
          "spec_check", "review", "verify", "gates", "push", "ci", "merge", "card_move"]
EVENTS = ["merged", "stopped", "skipped"]
STALE_SECONDS = 30 * 60
RUN_ID = re.compile(r"^\d{8}T\d{6}Z-[0-9a-f]{4}$")


def parse_time(text):
    when = datetime.datetime.fromisoformat(text.replace("Z", "+00:00"))
    if when.tzinfo is None:
        when = when.replace(tzinfo=datetime.timezone.utc)
    return when.astimezone(datetime.timezone.utc)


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


def runs_dir(folder):
    out = subprocess.run(["git", "-C", folder or ".", "rev-parse", "--git-common-dir"],
                         capture_output=True, text=True)
    if out.returncode != 0 or not out.stdout.strip():
        raise OSError("not a git repository")
    return (Path(folder or ".") / out.stdout.strip()).resolve() / "gogogo" / "runs"


def append(args, run, record, create=False):
    """Write one line to the run's file; None when written, else the reason it was not."""
    record = {"v": 1, "t": iso(args.at or datetime.datetime.now(datetime.timezone.utc)), "run": run,
              **{k: v for k, v in record.items() if v is not None}}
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
    lines = []
    for text in path.read_text().splitlines():
        try:
            lines.append(json.loads(text))
        except ValueError:
            continue
    return lines


def pick_run(args):
    """The named run's lines, else the newest run's; None when there is none."""
    try:
        files = sorted(runs_dir(args.dir).glob("*.jsonl"))
    except OSError:
        return None
    if args.run:
        files = [f for f in files if f.stem == args.run]
    return read_run(files[-1]) if files else None


def clock(args):
    return args.at or datetime.datetime.now(datetime.timezone.utc)


def hms(seconds):
    seconds = int(seconds)
    return f"{seconds // 3600}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def secs(a, b):
    return int((parse_time(b) - parse_time(a)).total_seconds())


def cmd_start(args):
    run = f"{(args.at or datetime.datetime.now(datetime.timezone.utc)).strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(2)}"
    report(append(args, run, {"ev": "run_start", "kind": args.kind, "queue": args.queue,
                              "count": args.count}, create=True))
    print(run)
    return 0


def begin_record(args):
    return {"ev": "begin", "span": secrets.token_hex(3), "phase": args.phase, "issue": args.issue,
            "round": getattr(args, "round", None), "job": getattr(args, "job", None), "scope": args.scope, "sha": args.sha}


def cmd_begin(args):
    record = begin_record(args)
    report(append(args, args.run, record))
    print(record["span"])
    return 0


def cmd_end(args):
    report(append(args, args.run, {"ev": "end", "span": args.span, "exit": args.exit,
                                   "tests": args.tests, "applied": args.applied,
                                   "declined": args.declined}))
    return 0


def cmd_mark(args):
    report(append(args, args.run, {"ev": "mark", "issue": args.issue, "event": args.event,
                                   "sha": args.sha}))
    return 0


def cmd_close(args):
    lines = pick_run(argparse.Namespace(run=args.run, dir=args.dir)) or []
    counts = {e: sum(1 for x in lines if x.get("ev") == "mark" and x.get("event") == e) for e in EVENTS}
    report(append(args, args.run, {"ev": "run_end", **counts}))
    return 0


def current_sha(folder):
    out = subprocess.run(["git", "-C", folder or ".", "rev-parse", "--short", "HEAD"],
                         capture_output=True, text=True)
    return (out.stdout.strip() or None) if out.returncode == 0 else None


def wrap(parser, argv):
    """Time the command after `--`; its own status comes back whatever happens to the log."""
    if "--" not in argv or argv.index("--") == len(argv) - 1:
        parser.error("wrap needs a command after --")
    split = argv.index("--")
    command = argv[split + 1:]
    try:
        args = parser.parse_args(argv[:split])
    except SystemExit:
        args = None
    span = None
    if args:
        args.sha = args.sha or current_sha(args.dir)
        record = begin_record(args)
        report(append(args, args.run, record))
        span = record["span"]
    try:
        status = subprocess.call(command)
    except OSError as exc:
        print(f"run_log: cannot run {command[0]}: {exc.strerror}", file=sys.stderr)
        status = 127
    if status < 0:
        status = 128 - status
    if span:
        report(append(args, args.run, {"ev": "end", "span": span, "exit": status}))
    return status


def open_spans(lines):
    ended = {x["span"] for x in lines if x.get("ev") == "end"}
    return [x for x in lines if x.get("ev") == "begin" and x["span"] not in ended]


def cmd_now(args):
    lines = pick_run(args)
    if not lines:
        print("no run log here")
        return 3
    now = clock(args)
    first, last = lines[0], lines[-1]
    ended = last.get("ev") == "run_end"
    idle = int((now - parse_time(last["t"])).total_seconds())
    marks = {e: sum(1 for x in lines if x.get("ev") == "mark" and x.get("event") == e) for e in EVENTS}
    begins = [x for x in lines if x.get("ev") == "begin" and x.get("issue") is not None]
    out = {"run": first["run"], "kind": first.get("kind"), "started": first["t"],
           "elapsed": int((now - parse_time(first["t"])).total_seconds()), **marks,
           "issue": begins[-1]["issue"] if begins else None,
           "open": [{"phase": x["phase"], "round": x.get("round"), "job": x.get("job"), "since": x["t"],
                     "seconds": int((now - parse_time(x["t"])).total_seconds())}
                    for x in open_spans(lines)],
           "idle": idle, "ended": ended,
           "may_have_stopped": not ended and idle >= STALE_SECONDS}
    if args.json:
        print(json.dumps(out))
        return 0
    print(f"run {out['run']} ({out['kind'] or 'unknown'}) started {out['started']}, elapsed {hms(out['elapsed'])}")
    print(f"merged {marks['merged']}, stopped {marks['stopped']}, skipped {marks['skipped']}")
    print(f"issue: {out['issue']}")
    for span in out["open"]:
        extra = "".join(f" {k} {span[k]}" for k in ("round", "job") if span[k] is not None)
        print(f"step: {span['phase']}{extra} since {span['since']} ({hms(span['seconds'])})")
    print(f"last line {hms(idle)} ago")
    if ended:
        print("run ended")
    if out["may_have_stopped"]:
        print(f"no line for {idle // 60} min: it may have stopped")
    return 0


def summarize(lines):
    """Seconds per issue and phase, each second to the innermost open span, from the ended spans."""
    spans = {x["span"]: x for x in lines if x.get("ev") == "begin"}
    stack, per_issue, last_t = [], {}, None
    for x in lines:
        if x.get("ev") not in ("begin", "end"):
            continue
        if stack and last_t is not None:
            top = spans[stack[-1]]
            phases = per_issue.setdefault(top.get("issue"), {})
            phases[top["phase"]] = phases.get(top["phase"], 0) + secs(last_t, x["t"])
        last_t = x["t"]
        if x["ev"] == "end" and x["span"] in stack:
            stack.remove(x["span"])
        elif x["ev"] == "begin" and any(e.get("span") == x["span"] and e.get("ev") == "end" for e in lines):
            stack.append(x["span"])
    seen, repeats = {}, 0
    for x in lines:
        if x.get("ev") == "end" and spans.get(x["span"], {}).get("phase") == "suite_full":
            begin = spans[x["span"]]
            key = (begin.get("issue"), begin.get("sha"))
            if begin.get("sha") is not None and key in seen:
                repeats += 1
            seen[key] = True
    gaps = {}
    for i, x in enumerate(lines):
        if x.get("ev") == "mark" and x.get("event") == "merged":
            nxt = next((y for y in lines[i + 1:] if y.get("ev") == "begin" and y.get("issue") not in (None, x["issue"])), None)
            if nxt:
                gaps[x["issue"]] = secs(x["t"], nxt["t"])
    unfinished = [{"issue": x.get("issue"), "phase": x["phase"]} for x in open_spans(lines)]
    wall = secs(lines[0]["t"], lines[-1]["t"])
    return {"run": lines[0]["run"], "wall": wall,
            "issues": {str(k): v for k, v in per_issue.items()}, "unfinished": unfinished,
            "gap_after_merge": {str(k): v for k, v in gaps.items()},
            "share": {p: round(100 * sum(v.get(p, 0) for v in per_issue.values()) / wall, 1) if wall else 0.0
                      for p in PHASES if any(p in v for v in per_issue.values())},
            "repeat_suite_runs": repeats}


def cmd_summary(args):
    try:
        files = sorted(runs_dir(args.dir).glob("*.jsonl"))
    except OSError:
        files = []
    if args.run:
        files = [f for f in files if f.stem == args.run]
    results = [summarize(lines) for lines in (read_run(f) for f in files[-args.last:]) if lines]
    results = [r for r in results if any(r["issues"].values())]
    if not results:
        print("no timed steps")
        return 3
    if args.json:
        print(json.dumps(results))
        return 0
    for r in results:
        print(f"run {r['run']}: {hms(r['wall'])} wall")
        for issue, phases in r["issues"].items():
            print(f"  issue {issue}: " + ", ".join(f"{p} {s}s" for p, s in phases.items()))
        for item in r["unfinished"]:
            print(f"  unfinished: issue {item['issue']} {item['phase']}")
        for issue, gap in r["gap_after_merge"].items():
            print(f"  gap after issue {issue} merged: {gap}s")
        print("  share of run: " + ", ".join(f"{p} {s}%" for p, s in r["share"].items()))
        print(f"  repeat suite runs on an unchanged commit: {r['repeat_suite_runs']}")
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
    p = add("begin", cmd_begin, run=True)
    p = add("wrap", None, run=True)
    for p in (sub.choices["begin"], sub.choices["wrap"]):
        p.add_argument("--phase", required=True, choices=PHASES)
        p.add_argument("--issue", type=int)
        p.add_argument("--scope", choices=["full", "focused"])
        p.add_argument("--sha")
    sub.choices["begin"].add_argument("--round", type=int)
    sub.choices["begin"].add_argument("--job")
    p = add("end", cmd_end, run=True)
    p.add_argument("--span", required=True)
    for name in ("exit", "tests", "applied", "declined"):
        p.add_argument(f"--{name}", type=int)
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
    p.add_argument("--json", action="store_true")
    return parser


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser()
    if argv and argv[0] == "wrap":
        return wrap(parser, argv)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
