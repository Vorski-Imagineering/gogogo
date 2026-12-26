#!/usr/bin/env python3
"""One repository's year of coding work, from git (and `gh` when it is logged in).

Reads only: it writes nothing to the repository, a board or a tracker. Prints a JSON
report (schema 1) and, on request, a Markdown section; the shape is the contract a
workspace-wide report depends on.

    year_in_code.py [--repo PATH] [--year N|all] [--json FILE] [--markdown FILE] [--no-gh]
"""

from __future__ import annotations

import argparse
import calendar
import collections
import datetime as dt
import fnmatch
import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SCHEMA = 1
GH_LIMIT = 1000
IMPORT_LINES = 3000  # a commit without a parent that adds this many counted lines is named in the report

LANGUAGES = {
    "py": "Python", "js": "JavaScript", "mjs": "JavaScript", "cjs": "JavaScript", "jsx": "JavaScript",
    "ts": "TypeScript", "tsx": "TypeScript", "go": "Go", "rs": "Rust", "swift": "Swift", "java": "Java",
    "kt": "Kotlin", "c": "C/C++", "cc": "C/C++", "cpp": "C/C++", "h": "C/C++", "hpp": "C/C++",
    "cs": "C#", "rb": "Ruby", "php": "PHP", "sh": "Shell", "bash": "Shell", "zsh": "Shell",
    "sql": "SQL", "html": "HTML", "htm": "HTML", "css": "CSS", "scss": "CSS", "vue": "Vue",
    "svelte": "Svelte", "astro": "Astro", "dart": "Dart", "tf": "Terraform", "sol": "Solidity",
    "lua": "Lua", "pl": "Perl", "r": "R", "m": "Objective-C", "ps1": "PowerShell",
    "liquid": "Templates", "j2": "Templates", "njk": "Templates", "twig": "Templates", "hbs": "Templates",
}

# Folders that hold other people's code or built output, and files that are generated.
_TOP_LEVEL_OUTPUT = re.compile(r"^(dist|build|out|target)/", re.I)
_DEPENDENCY_DIRS = re.compile(
    r"(^|/)(node_modules|vendor|vendors|third[_-]?party|\.next|\.nuxt|coverage|venv|\.venv|"
    r"site-packages|__pycache__|Pods|DerivedData|bower_components|\.yarn)/", re.I)
_GENERATED = re.compile(r"(^|/)(generated|__generated__)/|\.generated\.|_pb2\.py$", re.I)
_MINIFIED = re.compile(r"\.min\.(js|css)$|[.-]bundle\.js$", re.I)
_TYPE_DECLARATIONS = re.compile(r"\.d\.ts$", re.I)

# Folders of saved web pages and their assets: markup committed in bulk, not written.
_SAVED_DIRS = {"research", "scraped", "scrape", "saved", "saved-pages", "snapshots", "mirror",
               "crawl", "crawled", "wayback"}
_SAVED_EXTENSIONS = {"html", "htm", "css", "js"}
IGNORE_FILE = ".year-in-code-ignore"
MINIFIED_MEAN_LINE = 300
WORKERS = 8

_TEST_DIRS = {"test", "tests", "__tests__"}
_TEST_NAME = re.compile(r"(_test\.|\.test\.|\.spec\.|(^|/)test_[^/]*\.py$)")


def _extension(path: str) -> str:
    name = path.rsplit("/", 1)[-1]
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def exclusion_reason(path: str, ignore=()) -> str | None:
    """Why a path is left out of the count, or None when it is counted. `ignore` is the
    list of globs from the repository's `.year-in-code-ignore`."""
    if any(fnmatch.fnmatchcase(path, g) for g in ignore):
        return "ignored by " + IGNORE_FILE
    if _DEPENDENCY_DIRS.search(path) or _TOP_LEVEL_OUTPUT.search(path):
        return "dependencies and build output"
    if _MINIFIED.search(path):
        return "minified files"
    if _TYPE_DECLARATIONS.search(path):
        return "type declaration files"
    if _GENERATED.search(path):
        return "generated files"
    if _extension(path) in _SAVED_EXTENSIONS and _SAVED_DIRS & set(path.split("/")[:-1]):
        return "saved or scraped content"
    return None


def _language_kind(path: str) -> tuple[str, str] | None:
    language = LANGUAGES.get(_extension(path))
    if not language:
        return None
    parts = path.split("/")
    is_test = any(p in _TEST_DIRS for p in parts[:-1]) or bool(_TEST_NAME.search(path))
    return language, "test" if is_test else "code"


def classify(path: str, ignore=()) -> tuple[str, str] | None:
    """(language, "code" | "test") for a counted file; None for anything left out
    (an excluded path, documentation, data, or an extension that is not code)."""
    if exclusion_reason(path, ignore):
        return None
    return _language_kind(path)


def _empty_months(year) -> list[dict]:
    if year == "all":
        return [{"month": "all", "commits": 0, "active_days": 0, "added": 0, "removed": 0}]
    return [{"month": f"{year}-{m:02d}", "commits": 0, "active_days": 0, "added": 0, "removed": 0}
            for m in range(1, 13)]


class Repo:
    """Read-only access to one repository's git data."""

    def __init__(self, path):
        self.path = Path(path)

    def git(self, *args) -> bytes:
        done = subprocess.run(["git", "-C", str(self.path), *args], capture_output=True)
        return done.stdout if done.returncode == 0 else b""

    def text(self, *args) -> str:
        return self.git(*args).decode("utf-8", "replace")

    def branch(self) -> tuple[str, bool]:
        """The branch the report reads, and whether it is the remote's default: origin/HEAD, else
        main or master, else the one checked out."""
        ref = self.text("symbolic-ref", "-q", "refs/remotes/origin/HEAD").strip()
        if ref.startswith("refs/remotes/"):
            name = ref[len("refs/remotes/"):]
            if self.text("rev-parse", "--verify", "-q", name).strip():
                return name, True
        for name in ("origin/main", "origin/master", "main", "master"):
            if self.text("rev-parse", "--verify", "-q", name).strip():
                return name, False
        current = self.text("symbolic-ref", "-q", "--short", "HEAD").strip()
        return (current or "HEAD"), False

    def remote(self) -> str | None:
        url = self.text("remote", "get-url", "origin").strip()
        if not url:
            return None
        url = url.split("?")[0].split("#")[0]
        return re.sub(r"^[^/:@]+@", "", re.sub(r"//[^/]*@", "//", url))


_BOT = re.compile(r"\[bot\]$|^(dependabot|renovate|github-actions|copilot)\b", re.I)


def is_bot(name: str) -> bool:
    return bool(_BOT.search(name))


def _window(year):
    if year == "all":
        return None
    return (calendar.timegm((year, 1, 1, 0, 0, 0)), calendar.timegm((year + 1, 1, 1, 0, 0, 0)))


def _in(window, ts: int) -> bool:
    return window is None or window[0] <= ts < window[1]


def _day(ts: int) -> dt.date:
    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).date()


def read_commits(repo: Repo, branch: str) -> list[dict]:
    """Every non-merge commit on the branch: sha, whether it has no parent, author time, person
    (as the repo's .mailmap names them), files [(path, added, removed)]."""
    out = repo.text("-c", "core.quotepath=false", "log", branch, "--no-merges", "--no-renames", "--numstat", "--format=@@\t%at\t%H\t%P\t%aN")
    commits, cur = [], None
    for line in out.splitlines():
        if line.startswith("@@\t"):
            _, at, sha, parents, name = line.split("\t", 4)
            cur = {"sha": sha, "root": not parents, "at": int(at), "person": name, "files": []}
            commits.append(cur)
        elif cur is not None:
            parts = line.split("\t", 2)
            if len(parts) == 3 and parts[0].isdigit() and parts[1].isdigit():
                cur["files"].append((parts[2], int(parts[0]), int(parts[1])))
    return commits


def ignore_globs(repo: Repo, branch: str) -> list[str]:
    text = repo.text("show", f"{branch}:{IGNORE_FILE}")
    return [g.strip() for g in text.splitlines() if g.strip() and not g.lstrip().startswith("#")]


def _blame(repo_path, branch, path):
    """(non-blank line counts by (author, author time, commit), total lines, characters, has NUL, non-blank lines)."""
    done = subprocess.run(["git", "-C", str(repo_path), "blame", "--line-porcelain", branch, "--", path],
                          capture_output=True)
    text = done.stdout.decode("utf-8", "replace")
    by_author = collections.Counter()
    sha = name = ""
    header = True  # the next line starts a block: "<sha> <old line> <new line> [<count>]"
    at = 0
    total = longest = nonblank = 0
    nul = False
    for line in text.split("\n"):
        if line.startswith("\t"):
            header = True
            body = line[1:]
            total += 1
            longest += len(body)
            nul = nul or "\x00" in body
            if body.strip():
                nonblank += 1
                by_author[(name, at, sha)] += 1
        elif header:
            sha = line.split(" ")[0]
            header = False
        elif line.startswith("author "):
            name = line[7:]
        elif line.startswith("author-time "):
            at = int(line[12:])
    return by_author, total, longest, nul, nonblank


def _blob_lines(repo: Repo, blob: str, cache: dict) -> int:
    if blob not in cache:
        data = repo.git("cat-file", "blob", blob).decode("utf-8", "replace")
        cache[blob] = sum(1 for ln in data.split("\n") if ln.strip())
    return cache[blob]


def surviving(repo: Repo, branch: str, window) -> tuple[list[dict], list[dict], collections.Counter]:
    """(survive rows, excluded rows, the survive rows' lines by commit): lines on the branch tip
    blamed to a commit in the window."""
    ignore = ignore_globs(repo, branch)
    excluded: dict[str, list[int]] = {}
    lines_cache: dict[str, int] = {}

    def exclude(reason, lines):
        entry = excluded.setdefault(reason, [0, 0])
        entry[0] += 1
        entry[1] += lines

    jobs, seen = [], set()
    for entry in repo.text("ls-tree", "-r", "-z", branch).split("\0"):
        if not entry:
            continue
        meta, _, path = entry.partition("\t")
        mode, _, blob = meta.split()
        if mode not in ("100644", "100755"):
            continue
        lk = _language_kind(path)
        if not lk:
            continue
        reason = exclusion_reason(path, ignore)
        if reason:
            exclude(reason, _blob_lines(repo, blob, lines_cache))
        elif blob in seen:
            exclude("duplicate files", _blob_lines(repo, blob, lines_cache))
        else:
            seen.add(blob)
            jobs.append((path, blob, lk))

    with ThreadPoolExecutor(WORKERS) as pool:
        results = list(pool.map(lambda j: _blame(repo.path, branch, j[0]), jobs))

    rows, by_commit = [], collections.Counter()
    for (path, blob, (language, kind)), (by_author, total, longest, nul, nonblank) in zip(jobs, results):
        if nul:
            exclude("binary files", nonblank)
            continue
        if total and longest / total > MINIFIED_MEAN_LINE:
            exclude("minified (very long lines)", nonblank)
            continue
        mine = collections.Counter()
        for (name, at, sha), n in by_author.items():
            if _in(window, at):
                mine[name] += n
                by_commit[sha] += n
        rows.extend({"blob": blob, "language": language, "kind": kind, "person": person, "lines": n}
                    for person, n in mine.items())
    excluded_rows = [{"reason": r, "files": f, "lines": ln} for r, (f, ln) in excluded.items()]
    excluded_rows.sort(key=lambda e: (-e["lines"], e["reason"]))
    rows.sort(key=lambda r: (r["person"], r["language"], r["kind"], r["blob"]))
    return rows, excluded_rows, by_commit


def _longest_streak(days) -> int:
    best = run = 0
    prev = None
    for d in sorted(days):
        run = run + 1 if prev is not None and (d - prev).days == 1 else 1
        best = max(best, run)
        prev = d
    return best


_AI_TRAILER = re.compile(r"co-authored-by:.*(claude|codex|copilot|cursor)|generated with.*claude", re.I)


def ai_marker(repo: Repo, branch: str, window) -> dict:
    """Commits in the window whose message carries an AI co-author trailer, out of all of them."""
    out = repo.text("log", branch, "--no-merges", "--format=%at%x00%B%x01")
    marked = total = 0
    for chunk in out.split("\x01"):
        at, _, body = chunk.strip().partition("\x00")
        if not at.isdigit() or not _in(window, int(at)):
            continue
        total += 1
        marked += bool(_AI_TRAILER.search(body))
    return {"commits": marked, "of": total}


def unmerged(repo: Repo, branch: str, window) -> dict:
    """Commits in the window on other branches that the report's branch does not have."""
    out = repo.text("log", "--branches", "--remotes=origin", "--not", branch, "--no-merges", "--format=%at")
    return {"commits": sum(1 for t in out.split() if t.isdigit() and _in(window, int(t)))}


def releases(repo: Repo, window) -> int:
    """Tags made in the window (annotated tags by tag date, others by commit date)."""
    out = repo.text("for-each-ref", "refs/tags", "--format=%(creatordate:unix)")
    return sum(1 for t in out.split() if t.isdigit() and _in(window, int(t)))


def run_gh(repo_path, args):
    """Output of `gh <args>` run inside the repository, or None when it cannot be had."""
    try:
        done = subprocess.run(["gh", *args], cwd=str(repo_path), capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


def _epoch(stamp: str) -> int:
    return int(dt.datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp())


def delivered(repo: Repo, window, use_gh: bool, runner=None) -> dict:
    """Pull requests merged and issues closed (completed, not "not planned") in the window, from
    `gh` when it works, and tags made in the window from git."""
    result = {"available": False, "prs_merged": None, "issues_closed": None,
              "releases": releases(repo, window)}
    if not use_gh:
        return result
    runner = runner or run_gh
    prs = runner(repo.path, ["pr", "list", "--state", "merged", "--limit", str(GH_LIMIT), "--json", "mergedAt"])
    issues = runner(repo.path, ["issue", "list", "--state", "closed", "--limit", str(GH_LIMIT),
                                "--json", "closedAt,stateReason"])
    try:
        prs, issues = json.loads(prs), json.loads(issues)
        if not isinstance(prs, list) or not isinstance(issues, list):
            return result
        if len(prs) >= GH_LIMIT or len(issues) >= GH_LIMIT:
            return result  # gh stopped at its limit: the counts would be too low, so say "not available"
        merged = [_epoch(p["mergedAt"]) for p in prs]
        closed = [_epoch(i["closedAt"]) for i in issues if i.get("stateReason") not in ("NOT_PLANNED", "DUPLICATE")]
    except (TypeError, ValueError, KeyError):
        return result
    result.update(available=True, prs_merged=sum(_in(window, t) for t in merged),
                  issues_closed=sum(_in(window, t) for t in closed))
    return result


def build_report(repo_path, year, use_gh: bool = False, runner=None) -> dict:
    """The JSON report for one repository: `year` is an int or "all"; `gh` is asked for pull
    requests and issues only when `use_gh` is set."""
    repo = Repo(repo_path)
    report = {
        "schema": SCHEMA, "year": year,
        "repo": {"name": Path(repo_path).name, "remote": repo.remote(), "branch": None, "head": None},
        "first_commit": None, "started_in_year": False,
        "months": _empty_months(year),
        "activity": {"commits": 0, "active_days": 0, "longest_streak": 0, "busiest_month": None},
        "days": [], "survive": [], "churn": [], "people": [],
        "ai_marker": {"commits": 0, "of": 0},
        "unmerged": {"commits": 0},
        "delivered": {"available": False, "prs_merged": None, "issues_closed": None, "releases": None},
        "excluded": [], "imported": [],
    }
    branch, _ = repo.branch()
    head = repo.text("rev-parse", "--verify", "-q", branch).strip()
    report["repo"]["branch"] = branch
    if not head:
        return report
    report["repo"]["head"] = head
    window = _window(year)
    ignore = ignore_globs(repo, branch)
    commits = read_commits(repo, branch)
    if commits:
        first = _day(min(c["at"] for c in commits))
        report["first_commit"] = first.isoformat()
        report["started_in_year"] = isinstance(year, int) and first.year == year

    days, month_days, month_commits = set(), collections.defaultdict(set), collections.Counter()
    people = collections.Counter()
    churn = collections.defaultdict(lambda: [0, 0])
    for c in commits:
        if not _in(window, c["at"]):
            continue
        day = _day(c["at"])
        i = 0 if year == "all" else day.month - 1
        row = report["months"][i]
        row["commits"] += 1
        month_days[i].add(day)
        days.add(day)
        month_commits[f"{day.year}-{day.month:02d}"] += 1
        people[c["person"]] += 1
        counted = 0
        for path, added, removed in c["files"]:
            lk = classify(path, ignore)
            if not lk:
                continue
            churn[(lk[0], lk[1], c["person"])][0] += added
            churn[(lk[0], lk[1], c["person"])][1] += removed
            counted += added
            row["added"] += added
            row["removed"] += removed
        if c["root"] and counted >= IMPORT_LINES:
            report["imported"].append({"commit": c["sha"], "date": day.isoformat(), "added": counted})
    report["days"] = sorted(d.isoformat() for d in days)
    for i, d in month_days.items():
        report["months"][i]["active_days"] = len(d)
    busiest = max(sorted(month_commits), key=lambda m: month_commits[m]) if month_commits else None
    report["activity"] = {"commits": sum(people.values()), "active_days": len(days),
                          "longest_streak": _longest_streak(days), "busiest_month": busiest}
    report["people"] = [{"name": n, "bot": is_bot(n), "commits": k}
                        for n, k in sorted(people.items(), key=lambda kv: (-kv[1], kv[0]))]
    report["churn"] = [{"language": lg, "kind": kd, "person": p, "added": a, "removed": r}
                       for (lg, kd, p), (a, r) in sorted(churn.items())]
    report["survive"], report["excluded"], by_commit = surviving(repo, branch, window)
    report["imported"].sort(key=lambda i: (i["date"], i["commit"]))
    for i in report["imported"]:
        i["surviving"] = by_commit[i["commit"]]
    report["ai_marker"] = ai_marker(repo, branch, window)
    report["unmerged"] = unmerged(repo, branch, window)
    report["delivered"] = delivered(repo, window, use_gh, runner)
    return report


def _n(value) -> str:
    return f"{value:,}"


def _table(head, rows) -> list[str]:
    lines = ["| " + " | ".join(head) + " |", "|" + "|".join("---" if i == 0 else "---:" for i in range(len(head))) + "|"]
    lines += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return lines


def render_markdown(report: dict) -> str:
    """The report as a Markdown section: facts and tables, no story."""
    year = report["year"]
    label = "all years" if year == "all" else str(year)
    out = [f"# Year in code: {report['repo']['name']}, {label}", ""]
    act = report["activity"]
    if act["commits"] == 0:
        out.append(f"No commits in {label}." if year != "all" else "No commits.")
        if report["first_commit"]:
            out.append(f"The first commit was on {report['first_commit']}.")
        return "\n".join(out) + "\n"

    survive, churn = report["survive"], report["churn"]
    code = sum(r["lines"] for r in survive if r["kind"] == "code")
    tests = sum(r["lines"] for r in survive if r["kind"] == "test")
    added = sum(r["added"] for r in churn)
    removed = sum(r["removed"] for r in churn)
    marker = report["ai_marker"]
    imported = report.get("imported") or []  # a report made before this key has none
    out += ["## Highlights", ""]
    out.append(f"- **Lines that survive:** {_n(code + tests)} non-blank lines written in {label} are still on "
               f"`{report['repo']['branch']}` ({_n(code)} code, {_n(tests)} tests).")
    out.append(f"- **Activity:** {_n(act['commits'])} commits on {_n(act['active_days'])} days; longest run "
               f"{act['longest_streak']} days in a row; busiest month {act['busiest_month']}.")
    out.append(f"- **Churn:** {_n(added)} lines added and {_n(removed)} removed. This overstates the work: "
               "every rewrite counts again.")
    for i in imported:
        out.append(f"- **First commit:** `{i['commit'][:7]}` on {i['date']} brought in {_n(i['added'])} lines at once, "
                   f"which may be code from an earlier repository. Without it: {_n(added - i['added'])} lines added and "
                   f"{_n(code + tests - i['surviving'])} surviving; {_n(i['surviving'])} of the surviving lines came with it.")
    if report["started_in_year"]:
        out.append(f"- **New repository:** first committed on {report['first_commit']}.")
    out.append(f"- **AI marker:** {_n(marker['commits'])} of {_n(marker['of'])} commits carry an AI co-author "
               "trailer in their message. That marks the commit, not who typed the code.")
    if report["unmerged"]["commits"]:
        out.append(f"- **Not on the branch:** {_n(report['unmerged']['commits'])} commits on other branches, not counted above.")

    out += ["", "## By month", ""]
    out += _table(["Month", "Commits", "Active days", "Added", "Removed"],
                  [[m["month"], _n(m["commits"]), _n(m["active_days"]), _n(m["added"]), _n(m["removed"])]
                   for m in report["months"]])

    languages = sorted({r["language"] for r in survive} | {r["language"] for r in churn})
    def by(rows, language, key, kind=None):
        return sum(r[key] for r in rows if r["language"] == language and (kind is None or r["kind"] == kind))
    rows = [[lg, _n(by(survive, lg, "lines", "code")), _n(by(survive, lg, "lines", "test")),
             _n(by(churn, lg, "added")), _n(by(churn, lg, "removed"))] for lg in languages]
    rows.sort(key=lambda r: -int(r[1].replace(",", "")) - int(r[2].replace(",", "")))
    out += ["", "## By language", ""]
    out += _table(["Language", "Surviving code", "Surviving tests", "Added", "Removed"], rows)

    out += ["", "## People", ""]
    people = []
    for p in report["people"]:
        lines = sum(r["lines"] for r in survive if r["person"] == p["name"])
        a = sum(r["added"] for r in churn if r["person"] == p["name"])
        d = sum(r["removed"] for r in churn if r["person"] == p["name"])
        people.append([p["name"] + (" (bot)" if p["bot"] else ""), _n(p["commits"]), _n(lines), _n(a), _n(d)])
    out += _table(["Person", "Commits", "Surviving lines", "Added", "Removed"], people)

    out += ["", "## Delivered", ""]
    dl = report["delivered"]
    if dl["available"]:
        out.append(f"- Pull requests merged: {_n(dl['prs_merged'])}")
        out.append(f"- Issues closed as completed: {_n(dl['issues_closed'])}")
    else:
        out.append("- Pull requests and issues: not available (`gh` was off or not signed in for this repository).")
    out.append(f"- Tags made: {_n(dl['releases'])}")

    out += ["", "## Left out", "",
            "Counted as of the branch tip. Documentation, data and other files that are not code are not counted at all.", ""]
    if report["excluded"]:
        out += _table(["Reason", "Files", "Lines"], [[e["reason"], _n(e["files"]), _n(e["lines"])] for e in report["excluded"]])
    else:
        out.append("Nothing code-like was left out.")
    if imported:
        out += ["", "Not left out: the lines of the first commit named under Highlights are counted above."]
    out += ["", "Adding this report to another repository's counts the files they share twice."]
    return "\n".join(out) + "\n"


def _year_arg(value: str):
    if value == "all":
        return "all"
    try:
        return int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{value!r} is not a year or 'all'")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="One repository's year of coding work. Reads only.")
    ap.add_argument("--repo", default=".", help="the repository (default: the current folder)")
    ap.add_argument("--year", type=_year_arg, default=dt.datetime.now(dt.timezone.utc).year,
                    help="a calendar year, or 'all' (default: this year)")
    ap.add_argument("--json", metavar="FILE", help="write the JSON report here")
    ap.add_argument("--markdown", metavar="FILE", help="write the Markdown report here")
    ap.add_argument("--no-gh", action="store_true", help="do not ask gh for pull requests and issues")
    args = ap.parse_args(argv)
    if subprocess.run(["git", "-C", args.repo, "rev-parse", "--git-dir"], capture_output=True).returncode != 0:
        ap.error(f"{args.repo} is not a git repository")
    if subprocess.run(["git", "-C", args.repo, "rev-parse", "--is-shallow-repository"],
                      capture_output=True, text=True).stdout.strip() == "true":
        ap.error(f"{args.repo} is a shallow clone: its history is cut off, so the counts would be wrong "
                 "(run git fetch --unshallow)")
    report = build_report(Path(args.repo).resolve(), args.year, use_gh=not args.no_gh)
    if args.json:
        Path(args.json).write_text(json.dumps(report, indent=2) + "\n")
    if args.markdown:
        Path(args.markdown).write_text(render_markdown(report))
    if not args.json and not args.markdown:
        print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
