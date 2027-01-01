"""#194: the monitor notes the ready issues waiting to start in `~/.runwright/waiting.json` (ADR 0007)."""

import json
from datetime import datetime, timezone
from unittest import mock

from runwright import monitor, waiting_snapshot
from runwright.ports.code_host import RateLimited
from tests.test_building import BuildingCase

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)
BAKERY, TETHER = "acme/bakery", "acme/tether"


class SnapshotCase(BuildingCase):
    def setUp(self):
        super().setUp()
        self.config["projects"] = {"murphy": {"project": BAKERY}, "tether": {"project": TETHER}}

    def issue(self, project, number, title="", status="ready", **fields):
        self.host.add_issue(project, number, title, url=f"https://github.com/{project}/issues/{number}", **fields)
        self.host.set_field(project, number, "Runwright Status", status)

    def probe(self):
        return monitor.probe_issues(self.ports, self.config, NOW)

    def noted(self):
        return waiting_snapshot.read(waiting_snapshot.default_path())

    def rows(self):
        return [(row["project"], row["issue"]) for row in self.noted()["waiting"]]


class MonitorWritesTheQueueTest(SnapshotCase):
    def test_one_row_per_ready_issue_with_its_title_url_and_workflow(self):
        self.issue(BAKERY, 4, "Retry the upload", fields={"Runwright Size": "small"})
        self.probe()
        self.assertEqual(self.noted(), {"captured_at": "2026-12-09T12:00:00+00:00", "waiting": [
            {"project": BAKERY, "issue": 4, "title": "Retry the upload",
             "url": f"https://github.com/{BAKERY}/issues/4", "workflow": "strict-quick", "family": "building",
             "trust": {"level": "review", "source": "default"}, "blockers": []}]})

    def test_a_parked_run_that_resumes_gives_its_workflow(self):
        self.issue(BAKERY, 2)
        self.store.save_run({"id": "quick-2", "workflow": "quick", "family": "building", "project": BAKERY, "issue": 2,
                             "mode": "review", "node": "code", "status": "parked", "context": {}})
        self.probe()
        self.assertEqual([row["workflow"] for row in self.noted()["waiting"]], ["quick"])

    def test_the_projects_in_registry_order_then_the_queue_order(self):
        self.config["projects"] = {"tether": {"project": TETHER}, "murphy": {"project": BAKERY}}
        self.issue(BAKERY, 9)
        self.issue(BAKERY, 2)
        self.issue(TETHER, 5)
        self.probe()
        self.assertEqual(self.rows(), [(TETHER, 5), (BAKERY, 9), (BAKERY, 2)])

    def test_not_a_proposed_one(self):
        self.issue(BAKERY, 1, status="proposed", type="Opportunity")
        self.issue(BAKERY, 2)
        self.probe()
        self.assertEqual(self.rows(), [(BAKERY, 2)])

    def test_an_issue_with_a_live_run_is_not_in_it(self):
        self.issue(BAKERY, 2)
        self.store.save_run({"id": "build-2", "workflow": "build", "family": "building", "project": BAKERY, "issue": 2,
                             "node": "code", "status": "running", "context": {}})
        self.probe()
        self.assertEqual(self.rows(), [])

    def test_docked_the_queue_is_noted_without_any_signal(self):
        self.issue(BAKERY, 2)
        with mock.patch("runwright.monitor.dock_state", return_value="docked"):
            self.assertEqual(self.probe(), [])
        self.assertEqual(self.rows(), [(BAKERY, 2)])
        self.assertEqual(self.store.events(kind="fact"), [])

    def test_a_failed_read_leaves_the_last_snapshot(self):
        self.issue(BAKERY, 2)
        self.probe()
        before = waiting_snapshot.default_path().read_text()
        with mock.patch.object(self.host, "issues_with_field", side_effect=RateLimited(0, "secondary")):
            done = self.probe()
        self.assertTrue(done[0].startswith("error on "))
        self.assertEqual(waiting_snapshot.default_path().read_text(), before)

    def test_without_a_ready_issue_the_list_is_empty_and_not_absent(self):
        self.probe()
        self.assertEqual(self.noted()["waiting"], [])


class BlockedIssuesTest(SnapshotCase):
    def blockers(self):
        """Per issue of the snapshot, what blocks it."""
        self.probe()
        return {row["issue"]: row["blockers"] for row in self.noted()["waiting"]}

    def test_a_blocked_issue_is_listed_with_each_of_its_open_blockers(self):
        """@fleet-blocked-issues-C1"""
        self.issue(BAKERY, 345, "Pay a pre-order online", status="running")
        self.issue(BAKERY, 350, "Send a receipt", status="running")
        self.issue(BAKERY, 346, blocked_by=[345, 350])
        self.assertEqual([(blocker["issue"], blocker["title"]) for blocker in self.blockers()[346]],
                         [(345, "Pay a pre-order online"), (350, "Send a receipt")])

    def test_a_closed_blocker_is_not_one(self):
        """@fleet-blocked-issues-C1"""
        self.host.add_issue(BAKERY, 7, state="closed")
        self.issue(BAKERY, 4, blocked_by=[7])
        self.assertEqual(self.blockers(), {4: []})


    def not_ready(self, status="", **blocker):
        """Whether the chip of a blocker in this status says it waits for the director."""
        self.issue(BAKERY, 344, status=status, **blocker)
        self.issue(BAKERY, 345, blocked_by=[344])
        return self.blockers()[345][0]["not_ready"]

    def test_a_proposed_blocker_is_not_ready(self):
        """@fleet-blocked-issues-C2"""
        self.assertIs(self.not_ready("proposed"), True)

    def test_a_proposed_opportunity_is_not_ready_though_its_status_triggers_a_qualification(self):
        """@fleet-blocked-issues-C2"""
        self.assertIs(self.not_ready("proposed", type="Opportunity"), True)

    def test_a_qualified_blocker_or_one_without_status_is_not_ready(self):
        """@fleet-blocked-issues-C2"""
        self.issue(BAKERY, 1, status="qualified")
        self.host.add_issue(BAKERY, 2)
        self.issue(BAKERY, 3, blocked_by=[1, 2])
        self.assertEqual([blocker["not_ready"] for blocker in self.blockers()[3]], [True, True])

    def test_only_the_issue_s_own_blockers_are_judged(self):
        """@fleet-blocked-issues-C2"""
        self.issue(BAKERY, 344, status="proposed")
        self.issue(BAKERY, 345, blocked_by=[344])
        self.issue(BAKERY, 346, blocked_by=[345])
        blockers = self.blockers()
        self.assertEqual([blockers[345][0]["not_ready"], blockers[346][0]["not_ready"]], [True, False])

    def test_a_blocker_sent_back_to_rework_or_held_by_a_run_s_status_is_not_said_not_ready(self):
        """@fleet-blocked-issues-C2"""
        statuses = ["ready", "rework", "running", "to-approve", "approved", "blocked"]
        for number, status in enumerate(statuses, start=1):
            self.issue(BAKERY, number, status=status)
        self.issue(BAKERY, 100, blocked_by=list(range(1, len(statuses) + 1)))
        self.assertEqual([blocker["not_ready"] for blocker in self.blockers()[100]], [False] * len(statuses))

    def test_a_blocker_with_a_live_run_is_not_said_not_ready_whatever_its_status(self):
        """@fleet-blocked-issues-C2"""
        self.store.save_run({"id": "build-344", "workflow": "build", "family": "building", "project": BAKERY,
                             "issue": 344, "node": "code", "status": "escalated", "context": {}})
        self.assertIs(self.not_ready("proposed"), False)


class BlockingOrderTest(SnapshotCase):
    """@fleet-blocked-issues-C3"""

    def order(self, *queue):
        """The issues of the snapshot, for a queue of `(number, blockers)` in its order; 49 is being built."""
        self.issue(BAKERY, 49, status="running")
        for number, blockers in queue:
            self.issue(BAKERY, number, blocked_by=list(blockers))
        self.probe()
        return [number for _, number in self.rows()]

    def test_what_can_start_first_each_followed_by_what_it_blocks_then_the_chains_held_from_outside(self):
        self.assertEqual(self.order((50, [49]), (52, [51]), (51, []), (53, [])), [51, 52, 53, 50])

    def test_a_chain_goes_down_before_the_next_issue_that_can_start(self):
        self.assertEqual(self.order((346, [345]), (9, []), (345, [344]), (344, [])), [9, 344, 345, 346])

    def test_an_issue_with_several_blockers_comes_after_all_of_them(self):
        self.assertEqual(self.order((54, [51, 53]), (51, []), (52, [51]), (53, [])), [51, 52, 53, 54])

    def test_a_chain_held_from_outside_keeps_its_own_issues_together(self):
        self.assertEqual(self.order((61, [60]), (60, [49]), (62, [49])), [60, 61, 62])

    def test_issues_that_block_each_other_come_last_and_none_is_left_out(self):
        self.assertEqual(self.order((72, [71]), (70, [71]), (71, [70]), (73, []), (50, [49])),
                         [73, 50, 70, 71, 72])


class ExpectedTrustTest(SnapshotCase):
    """@fleet-waiting-table-C2: each row says the trust level the run is expected to start with, and who gives it."""

    def expected_trust(self):
        self.probe()
        return [row["trust"] for row in self.noted()["waiting"]]

    def mission_over(self, *numbers, orders):
        self.issue(BAKERY, 90, status="", type="Mission")
        self.store.save_mission({"id": f"{BAKERY}#90", "project": BAKERY, "milestone": None, "issue": 90,
                                 "title": "Quiet hours", "captain": f"captain:{BAKERY}:90", "status": "active",
                                 "orders": orders, "budget_usd": 20.0, "spent_usd": 0, "report": None, "issues": []})
        for number in numbers:
            self.host.add_sub_issue(BAKERY, 90, number)

    def parked_run(self, number, **state):
        self.store.save_run({"id": f"quick-{number}", "workflow": "quick", "family": "building", "project": BAKERY,
                             "issue": number, "node": "code", "status": "parked", "trust": "review",
                             "context": {}, **state})

    def test_the_level_of_the_issue(self):
        self.issue(BAKERY, 2, fields={"Runwright Trust": "full"})
        self.assertEqual(self.expected_trust(), [{"level": "full", "source": "issue"}])

    def test_the_default_of_the_project(self):
        self.issue(BAKERY, 2)
        self.assertEqual(self.expected_trust(), [{"level": "review", "source": "default"}])

    def test_the_level_of_the_mission_orders(self):
        self.issue(BAKERY, 2)
        self.mission_over(2, orders={"trust": "supervised"})
        self.assertEqual(self.expected_trust(), [{"level": "supervised", "source": "mission"}])

    def test_a_default_set_by_the_config_of_the_mission_orders_is_the_mission_s(self):
        self.issue(BAKERY, 2)
        self.mission_over(2, orders={"config": {"trust": {"default": "supervised"}}})
        self.assertEqual(self.expected_trust(), [{"level": "supervised", "source": "mission"}])

    def test_a_parked_run_that_resumes_keeps_its_own_level(self):
        self.issue(BAKERY, 2, fields={"Runwright Trust": "full"})
        self.parked_run(2, trust="supervised")
        self.assertEqual(self.expected_trust(), [{"level": "supervised", "source": "run"}])

    def test_a_level_that_does_not_exist_is_unknown_and_not_the_default(self):
        self.issue(BAKERY, 2, fields={"Runwright Trust": "reckless"})
        self.assertEqual(self.expected_trust(), [None])
        self.assertEqual(self.rows(), [(BAKERY, 2)])

    def test_an_old_name_reads_as_the_level_it_stands_for(self):
        self.issue(BAKERY, 2, fields={"Runwright Trust": "autopilot"})
        self.issue(BAKERY, 3)
        self.parked_run(3, trust="assisted")
        self.assertEqual(self.expected_trust(), [{"level": "full", "source": "issue"},
                                                 {"level": "supervised", "source": "run"}])

    def test_the_family_is_that_of_the_workflow(self):
        self.config["triggers"]["ready.Opportunity"] = "shape"
        self.issue(BAKERY, 2, type="Opportunity")
        self.issue(BAKERY, 3)
        self.parked_run(3, workflow="qualify", family="shaping", node="advice")
        self.probe()
        self.assertEqual([row["family"] for row in self.noted()["waiting"]], ["shaping", "shaping"])


class ReadTheSnapshotTest(SnapshotCase):
    def test_absent_or_unreadable_it_says_nothing(self):
        path = waiting_snapshot.default_path()
        self.assertIsNone(waiting_snapshot.read(path))
        for text in ("{", "[]", json.dumps({"waiting": []}), json.dumps({"captured_at": "2026-12-09", "waiting": 3})):
            path.write_text(text)
            self.assertIsNone(waiting_snapshot.read(path), text)
