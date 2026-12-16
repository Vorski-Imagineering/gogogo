#!/usr/bin/env python3
"""One repository's year of coding work, from git (and `gh` when it is logged in).

Reads only: it writes nothing to the repository, a board or a tracker. Prints a JSON
report (schema 1) and, on request, a Markdown section; the shape is the contract a
workspace-wide report depends on.

    year_in_code.py [--repo PATH] [--year N|all] [--json FILE] [--markdown FILE] [--no-gh]
"""

import calendar
import collections
import datetime as dt
import fnmatch
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SCHEMA = 1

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
_DEPENDENCY_DIRS = re.compile(
    r"(^|/)(node_modules|vendor|vendors|third[_-]?party|dist|build|out|\.next|\.nuxt|coverage|venv|\.venv|"
    r"site-packages|__pycache__|Pods|DerivedData|target|bower_components|\.yarn)/", re.I)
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
    if _DEPENDENCY_DIRS.search(path):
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
        self._mail = {}

    def git(self, *args) -> bytes:
        done = subprocess.run(["git", "-C", str(self.path), *args], capture_output=True)
        return done.stdout if done.returncode == 0 else b""

    def text(self, *args) -> str:
        return self.git(*args).decode("utf-8", "replace")

    def branch(self) -> tuple[str, bool]:
        """The branch the report reads, and whether it is the remote's default."""
        ref = self.text("symbolic-ref", "-q", "refs/remotes/origin/HEAD").strip()
        if ref.startswith("refs/remotes/"):
            name = ref[len("refs/remotes/"):]
            if self.text("rev-parse", "--verify", "-q", name).strip():
                return name, True
        current = self.text("symbolic-ref", "-q", "--short", "HEAD").strip()
        return (current or "HEAD"), False

    def remote(self) -> str | None:
        url = self.text("remote", "get-url", "origin").strip()
        return re.sub(r"//[^/@]*@", "//", url) if url else None

    def person(self, name: str, email: str) -> str:
        """The name the repository's .mailmap gives this author; never the address."""
        key = (name, email)
        if key not in self._mail:
            out = self.text("check-mailmap", f"{name} <{email}>").strip()
            self._mail[key] = re.sub(r"\s*<[^>]*>\s*$", "", out) or name
        return self._mail[key]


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
    """Every non-merge commit on the branch: hash, author time, person, files [(path, added, removed)]."""
    out = repo.text("log", branch, "--no-merges", "--no-renames", "--numstat",
                    "--format=@@\t%H\t%at\t%an\t%ae")
    commits, cur = [], None
    for line in out.splitlines():
        if line.startswith("@@\t"):
            _, h, at, an, ae = line.split("\t", 4)
            cur = {"hash": h, "at": int(at), "person": repo.person(an, ae), "files": []}
            commits.append(cur)
        elif line and cur is not None:
            parts = line.split("\t", 2)
            if len(parts) == 3 and parts[0].isdigit() and parts[1].isdigit():
                cur["files"].append((parts[2], int(parts[0]), int(parts[1])))
    return commits


def ignore_globs(repo: Repo, branch: str) -> list[str]:
    text = repo.text("show", f"{branch}:{IGNORE_FILE}")
    return [g.strip() for g in text.splitlines() if g.strip() and not g.lstrip().startswith("#")]


def _blame(repo_path, branch, path):
    """(non-blank line counts by (name, mail, author time), total lines, long chars, has NUL, non-blank)."""
    done = subprocess.run(["git", "-C", str(repo_path), "blame", "--line-porcelain", branch, "--", path],
                          capture_output=True)
    text = done.stdout.decode("utf-8", "replace")
    by_author = collections.Counter()
    name = mail = ""
    at = 0
    total = longest = nonblank = 0
    nul = False
    for line in text.split("\n"):
        if line.startswith("\t"):
            body = line[1:]
            total += 1
            longest += len(body)
            nul = nul or "\x00" in body
            if body.strip():
                nonblank += 1
                by_author[(name, mail, at)] += 1
        elif line.startswith("author "):
            name = line[7:]
        elif line.startswith("author-mail "):
            mail = line[12:].strip("<>")
        elif line.startswith("author-time "):
            at = int(line[12:])
    return by_author, total, longest, nul, nonblank


def _blob_lines(repo: Repo, blob: str, cache: dict) -> int:
    if blob not in cache:
        data = repo.git("cat-file", "blob", blob).decode("utf-8", "replace")
        cache[blob] = sum(1 for ln in data.split("\n") if ln.strip())
    return cache[blob]


def surviving(repo: Repo, branch: str, window) -> tuple[list[dict], list[dict]]:
    """(survive rows, excluded rows): lines on the branch tip blamed to a commit in the window."""
    ignore = ignore_globs(repo, branch)
    excluded: dict[str, list[int]] = {}
    lines_cache: dict[str, int] = {}

    def exclude(reason, lines):
        entry = excluded.setdefault(reason, [0, 0])
        entry[0] += 1
        entry[1] += lines

    jobs, seen = [], set()
    for entry in repo.git("ls-tree", "-r", "-z", branch).split(b"\0"):
        if not entry:
            continue
        meta, _, raw = entry.partition(b"\t")
        mode, _, blob = meta.decode().split()
        path = raw.decode("utf-8", "replace")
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

    rows = []
    for (path, blob, (language, kind)), (by_author, total, longest, nul, nonblank) in zip(jobs, results):
        if nul:
            exclude("binary files", nonblank)
            continue
        if total and longest / total > MINIFIED_MEAN_LINE:
            exclude("minified (very long lines)", nonblank)
            continue
        mine = collections.Counter()
        for (name, mail, at), n in by_author.items():
            if _in(window, at):
                mine[repo.person(name, mail)] += n
        rows.extend({"blob": blob, "language": language, "kind": kind, "person": person, "lines": n}
                    for person, n in mine.items())
    excluded_rows = [{"reason": r, "files": f, "lines": ln} for r, (f, ln) in excluded.items()]
    excluded_rows.sort(key=lambda e: (-e["lines"], e["reason"]))
    rows.sort(key=lambda r: (r["person"], r["language"], r["kind"], r["blob"]))
    return rows, excluded_rows


def _longest_streak(days) -> int:
    best = run = 0
    prev = None
    for d in sorted(days):
        run = run + 1 if prev is not None and (d - prev).days == 1 else 1
        best = max(best, run)
        prev = d
    return best


def build_report(repo_path, year) -> dict:
    """The JSON report for one repository: `year` is an int or "all"."""
    repo = Repo(repo_path)
    report = {
        "schema": SCHEMA, "year": year,
        "repo": {"name": Path(repo_path).name, "remote": repo.remote(), "branch": None, "head": None},
        "first_commit": None, "started_in_year": False,
        "months": _empty_months(year),
        "activity": {"commits": 0, "active_days": 0, "longest_streak": 0, "busiest_month": None},
        "survive": [], "churn": [], "people": [],
        "ai_marker": {"commits": 0, "of": 0},
        "unmerged": {"commits": 0},
        "delivered": {"available": False, "prs_merged": None, "issues_closed": None, "releases": None},
        "excluded": [],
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
        report["started_in_year"] = year != "all" and first.year == year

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
        for path, added, removed in c["files"]:
            lk = classify(path, ignore)
            if not lk:
                continue
            churn[(lk[0], lk[1], c["person"])][0] += added
            churn[(lk[0], lk[1], c["person"])][1] += removed
            row["added"] += added
            row["removed"] += removed
    for i, d in month_days.items():
        report["months"][i]["active_days"] = len(d)
    busiest = max(sorted(month_commits), key=lambda m: month_commits[m]) if month_commits else None
    report["activity"] = {"commits": sum(people.values()), "active_days": len(days),
                          "longest_streak": _longest_streak(days), "busiest_month": busiest}
    report["people"] = [{"name": n, "bot": is_bot(n), "commits": k}
                        for n, k in sorted(people.items(), key=lambda kv: (-kv[1], kv[0]))]
    report["churn"] = [{"language": lg, "kind": kd, "person": p, "added": a, "removed": r}
                       for (lg, kd, p), (a, r) in sorted(churn.items())]
    report["survive"], report["excluded"] = surviving(repo, branch, window)
    return report
