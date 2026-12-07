"""Tests de l'adapter SQLite du port eventStore."""

import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from runwright.adapters import sqlite_store
from runwright.adapters.sqlite_store import SqliteStore, default_path


def _run(id="r1", **changes):
    state = {"id": id, "workflow": "building", "family": "building", "project": "acme", "issue": 12,
             "request": None, "mission": None, "trust": "supervised", "gates": {"plan": "ask"}, "node": "plan", "status": "running",
             "passes": {}, "context": {}, "waiting": None, "history": []}
    return {**state, **changes}


def _cost(**changes):
    row = {"run_id": None, "agent": None, "unit": "", "node": "code", "role": "developer",
           "model": "claude-sonnet-5-5", "day": "2026-12-01", "tokens_in": 100, "tokens_out": 50, "cache_read": 0,
           "cache_write": 0, "usd": 0.1, "responses": 1, "at": "2026-12-01T10:00:00Z"}
    return {**row, **changes}


class ContratStoreTests:
    """Comportements communs à la base en mémoire et à la base sur fichier."""

    def make_store(self) -> SqliteStore:
        raise NotImplementedError

    def setUp(self):
        self.store = self.make_store()
        self.addCleanup(self.store.close)

    def test_un_run_sauvegarde_se_recharge_a_l_identique(self):
        state = _run(context={"pr": 3}, passes={"plan": 2}, owner="captain-1")
        self.store.save_run(state)
        self.assertEqual(self.store.load_run("r1"), state)

    def test_un_run_d_avant_la_confiance_est_relu_avec_son_niveau(self):
        old = {key: value for key, value in _run().items() if key not in ("trust", "gates")}
        self.store.save_run({**old, "mode": "assisted"})
        self.assertEqual("supervised", self.store.load_run("r1")["trust"])
        self.assertEqual({"*": "ask"}, self.store.load_run("r1")["gates"])
        self.assertNotIn("mode", self.store.runs()[0])

    def test_la_liste_des_runs_porte_le_pid_et_le_terminal_du_processus(self):
        self.store.save_run(_run())
        self.store.set_run_process("r1", 4242, "term_1")
        run = self.store.runs()[0]
        self.assertEqual((run["pid"], run["terminal"]), (4242, "term_1"))

    def test_un_run_inconnu_rend_none(self):
        self.assertIsNone(self.store.load_run("nope"))

    def test_resauvegarder_met_a_jour_et_garde_le_started_at(self):
        self.store.save_run(_run())
        before = self.store._db.execute("SELECT started_at FROM runs").fetchone()[0]
        self.store.save_run(_run(node="code", status="waiting"))
        row = self.store._db.execute("SELECT node, status, started_at, owner FROM runs").fetchone()
        self.assertEqual((row["node"], row["status"], row["started_at"]), ("code", "waiting", before))
        self.assertIsNone(row["owner"])
        self.assertEqual(self.store.load_run("r1")["node"], "code")

    def test_les_horodatages_sont_en_iso_utc(self):
        self.store.save_run(_run())
        started = self.store._db.execute("SELECT started_at FROM runs").fetchone()[0]
        self.assertRegex(started, r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$")

    def test_runs_filtre_par_projet_et_par_vivacite(self):
        self.store.save_run(_run("a", project="acme", status="running"))
        self.store.save_run(_run("b", project="acme", status="done"))
        self.store.save_run(_run("c", project="other", status="escalated"))
        self.store.save_run(_run("d", project="acme", status="waiting"))
        self.assertEqual([r["id"] for r in self.store.runs()], ["a", "b", "c", "d"])
        self.assertEqual([r["id"] for r in self.store.runs(project="acme")], ["a", "b", "d"])
        self.assertEqual([r["id"] for r in self.store.runs(live_only=True)], ["a", "c", "d"])
        self.assertEqual([r["id"] for r in self.store.runs("acme", live_only=True)], ["a", "d"])

    def test_live_run_for_issue_ignore_les_runs_termines(self):
        self.store.save_run(_run("old", issue=5, status="done"))
        self.assertIsNone(self.store.live_run_for_issue("acme", 5))
        self.store.save_run(_run("new", issue=5, status="waiting"))
        self.assertEqual(self.store.live_run_for_issue("acme", 5)["id"], "new")
        self.assertIsNone(self.store.live_run_for_issue("other", 5))

    def test_set_run_process_ecrit_pid_et_terminal(self):
        self.store.save_run(_run())
        self.store.set_run_process("r1", 4242, "term-1")
        row = self.store._db.execute("SELECT pid, terminal FROM runs").fetchone()
        self.assertEqual((row["pid"], row["terminal"]), (4242, "term-1"))

    def test_le_journal_decode_data_et_filtre(self):
        self.store.append("r1", "node_started", "plan", {"n": 1})
        self.store.append("r2", "fact", None, {"x": "y"})
        self.store.append("r1", "node_result", "plan", {})
        events = self.store.events()
        self.assertEqual([e["kind"] for e in events], ["node_started", "fact", "node_result"])
        self.assertEqual(events[0]["data"], {"n": 1})
        self.assertIsNone(events[1]["node"])
        self.assertEqual(len(self.store.events(run_id="r1")), 2)
        self.assertEqual(len(self.store.events(kind="fact")), 1)
        self.assertEqual([e["kind"] for e in self.store.events(since_id=events[0]["id"])],
                         ["fact", "node_result"])

    def test_action_done_rend_le_dernier_resultat_de_la_cle(self):
        self.store.append("r1", "action_done", "code", {"key": "r1:code:1", "result": "premier"})
        self.store.append("r1", "action_done", "code", {"key": "r1:other:1", "result": "autre"})
        self.store.append("r1", "action_done", "code", {"key": "r1:code:1", "result": "dernier"})
        self.assertEqual(self.store.action_done("r1:code:1"), {"key": "r1:code:1", "result": "dernier"})
        self.assertIsNone(self.store.action_done("r1:absent:1"))

    def test_action_done_ignore_les_autres_kinds(self):
        self.store.append("r1", "fact", "code", {"key": "k"})
        self.assertIsNone(self.store.action_done("k"))

    def test_les_messages_sont_dedoublonnes(self):
        self.assertFalse(self.store.seen("m1"))
        self.store.record_message("m1", "r1")
        self.store.record_message("m1", "r1")
        self.assertTrue(self.store.seen("m1"))
        self.assertFalse(self.store.seen("m2"))

    def test_une_mission_se_sauvegarde_avec_ses_ordres_decodes(self):
        orders = [{"issue": 1}, {"issue": 2}]
        self.store.save_mission({"id": "m1", "project": "acme", "milestone": "v1", "captain": "cap",
                                 "status": "active", "orders": orders, "budget_usd": 50.0})
        mission = self.store.mission("m1")
        self.assertEqual(mission["orders"], orders)
        self.assertEqual((mission["milestone"], mission["budget_usd"]), ("v1", 50.0))
        self.assertIsNone(self.store.mission("nope"))

    def test_une_mission_garde_les_issues_de_son_milestone(self):
        issues = [{"number": 49, "title": "A", "state": "open", "blocked_by": [12]}]
        self.store.save_mission({"id": "m1", "project": "acme", "status": "active", "issues": issues})
        self.assertEqual(self.store.mission("m1")["issues"], issues)
        self.assertEqual(self.store.missions()[0]["issues"], issues)
        self.assertNotIn("issues_json", self.store.mission("m1"))

    def test_active_mission_et_missions(self):
        self.store.save_mission({"id": "m1", "project": "acme", "status": "done"})
        self.store.save_mission({"id": "m2", "project": "acme", "status": "active"})
        self.store.save_mission({"id": "m3", "project": "other", "status": "active"})
        self.assertEqual(self.store.active_mission("acme")["id"], "m2")
        self.assertIsNone(self.store.active_mission("vide"))
        self.assertEqual([m["id"] for m in self.store.missions()], ["m1", "m2", "m3"])

    def test_resauvegarder_une_mission_la_met_a_jour(self):
        self.store.save_mission({"id": "m1", "project": "acme", "status": "active"})
        self.store.save_mission({"id": "m1", "project": "acme", "status": "done", "report": "ok"})
        self.assertEqual(len(self.store.missions()), 1)
        self.assertEqual(self.store.mission("m1")["report"], "ok")

    def test_les_agents_sont_mis_a_jour_par_nom(self):
        self.store.save_agent("first-mate", "t1", "idle", "opus")
        self.store.save_agent("first-mate", "t2", "busy")
        self.store.save_agent("monitor", "t3", "idle")
        agents = {a["name"]: a for a in self.store.agents()}
        self.assertEqual(len(agents), 2)
        self.assertEqual((agents["first-mate"]["terminal"], agents["first-mate"]["status"]), ("t2", "busy"))
        self.assertEqual(agents["first-mate"]["model"], "")

    def test_les_couts_d_une_source_sont_remplaces_et_acceptent_un_usd_inconnu(self):
        self.store.replace_costs("s1.jsonl", [_cost(run_id="r1", usd=0.25), _cost(run_id="r1", day="2026-12-02")])
        self.store.replace_costs("s2.jsonl", [_cost(run_id="r2", usd=None, tokens_in=10)])
        self.store.replace_costs("s1.jsonl", [_cost(run_id="r1", usd=0.5)])
        self.assertEqual(len(self.store.costs()), 2)
        self.assertEqual([c["usd"] for c in self.store.costs("r1")], [0.5])
        self.assertIsNone(self.store.costs("r2")[0]["usd"])
        self.assertEqual(self.store.costs("r2")[0]["tokens_in"], 10)

    def test_le_cout_d_une_mission_est_celui_de_ses_runs_et_de_son_captain(self):
        self.store.save_run(_run("r1", mission="m1"))
        self.store.save_run(_run("r2", mission=None))
        self.store.replace_costs("a", [_cost(run_id="r1", usd=1.5), _cost(run_id="r1", usd=None)])
        self.store.replace_costs("b", [_cost(run_id="r2", usd=9.0)])
        self.store.replace_costs("c", [_cost(agent="captain:acme:m1", usd=0.25), _cost(agent="first-mate", usd=3.0)])
        self.assertAlmostEqual(self.store.mission_spent("m1", "captain:acme:m1"), 1.75)
        self.assertEqual(self.store.mission_spent("m9", "captain:acme:m9"), 0)

    def test_une_session_chiffree_garde_son_proprietaire_et_son_instant(self):
        self.assertIsNone(self.store.cost_session("s1.jsonl"))
        self.store.save_cost_session("s1.jsonl", "run:r1", 1000.5)
        self.store.save_cost_session("s1.jsonl", "run:r1", 2000.0)
        self.assertEqual(self.store.cost_session("s1.jsonl"), {"path": "s1.jsonl", "owner": "run:r1", "mtime": 2000.0})

    def test_un_texte_d_instructions_deja_garde_n_est_pas_reecrit(self):
        self.store.keep_instruction_text("abc", "first")
        self.store.keep_instruction_text("abc", "second")
        self.assertEqual("first", self.store.instruction_text("abc"))

    def test_le_schema_est_en_version_5(self):
        rows = self.store._db.execute("SELECT version FROM schema_version").fetchall()
        self.assertEqual([r[0] for r in rows], [1, 2, 3, 4, 5])


class MemoireTests(ContratStoreTests, unittest.TestCase):
    def make_store(self):
        return SqliteStore(":memory:")


class FichierTests(ContratStoreTests, unittest.TestCase):
    def make_store(self):
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.path = str(Path(self._dir.name) / "runwright.db")
        return SqliteStore(self.path)

    def test_deux_connexions_voient_les_memes_donnees(self):
        other = SqliteStore(self.path)
        self.addCleanup(other.close)
        self.store.save_run(_run())
        self.store.append("r1", "fact", None, {"a": 1})
        self.assertEqual(other.load_run("r1")["id"], "r1")
        self.assertEqual(other.events()[0]["data"], {"a": 1})
        other.save_agent("monitor", "t", "idle")
        self.assertEqual(self.store.agents()[0]["name"], "monitor")

    def test_le_mode_wal_est_actif(self):
        mode = self.store._db.execute("PRAGMA journal_mode").fetchone()[0]
        self.assertEqual(mode, "wal")

    def test_rouvrir_ne_rejoue_pas_les_migrations(self):
        SqliteStore(self.path).close()
        conn = sqlite3.connect(self.path)
        self.addCleanup(conn.close)
        rows = conn.execute("SELECT version FROM schema_version").fetchall()
        self.assertEqual(rows, [(1,), (2,), (3,), (4,), (5,)])

    def test_une_base_en_version_2_gagne_les_issues_de_ses_missions(self):
        path = str(Path(self._dir.name) / "v2.db")
        with mock.patch.object(sqlite_store, "_MIGRATIONS", sqlite_store._MIGRATIONS[:2]):
            SqliteStore(path).close()
        conn = sqlite3.connect(path)
        conn.execute("INSERT INTO missions(id, project, status) VALUES ('m1', 'acme', 'active')")
        conn.commit()
        conn.close()
        store = SqliteStore(path)
        self.addCleanup(store.close)
        self.assertEqual(store.mission("m1")["issues"], [])

    def test_une_base_en_version_3_garde_ses_runs_sans_titre(self):
        path = str(Path(self._dir.name) / "v3.db")
        with mock.patch.object(sqlite_store, "_MIGRATIONS", sqlite_store._MIGRATIONS[:3]):
            SqliteStore(path).close()
        conn = sqlite3.connect(path)
        conn.execute("INSERT INTO runs(id, project, status) VALUES ('old', 'acme', 'done')")
        conn.commit()
        conn.close()
        SqliteStore(path).close()
        conn = sqlite3.connect(path)
        self.addCleanup(conn.close)
        self.assertEqual([("old", None)], conn.execute("SELECT id, title FROM runs").fetchall())


    def test_une_base_en_version_4_gagne_les_textes_des_instructions_et_garde_ses_runs(self):
        path = str(Path(self._dir.name) / "v4.db")
        with mock.patch.object(sqlite_store, "_MIGRATIONS", sqlite_store._MIGRATIONS[:4]):
            SqliteStore(path).close()
        conn = sqlite3.connect(path)
        conn.execute("INSERT INTO runs(id, project, status) VALUES ('old', 'acme', 'done')")
        conn.commit()
        conn.close()
        SqliteStore(path).close()
        conn = sqlite3.connect(path)
        self.addCleanup(conn.close)
        self.assertEqual([("old",)], conn.execute("SELECT id FROM runs").fetchall())
        self.assertEqual([], conn.execute("SELECT hash, content FROM instruction_texts").fetchall())


class ChemainParDefautTests(unittest.TestCase):
    def test_runwright_db_l_emporte_et_cree_le_dossier(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "sub", "x.db")
            with mock.patch.dict(os.environ, {"RUNWRIGHT_DB": target}):
                self.assertEqual(default_path(), target)
            self.assertTrue(os.path.isdir(os.path.join(tmp, "sub")))

    def test_sans_env_le_fichier_est_dans_le_dossier_runwright_du_home(self):
        with tempfile.TemporaryDirectory() as home:
            with mock.patch.dict(os.environ, {"HOME": home}, clear=False):
                os.environ.pop("RUNWRIGHT_DB", None)
                self.assertEqual(default_path(), str(Path(home) / ".runwright" / "runwright.db"))
            self.assertTrue((Path(home) / ".runwright").is_dir())


if __name__ == "__main__":
    unittest.main()
