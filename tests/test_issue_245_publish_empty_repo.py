"""Reproduction of #245: publish fails on a repo whose branch holds no commit over its base.

In heal-207-e09b (FlowNestFR/flownest-specs#207, 0.74.0), the issue block says `repos = [api, web]` but the remedy
only touches `api`: the developer of `web` reports "No web task" and commits nothing. `publish` pushes both repos,
opens the PR of `api`, then `open_pull_request` asks GitHub for a PR of `web`, which refuses it ("No commits between
main and fix/207-..."): the run escalates `action.error`, and a retry fails the same way.

The test plays the action on a real local git repo (a bare origin in a temporary folder, never GitHub): the run's
branch holds no commit over `origin/main`.
"""

import subprocess
import tempfile
import unittest
from pathlib import Path

from runwright import actions
from tests.test_actions import _ctx

BRANCH = "fix/245-empty"


def _git(*args, cwd):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)


class TestPublishOfARepoWithoutCommit(unittest.TestCase):

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        origin, self.worktree = root / "origin.git", root / "web"
        _git("init", "--bare", "-b", "main", str(origin), cwd=root)
        _git("clone", str(origin), str(self.worktree), cwd=root)
        for key, value in (("user.name", "t"), ("user.email", "t@t"), ("commit.gpgsign", "false")):
            _git("config", key, value, cwd=self.worktree)
        _git("commit", "--allow-empty", "-m", "base", cwd=self.worktree)
        _git("push", "-u", "origin", "main", cwd=self.worktree)
        _git("checkout", "-b", BRANCH, cwd=self.worktree)

    def test_publish_opens_no_pull_request_for_a_branch_without_commit_over_its_base(self):
        ctx = _ctx(context={"repos": {"app": {"branch": BRANCH, "worktree": str(self.worktree)}}})
        self.assertEqual("ok", actions.push(ctx).result)

        result = actions.open_pull_request(ctx)

        self.assertEqual("ok", result.result)
        self.assertEqual({}, ctx.ports.code_host.prs,
                         "the branch holds no commit over origin/main (the developer had no task in this repo), "
                         "yet open_pull_request asks the code host for a pull request: GitHub refuses it with "
                         "'No commits between main and <branch>' and publish escalates action.error")


if __name__ == "__main__":
    unittest.main()
