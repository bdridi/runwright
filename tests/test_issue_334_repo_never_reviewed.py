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
        self.assertEqual("done", self._proof_run().play(wait=False))
        self.assertEqual(set(REPOS), self._proven(), "a repo was merged without a proof")

    def _proof_run(self):
        self.sessions.script("developer", [{"result": "done"}] * len(REPOS) * 2)
        return self.run_of(workflow(
            "proof",
            node("code", "role", "developer", {"done": "proof"}, for_each="repos"),
            node("proof", "action", "proof", {"ok": "merge", "red": ("code", 2)}, for_each="repos"),
            node("merge", "action", "merge", {"ok": "done"}, for_each="repos"),
        ))

    def _proven(self):
        results = [event["data"] for event in self.store.kinds("action_result") if event["node"] == "proof"]
        return {result["repo"] for result in results if result["result"] == "ok"}

    def _crash_the_proof_once_on(self, broken):
        proof, crashes = self.actions["proof"], [broken]

        def crashing(ctx):
            if ctx.repo["name"] in crashes:
                crashes.remove(ctx.repo["name"])
                raise RuntimeError("the proof could not run")
            return proof(ctx)
        self.actions["proof"] = crashing

    def _retry_repo(self, run, repo):
        self.say("remedy", {"remedy": "retry", "repo": repo})
        self.assertEqual("done", run.play(wait=False))

    def test_an_escalation_on_the_next_repo_then_a_retry_still_reviews_every_repo(self):
        run = self._review_run("rejected", "approved", "escalate", *["approved"] * 4)
        self.assertEqual("escalated", run.play(wait=False))
        self.say("remedy", {"remedy": "retry"})
        self.assertEqual("done", run.play(wait=False))
        self.assertEqual(set(REPOS), self._approved(), "a repo was merged without an approval")

    def test_a_result_without_a_transition_then_retry_repo_still_reviews_every_repo(self):
        run = self._review_run("escalate", *["approved"] * 3)
        self.assertEqual("escalated", run.play(wait=False))
        self._retry_repo(run, "web")
        self.assertEqual(set(REPOS), self._approved(), "a repo was merged without an approval")

    def test_a_bad_report_then_retry_repo_still_reviews_every_repo(self):
        run = self._review_run("unknown", *["approved"] * 3)
        self.assertEqual("escalated", run.play(wait=False))
        self._retry_repo(run, "web")
        self.assertEqual(set(REPOS), self._approved(), "a repo was merged without an approval")

    def test_a_crash_on_the_first_repo_then_retry_repo_still_proves_every_repo(self):
        self._crash_the_proof_once_on("specs")
        run = self._proof_run()
        self.assertEqual("escalated", run.play(wait=False))
        self._retry_repo(run, "web")
        self.assertEqual(set(REPOS), self._proven(), "a repo was merged without a proof")

    def test_a_crash_on_the_second_repo_then_retry_repo_still_proves_every_repo(self):
        self._crash_the_proof_once_on("api")
        run = self._proof_run()
        self.assertEqual("escalated", run.play(wait=False))
        self._retry_repo(run, "api")
        self.assertEqual(set(REPOS), self._proven(), "a repo was merged without a proof")

    def test_a_crash_then_send_back_repo_to_the_code_still_proves_every_repo(self):
        self._crash_the_proof_once_on("specs")
        run = self._proof_run()
        self.assertEqual("escalated", run.play(wait=False))
        self.say("remedy", {"remedy": "send_back", "node": "code", "repo": "specs"})
        self.assertEqual("done", run.play(wait=False))
        self.assertEqual(set(REPOS), self._proven(), "a repo was merged without a proof")


if __name__ == "__main__":
    unittest.main()
