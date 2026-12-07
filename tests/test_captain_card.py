"""#148 : la fiche d'une mission présente son captain. La page se joue dans `node`, comme pour l'anglais (#139)."""

import re
import shutil
import unittest

from tests.test_dashboard_english import _words
from tests.test_mission_voyage import _card, _row, _sourced, _voyaging


def _captain(mission: dict) -> str:
    """La carte du captain, telle que la fiche de la mission la montre."""
    return re.search(r'<div class="card captain">.*?(?=<div class="phases">)', _card(mission), re.S).group(0)


def _bubble(mission: dict) -> str:
    return _words(re.search(r'<p class="bubble">(.*?)</p>', _captain(mission), re.S).group(1))


def _held(state: str, worker: dict | None, node: str = "review") -> dict:
    """La mission des trois premières issues prises, #73 en cours, tenue par `worker`."""
    mission = _voyaging("done", "done", "done", state, "todo", "todo", "todo")
    mission["programme"][3] = _row(73, state, node=node, worker=worker)
    return mission


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class BubbleTest(unittest.TestCase):
    """C1 : la bulle parle d'après l'état de la mission."""

    def test_une_issue_chez_un_agent_est_nommee_avec_son_role(self):
        mission = _held("running", {"kind": "agent", "role": "reviewer"})
        self.assertEqual("Land ho! #73 is with the reviewer.", _bubble(mission))

    def test_sans_rien_en_cours_elle_compte_les_iles_prises(self):
        mission = _voyaging("done", "done", "done", "todo", "todo", "todo", "todo")
        self.assertEqual("All hands: 3 of 7 islands taken.", _bubble(mission))

    def test_au_depart(self):
        mission = _voyaging(*["todo"] * 7)
        self.assertEqual("Weighing anchor: no island taken yet.", _bubble(mission))

    def test_sans_programme_non_plus(self):
        self.assertEqual("Weighing anchor: no island taken yet.", _bubble(_sourced()))

    def test_au_bout_du_voyage(self):
        mission = _voyaging(*["done"] * 7)
        self.assertEqual("Anchored at the treasure: the mission is complete.", _bubble(mission))

    def test_une_issue_dans_les_mains_d_un_script_dit_son_noeud(self):
        mission = _held("running", {"kind": "script", "node": "proof"}, node="proof")
        self.assertEqual("Land ho! #73 is waiting on a script (proof).", _bubble(mission))

    def test_une_issue_dont_on_ne_sait_pas_qui_la_tient_est_en_route(self):
        self.assertEqual("Land ho! #73 is underway.", _bubble(_held("running", None)))

    def test_une_decision_que_le_director_tient_l_appelle(self):
        mission = _held("escalated", {"kind": "decision", "holder": "director", "cause": "gate.merge"})
        self.assertEqual("Trouble off #73: it needs a decision, director.", _bubble(mission))

    def test_une_decision_que_le_captain_tient_n_appelle_pas_le_director(self):
        mission = _held("escalated", {"kind": "decision", "holder": "captain", "cause": "proof.loop"})
        self.assertEqual("Trouble off #73: it needs a decision.", _bubble(mission))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class MeetYourCaptainTest(unittest.TestCase):
    """La carte : l'avatar et le nom court de la mission."""

    def test_elle_nomme_le_captain_d_apres_le_code_du_milestone(self):
        self.assertIn("Meet your captain Captain of CAP-007", _words(_captain(_sourced())))

    def test_un_milestone_sans_code_garde_son_nom_entier(self):
        card = _captain(_sourced(milestone="Dashboard voyage"))
        self.assertIn("Captain of Dashboard voyage", _words(card))

    def test_l_avatar_se_decrit(self):
        self.assertIn('aria-label="The captain: a cheerful young pirate in a big straw hat"', _captain(_sourced()))


if __name__ == "__main__":
    unittest.main()
