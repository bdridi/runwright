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
from runwright.dashboard.flow import flow_of
from runwright.dashboard.server import make_server, overview

SCHEMA = """
CREATE TABLE runs(id TEXT PRIMARY KEY, workflow TEXT, family TEXT, project TEXT, issue INTEGER, request TEXT,
    mission TEXT, owner TEXT, mode TEXT, node TEXT, status TEXT, state_json TEXT, pid INTEGER, terminal TEXT,
    started_at TEXT, updated_at TEXT, title TEXT);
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


# Un frame lancé hors de la mission (comme avant 0.7.0), dont les drafts visent son milestone : a et b publiés, c pas encore.
FRAME_STATE = {"context": {
    "drafts": [{"key": "a", "title": "Panier", "milestone": "v1"},
               {"key": "b", "title": "Paiement", "milestone": "v1", "blocked_by": ["a"]},
               {"key": "c", "title": "Reçu", "milestone": "v1", "blocked_by": ["b"]}],
    "published": {"a": 41, "b": 43}}}


def _remplir(chemin):
    base = sqlite3.connect(chemin)
    base.executescript(SCHEMA)
    runs = [
        ("r1", "build", "building", "shop", 41, None, "v1", "captain:shop:v1", "assisted", "merge", "done", "2026-01-01T10:00:00", "2026-01-01T11:00:00"),
        ("r2", "build", "building", "shop", 42, None, "v1", "captain:shop:v1", "assisted", "proof", "escalated", "2026-01-01T12:00:00", "2026-01-01T12:30:00"),
        ("r3", "shape", "shaping", "blog", None, "Une idée", None, "first-mate", "autopilot", "product", "running", "2026-01-01T13:00:00", "2026-01-01T13:01:00"),
        ("r4", "deploy", "building", "blog", 7, None, None, "first-mate", "assisted", "ship", "done", "2026-01-01T09:00:00", "2026-01-01T09:30:00"),
    ]
    base.executemany("INSERT INTO runs VALUES (?,?,?,?,?,?,?,?,?,?,?,'{\"id\":\"x\"}',NULL,NULL,?,?,NULL)", runs)
    base.execute("INSERT INTO runs VALUES ('f1','frame','shaping','shop',NULL,'Cadrer v1',NULL,NULL,'autopilot','cleanup','done',?,"
                 "NULL,NULL,'2026-01-01T07:00:00','2026-01-01T07:30:00',NULL)", [json.dumps(FRAME_STATE)])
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
    base.execute("INSERT INTO missions VALUES ('v1','shop','v1','captain:shop:v1','active','{\"objective\":\"Livrer v1\",\"issues\":[41,42]}',20.0,1.5,'Rapport','2026-01-01T08:00:00','2026-01-01T12:00:00')")
    base.execute("INSERT INTO agents VALUES ('first-mate','t1','running','opus','2026-01-01T12:00:00')")
    base.commit()
    base.close()


class TestCouloirs(unittest.TestCase):
    """`overview.capacity` : la config vient du fournisseur `lanes`, l'usage de la base."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = str(Path(folder.name) / "runwright.db")
        _remplir(self.base)
        self.given = {"machine": {"building": 10, "shaping": 10}, "projects": {}, "findings": []}
        self.connection = sqlite3.connect(self.base)
        self.connection.row_factory = sqlite3.Row
        self.addCleanup(self.connection.close)

    def run_of(self, run_id, family, project, status="running", mode="review", mission=None):
        self.connection.execute("INSERT INTO runs(id, family, project, status, mode, mission) VALUES (?,?,?,?,?,?)",
                                (run_id, family, project, status, mode, mission))

    def test_l_usage_compte_les_runs_vivants_par_projet_et_par_famille(self):
        self.run_of("m1", "building", "shop", "waiting", mission="v1")  # un run de mission : dans son projet
        self.run_of("live", "shaping", "shop", mode="interactive")  # le shaping en direct : jamais compté
        view = overview(self.connection, lanes=lambda: self.given)["capacity"]
        self.assertEqual({"blog": {"shaping": 1}, "shop": {"building": 2}}, view["used"])
        self.assertEqual(self.given["machine"], view["machine"])

    def test_sans_fournisseur_la_capacite_est_nulle(self):
        self.assertIsNone(overview(self.connection)["capacity"])

    def test_un_changement_de_config_change_la_version(self):
        before = overview(self.connection, lanes=lambda: self.given)["version"]
        self.assertTrue(overview(self.connection, before, lanes=lambda: self.given).get("unchanged"))
        changed = {**self.given, "machine": {"building": 4, "shaping": 4}}
        self.assertNotEqual(before, overview(self.connection, before, lanes=lambda: changed)["version"])

    def test_le_serveur_rend_ce_que_donne_son_fournisseur(self):
        server = make_server(self.base, 0, lanes=lambda: self.given)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with urllib.request.urlopen(f"http://127.0.0.1:{server.server_address[1]}/api/overview") as reply:
            self.assertEqual(self.given["machine"], json.loads(reply.read())["capacity"]["machine"])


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
        self.assertEqual(set(noms), {"build", "shape", "deploy", "frame"})
        self.assertEqual(noms["build"]["runs"], 2)
        self.assertEqual(noms["build"]["escalated"], 1)

    def test_les_couts_disent_combien_de_runs_sont_chiffres(self):
        couts = self._get("/api/overview")["costs"]
        self.assertEqual((couts["priced"], couts["runs"]), (1, 5))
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

    def test_un_run_rend_le_titre_de_son_issue(self):
        base = sqlite3.connect(self.base)
        base.execute("INSERT INTO runs(id, workflow, family, project, issue, status, state_json, title) "
                     "VALUES ('t1','build','building','titres',8,'done','{}','Notes hors ligne')")
        base.commit()
        base.close()
        self.addCleanup(self._forget, "t1")
        self.assertEqual("Notes hors ligne", self._get("/api/run/t1")["run"]["title"])

    def _forget(self, run_id):
        base = sqlite3.connect(self.base)
        base.execute("DELETE FROM runs WHERE id = ?", (run_id,))
        base.commit()
        base.close()

    def test_la_liste_des_runs_se_lit_par_http_avec_ses_comptes(self):
        answer = self._get("/api/runs?project=shop&status=done&per_page=1&page=2")
        self.assertEqual((1, 2, 1), (answer["per_page"], answer["page"], len(answer["runs"])))
        self.assertEqual(answer["total"], answer["facets"]["status"]["done"])
        self.assertEqual({"project": "shop", "runs": answer["facets"]["status"][""]}, answer["scope"])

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
        base.execute("INSERT INTO runs VALUES ('r5','build','building','flow',9,NULL,NULL,'o','assisted','review','running',?,NULL,NULL,'2026-01-02T10:00:00','2026-01-02T10:01:00',NULL)",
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
        base.execute("INSERT INTO runs VALUES ('r6','build','building','shop',3,NULL,NULL,'o','assisted','merge','done',?,NULL,NULL,'2026-01-03T10:00:00','2026-01-03T10:01:00',NULL)",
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
        self.assertEqual(mission["progress"], {"done": 1, "total": 4})
        self.assertEqual((mission["budget_usd"], mission["spent_usd"]), (20.0, 1.5))
        self.assertEqual(mission["report"], "Rapport")
        self.assertEqual(mission["decided_alone"][0]["data"]["decision"], "Arrondi au centime.")

    def test_une_mission_rend_son_objectif_et_ses_deux_phases(self):
        mission = self._get("/api/missions")["missions"][0]
        self.assertEqual(mission["objective"], "Livrer v1")
        self.assertEqual([run["id"] for run in mission["phases"]["shaping"]], ["f1"])
        self.assertEqual(mission["phases"]["shaping"][0]["drafts"], 3)
        self.assertEqual([run["id"] for run in mission["phases"]["building"]], ["r1", "r2"])

    def test_le_programme_suit_les_drafts_du_frame_puis_les_issues_ajoutees_en_route(self):
        lignes = self._get("/api/missions")["missions"][0]["programme"]
        self.assertEqual([(l["issue"], l["title"], l["state"]) for l in lignes],
                         [(41, "Panier", "done"), (43, "Paiement", "todo"), (None, "Reçu", "draft"), (42, None, "escalated")])

    def test_une_ligne_du_programme_est_bloquee_tant_que_son_bloquant_n_est_pas_termine(self):
        lignes = self._get("/api/missions")["missions"][0]["programme"]
        self.assertEqual(lignes[1]["blocked_by"], [41])
        self.assertEqual(lignes[2]["blocked_by"], [43])
        self.assertEqual(lignes[2]["state"], "draft")

    def test_le_run_d_un_frame_rend_l_aboutissement_de_ses_drafts(self):
        aboutissement = self._get("/api/run/f1")["outcome"]
        self.assertEqual([(l["issue"], l["state"], l["run"]) for l in aboutissement],
                         [(41, "done", "r1"), (43, "todo", None), (None, "draft", None)])

    def test_un_run_building_n_a_pas_d_aboutissement(self):
        self.assertIsNone(self._get("/api/run/r1")["outcome"])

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


class TestEnAttente(unittest.TestCase):
    """#194 : la vue d'ensemble rend l'instantané des issues qui attendent, moins celles qui ont déjà un run vivant."""

    def setUp(self):
        dossier = tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        self.base = str(Path(dossier.name) / "runwright.db")
        _remplir(self.base)  # r2 (shop#42) escaladé, r3 en cours, r1 (shop#41) fini
        self.fichier = Path(dossier.name) / "waiting.json"
        self.connexion = sqlite3.connect(self.base)
        self.connexion.row_factory = sqlite3.Row
        self.addCleanup(self.connexion.close)

    def noter(self, *issues, captured_at="2026-12-09T12:00:00+00:00"):
        lignes = [{"project": project, "issue": issue, "title": f"Issue {issue}", "url": "", "workflow": "build"}
                  for project, issue in issues]
        self.fichier.write_text(json.dumps({"captured_at": captured_at, "waiting": lignes}))

    def en_attente(self):
        rendu = overview(self.connexion, waiting_path=self.fichier)["waiting"]
        return None if rendu is None else [(ligne["project"], ligne["issue"]) for ligne in rendu]

    def test_les_lignes_gardent_l_ordre_de_l_instantane(self):
        self.noter(("tether", 3), ("shop", 50), ("shop", 44))
        self.assertEqual(self.en_attente(), [("tether", 3), ("shop", 50), ("shop", 44)])

    def test_une_issue_au_run_vivant_est_retiree_meme_d_un_instantane_plus_ancien(self):
        self.noter(("shop", 42), ("shop", 41), ("blog", 42))
        self.assertEqual(self.en_attente(), [("shop", 41), ("blog", 42)])

    def test_sans_instantane_la_file_est_inconnue_et_non_vide(self):
        self.assertIsNone(self.en_attente())
        self.assertIsNone(overview(self.connexion)["waiting"])
        self.noter()
        self.assertEqual(self.en_attente(), [])

    def test_un_nouvel_instantane_change_la_version(self):
        sans = overview(self.connexion, waiting_path=self.fichier)["version"]
        self.noter(("shop", 50))
        premiere = overview(self.connexion, since=sans, waiting_path=self.fichier)
        self.noter(captured_at="2026-12-09T12:02:00+00:00")
        suivante = overview(self.connexion, since=premiere["version"], waiting_path=self.fichier)
        self.assertEqual(([ligne["issue"] for ligne in premiere["waiting"]], suivante["waiting"]), ([50], []))

    def test_le_serveur_lit_le_fichier_que_l_appelant_designe(self):
        self.noter(("shop", 50))
        serveur = make_server(self.base, 0, waiting_path=self.fichier)
        threading.Thread(target=serveur.serve_forever, daemon=True).start()
        self.addCleanup(serveur.server_close)
        self.addCleanup(serveur.shutdown)
        with urllib.request.urlopen(f"http://127.0.0.1:{serveur.server_address[1]}/api/overview") as reponse:
            self.assertEqual([ligne["issue"] for ligne in json.loads(reponse.read())["waiting"]], [50])


class TestAvancement(unittest.TestCase):
    """#195 : chaque run vivant dit jusqu'où il est allé : les nœuds distincts finis sur les nœuds de son workflow."""

    def setUp(self):
        dossier = tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        self.base = str(Path(dossier.name) / "runwright.db")
        _remplir(self.base)
        self.connexion = sqlite3.connect(self.base)
        self.connexion.row_factory = sqlite3.Row
        self.addCleanup(self.connexion.close)

    def finir(self, run, *noeuds):
        self.connexion.executemany("INSERT INTO events(run_id, at, kind, node, data_json) VALUES (?,'', 'node_result',?,'{}')",
                                   [(run, noeud) for noeud in noeuds])

    def avancement(self, run):
        return next(r for r in overview(self.connexion)["live"] if r["id"] == run)["progress"]

    def test_les_noeuds_distincts_finis_sur_les_noeuds_du_workflow(self):
        noeuds = [node["name"] for node in flow_of("build", "shop")["nodes"]]
        self.finir("r2", noeuds[0], noeuds[1], noeuds[1], "un-noeud-disparu")
        self.assertEqual(self.avancement("r2"), 2 / len(noeuds))

    def test_un_run_qui_n_a_rien_fini_est_au_depart(self):
        self.assertEqual(self.avancement("r2"), 0)

    def test_un_workflow_introuvable_laisse_l_avancement_inconnu(self):
        self.connexion.execute("UPDATE runs SET workflow = 'disparu' WHERE id = 'r2'")
        self.assertIsNone(self.avancement("r2"))


class ShipyardRoutesTest(unittest.TestCase):
    """Les deux lectures du Shipyard : le serveur route vers le fournisseur de l'appelant, sans toucher à la base."""

    def setUp(self):
        dossier = tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        self.base = str(Path(dossier.name) / "runwright.db")
        _remplir(self.base)
        self.asked = []

    def _serve(self, shipyard):
        serveur = make_server(self.base, 0, shipyard=shipyard)
        threading.Thread(target=serveur.serve_forever, daemon=True).start()
        self.addCleanup(serveur.server_close)
        self.addCleanup(serveur.shutdown)
        self.url = f"http://127.0.0.1:{serveur.server_address[1]}"

    def _get(self, path):
        try:
            with urllib.request.urlopen(self.url + path) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            with error:
                return error.code, json.loads(error.read())

    def _fake(self, workflow=None):
        def workflows(project):
            self.asked.append(("workflows", project))
            return {"project": project, "workflows": []}

        def one(project, layer, name):
            self.asked.append(("workflow", project, layer, name))
            return workflow

        return {"workflows": workflows, "workflow": one}

    def test_c1_la_liste_recoit_le_projet_choisi_ou_none_pour_tous(self):
        self._serve(self._fake())
        self.assertEqual((200, {"project": "bdridi/flownest", "workflows": []}),
                         self._get("/api/shipyard/workflows?project=bdridi/flownest"))
        self._get("/api/shipyard/workflows?project=")
        self.assertEqual([("workflows", "bdridi/flownest"), ("workflows", None)], self.asked)

    def test_c3_un_workflow_est_rendu_par_couche_et_nom(self):
        self._serve(self._fake({"name": "build", "text": "name: build\n"}))
        status, body = self._get("/api/shipyard/workflow?project=&layer=plugin&name=build")
        self.assertEqual((200, "build"), (status, body["name"]))
        self.assertEqual([("workflow", None, "plugin", "build")], self.asked)

    def test_c3_un_workflow_inconnu_est_un_404(self):
        self._serve(self._fake(None))
        self.assertEqual((404, {"error": "not found"}), self._get("/api/shipyard/workflow?layer=plugin&name=x"))

    def test_sans_fournisseur_ou_route_inconnue_404(self):
        self._serve(None)
        self.assertEqual(404, self._get("/api/shipyard/workflows")[0])
        self._serve(self._fake())
        self.assertEqual(404, self._get("/api/shipyard/blocks")[0])

    def test_un_fournisseur_qui_leve_est_un_500_et_le_reste_repond(self):
        def broken(project):
            raise RuntimeError("disk gone")

        self._serve({"workflows": broken})
        self.assertEqual((500, {"error": "disk gone"}), self._get("/api/shipyard/workflows"))
        self.assertEqual(200, self._get("/api/overview")[0])


class ShipyardWritesTest(unittest.TestCase):
    """Les deux écritures du Shipyard (`check`, `save`) : le corps JSON va au fournisseur de l'appelant, seul argument."""

    def setUp(self):
        dossier = tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        self.base = str(Path(dossier.name) / "runwright.db")
        _remplir(self.base)
        self.asked = []

    def _serve(self, shipyard):
        serveur = make_server(self.base, 0, shipyard=shipyard)
        threading.Thread(target=serveur.serve_forever, daemon=True).start()
        self.addCleanup(serveur.server_close)
        self.addCleanup(serveur.shutdown)
        self.url = f"http://127.0.0.1:{serveur.server_address[1]}"

    def _get(self, path):
        try:
            with urllib.request.urlopen(self.url + path) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            with error:
                return error.code, json.loads(error.read())

    def _post(self, path, body=None, origin="http://127.0.0.1:7800", kind="application/json", raw=None):
        headers = {"Content-Type": kind, **({"Origin": origin} if origin else {})}
        data = raw if raw is not None else json.dumps(body if body is not None else {}).encode()
        request = urllib.request.Request(self.url + path, data, headers)
        try:
            with urllib.request.urlopen(request) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            with error:
                text = error.read()
                return error.code, json.loads(text) if text.startswith(b"{") else text

    def _writes(self, **fakes):
        def record(name):
            def provider(body):
                self.asked.append((name, body))
                return fakes.get(name, {"ok": name})
            return provider
        return {"check": record("check"), "save": record("save"), "delete": record("delete")}

    def test_check_et_save_passent_le_corps_au_fournisseur_et_rendent_sa_reponse(self):
        self._serve(self._writes())
        self.assertEqual((200, {"ok": "check"}), self._post("/api/shipyard/check", {"text": "x"}))
        self.assertEqual((200, {"ok": "save"}), self._post("/api/shipyard/save", {"name": "a"}))
        self.assertEqual([("check", {"text": "x"}), ("save", {"name": "a"})], self.asked)

    def test_delete_passe_le_corps_au_fournisseur_et_n_est_pas_une_lecture(self):
        self._serve(self._writes())
        self.assertEqual((200, {"ok": "delete"}), self._post("/api/shipyard/delete", {"name": "a"}))
        self.assertEqual(404, self._get("/api/shipyard/delete")[0])
        self.assertEqual([("delete", {"name": "a"})], self.asked)

    def test_une_ecriture_du_shipyard_exige_une_origine_locale_et_du_json(self):
        self._serve(self._writes())
        for kwargs in ({"origin": None}, {"origin": "https://evil.example"}, {"kind": "text/plain"}):
            self.assertEqual(403, self._post("/api/shipyard/save", {}, **kwargs)[0], kwargs)
        self.assertEqual([], self.asked)

    def test_un_corps_qui_n_est_pas_un_objet_rend_400(self):
        self._serve(self._writes())
        self.assertEqual((400, {"error": "the body is not a JSON object"}), self._post("/api/shipyard/save", []))
        self.assertEqual(400, self._post("/api/shipyard/save", raw=b"{nope")[0])

    def test_une_route_inconnue_ou_sans_fournisseur_rend_404(self):
        self._serve(self._writes())
        self.assertEqual(404, self._post("/api/shipyard/blocks", {})[0])
        self.assertEqual(404, self._post("/api/shipyard/workflows", {})[0])
        self.assertEqual(404, self._get("/api/shipyard/save")[0])
        self.asked.clear()
        self._serve({})
        self.assertEqual(404, self._post("/api/shipyard/save", {})[0])

    def test_un_refus_rend_409_avec_ses_runs_et_une_panne_500(self):
        from runwright.dashboard.server import Refused

        def refuse(body):
            raise Refused("2 live runs use x", [{"id": "r1"}])

        def panne(body):
            raise OSError("disk gone")
        self._serve({"save": refuse, "check": panne})
        self.assertEqual((409, {"error": "2 live runs use x", "runs": [{"id": "r1"}]}),
                         self._post("/api/shipyard/save", {}))
        self.assertEqual((500, {"error": "disk gone"}), self._post("/api/shipyard/check", {}))

    def test_le_refus_du_quai_ne_rend_toujours_que_error(self):
        from runwright.dashboard.server import Refused

        def refuse():
            raise Refused("not now")
        serveur = make_server(self.base, 0, commands={"sail": refuse})
        threading.Thread(target=serveur.serve_forever, daemon=True).start()
        self.addCleanup(serveur.server_close)
        self.addCleanup(serveur.shutdown)
        self.url = f"http://127.0.0.1:{serveur.server_address[1]}"
        self.assertEqual((409, {"error": "not now"}), self._post("/api/sail"))


class DockDashboardTest(unittest.TestCase):
    """C8 : l'état du quai dans la vue d'ensemble, les deux seules écritures du dashboard, et la page."""

    def setUp(self):
        dossier = tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        self.base = str(Path(dossier.name) / "runwright.db")
        self.dock = Path(dossier.name) / "dock.json"
        _remplir(self.base)
        self.calls = []

    def _serve(self, **kwargs):
        serveur = make_server(self.base, 0, **kwargs)
        threading.Thread(target=serveur.serve_forever, daemon=True).start()
        self.addCleanup(serveur.server_close)
        self.addCleanup(serveur.shutdown)
        self.url = f"http://127.0.0.1:{serveur.server_address[1]}"

    def _commands(self):
        return {"dock": lambda park_gated: self.calls.append(("dock", park_gated)) or ["docking"],
                "sail": lambda: self.calls.append(("sail",)) or ["sailing again"]}

    def _post(self, path, body=None, origin="http://127.0.0.1:7800", kind="application/json"):
        headers = {"Content-Type": kind, **({"Origin": origin} if origin else {})}
        request = urllib.request.Request(self.url + path, json.dumps(body or {}).encode(), headers)
        try:
            with urllib.request.urlopen(request) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            with error:
                return error.code, error.read()

    def _overview(self, since=""):
        with urllib.request.urlopen(f"{self.url}/api/overview?since={since}") as response:
            return json.loads(response.read())

    def test_la_vue_d_ensemble_suit_le_fichier_du_quai(self):
        self._serve(dock_path=self.dock)
        before = self._overview()
        self.assertEqual({"state": "sailing"}, before["dock"])
        self.dock.write_text(json.dumps({"state": "docking", "by": "director"}))
        after = self._overview(before["version"])
        self.assertEqual("docking", after["dock"]["state"])

    def test_post_appelle_la_commande_et_rend_ses_lignes(self):
        self._serve(commands=self._commands())
        self.assertEqual((200, {"lines": ["docking"]}), self._post("/api/dock", {"park_gated": True}))
        self.assertEqual((200, {"lines": ["sailing again"]}), self._post("/api/sail"))
        self.assertEqual([("dock", True), ("sail",)], self.calls)

    def test_post_refuse_sans_origin_locale_ni_json(self):
        self._serve(commands=self._commands())
        for kwargs in ({"origin": None}, {"origin": "https://evil.example"}, {"kind": "text/plain"}):
            self.assertEqual(403, self._post("/api/dock", **kwargs)[0], kwargs)
        self.assertEqual([], self.calls)

    def test_post_sans_commandes_rend_404(self):
        self._serve()
        self.assertEqual(404, self._post("/api/sail")[0])

    def test_un_refus_rend_409_et_sa_raison(self):
        from runwright.dashboard.server import Refused

        def refuse():
            raise Refused("not now")
        self._serve(commands={"sail": refuse})
        status, body = self._post("/api/sail")
        self.assertEqual((409, {"error": "not now"}), (status, json.loads(body)))

    def test_la_page_porte_la_banniere_les_boutons_et_les_tags_des_missions(self):
        page = (Path(make_server.__code__.co_filename).parent / "index.html").read_text()
        for marker in ('id="dockbar"', "in harbour, no new runs", "/api/dock", "/api/sail", "park runs waiting on a gate",
                       "confirm(", "function dockTag"):
            self.assertIn(marker, page)


class PageMissionsTest(unittest.TestCase):
    """#1 : la page Missions doit mener à une mission par son id (#/missions/<id>), pas empiler toutes les fiches.

    Pas de moteur JavaScript en bibliothèque standard : on lit le source de la page, là où se décide le routage."""

    def setUp(self):
        self.page = (Path(make_server.__code__.co_filename).parent / "index.html").read_text()

    def _ligne(self, debut):
        return next(ligne for ligne in self.page.splitlines() if ligne.startswith(debut))

    def test_la_page_missions_lit_l_id_de_sa_route(self):
        pages = self._ligne("const PAGES")
        self.assertNotIn("missions:missionsPage", pages, "the Missions page ignores the mission id of #/missions/<id>")

    def test_la_page_missions_n_empile_pas_la_fiche_complete_de_chaque_mission(self):
        self.assertFalse("missions().map(missionCard)" in self.page, "the Missions page stacks every mission's full card")

    def test_le_tag_mission_d_un_run_mene_a_sa_mission(self):
        self.assertFalse('href="#/missions">mission' in self.page, "the run's mission tag links to the bare #/missions")



class ProgrammeDuMilestoneDashboardTest(unittest.TestCase):
    def test_la_mission_liste_les_issues_de_son_milestone(self):
        dossier = tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        chemin = str(Path(dossier.name) / "runwright.db")
        _base_de_stabilisation(chemin)
        serveur = make_server(chemin, 0)
        threading.Thread(target=serveur.serve_forever, daemon=True).start()
        self.addCleanup(serveur.server_close)
        self.addCleanup(serveur.shutdown)

        with urllib.request.urlopen(f"http://127.0.0.1:{serveur.server_address[1]}/api/missions") as reponse:
            mission = json.loads(reponse.read())["missions"][0]

        self.assertEqual([(l["issue"], l["title"], l["state"]) for l in mission["programme"]],
                         [(49, "Issue 49", "running"), (52, "Issue 52", "todo"),
                          (60, "Issue 60", "todo"), (68, "Issue 68", "todo")])
        self.assertEqual(mission["progress"], {"done": 0, "total": 4})
        self.assertNotIn("issues_json", mission)


def _base_de_stabilisation(chemin):
    issues = [{"number": n, "title": f"Issue {n}", "state": "open", "blocked_by": []} for n in (49, 52, 60, 68)]
    base = sqlite3.connect(chemin)
    base.executescript(SCHEMA + "ALTER TABLE missions ADD COLUMN issues_json TEXT;")
    base.execute("INSERT INTO runs VALUES ('r49','quick','building','shop',49,NULL,'shop:Stabilisation',NULL,'full','code',"
                 "'running','{}',NULL,NULL,'2026-01-01T10:00:00','2026-01-01T10:00:00',NULL)")
    base.execute("INSERT INTO missions(id, project, milestone, status, orders_json, issues_json) "
                 "VALUES ('shop:Stabilisation','shop','Stabilisation','active','{}',?)", [json.dumps(issues)])
    base.commit()
    base.close()


if __name__ == "__main__":
    unittest.main()
