#!/usr/bin/env python3
"""Combine the branches of finished issues into one tree to test, and check that what merged is that tree.

    landing.py combine --base <branch> --issue <n>=<branch> [--issue ...]
    landing.py check
    landing.py verify
    landing.py clean

`/gogogo:auto-dev` with `auto_dev.builders` of 2 or more tests several issues
once, on their combined tree, and then merges each one on its own. This script
does the git part, in one worktree of its own, `<main worktree>-wt-landing`. It
opens, merges and closes no pull request, pushes nothing, and touches no other
worktree and no branch. The repo's merge and commit hooks do not run for it.

  combine  fetches, sets the landing worktree (made, or reused when it is clean
           and detached) to `origin/<base>`, and merges each `origin/<branch>`
           in the order given, each with a merge commit. A branch that
           conflicts is left out and the rest go on. Prints, per issue,
           `in #<n> <branch> <sha7>` or `left out #<n> <branch>: conflicts in
           <files>`, then `tree <sha7> on <base> <sha7> in <path>`.
           Exit 0 with at least one issue in, 1 with none.
  check    fetches. Exit 0 when the base and every branch that went in are at
           the commits that were combined, 1 naming what moved.
  verify   fetches. Exit 0 when the base's files are exactly the combined
           tree, 1 naming up to 20 files that differ. Trees are compared, not
           commits: a squash merge makes a new commit for the same files.
  clean    removes the landing worktree when it is clean, and the state.

The state is `<git-common-dir>/gogogo/landing.json`: the base's name and
commit, the combined commit and its tree, and each issue that went in with its
branch and commit.

Exit 2, with a line on stderr and nothing changed: not a git repository, a
fetch that fails, a branch that is not on `origin`, an issue given twice, a
landing path that holds uncommitted changes, a branch or something that is not
this repo's worktree, or `check` or `verify` with no state. Any other git
failure also exits 2.
"""
import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from worktree_sweep import LANDING, worktrees  # noqa: E402

# For the merges, which are throwaway and on nobody's branch: no hooks, no signing and no
# recorded conflict resolutions. A checkout keeps its hook, which may set the worktree up.
MERGE = ("-c", "core.hooksPath=/dev/null", "-c", "commit.gpgSign=false", "-c", "rerere.enabled=false")
MOST_FILES = 20


class Refused(Exception):
    """Why the command cannot run; exit 2."""


def run(*args, cwd=None):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, errors="replace")


def git(*args, cwd=None):
    """The command's output, or Refused with what git said, on one line."""
    out = run(*args, cwd=cwd)
    if out.returncode != 0:
        raise Refused(f"git {args[0]}: {' '.join(out.stderr.split()) or f'exited {out.returncode}'}")
    return out.stdout.strip()


def names(*args, cwd=None):
    """The file names a `git diff --name-only -z` prints."""
    return [name for name in git("diff", "--name-only", "-z", *args, cwd=cwd).split("\0") if name]


def fetch(branches):
    """{branch: its commit on origin}, without the branches origin does not have."""
    heads = git("ls-remote", "--heads", "origin")
    there = {line.split("\t")[1] for line in heads.splitlines()}
    found = [b for b in branches if f"refs/heads/{b}" in there]
    if found:
        git("fetch", "-q", "origin", *(f"+refs/heads/{b}:refs/remotes/origin/{b}" for b in found))
    return {b: git("rev-parse", f"refs/remotes/origin/{b}") for b in found}


def state_file():
    return Path(git("rev-parse", "--path-format=absolute", "--git-common-dir")) / "gogogo" / "landing.json"


def read_state():
    try:
        return json.loads(state_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise Refused("nothing is combined: run landing.py combine first") from None


def write_state(state):
    path = state_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = path.with_suffix(".tmp")
    fresh.write_text(json.dumps(state) + "\n", encoding="utf-8")
    os.replace(fresh, path)


def landing():
    """(landing path, whether it is there), refusing one that is not ours to change."""
    trees = worktrees()
    path = trees[0]["path"] + LANDING
    if not os.path.lexists(path):
        return path, False
    tree = next((t for t in trees if t["path"] == path), None)
    if tree is None:
        raise Refused(f"{path} is not a worktree of this repo")
    if tree["branch"]:
        raise Refused(f"{path} is on branch {tree['branch']}")
    if git("status", "--porcelain", "--untracked-files=normal", cwd=path):
        raise Refused(f"{path} holds uncommitted changes")
    return path, True


def combine(base, issues):
    numbers = [n for n, _ in issues]
    twice = sorted({n for n in numbers if numbers.count(n) > 1})
    if twice:
        raise Refused(f"#{twice[0]} is given twice")
    path, there = landing()
    commits = fetch([base, *(b for _, b in issues)])
    for branch in (base, *(b for _, b in issues)):
        if branch not in commits:
            raise Refused(f"{branch} is not on origin")

    # From here on the worktree changes, so what an earlier combine wrote no longer describes it.
    state_file().unlink(missing_ok=True)
    if there:
        git("checkout", "-q", "--detach", commits[base], cwd=path)
        # It was clean, so what is untracked now is output that only the last batch's .gitignore hid.
        git("clean", "-q", "-f", "-d", cwd=path)
    else:
        # --force: a landing worktree whose folder was deleted is still registered.
        git("worktree", "add", "-q", "--force", "--detach", path, commits[base])

    included = []
    for number, branch in issues:
        sha = commits[branch]
        out = run(*MERGE, "merge", "-q", "--no-ff", "-m", f"Landing: #{number} {branch}", sha, cwd=path)
        if out.returncode == 0:
            included.append({"issue": number, "branch": branch, "commit": sha})
            print(f"in #{number} {branch} {sha[:7]}")
            continue
        # Some conflicts (a folder renamed two ways) mark no file; what the stopped merge staged names them.
        files = names("--diff-filter=U", cwd=path) or names("HEAD", cwd=path)
        if not files:
            raise Refused(f"#{number} {branch} did not merge: {(out.stderr or out.stdout).strip()}")
        git("merge", "--abort", cwd=path)
        print(f"left out #{number} {branch}: conflicts in {', '.join(files)}")

    commit = git("rev-parse", "HEAD", cwd=path)
    tree = git("rev-parse", "HEAD^{tree}", cwd=path)
    write_state({"base": base, "base_commit": commits[base], "commit": commit, "tree": tree, "issues": included})
    print(f"tree {tree[:7]} on {base} {commits[base][:7]} in {path}")
    return 0 if included else 1


def check():
    state = read_state()
    expected = [(state["base"], state["base"], state["base_commit"])]
    expected += [(i["branch"], f"#{i['issue']} {i['branch']}", i["commit"]) for i in state["issues"]]
    now = fetch([branch for branch, _, _ in expected])
    moved = [f"moved: {label} {was[:7]} -> {now[branch][:7] if branch in now else 'not on origin'}"
             for branch, label, was in expected if now.get(branch) != was]
    print("\n".join(moved) or f"unchanged: {state['base']} and {len(state['issues'])} branch(es)")
    return 1 if moved else 0


def verify():
    state = read_state()
    base = state["base"]
    now = fetch([base])
    if base not in now:
        raise Refused(f"{base} is not on origin")
    if git("rev-parse", f"{now[base]}^{{tree}}") == state["tree"]:
        print(f"same files: {base} {now[base][:7]} is the tested tree {state['tree'][:7]}")
        return 0
    files = names(state["tree"], now[base])
    more = f" and {len(files) - MOST_FILES} more" if len(files) > MOST_FILES else ""
    print(f"differs: {base} {now[base][:7]} is not the tested tree {state['tree'][:7]}: "
          f"{', '.join(files[:MOST_FILES])}{more}")
    return 1


def clean():
    path, there = landing()
    if there:
        git("worktree", "remove", path)
        print(f"removed {path}")
    state_file().unlink(missing_ok=True)
    return 0


def issue(text):
    match = re.fullmatch(r"([0-9]+)=(\S+)", text)
    if not match:
        raise argparse.ArgumentTypeError(f"expected <number>=<branch>, found {text!r}")
    return int(match.group(1)), match.group(2)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Combine finished branches into one tree to test.")
    commands = parser.add_subparsers(dest="command", required=True)
    combining = commands.add_parser("combine", help="merge the branches into the landing worktree")
    combining.add_argument("--base", required=True, metavar="BRANCH")
    combining.add_argument("--issue", required=True, action="append", type=issue, metavar="N=BRANCH", dest="issues")
    commands.add_parser("check", help="did the base or a combined branch move")
    commands.add_parser("verify", help="is the base now exactly the combined tree")
    commands.add_parser("clean", help="remove the landing worktree and the state")
    args = parser.parse_args(argv)
    try:
        trees = worktrees()
        if trees is None:
            raise Refused("not a git repository")
        # The current folder may be inside the landing worktree, which this changes or removes.
        os.chdir(trees[0]["path"])
        if args.command == "combine":
            return combine(args.base, args.issues)
        return {"check": check, "verify": verify, "clean": clean}[args.command]()
    except Refused as why:
        print(f"landing: {why}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
