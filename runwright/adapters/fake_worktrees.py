"""The fake of the worktrees port: paths in memory, no folder and no git."""


class FakeWorktrees:
    def __init__(self):
        self.worktrees: list[str] = []
        self.groups: dict[str, str] = {}  # path -> the group it was asked under

    def create(self, repo_path, branch, group):
        path = f"{repo_path}/.worktrees/{branch}"
        if path not in self.worktrees:
            self.worktrees.append(path)
        self.groups[path] = group
        return path

    def remove(self, path):
        self.worktrees = [p for p in self.worktrees if p != path]
