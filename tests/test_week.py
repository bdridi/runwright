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
