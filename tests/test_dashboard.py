"""Tests du dashboard : une base temporaire au schéma de l'architecture §7, le serveur dans un thread, les réponses JSON."""

import json
from datetime import datetime, timezone
import sqlite3
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from runwright.dashboard import demo
from runwright.dashboard.server import make_server

SCHEMA = """
CREATE TABLE runs(id TEXT PRIMARY KEY, workflow TEXT, family TEXT, project TEXT, issue INTEGER, request TEXT,
    mission TEXT, owner TEXT, mode TEXT, node TEXT, status TEXT, state_json TEXT, pid INTEGER, terminal TEXT,
    started_at TEXT, updated_at TEXT);
CREATE TABLE events(id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, at TEXT, kind TEXT, node TEXT, data_json TEXT);
CREATE TABLE messages(id TEXT PRIMARY KEY, run_id TEXT, at TEXT);
CREATE TABLE missions(id TEXT PRIMARY KEY, project TEXT, milestone TEXT, captain TEXT, status TEXT, orders_json TEXT,
    budget_usd REAL, spent_usd REAL, report TEXT, started_at TEXT, updated_at TEXT);
CREATE TABLE costs(id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT, run_id TEXT, agent TEXT, unit TEXT, node TEXT,
    role TEXT, model TEXT, day TEXT, tokens_in INTEGER, tokens_out INTEGER, cache_read INTEGER, cache_write INTEGER,
    usd REAL, responses INTEGER, at TEXT);
CREATE TABLE agents(name TEXT PRIMARY KEY, terminal TEXT, status TEXT, model TEXT, updated_at TEXT);
CREATE TABLE schema_version(version INTEGER);
"""


def _remplir(chemin):
    base = sqlite3.connect(chemin)
    base.executescript(SCHEMA)
    runs = [
        ("r1", "build", "building", "shop", 41, None, "v1", "captain:shop:v1", "assisted", "merge", "done", "2026-01-01T10:00:00", "2026-01-01T11:00:00"),
        ("r2", "build", "building", "shop", 42, None, "v1", "captain:shop:v1", "assisted", "proof", "escalated", "2026-01-01T12:00:00", "2026-01-01T12:30:00"),
        ("r3", "shape", "shaping", "blog", None, "Une idée", None, "first-mate", "autopilot", "product", "running", "2026-01-01T13:00:00", "2026-01-01T13:01:00"),
        ("r4", "deploy", "building", "blog", 7, None, None, "first-mate", "assisted", "ship", "done", "2026-01-01T09:00:00", "2026-01-01T09:30:00"),
    ]
    base.executemany("INSERT INTO runs VALUES (?,?,?,?,?,?,?,?,?,?,?,'{\"id\":\"x\"}',NULL,NULL,?,?)", runs)
    evenements = [
        ("r1", "node_started", "code", {}), ("r1", "worker_report", "code", {"result": "done", "summary": "Fait."}),
        ("r1", "node_result", "code", {"result": "done"}),
        ("r2", "node_started", "proof", {}),
        ("r2", "escalation", "proof", {"cause": "proof.loop", "context": "Rouge deux fois.", "tried": {"retries": 2}, "recommendation": "Revoir le plan."}),
        ("r1", "decided_alone", "code", {"decision": "Arrondi au centime."}),
    ]
    base.executemany("INSERT INTO events(run_id, at, kind, node, data_json) VALUES (?, '2026-01-01T10:05:00', ?, ?, ?)",
                     [(run, kind, noeud, json.dumps(data)) for run, kind, noeud, data in evenements])
    aujourd_hui = datetime.now(timezone.utc).date().isoformat()
    couts = [("s1", "r1", None, "code", "developer", "2026-01-01", 1.0, 3), ("s1", "r1", None, "code", "developer", aujourd_hui, 0.5, 2),
             ("s2", None, "first-mate", "", "first-mate", aujourd_hui, 0.25, 4)]
    base.executemany("""INSERT INTO costs(source, run_id, agent, unit, node, role, model, day, tokens_in, tokens_out,
                        cache_read, cache_write, usd, responses, at) VALUES (?,?,?,'',?,?,'m',?,100,50,1000,200,?,?,'2026-01-01T10:10:00')""", couts)
    base.execute("INSERT INTO missions VALUES ('v1','shop','v1','captain:shop:v1','active','{\"issues\":[41,42]}',20.0,1.5,'Rapport','2026-01-01T08:00:00','2026-01-01T12:00:00')")
    base.execute("INSERT INTO agents VALUES ('first-mate','t1','running','opus','2026-01-01T12:00:00')")
    base.commit()
    base.close()


class TestDashboard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dossier = tempfile.TemporaryDirectory()
        cls.base = str(Path(cls.dossier.name) / "runwright.db")
        _remplir(cls.base)
        cls.serveur = make_server(cls.base, 0)
        cls.port = cls.serveur.server_address[1]
        threading.Thread(target=cls.serveur.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.serveur.shutdown()
        cls.serveur.server_close()
        cls.dossier.cleanup()

    def _get(self, chemin, brut=False):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{chemin}") as reponse:
            corps = reponse.read()
            return corps if brut else json.loads(corps)

    def test_le_serveur_n_ecoute_que_sur_127_0_0_1(self):
        self.assertEqual(self.serveur.server_address[0], "127.0.0.1")

    def test_la_vue_d_ensemble_donne_les_runs_vivants_et_les_agents(self):
        vue = self._get("/api/overview")
        self.assertEqual({r["id"] for r in vue["live"]}, {"r2", "r3"})
        self.assertEqual(vue["agents"][0]["name"], "first-mate")
        self.assertEqual(vue["projects"], ["blog", "shop"])

    def test_la_vue_d_ensemble_donne_la_version_du_plugin_qui_la_sert(self):
        racine = Path(__file__).resolve().parent.parent
        attendue = json.loads((racine / ".claude-plugin" / "plugin.json").read_text())["version"]
        self.assertEqual(self._get("/api/overview")["plugin_version"], attendue)

    def test_une_escalade_ouverte_porte_sa_cause_et_sa_recommandation(self):
        escalades = self._get("/api/overview")["escalations"]
        self.assertEqual(len(escalades), 1)
        self.assertEqual(escalades[0]["run"], "r2")
        self.assertEqual(escalades[0]["cause"], "proof.loop")
        self.assertEqual(escalades[0]["recommendation"], "Revoir le plan.")
        self.assertEqual(escalades[0]["tried"], {"retries": 2})

    def test_les_workflows_viennent_de_la_base_sans_nom_ecrit_en_dur(self):
        noms = {w["name"]: w for w in self._get("/api/overview")["workflows"]}
        self.assertEqual(set(noms), {"build", "shape", "deploy"})
        self.assertEqual(noms["build"]["runs"], 2)
        self.assertEqual(noms["build"]["escalated"], 1)

    def test_les_couts_disent_combien_de_runs_sont_chiffres(self):
        couts = self._get("/api/overview")["costs"]
        self.assertEqual((couts["priced"], couts["runs"]), (1, 4))
        self.assertAlmostEqual(couts["usd"], 1.75)
        self.assertEqual((couts["cache_read"], couts["cache_write"]), (3000, 600))

    def test_les_periodes_comptent_les_jours_recents_et_le_pilotage_a_part(self):
        periodes = self._get("/api/overview")["costs"]["periods"]
        self.assertAlmostEqual(periodes["today"]["usd"], 0.75)
        self.assertAlmostEqual(periodes["today"]["piloting"], 0.25)
        self.assertAlmostEqual(periodes["month"]["usd"], 0.75)

    def test_la_page_couts_rend_le_box_office_des_runs_et_du_pilotage(self):
        couts = self._get("/api/costs")
        self.assertEqual(couts["runs"]["coverage"]["costed"], 1)
        self.assertAlmostEqual(couts["runs"]["totals"]["usd"], 1.5)
        self.assertAlmostEqual(couts["piloting"]["usd"], 0.25)
        self.assertEqual(len(couts["runs"]["by_day"]), 30)

    def test_la_page_couts_d_un_projet_garde_le_first_mate_de_la_machine(self):
        couts = self._get("/api/costs?project=blog")
        self.assertEqual((couts["runs"]["coverage"]["runs"], couts["runs"]["totals"]["usd"]), (2, 0))
        self.assertAlmostEqual(couts["piloting"]["usd"], 0.25)

    def test_le_quota_note_a_cote_de_la_base_est_rendu(self):
        self.assertIsNone(self._get("/api/costs")["quota"])
        capacite = Path(self.base).parent / "capacity"
        capacite.mkdir(exist_ok=True)
        (capacite / "claude.json").write_text(json.dumps({"captured_at": "2026-01-01T10:00:00+00:00",
                                                          "windows": {"five_hour": {"used_percent": 42.0, "resets_at": ""}}}))
        self.addCleanup((capacite / "claude.json").unlink)
        quota = self._get("/api/overview")["quota"]
        self.assertEqual((quota["windows"]["five_hour"]["used_percent"], quota["stale"]), (42.0, True))

    def test_le_pilotage_est_un_poste_des_workflows(self):
        par_workflow = {g["name"]: g for g in self._get("/api/overview")["costs"]["by_workflow"]}
        self.assertAlmostEqual(par_workflow["pilotage"]["usd"], 0.25)
        self.assertEqual(par_workflow["build"]["turns"], 5)

    def test_la_version_ne_change_pas_tant_que_la_base_n_a_pas_bouge(self):
        version = self._get("/api/overview")["version"]
        self.assertEqual(self._get(f"/api/overview?since={version}"), {"version": version, "unchanged": True})

    def test_la_version_change_quand_la_base_bouge(self):
        version = self._get("/api/overview")["version"]
        base = sqlite3.connect(self.base)
        base.execute("INSERT INTO events(run_id, at, kind, node, data_json) VALUES ('r3','2026-01-01T13:02:00','node_started','product','{}')")
        base.commit()
        base.close()
        self.assertNotEqual(self._get(f"/api/overview?since={version}")["version"], version)

    def test_les_runs_se_filtrent_par_workflow_et_par_projet(self):
        self.assertEqual({r["id"] for r in self._get("/api/runs?workflow=build")["runs"]}, {"r1", "r2"})
        self.assertEqual({r["id"] for r in self._get("/api/runs?workflow=deploy&project=blog")["runs"]}, {"r4"})
        self.assertEqual(self._get("/api/runs?workflow=build&project=blog")["runs"], [])

    def test_un_run_rend_son_etat_ses_evenements_ses_rapports_et_ses_couts(self):
        detail = self._get("/api/run/r1")
        self.assertEqual(detail["run"]["status"], "done")
        self.assertEqual(detail["state"], {"id": "x"})
        self.assertIn("worker_report", [e["kind"] for e in detail["events"]])
        self.assertEqual(detail["reports"][0]["summary"], "Fait.")
        self.assertAlmostEqual(detail["run"]["cost_usd"], 1.5)
        (ligne,) = detail["costs"]  # les jours d'un même nœud, rôle et modèle sont regroupés
        self.assertEqual((ligne["node"], ligne["responses"], ligne["cache_read"]), ("code", 5, 2000))

    def test_un_run_rend_son_workflow_dessine_d_avance(self):
        flow = self._get("/api/run/r1")["flow"]
        noeuds = {n["name"]: n for n in flow["nodes"]}
        self.assertEqual(flow["start"], "home_worktree")
        self.assertEqual(noeuds["code"]["for_each"], "repos")
        self.assertIn({"result": "red", "next": "code", "max": 2}, noeuds["proof"]["on"])

    def test_un_workflow_introuvable_n_a_pas_de_dessin(self):
        self.assertIsNone(self._get("/api/run/r4")["flow"])

    def test_un_run_multi_repo_rend_une_ligne_par_repo_et_les_repos_en_jeu(self):
        contexte = {"repos": {"api": {"branch": "feat/a", "pr": 12, "url": "https://github.com/acme/api/"},
                              "web": {"branch": "feat/w", "pr": 5}},
                    "in_play": ["api", "web"], "focus": ["web"]}
        base = sqlite3.connect(self.base)
        base.execute("INSERT INTO runs VALUES ('r5','build','building','flow',9,NULL,NULL,'o','assisted','review','running',?,NULL,NULL,'2026-01-02T10:00:00','2026-01-02T10:01:00')",
                     (json.dumps({"context": contexte}),))
        base.execute("INSERT INTO events(run_id, at, kind, node, data_json) VALUES ('r5','2026-01-02T10:00:30','node_result','review',?)",
                     (json.dumps({"result": "approved", "repo": "api"}),))
        base.commit()
        base.close()
        detail = self._get("/api/run/r5")
        api, web = detail["repos"]
        self.assertEqual((api["name"], api["branch"], api["pr_url"], api["in_play"], api["focus"]),
                         ("api", "feat/a", "https://github.com/acme/api/pull/12", True, False))
        self.assertEqual((web["pr"], web["pr_url"], web["focus"]), (5, None, True))
        self.assertEqual(detail["events"][0]["data"]["repo"], "api")

    def test_un_run_a_l_ancienne_forme_garde_sa_pr_a_plat(self):
        base = sqlite3.connect(self.base)
        base.execute("INSERT INTO runs VALUES ('r6','build','building','shop',3,NULL,NULL,'o','assisted','merge','done',?,NULL,NULL,'2026-01-03T10:00:00','2026-01-03T10:01:00')",
                     (json.dumps({"context": {"branch": "feat/x", "pr": 7}}),))
        base.commit()
        base.close()
        self.assertEqual(self._get("/api/run/r6")["repos"], [{"name": None, "branch": "feat/x", "pr": 7, "pr_url": None,
                                                              "in_play": False, "focus": False}])

    def test_un_run_escalade_porte_son_escalade(self):
        self.assertEqual(self._get("/api/run/r2")["escalation"]["cause"], "proof.loop")

    def test_un_run_inconnu_est_refuse(self):
        with self.assertRaises(urllib.error.HTTPError) as erreur:
            self._get("/api/run/absent")
        erreur.exception.close()
        self.assertEqual(erreur.exception.code, 404)

    def test_une_mission_rend_son_avancement_son_budget_et_ses_decisions_seul(self):
        mission = self._get("/api/missions")["missions"][0]
        self.assertEqual(mission["progress"], {"done": 1, "total": 2})
        self.assertEqual((mission["budget_usd"], mission["spent_usd"]), (20.0, 1.5))
        self.assertEqual(mission["report"], "Rapport")
        self.assertEqual(mission["decided_alone"][0]["data"]["decision"], "Arrondi au centime.")

    def test_la_page_et_les_fichiers_vendor_sont_servis(self):
        self.assertIn(b"Runwright", self._get("/", brut=True))
        self.assertGreater(len(self._get("/vendor/mermaid.min.js", brut=True)), 1000)

    def test_un_chemin_hors_de_la_page_et_de_vendor_est_refuse(self):
        for chemin in ("/server.py", "/vendor/../server.py"):
            with self.assertRaises(urllib.error.HTTPError) as erreur:
                self._get(chemin)
            erreur.exception.close()
            self.assertEqual(erreur.exception.code, 404)

    def test_la_base_est_lue_en_lecture_seule(self):
        serveur_base = self.serveur.db_path
        from runwright.dashboard.server import _read_only
        connexion = _read_only(serveur_base)
        with self.assertRaises(sqlite3.OperationalError):
            connexion.execute("DELETE FROM runs")
        connexion.close()

    def test_la_base_de_demonstration_donne_les_quatre_workflows_et_une_escalade(self):
        with tempfile.TemporaryDirectory() as dossier:
            chemin = str(Path(dossier) / "demo.db")
            demo.seed(chemin)
            serveur = make_server(chemin, 0)
            threading.Thread(target=serveur.serve_forever, daemon=True).start()
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{serveur.server_address[1]}/api/overview") as reponse:
                    vue = json.loads(reponse.read())
            finally:
                serveur.shutdown()
                serveur.server_close()
        self.assertEqual({w["name"] for w in vue["workflows"]}, {"shape", "frame", "build", "quick"})
        self.assertEqual(len(vue["escalations"]), 1)
        self.assertEqual(len(vue["missions"]), 1)


if __name__ == "__main__":
    unittest.main()
