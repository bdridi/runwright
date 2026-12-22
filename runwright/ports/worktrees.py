"""The worktrees port: the folder where a run works on its branch (ADR 0009)."""

from typing import Protocol


class Worktrees(Protocol):
    def create(self, repo_path: str, branch: str, group: str) -> str: ...  # the path of the branch's worktree
    def remove(self, path: str) -> None: ...  # already gone: nothing to do
