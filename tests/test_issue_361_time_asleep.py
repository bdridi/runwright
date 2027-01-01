"""#361: the time the machine slept is neither a run's duration nor a worker's silence."""

import importlib.util
import sys
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from runwright import monitor
from runwright.adapters.fake_code_host import FakeCodeHost
from runwright.adapters.fake_mail import FakeMail
from runwright.adapters.fake_sessions import FakeSessions
from runwright.adapters.fake_worktrees import FakeWorktrees
from runwright.dashboard import asleep, run_list, server, week
from runwright.roles import load_roles
from tests.test_dashboard_english import _play, _words
from tests.test_engine import CONFIG, MemoryStore, quick
from tests.test_monitor import MonitorTestCase

MINUTE, HOUR = 60, 3600


class Machine:
    """A machine whose lid can be closed: the wall clock goes on, the clock of the time awake stops."""

    def __init__(self):
        self.wall = datetime(2026, 12, 31, 21, tzinfo=timezone.utc)
        self.awake = 5000.0

    def work(self, seconds: float) -> None:
        self.wall += timedelta(seconds=seconds)
        self.awake += seconds

    def sleep(self, seconds: float) -> None:
        self.wall += timedelta(seconds=seconds)

    def clocks(self):
        return mock.patch.multiple("time", time=lambda: self.wall.timestamp(), monotonic=lambda: self.awake)


def _engine_on_the_clocks_in_place():
    """A private copy of the engine: the default clock of a `Run` is bound when its module is loaded."""
    spec = importlib.util.find_spec("runwright.engine")
    engine = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules, {spec.name: engine}):
        spec.loader.exec_module(engine)
    return engine


class SilenceOfAWorkerTest(unittest.TestCase):
    def setUp(self):
        self.machine = Machine()
        clocks = self.machine.clocks()
        clocks.start()
        self.addCleanup(clocks.stop)
        engine, host, mail = _engine_on_the_clocks_in_place(), FakeCodeHost(), FakeMail()
        host.add_issue("acme/app", 7, "Add search")
        self.sessions = FakeSessions(mail)
        self.sessions.script("developer", [{"silent": True}])
        ports = engine.Ports(host, mail, FakeWorktrees(), self.sessions, MemoryStore(), dict(CONFIG))
        state = engine.RunState(id="r1", workflow="test", family="building", project="acme/app", issue=7)
        self.run_ = engine.Run(quick(), state, ports, {}, load_roles(CONFIG))  # its own clock, as `runwright run`
        self.run_.play(wait=False)

    def test_a_worker_asleep_with_the_machine_is_not_silent(self):
        self.machine.sleep(13 * HOUR)
        self.machine.work(30)
        self.run_.play(wait=False)
        self.assertEqual([], self.sessions.nudges)

    def test_a_worker_silent_while_the_machine_is_awake_is_nudged(self):
        self.machine.work(20 * MINUTE + 1)
        self.run_.play(wait=False)
        self.assertEqual(1, len(self.sessions.nudges))


class SecondsAsleepTest(unittest.TestCase):
    """Only the part of a sleep that falls between the two instants is taken out of the time between them."""

    SLEEPS = [{"started_at": "2026-12-31T20:00:00.000Z", "ended_at": "2026-12-31T22:00:00.000Z"},
              {"started_at": "2027-01-01T01:00:00.000Z", "ended_at": "2027-01-01T02:00:00.000Z"}]

    def test_sleeps_add_up_each_clipped_to_the_window(self):
        seconds = asleep.seconds_asleep(self.SLEEPS, "2026-12-31T21:00:00.000Z", "2027-01-01T01:30:00.000Z")
        self.assertEqual(HOUR + 30 * MINUTE, seconds)

    def test_a_sleep_after_the_end_changes_nothing(self):
        """@workflows-page-C9"""
        seconds = asleep.seconds_asleep(self.SLEEPS, "2026-12-31T22:00:00.000Z", "2027-01-01T00:00:00.000Z")
        self.assertEqual(0, seconds)


class SleepOnThePageTest(unittest.TestCase):
    """@workflows-page-C9"""

    def live_run(self, asleep_seconds: float) -> dict:
        started = datetime.now(timezone.utc) - timedelta(hours=15, minutes=8)
        return {"id": "r1", "workflow": "build", "family": "building", "project": "acme/app", "issue": None,
                "request": "idea", "status": "running", "node": "code", "started_at": started.isoformat(),
                "updated_at": started.isoformat(), "asleep_seconds": asleep_seconds}

    def facts_of(self, run: dict) -> str:
        return _words(_play("return runFacts({run:DATA, repos:[]}, {});", data=run))

    def test_the_row_of_a_live_run_shows_the_time_awake_and_nothing_about_sleep(self):
        row = _words(_play("return runRow(DATA);", data=self.live_run(12 * HOUR + 58 * MINUTE)))
        self.assertIn(" 2 h 10 ", row)
        self.assertNotIn("slept", row)

    def test_the_card_of_a_live_run_shows_the_time_awake(self):
        card = _words(_play("return runCard(DATA);", data=self.live_run(12 * HOUR + 58 * MINUTE)))
        self.assertTrue(card.endswith(" 2 h 10"), card)

    def test_the_page_of_a_live_run_keeps_when_it_started_on_the_wall_clock(self):
        facts = self.facts_of(self.live_run(12 * HOUR + 58 * MINUTE))
        self.assertIn("15 h 08 ago · 2 h 10 long · the machine slept 12 h 58", facts)

    def test_a_sleep_of_less_than_a_minute_is_not_said(self):
        self.assertNotIn("slept", self.facts_of(self.live_run(59)))

    def test_the_time_of_a_step_leaves_the_sleep_out(self):
        flow = {"start": "code", "nodes": [{"name": "code", "kind": "role", "target": "developer", "on": []}]}
        events = [{"kind": "node_started", "node": "code", "at": "2026-12-31T21:00:00.000Z", "data": {}},
                  {"kind": "node_result", "node": "code", "at": "2027-01-01T10:00:00.000Z", "data": {"result": "done"}}]
        data = {"flow": flow, "run": {"status": "done", "node": "code"}, "repos": [], "events": events,
                "sleeps": [{"started_at": "2026-12-31T22:00:00.000Z", "ended_at": "2027-01-01T09:00:00.000Z"}]}
        self.assertEqual(2 * HOUR, _play("return journeyOf(DATA).steps[0].seconds;", data=data))


class DurationOfARunTest(MonitorTestCase):
    """A run of 2 h of work, under a monitor, over a night of 12 h that a dark wake cuts in two."""

    def setUp(self):
        super().setUp()
        self.machine = Machine()
        self.add_run("r1", issue=None, status="running")
        started = self.machine.wall
        self._watch_the_night()
        self.add_run("r1", issue=None, status="done")
        self.base = self.store._db
        self.base.execute("UPDATE runs SET started_at = ?, updated_at = ?",
                          (started.isoformat(), self.machine.wall.isoformat()))

    def _watch_the_night(self) -> None:
        """Twelve rounds of the monitor, 10 minutes apart; the machine sleeps 6 h after the sixth and the seventh."""
        rounds = []

        def pause(seconds):
            rounds.append(seconds)
            self.machine.work(seconds)
            if len(rounds) in (6, 7):
                self.machine.sleep(6 * HOUR)

        with self.machine.clocks():
            monitor.main(self.ports, {"monitor": {"interval_seconds": 10 * MINUTE}}, sleep=pause,
                         keep_going=lambda: len(rounds) < 12, clock=lambda: self.machine.wall)

    def test_the_median_build_time_of_the_week_leaves_the_sleep_out(self):
        figures = week.figures(self.base, today=self.machine.wall.date().isoformat())
        self.assertAlmostEqual(2 * HOUR, figures["build_seconds"], delta=MINUTE)

    def test_the_run_list_shows_the_time_awake(self):
        row, = run_list.page(self.base, {})["runs"]
        self.assertIn(" 2 h 00 ", _words(_play("return runRow(DATA);", data=row)))

    def test_the_run_page_shows_the_time_awake_and_says_how_long_the_machine_slept(self):
        """@workflows-page-C9"""
        facts = _words(_play("return runFacts(DATA, {});", data=server.run_detail(self.base, "r1")))
        self.assertIn("· 2 h 00 long · the machine slept 12 h 00", facts)

    def test_a_live_run_counts_the_sleeps_up_to_now_wherever_the_page_shows_it(self):
        """@workflows-page-C9"""
        now = datetime.now(timezone.utc)
        self.base.execute("DELETE FROM sleeps")
        self.base.execute("UPDATE runs SET status = 'running', started_at = ?, updated_at = ?",
                          ((now - timedelta(hours=4)).isoformat(), (now - timedelta(hours=4)).isoformat()))
        self.store.record_sleep(now - timedelta(hours=3), now - timedelta(hours=2))
        shown = [run_list.page(self.base, {})["runs"][0], server.overview(self.base)["live"][0],
                 server.run_detail(self.base, "r1")["run"]]
        self.assertEqual([HOUR] * 3, [round(run["asleep_seconds"]) for run in shown])

    def test_a_run_over_counts_no_sleep_that_came_after_its_end(self):
        """@workflows-page-C9"""
        before = server.run_detail(self.base, "r1")["run"]["asleep_seconds"]
        later = self.machine.wall + timedelta(hours=1)
        self.store.record_sleep(later, later + timedelta(hours=5))
        self.assertEqual(before, server.run_detail(self.base, "r1")["run"]["asleep_seconds"])

    def test_the_run_page_is_given_the_sleeps_for_the_time_of_its_steps(self):
        detail = server.run_detail(self.base, "r1")
        self.assertEqual(self.store.sleeps(), detail["sleeps"])

    def test_a_new_sleep_refreshes_an_open_page(self):
        seen = server.overview(self.base)["version"]
        self.store.record_sleep(self.machine.wall, self.machine.wall + timedelta(hours=1))
        self.assertNotEqual(seen, server.overview(self.base, seen)["version"])


if __name__ == "__main__":
    unittest.main()
