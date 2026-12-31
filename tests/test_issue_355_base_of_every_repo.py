"""Reproduction of #355: after a rejection, `sync_base` brings `main` into the focused repository only.

In strict-quick-290-fb1d, the review rejected api; while it was corrected, another run merged a contract change into
`main` of every repository. `sync_base` then played api alone: the repositories were published on different states of
`main`, and the CI that compares their copies of the contract went red.
"""

import unittest

from tests.test_e2e import API, BLOCK, PROJECT, WEB, BenchWithoutCi, done

APPROVED = {"result": "approved", "summary": "ok"}
REJECTED = {"result": "rejected", "summary": "1. a missing case"}
RESOLVING = "conflicts with origin's default branch"  # in the prompt of `resolve`
BRANCH = ".worktrees/chore/7-add-a-wishlist"
API_TREE, WEB_TREE = f"/api/{BRANCH}", f"/web/{BRANCH}"


class BenchWhereMainMoves(BenchWithoutCi):
    """`main` moves on both repositories while the developer corrects the rejected one; a merge brings it in."""

    def __init__(self):
        super().__init__(repos=[API, WEB])
        self.host.add_issue(PROJECT, 7, "Add a wishlist", body=BLOCK.format('["api", "web"]'))
        self.behind_when_published: dict = {}  # worktree -> was it behind `main` at its first push
        self._start_worker, self.sessions.start_worker = self.sessions.start_worker, self._start_and_move_main

    def _start_and_move_main(self, run, role, prompt, cwd, *args):
        worker = self._start_worker(run, role, prompt, cwd, *args)
        if RESOLVING in prompt:
            self.behind.discard(cwd)
            self.conflicts.discard(cwd)
        if [started["role"] for started in self.sessions.started].count("developer") == 3 and role == "developer":
            self.behind |= {API_TREE, WEB_TREE}
        return worker

    def fake_run(self, args, cwd, **options):
        code, output = super().fake_run(args, cwd, **options)
        if args[:2] == ["git", "merge"] and args[2] != "--abort" and code == 0:
            self.behind.discard(cwd)
        if args[:2] == ["git", "push"]:
            self.behind_when_published.setdefault(cwd, cwd in self.behind)
        return code, output

    def steps_of(self, worktree):
        """What changes or proves the branch of this worktree, in order."""
        names = {"make test": "proof", ("git", "merge"): "merge", ("git", "push"): "push"}
        steps = [names.get(args if isinstance(args, str) else tuple(args[:2]))
                 for args, cwd in self.processes if cwd == worktree]
        return [step for step in steps if step]


class TestMainMovesDuringACorrection(unittest.TestCase):
    def setUp(self):
        self.bench = BenchWhereMainMoves()

    def play_a_rejection_on_api(self):
        self.bench.sessions.script("developer", [done("coded")] * 6)
        self.bench.sessions.script("reviewer", [REJECTED, *[APPROVED] * 4])
        self.bench.play(self.bench.run("strict-quick", self.bench.state("strict-quick", "q1", issue=7)))

    def assert_published_with_main(self):
        self.assertEqual({API_TREE: False, WEB_TREE: False}, self.bench.behind_when_published,
                         "a repository was published behind main")

    def test_every_repo_is_published_with_main(self):
        self.play_a_rejection_on_api()

        self.assert_published_with_main()

    def test_a_conflict_on_the_focused_repo_does_not_leave_the_others_behind_main(self):
        self.bench.conflicts.add(API_TREE)

        self.play_a_rejection_on_api()

        self.assert_published_with_main()

    def test_a_repo_out_of_the_focus_that_took_main_in_is_proven_again_before_it_is_published(self):
        self.play_a_rejection_on_api()

        self.assertEqual(["proof", "merge", "proof", "push"], self.bench.steps_of(WEB_TREE))

    def test_a_conflict_on_a_repo_out_of_the_focus_is_resolved_in_that_repo(self):
        self.bench.conflicts.add(WEB_TREE)

        self.play_a_rejection_on_api()

        resolving = [started["cwd"] for started in self.bench.sessions.started
                     if RESOLVING in started["prompt"]]
        self.assertIn(WEB_TREE, resolving)


if __name__ == "__main__":
    unittest.main()
