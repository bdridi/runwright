"""Tests of the Box Office: what the runs cost (per workflow, role, model, day) and the steering."""

import unittest

from runwright.dashboard import box_office


def run(run_id, workflow="build", status="done", mode="autopilot", issue=1):
    return {"id": run_id, "workflow": workflow, "status": status, "mode": mode, "project": "acme/app",
            "issue": issue, "request": None}


def cost(run_id=None, agent=None, usd=1.0, role="developer", model="claude-sonnet-5-5", day="2026-12-01",
         responses=2, tokens_in=10, tokens_out=100, cache_read=1000, cache_write=50, at="2026-12-01T10:00:00Z"):
    return {"run_id": run_id, "agent": agent, "usd": usd, "role": role, "model": model, "day": day,
            "responses": responses, "tokens_in": tokens_in, "tokens_out": tokens_out, "cache_read": cache_read,
            "cache_write": cache_write, "node": "code", "at": at}


class RunsReportTest(unittest.TestCase):
    def setUp(self):
        self.runs = [run("b1"), run("b2"), run("b3", status="running"), run("q1", workflow="quick"),
                     run("s1", workflow="shape", mode="interactive", issue=None),
                     run("s2", workflow="shape", mode="autopilot", issue=None), run("b4")]
        self.rows = [cost("b1", usd=1.0), cost("b1", usd=2.0, role="architect", model="claude-opus-5-5"),
                     cost("b2", usd=5.0), cost("b3", usd=0.5), cost("q1", usd=0.4), cost("s1", usd=1.1, role="director"),
                     cost("s2", usd=2.2, role="product"), cost("b4", usd=None, model="claude-fable-5-2")]
        self.report = box_office.runs_report(self.runs, self.rows, today="2026-12-01")

    def test_the_coverage_says_how_many_runs_are_priced_and_what_has_no_price(self):
        self.assertEqual(self.report["coverage"], {"runs": 7, "costed": 6, "unpriced_rows": 1})

    def test_the_totals_count_dollars_tokens_per_type_and_answers(self):
        totals = self.report["totals"]
        self.assertAlmostEqual(totals["usd"], 12.2)
        self.assertEqual((totals["tokens_in"], totals["cache_read"], totals["responses"]), (80, 8000, 16))

    def test_per_workflow_the_median_only_counts_finished_and_priced_runs(self):
        build = {w["name"]: w for w in self.report["by_workflow"]}["build"]
        self.assertEqual((build["finished"], build["live"]), (2, 1))
        self.assertAlmostEqual(build["median"], 4.0)  # b1 = 3, b2 = 5; b3 is still alive, b4 has no price
        self.assertAlmostEqual(build["usd"], 8.5)
        self.assertAlmostEqual(build["max"], 5.0)

    def test_the_distribution_of_finished_runs_per_dollar_bracket(self):
        self.assertEqual([b["count"] for b in self.report["distribution"]], [1, 1, 1, 1, 1, 0])
        self.assertEqual(self.report["distribution"][0]["label"], "< $1")

    def test_per_role_the_cost_of_an_answer(self):
        architect = {r["name"]: r for r in self.report["by_role"]}["architect"]
        self.assertAlmostEqual(architect["per_response"], 1.0)

    def test_shaping_compares_interactive_and_autopilot(self):
        modes = {m["name"]: m for m in self.report["shaping"]}
        self.assertAlmostEqual(modes["interactive"]["median"], 1.1)
        self.assertAlmostEqual(modes["autopilot"]["median"], 2.2)

    def test_thirty_days_one_point_per_day(self):
        days = self.report["by_day"]
        self.assertEqual((len(days), days[-1]["day"], days[0]["day"]), (30, "2026-12-01", "2026-11-02"))
        self.assertAlmostEqual(days[-1]["usd"], 12.2)

    def test_the_ten_most_expensive_runs(self):
        self.assertEqual([r["id"] for r in self.report["top"]][:3], ["b2", "b1", "s2"])


class PilotingReportTest(unittest.TestCase):
    def test_the_steering_per_agent_and_its_share_of_the_total(self):
        rows = [cost(agent="first-mate", usd=0.3, responses=3, role="first-mate"),
                cost(agent="captain:acme/app:CAP-1", usd=0.7, responses=7, role="captain")]
        report = box_office.piloting_report(rows, runs_usd=9.0, today="2026-12-01")
        self.assertAlmostEqual(report["usd"], 1.0)
        self.assertAlmostEqual(report["share"], 0.1)
        agents = {a["name"]: a for a in report["by_agent"]}
        self.assertAlmostEqual(agents["first-mate"]["per_response"], 0.1)
        self.assertEqual(len(report["by_day"]), 30)


if __name__ == "__main__":
    unittest.main()
