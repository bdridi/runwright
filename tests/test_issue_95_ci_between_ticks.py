"""Reproduction of #95: a CI that starts and finishes between two ticks of the monitor is never reported.

`heal-79-f8a0`: `wait_ci` (pass 1) receives `ci.green`, `merge` fails ("Base branch was modified"), the updated
branch reruns the CI (08:11:44 → 08:12:04), the run goes back to `wait_ci` (pass 2) and waits for a `ci.*` fact.
No tick sees the CI `pending`: the monitor deduplicates under the key `pr:<run>:<project>:<pr>`, whose last
noted fact is already `ci.green`, and sends nothing. The run waits until the manual `retry` (09:24).
"""

from tests.test_monitor import PROJECT, MonitorTestCase


class TestCiFinishedBetweenTwoTicks(MonitorTestCase):
    def setUp(self):
        super().setUp()
        self.pr = self.host.open_pull_request(PROJECT, "fix/79", "t", "b")
        self.run = self.add_run(node="wait_ci", context={"pr": self.pr.number}, passes={"wait_ci": 1})

    def _goes_back_to_wait_ci(self, passage: int) -> None:
        """The run goes through `wait_ci` again (after a refused `merge`) and waits there again."""
        self.run["passes"] = {"wait_ci": passage, "merge": 1}
        self.store.save_run(self.run)

    def test_a_new_pass_at_wait_ci_receives_the_green_even_without_an_observed_pending(self):
        self.host.set_ci(PROJECT, self.pr.number, "green")
        self.tick()
        self._goes_back_to_wait_ci(2)  # new commit pushed: its CI runs and ends green between two ticks
        self.tick()
        self.assertEqual(["ci.green", "ci.green"], self.facts_to("run:r1"),
                         "wait_ci passage 2 is never told its new CI is green: the run waits forever")

    def test_a_same_pass_is_not_reported_twice(self):
        self.host.set_ci(PROJECT, self.pr.number, "green")
        self.tick()
        self.tick()
        self.assertEqual(["ci.green"], self.facts_to("run:r1"))
