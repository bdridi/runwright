"""Tests of session pricing: a run's workers, steering, interactive shaping, foreign logs."""

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from runwright import costs, pricing, transcripts
from runwright.adapters.sqlite_store import SqliteStore
from tests.test_transcripts import answer, tool_result, user, write_journal

WORKER_PROMPT = ("You are working inside Orca, a multi-agent IDE.\nLoad the skill /runwright:developer and play the role "
                 "developer.\n\n  runwright report --run build-7 --unit build-7:code:2:api --result <result>")
FIRST_MATE_PROMPT = ("Load the skill /runwright:first-mate. You are the first-mate of this machine. "
                     "Your mailbox address is first-mate. Check it now with `runwright check`, then go back to sleep.")
CAPTAIN_PROMPT = ("Load the skill /runwright:captain. You are the captain of mission m1: project acme/app, Mission issue "
                  "#9001 ('CAP-1'). Your mailbox address is captain:acme/app:9001. Read your orders in the block of "
                  "Mission issue #9001, then distribute its sub-issues.")
UNKNOWN = "claude-unknown-9"
SHAPE_PROMPT = "<command-message>runwright:shape</command-message>\n<command-name>/runwright:shape</command-name>"


def run_state(run_id, mode="autopilot"):
    return {"id": run_id, "workflow": "build", "family": "building", "project": "acme/app", "issue": 7,
            "request": None, "mission": None, "owner": "first-mate", "mode": mode, "node": "code",
            "status": "running", "passes": {}, "context": {}, "waiting": None, "history": []}


class CostsTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.store = SqliteStore(":memory:")
        self.addCleanup(self.store.close)
        self.store.save_run(run_state("build-7"))

    def collect(self):
        return costs.collect(self.store, self.root, since=0)

    def journal(self, name, records):
        return write_journal(self.root / "-w" / f"{name}.jsonl", records)

    def test_a_worker_is_priced_on_its_run_its_unit_and_its_role(self):
        self.journal("w1", [user(WORKER_PROMPT), answer("m1", "2026-12-01T10:00:00Z", output=1_000),
                            answer("m2", "2026-12-01T10:05:00Z", output=1_000)])
        self.assertEqual(self.collect(), ["costed w1.jsonl (run:build-7)"])
        (row,) = self.store.costs("build-7")
        self.assertEqual((row["unit"], row["node"], row["role"], row["model"], row["day"]),
                         ("build-7:code:2:api", "code", "developer", "claude-sonnet-5-5", "2026-12-01"))
        self.assertEqual((row["tokens_in"], row["tokens_out"], row["cache_read"], row["responses"]), (2, 2_000, 200, 2))
        self.assertAlmostEqual(row["usd"], (2 * 2.00 + 2_000 * 10.00 + 200 * 0.10) / 1e6)
        self.assertEqual(row["at"], "2026-12-01T10:05:00Z")

    def test_one_line_per_model_and_per_day(self):
        self.journal("w1", [user(WORKER_PROMPT), answer("m1", "2026-12-01T23:59:00Z"),
                            answer("m2", "2026-12-02T00:01:00Z"), answer("m3", "2026-12-02T00:02:00Z", model="claude-opus-5-5")])
        self.collect()
        rows = sorted((r["day"], r["model"]) for r in self.store.costs("build-7"))
        self.assertEqual(rows, [("2026-12-01", "claude-sonnet-5-5"), ("2026-12-02", "claude-opus-5-5"),
                                ("2026-12-02", "claude-sonnet-5-5")])

    def test_a_model_without_a_price_keeps_its_tokens_and_has_no_dollar(self):
        self.journal("w1", [user(WORKER_PROMPT), answer("m1", "2026-12-01T10:00:00Z", model=UNKNOWN)])
        self.collect()
        (row,) = self.store.costs("build-7")
        self.assertIsNone(row["usd"])
        self.assertEqual(row["tokens_out"], 10)

    def test_an_unchanged_log_is_not_read_again_and_a_growing_log_is_priced_again(self):
        path = self.journal("w1", [user(WORKER_PROMPT), answer("m1", "2026-12-01T10:00:00Z")])
        self.collect()
        self.assertEqual(self.collect(), [])
        write_journal(path, [user(WORKER_PROMPT), answer("m1", "2026-12-01T10:00:00Z"), answer("m2", "2026-12-01T10:01:00Z")])
        os.utime(path, (path.stat().st_mtime + 5, path.stat().st_mtime + 5))
        self.assertEqual(self.collect(), ["costed w1.jsonl (run:build-7)"])
        self.assertEqual(self.store.costs("build-7")[0]["responses"], 2)

    def rounds_that_read(self):
        """Run a round and return its report with the logs whose answers were read."""
        with mock.patch.object(transcripts, "responses", wraps=transcripts.responses) as responses:
            return self.collect(), [call.args[0].name for call in responses.call_args_list]

    def test_a_log_is_priced_by_itself_once_its_model_gains_a_price_then_not_read_again(self):
        self.journal("w1", [user(WORKER_PROMPT), answer("m1", "2026-12-01T10:00:00Z", model=UNKNOWN),
                            answer("m2", "2026-12-01T10:01:00Z")])
        self.collect()
        with mock.patch.dict(pricing.PRICES, {UNKNOWN: (1.00, 10.00, 1.25, 2.00, 0.10)}):
            self.assertEqual(self.rounds_that_read(), (["costed w1.jsonl (run:build-7)"], ["w1.jsonl"]))
            row = next(row for row in self.store.costs("build-7") if row["model"] == UNKNOWN)
            self.assertAlmostEqual(row["usd"], (1 * 1.00 + 10 * 10.00 + 100 * 0.10) / 1e6)
            self.assertEqual(self.rounds_that_read(), ([], []))

    def test_a_log_whose_model_still_has_no_price_is_not_read_again(self):
        self.journal("w1", [user(WORKER_PROMPT), answer("m1", "2026-12-01T10:00:00Z", model=UNKNOWN)])
        self.collect()
        self.assertEqual(self.rounds_that_read(), ([], []))

    def test_a_log_with_one_of_its_two_models_priced_since_is_read_only_once(self):
        self.journal("w1", [user(WORKER_PROMPT), answer("m1", "2026-12-01T10:00:00Z", model=UNKNOWN),
                            answer("m2", "2026-12-01T10:01:00Z", model="claude-unknown-10")])
        self.collect()
        with mock.patch.dict(pricing.PRICES, {UNKNOWN: (1.00, 10.00, 1.25, 2.00, 0.10)}):
            self.assertEqual(self.rounds_that_read()[1], ["w1.jsonl"])
            self.assertEqual(self.rounds_that_read(), ([], []))
        self.assertEqual({row["model"]: row["usd"] is None for row in self.store.costs()},
                         {UNKNOWN: False, "claude-unknown-10": True})

    def test_a_deleted_log_keeps_its_line_without_a_price(self):
        path = self.journal("w1", [user(WORKER_PROMPT), answer("m1", "2026-12-01T10:00:00Z", model=UNKNOWN)])
        self.collect()
        before = self.store.costs()
        path.unlink()
        with mock.patch.dict(pricing.PRICES, {UNKNOWN: (1.00, 10.00, 1.25, 2.00, 0.10)}):
            self.assertEqual(self.rounds_that_read(), ([], []))
        self.assertEqual(self.store.costs(), before)

    def test_the_first_mate_and_a_captain_are_steering_without_a_run(self):
        self.journal("fm", [user(FIRST_MATE_PROMPT), answer("m1", "2026-12-01T10:00:00Z")])
        self.journal("cap", [user(CAPTAIN_PROMPT), answer("m2", "2026-12-01T10:00:00Z")])
        self.collect()
        rows = {r["agent"]: r for r in self.store.costs()}
        self.assertEqual(set(rows), {"first-mate", "captain:acme/app:9001"})
        self.assertIsNone(rows["first-mate"]["run_id"])
        self.assertEqual((rows["first-mate"]["role"], rows["captain:acme/app:9001"]["role"]), ("first-mate", "captain"))

    def test_a_foreign_log_is_filed_once_and_never_priced(self):
        path = self.journal("other", [user("fix the login page"), answer("m1", "2026-12-01T10:00:00Z")])
        self.assertEqual(self.collect(), [])
        self.assertEqual(self.store.cost_session(str(path))["owner"], "")
        self.assertEqual(self.store.costs(), [])

    def test_a_worker_of_an_unknown_run_is_foreign(self):
        self.journal("w1", [user(WORKER_PROMPT.replace("build-7", "ghost-1")), answer("m1", "2026-12-01T10:00:00Z")])
        self.collect()
        self.assertEqual(self.store.costs(), [])

    def test_by_default_the_logs_from_before_the_first_run_are_ignored(self):
        old = self.journal("old", [user(WORKER_PROMPT), answer("m1", "2026-12-01T10:00:00Z")])
        os.utime(old, (1_000, 1_000))
        self.journal("new", [user(WORKER_PROMPT), answer("m2", "2026-12-01T10:00:00Z")])
        self.assertEqual(costs.collect(self.store, self.root), ["costed new.jsonl (run:build-7)"])

    def test_a_log_without_a_first_message_will_be_filed_later(self):
        path = self.journal("w1", [])
        self.collect()
        self.assertIsNone(self.store.cost_session(str(path)))

    def test_interactive_shaping_gives_each_run_its_slice_up_to_its_publish(self):
        self.store.save_run(run_state("shape-a", mode="interactive"))
        self.store.save_run(run_state("shape-b", mode="interactive"))
        self.journal("director", [
            user(SHAPE_PROMPT, "2026-12-01T10:00:00Z"),
            answer("m1", "2026-12-01T10:01:00Z"),
            tool_result("Workspace shape-a on branch runwright/shape-a-x.", "2026-12-01T10:02:00Z"),
            answer("m2", "2026-12-01T10:10:00Z"),
            tool_result("Run shape-a done. Published 1 issue(s):", "2026-12-01T10:20:00Z"),
            answer("m3", "2026-12-01T10:21:00Z"),
            tool_result("Workspace shape-b on branch runwright/shape-b-y.", "2026-12-01T10:22:00Z"),
            answer("m4", "2026-12-01T10:30:00Z"),
            tool_result("Run shape-b done. Published 2 issue(s):", "2026-12-01T10:40:00Z"),
            answer("m5", "2026-12-01T10:50:00Z")])  # the conversation goes on after: it belongs to nobody
        self.collect()
        self.assertEqual([r["responses"] for r in self.store.costs("shape-a")], [2])
        self.assertEqual([r["responses"] for r in self.store.costs("shape-b")], [2])
        self.assertEqual(self.store.costs("shape-a")[0]["role"], "director")

    def test_a_shaping_not_yet_published_runs_up_to_now(self):
        self.store.save_run(run_state("shape-a", mode="interactive"))
        self.journal("director", [user(SHAPE_PROMPT, "2026-12-01T10:00:00Z"), answer("m1", "2026-12-01T10:01:00Z"),
                                  tool_result("Workspace shape-a on branch runwright/x.", "2026-12-01T10:02:00Z"),
                                  answer("m2", "2026-12-01T10:10:00Z")])
        self.collect()
        self.assertEqual([r["responses"] for r in self.store.costs("shape-a")], [2])


class ProbeTest(unittest.TestCase):
    def test_the_monitor_probe_prices_the_set_folder_and_nothing_without_the_setting(self):
        from types import SimpleNamespace
        from runwright import monitor
        root = Path(tempfile.mkdtemp())
        store = SqliteStore(":memory:")
        self.addCleanup(store.close)
        store.save_run(run_state("build-7"))
        log = write_journal(root / "-w" / "w1.jsonl", [user(WORKER_PROMPT), answer("m1", "2099-01-01T00:00:00Z")])
        written = time.time() + 60  # clearly after the first run: a file's clock may lag a few milliseconds behind
        os.utime(log, (written, written))
        ports = SimpleNamespace(store=store)
        self.assertEqual(monitor.probe_costs(ports, {}, None), [])
        self.assertEqual(monitor.probe_costs(ports, {"costs": {"transcripts": str(root)}}, None),
                         ["costed w1.jsonl (run:build-7)"])
        self.assertIn(monitor.probe_costs, monitor.PROBES)


class BudgetTest(unittest.TestCase):
    def setUp(self):
        from runwright.launch import start_mission
        from tests.test_launch import ORDERS, PROJECT, make_ports
        self.ports, self.config = make_ports()
        self.addCleanup(self.ports.store.close)
        self.ports.code_host.add_mission(PROJECT, 9001, ORDERS)  # budget of 20 USD
        self.mission = start_mission(self.ports, self.config, PROJECT, 9001)
        self.captain = f"captain:{PROJECT}:9001"
        self.ports.store.save_run({**run_state("build-1"), "mission": self.mission})

    def spend(self, usd, source="w1"):
        self.ports.store.replace_costs(source, [{"run_id": "build-1", "day": "2026-12-01", "usd": usd}])

    def probe(self):
        from runwright import monitor
        return monitor.probe_budgets(self.ports, self.config, None)

    def facts(self):
        return [m.body["fact"] for m in self.ports.mail.messages_to(self.captain, "fact")]

    def test_the_spent_follows_the_mission_costs(self):
        self.spend(3.5)
        self.ports.store.replace_costs("cap", [{"agent": self.captain, "day": "2026-12-01", "usd": 0.5}])
        self.probe()
        self.assertAlmostEqual(self.ports.store.mission(self.mission)["spent_usd"], 4.0)
        self.assertEqual(self.facts(), [])

    def test_the_captain_is_warned_once_at_80_percent_then_once_at_the_budget(self):
        self.spend(16.5)
        self.assertEqual(self.probe(), [f"sent mission.budget_warning to {self.captain}"])
        self.probe()
        self.spend(20.1)
        self.probe()
        self.probe()
        self.assertEqual(self.facts(), ["mission.budget_warning", "mission.budget_spent"])

    def test_a_closed_mission_is_no_longer_followed(self):
        from runwright.launch import close_mission
        from tests.test_launch import PROJECT
        close_mission(self.ports, PROJECT, 9001)
        self.spend(30)
        self.assertEqual(self.probe(), [])


if __name__ == "__main__":
    unittest.main()
