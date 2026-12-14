"""Tests of the addressing rule (docs/architecture.md §6)."""

import unittest

from runwright.adapters.fake_code_host import FakeCodeHost
from runwright.routing import address_for_fact, mission_of, owner_of

PROJECT = "acme/app"


class StoreDouble:
    def __init__(self, mission=None, live=None):
        self.mission, self.live = mission, live

    def active_mission(self, project):
        return self.mission

    def live_run_for_issue(self, project, issue):
        return self.live if self.live and self.live["issue"] == issue else None


MISSION = {"id": f"{PROJECT}#10", "issue": 10, "title": "M1", "captain": f"captain:{PROJECT}:10"}
LEGACY = {"id": f"{PROJECT}:M1", "milestone": "M1", "captain": f"captain:{PROJECT}:M1"}


class TestMissionOf(unittest.TestCase):
    def setUp(self):
        self.host = FakeCodeHost()
        self.in_mission = self.host.add_issue(PROJECT, 1, parent=10)
        self.elsewhere = self.host.add_issue(PROJECT, 2, parent=11)
        self.none = self.host.add_issue(PROJECT, 3)
        self.same_title = self.host.add_issue(PROJECT, 4, milestone="M1")

    def test_the_active_mission_when_the_parent_of_the_issue_is_its_mission_issue(self):
        self.assertEqual(MISSION, mission_of(StoreDouble(mission=MISSION), PROJECT, self.in_mission))

    def test_no_mission_for_an_issue_of_another_parent_a_milestone_of_the_same_title_or_no_parent(self):
        store = StoreDouble(mission=MISSION)
        for issue in (self.elsewhere, self.none, self.same_title):
            self.assertIsNone(mission_of(store, PROJECT, issue))

    def test_a_legacy_mission_holds_nothing(self):
        store = StoreDouble(mission=LEGACY)
        for issue in (self.in_mission, self.none, self.same_title):
            self.assertIsNone(mission_of(store, PROJECT, issue))

    def test_no_mission_without_an_active_mission_and_without_a_github_read(self):
        self.assertIsNone(mission_of(StoreDouble(), PROJECT, self.in_mission))
        self.assertEqual([], self.host.calls)


class TestOwnerOf(unittest.TestCase):
    def setUp(self):
        self.host = FakeCodeHost()
        self.host.add_issue(PROJECT, 1, parent=10)
        self.host.add_issue(PROJECT, 2, parent=11)
        self.host.add_issue(PROJECT, 3)

    def test_a_sub_issue_of_the_mission_goes_to_its_captain(self):
        store = StoreDouble(mission=MISSION)
        self.assertEqual(owner_of(store, self.host, PROJECT, 1), f"captain:{PROJECT}:10")

    def test_an_issue_outside_a_mission_goes_to_the_first_mate(self):
        store = StoreDouble(mission=MISSION)
        self.assertEqual(owner_of(store, self.host, PROJECT, 2), "first-mate")
        self.assertEqual(owner_of(store, self.host, PROJECT, 3), "first-mate")

    def test_an_issue_with_no_parent_is_not_in_a_legacy_mission(self):
        self.assertEqual(owner_of(StoreDouble(mission=LEGACY), self.host, PROJECT, 3), "first-mate")

    def test_without_an_active_mission_first_mate(self):
        self.assertEqual(owner_of(StoreDouble(), self.host, PROJECT, 1), "first-mate")

    def test_without_an_issue_first_mate(self):
        self.assertEqual(owner_of(StoreDouble(MISSION), self.host, PROJECT, None), "first-mate")

    def test_a_shaping_attached_to_the_active_mission_goes_to_the_captain(self):
        store = StoreDouble(MISSION)
        self.assertEqual(owner_of(store, self.host, PROJECT, None, f"{PROJECT}#10"), f"captain:{PROJECT}:10")
        self.assertEqual(owner_of(store, self.host, PROJECT, None, f"{PROJECT}#9"), "first-mate")


class TestAddressForFact(unittest.TestCase):
    def setUp(self):
        self.host = FakeCodeHost()
        self.host.add_issue(PROJECT, 1, parent=10)
        self.host.add_issue(PROJECT, 2)

    def test_a_fact_of_an_issue_with_a_live_run_goes_to_the_run(self):
        store = StoreDouble(live={"id": "r9", "issue": 1})
        fact = {"fact": "ci.red", "project": PROJECT, "issue": 1}
        self.assertEqual(address_for_fact(store, self.host, fact), "run:r9")

    def test_a_fact_without_a_live_run_goes_to_the_owner(self):
        store = StoreDouble(mission=MISSION)
        fact = {"fact": "pr.merged", "detail": {"project": PROJECT, "issue": 1}}
        self.assertEqual(address_for_fact(store, self.host, fact), f"captain:{PROJECT}:10")
        fact = {"fact": "pr.merged", "project": PROJECT, "issue": 2}
        self.assertEqual(address_for_fact(store, self.host, fact), "first-mate")

    def test_a_fact_of_a_known_worker_goes_to_its_run(self):
        self.assertEqual(address_for_fact(StoreDouble(), self.host, {"fact": "worker.dead", "run": "r4"}), "run:r4")

    def test_a_machine_fact_goes_to_the_first_mate(self):
        self.assertEqual(address_for_fact(StoreDouble(), self.host, {"fact": "capacity.full"}), "first-mate")


if __name__ == "__main__":
    unittest.main()
