#!/usr/bin/env python3
"""One repository's year of coding work, from git (and `gh` when it is logged in).

Reads only: it writes nothing to the repository, a board or a tracker. Prints a JSON
report (schema 1) and, on request, a Markdown section; the shape is the contract a
workspace-wide report depends on.

    year_in_code.py [--repo PATH] [--year N|all] [--json FILE] [--markdown FILE] [--no-gh]
"""

import re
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

_TEST_DIRS = {"test", "tests", "__tests__"}
_TEST_NAME = re.compile(r"(_test\.|\.test\.|\.spec\.|(^|/)test_[^/]*\.py$)")


def exclusion_reason(path: str) -> str | None:
    """Why a path is left out of the count, or None when it is counted."""
    if _DEPENDENCY_DIRS.search(path):
        return "dependencies and build output"
    if _MINIFIED.search(path):
        return "minified files"
    if _TYPE_DECLARATIONS.search(path):
        return "type declaration files"
    if _GENERATED.search(path):
        return "generated files"
    return None


def classify(path: str) -> tuple[str, str] | None:
    """(language, "code" | "test") for a counted file; None for anything left out
    (an excluded path, documentation, data, or an extension that is not code)."""
    if exclusion_reason(path):
        return None
    ext = path.rsplit(".", 1)[-1].lower() if "." in path.rsplit("/", 1)[-1] else ""
    language = LANGUAGES.get(ext)
    if not language:
        return None
    parts = path.split("/")
    is_test = any(p in _TEST_DIRS for p in parts[:-1]) or bool(_TEST_NAME.search(path))
    return language, "test" if is_test else "code"


def _empty_months(year) -> list[dict]:
    if year == "all":
        return [{"month": "all", "commits": 0, "active_days": 0, "added": 0, "removed": 0}]
    return [{"month": f"{year}-{m:02d}", "commits": 0, "active_days": 0, "added": 0, "removed": 0}
            for m in range(1, 13)]


def build_report(repo: Path, year) -> dict:
    """The JSON report for one repository: `year` is an int or "all"."""
    return {
        "schema": SCHEMA, "year": year,
        "repo": {"name": Path(repo).name, "remote": None, "branch": None, "head": None},
        "first_commit": None, "started_in_year": False,
        "months": _empty_months(year),
        "activity": {"commits": 0, "active_days": 0, "longest_streak": 0, "busiest_month": None},
        "survive": [], "churn": [], "people": [],
        "ai_marker": {"commits": 0, "of": 0},
        "unmerged": {"commits": 0},
        "delivered": {"available": False, "prs_merged": None, "issues_closed": None, "releases": None},
        "excluded": [],
    }
