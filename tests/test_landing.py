#!/usr/bin/env python3
"""Tests for combining finished branches into one tree to test (gogogo#393).

Each test builds real repos in a temp dir (a bare `origin`, a clone, issue
branches pushed from it) and runs the script as a subprocess.

    python3 -m unittest tests.test_landing
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "plugins" / "gogogo" / "scripts" / "landing.py"

# Keep the machine's git config (hooks, signing, default branch) out of the tests.
ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
A, B, C = "1=fix/1-a", "2=fix/2-b", "3=fix/3-c"
COMBINE_B = ("combine", "--base", "main", "--issue", B)


class Landing(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.git("init", "-q", "--bare", "-b", "main", "origin.git", cwd=self.tmp)
        self.git("clone", "-q", "origin.git", "clone", cwd=self.tmp)
        self.clone = self.tmp / "clone"
        self.path = self.tmp / "clone-wt-landing"
        self.state = self.clone / ".git" / "gogogo" / "landing.json"
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.com")
        self.git("checkout", "-q", "-b", "main")
        self.commit("main", {"shared.txt": "base\n"})
        self.base = self.sha("main")
        for letter, branch in (("a", "fix/1-a"), ("b", "fix/2-b"), ("c", "fix/3-c")):
            self.commit(branch, {f"{letter}.txt": f"{letter}\n"})

    # Helpers

    def git(self, *args, cwd=None):
        out = subprocess.run(["git", *args], cwd=cwd or self.clone, env=ENV, check=True, capture_output=True, text=True)
        return out.stdout.strip()

    def commit(self, branch, files):
        """Commit `files` on `branch` (cut from main when new), push it, and go back to main."""
        if branch != "main":
            new = not self.git("branch", "--list", branch)
            self.git("switch", "-q", *(["-c", branch, "main"] if new else [branch]))
        for name, text in files.items():
            (self.clone / name).write_text(text)
        self.git("add", *files)
        self.git("commit", "-q", "-m", f"change {branch}")
        self.git("push", "-q", "origin", branch)
        self.git("switch", "-q", "main")
        return self.sha(branch)

    def sha(self, ref, cwd=None):
        return self.git("rev-parse", ref, cwd=cwd)

    def run_it(self, *args, cwd=None):
        """Run the script, checking on every run that nothing but its own worktree and state changed (case 6)."""
        before = self.everything_else()
        out = subprocess.run([sys.executable, str(SCRIPT), *args], cwd=cwd or self.clone, env=ENV,
                             capture_output=True, text=True)
        self.assertEqual(self.everything_else(), before, args)
        return out

    def combine(self, *issues, cwd=None):
        return self.run_it("combine", "--base", "main", *(a for i in issues for a in ("--issue", i)), cwd=cwd)

    def squash(self, branch):
        """Squash-merge `branch` into main and push it, as one pull request's merge does."""
        self.git("merge", "-q", "--squash", branch)
        self.git("commit", "-q", "-m", f"squash {branch}")
        self.git("push", "-q", "origin", "main")

    def everything_else(self):
        """All that no command may change: branches here and on origin, other worktrees and their files."""
        trees = [t for t in self.git("worktree", "list", "--porcelain").split("\n\n")
                 if t.splitlines()[0] != f"worktree {self.path}"]
        folders = [t.splitlines()[0][len("worktree "):] for t in trees]
        return (self.git("for-each-ref", "refs/heads"),
                self.git("for-each-ref", cwd=self.tmp / "origin.git"), trees,
                [self.git("status", "--porcelain", "--ignored", cwd=f) for f in folders])

    def landing_now(self):
        """The landing worktree (commit, branch, status) and the state file, as they are."""
        there = self.path.exists()
        return (there and (self.sha("HEAD", cwd=self.path), self.git("branch", "--show-current", cwd=self.path),
                           self.git("status", "--porcelain", cwd=self.path)),
                self.state.read_text() if self.state.exists() else None)

    def assert_refused(self, words, *args, cwd=None):
        """Exit 2 with `words` on stderr, and the landing worktree and state as they were (case 7)."""
        before = self.landing_now()
        out = self.run_it(*args, cwd=cwd)
        self.assertEqual((out.returncode, out.stdout), (2, ""), out)
        self.assertTrue(out.stderr.startswith("landing: "), out.stderr)
        self.assertIn(words, out.stderr)
        self.assertEqual(self.landing_now(), before)

    # Case 1

    def test_branches_that_do_not_clash_are_combined_in_order(self):
        out = self.combine(C, A, B)
        self.assertEqual((out.returncode, out.stderr), (0, ""))
        tree = self.sha("HEAD^{tree}", cwd=self.path)
        self.assertEqual(out.stdout.splitlines(), [
            f"in #3 fix/3-c {self.sha('fix/3-c')[:7]}",
            f"in #1 fix/1-a {self.sha('fix/1-a')[:7]}",
            f"in #2 fix/2-b {self.sha('fix/2-b')[:7]}",
            f"tree {tree[:7]} on main {self.base[:7]} in {self.path}"])
        self.assertEqual(sorted(p.name for p in self.path.glob("*.txt")), ["a.txt", "b.txt", "c.txt", "shared.txt"])
        merged = self.git("log", "--first-parent", "--reverse", "--format=%P", f"{self.base}..HEAD", cwd=self.path)
        self.assertEqual([line.split()[1] for line in merged.splitlines()],
                         [self.sha(b) for b in ("fix/3-c", "fix/1-a", "fix/2-b")])
        self.assertEqual(self.git("branch", "--show-current", cwd=self.path), "")
        self.assertEqual(json.loads(self.state.read_text()), {
            "base": "main", "base_commit": self.base, "commit": self.sha("HEAD", cwd=self.path), "tree": tree,
            "issues": [{"issue": 3, "branch": "fix/3-c", "commit": self.sha("fix/3-c")},
                       {"issue": 1, "branch": "fix/1-a", "commit": self.sha("fix/1-a")},
                       {"issue": 2, "branch": "fix/2-b", "commit": self.sha("fix/2-b")}]})

    def test_it_combines_what_is_on_origin_not_the_local_branches(self):
        self.git("switch", "-q", "fix/1-a")
        (self.clone / "unpushed.txt").write_text("x\n")
        self.git("add", "unpushed.txt")
        self.git("commit", "-q", "-m", "not pushed")
        self.git("switch", "-q", "main")
        self.assertEqual(self.combine(A).returncode, 0)
        self.assertTrue((self.path / "a.txt").exists())
        self.assertFalse((self.path / "unpushed.txt").exists())

    def test_only_the_hook_that_prepares_a_worktree_runs(self):
        # A post-checkout hook sets a builder's worktree up, so the tested one needs it too.
        for hook in ("post-checkout", "pre-merge-commit", "commit-msg", "post-merge"):
            path = self.clone / ".git" / "hooks" / hook
            path.parent.mkdir(exist_ok=True)
            path.write_text(f"#!/bin/sh\necho {hook} >> {self.tmp}/hooks.log\n")
            path.chmod(0o755)
        self.assertEqual(self.combine(A).returncode, 0)
        self.assertEqual((self.tmp / "hooks.log").read_text(), "post-checkout\n")

    def test_the_repos_signing_and_recorded_resolutions_are_left_out(self):
        self.commit("fix/1-a", {"shared.txt": "one\n"})
        self.commit("fix/2-b", {"shared.txt": "two\n"})
        self.git("config", "commit.gpgSign", "true")
        self.git("config", "gpg.program", "false")
        self.git("config", "rerere.enabled", "true")
        self.assertEqual(self.combine(A, B).returncode, 0)
        self.assertFalse((self.clone / ".git" / "rr-cache").exists())

    # Case 2

    def test_a_branch_that_conflicts_is_left_out_and_the_rest_go_in(self):
        self.commit("fix/1-a", {"shared.txt": "one\n", "also.txt": "one\n"})
        self.commit("fix/2-b", {"shared.txt": "two\n", "also.txt": "two\n"})
        out = self.combine(A, B, C)
        self.assertEqual(out.returncode, 0, out)
        lines = out.stdout.splitlines()
        self.assertEqual(lines[1], "left out #2 fix/2-b: conflicts in also.txt, shared.txt")
        self.assertEqual([line.split()[0] for line in lines], ["in", "left", "in", "tree"])
        self.assertEqual((self.path / "shared.txt").read_text(), "one\n")
        self.assertFalse((self.path / "b.txt").exists())
        self.assertTrue((self.path / "c.txt").exists())
        self.assertEqual(self.git("status", "--porcelain", cwd=self.path), "")
        self.assertEqual([i["issue"] for i in json.loads(self.state.read_text())["issues"]], [1, 3])

    def test_a_conflict_git_marks_on_no_file_is_left_out_too(self):
        # A folder one branch split in two, where another adds a file: `git diff --diff-filter=U` lists nothing.
        (self.clone / "z").mkdir()
        self.commit("main", {"z/f1": "one\n" * 9, "z/f2": "two\n" * 9})
        self.git("switch", "-q", "-c", "fix/5-split")
        for folder, name in (("x", "f1"), ("y", "f2")):
            (self.clone / folder).mkdir()
            self.git("mv", f"z/{name}", f"{folder}/{name}")
        self.git("commit", "-q", "-m", "split")
        self.git("push", "-q", "origin", "fix/5-split")
        self.git("switch", "-q", "main")
        self.commit("fix/6-adds", {"z/n": "new\n"})
        out = self.combine("5=fix/5-split", "6=fix/6-adds", C)
        self.assertEqual(out.returncode, 0, out)
        self.assertIn("left out #6 fix/6-adds: conflicts in z/n\n", out.stdout)
        self.assertEqual(self.git("status", "--porcelain", cwd=self.path), "")
        self.assertTrue((self.path / "c.txt").exists())

    def test_a_conflict_in_a_name_that_is_not_utf8_is_left_out_too(self):
        name = os.fsdecode(b"caf\xe9")
        self.commit("fix/1-a", {name: "one\n"})
        self.commit("fix/2-b", {name: "two\n"})
        out = self.combine(A, B, C)
        self.assertEqual(out.returncode, 0, out)
        self.assertIn("left out #2 fix/2-b: conflicts in caf", out.stdout)
        self.assertTrue((self.path / "c.txt").exists())

    def test_all_conflicting_exits_1(self):
        self.commit("fix/1-a", {"shared.txt": "one\n"})
        self.commit("main", {"shared.txt": "main moved\n"})
        out = self.combine(A)
        self.assertEqual(out.returncode, 1, out)
        self.assertEqual(out.stdout.splitlines()[0], "left out #1 fix/1-a: conflicts in shared.txt")
        self.assertEqual(json.loads(self.state.read_text())["issues"], [])

    # Case 3

    def test_check_passes_at_once_and_names_what_moved(self):
        self.combine(A, B)
        out = self.run_it("check")
        self.assertEqual((out.returncode, out.stdout), (0, "unchanged: main and 2 branch(es)\n"))

        old, new = self.sha("fix/2-b"), self.commit("fix/2-b", {"b.txt": "again\n"})
        out = self.run_it("check")
        self.assertEqual((out.returncode, out.stdout), (1, f"moved: #2 fix/2-b {old[:7]} -> {new[:7]}\n"))

        self.combine(A, B)
        new = self.commit("main", {"other.txt": "x\n"})
        out = self.run_it("check")
        self.assertEqual((out.returncode, out.stdout), (1, f"moved: main {self.base[:7]} -> {new[:7]}\n"))

    def test_check_sees_a_push_made_from_elsewhere_and_a_deleted_branch(self):
        self.combine(A, B)
        self.git("clone", "-q", "origin.git", "other", cwd=self.tmp)
        self.git("push", "-q", "origin", "origin/fix/1-a:main", cwd=self.tmp / "other")
        self.git("push", "-q", "origin", ":fix/2-b", cwd=self.tmp / "other")
        out = self.run_it("check")
        self.assertEqual(out.returncode, 1)
        self.assertEqual(out.stdout.splitlines(), [
            f"moved: main {self.base[:7]} -> {self.sha('fix/1-a')[:7]}",
            f"moved: #2 fix/2-b {self.sha('fix/2-b')[:7]} -> not on origin"])

    def test_check_does_not_look_at_a_branch_that_was_left_out(self):
        self.commit("fix/1-a", {"shared.txt": "one\n"})
        self.commit("fix/2-b", {"shared.txt": "two\n"})
        self.combine(A, B)
        self.commit("fix/2-b", {"shared.txt": "fixed\n"})
        self.assertEqual(self.run_it("check").returncode, 0)

    # Case 4

    def test_verify_passes_after_each_branch_is_squash_merged(self):
        self.combine(A, B, C)
        for branch in ("fix/1-a", "fix/2-b", "fix/3-c"):
            self.assertEqual(self.run_it("verify").returncode, 1, branch)
            self.squash(branch)
        out = self.run_it("verify")
        tree = self.sha("main^{tree}")
        self.assertEqual((out.returncode, out.stdout),
                         (0, f"same files: main {self.sha('main')[:7]} is the tested tree {tree[:7]}\n"))
        self.assertNotEqual(self.sha("main"), json.loads(self.state.read_text())["commit"])

    def test_verify_names_what_landed_in_between(self):
        self.combine(A, B)
        self.squash("fix/1-a")
        self.commit("main", {"stranger.txt": "x\n"})
        self.squash("fix/2-b")
        out = self.run_it("verify")
        self.assertEqual(out.returncode, 1)
        self.assertTrue(out.stdout.endswith(": stranger.txt\n"), out.stdout)

    def test_verify_names_at_most_20_files(self):
        self.combine(A)
        self.squash("fix/1-a")
        self.commit("main", {f"f{n:02}.txt": "x\n" for n in range(20)})
        self.assertTrue(self.run_it("verify").stdout.endswith(", f18.txt, f19.txt\n"))
        self.commit("main", {"f20.txt": "x\n", "f21.txt": "x\n"})
        self.assertTrue(self.run_it("verify").stdout.endswith(", f18.txt, f19.txt and 2 more\n"))

    # Case 5

    def test_a_second_combine_reuses_the_worktree_from_the_new_base(self):
        self.combine(A, B)
        (self.clone / ".git" / "info" / "exclude").write_text("built/\n")
        (self.path / "built").mkdir()
        (self.path / "built" / "kept").write_text("x\n")
        new = self.commit("main", {"shared.txt": "newer\n"})
        out = self.combine(C)
        self.assertEqual(out.returncode, 0, out)
        self.assertIn(f"on main {new[:7]} in ", out.stdout)
        self.assertEqual(sorted(p.name for p in self.path.glob("*.txt")), ["c.txt", "shared.txt"])
        self.assertEqual((self.path / "shared.txt").read_text(), "newer\n")
        self.assertTrue((self.path / "built" / "kept").exists())

    def test_output_that_only_a_dropped_branch_ignored_does_not_block_the_next_batch(self):
        self.commit("fix/1-a", {".gitignore": "built/\n"})
        self.combine(A, B)
        (self.path / "built").mkdir()
        (self.path / "built" / "output").write_text("x\n")
        for _ in range(2):
            self.assertEqual(self.combine(B).returncode, 0)
            self.assertFalse((self.path / "built").exists())

    def test_a_landing_folder_that_was_deleted_is_made_again(self):
        self.combine(A)
        subprocess.run(["rm", "-r", str(self.path)], check=True)
        self.assertEqual(self.combine(B).returncode, 0)
        self.assertTrue((self.path / "b.txt").exists())

    def test_a_dirty_landing_worktree_is_refused_and_left_alone(self):
        for name in ("a.txt", "untracked.txt"):
            with self.subTest(file=name):
                self.assertEqual(self.combine(A).returncode, 0)
                (self.path / name).write_text("someone's work\n")
                for args in (COMBINE_B, ("clean",)):
                    self.assert_refused("holds uncommitted changes", *args)
                    self.assertEqual((self.path / name).read_text(), "someone's work\n")
                self.git("stash", "-q", "-u", cwd=self.path)

    def test_a_landing_path_on_a_branch_is_refused_and_left_alone(self):
        self.combine(A)
        self.git("switch", "-q", "-c", "someones", cwd=self.path)
        for args in (COMBINE_B, ("clean",)):
            self.assert_refused("is on branch someones", *args)

    def test_a_folder_that_is_no_worktree_is_refused_and_left_alone(self):
        self.git("clone", "-q", "origin.git", str(self.path), cwd=self.tmp)
        for args in (COMBINE_B, ("clean",)):
            self.assert_refused("is not a worktree of this repo", *args)

    # Case 7

    def test_refusals_change_nothing(self):
        self.combine(A)
        self.assert_refused("fix/4-gone is not on origin", *COMBINE_B, "--issue", "4=fix/4-gone")
        self.assert_refused("#2 is given twice", *COMBINE_B, "--issue", C, "--issue", "2=fix/1-a")
        self.assert_refused("gone is not on origin", "combine", "--base", "gone", "--issue", B)

    def test_a_fetch_that_fails_is_refused(self):
        self.combine(A)
        self.git("remote", "set-url", "origin", str(self.tmp / "nowhere.git"))
        for args in (COMBINE_B, ("check",), ("verify",)):
            self.assert_refused("git ls-remote: fatal: ", *args)

    def test_outside_a_repository_is_refused(self):
        self.combine(A)
        for args in (COMBINE_B, ("check",), ("verify",), ("clean",)):
            self.assert_refused("not a git repository", *args, cwd=self.tmp)

    def test_check_and_verify_need_a_state(self):
        for args in (("check",), ("verify",)):
            self.assert_refused("nothing is combined", *args)
        self.combine(A)
        self.state.write_text("{")
        self.assert_refused("nothing is combined", "check")

    def test_verify_without_the_base_on_origin_is_refused(self):
        self.combine(A)
        self.git("config", "receive.denyDeleteCurrent", "ignore", cwd=self.tmp / "origin.git")
        self.git("push", "-q", "origin", ":main")
        self.assert_refused("main is not on origin", "verify")
        self.assertIn("moved: main", self.run_it("check").stdout)

    def test_an_issue_needs_a_number_and_a_branch(self):
        for bad in ("fix/1-a", "x=fix/1-a", "1="):
            out = self.combine(bad)
            self.assertEqual(out.returncode, 2)
            self.assertIn("expected <number>=<branch>", out.stderr)

    def test_the_commands_name_what_is_missing(self):
        for args, words in (((), "command"), (("combine", "--issue", A), "--base"),
                            (("combine", "--base", "main"), "--issue")):
            out = self.run_it(*args)
            self.assertEqual(out.returncode, 2)
            self.assertIn(f"the following arguments are required: {words}", out.stderr)

    def test_a_merge_that_fails_without_a_conflict_is_not_called_one(self):
        self.combine(A)
        self.git("switch", "-q", "--orphan", "fix/4-other")
        self.commit_unrelated()
        out = self.combine(B, "4=fix/4-other")
        self.assertEqual(out.returncode, 2, out)
        self.assertIn("#4 fix/4-other did not merge: ", out.stderr)
        self.assertIn("unrelated histories", out.stderr)
        self.assertNotIn("left out", out.stdout)
        # What the earlier combine wrote no longer describes the tree.
        self.assertFalse(self.state.exists())
        self.assertEqual(self.combine(B).returncode, 0)

    def commit_unrelated(self):
        (self.clone / "d.txt").write_text("d\n")
        self.git("add", "d.txt")
        self.git("commit", "-q", "-m", "unrelated")
        self.git("push", "-q", "origin", "fix/4-other")
        self.git("switch", "-q", "main")

    # Case 8

    def test_clean_removes_the_worktree_and_the_state(self):
        self.combine(A)
        out = self.run_it("clean")
        self.assertEqual((out.returncode, out.stdout), (0, f"removed {self.path}\n"))
        self.assertFalse(self.path.exists())
        self.assertFalse(self.state.exists())
        self.assertNotIn("landing", self.git("worktree", "list"))
        out = self.run_it("clean")
        self.assertEqual((out.returncode, out.stdout), (0, ""))

    def test_clean_from_inside_the_landing_worktree(self):
        self.combine(A)
        out = self.run_it("clean", cwd=self.path)
        self.assertEqual((out.returncode, out.stderr), (0, ""))
        self.assertFalse(self.path.exists())
        self.assertFalse(self.state.exists())

    def test_combine_from_a_folder_the_new_base_does_not_have(self):
        (self.clone / "sub").mkdir()
        self.commit("fix/1-a", {"sub/x.txt": "x\n"})
        self.combine(A)
        out = self.combine(B, cwd=self.path / "sub")
        self.assertEqual((out.returncode, out.stderr), (0, ""))
        self.assertEqual([i["issue"] for i in json.loads(self.state.read_text())["issues"]], [2])

    # Case 9

    def test_from_an_issues_worktree_it_uses_the_main_worktrees_path(self):
        own = self.tmp / "clone-wt-1"
        self.git("worktree", "add", "-q", str(own), "fix/1-a")
        self.assertEqual(self.combine(A, B, cwd=own).returncode, 0)
        self.assertTrue((self.path / "b.txt").exists())
        self.assertTrue(self.state.exists())
        self.assertFalse((self.tmp / "clone-wt-1-wt-landing").exists())
        self.assertEqual(self.run_it("check", cwd=own).returncode, 0)
        self.assertEqual(self.run_it("clean", cwd=own).returncode, 0)
        self.assertFalse(self.path.exists())


if __name__ == "__main__":
    unittest.main()
