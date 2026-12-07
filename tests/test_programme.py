"""Tests du programme d'une mission : une fonction pure, des runs et les issues du milestone."""

import unittest

from runwright.dashboard import programme


def issue(number, state="open", blocked_by=()):
    return {"number": number, "title": f"Issue {number}", "state": state, "blocked_by": list(blocked_by)}


def run(number, status="running", run_id=None):
    return {"id": run_id or f"r{number}", "workflow": "quick", "issue": number, "node": "code", "status": status}


def states(rows):
    return {row["issue"]: row["state"] for row in rows}


STABILISATION = [issue(49), issue(52), issue(60), issue(68)]


class QuiTientUneLigneTest(unittest.TestCase):
    def test_le_worker_du_dernier_run_passe_a_sa_ligne(self):
        worker = {"kind": "agent", "role": "developer"}
        rows = programme.items([], [run(49, "failed"), {**run(49, run_id="r49b"), "worker": worker}], [issue(49), issue(52)])
        self.assertEqual({49: worker, 52: None}, {row["issue"]: row["worker"] for row in rows})


class ProgrammeDuMilestoneTest(unittest.TestCase):
    def test_chaque_issue_du_milestone_est_une_ligne_avec_ou_sans_run(self):
        rows = programme.items([], [run(49)], STABILISATION)
        self.assertEqual([(r["issue"], r["title"], r["state"], r["source"], r["key"]) for r in rows],
                         [(49, "Issue 49", "running", "milestone", None), (52, "Issue 52", "todo", "milestone", None),
                          (60, "Issue 60", "todo", "milestone", None), (68, "Issue 68", "todo", "milestone", None)])
        self.assertEqual(programme.progress(rows), {"done": 0, "total": 4})

    def test_une_issue_attend_son_bloquant_du_milestone_puis_se_libere(self):
        milestone = [issue(60), issue(68, blocked_by=[60])]
        self.assertEqual(states(programme.items([], [], milestone))[68], "blocked")
        self.assertEqual(states(programme.items([], [run(60, "done")], milestone))[68], "todo")
        closed = [issue(60, "closed"), issue(68, blocked_by=[60])]
        self.assertEqual(states(programme.items([], [], closed))[68], "todo")

    def test_une_issue_fermee_sur_github_sans_run_est_terminee(self):
        rows = programme.items([], [], [issue(49), issue(52, "closed")])
        self.assertEqual(states(rows)[52], "done")
        self.assertEqual(programme.progress(rows), {"done": 1, "total": 2})

    def test_un_bloquant_hors_du_programme_ne_bloque_pas(self):
        self.assertEqual(states(programme.items([], [], [issue(68, blocked_by=[12])]))[68], "todo")

    def test_une_issue_publiee_par_un_draft_ne_parait_qu_une_fois(self):
        shaping = {"id": "s1", "state": {"context": {"drafts": [{"key": "login", "title": "Login"}],
                                                     "published": {"login": 80}}}}
        rows = programme.items([shaping], [], [issue(80)])
        self.assertEqual([(r["issue"], r["key"], r["source"], r["title"]) for r in rows], [(80, "login", "s1", "Login")])

    def test_un_run_sur_une_issue_hors_milestone_suit_les_lignes_du_milestone(self):
        rows = programme.items([], [run(90)], [issue(49)])
        self.assertEqual([(r["issue"], r["title"], r["state"]) for r in rows],
                         [(49, "Issue 49", "todo"), (90, None, "running")])
