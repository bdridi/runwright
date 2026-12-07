"""#148 : la fiche d'une mission présente son captain. La page se joue dans `node`, comme pour l'anglais (#139)."""

import json
import re
import shutil
import sqlite3
import unittest

from runwright import config as configs, launch
from runwright.dashboard import server
from tests.test_dashboard import SCHEMA
from tests.test_dashboard_english import EMPTY_OVERVIEW, _play, _words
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


PLUGIN_NEVER = ["merge without a green proof", "contradict the validated spec", "leave the mission's objective",
                "exceed the mission's budget"]
ONE_AT_A_TIME = "launch two issues at the same time"


def _lines_of(orders: dict) -> list[str]:
    """Ce que le captain de ces ordres ne fait jamais, sur la seule config du plugin."""
    config = dict(configs.layers(None))["plugin"]
    return configs.captain_never(launch.config_of_mission(config, {"orders": orders}), orders)


class CharterLinesTest(unittest.TestCase):
    """C2 : les lignes, celles du plugin puis celles des ordres."""

    def test_sans_charter_dans_les_ordres_il_n_y_a_que_celles_de_la_config(self):
        self.assertEqual(PLUGIN_NEVER, _lines_of({"objective": "ship"}))

    def test_le_charter_des_ordres_s_ajoute_apres(self):
        self.assertEqual(PLUGIN_NEVER + [ONE_AT_A_TIME, "touch the engine"],
                         _lines_of({"charter": [ONE_AT_A_TIME, "touch the engine"]}))

    def test_une_ligne_deja_montree_n_est_pas_repetee(self):
        orders = {"charter": ["merge without a green proof", ONE_AT_A_TIME, ONE_AT_A_TIME]}
        self.assertEqual(PLUGIN_NEVER + [ONE_AT_A_TIME], _lines_of(orders))

    def test_ce_qui_n_est_pas_un_texte_est_ignore(self):
        self.assertEqual(PLUGIN_NEVER + [ONE_AT_A_TIME], _lines_of({"charter": ["", "  ", 3, ["x"], ONE_AT_A_TIME]}))

    def test_un_charter_qui_n_est_pas_une_liste_est_ignore(self):
        self.assertEqual(PLUGIN_NEVER, _lines_of({"charter": "default"}))

    def test_le_config_des_ordres_remplace_la_liste_comme_pour_le_captain(self):
        orders = {"config": {"charters": {"captain": {"never": ["deploy"]}}}, "charter": [ONE_AT_A_TIME]}
        self.assertEqual(["deploy", ONE_AT_A_TIME], _lines_of(orders))


def _base(orders: dict) -> sqlite3.Connection:
    """Une base qui porte la mission `cap7` de `shop` avec ces ordres."""
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.executescript(SCHEMA)
    connection.execute("INSERT INTO missions(id, project, milestone, captain, status, orders_json) VALUES "
                       "('cap7', 'shop', 'CAP-007', 'captain:shop:CAP-007', 'active', ?)", (json.dumps(orders),))
    return connection


def _failing(project: str, orders: dict) -> list[str]:
    raise OSError("unreadable config")


class ServedCharterTest(unittest.TestCase):
    """C2 : le serveur tient les lignes du fournisseur de son appelant, mission par mission."""

    def setUp(self):
        self.connection = _base({"objective": "ship"})
        self.addCleanup(self.connection.close)

    def test_chaque_mission_porte_les_lignes_de_son_projet_et_de_ses_ordres(self):
        overview = server.overview(self.connection, charter=lambda project, orders: [project, orders["objective"]])
        self.assertEqual(["shop", "ship"], overview["missions"][0]["never"])

    def test_sans_fournisseur_ou_quand_il_echoue_la_page_a_tout_de_meme_la_mission(self):
        for charter in (None, _failing):
            self.assertIsNone(server.overview(self.connection, charter=charter)["missions"][0]["never"])

    def test_un_charter_qui_change_rafraichit_la_page(self):
        first = server.overview(self.connection, charter=lambda *_: ["deploy"])
        same = server.overview(self.connection, first["version"], charter=lambda *_: ["deploy"])
        changed = server.overview(self.connection, first["version"], charter=lambda *_: ["push"])
        self.assertTrue(same["unchanged"])
        self.assertEqual(["push"], changed["missions"][0]["never"])


def _never(mission: dict) -> str:
    return re.search(r"<h4>Never</h4>(.*?)</div>", _captain(mission), re.S).group(1)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class NeverTest(unittest.TestCase):
    """C2 : la carte montre chaque ligne, dans l'ordre."""

    def test_chaque_ligne_se_lit_dans_l_ordre(self):
        lines = PLUGIN_NEVER + [ONE_AT_A_TIME]
        shown = re.findall(r"<li>(.*?)</li>", _never(_sourced(never=lines)))
        self.assertEqual(lines, shown)

    def test_une_ligne_ne_peut_pas_ecrire_dans_la_page(self):
        self.assertIn("&lt;b&gt;", _never(_sourced(never=["<b>"])))

    def test_un_charter_illisible_est_dit(self):
        self.assertEqual("Not available.", _words(_never(_sourced(never=None))))

    def test_un_charter_vide_aussi(self):
        self.assertEqual("No line in the charter.", _words(_never(_sourced(never=[]))))

    def test_l_objectif_n_est_pas_repete_dans_la_carte(self):
        self.assertNotIn("nothing beyond them", _captain(_sourced()))


def _decision(run: str, remedy: str, instruction: str | None) -> dict:
    """Une décision prise seul, telle que le serveur la rend : les deux champs que le moteur journalise."""
    return {"id": 1, "run": run, "at": "2026-12-07T10:00:00+00:00", "node": "publish",
            "data": {"remedy": remedy, "instruction": instruction}}


RETRY = _decision("build-72-a3e3", "retry", "Retry after a GitHub rate limit")
BLOCK = _decision("build-71-a4e2", "block", "Add Blocked-by #72 on #73")


def _alone(*decisions: dict) -> str:
    card = _captain(_sourced(decided_alone=list(decisions)))
    return re.search(r"<div><h4>Decided alone.*?</div>", card, re.S).group(0)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class DecidedAloneTest(unittest.TestCase):
    """C3 : ce que le captain a décidé seul est dans sa carte."""

    def test_le_titre_les_compte(self):
        self.assertEqual("Decided alone · 2", _words(re.search(r"<h4>(.*?)</h4>", _alone(RETRY, BLOCK)).group(1)))

    def test_chaque_ligne_a_son_run_son_remede_et_son_instruction(self):
        lines = [_words(line) for line in re.findall(r"<li>(.*?)</li>", _alone(RETRY, BLOCK), re.S)]
        self.assertEqual(["build-72-a3e3 remedy: retry · instruction: “Retry after a GitHub rate limit”",
                          "build-71-a4e2 remedy: block · instruction: “Add Blocked-by #72 on #73”"], lines)

    def test_chaque_ligne_mene_a_son_run(self):
        self.assertEqual(["#/run/build-72-a3e3", "#/run/build-71-a4e2"],
                         re.findall(r'href="([^"]*)"', _alone(RETRY, BLOCK)))

    def test_une_decision_sans_instruction_ne_dit_que_son_remede(self):
        alone = _alone(_decision("build-72-a3e3", "retry", None))
        self.assertEqual("build-72-a3e3 remedy: retry", _words(re.search(r"<li>(.*?)</li>", alone, re.S).group(1)))

    def test_sans_decision(self):
        self.assertEqual("Decided alone · 0 Nothing yet.", _words(_alone()))

    def test_l_ancienne_carte_n_est_plus_sur_la_fiche(self):
        page = _card(_sourced(decided_alone=[RETRY]))
        self.assertEqual(1, page.count("Decided alone"))
        self.assertNotIn("to review", _words(page.replace(_captain(_sourced(decided_alone=[RETRY])), "")))


def _fact(title: str, mission: dict, agents: list[dict] = ()) -> str:
    """Un fait de la carte, titre et contenu, sur une machine qui a ces agents."""
    page = _play("return captainCard(OV.missions[0]);", {**EMPTY_OVERVIEW, "agents": list(agents), "missions": [mission]})
    return re.search(rf"<div><h4>{title}</h4>(.*?)(?=\s*<div><h4>|\s*</div></div>$)", page, re.S).group(1)


def _agent(name: str, model: str | None) -> dict:
    return {"name": name, "terminal": "term", "status": "running", "model": model, "updated_at": None}


def _filled(spent: float, budget: float) -> tuple[str, float]:
    """La classe et la largeur, en %, du remplissage de la barre du budget."""
    fact = _fact("Budget", _sourced(spent_usd=spent, budget_usd=budget))
    kind, width = re.search(r'<i class="(\w*)" style="width:([\d.]+)%">', fact).groups()
    return kind, float(width)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class BudgetAndModelTest(unittest.TestCase):
    """C4 : le budget et le modèle."""

    def test_le_depense_sur_le_budget(self):
        self.assertEqual("$40 / $120", _words(_fact("Budget", _sourced(spent_usd=40.0, budget_usd=120))))

    def test_les_centimes_se_gardent(self):
        self.assertEqual("$87.91 / $120", _words(_fact("Budget", _sourced(spent_usd=87.91, budget_usd=120))))

    def test_la_barre_est_pleine_au_tiers(self):
        kind, width = _filled(40, 120)
        self.assertEqual("", kind)
        self.assertAlmostEqual(100 / 3, width, places=3)

    def test_un_budget_depasse_se_voit(self):
        self.assertEqual(("over", 100.0), _filled(150, 120))

    def test_sans_budget_ni_depense(self):
        self.assertEqual("$0 / —", _words(_fact("Budget", _sourced(spent_usd=None, budget_usd=None))))

    def test_le_modele_est_celui_de_l_agent_du_captain(self):
        agents = [_agent("first-mate", "sonnet"), _agent("captain:shop:v1", "opus")]
        self.assertEqual("opus", _words(_fact("Model", _sourced(), agents)))

    def test_un_captain_retire_n_a_plus_de_modele(self):
        self.assertEqual("—", _words(_fact("Model", _sourced(), [_agent("first-mate", "sonnet")])))

    def test_la_carte_budget_n_est_plus_sur_la_fiche(self):
        page = _card(_sourced(spent_usd=40.0, budget_usd=120))
        self.assertNotIn("<h3>Budget</h3>", page)
        self.assertEqual(1, page.count("Budget</h4>"))
        self.assertIn("<h3>Captain's report</h3>", page)


if __name__ == "__main__":
    unittest.main()
