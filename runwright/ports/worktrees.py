"""The worktrees port: the folder where a run works on its branch (ADR 0009)."""

from typing import Protocol

NOT_OURS = "not one of Runwright's worktrees"  # why a worktree is kept, as the reports say it


class Worktrees(Protocol):
    def create(self, repo_path: str, branch: str, group: str) -> str: ...  # the path of the branch's worktree
    def keeps(self, path: str) -> bool: ...  # True: it is outside Runwright's folder, `remove` leaves it in place
    def remove(self, path: str) -> None: ...  # already gone, or kept: nothing to do
