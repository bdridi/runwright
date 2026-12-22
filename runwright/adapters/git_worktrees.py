"""Git adapter of the worktrees port: a worktree is `<root>/<group>/<branch, slashes as dashes>` (ADR 0009).

The branch is exactly the one asked for: git creates it from the remote head of the default branch.
"""

import os
import subprocess
from pathlib import Path

GIT_TIMEOUT_SECONDS = 300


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
        self._fetch(repo_path)
        self._add_new(repo_path, branch, path)
        return path

    # ---------- the details ----------

    def _target(self, group: str, branch: str) -> str:
        return str(self._root / group / branch.replace("/", "-"))

    def _fetch(self, repo: str) -> None:
        self._must(["fetch", "origin"], repo)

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
