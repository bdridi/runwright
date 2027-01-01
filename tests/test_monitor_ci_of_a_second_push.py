"""#360: `merge` waits again in the same pass after a second push, and must be told when that CI ends."""

from tests.test_monitor import PROJECT, MonitorTestCase


class TestCiOfASecondPushInTheSamePass(MonitorTestCase):
    def test_the_green_of_the_second_push_is_reported_even_without_an_observed_pending(self):
        pr = self.host.open_pull_request(PROJECT, "fix/360", "t", "b")
        slot = {"pr": pr.number, "pushed": "first"}
        run = self.add_run(node="merge", context={"repos": {"app": slot}}, passes={"merge": 1})
        self.host.set_ci(PROJECT, pr.number, "green")
        self.tick()

        slot["pushed"] = "second"  # main moved again: its CI runs and ends between two ticks
        self.store.save_run(run)
        self.tick()

        self.assertEqual(["ci.green", "ci.green"], self.facts_to("run:r1"))
