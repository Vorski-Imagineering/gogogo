#!/usr/bin/env python3
"""Say when the installed gogogo is behind its repository's default branch.

    plugin_freshness.py      (reads CLAUDE_PROJECT_DIR, else the current folder)

Prints one line, and only when the install is behind:

    gogogo 116bc64 is 11 commits behind: run claude plugin marketplace update <marketplace> && claude plugin update <plugin>@<marketplace> --scope project, then restart

The installed commit is the plugin folder's own name (`<cache>/<marketplace>/<plugin>/<hex>`);
the repository is the `repository` of the plugin's `plugin.json`; one `gh api .../compare`
read gives how far the default branch is ahead. A plugin loaded from a working tree
(`--plugin-dir`: the folder is not a commit) says nothing and reads nothing. Nothing
updates itself: the line names the commands. Read-only, always exit 0, errors to stderr:
a failed or slow read prints nothing.

Standard library only; names no repository.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import traceback
from pathlib import Path

VERSION = re.compile(r"^[0-9a-f]{7,40}$")
REPOSITORY = re.compile(r"^https://github\.com/([\w.-]+)/([\w.-]+?)(?:\.git)?/?$")


def _scope(plugin_key, project_dir):
    try:
        settings = json.loads((project_dir / ".claude" / "settings.json").read_text(encoding="utf-8"))
        return "project" if settings["enabledPlugins"][plugin_key] is True else "user"
    except (OSError, ValueError, KeyError, TypeError):
        return "user"


def freshness(root, project_dir, run=subprocess.run, timeout=10):
    """The note for the plugin installed at `root`, or None when there is none to give."""
    version = root.name
    if not VERSION.match(version):
        return None
    try:
        repository = json.loads((root / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8")).get("repository")
    except (OSError, ValueError, AttributeError):
        return None
    match = REPOSITORY.match(repository) if isinstance(repository, str) else None
    if not match:
        return None
    owner, name = match.groups()
    try:
        done = run(["gh", "api", f"repos/{owner}/{name}/compare/{version}...HEAD", "--jq", ".ahead_by"],
                   capture_output=True, text=True, timeout=timeout)
    except (subprocess.TimeoutExpired, OSError):
        return None
    out = (done.stdout or "").strip()
    if done.returncode != 0 or not out.isdigit() or int(out) == 0:
        return None
    behind = int(out)
    marketplace, plugin = root.parent.parent.name, root.parent.name
    scope = _scope(f"{plugin}@{marketplace}", project_dir)
    return (f"{plugin} {version[:7]} is {behind} commit{'' if behind == 1 else 's'} behind: run "
            f"claude plugin marketplace update {marketplace} && "
            f"claude plugin update {plugin}@{marketplace} --scope {scope}, then restart")


def main():
    try:
        root = Path(__file__).resolve().parent.parent
        project = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path.cwd())
        line = freshness(root, project)
        if line:
            print(line)
    except Exception:  # never a traceback on stdout, never a non-zero exit
        traceback.print_exc()
    return 0


if __name__ == "__main__":
    sys.exit(main())
