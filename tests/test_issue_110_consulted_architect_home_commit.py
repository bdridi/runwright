"""Reproduction of #110: the commit of a consulted architect in the home repo is never pushed nor merged.

In build-72-a3e3, the plan commits nothing in `specs` (repos in play: api, web). During `code`, the developer of
`api` asks the architect a question; the consulted architect commits the contract (0ba1b79) on the run branch of
`specs` and answers "Repos in order: specs, api, web". But `Run._end_relay` only passes on the `summary` of its
report: its `data.repos` is thrown away, `specs` never gets in play, `publish` does not push it, no specs PR,
and the CI of the code repos compares their copy of the contract with `main` of specs: red.
"""

import unittest

from runwright import actions
from tests.test_engine import EngineCase, node, workflow


class TestConsultedArchitectCommitsInHome(EngineCase):

    def setUp(self):
        super().setUp()
        self.actions["worktree"] = actions.worktree
        self.config["repos"] = [{"name": "specs", "path": "/r/specs", "role": "home"},
                                {"name": "api", "path": "/r/api"}, {"name": "web", "path": "/r/web"}]
        self.host.issues[("acme/app", 7)].body = '```toml # runwright\nrepos = ["api", "web"]\n```'

    def _build(self):
        """The heart of `build`: the home worktree first, as in build.yaml, the plan outside `for_each`, then code and
        publish per repo."""
        return workflow(
            "home_worktree",
            node("home_worktree", "action", ["worktree"], {"ok": "plan"}),
            node("plan", "role", "architect", {"done": "code"}),
            node("code", "role", "developer", {"done": "publish"}, for_each="repos"),
            node("publish", "action", ["push", "open_pull_request"], {"ok": "done"}, for_each="repos"),
        )

    def _consulted_architect_commits_the_contract(self):
        self.sessions.script("architect", [
            {"result": "done", "summary": "Plan posted; nothing committed in the specs."},
            {"result": "done", "summary": "Option A: contract tags reordered, committed 0ba1b79 on specs. "
                                          "Repos in order: specs, api, web.",
             "data": {"repos": ["specs", "api", "web"]}},
        ])
        self.sessions.script("developer", [
            {"question": "OpenApiContractTest fails on the tags order: reorder the home contract?",
             "to": "architect", "ask_id": "q1"},
            {"result": "done", "summary": "api done, contract resynced"},
            {"result": "done", "summary": "web done"},
        ])

    def test_the_home_where_the_consulted_architect_committed_gets_in_play(self):
        self._consulted_architect_commits_the_contract()
        self.assertEqual(self.run_of(self._build()).play(), "done")
        self.assertEqual(["specs", "api", "web"], self.state_.context["in_play"],
                         "the consulted architect committed in the home repo and reported it in data.repos, "
                         "but the run kept only api and web in play")

    def test_publish_pushes_and_opens_the_home_pr_before_the_code_repos(self):
        self._consulted_architect_commits_the_contract()
        self.run_of(self._build()).play()
        published = [repo for action, repo in self.calls if action == "open_pull_request"]
        self.assertEqual(["specs", "api", "web"], published,
                         "the home branch carrying the contract commit was never pushed nor given a PR")


if __name__ == "__main__":
    unittest.main()
