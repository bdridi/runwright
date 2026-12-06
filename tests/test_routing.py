"""Tests de la règle d'adresse (docs/architecture.md §6)."""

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


class TestMissionOf(unittest.TestCase):
    def setUp(self):
        self.host = FakeCodeHost()
        self.in_mission = self.host.add_issue(PROJECT, 1, milestone="M1")
        self.elsewhere = self.host.add_issue(PROJECT, 2, milestone="M2")
        self.none = self.host.add_issue(PROJECT, 3)

    def test_la_mission_active_quand_l_issue_est_de_son_milestone(self):
        store = StoreDouble(mission={"milestone": "M1"})
        self.assertEqual({"milestone": "M1"}, mission_of(store, PROJECT, self.in_mission))

    def test_aucune_mission_pour_une_issue_d_un_autre_milestone_ou_sans_milestone(self):
        store = StoreDouble(mission={"milestone": "M1"})
        self.assertIsNone(mission_of(store, PROJECT, self.elsewhere))
        self.assertIsNone(mission_of(store, PROJECT, self.none))

    def test_aucune_mission_sans_mission_active_et_sans_lecture_github(self):
        self.assertIsNone(mission_of(StoreDouble(), PROJECT, self.in_mission))
        self.assertEqual([], self.host.calls)


class TestOwnerOf(unittest.TestCase):
    def setUp(self):
        self.host = FakeCodeHost()
        self.host.add_issue(PROJECT, 1, milestone="M1")
        self.host.add_issue(PROJECT, 2, milestone="M2")
        self.host.add_issue(PROJECT, 3)

    def test_issue_du_milestone_de_la_mission_va_au_captain(self):
        store = StoreDouble(mission={"milestone": "M1"})
        self.assertEqual(owner_of(store, self.host, PROJECT, 1), f"captain:{PROJECT}:M1")

    def test_issue_hors_mission_va_au_first_mate(self):
        store = StoreDouble(mission={"milestone": "M1"})
        self.assertEqual(owner_of(store, self.host, PROJECT, 2), "first-mate")
        self.assertEqual(owner_of(store, self.host, PROJECT, 3), "first-mate")

    def test_sans_mission_active_first_mate(self):
        self.assertEqual(owner_of(StoreDouble(), self.host, PROJECT, 1), "first-mate")

    def test_sans_issue_first_mate(self):
        self.assertEqual(owner_of(StoreDouble({"milestone": "M1"}), self.host, PROJECT, None), "first-mate")

    def test_un_shaping_rattache_a_la_mission_active_va_au_captain(self):
        store = StoreDouble({"id": f"{PROJECT}:M1", "milestone": "M1"})
        self.assertEqual(owner_of(store, self.host, PROJECT, None, f"{PROJECT}:M1"), f"captain:{PROJECT}:M1")
        self.assertEqual(owner_of(store, self.host, PROJECT, None, f"{PROJECT}:M0"), "first-mate")


class TestAddressForFact(unittest.TestCase):
    def setUp(self):
        self.host = FakeCodeHost()
        self.host.add_issue(PROJECT, 1, milestone="M1")
        self.host.add_issue(PROJECT, 2)

    def test_fait_d_une_issue_avec_run_vivant_va_au_run(self):
        store = StoreDouble(live={"id": "r9", "issue": 1})
        fact = {"fact": "ci.red", "project": PROJECT, "issue": 1}
        self.assertEqual(address_for_fact(store, self.host, fact), "run:r9")

    def test_fait_sans_run_vivant_va_au_proprietaire(self):
        store = StoreDouble(mission={"milestone": "M1"})
        fact = {"fact": "pr.merged", "detail": {"project": PROJECT, "issue": 1}}
        self.assertEqual(address_for_fact(store, self.host, fact), f"captain:{PROJECT}:M1")
        fact = {"fact": "pr.merged", "project": PROJECT, "issue": 2}
        self.assertEqual(address_for_fact(store, self.host, fact), "first-mate")

    def test_fait_d_un_worker_connu_va_a_son_run(self):
        self.assertEqual(address_for_fact(StoreDouble(), self.host, {"fact": "worker.dead", "run": "r4"}), "run:r4")

    def test_fait_de_machine_va_au_first_mate(self):
        self.assertEqual(address_for_fact(StoreDouble(), self.host, {"fact": "capacity.full"}), "first-mate")


if __name__ == "__main__":
    unittest.main()
