"""Reproduction of #334: after a rejection, the repos that come next in the order reach the merge without a review.

`review` stops at the first rejected repo, and the focus then replays that repo alone. When it is approved, the node
returns `approved` for the whole run: the repos it had not reached yet were never played, and nothing says so
(build-262-883d: specs rejected; build-264-12b0: api rejected).
"""

import unittest

from tests.test_engine import PROJECT, EngineCase, node, workflow

REPOS = ["specs", "api", "web"]


class TestReposAfterAFailure(EngineCase):

    def setUp(self):
        super().setUp()
        self.config["repos"] = [{"name": name, "path": f"/r/{name}"} for name in REPOS]
        self.host.issues[(PROJECT, 7)].body = '```toml # runwright\nrepos = ["specs", "api", "web"]\n```'

    def _play_reviews(self, *results):
        self.assertEqual("done", self._review_run(*results).play(wait=False))

    def _review_run(self, *results):
        """The heart of `build`: review, back to the code on a rejection, then the merge."""
        self.sessions.script("reviewer", [{"result": result} for result in results])
        self.sessions.script("developer", [{"result": "done"}] * len(REPOS))
        return self.run_of(workflow(
            "review",
            node("code", "role", "developer", {"done": "review"}, for_each="repos"),
            node("review", "role", "reviewer", {"approved": "merge", "rejected": ("code", 2)}, for_each="repos"),
            node("merge", "action", "merge", {"ok": "done"}, for_each="repos"),
        ))

    def _approved(self):
        reports = [event["data"] for event in self.store.kinds("worker_report") if event["node"] == "review"]
        return {report["repo"] for report in reports if report["result"] == "approved"}

    def test_the_first_repo_rejected_then_approved_the_next_ones_are_reviewed_before_the_merge(self):
        self._play_reviews("rejected", *["approved"] * 5)
        self.assertEqual(set(REPOS), self._approved(), "a repo was merged without an approval")

    def test_the_second_repo_rejected_then_approved_the_last_one_is_reviewed_before_the_merge(self):
        self._play_reviews("approved", "rejected", *["approved"] * 5)
        self.assertEqual(set(REPOS), self._approved(), "a repo was merged without an approval")

    def test_the_first_repo_with_a_red_then_green_proof_the_next_ones_are_proven_too(self):
        self.outcomes["proof"] = ["red"]
        self.sessions.script("developer", [{"result": "done"}] * len(REPOS))
        self.assertEqual("done", self.run_of(workflow(
            "proof",
            node("code", "role", "developer", {"done": "proof"}, for_each="repos"),
            node("proof", "action", "proof", {"ok": "merge", "red": ("code", 2)}, for_each="repos"),
            node("merge", "action", "merge", {"ok": "done"}, for_each="repos"),
        )).play(wait=False))
        self.assertEqual(set(REPOS), {repo for name, repo in self.calls if name == "proof"},
                         "a repo was merged without a proof")

    def test_an_escalation_on_the_next_repo_then_a_retry_still_reviews_every_repo(self):
        run = self._review_run("rejected", "approved", "escalate", *["approved"] * 4)
        self.assertEqual("escalated", run.play(wait=False))
        self.say("remedy", {"remedy": "retry"})
        self.assertEqual("done", run.play(wait=False))
        self.assertEqual(set(REPOS), self._approved(), "a repo was merged without an approval")


if __name__ == "__main__":
    unittest.main()
