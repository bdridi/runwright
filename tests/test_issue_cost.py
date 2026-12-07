"""#146 : ce qu'une issue a coûté, tous ses runs réunis, par rôle, sur la page d'un run. La page se joue dans `node`,
comme pour l'anglais (#139)."""

import re
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from runwright.adapters.sqlite_store import SqliteStore
from runwright.dashboard import demo, server
from tests.test_dashboard_english import _labels, _play, _words

PROJECT, OTHER = "acme/runwright", "acme/tether"  # non inscrits au registre : leurs workflows sont les intégrés
CURRENT = "strict-quick-136-fc2f"

THREE = [  # id, workflow, famille, nœud, statut, il y a (minutes), coûts par rôle
    ("shape-136-a1b2", "shape", "shaping", "publish", "done", 1800,
     {"product": 0.85, "architect": 0.45, "captain": 0.10}),
    ("heal-136-c3d4", "heal", "building", "cleanup", "failed", 180,
     {"diagnoser": 0.30, "developer": 0.70, "reviewer": 0.25, "captain": 0.10}),
    (CURRENT, "strict-quick", "building", "wait_ci", "escalated", 36,
     {"architect": 0.85, "developer": 1.75, "reviewer": 0.80, "captain": 0.25}),
]


class _Base(unittest.TestCase):
    """Une base vide au schéma du vrai store, relue comme le serveur la lit : `mode=ro`, lignes nommées."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "runwright.db"
        SqliteStore(str(self.path)).close()
        self.connection = sqlite3.connect(f"file:{self.path.as_posix()}?mode=ro", uri=True)
        self.connection.row_factory = sqlite3.Row
        self.addCleanup(self.connection.close)

    def add(self, run_id, workflow="build", family="building", node="code", status="done", ago=10, costs=None,
            project=PROJECT, issue=136):
        with closing(sqlite3.connect(self.path)) as base, base:
            demo._run(base, demo._Clock(), run_id, workflow, family, project, issue, None, status, node, ago,
                      [("node_started", node, {}, ago)], [])
        self.spend(run_id, costs or {}, run_id=run_id)

    def spend(self, source, costs, **attribution):
        """Les lignes de coût d'un journal de session, notées comme le monitor les note."""
        store = SqliteStore(str(self.path))
        store.replace_costs(source, [{"role": role, "usd": usd, "model": "m", "tokens_in": 1, "tokens_out": 1,
                                      "cache_read": 1, "cache_write": 1, "responses": 1, **attribution}
                                     for role, usd in costs.items()])
        store.close()

    def page(self, run_id=CURRENT) -> str:
        return _play("return runPage();", data=server.run_detail(self.connection, run_id))


class _Issue136(_Base):
    """Les trois runs de l'issue #136 des critères, et une session du first-mate rattachée à aucun run."""

    def setUp(self):
        super().setUp()
        for run in THREE:
            self.add(*run)
        self.spend("first-mate-session", {"first-mate": 9.99}, agent="first-mate")


def _block(page: str) -> str:
    """Le bloc du coût de l'issue sur la page d'un run ; vide quand elle n'en a pas."""
    found = re.search(r'<div class="card icost">.*?<div class="ic-runs">.*?</div></div>', page, re.S)
    return found.group() if found else ""


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class BlockTest(_Issue136):
    """C1 : le bloc."""

    def test_le_titre_donne_le_total_de_l_issue_et_le_nombre_de_ses_runs(self):
        self.assertEqual("Issue #136 · $6.40 across 3 runs", _labels(_block(self.page()), "b")[0])

    def test_la_legende_donne_a_chaque_role_son_montant_et_sa_part(self):
        self.assertEqual(["product $0.85 · 13%", "architect $1.30 · 20%", "developer $2.45 · 38%",
                          "reviewer $1.05 · 16%", "diagnoser $0.30 · 5%", "steering $0.45 · 7%"],
                         _labels(_block(self.page()), "li"))

    def test_la_barre_a_un_segment_par_role_a_sa_largeur(self):
        widths = re.findall(r'<i style="--c:var\((--\w+)\);width:([\d.]+)%"', _block(self.page()))
        self.assertEqual(["--product", "--architect", "--developer", "--reviewer", "--diagnoser", "--steering"],
                         [color for color, _ in widths])
        self.assertAlmostEqual(100, sum(float(width) for _, width in widths))

    def test_un_role_sans_depense_garde_sa_ligne_grisee_sans_part_ni_segment(self):
        self.add("build-7-0001", costs={"developer": 1.0}, issue=7)
        block = _block(self.page("build-7-0001"))
        self.assertEqual("steering $0.00", _labels(block, "li")[-1])
        self.assertEqual(5, block.count('<li class="zero"'))
        self.assertEqual(1, block.count("width:"))

    def test_un_role_hors_des_six_a_sa_ligne_apres_eux(self):
        self.add("build-7-0001", costs={"developer": 1.0, "director": 3.0, "": 1.0}, issue=7)
        lines = _labels(_block(self.page("build-7-0001")), "li")
        self.assertEqual(["no role $1.00 · 20%", "director $3.00 · 60%"], lines[6:])

    def test_le_chiffre_du_run_se_distingue_de_celui_de_l_issue(self):
        self.assertIn("Cost of this run $3.65", _words(self.page()))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ChipsTest(_Issue136):
    """C2 : une pastille par run."""

    def chips(self, run_id=CURRENT) -> list[tuple[str, str, str]]:
        """Chaque pastille : sa classe, son adresse, ce qu'on y lit."""
        found = re.findall(r'<a class="([^"]*)" href="([^"]*)"[^>]*>(.*?)</a>', _block(self.page(run_id)), re.S)
        return [(marked, address, _words(inside)) for marked, address, inside in found]

    def test_chaque_run_dit_son_workflow_son_cout_et_son_statut_le_plus_recent_d_abord(self):
        self.assertEqual(["strict-quick $3.65 Needs a decision", "heal $1.35 Failed", "shape $1.40 Done"],
                         [words for _, _, words in self.chips()])

    def test_seule_la_pastille_du_run_affiche_est_marquee(self):
        self.assertEqual(["here", "", ""], [marked for marked, _, _ in self.chips()])
        self.assertEqual(["", "here", ""], [marked for marked, _, _ in self.chips("heal-136-c3d4")])

    def test_chaque_pastille_ouvre_la_page_de_son_run(self):
        self.assertEqual([f"#/run/{CURRENT}", "#/run/heal-136-c3d4", "#/run/shape-136-a1b2"],
                         [address for _, address, _ in self.chips()])


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class KeyedByProjectAndIssueTest(_Issue136):
    """C3 : la clé est (projet, issue)."""

    def setUp(self):
        super().setUp()
        self.add("build-136-9999", costs={"developer": 5.0}, project=OTHER)

    def test_chaque_projet_ne_somme_que_ses_runs(self):
        self.assertEqual("Issue #136 · $6.40 across 3 runs", _labels(_block(self.page()), "b")[0])
        self.assertEqual("Issue #136 · $5.00 across 1 run", _labels(_block(self.page("build-136-9999")), "b")[0])
        self.assertNotIn("build-136-9999", _block(self.page()))

    def test_un_run_sans_issue_n_a_pas_de_bloc(self):
        self.add("shape-req-1bd5", "shape", "shaping", "frame", costs={"director": 1.07}, issue=None)
        self.add("shape-req-2ce6", "shape", "shaping", "frame", costs={"director": 2.0}, issue=None)
        self.assertIsNone(server.run_detail(self.connection, "shape-req-1bd5")["issue_cost"])
        page = self.page("shape-req-1bd5")
        self.assertEqual("", _block(page))
        self.assertNotIn("Issue #", page)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class UnpricedTest(_Base):
    """C4 : les coûts sans prix."""

    def setUp(self):
        super().setUp()
        self.add("shape-136-a1b2", "shape", "shaping", "publish", ago=300, costs={"product": 1.40})
        self.add("heal-136-c3d4", "heal", node="cleanup", status="failed", ago=200, costs={"developer": None})
        self.add(CURRENT, "strict-quick", node="wait_ci", status="escalated", ago=100,
                 costs={"developer": 2.40, "reviewer": 1.00})

    def tab(self, run_id) -> str:
        return _play("return costTab(given.data);", data=server.run_detail(self.connection, run_id))

    def test_le_titre_dit_combien_de_runs_ont_un_prix(self):
        self.assertEqual("Issue #136 · $4.80 · 2 of 3 priced", _labels(_block(self.page()), "b")[0])

    def test_la_pastille_d_un_run_sans_prix_le_dit(self):
        chips = [_words(inside) for inside in re.findall(r"<a [^>]*>(.*?)</a>", _block(self.page()), re.S)]
        self.assertEqual(["strict-quick $3.40 Needs a decision", "heal not priced Failed", "shape $1.40 Done"], chips)

    def test_l_onglet_cost_donne_la_repartition_du_seul_run(self):
        tab = self.tab(CURRENT)
        self.assertEqual(["This run by role"], _labels(tab, "h3"))
        self.assertEqual(["product $0.00", "architect $0.00", "developer $2.40 · 71%", "reviewer $1.00 · 29%",
                          "diagnoser $0.00", "steering $0.00"], _labels(tab, "li"))
        self.assertIn("Total · API-rate equivalent $3.40", _words(tab))

    def test_un_run_sans_prix_n_a_pas_de_repartition_a_zero(self):
        tab = self.tab("heal-136-c3d4")
        self.assertEqual([], _labels(tab, "li"))
        self.assertIn("Total · API-rate equivalent —", _words(tab))


if __name__ == "__main__":
    unittest.main()
