"""#142 : la Clinic. Le rapport du doctor gardé dans `doctor.json`, écrit par la CLI et le monitor, lu par le dashboard.

Chaque fichier vit dans un dossier temporaire sous un `RUNWRIGHT_HOME` détourné, jamais le vrai ; le doctor est simulé
partout où il sonderait la machine."""

import contextlib
import io
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from runwright import cli, doctor_report, monitor
from runwright.adapters.fake_code_host import FakeCodeHost
from runwright.adapters.fake_orchestrator import FakeOrchestrator
from runwright.adapters.sqlite_store import SqliteStore
from runwright.config import load_config
from runwright.doctor import Check
from runwright.engine import Ports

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


if __name__ == "__main__":
    unittest.main()
