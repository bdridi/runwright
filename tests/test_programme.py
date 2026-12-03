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


class ProgrammeDuMilestoneTest(unittest.TestCase):
    def test_chaque_issue_du_milestone_est_une_ligne_avec_ou_sans_run(self):
        rows = programme.items([], [run(49)], STABILISATION)
        self.assertEqual([(r["issue"], r["title"], r["state"], r["source"], r["key"]) for r in rows],
                         [(49, "Issue 49", "running", "milestone", None), (52, "Issue 52", "todo", "milestone", None),
                          (60, "Issue 60", "todo", "milestone", None), (68, "Issue 68", "todo", "milestone", None)])
        self.assertEqual(programme.progress(rows), {"done": 0, "total": 4})
