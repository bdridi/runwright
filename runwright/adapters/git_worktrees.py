"""Git adapter of the worktrees port: a worktree is `<root>/<group>/<branch, slashes as dashes>` (ADR 0009).

The branch is exactly the one asked for, never a suffixed one: a branch that has a worktree gets it back, a branch
that exists is taken as it is, a new one starts from the remote head of the default branch.
"""

import fcntl
import os
import shlex
import subprocess
from contextlib import contextmanager
from pathlib import Path

GIT_TIMEOUT_SECONDS = 300
FETCH_ATTEMPTS = 3


class WorktreeError(Exception):
    """A worktree git did not create or remove; the message says why, in English."""


def _git(args: list[str], cwd: str) -> tuple[int, str]:
    """Run git in `cwd` and return (exit code, merged output), in English whatever the machine's language."""
    try:
        done = subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True, timeout=GIT_TIMEOUT_SECONDS,
                              env={**os.environ, "LC_ALL": "C"})
    except FileNotFoundError:
        raise WorktreeError("the git CLI was not found on PATH") from None
    except subprocess.TimeoutExpired:
        return 124, f"timeout after {GIT_TIMEOUT_SECONDS}s"
    return done.returncode, done.stdout + done.stderr


class GitWorktrees:
    def __init__(self, root, run=_git):
        self._root = Path(os.path.abspath(root))
        self._run = run

    def create(self, repo_path, branch, group):
        path = self._target(group, branch)
        with self._locked():
            self._forget_deleted_folders(repo_path)
            if living := self._worktree_of(repo_path, branch):
                return living
            self._check_free(repo_path, path)
            self._fetch(repo_path)
            return self._add(repo_path, branch, path)

    def keeps(self, path):
        return os.path.isdir(path) and not Path(os.path.realpath(path)).is_relative_to(os.path.realpath(self._root))

    def remove(self, path):
        """Remove the worktree, uncommitted files included; its branch stays. Never one outside Runwright's folder."""
        if not os.path.isdir(path) or self.keeps(path):
            return
        code, output = self._run(["worktree", "remove", "--force", path], path)
        if code != 0 and os.path.isdir(path) and "is not a working tree" not in output:
            raise WorktreeError(f"git worktree remove failed on {path}: {output.strip()}")

    # ---------- the details ----------

    @contextmanager
    def _locked(self):
        """One creation at a time on the machine: two fetches of one clone fail on the ref they both move."""
        self._root.mkdir(parents=True, exist_ok=True)
        with open(self._root / ".lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)  # given back when the file closes, even by a process that dies
            yield

    def _target(self, group: str, branch: str) -> str:
        return str(self._root / group / branch.replace("/", "-"))

    def _forget_deleted_folders(self, repo: str) -> None:
        """A folder deleted by hand leaves an entry git would still take for the worktree of its branch."""
        self._must(["worktree", "prune"], repo)

    def _worktree_of(self, repo: str, branch: str) -> str | None:
        """The path of the worktree the branch is checked out in, wherever it is; None if it has none."""
        clone, *linked = self._entries(repo)
        if _holds(clone, branch):
            raise WorktreeError(f"branch {branch} is checked out in the clone itself, {_path(clone)}: "
                                f"check out another branch there, then retry")
        found = next((entry for entry in linked if _holds(entry, branch)), None)
        if found is None:
            return None
        if _is_unfinished(found):
            raise WorktreeError(f"the worktree {_path(found)} of branch {branch} was never finished: clear it with "
                                f"`git -C {shlex.quote(_path(clone))} worktree remove --force --force "
                                f"{shlex.quote(_path(found))}`, then retry")
        return _path(found)

    def _check_free(self, repo: str, path: str) -> None:
        """Refuse a target folder that holds something: git would create the branch, then fail."""
        if any(_is_detached(entry) and _same_folder(_path(entry), path) for entry in self._entries(repo)):
            raise WorktreeError(f"{path} is a worktree on no branch, in the middle of a rebase or of a detached "
                                f"checkout: finish or abort what is in progress there, then retry")
        if os.path.lexists(path) and not (os.path.isdir(path) and not os.listdir(path)):
            raise WorktreeError(f"{path} already exists and is not the worktree of this branch: move it away, "
                                f"then retry")

    def _entries(self, repo: str) -> list[list[str]]:
        """What git lists: the lines of each worktree, the clone first."""
        listing = self._must(["worktree", "list", "--porcelain"], repo)
        return [entry.splitlines() for entry in listing.strip().split("\n\n")]

    def _fetch(self, repo: str, attempts: int = FETCH_ATTEMPTS) -> None:
        """Fetch, again when another run's fetch of the same clone, outside the lock, moved the ref first."""
        try:
            self._must(["fetch", "origin"], repo)
        except WorktreeError as error:
            if "; cannot create" in str(error):  # `feat` against `feat/12-x`: no other try will pass
                raise WorktreeError(f"a branch origin no longer has blocks the fetch: drop it with "
                                    f"`git -C {shlex.quote(repo)} remote prune origin`, then retry ({error})") from None
            if attempts == 1 or "cannot lock ref" not in str(error):
                raise
            self._fetch(repo, attempts - 1)

    def _add(self, repo: str, branch: str, path: str) -> str:
        """Add the worktree of the branch; if git refuses because the branch got one meanwhile, that one."""
        try:
            self._add_as_it_stands(repo, branch, path)
        except WorktreeError:
            if living := self._worktree_of(repo, branch):
                return living
            raise
        return path

    def _add_as_it_stands(self, repo: str, branch: str, path: str) -> None:
        if self._is_local(repo, branch):
            self._add_existing(repo, branch, path)
        elif self._is_on_origin(repo, branch):
            self._add_tracking(repo, branch, path)
        else:
            self._add_new(repo, branch, path)

    def _is_local(self, repo: str, branch: str) -> bool:
        return self._run(["show-ref", "--verify", "--quiet", f"refs/heads/{branch}"], repo)[0] == 0

    def _is_on_origin(self, repo: str, branch: str) -> bool:
        """Asked to origin itself: the clone keeps `origin/<branch>` after the branch was deleted there."""
        ref = f"refs/heads/{branch}"
        listing = self._must(["ls-remote", "--heads", "origin", ref], repo)
        return any(line.endswith(f"\t{ref}") for line in listing.splitlines())

    def _add_existing(self, repo: str, branch: str, path: str) -> None:
        self._must(["worktree", "add", path, branch], repo)

    def _add_tracking(self, repo: str, branch: str, path: str) -> None:
        self._must(["worktree", "add", "--track", "-b", branch, path, f"origin/{branch}"], repo)

    def _add_new(self, repo: str, branch: str, path: str) -> None:
        self._must(["worktree", "add", "--no-track", "-b", branch, path, self._default_ref(repo)], repo)

    def _default_ref(self, repo: str) -> str:
        """`origin/<default branch>`: read in the clone, else `origin/main`."""
        code, output = self._run(["symbolic-ref", "--short", "refs/remotes/origin/HEAD"], repo)
        return output.strip() if code == 0 and output.strip() else "origin/main"

    def _must(self, args: list[str], cwd: str) -> str:
        """The output of a git command that has to succeed."""
        code, output = self._run(args, cwd)
        if code != 0:
            raise WorktreeError(f"git {' '.join(args)} failed in {cwd}: {output.strip()}")
        return output


def _same_folder(one: str, other: str) -> bool:
    return os.path.realpath(one) == os.path.realpath(other)


# --- one entry of `git worktree list --porcelain` ----------------------------------------------

def _path(entry: list[str]) -> str:
    return next(line for line in entry if line.startswith("worktree ")).removeprefix("worktree ")


def _holds(entry: list[str], branch: str) -> bool:
    return f"branch refs/heads/{branch}" in entry


def _is_detached(entry: list[str]) -> bool:
    return "detached" in entry


def _is_unfinished(entry: list[str]) -> bool:
    """git was killed while it filled the folder: the entry kept git's own lock."""
    return "locked initializing" in entry
