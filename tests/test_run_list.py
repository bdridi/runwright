"""La liste de la page Workflows (`dashboard/run_list.py`), sur les deux états fictifs de la page."""

import importlib.util
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from runwright.adapters.sqlite_store import SqliteStore
from runwright.dashboard import run_list

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "workflows_page_states.py"
ACTIVE = ("running", "waiting", "escalated")


def _fixture():
    spec = importlib.util.spec_from_file_location("workflows_page_states", FIXTURE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _SeededBase(unittest.TestCase):
    """Une base sur fichier, relue comme le serveur la lit : `mode=ro`, lignes nommées."""

    state = "busy-machine"

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "runwright.db"
        self.fill()
        self.connection = sqlite3.connect(f"file:{self.path.as_posix()}?mode=ro", uri=True)
        self.connection.row_factory = sqlite3.Row
        self.addCleanup(self.connection.close)

    def fill(self):
        _fixture().seed(str(self.path), self.state)

    def page(self, **query):
        return run_list.page(self.connection, {key: str(value) for key, value in query.items()})


class ScopeTest(_SeededBase):
    def test_tous_les_projets_une_page_de_dix_les_actifs_d_abord(self):
        answer = self.page()
        self.assertEqual({"project": "", "runs": 24}, answer["scope"])
        self.assertEqual((24, 1, 10, 10), (answer["total"], answer["page"], answer["per_page"], len(answer["runs"])))
        self.assertEqual([True] * 7 + [False] * 3, [run["status"] in ACTIVE for run in answer["runs"]])

    def test_actifs_puis_finis_chacun_du_plus_recent_au_plus_ancien(self):
        runs = self.page(per_page=100)["runs"]
        for part in (runs[:7], runs[7:]):
            started = [run["started_at"] for run in part]
            self.assertEqual(sorted(started, reverse=True), started)

    def test_la_derniere_page_porte_le_reste_et_une_page_au_dela_y_ramene(self):
        self.assertEqual(4, len(self.page(page=3)["runs"]))
        beyond = self.page(page=9)
        self.assertEqual((3, 4), (beyond["page"], len(beyond["runs"])))

    def test_un_projet_ne_montre_que_ses_runs(self):
        answer = self.page(project="bdridi/flownest", per_page=100)
        self.assertEqual({"project": "bdridi/flownest", "runs": 12}, answer["scope"])
        self.assertEqual(12, answer["total"])
        self.assertEqual({"bdridi/flownest"}, {run["project"] for run in answer["runs"]})

    def test_un_workflow_filtre_la_liste_sans_toucher_au_perimetre(self):
        answer = self.page(workflow="heal", per_page=100)
        self.assertEqual(24, answer["scope"]["runs"])
        self.assertEqual({"heal"}, {run["workflow"] for run in answer["runs"]})
        self.assertEqual(len(answer["runs"]), answer["total"])

    def test_chaque_ligne_porte_son_cout(self):
        run = self.page()["runs"][0]
        self.assertEqual(1, run["priced"])
        self.assertGreater(run["cost_usd"], 0)

    def test_une_page_illisible_rend_la_premiere_et_la_taille_est_plafonnee(self):
        answer = self.page(page="x", per_page=100000)
        self.assertEqual((1, 100), (answer["page"], answer["per_page"]))


class SearchTest(_SeededBase):
    def found(self, q):
        return [(run["issue"], run["title"]) for run in self.page(q=q)["runs"]]

    def test_chaque_ligne_porte_le_titre_de_son_issue_et_aucun_pour_une_demande(self):
        runs = self.page(per_page=100)["runs"]
        self.assertIn((212, "Offline sync for notes"), [(run["issue"], run["title"]) for run in runs])
        self.assertEqual({None}, {run["title"] for run in runs if run["issue"] is None})

    def test_la_recherche_trouve_par_numero_d_issue_par_titre_et_par_id(self):
        expected = [(212, "Offline sync for notes")]
        run_id = self.page(q="#212")["runs"][0]["id"]
        for q in ("#212", "offline sync", run_id):
            self.assertEqual(expected, self.found(q), q)

    def test_la_recherche_trouve_une_demande_par_son_texte(self):
        self.assertEqual(["Collector drafts"], [run["request"] for run in self.page(q="collector dr")["runs"]])

    def test_les_jokers_de_like_sont_pris_au_pied_de_la_lettre(self):
        for q in ("%", "_", "\\"):
            self.assertEqual(0, self.page(q=q)["total"], q)


class ActiveBandTest(_SeededBase):
    def test_les_actifs_par_statut_puis_par_famille_le_shaping_d_abord(self):
        active = self.page()["active"]
        self.assertEqual((5, 1, 1), (active["running"], active["waiting"], active["escalated"]))
        self.assertEqual([("shaping", 3, [("frame", 1), ("qualify", 1), ("shape", 1)]),
                          ("building", 4, [("build", 2), ("heal", 1), ("quick", 1)])],
                         [(family["family"], family["runs"], [(w["workflow"], w["runs"]) for w in family["workflows"]])
                          for family in active["families"]])

    def test_les_filtres_ne_changent_pas_le_bandeau(self):
        self.assertEqual(self.page()["active"], self.page(status="done", family="building", q="zzz")["active"])

    def test_le_bandeau_suit_le_perimetre(self):
        active = self.page(project="bdridi/lephare")["active"]
        self.assertEqual((1, 0, 0), (active["running"], active["waiting"], active["escalated"]))


class QuietMachineTest(_SeededBase):
    state = "quiet-machine"

    def test_rien_ne_tourne(self):
        self.assertEqual({"running": 0, "waiting": 0, "escalated": 0, "families": []}, self.page()["active"])


class FacetsTest(_SeededBase):
    def workflows(self, **query):
        return {line["workflow"]: line["runs"] for line in self.page(**query)["facets"]["workflow"]}

    def families(self, **query):
        return [(line["family"], line["runs"]) for line in self.page(**query)["facets"]["family"]]

    def test_sans_filtre_les_comptes_portent_sur_tout_le_perimetre_et_pas_sur_la_page(self):
        facets = self.page()["facets"]
        self.assertEqual({"": 24, "active": 7, "escalated": 1, "done": 14, "failed": 2, "parked": 1}, facets["status"])
        self.assertEqual(24, sum(self.workflows().values()))

    def test_le_statut_ignore_son_propre_filtre_et_applique_les_autres(self):
        counts = self.page(status="done", family="shaping")["facets"]["status"]
        self.assertEqual(self.page(family="shaping")["total"], counts[""])
        self.assertEqual(3, counts["active"])

    def test_la_famille_ignore_la_famille_choisie_et_garde_les_familles_sans_run(self):
        self.assertEqual([("shaping", 3), ("building", 4)], self.families(status="active", family="building"))
        self.assertEqual([("shaping", 0), ("building", 0)], self.families(q="zzz"))

    def test_actifs_et_building_ne_listent_que_les_workflows_du_building(self):
        found = self.workflows(status="active", family="building", workflow="heal")
        self.assertEqual({"build": 2, "heal": 1, "improve": 0, "quick": 1, "strict-quick": 0}, found)

    def test_les_workflows_sont_ranges_par_famille_le_shaping_d_abord(self):
        lines = self.page()["facets"]["workflow"]
        self.assertEqual(["shaping"] * 3 + ["building"] * 5, [line["family"] for line in lines])

    def test_les_comptes_suivent_le_projet(self):
        facets = self.page(project="bdridi/flownest")["facets"]
        self.assertEqual(12, facets["status"][""])
        self.assertEqual(12, sum(line["runs"] for line in facets["family"]))


class LargeBaseTest(_SeededBase):
    def fill(self):
        SqliteStore(str(self.path)).close()
        with closing(sqlite3.connect(self.path)) as base, base:
            base.executemany("INSERT INTO runs(id, workflow, family, project, status, started_at) "
                             "VALUES (?, 'build', 'building', 'acme/app', 'done', '2026-01-01T10:00:00')",
                             [(f"r{number:04}",) for number in range(5000)])

    def test_cinq_mille_runs_n_en_rendent_que_dix(self):
        answer = self.page()
        self.assertEqual((10, 5000), (len(answer["runs"]), answer["total"]))
