"""#142: the Clinic. The doctor report kept in `doctor.json`, written by the CLI and the monitor, read by the dashboard.

Each file lives in a temporary folder under a redirected `RUNWRIGHT_HOME`, never the real one; the doctor is simulated
wherever it would probe the machine."""

import contextlib
import dataclasses
import io
import json
import os
import re
import shutil
import sqlite3
import tempfile
import threading
import unittest
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from runwright import cli, doctor_report, monitor
from runwright.adapters.fake_code_host import FakeCodeHost
from runwright.adapters.fake_mail import FakeMail
from runwright.adapters.fake_sessions import FakeSessions
from runwright.adapters.fake_worktrees import FakeWorktrees
from runwright.adapters.sqlite_store import SqliteStore
from runwright.config import load_config, registry_aliases
from runwright.dashboard.server import make_server, overview
from runwright.doctor import Check
from runwright.engine import Ports
from tests import no_real_window
from tests.test_dashboard_english import EMPTY_OVERVIEW, PAGE, _labels, _play, _words

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)
FIELD_FIX = "add the option(s) in the owner's issue field settings on GitHub"

# The file of criterion C2: everything is `ok` except the machine's version and the queue field of `bakery`.
CHECKS = [
    Check("ok", "machine", "tool git", "git version 2.47.1"),
    Check("warning", "machine", "version", "installed 0.33.2, running 0.34.0", "runwright upgrade"),
    Check("ok", "machine", "gh auth", "logged in"),
    Check("ok", "orchard", "config", "loaded"),
    Check("ok", "bakery", "config", "loaded"),
    Check("failing", "bakery", "queue field Runwright Status", "lacks parked", FIELD_FIX),
]


class ClinicCase(unittest.TestCase):
    """A temporary `RUNWRIGHT_HOME` per test."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.snapshot = self.home / "doctor.json"
        self.store = SqliteStore(":memory:")
        self.addCleanup(self.store.close)
        self.ports = Ports(FakeCodeHost(), mail := FakeMail(), FakeWorktrees(), FakeSessions(mail), self.store, {})

    def patch_doctor(self, checks=CHECKS):
        patcher = mock.patch("runwright.doctor.doctor", return_value=list(checks))
        self.addCleanup(patcher.stop)
        return patcher.start()


class SnapshotTest(ClinicCase):
    """C2: the snapshot is written and read back."""

    def test_written_then_read_back(self):
        self.assertTrue(doctor_report.write(CHECKS[:2], now=NOW))
        found = doctor_report.read(self.snapshot)
        self.assertEqual("2026-12-07T12:00:00+00:00", found["captured_at"])
        self.assertEqual([
            {"status": "ok", "scope": "machine", "name": "tool git", "detail": "git version 2.47.1", "fix": ""},
            {"status": "warning", "scope": "machine", "name": "version", "detail": "installed 0.33.2, running 0.34.0",
             "fix": "runwright upgrade"},
        ], found["checks"])
        self.assertEqual(["doctor.json"], os.listdir(self.home))

    def test_writing_without_a_runwright_folder_creates_nothing(self):
        path = self.home / "absent" / "doctor.json"
        self.assertFalse(doctor_report.write(CHECKS, path, NOW))
        self.assertEqual([], os.listdir(self.home))

    def test_a_failing_write_says_so_without_raising(self):
        self.snapshot.mkdir()  # a folder instead of the file
        self.assertFalse(doctor_report.write(CHECKS, now=NOW))

    def test_a_missing_or_unreadable_file_gives_nothing(self):
        self.assertIsNone(doctor_report.read(self.snapshot))
        for text in ("not JSON", "[]", '{"checks": 3}', '{"captured_at": "yesterday", "checks": []}',
                     '{"captured_at": "2026-12-07T12:00:00+00:00", "checks": 3}'):
            self.snapshot.write_text(text)
            self.assertIsNone(doctor_report.read(self.snapshot), text)

    def test_an_entry_that_is_not_a_check_drops(self):
        self.snapshot.write_text(json.dumps({"captured_at": NOW.isoformat(), "checks": [3, {"status": "ok"}]}))
        self.assertEqual([{"status": "ok"}], doctor_report.read(self.snapshot)["checks"])

    def test_due_when_the_file_is_missing_or_has_the_given_age(self):
        self.assertTrue(doctor_report.is_due(self.snapshot, NOW, 600))
        doctor_report.write(CHECKS, now=NOW)
        self.assertFalse(doctor_report.is_due(self.snapshot, NOW + timedelta(seconds=599), 600))
        self.assertTrue(doctor_report.is_due(self.snapshot, NOW + timedelta(seconds=600), 600))


class CommandsWriteTheSnapshotTest(ClinicCase):
    """C2: `doctor`, `setup` and `upgrade` write the snapshot."""

    def call(self, *argv) -> int:
        with contextlib.redirect_stdout(io.StringIO()):
            return cli.main(list(argv), wiring=lambda _: (self.ports, {}))

    def test_runwright_doctor_writes_the_report(self):
        self.patch_doctor()
        self.assertEqual(1, self.call("doctor"))
        self.assertEqual("queue field Runwright Status", doctor_report.read(self.snapshot)["checks"][-1]["name"])

    def test_runwright_doctor_of_a_single_project_does_not_touch_the_report(self):
        doctor_report.write(CHECKS, now=NOW)
        before = self.snapshot.read_text()
        self.patch_doctor([Check("ok", "bakery", "config", "loaded")])
        self.assertEqual(0, self.call("doctor", "--project", "bakery"))
        self.assertEqual(before, self.snapshot.read_text())

    def test_setup_and_upgrade_write_the_report(self):
        self.patch_doctor()
        for command, target in (("setup", "runwright.machine.setup"), ("upgrade", "runwright.upgrade.upgrade")):
            self.snapshot.unlink(missing_ok=True)
            with mock.patch(target, return_value=[]), \
                    mock.patch("runwright.terminal_window.this_machine", return_value=no_real_window.NO_SCREEN):
                self.assertEqual(0, self.call(command))
            self.assertEqual(len(CHECKS), len(doctor_report.read(self.snapshot)["checks"]), command)


class MonitorRefreshTest(ClinicCase):
    """C4: the monitor redoes the snapshot at its pace."""

    CONFIG = {"monitor": {"doctor_interval_seconds": 600}}

    def probe(self) -> list[str]:
        return monitor.probe_doctor(self.ports, self.CONFIG, NOW)

    def test_without_a_file_the_doctor_is_played_and_noted(self):
        played = self.patch_doctor()
        self.assertEqual(["doctor report written: 2 problem(s)"], self.probe())
        played.assert_called_once_with(self.ports, self.CONFIG)
        self.assertEqual("2026-12-07T12:00:00+00:00", doctor_report.read(self.snapshot)["captured_at"])

    def test_a_4_minute_old_report_is_kept(self):
        doctor_report.write(CHECKS, now=NOW - timedelta(minutes=4))
        played = self.patch_doctor()
        self.assertEqual([], self.probe())
        played.assert_not_called()

    def test_an_11_minute_old_report_is_redone(self):
        doctor_report.write(CHECKS, now=NOW - timedelta(minutes=11))
        played = self.patch_doctor()
        self.probe()
        played.assert_called_once()

    def test_a_report_that_cannot_be_written_says_so(self):
        self.patch_doctor()
        self.snapshot.mkdir()
        self.assertEqual([f"doctor report not written: {self.snapshot}"], self.probe())

    def test_the_default_pace_is_10_minutes(self):
        self.assertEqual(600, load_config(None)["monitor"]["doctor_interval_seconds"])
        self.assertEqual(600, monitor.DOCTOR_INTERVAL)

    def test_outside_a_github_round_the_probe_does_not_run(self):
        played = self.patch_doctor()
        self.assertIn(monitor.probe_doctor, monitor.PROBES)
        self.assertEqual([], monitor.run_probes(self.ports, self.CONFIG, NOW, [monitor.probe_doctor], github=False))
        played.assert_not_called()


ALIASES = {"acme/bakery": "bakery", "acme/orchard-specs": "orchard"}


class OverviewTest(ClinicCase):
    """C2: the overview serves the snapshot and the aliases."""

    def setUp(self):
        super().setUp()
        self.base = str(self.home / "runwright.db")
        SqliteStore(self.base).close()
        self.connection = sqlite3.connect(self.base)
        self.connection.row_factory = sqlite3.Row
        self.addCleanup(self.connection.close)

    def overview(self, since="", **given):
        return overview(self.connection, since, **given)

    def test_the_report_is_served_as_noted(self):
        doctor_report.write(CHECKS, now=NOW)
        served = self.overview(doctor_path=self.snapshot)["doctor"]
        self.assertEqual(json.loads(self.snapshot.read_text()), served)

    def test_without_a_path_or_with_an_unreadable_file_the_report_is_null(self):
        self.assertIsNone(self.overview()["doctor"])
        self.assertIsNone(self.overview(doctor_path=self.snapshot)["doctor"])
        self.snapshot.write_text("not JSON")
        self.assertIsNone(self.overview(doctor_path=self.snapshot)["doctor"])

    def test_the_aliases_come_from_the_provider(self):
        self.assertEqual(ALIASES, self.overview(aliases=lambda: ALIASES)["aliases"])
        self.assertIsNone(self.overview()["aliases"])

    def test_a_failing_provider_does_not_deprive_the_page_of_the_rest(self):
        def broken():
            raise OSError("unreadable registry")
        doctor_report.write(CHECKS, now=NOW)
        served = self.overview(aliases=broken, doctor_path=self.snapshot)
        self.assertIsNone(served["aliases"])
        self.assertEqual(len(CHECKS), len(served["doctor"]["checks"]))

    def test_a_new_report_or_another_registry_changes_the_version(self):
        doctor_report.write(CHECKS, now=NOW)
        given = {"doctor_path": self.snapshot, "aliases": lambda: ALIASES}
        before = self.overview(**given)["version"]
        self.assertTrue(self.overview(before, **given).get("unchanged"))
        self.assertNotIn("unchanged", self.overview(before, **{**given, "aliases": lambda: {}}))
        doctor_report.write(CHECKS, now=NOW + timedelta(minutes=10))
        self.assertNotIn("unchanged", self.overview(before, **given))

    def test_querying_the_server_never_runs_the_doctor(self):
        doctor_report.write(CHECKS, now=NOW)
        played = self.patch_doctor()
        server = make_server(self.base, 0, doctor_path=self.snapshot)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        for _ in range(2):
            with urllib.request.urlopen(f"http://127.0.0.1:{server.server_address[1]}/api/overview") as reply:
                self.assertEqual("2026-12-07T12:00:00+00:00", json.loads(reply.read())["doctor"]["captured_at"])
        played.assert_not_called()


class DashboardCommandTest(ClinicCase):
    """C2: the registry gives the aliases, and `runwright dashboard` passes them to the server with the report's
    path."""

    def test_the_registry_aliases(self):
        config = {"projects": {"bakery": {"project": "acme/bakery"}, "without-repo": {"path": "/x"}}}
        self.assertEqual({"acme/bakery": "bakery"}, registry_aliases(config))

    def test_the_dashboard_receives_the_report_path_and_the_aliases(self):
        with mock.patch("runwright.dashboard.server.serve") as serve, \
                mock.patch.dict(os.environ, {"RUNWRIGHT_DB": str(self.home / "runwright.db")}):
            self.assertEqual(0, cli.main(["dashboard"], wiring=lambda _: (self.ports, {})))
        doctor_path, aliases = serve.call_args.args[5:7]
        self.assertEqual(self.snapshot, doctor_path)
        self.assertEqual({}, aliases())
        (self.home / "config.toml").write_text('[projects.bakery]\nproject = "acme/bakery"\n')
        self.assertEqual({"acme/bakery": "bakery"}, aliases())


def _report(checks=CHECKS, age=timedelta(minutes=4)) -> dict:
    """The content of `doctor.json` for these checks, noted `age` ago."""
    captured = (datetime.now(timezone.utc) - age).isoformat(timespec="seconds")
    return {"captured_at": captured, "checks": [dataclasses.asdict(check) for check in checks]}


def _overview(doctor=None, **values) -> dict:
    """The overview of criterion C2: this report (the criterion's by default) and the registry aliases."""
    return {**EMPTY_OVERVIEW, "doctor": _report() if doctor is None else doctor, "aliases": ALIASES,
            "projects": sorted(ALIASES), **values}


def _cards(page: str) -> list[str]:
    """Each section of the report, in order."""
    return page.split('<div class="card dr-card">')[1:]


def _rows(card: str) -> list[str]:
    """Each line of a section, in order."""
    return card.split('<div class="dr-row">')[1:]


ALL_OK = [dataclasses.replace(check, status="ok", fix="") for check in CHECKS]


def _clinic_entry(nav: str) -> str:
    """The "Clinic" link of the menu."""
    return re.search(r'<a href="#/clinic".*?</a>', nav, re.S).group()


if __name__ == "__main__":
    unittest.main()
