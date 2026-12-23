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


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ClinicTabsTest(unittest.TestCase):
    """C1: the Clinic and its tabs."""

    def test_the_menu_ends_with_the_clinic(self):
        nav = _play("return menu(route()).nav;")
        self.assertEqual(["Overview", "Workflows", "Missions", "Shipyard", "Costs", "Clinic"], _labels(nav, "a"))
        self.assertIn('href="#/clinic"', nav)

    def test_the_clinic_opens_the_report_without_a_tab_bar(self):
        sub, shown = _play("location.hash = '#/clinic'; return [menu(route()).sub, doctorPage()];", _overview())
        self.assertEqual("", sub)
        self.assertEqual(["Doctor report"], _labels(shown, "h1"))

    def test_the_old_addresses_open_the_shipyard_capacity(self):
        routes = _play("return ['#/insights', '#/insights/doctor', '#/clinic/capacity'].map(hash => {"
                       "  location.hash = hash; const rt = route(); return [rt.page, rt.id, location.hash]; });")
        self.assertEqual([["shipyard", "capacity", "#/shipyard/capacity"]] * 3, routes)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class DoctorReportTest(unittest.TestCase):
    """C2: the report, with its problems."""

    @classmethod
    def setUpClass(cls):
        cls.page = _play("return doctorPage();", _overview())
        cls.cards = _cards(cls.page)

    def test_the_header_says_when_and_how_to_refresh(self):
        hero = re.search(r'<div class="hero-line">.*?</div>', self.page, re.S).group()
        self.assertRegex(hero, r'checked <time class="tick" data-at="[^"]+"></time> · run')
        self.assertEqual("Doctor report checked · run runwright doctor to refresh", _words(hero))

    def test_the_machine_then_the_projects_with_problems_then_the_others(self):
        titles = [re.search(r'<div class="dr-h">(.*?)<span class="sp', card, re.S).group(1) for card in self.cards]
        self.assertEqual(["Machine", "bakery acme/bakery", "orchard acme/orchard-specs"],
                         [_words(title) for title in titles])
        self.assertIn("<small>acme/bakery</small>", titles[1])
        self.assertNotIn("<small>", titles[0])

    def test_the_problems_come_first_with_their_fix(self):
        machine, bakery = _rows(self.cards[0]), _rows(self.cards[1])
        self.assertEqual("warning version · installed 0.33.2, running 0.34.0 fix runwright upgrade", _words(machine[0]))
        self.assertEqual(f"failing queue field Runwright Status · lacks parked fix {FIELD_FIX}", _words(bakery[0]))
        self.assertEqual(["ok tool git · git version 2.47.1", "ok gh auth · logged in"],
                         [_words(row) for row in machine[1:]])

    def test_each_line_has_its_icon_and_its_word(self):
        found = re.findall(r'<span class="ck (\w+)"><i class="fa-solid ([\w-]+)"></i>(\w+)</span>', self.page)
        self.assertEqual(len(CHECKS), len(found))
        self.assertEqual({("ok", "fa-check", "ok"), ("warning", "fa-triangle-exclamation", "warning"),
                          ("failing", "fa-circle-xmark", "failing")}, set(found))

    def test_each_section_says_what_there_is_to_look_at(self):
        self.assertEqual(["1 check to look at", "1 check to look at", "all ok"],
                         [_words(re.search(r'<span class="sp.*?</span>', card, re.S).group()) for card in self.cards])
        self.assertIn("2 problems to fix. machine: version · bakery: queue field Runwright Status",
                      _words(self.page))

    def test_a_fix_puts_its_commands_in_code_and_nothing_is_injected(self):
        checks = [Check("warning", "elsewhere", "<b>", "x < y", "run `orca <run-use>` now")]
        page = _play("return doctorPage();", _overview(_report(checks), aliases=None))
        self.assertIn("<code>orca &lt;run-use&gt;</code>", page)
        self.assertIn('<b class="mono">&lt;b&gt;</b>', page)
        self.assertIn("<b>elsewhere</b>\n", page)  # without a full name, no second line


ALL_OK = [dataclasses.replace(check, status="ok", fix="") for check in CHECKS]


def _clinic_entry(nav: str) -> str:
    """The "Clinic" link of the menu."""
    return re.search(r'<a href="#/clinic".*?</a>', nav, re.S).group()


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class SignalsTest(unittest.TestCase):
    """C3: the signals."""

    def test_the_menu_and_the_tab_count_the_problems_in_red(self):
        nav, sub = _play("location.hash = '#/clinic'; const m = menu(route()); return [m.nav, m.sub];", _overview())
        self.assertEqual("Clinic 2", _words(_clinic_entry(nav)))
        self.assertIn('class="cnt bad"', _clinic_entry(nav))
        self.assertEqual("", sub)

    def test_the_state_line_leads_to_the_report(self):
        line = _play("return healthLine();", _overview())
        self.assertEqual(("health bad", "2 problems · see Clinic"), (line["cls"], _words(line["html"])))
        self.assertIn("fa-triangle-exclamation", line["html"])
        self.assertIn('<a class="health" id="health" href="#/clinic/doctor"></a>', PAGE.read_text())

    def test_the_signalled_project_shows_its_number_of_problems(self):
        items = _play("return ['acme/bakery', 'acme/orchard-specs', 'all']"
                      ".map(projectCard);", _overview())
        self.assertIn("1 problem", _words(items[0]))
        self.assertIn('class="badge bad"', items[0])
        for item in items[1:]:
            self.assertNotIn("problem", _words(item))

    def test_everything_is_ok(self):
        nav, line, page, item = _play("return [menu(route()).nav, healthLine(), doctorPage(),"
                                      " projectCard('acme/bakery')];", _overview(_report(ALL_OK)))
        self.assertEqual("Clinic", _words(_clinic_entry(nav)))
        self.assertEqual(("health", "Runwright OK"), (line["cls"], _words(line["html"])))
        self.assertIn("All checks pass", _words(page))
        self.assertNotIn("problem", _words(item))

    def test_an_escalation_no_longer_changes_the_state_line(self):
        line = _play("return healthLine();", _overview(_report(ALL_OK), escalations=[{"run": "r1"}]))
        self.assertEqual("Runwright OK", _words(line["html"]))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class NoReportAndStaleReportTest(unittest.TestCase):
    """C4: no report yet, and a dated report."""

    def test_without_a_report(self):
        page, nav, line = _play("return [doctorPage(), menu(route()).nav, healthLine()];",
                                {**_overview(), "doctor": None})
        self.assertEqual("No doctor report yet: run runwright doctor", _words(page))
        self.assertIn("<code>runwright doctor</code>", page)
        self.assertEqual("Clinic", _words(_clinic_entry(nav)))
        self.assertEqual(("health", "Runwright OK"), (line["cls"], _words(line["html"])))

    def test_a_2_hour_old_report(self):
        page, shown = _play("const page = doctorPage(); return [page, ago(page.match(/data-at=\"([^\"]+)\"/)[1])];",
                            _overview(_report(age=timedelta(hours=2))))
        self.assertEqual("2 h ago", shown)
        self.assertIn('checked <time class="tick" data-at="', page)


class OldNameTest(unittest.TestCase):
    """C1: the old name only stays in the old address."""

    def test_the_page_says_the_word_only_once_in_lowercase(self):
        text = PAGE.read_text()
        self.assertEqual(1, text.lower().count("insights"))
        self.assertIn("page === 'insights'", text)


if __name__ == "__main__":
    unittest.main()
