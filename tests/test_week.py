"""#344: how the factory did over the last 7 days (`dashboard/week.py`, `GET /api/week`), on a database with the
schema of the real store, read back as the server reads it: `mode=ro`, named rows."""

import json
import sqlite3
import tempfile
import threading
import unittest
import urllib.request
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from runwright.adapters.sqlite_store import SqliteStore
from runwright.dashboard import server, week

TODAY = "2026-03-10"
BAKERY, TETHER = "acme/bakery", "acme/tether"


def moment(days_ago: int = 0, hour: int = 12, minute: int = 0, today: str = TODAY) -> str:
    day = date.fromisoformat(today) - timedelta(days=days_ago)
    return f"{day.isoformat()}T{hour:02d}:{minute:02d}:00+00:00"


class _Database(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "runwright.db"
        SqliteStore(str(self.path)).close()
        self.added = 0

    def write(self, sql, values):
        with closing(sqlite3.connect(self.path)) as base, base:
            base.execute(sql, values)

    def run_(self, status="done", ago=0, project=BAKERY, family="building", mode="assisted", owner="first-mate",
             started=None, ended=None, updated=None, events=()):
        """A run which ended (`run_finished`) `ago` days before today, with its other events."""
        self.added += 1
        run_id, ended = f"run-{self.added}", ended or moment(ago)
        self.write("""INSERT INTO runs(id, family, project, mode, owner, status, started_at, updated_at)
                      VALUES (?,?,?,?,?,?,?,?)""",
                   (run_id, family, project, mode, owner, status, started or ended, updated or ended))
        finished = [("run_finished", {"status": status}, ended)] if status in ("done", "failed") else []
        for kind, data, at in [*events, *finished]:
            self.event(run_id, kind, data, at)
        return run_id

    def event(self, run_id, kind, data, at):
        self.write("INSERT INTO events(run_id, at, kind, data_json) VALUES (?,?,?,?)",
                   (run_id, at, kind, json.dumps(data)))

    def spend(self, usd, run_id=None, agent=None, ago=0, today=TODAY):
        """A cost line of a run or of a steering session, `ago` days before today."""
        self.write("INSERT INTO costs(run_id, agent, usd, day) VALUES (?,?,?,?)",
                   (run_id, agent, usd, moment(ago, today=today)[:10]))

    def figures(self, project="", today=TODAY):
        with closing(sqlite3.connect(f"file:{self.path.as_posix()}?mode=ro", uri=True)) as connection:
            connection.row_factory = sqlite3.Row
            return week.figures(connection, project, today)


class FinishedRunsTest(_Database):
    def test_the_done_and_the_failed_runs_are_finished(self):
        """@fleet-week-figures-C1"""
        for _ in range(40):
            self.run_("done", ago=1)
        for _ in range(2):
            self.run_("failed", ago=2)
        self.assertEqual(self.figures()["finished"], 42)

    def test_a_run_ended_8_days_ago_a_parked_one_and_a_live_one_are_not_finished(self):
        """@fleet-week-figures-C1"""
        self.run_(ago=8)
        for status in ("parked", "running", "waiting", "escalated"):
            self.run_(status)
        self.assertEqual(self.figures()["finished"], 0)

    def test_the_period_is_today_and_the_six_days_before(self):
        """@fleet-week-figures-C1"""
        self.run_(ended=moment(0, hour=23))
        self.run_(ended=moment(6, hour=0))
        self.run_(ended=moment(7, hour=23))
        self.assertEqual(self.figures()["finished"], 2)

    def test_a_failed_run_abandoned_later_stays_at_the_day_it_ended(self):
        """@fleet-week-figures-C1"""
        self.run_("failed", ended=moment(8), updated=moment(0))
        self.assertEqual(self.figures()["finished"], 0)

    def test_a_resumed_run_counts_once_at_its_last_end(self):
        """@fleet-week-figures-C1"""
        self.run_(ago=1, events=[("run_finished", {"status": "failed"}, moment(9))])
        self.assertEqual(self.figures()["finished"], 1)

    def test_an_old_run_without_an_end_event_ended_when_it_was_last_written(self):
        """@fleet-week-figures-C1"""
        self.write("INSERT INTO runs(id, status, updated_at) VALUES ('old', 'done', ?)", (moment(2),))
        self.assertEqual(self.figures()["finished"], 1)


def escalation(cause="attempts", to=None):
    return ("escalation", {"cause": cause, "to": to}, moment(1))


def gate(policy):
    return ("gate", {"gate": "merge", "policy": policy}, moment(1))


class UnattendedRunsTest(_Database):
    def unattended(self):
        return self.figures()["unattended"]

    def test_among_the_finished_runs_those_which_arrived_without_the_director(self):
        """@fleet-week-figures-C1"""
        for _ in range(34):
            self.run_()
        for _ in range(6):
            self.run_(events=[escalation("gate.merge")])
        for _ in range(2):
            self.run_("failed")
        figures = self.figures()
        self.assertEqual((figures["unattended"], figures["finished"]), (34, 42))
        self.assertAlmostEqual(figures["unattended_share"], 34 / 42)

    def test_without_a_finished_run_there_is_no_share(self):
        """@fleet-week-figures-C3"""
        figures = self.figures()
        self.assertEqual((figures["unattended"], figures["unattended_share"]), (0, None))

    def test_a_decision_asked_of_the_director_takes_the_run_out(self):
        """@fleet-week-figures-C1"""
        self.run_(events=[escalation("gate.plan")])
        self.run_(events=[escalation(to="director")])
        self.run_(owner="director", events=[escalation()])
        self.run_(events=[("escalation", {"body": {"cause": "gate.merge"}, "to": "first-mate"}, moment(1))])
        self.run_(events=[escalation(to="director"), escalation(to="first-mate")])
        self.assertEqual(self.unattended(), 0)

    def test_a_merge_gate_parked_for_the_director_takes_the_run_out(self):
        """@fleet-week-figures-C1"""
        self.run_(events=[gate("park")])
        self.assertEqual(self.unattended(), 0)

    def test_a_live_shaping_never_arrived_without_the_director(self):
        """@fleet-week-figures-C1"""
        self.run_(family="shaping", mode="interactive")
        self.assertEqual((self.figures()["finished"], self.unattended()), (1, 0))

    def test_what_the_first_mate_a_captain_or_a_skipped_gate_settled_stays_in(self):
        """@fleet-week-figures-C1"""
        self.run_(events=[escalation()])
        self.run_(events=[escalation(to="first-mate")])
        self.run_(events=[escalation(to="captain:acme/bakery:7")])
        self.run_(owner="captain:acme/bakery:7", events=[escalation()])
        self.run_(events=[gate("skip")])
        self.assertEqual(self.unattended(), 5)


class BuildTimeTest(_Database):
    def build(self, minutes, **run):
        self.run_(started=moment(1, 9), ended=moment(1, 9, minutes), **run)

    def test_the_median_time_of_the_done_building_runs_waits_included(self):
        """@fleet-week-figures-C1"""
        for minutes in (10, 23, 50):
            self.build(minutes, events=[escalation("gate.merge")])
        self.assertEqual(self.figures()["build_seconds"], 23 * 60)

    def test_a_shaping_and_a_failed_build_are_left_out_of_the_median(self):
        """@fleet-week-figures-C1"""
        self.build(20)
        self.build(1, family="shaping")
        self.build(2, status="failed")
        self.assertEqual(self.figures()["build_seconds"], 20 * 60)

    def test_without_a_done_building_run_there_is_no_median(self):
        """@fleet-week-figures-C3"""
        self.build(5, family="shaping")
        self.assertIsNone(self.figures()["build_seconds"])


class SpentTest(_Database):
    def test_the_factory_spent_its_runs_and_its_steering_each_counted_once(self):
        """@fleet-week-figures-C1"""
        run_id = self.run_()
        self.spend(90.0, run_id=run_id)
        self.spend(None, run_id=run_id)
        self.spend(5.0, agent="first-mate")
        self.spend(1.4, agent="captain:acme/bakery:7", ago=6)
        self.spend(50.0, run_id=run_id, ago=7)
        self.assertAlmostEqual(self.figures()["usd"], 96.40)

    def test_nothing_spent_is_zero(self):
        """@fleet-week-figures-C3"""
        self.assertEqual(self.figures()["usd"], 0)

    def test_the_factory_spent_what_the_costs_page_gives_for_its_week(self):
        """@fleet-week-figures-C1: on the real day, which the overview reads from the database."""
        today = datetime.now(timezone.utc).date().isoformat()
        for ago, usd in ((0, 12.5), (6, 3.25), (7, 100.0)):
            self.spend(usd, agent="first-mate", ago=ago, today=today)
        with closing(sqlite3.connect(f"file:{self.path.as_posix()}?mode=ro", uri=True)) as connection:
            connection.row_factory = sqlite3.Row
            costs_week = server.overview(connection)["costs"]["periods"]["week"]["usd"]
            self.assertEqual(week.figures(connection)["usd"], costs_week)


class OneProductTest(_Database):
    def test_its_figures_count_only_its_runs(self):
        """@fleet-week-figures-C2"""
        for minutes in (19, 19):
            self.run_(started=moment(1, 9), ended=moment(1, 9, minutes))
        self.run_(project=TETHER, started=moment(1, 9), ended=moment(1, 10))
        figures = self.figures(BAKERY)
        self.assertEqual({key: figures[key] for key in ("project", "finished", "unattended", "build_seconds")},
                         {"project": BAKERY, "finished": 2, "unattended": 2, "build_seconds": 19 * 60})

    def test_it_spent_its_runs_whatever_their_status_and_its_captain(self):
        """@fleet-week-figures-C2"""
        self.spend(40.0, run_id=self.run_())
        self.spend(20.0, run_id=self.run_("running"))
        self.spend(1.75, agent="captain:acme/bakery:7")
        self.spend(100.0, run_id=self.run_(project=TETHER))
        self.spend(100.0, agent="first-mate")
        self.spend(100.0, agent="captain:acme/tether:3")
        self.assertAlmostEqual(self.figures(BAKERY)["usd"], 61.75)

    def test_a_captain_of_a_product_whose_name_differs_only_where_this_one_has_an_underscore_is_not_its_own(self):
        """@fleet-week-figures-C2"""
        self.spend(6.0, agent="captain:acme/my_app:1")
        self.spend(100.0, agent="captain:acme/myXapp:1")
        self.assertEqual(self.figures("acme/my_app")["usd"], 6.0)


class WeekRouteTest(_Database):
    def get(self, path):
        served = server.make_server(self.path, 0)
        self.addCleanup(served.server_close)
        self.addCleanup(served.shutdown)
        threading.Thread(target=served.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{served.server_address[1]}{path}"
        with urllib.request.urlopen(url, timeout=10) as response:
            return json.loads(response.read())

    def test_the_server_gives_the_figures_of_all_products_or_of_one(self):
        """@fleet-week-figures-C1"""
        now = datetime.now(timezone.utc).isoformat()
        self.run_(ended=now)
        self.run_(ended=now, project=TETHER)
        self.assertEqual(self.get("/api/week?project=")["finished"], 2)
        self.assertEqual(self.get("/api/week?project=acme/tether")["finished"], 1)


if __name__ == "__main__":
    unittest.main()
