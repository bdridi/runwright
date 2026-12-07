"""#142 : la Clinic. Le rapport du doctor gardé dans `doctor.json`, écrit par la CLI et le monitor, lu par le dashboard.

Chaque fichier vit dans un dossier temporaire sous un `RUNWRIGHT_HOME` détourné, jamais le vrai ; le doctor est simulé
partout où il sonderait la machine."""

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
from runwright.adapters.fake_orchestrator import FakeOrchestrator
from runwright.adapters.sqlite_store import SqliteStore
from runwright.config import load_config, registry_aliases
from runwright.dashboard.server import make_server, overview
from runwright.doctor import Check
from runwright.engine import Ports
from tests.test_dashboard_english import EMPTY_OVERVIEW, PAGE, _labels, _play, _words

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)
FIELD_FIX = "add the option(s) in the owner's issue field settings on GitHub"

# Le fichier du critère C2 : tout est `ok` sauf la version de la machine et le champ de file d'`antimurphy`.
CHECKS = [
    Check("ok", "machine", "tool git", "git version 2.47.1"),
    Check("warning", "machine", "version", "installed 0.33.2, running 0.34.0", "runwright upgrade"),
    Check("ok", "machine", "gh auth", "logged in"),
    Check("ok", "flownest", "config", "loaded"),
    Check("ok", "antimurphy", "config", "loaded"),
    Check("failing", "antimurphy", "queue field Runwright Status", "lacks parked", FIELD_FIX),
]


class ClinicCase(unittest.TestCase):
    """Un `RUNWRIGHT_HOME` temporaire par test."""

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
        self.ports = Ports(FakeCodeHost(), FakeOrchestrator(), self.store, {})

    def patch_doctor(self, checks=CHECKS):
        patcher = mock.patch("runwright.doctor.doctor", return_value=list(checks))
        self.addCleanup(patcher.stop)
        return patcher.start()


class SnapshotTest(ClinicCase):
    """C2 : l'instantané est écrit et relu."""

    def test_ecrit_puis_relu(self):
        self.assertTrue(doctor_report.write(CHECKS[:2], now=NOW))
        found = doctor_report.read(self.snapshot)
        self.assertEqual("2026-12-07T12:00:00+00:00", found["captured_at"])
        self.assertEqual([
            {"status": "ok", "scope": "machine", "name": "tool git", "detail": "git version 2.47.1", "fix": ""},
            {"status": "warning", "scope": "machine", "name": "version", "detail": "installed 0.33.2, running 0.34.0",
             "fix": "runwright upgrade"},
        ], found["checks"])
        self.assertEqual(["doctor.json"], os.listdir(self.home))

    def test_ecrire_sans_dossier_runwright_ne_cree_rien(self):
        path = self.home / "absent" / "doctor.json"
        self.assertFalse(doctor_report.write(CHECKS, path, NOW))
        self.assertEqual([], os.listdir(self.home))

    def test_une_ecriture_qui_echoue_se_dit_sans_lever(self):
        self.snapshot.mkdir()  # un dossier à la place du fichier
        self.assertFalse(doctor_report.write(CHECKS, now=NOW))

    def test_un_fichier_absent_ou_illisible_ne_donne_rien(self):
        self.assertIsNone(doctor_report.read(self.snapshot))
        for text in ("pas du JSON", "[]", '{"checks": 3}', '{"captured_at": "hier", "checks": []}',
                     '{"captured_at": "2026-12-07T12:00:00+00:00", "checks": 3}'):
            self.snapshot.write_text(text)
            self.assertIsNone(doctor_report.read(self.snapshot), text)

    def test_une_entree_qui_n_est_pas_un_controle_tombe(self):
        self.snapshot.write_text(json.dumps({"captured_at": NOW.isoformat(), "checks": [3, {"status": "ok"}]}))
        self.assertEqual([{"status": "ok"}], doctor_report.read(self.snapshot)["checks"])

    def test_du_quand_le_fichier_manque_ou_a_l_age_donne(self):
        self.assertTrue(doctor_report.is_due(self.snapshot, NOW, 600))
        doctor_report.write(CHECKS, now=NOW)
        self.assertFalse(doctor_report.is_due(self.snapshot, NOW + timedelta(seconds=599), 600))
        self.assertTrue(doctor_report.is_due(self.snapshot, NOW + timedelta(seconds=600), 600))


class CommandsWriteTheSnapshotTest(ClinicCase):
    """C2 : `doctor`, `setup` et `upgrade` écrivent l'instantané."""

    def call(self, *argv) -> int:
        with contextlib.redirect_stdout(io.StringIO()):
            return cli.main(list(argv), wiring=lambda _: (self.ports, {}))

    def test_runwright_doctor_ecrit_le_rapport(self):
        self.patch_doctor()
        self.assertEqual(1, self.call("doctor"))
        self.assertEqual("queue field Runwright Status", doctor_report.read(self.snapshot)["checks"][-1]["name"])

    def test_runwright_doctor_d_un_seul_projet_ne_touche_pas_au_rapport(self):
        doctor_report.write(CHECKS, now=NOW)
        before = self.snapshot.read_text()
        self.patch_doctor([Check("ok", "antimurphy", "config", "loaded")])
        self.assertEqual(0, self.call("doctor", "--project", "antimurphy"))
        self.assertEqual(before, self.snapshot.read_text())

    def test_setup_et_upgrade_ecrivent_le_rapport(self):
        self.patch_doctor()
        for command, target in (("setup", "runwright.machine.setup"), ("upgrade", "runwright.upgrade.upgrade")):
            self.snapshot.unlink(missing_ok=True)
            with mock.patch(target, return_value=[]):
                self.assertEqual(0, self.call(command))
            self.assertEqual(len(CHECKS), len(doctor_report.read(self.snapshot)["checks"]), command)


class MonitorRefreshTest(ClinicCase):
    """C4 : le monitor refait l'instantané à sa cadence."""

    CONFIG = {"monitor": {"doctor_interval_seconds": 600}}

    def probe(self) -> list[str]:
        return monitor.probe_doctor(self.ports, self.CONFIG, NOW)

    def test_sans_fichier_le_doctor_est_joue_et_note(self):
        played = self.patch_doctor()
        self.assertEqual(["doctor report written: 2 problem(s)"], self.probe())
        played.assert_called_once_with(self.ports, self.CONFIG)
        self.assertEqual("2026-12-07T12:00:00+00:00", doctor_report.read(self.snapshot)["captured_at"])

    def test_un_rapport_de_4_minutes_est_garde(self):
        doctor_report.write(CHECKS, now=NOW - timedelta(minutes=4))
        played = self.patch_doctor()
        self.assertEqual([], self.probe())
        played.assert_not_called()

    def test_un_rapport_de_11_minutes_est_refait(self):
        doctor_report.write(CHECKS, now=NOW - timedelta(minutes=11))
        played = self.patch_doctor()
        self.probe()
        played.assert_called_once()

    def test_un_rapport_qui_ne_s_ecrit_pas_se_dit(self):
        self.patch_doctor()
        self.snapshot.mkdir()
        self.assertEqual([f"doctor report not written: {self.snapshot}"], self.probe())

    def test_la_cadence_par_defaut_est_de_10_minutes(self):
        self.assertEqual(600, load_config(None)["monitor"]["doctor_interval_seconds"])
        self.assertEqual(600, monitor.DOCTOR_INTERVAL)

    def test_hors_d_un_tour_github_la_sonde_ne_passe_pas(self):
        played = self.patch_doctor()
        self.assertIn(monitor.probe_doctor, monitor.PROBES)
        self.assertEqual([], monitor.run_probes(self.ports, self.CONFIG, NOW, [monitor.probe_doctor], github=False))
        played.assert_not_called()


ALIASES = {"bdridi/anti-murphy": "antimurphy", "FlowNestFR/flownest-specs": "flownest"}


class OverviewTest(ClinicCase):
    """C2 : la vue d'ensemble sert l'instantané et les alias."""

    def setUp(self):
        super().setUp()
        self.base = str(self.home / "runwright.db")
        SqliteStore(self.base).close()
        self.connection = sqlite3.connect(self.base)
        self.connection.row_factory = sqlite3.Row
        self.addCleanup(self.connection.close)

    def overview(self, since="", **given):
        return overview(self.connection, since, **given)

    def test_le_rapport_est_servi_tel_qu_il_est_note(self):
        doctor_report.write(CHECKS, now=NOW)
        served = self.overview(doctor_path=self.snapshot)["doctor"]
        self.assertEqual(json.loads(self.snapshot.read_text()), served)

    def test_sans_chemin_ou_avec_un_fichier_illisible_le_rapport_est_nul(self):
        self.assertIsNone(self.overview()["doctor"])
        self.assertIsNone(self.overview(doctor_path=self.snapshot)["doctor"])
        self.snapshot.write_text("pas du JSON")
        self.assertIsNone(self.overview(doctor_path=self.snapshot)["doctor"])

    def test_les_alias_viennent_du_fournisseur(self):
        self.assertEqual(ALIASES, self.overview(aliases=lambda: ALIASES)["aliases"])
        self.assertIsNone(self.overview()["aliases"])

    def test_un_fournisseur_qui_echoue_ne_prive_pas_la_page_du_reste(self):
        def broken():
            raise OSError("unreadable registry")
        doctor_report.write(CHECKS, now=NOW)
        served = self.overview(aliases=broken, doctor_path=self.snapshot)
        self.assertIsNone(served["aliases"])
        self.assertEqual(len(CHECKS), len(served["doctor"]["checks"]))

    def test_un_nouveau_rapport_ou_un_autre_registre_change_la_version(self):
        doctor_report.write(CHECKS, now=NOW)
        given = {"doctor_path": self.snapshot, "aliases": lambda: ALIASES}
        before = self.overview(**given)["version"]
        self.assertTrue(self.overview(before, **given).get("unchanged"))
        self.assertNotIn("unchanged", self.overview(before, **{**given, "aliases": lambda: {}}))
        doctor_report.write(CHECKS, now=NOW + timedelta(minutes=10))
        self.assertNotIn("unchanged", self.overview(before, **given))

    def test_interroger_le_serveur_ne_lance_jamais_le_doctor(self):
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
    """C2 : le registre donne les alias, et `runwright dashboard` les passe au serveur avec le chemin du rapport."""

    def test_les_alias_du_registre(self):
        config = {"projects": {"antimurphy": {"project": "bdridi/anti-murphy"}, "sans-repo": {"path": "/x"}}}
        self.assertEqual({"bdridi/anti-murphy": "antimurphy"}, registry_aliases(config))

    def test_le_dashboard_recoit_le_chemin_du_rapport_et_les_alias(self):
        with mock.patch("runwright.dashboard.server.serve") as serve, \
                mock.patch.dict(os.environ, {"RUNWRIGHT_DB": str(self.home / "runwright.db")}):
            self.assertEqual(0, cli.main(["dashboard"], wiring=lambda _: (self.ports, {})))
        doctor_path, aliases = serve.call_args.args[5:7]
        self.assertEqual(self.snapshot, doctor_path)
        self.assertEqual({}, aliases())
        (self.home / "config.toml").write_text('[projects.antimurphy]\nproject = "bdridi/anti-murphy"\n')
        self.assertEqual({"bdridi/anti-murphy": "antimurphy"}, aliases())


def _report(checks=CHECKS, age=timedelta(minutes=4)) -> dict:
    """Le contenu de `doctor.json` pour ces contrôles, noté il y a `age`."""
    captured = (datetime.now(timezone.utc) - age).isoformat(timespec="seconds")
    return {"captured_at": captured, "checks": [dataclasses.asdict(check) for check in checks]}


def _overview(doctor=None, **values) -> dict:
    """La vue d'ensemble du critère C2 : ce rapport (celui du critère par défaut) et les alias du registre."""
    return {**EMPTY_OVERVIEW, "doctor": _report() if doctor is None else doctor, "aliases": ALIASES,
            "projects": sorted(ALIASES), **values}


def _cards(page: str) -> list[str]:
    """Chaque section du rapport, dans l'ordre."""
    return page.split('<div class="card dr-card">')[1:]


def _rows(card: str) -> list[str]:
    """Chaque ligne d'une section, dans l'ordre."""
    return card.split('<div class="dr-row">')[1:]


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ClinicTabsTest(unittest.TestCase):
    """C1 : la Clinic et ses onglets."""

    def test_le_menu_finit_par_la_clinic(self):
        nav = _play("return menu(route()).nav;")
        self.assertEqual(["Overview", "Workflows", "Missions", "Costs", "Clinic"], _labels(nav, "a"))
        self.assertIn('href="#/clinic/capacity"', nav)

    def test_la_clinic_ouvre_sur_la_capacite_de_ses_deux_onglets(self):
        sub, shown, capacity = _play("location.hash = '#/clinic';"
                                     "return [menu(route()).sub, clinicPage(route()), capacityPage()];")
        self.assertEqual(["Capacity", "Doctor report"], _labels(sub, "a"))
        self.assertEqual(["true", "false"], re.findall(r'aria-selected="(\w+)"', sub))
        self.assertEqual(capacity, shown)

    def test_l_onglet_du_rapport(self):
        sub, shown = _play("location.hash = '#/clinic/doctor'; return [menu(route()).sub, clinicPage(route())];",
                           _overview())
        self.assertEqual(["false", "true"], re.findall(r'aria-selected="(\w+)"', sub))
        self.assertEqual(["Doctor report"], _labels(shown, "h1"))

    def test_l_ancienne_adresse_ouvre_la_capacite(self):
        routes = _play("return ['#/insights', '#/insights/capacity', '#/insights/doctor'].map(hash => {"
                       "  location.hash = hash; const rt = route(); return [rt.page, clinicTabOf(rt)]; });")
        self.assertEqual([["clinic", "capacity"]] * 3, routes)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class DoctorReportTest(unittest.TestCase):
    """C2 : le rapport, avec ses problèmes."""

    @classmethod
    def setUpClass(cls):
        cls.page = _play("return doctorPage();", _overview())
        cls.cards = _cards(cls.page)

    def test_l_en_tete_dit_quand_et_comment_rafraichir(self):
        hero = re.search(r'<div class="hero-line">.*?</div>', self.page, re.S).group()
        self.assertRegex(hero, r'checked <time class="tick" data-at="[^"]+"></time> · run')
        self.assertEqual("Doctor report checked · run runwright doctor to refresh", _words(hero))

    def test_la_machine_puis_les_projets_a_problemes_puis_les_autres(self):
        titles = [re.search(r'<div class="dr-h">(.*?)<span class="sp', card, re.S).group(1) for card in self.cards]
        self.assertEqual(["Machine", "antimurphy bdridi/anti-murphy", "flownest FlowNestFR/flownest-specs"],
                         [_words(title) for title in titles])
        self.assertIn("<small>bdridi/anti-murphy</small>", titles[1])
        self.assertNotIn("<small>", titles[0])

    def test_les_problemes_viennent_les_premiers_avec_leur_correctif(self):
        machine, antimurphy = _rows(self.cards[0]), _rows(self.cards[1])
        self.assertEqual("warning version · installed 0.33.2, running 0.34.0 fix runwright upgrade", _words(machine[0]))
        self.assertEqual(f"failing queue field Runwright Status · lacks parked fix {FIELD_FIX}", _words(antimurphy[0]))
        self.assertEqual(["ok tool git · git version 2.47.1", "ok gh auth · logged in"],
                         [_words(row) for row in machine[1:]])

    def test_chaque_ligne_porte_son_icone_et_son_mot(self):
        found = re.findall(r'<span class="ck (\w+)"><i class="fa-solid ([\w-]+)"></i>(\w+)</span>', self.page)
        self.assertEqual(len(CHECKS), len(found))
        self.assertEqual({("ok", "fa-check", "ok"), ("warning", "fa-triangle-exclamation", "warning"),
                          ("failing", "fa-circle-xmark", "failing")}, set(found))

    def test_chaque_section_dit_ce_qu_il_y_a_a_regarder(self):
        self.assertEqual(["1 check to look at", "1 check to look at", "all ok"],
                         [_words(re.search(r'<span class="sp.*?</span>', card, re.S).group()) for card in self.cards])
        self.assertIn("2 problems to fix. machine: version · antimurphy: queue field Runwright Status",
                      _words(self.page))

    def test_un_correctif_met_ses_commandes_en_code_et_rien_ne_s_injecte(self):
        checks = [Check("warning", "elsewhere", "<b>", "x < y", "run `orca <run-use>` now")]
        page = _play("return doctorPage();", _overview(_report(checks), aliases=None))
        self.assertIn("<code>orca &lt;run-use&gt;</code>", page)
        self.assertIn('<b class="mono">&lt;b&gt;</b>', page)
        self.assertIn("<b>elsewhere</b>\n", page)  # sans nom complet, pas de seconde ligne


ALL_OK = [dataclasses.replace(check, status="ok", fix="") for check in CHECKS]


def _clinic_entry(nav: str) -> str:
    """Le lien « Clinic » du menu."""
    return re.search(r'<a href="#/clinic/capacity".*?</a>', nav, re.S).group()


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class SignalsTest(unittest.TestCase):
    """C3 : les signaux."""

    def test_le_menu_et_l_onglet_comptent_les_problemes_en_rouge(self):
        nav, sub = _play("location.hash = '#/clinic'; const m = menu(route()); return [m.nav, m.sub];", _overview())
        self.assertEqual("Clinic 2", _words(_clinic_entry(nav)))
        self.assertIn('class="cnt bad"', _clinic_entry(nav))
        self.assertEqual(["Capacity", "Doctor report 2"], _labels(sub, "a"))

    def test_la_ligne_d_etat_mene_au_rapport(self):
        line = _play("return healthLine();", _overview())
        self.assertEqual(("health bad", "2 problems · see Clinic"), (line["cls"], _words(line["html"])))
        self.assertIn("fa-triangle-exclamation", line["html"])
        self.assertIn('<a class="health" id="health" href="#/clinic/doctor"></a>', PAGE.read_text())

    def test_le_projet_signale_porte_son_nombre_de_problemes(self):
        items = _play("return ['bdridi/anti-murphy', 'FlowNestFR/flownest-specs', 'all']"
                      ".map(key => projectItem([key, key]));", _overview())
        self.assertIn("1 problem", _words(items[0]))
        self.assertIn('class="badge bad"', items[0])
        for item in items[1:]:
            self.assertNotIn("problem", _words(item))

    def test_tout_est_ok(self):
        nav, line, page, item = _play("return [menu(route()).nav, healthLine(), doctorPage(),"
                                      " projectItem(['bdridi/anti-murphy', 'x'])];", _overview(_report(ALL_OK)))
        self.assertEqual("Clinic", _words(_clinic_entry(nav)))
        self.assertEqual(("health", "Runwright OK"), (line["cls"], _words(line["html"])))
        self.assertIn("All checks pass", _words(page))
        self.assertNotIn("problem", _words(item))

    def test_une_escalade_ne_change_plus_la_ligne_d_etat(self):
        line = _play("return healthLine();", _overview(_report(ALL_OK), escalations=[{"run": "r1"}]))
        self.assertEqual("Runwright OK", _words(line["html"]))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class NoReportAndStaleReportTest(unittest.TestCase):
    """C4 : pas encore de rapport, et un rapport qui date."""

    def test_sans_rapport(self):
        page, nav, line = _play("return [doctorPage(), menu(route()).nav, healthLine()];",
                                {**_overview(), "doctor": None})
        self.assertEqual("No doctor report yet: run runwright doctor", _words(page))
        self.assertIn("<code>runwright doctor</code>", page)
        self.assertEqual("Clinic", _words(_clinic_entry(nav)))
        self.assertEqual(("health", "Runwright OK"), (line["cls"], _words(line["html"])))

    def test_un_rapport_de_2_heures(self):
        page, shown = _play("const page = doctorPage(); return [page, ago(page.match(/data-at=\"([^\"]+)\"/)[1])];",
                            _overview(_report(age=timedelta(hours=2))))
        self.assertEqual("2 h ago", shown)
        self.assertIn('checked <time class="tick" data-at="', page)


class OldNameTest(unittest.TestCase):
    """C1 : l'ancien nom ne reste que dans l'ancienne adresse."""

    def test_la_page_ne_dit_le_mot_qu_une_fois_en_minuscules(self):
        text = PAGE.read_text()
        self.assertEqual(1, text.lower().count("insights"))
        self.assertIn("page === 'insights'", text)


if __name__ == "__main__":
    unittest.main()
