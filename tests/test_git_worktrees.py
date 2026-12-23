"""The git adapter of the worktrees port: real git, in temporary folders (a bare `origin`, a clone); never GitHub."""

import functools
import multiprocessing
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
import unittest.mock
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from runwright import cli, workspace
from runwright.adapters.fake_code_host import FakeCodeHost
from runwright.adapters.fake_mail import FakeMail
from runwright.adapters.git_worktrees import FETCH_ATTEMPTS, TIMED_OUT, GitWorktrees, WorktreeError, _git
from runwright.adapters.sqlite_store import SqliteStore
from runwright.engine import Ports
from tests import no_real_window  # noqa: F401 (no test of this module reaches a real application)

BRANCH = "feat/12-sign-in"


def git(cwd, *args) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if done.returncode:
        raise AssertionError(f"git {' '.join(args)}: {done.stdout}{done.stderr}")
    return done.stdout.strip()


def new_clone(origin, folder) -> Path:
    git(origin, "clone", "-q", origin, folder)
    for key, value in (("user.email", "t@t"), ("user.name", "t"), ("commit.gpgsign", "false")):
        git(folder, "config", key, value)
    return folder


def commit(folder, content) -> str:
    (Path(folder) / "f.txt").write_text(content)
    git(folder, "add", "f.txt")
    git(folder, "commit", "-q", "-m", content)
    return git(folder, "rev-parse", "HEAD")


@functools.cache
def _model() -> tempfile.TemporaryDirectory:
    """The folder `origin_and_clone` copies: made once, each git command costs; removed at the end of the process."""
    model = tempfile.TemporaryDirectory()
    folder = Path(model.name)
    origin = folder / "origin.git"
    git(folder, "init", "-q", "--bare", "-b", "main", origin)
    clone = new_clone(origin, folder / "clone")
    commit(clone, "base")
    git(clone, "push", "-q", "origin", "HEAD:main")
    git(clone, "remote", "set-head", "origin", "-a")
    return model


def origin_and_clone(folder: Path) -> tuple[Path, Path]:
    """In `folder`, a bare `origin` with one commit on `main`, and its clone."""
    shutil.copytree(_model().name, folder, dirs_exist_ok=True)
    origin, clone = folder / "origin.git", folder / "clone"
    git(clone, "remote", "set-url", "origin", origin)
    return origin, clone


class WorktreesOfAClone(unittest.TestCase):
    """A bare `origin`, its clone, and the folder of the worktrees, all temporary."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.origin, self.clone = origin_and_clone(self.tmp)
        self.root = self.tmp / "home" / "worktrees"
        self.worktrees = GitWorktrees(self.root)

    def _pushed_from_elsewhere(self, branch) -> str:
        """A commit that reached `branch` on origin from another clone: this clone has not fetched it."""
        other = new_clone(self.origin, self.tmp / f"other-{branch.replace('/', '-')}")
        sha = commit(other, f"on {branch}")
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
        work = commit(path, "work in progress")

        again = self.create()

        self.assertTrue(os.path.samefile(path, again), again)
        self.assertEqual([BRANCH], self.branches())
        self.assertEqual(work, self.head(again))

    def test_the_worktree_of_a_branch_is_given_back_wherever_it_is(self):
        path = self.create()

        self.assertTrue(os.path.samefile(path, self.create(group="elsewhere")))

    def test_a_branch_whose_name_starts_like_another_is_another_branch(self):
        longer = self.create(f"{BRANCH}-again")

        path = self.create()

        self.assertNotEqual(longer, path)
        self.assertEqual(BRANCH, git(path, "branch", "--show-current"))

    def test_a_local_branch_without_a_worktree_keeps_its_commits(self):
        git(self.clone, "checkout", "-q", "-b", BRANCH)
        work = commit(self.clone, "older work")
        git(self.clone, "checkout", "-q", "main")

        path = self.create()

        self.assertEqual((BRANCH, work), (git(path, "branch", "--show-current"), self.head(path)))
        self.assertEqual([BRANCH], self.branches())

    def test_a_branch_only_origin_has_is_tracked_from_its_remote_head(self):
        work = self._pushed_from_elsewhere(BRANCH)

        path = self.create()

        self.assertEqual((BRANCH, work), (git(path, "branch", "--show-current"), self.head(path)))
        self.assertEqual(f"origin/{BRANCH}", git(path, "rev-parse", "--abbrev-ref", "@{upstream}"))

    def test_a_branch_deleted_on_origin_is_a_new_one_not_the_one_of_the_last_fetch(self):
        """The fetch does not prune: `origin/<branch>` stays in the clone, on commits that were rejected."""
        rejected = self._pushed_from_elsewhere(BRANCH)
        git(self.clone, "fetch", "-q", "origin")
        git(self.origin, "branch", "-D", BRANCH)
        latest = self._pushed_from_elsewhere("main")

        path = self.create()

        self.assertEqual((BRANCH, latest), (git(path, "branch", "--show-current"), self.head(path)))
        self.assertEqual("", git(path, "for-each-ref", "--format=%(upstream)", f"refs/heads/{BRANCH}"))
        self.assertEqual(rejected, git(self.clone, "rev-parse", f"origin/{BRANCH}"), "the clone is not pruned")

    def test_a_branch_of_origin_whose_name_ends_like_the_asked_one_is_another_branch(self):
        self._pushed_from_elsewhere(f"old/refs/heads/{BRANCH}")

        path = self.create()

        self.assertEqual(git(self.clone, "rev-parse", "origin/main"), self.head(path))

    def test_an_origin_that_does_not_say_whether_it_has_the_branch_refuses_the_creation(self):
        def unreachable(args, cwd):
            return (128, "fatal: Could not read from remote") if args[0] == "ls-remote" else _git(args, cwd)
        self.worktrees = GitWorktrees(self.root, run=unreachable)

        with self.assertRaisesRegex(WorktreeError, "git ls-remote.*Could not read from remote"):
            self.create()

        self.assertEqual([], self.branches())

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

    def test_a_worktree_in_the_middle_of_a_rebase_is_refused_without_advising_to_move_it(self):
        """git shows it on no branch meanwhile; moved away, the next prune would drop the state of the rebase."""
        path = self.create()
        commit(path, "ours")
        git(self.clone, "push", "-q", "origin", f"{commit(self.clone, 'theirs')}:main")
        with self.assertRaisesRegex(AssertionError, "CONFLICT"):
            git(path, "rebase", "origin/main")

        with self.assertRaisesRegex(WorktreeError, "on no branch.*finish or abort") as refusal:
            self.create()

        self.assertNotIn("move it away", str(refusal.exception))
        git(path, "rebase", "--abort")
        self.assertTrue(os.path.samefile(path, self.create()))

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


class TestRemoveIsSafeToRepeat(WorktreesOfAClone):
    """C3: git removes the worktree; one already gone is not an error; the local branch stays."""

    def listed(self) -> str:
        return git(self.clone, "worktree", "list", "--porcelain")

    def test_the_folder_and_its_entry_go_the_branch_stays(self):
        path = self.create()

        self.worktrees.remove(path)

        self.assertFalse(os.path.exists(path))
        self.assertNotIn("feat-12-sign-in", self.listed())
        self.assertEqual([BRANCH], self.branches())

    def test_removing_twice_is_silent(self):
        path = self.create()

        self.worktrees.remove(path)
        self.worktrees.remove(path)

    def test_a_folder_deleted_by_hand_is_silent_and_the_branch_gets_a_new_worktree(self):
        path = self.create()
        work = commit(path, "committed work")
        shutil.rmtree(path)

        self.worktrees.remove(path)
        again = self.create()

        self.assertEqual((path, work), (again, self.head(again)))
        self.assertEqual("committed work", (Path(again) / "f.txt").read_text())

    def test_a_worktree_with_uncommitted_files_is_removed(self):
        path = self.create()
        (Path(path) / "f.txt").write_text("changed")
        (Path(path) / "untracked.txt").write_text("new")

        self.worktrees.remove(path)

        self.assertFalse(os.path.exists(path))

    def test_a_folder_that_goes_while_git_removes_it_is_silent(self):
        path = self.create()

        def overtaken(args, cwd):
            shutil.rmtree(path)
            return _git(args, cwd)

        GitWorktrees(self.root, run=overtaken).remove(path)

    def test_a_folder_git_does_not_know_as_a_worktree_is_nothing_to_remove_whatever_the_language(self):
        folder = self.clone / "worktrees" / "sub"
        folder.mkdir(parents=True)

        with unittest.mock.patch.dict(os.environ, {"LC_ALL": "fr_FR.UTF-8"}):
            GitWorktrees(self.clone / "worktrees").remove(str(folder))

        self.assertTrue(folder.is_dir())

    def test_a_folder_outside_any_repository_is_refused_and_left_in_place(self):
        folder = self.root / "plain"
        folder.mkdir(parents=True)

        with self.assertRaisesRegex(WorktreeError, "not a git repository"):
            self.worktrees.remove(str(folder))

        self.assertTrue(folder.is_dir())

    def test_the_clone_itself_is_never_removed(self):
        with self.assertRaisesRegex(WorktreeError, "is a main working tree"):
            GitWorktrees(self.tmp).remove(str(self.clone))

        self.assertTrue((self.clone / "f.txt").is_file())


class TestAWorktreeOutsideRunwrightsFolder(WorktreesOfAClone):
    """Director's decision, 2026-12-22: the worktree the director made by hand is used, never removed."""

    def made_by_hand(self, folder) -> Path:
        git(self.clone, "worktree", "add", "-q", "-b", BRANCH, folder)
        (folder / "notes.txt").write_text("not committed")
        return folder

    def assert_kept(self, folder):
        self.assertTrue(self.worktrees.keeps(str(folder)))
        self.worktrees.remove(str(folder))
        self.assertEqual("not committed", (folder / "notes.txt").read_text())
        self.assertIn(str(folder.resolve()), git(self.clone, "worktree", "list", "--porcelain"))

    def test_it_is_given_back_and_left_in_place_with_its_files(self):
        folder = self.made_by_hand(self.tmp / "mine")

        self.assertTrue(os.path.samefile(folder, self.create()))
        self.assert_kept(folder)

    def test_a_folder_whose_path_only_starts_like_the_root_is_outside(self):
        self.assert_kept(self.made_by_hand(self.tmp / "home" / "worktrees-of-mine"))

    def test_a_link_inside_the_root_to_a_worktree_outside_is_outside(self):
        folder = self.made_by_hand(self.tmp / "mine")
        self.root.mkdir(parents=True)
        (self.root / "link").symlink_to(folder)

        self.assertTrue(self.worktrees.keeps(str(self.root / "link")))

    def test_a_worktree_of_ours_is_removed_by_any_path_that_leads_to_it(self):
        """macOS: git lists /private/var/... for a root given as /var/..."""
        (self.tmp / "alias").symlink_to(self.tmp / "home")
        path = self.create()
        by_the_link = GitWorktrees(self.tmp / "alias" / "worktrees")

        self.assertFalse(by_the_link.keeps(os.path.realpath(path)))
        by_the_link.remove(os.path.realpath(path))

        self.assertFalse(os.path.exists(path))

    def test_one_already_gone_is_not_kept(self):
        self.assertFalse(self.worktrees.keeps(str(self.tmp / "gone")))


class TestAFetchAnotherRunOvertakes(WorktreesOfAClone):
    """A run already at work fetches in its worktree (`sync_base`), outside the lock: git refuses the later of two
    fetches that move the same ref."""

    def overtaken(self, times):
        """git, where the first `times` fetches are really overtaken: while origin sends a new commit, the ref the
        fetch is about to move goes to another one. The words of a failed fetch are hidden: they change with git's
        version."""
        self.fetches = 0
        while_sending = self.tmp / "upload-pack"
        while_sending.write_text(f"""#!/bin/sh
git upload-pack "$@"
cd '{self.clone}' && git update-ref refs/remotes/origin/main "$(git commit-tree -m "by another run $$" 'HEAD^{{tree}}')"
""")
        while_sending.chmod(0o755)

        def run(args, cwd):
            if args[0] != "fetch":
                return _git(args, cwd)
            self.fetches += 1
            if self.fetches <= times:
                self._new_commit_on_origin(f"sent to fetch {self.fetches}")
                args = ["-c", f"remote.origin.uploadpack={while_sending}", *args]
            code, output = _git(args, cwd)
            return code, "words of some version of git" if code else output
        self.worktrees = GitWorktrees(self.root, run=run)

    def _new_commit_on_origin(self, message) -> None:
        author = ("-c", "user.name=t", "-c", "user.email=t@t")
        git(self.origin, "update-ref", "refs/heads/main", git(self.origin, *author, "commit-tree", "-m", message,
                                                              "main^{tree}"))

    def test_it_fetches_again(self):
        self.overtaken(times=2)

        path = self.create()

        self.assertEqual(3, self.fetches)
        self.assertEqual(git(self.origin, "rev-parse", "main"), self.head(path))

    def test_a_branch_origin_no_longer_has_that_blocks_the_fetch_is_refused_with_the_command_that_drops_it(self):
        """git cannot hold both `origin/feat` and `origin/feat/12-x`, whatever the number of fetches."""
        for had, has in (("feat", "feat/12-x"), ("fix/9-y", "fix")):
            with self.subTest(f"origin had {had}, it has {has}"):
                git(self.clone, "push", "-q", "origin", f"HEAD:refs/heads/{had}")
                git(self.clone, "fetch", "-q", "origin")
                git(self.origin, "branch", "-D", had)
                git(self.clone, "push", "-q", self.origin, f"HEAD:refs/heads/{has}")
                self.overtaken(times=0)

                with self.assertRaisesRegex(WorktreeError, "origin no longer has") as refusal:
                    self.create(f"chore/{had}")

                self.assertEqual(1, self.fetches)
                command = str(refusal.exception).split("`")[1]
                self.assertEqual(f"git -C {self.clone} remote prune origin", command)
                subprocess.run(command, shell=True, check=True, capture_output=True)
                self.assertTrue(os.path.isdir(self.create(f"chore/{had}")))

    def test_a_branch_origin_no_longer_has_blocks_no_branch_whose_name_only_starts_alike(self):
        git(self.clone, "push", "-q", "origin", "HEAD:refs/heads/feat")
        git(self.clone, "fetch", "-q", "origin")
        git(self.origin, "branch", "-D", "feat")
        git(self.clone, "push", "-q", self.origin, "HEAD:refs/heads/feat-12")
        self.overtaken(times=1)

        self.assertTrue(os.path.isdir(self.create()))
        self.assertEqual(2, self.fetches)

    def test_it_does_not_try_for_ever(self):
        self.overtaken(times=99)

        with self.assertRaisesRegex(WorktreeError, "git fetch origin failed.*words of some version"):
            self.create()

        self.assertEqual(FETCH_ATTEMPTS, self.fetches)

    def test_an_origin_that_does_not_answer_is_not_fetched_again(self):
        self.overtaken(times=0)
        git(self.clone, "remote", "set-url", "origin", self.tmp / "gone.git")

        with self.assertRaisesRegex(WorktreeError, "git fetch origin failed.*words of some version"):
            self.create()

        self.assertEqual(1, self.fetches)

    def test_a_fetch_that_never_ends_asks_origin_nothing_more(self):
        """Each wait is of minutes, and holds the creations of the whole machine."""
        calls = []

        def hangs(args, cwd):
            calls.append(args[0])
            return (TIMED_OUT, "timeout after 300s") if args[0] == "fetch" else _git(args, cwd)
        self.worktrees = GitWorktrees(self.root, run=hangs)

        with self.assertRaisesRegex(WorktreeError, "git fetch origin failed.*timeout after 300s"):
            self.create()

        self.assertEqual(1, calls.count("fetch"))
        self.assertNotIn("ls-remote", calls)


def _create_at_the_same_instant(root, clone, branch, barrier, results) -> None:
    """One process of `TestTwoCreationsAtTheSameInstant`: a run that starts."""
    barrier.wait()
    try:
        results.put((branch, os.path.realpath(GitWorktrees(root).create(clone, branch, "orchard"))))
    except WorktreeError as error:
        results.put((branch, f"refused: {error}"))


class TestTwoCreationsAtTheSameInstant(WorktreesOfAClone):
    """C1: two runs launched in a row; git refuses two fetches of one clone that move the same ref."""

    def created_together(self, branches) -> list[tuple[str, str]]:
        """What each process got, all starting at once, while origin has a commit the clone has not fetched."""
        self._pushed_from_elsewhere("main")
        context = multiprocessing.get_context("spawn")
        barrier, results = context.Barrier(len(branches)), context.Queue()
        runs = [context.Process(target=_create_at_the_same_instant,
                                args=(str(self.root), str(self.clone), branch, barrier, results))
                for branch in branches]
        for run in runs:
            run.start()
        found = [results.get(timeout=60) for _ in runs]
        for run in runs:
            run.join()
        return sorted(found)

    def test_processes_that_create_different_branches_each_get_theirs(self):
        branches = [f"feat/{number}" for number in range(4)]

        folder = os.path.realpath(self.tmp / "home" / "worktrees" / "orchard")
        self.assertEqual([(branch, f"{folder}/{branch.replace('/', '-')}") for branch in branches],
                         self.created_together(branches))

    def test_processes_that_create_the_same_branch_get_the_same_worktree(self):
        found = self.created_together([BRANCH] * 4)

        self.assertEqual(1, len(set(found)), found)
        self.assertEqual([BRANCH], self.branches())

    def test_threads_that_create_the_same_branch_get_the_same_worktree(self):
        with ThreadPoolExecutor(2) as runs:
            paths = list(runs.map(lambda _: os.path.realpath(self.create()), range(2)))

        self.assertEqual(1, len(set(paths)), paths)

    def test_the_second_waits_for_the_first_before_calling_git(self):
        fetching, go_on, second_calls = threading.Event(), threading.Event(), []

        def held(args, cwd):
            if args[0] == "fetch":
                fetching.set()
                go_on.wait(30)
            return _git(args, cwd)

        def recorded(args, cwd):
            second_calls.append(args)
            return _git(args, cwd)

        with ThreadPoolExecutor(2) as runs:
            first = runs.submit(GitWorktrees(self.root, run=held).create, str(self.clone), "feat/1", "orchard")
            self.assertTrue(fetching.wait(30))
            second = runs.submit(GitWorktrees(self.root, run=recorded).create, str(self.clone), "feat/2", "orchard")
            try:
                with self.assertRaises(TimeoutError):
                    second.result(timeout=0.5)
                self.assertEqual([], second_calls)
            finally:
                go_on.set()
            self.assertTrue(os.path.isdir(first.result(30)) and os.path.isdir(second.result(30)))


class TestTheWorkspaceOfAShaping(WorktreesOfAClone):
    """C1, end to end: `runwright workspace` in project `orchard`, git alone, no Orca."""

    def test_it_opens_under_the_project_folder_on_the_branch_it_names_from_the_remote_head(self):
        latest = self._pushed_from_elsewhere("main")
        config = {"project": "acme/orchard", "project_dir": str(self.clone),
                  "repos": [{"name": "orchard", "path": str(self.clone)}]}
        store = SqliteStore(":memory:")
        self.addCleanup(store.close)
        ports = Ports(FakeCodeHost(), FakeMail(), self.worktrees, None, store, config)

        slot = workspace.open_workspace(ports, config, "a request").context["repos"]["orchard"]

        self.assertEqual(self.root / "orchard", Path(slot["worktree"]).parent)
        self.assertRegex(slot["branch"], r"^shape/[0-9a-f]{4}-a-request$")
        self.assertEqual(slot["branch"], git(slot["worktree"], "branch", "--show-current"))
        self.assertEqual(latest, self.head(slot["worktree"]))


class TestTheRealAssembly(unittest.TestCase):
    def test_the_worktrees_are_in_the_folder_of_the_machine(self):
        with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as project:
            with unittest.mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": home}):
                os.environ.pop("RUNWRIGHT_FAKE", None)
                ports, _ = cli.wire_read_only(project)
                self.addCleanup(ports.store.close)

        self.assertIsInstance(ports.worktrees, GitWorktrees)
        self.assertEqual(Path(home).absolute() / "worktrees", ports.worktrees._root)


class TestGitItself(unittest.TestCase):
    def test_a_machine_without_git_says_so(self):
        with tempfile.TemporaryDirectory() as folder, unittest.mock.patch.dict(os.environ, {"PATH": folder}):
            with self.assertRaisesRegex(WorktreeError, "the git CLI was not found on PATH"):
                GitWorktrees(f"{folder}/worktrees").create(folder, BRANCH, "orchard")


if __name__ == "__main__":
    unittest.main()
