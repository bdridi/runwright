"""The git adapter of the worktrees port: real git, in temporary folders (a bare `origin`, a clone); never GitHub."""

import os
import subprocess
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from runwright.adapters.git_worktrees import GitWorktrees, WorktreeError, _git

BRANCH = "feat/12-sign-in"


def git(cwd, *args) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if done.returncode:
        raise AssertionError(f"git {' '.join(args)}: {done.stdout}{done.stderr}")
    return done.stdout.strip()


class WorktreesOfAClone(unittest.TestCase):
    """A bare `origin` with one commit on `main`, its clone, and the folder of the worktrees, all temporary."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.origin, self.root = self.tmp / "origin.git", self.tmp / "home" / "worktrees"
        git(self.tmp, "init", "-q", "--bare", "-b", "main", self.origin)
        self.clone = self._clone("clone")
        self._commit(self.clone, "base")
        git(self.clone, "push", "-q", "origin", "HEAD:main")
        git(self.clone, "remote", "set-head", "origin", "-a")
        self.worktrees = GitWorktrees(self.root)

    def _clone(self, name) -> Path:
        git(self.tmp, "clone", "-q", self.origin, name)
        clone = self.tmp / name
        for key, value in (("user.email", "t@t"), ("user.name", "t"), ("commit.gpgsign", "false")):
            git(clone, "config", key, value)
        return clone

    def _commit(self, folder, content) -> str:
        (Path(folder) / "f.txt").write_text(content)
        git(folder, "add", "f.txt")
        git(folder, "commit", "-q", "-m", content)
        return git(folder, "rev-parse", "HEAD")

    def _pushed_from_elsewhere(self, branch) -> str:
        """A commit that reached `branch` on origin from another clone: this clone has not fetched it."""
        other = self._clone(f"other-{branch.replace('/', '-')}")
        sha = self._commit(other, f"on {branch}")
        git(other, "push", "-q", "origin", f"HEAD:{branch}")
        return sha

    def create(self, branch=BRANCH, group="orchard") -> str:
        return self.worktrees.create(str(self.clone), branch, group)

    def head(self, path) -> str:
        return git(path, "rev-parse", "HEAD")

    def branches(self, pattern=f"{BRANCH}*") -> list[str]:
        return git(self.clone, "branch", "--list", pattern, "--format=%(refname:short)").split()


class TestCreateFromTheRemoteHead(WorktreesOfAClone):
    """C1: git alone creates the worktree, in Runwright's folder, on the asked branch."""

    def test_the_worktree_is_in_the_folder_of_its_group_on_the_asked_branch(self):
        path = self.create()

        self.assertEqual(str(self.root / "orchard" / "feat-12-sign-in"), path)
        self.assertEqual(BRANCH, git(path, "branch", "--show-current"))

    def test_a_group_may_name_the_project_then_the_repo(self):
        self.assertEqual(str(self.root / "orchard" / "api" / "feat-12-sign-in"), self.create(group="orchard/api"))

    def test_a_new_branch_starts_from_the_remote_head_not_from_the_last_fetch(self):
        latest = self._pushed_from_elsewhere("main")

        self.assertEqual(latest, self.head(self.create()))

    def test_a_new_branch_tracks_nothing(self):
        path = self.create()

        self.assertEqual("", git(path, "for-each-ref", "--format=%(upstream)", f"refs/heads/{BRANCH}"))

    def test_without_an_origin_head_the_branch_starts_from_origin_main(self):
        git(self.clone, "remote", "set-head", "origin", "--delete")

        self.assertEqual(git(self.clone, "rev-parse", "origin/main"), self.head(self.create()))

    def test_a_default_branch_that_is_not_main_is_the_one_of_origin(self):
        latest = self._pushed_from_elsewhere("trunk")
        git(self.origin, "symbolic-ref", "HEAD", "refs/heads/trunk")
        git(self.clone, "fetch", "-q", "origin")
        git(self.clone, "remote", "set-head", "origin", "-a")

        self.assertEqual(latest, self.head(self.create()))

    def test_a_fetch_that_fails_refuses_the_creation(self):
        git(self.clone, "remote", "remove", "origin")

        with self.assertRaisesRegex(WorktreeError, "git fetch origin.*failed.*'origin' does not appear"):
            self.create()

        self.assertEqual([], self.branches())

    def test_a_relative_folder_is_the_one_of_the_caller_not_of_the_repository(self):
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.tmp)

        path = GitWorktrees("home/worktrees").create(str(self.clone), BRANCH, "orchard")

        self.assertTrue(os.path.isabs(path))
        self.assertTrue(os.path.samefile(self.root / "orchard" / "feat-12-sign-in", path))


class TestABranchThatExistsKeepsItsName(WorktreesOfAClone):
    """C2: never a suffixed branch, never a branch started again."""

    def test_a_branch_that_has_a_worktree_gets_it_back(self):
        path = self.create()
        work = self._commit(path, "work in progress")

        again = self.create()

        self.assertTrue(os.path.samefile(path, again), again)
        self.assertEqual([BRANCH], self.branches())
        self.assertEqual(work, self.head(again))

    def test_the_worktree_of_a_branch_is_given_back_wherever_it_is(self):
        path = self.create()

        self.assertTrue(os.path.samefile(path, self.create(group="elsewhere")))

    def test_a_branch_whose_name_starts_like_another_is_another_branch(self):
        self.assertNotEqual(self.create(), self.create(f"{BRANCH}-again"))

    def test_a_local_branch_without_a_worktree_keeps_its_commits(self):
        git(self.clone, "checkout", "-q", "-b", BRANCH)
        work = self._commit(self.clone, "older work")
        git(self.clone, "checkout", "-q", "main")

        path = self.create()

        self.assertEqual((BRANCH, work), (git(path, "branch", "--show-current"), self.head(path)))
        self.assertEqual([BRANCH], self.branches())

    def test_a_branch_only_origin_has_is_tracked_from_its_remote_head(self):
        work = self._pushed_from_elsewhere(BRANCH)

        path = self.create()

        self.assertEqual((BRANCH, work), (git(path, "branch", "--show-current"), self.head(path)))
        self.assertEqual(f"origin/{BRANCH}", git(path, "rev-parse", "--abbrev-ref", "@{upstream}"))

    def test_a_branch_checked_out_in_the_clone_itself_is_refused(self):
        git(self.clone, "checkout", "-q", "-b", BRANCH)

        with self.assertRaisesRegex(WorktreeError, f"{BRANCH} is checked out in the clone .*{self.clone}.*check out"):
            self.create()

    def test_a_folder_that_holds_something_else_is_refused_and_left_as_it_is(self):
        taken = self.root / "orchard" / "feat-12-sign-in"
        taken.mkdir(parents=True)
        (taken / "notes.txt").write_text("mine")

        with self.assertRaisesRegex(WorktreeError, f"{taken} already exists.*move it away"):
            self.create()

        self.assertEqual([], self.branches())
        self.assertEqual("mine", (taken / "notes.txt").read_text())

    def test_two_branches_that_want_the_same_folder_do_not_share_it(self):
        self.create("feat/12-sign-in")

        with self.assertRaisesRegex(WorktreeError, "already exists"):
            self.create("feat-12/sign-in")

        self.assertEqual([], self.branches("feat-12/*"))

    def test_an_empty_folder_is_used(self):
        (self.root / "orchard" / "feat-12-sign-in").mkdir(parents=True)

        self.assertEqual(BRANCH, git(self.create(), "branch", "--show-current"))

    def test_a_worktree_git_did_not_finish_is_refused_with_the_command_that_clears_it(self):
        """git killed while it fills the folder leaves the branch, its worktree, and every file seen as deleted."""
        path = self.create()
        git(self.clone, "worktree", "lock", "--reason", "initializing", path)

        with self.assertRaisesRegex(WorktreeError, "never finished") as refusal:
            self.create()

        command = str(refusal.exception).split("`")[1]
        subprocess.run(command, shell=True, check=True, capture_output=True)
        self.assertEqual("base", (Path(self.create()) / "f.txt").read_text())


class TestAnAddThatFails(WorktreesOfAClone):
    """`git worktree add` that fails: git's words, unless the branch got its worktree meanwhile."""

    def test_the_worktree_made_meanwhile_is_given_back(self):
        elsewhere = self.tmp / "elsewhere"

        def overtaken(args, cwd):
            if args[:2] == ["worktree", "add"]:
                git(self.clone, "worktree", "add", "-q", "-b", BRANCH, elsewhere)
            return _git(args, cwd)
        self.worktrees = GitWorktrees(self.root, run=overtaken)

        self.assertTrue(os.path.samefile(elsewhere, self.create()))

    def test_else_the_words_of_git_are_reported(self):
        def full(args, cwd):
            return (128, "fatal: No space left on device") if args[:2] == ["worktree", "add"] else _git(args, cwd)
        self.worktrees = GitWorktrees(self.root, run=full)

        with self.assertRaisesRegex(WorktreeError, "No space left on device"):
            self.create()


class TestGitItself(unittest.TestCase):
    def test_a_machine_without_git_says_so(self):
        with unittest.mock.patch.dict(os.environ, {"PATH": "/nowhere"}):
            with self.assertRaisesRegex(WorktreeError, "the git CLI was not found on PATH"):
                GitWorktrees("/nowhere/worktrees").create("/nowhere/clone", BRANCH, "orchard")


if __name__ == "__main__":
    unittest.main()
