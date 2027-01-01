"""Tests of the SQLite adapter of the eventStore port."""

import os
import sqlite3
import tempfile
import unittest
from datetime import UTC, datetime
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


class StoreContractTests:
    """Behaviours shared by the in-memory database and the database on file."""

    def make_store(self) -> SqliteStore:
        raise NotImplementedError

    def setUp(self):
        self.store = self.make_store()
        self.addCleanup(self.store.close)

    def test_a_saved_run_reloads_identically(self):
        state = _run(context={"pr": 3}, passes={"plan": 2}, owner="captain-1")
        self.store.save_run(state)
        self.assertEqual(self.store.load_run("r1"), state)

    def test_a_run_from_before_trust_is_read_with_its_level(self):
        old = {key: value for key, value in _run().items() if key not in ("trust", "gates")}
        self.store.save_run({**old, "mode": "assisted"})
        self.assertEqual("supervised", self.store.load_run("r1")["trust"])
        self.assertEqual({"*": "ask"}, self.store.load_run("r1")["gates"])
        self.assertNotIn("mode", self.store.runs()[0])

    def test_the_run_list_carries_the_process_pid_and_terminal(self):
        self.store.save_run(_run())
        self.store.set_run_process("r1", 4242, "term_1")
        run = self.store.runs()[0]
        self.assertEqual((run["pid"], run["terminal"]), (4242, "term_1"))

    def test_an_unknown_run_returns_none(self):
        self.assertIsNone(self.store.load_run("nope"))

    def test_saving_again_updates_and_keeps_the_started_at(self):
        self.store.save_run(_run())
        before = self.store._db.execute("SELECT started_at FROM runs").fetchone()[0]
        self.store.save_run(_run(node="code", status="waiting"))
        row = self.store._db.execute("SELECT node, status, started_at, owner FROM runs").fetchone()
        self.assertEqual((row["node"], row["status"], row["started_at"]), ("code", "waiting", before))
        self.assertIsNone(row["owner"])
        self.assertEqual(self.store.load_run("r1")["node"], "code")

    def test_the_timestamps_are_in_iso_utc(self):
        self.store.save_run(_run())
        started = self.store._db.execute("SELECT started_at FROM runs").fetchone()[0]
        self.assertRegex(started, r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$")

    def test_runs_filters_by_project_and_liveness(self):
        self.store.save_run(_run("a", project="acme", status="running"))
        self.store.save_run(_run("b", project="acme", status="done"))
        self.store.save_run(_run("c", project="other", status="escalated"))
        self.store.save_run(_run("d", project="acme", status="waiting"))
        self.assertEqual([r["id"] for r in self.store.runs()], ["a", "b", "c", "d"])
        self.assertEqual([r["id"] for r in self.store.runs(project="acme")], ["a", "b", "d"])
        self.assertEqual([r["id"] for r in self.store.runs(live_only=True)], ["a", "c", "d"])
        self.assertEqual([r["id"] for r in self.store.runs("acme", live_only=True)], ["a", "d"])

    def test_live_run_for_issue_ignores_finished_runs(self):
        self.store.save_run(_run("old", issue=5, status="done"))
        self.assertIsNone(self.store.live_run_for_issue("acme", 5))
        self.store.save_run(_run("new", issue=5, status="waiting"))
        self.assertEqual(self.store.live_run_for_issue("acme", 5)["id"], "new")
        self.assertIsNone(self.store.live_run_for_issue("other", 5))

    def test_set_run_process_writes_pid_and_terminal(self):
        self.store.save_run(_run())
        self.store.set_run_process("r1", 4242, "term-1")
        row = self.store._db.execute("SELECT pid, terminal FROM runs").fetchone()
        self.assertEqual((row["pid"], row["terminal"]), (4242, "term-1"))

    def test_the_journal_decodes_data_and_filters(self):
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

    def test_action_done_returns_the_last_result_of_the_key(self):
        self.store.append("r1", "action_done", "code", {"key": "r1:code:1", "result": "premier"})
        self.store.append("r1", "action_done", "code", {"key": "r1:other:1", "result": "another"})
        self.store.append("r1", "action_done", "code", {"key": "r1:code:1", "result": "dernier"})
        self.assertEqual(self.store.action_done("r1:code:1"), {"key": "r1:code:1", "result": "dernier"})
        self.assertIsNone(self.store.action_done("r1:absent:1"))

    def test_action_done_ignores_the_other_kinds(self):
        self.store.append("r1", "fact", "code", {"key": "k"})
        self.assertIsNone(self.store.action_done("k"))

    def test_the_messages_are_deduplicated(self):
        self.assertFalse(self.store.seen("m1"))
        self.store.record_message("m1", "r1")
        self.store.record_message("m1", "r1")
        self.assertTrue(self.store.seen("m1"))
        self.assertFalse(self.store.seen("m2"))

    def test_a_mission_is_saved_with_its_decoded_orders(self):
        orders = [{"issue": 1}, {"issue": 2}]
        self.store.save_mission({"id": "m1", "project": "acme", "milestone": "v1", "captain": "cap",
                                 "status": "active", "orders": orders, "budget_usd": 50.0})
        mission = self.store.mission("m1")
        self.assertEqual(mission["orders"], orders)
        self.assertEqual((mission["milestone"], mission["budget_usd"]), ("v1", 50.0))
        self.assertIsNone(self.store.mission("nope"))

    def test_a_mission_keeps_its_issue_and_its_title(self):
        self.store.save_mission({"id": "p#4", "project": "p", "issue": 4, "title": "Ship it", "status": "active"})
        mission = self.store.mission("p#4")
        self.assertEqual((mission["issue"], mission["title"]), (4, "Ship it"))

    def test_a_mission_keeps_its_items(self):
        issues = [{"number": 49, "title": "A", "state": "open", "blocked_by": [12]}]
        self.store.save_mission({"id": "m1", "project": "acme", "status": "active", "issues": issues})
        self.assertEqual(self.store.mission("m1")["issues"], issues)
        self.assertEqual(self.store.missions()[0]["issues"], issues)
        self.assertNotIn("issues_json", self.store.mission("m1"))

    def test_active_mission_and_missions(self):
        self.store.save_mission({"id": "m1", "project": "acme", "status": "done"})
        self.store.save_mission({"id": "m2", "project": "acme", "status": "active"})
        self.store.save_mission({"id": "m3", "project": "other", "status": "active"})
        self.assertEqual(self.store.active_mission("acme")["id"], "m2")
        self.assertIsNone(self.store.active_mission("empty"))
        self.assertEqual([m["id"] for m in self.store.missions()], ["m1", "m2", "m3"])

    def test_saving_a_mission_again_updates_it(self):
        self.store.save_mission({"id": "m1", "project": "acme", "status": "active"})
        self.store.save_mission({"id": "m1", "project": "acme", "status": "done", "report": "ok"})
        self.assertEqual(len(self.store.missions()), 1)
        self.assertEqual(self.store.mission("m1")["report"], "ok")

    def test_the_agents_are_updated_by_name(self):
        self.store.save_agent("first-mate", "t1", "idle", "opus")
        self.store.save_agent("first-mate", "t2", "busy")
        self.store.save_agent("monitor", "t3", "idle")
        agents = {a["name"]: a for a in self.store.agents()}
        self.assertEqual(len(agents), 2)
        self.assertEqual((agents["first-mate"]["terminal"], agents["first-mate"]["status"]), ("t2", "busy"))
        self.assertEqual(agents["first-mate"]["model"], "")

    def test_the_costs_of_a_source_are_replaced_and_accept_an_unknown_usd(self):
        self.store.replace_costs("s1.jsonl", [_cost(run_id="r1", usd=0.25), _cost(run_id="r1", day="2026-12-02")])
        self.store.replace_costs("s2.jsonl", [_cost(run_id="r2", usd=None, tokens_in=10)])
        self.store.replace_costs("s1.jsonl", [_cost(run_id="r1", usd=0.5)])
        self.assertEqual(len(self.store.costs()), 2)
        self.assertEqual([c["usd"] for c in self.store.costs("r1")], [0.5])
        self.assertIsNone(self.store.costs("r2")[0]["usd"])
        self.assertEqual(self.store.costs("r2")[0]["tokens_in"], 10)
        self.assertEqual([c["source"] for c in self.store.unpriced_costs()], ["s2.jsonl"])

    def test_the_cost_of_a_mission_is_that_of_its_runs_and_captain(self):
        self.store.save_run(_run("r1", mission="m1"))
        self.store.save_run(_run("r2", mission=None))
        self.store.replace_costs("a", [_cost(run_id="r1", usd=1.5), _cost(run_id="r1", usd=None)])
        self.store.replace_costs("b", [_cost(run_id="r2", usd=9.0)])
        self.store.replace_costs("c", [_cost(agent="captain:acme:m1", usd=0.25), _cost(agent="first-mate", usd=3.0)])
        self.assertAlmostEqual(self.store.mission_spent("m1", "captain:acme:m1"), 1.75)
        self.assertEqual(self.store.mission_spent("m9", "captain:acme:m9"), 0)

    def test_a_priced_session_keeps_its_owner_and_instant(self):
        self.assertIsNone(self.store.cost_session("s1.jsonl"))
        self.store.save_cost_session("s1.jsonl", "run:r1", 1000.5)
        self.store.save_cost_session("s1.jsonl", "run:r1", 2000.0)
        self.assertEqual(self.store.cost_session("s1.jsonl"), {"path": "s1.jsonl", "owner": "run:r1", "mtime": 2000.0})

    def test_an_already_kept_instruction_text_is_not_rewritten(self):
        self.store.keep_instruction_text("abc", "first")
        self.store.keep_instruction_text("abc", "second")
        self.assertEqual("first", self.store.instruction_text("abc"))

    def test_the_sleeps_of_the_machine_are_read_in_the_order_they_happened(self):
        self.store.record_sleep(datetime(2026, 12, 2, 1, tzinfo=UTC), datetime(2026, 12, 2, 7, tzinfo=UTC))
        self.store.record_sleep(datetime(2026, 12, 1, 1, tzinfo=UTC), datetime(2026, 12, 1, 2, tzinfo=UTC))
        self.assertEqual([{"started_at": "2026-12-01T01:00:00.000Z", "ended_at": "2026-12-01T02:00:00.000Z"},
                          {"started_at": "2026-12-02T01:00:00.000Z", "ended_at": "2026-12-02T07:00:00.000Z"}],
                         self.store.sleeps())

    def test_the_schema_is_at_version_7(self):
        rows = self.store._db.execute("SELECT version FROM schema_version").fetchall()
        self.assertEqual([r[0] for r in rows], [1, 2, 3, 4, 5, 6, 7])


class MemoryTests(StoreContractTests, unittest.TestCase):
    def make_store(self):
        return SqliteStore(":memory:")


class FileTests(StoreContractTests, unittest.TestCase):
    def make_store(self):
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.path = str(Path(self._dir.name) / "runwright.db")
        return SqliteStore(self.path)

    def test_two_connections_see_the_same_data(self):
        other = SqliteStore(self.path)
        self.addCleanup(other.close)
        self.store.save_run(_run())
        self.store.append("r1", "fact", None, {"a": 1})
        self.assertEqual(other.load_run("r1")["id"], "r1")
        self.assertEqual(other.events()[0]["data"], {"a": 1})
        other.save_agent("monitor", "t", "idle")
        self.assertEqual(self.store.agents()[0]["name"], "monitor")

    def test_the_wal_mode_is_active(self):
        mode = self.store._db.execute("PRAGMA journal_mode").fetchone()[0]
        self.assertEqual(mode, "wal")

    def test_reopening_does_not_replay_the_migrations(self):
        SqliteStore(self.path).close()
        conn = sqlite3.connect(self.path)
        self.addCleanup(conn.close)
        rows = conn.execute("SELECT version FROM schema_version").fetchall()
        self.assertEqual(rows, [(1,), (2,), (3,), (4,), (5,), (6,), (7,)])

    def test_a_version_2_database_gains_its_mission_issues(self):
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

    def test_a_version_3_database_keeps_its_runs_without_a_title(self):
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


    def test_a_version_4_database_gains_the_instruction_texts_and_keeps_its_runs(self):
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


class DefaultPathTests(unittest.TestCase):
    def test_runwright_db_wins_and_creates_the_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "sub", "x.db")
            with mock.patch.dict(os.environ, {"RUNWRIGHT_DB": target}):
                self.assertEqual(default_path(), target)
            self.assertTrue(os.path.isdir(os.path.join(tmp, "sub")))

    def test_without_env_the_file_is_in_the_runwright_folder_of_home(self):
        with tempfile.TemporaryDirectory() as home:
            with mock.patch.dict(os.environ, {"HOME": home}, clear=False):
                os.environ.pop("RUNWRIGHT_DB", None)
                self.assertEqual(default_path(), str(Path(home) / ".runwright" / "runwright.db"))
            self.assertTrue((Path(home) / ".runwright").is_dir())


if __name__ == "__main__":
    unittest.main()
