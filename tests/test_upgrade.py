"""Tests de `runwright upgrade` : les gardes, le verrou, la version, la notification sans redémarrage (ou le
redémarrage des sessions sur demande), la relance du dashboard puis du monitor, les notes de release.

Tout passe par make_ports et le fake : aucun vrai terminal, aucun vrai `~/.runwright` ni `~/.local/bin`."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from runwright import config_file, effective, upgrade
from runwright import config as configuring
from runwright.launch import captain_address
from tests.test_launch import PROJECT, make_ports

RELEASE = """# Release notes

## 0.6.0

- Launcher.

## 0.5.10

- Ten.

## 0.5.9

- Nine.

## 0.5.5

- Five.
"""


class UpgradeTest(unittest.TestCase):
    def setUp(self):
        self.ports, self.config = make_ports()
        self.addCleanup(self.ports.store.close)
        self.orch = self.ports.orchestrator
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name, "home")
        self.home.mkdir()
        self.root = self._plugin_root(Path(folder.name, "plugin"), "0.6.0")
        self.launcher = Path(folder.name, "bin", "runwright")
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.alive = {"term-fm", "term-mon", "term-dash"}
        self.orch.terminal_alive = lambda terminal: terminal in self.alive
        self.ports.store.save_agent("first-mate", "term-fm", "running", "sonnet")
        self.ports.store.save_agent("monitor", "term-mon", "running")
        self.ports.store.save_agent("dashboard", "term-dash", "running")

    def _plugin_root(self, root: Path, version: str) -> Path:
        (root / ".claude-plugin").mkdir(parents=True)
        (root / ".claude-plugin" / "plugin.json").write_text(json.dumps({"name": "runwright", "version": version}))
        (root / "release.md").write_text(RELEASE)
        return root

    def _upgrade(self, environ=None, **kwargs):
        return upgrade.upgrade(self.ports, self.config, environ=environ or {}, launcher=self.launcher,
                               path_env=str(self.launcher.parent), plugin_root=self.root, **kwargs)

    def _refused(self, **kwargs) -> str:
        with self.assertRaises(upgrade.UpgradeRefused) as raised:
            self._upgrade(**kwargs)
        return str(raised.exception)

    def _installed(self, version: str) -> None:
        (self.home / "version").write_text(version + "\n")

    def _captain(self, milestone: str, status: str) -> str:
        address = captain_address(PROJECT, milestone)
        self.ports.store.save_mission({"id": f"{PROJECT}:{milestone}", "project": PROJECT, "milestone": milestone,
                                       "captain": address, "status": "active" if status == "running" else "closed",
                                       "orders": {}, "budget_usd": None, "spent_usd": 0.0, "report": None})
        self.ports.store.save_agent(address, f"term-{milestone}", status, "opus")
        self.alive.add(f"term-{milestone}")
        return address

    def _nothing_changed(self):
        self.assertFalse(self.launcher.exists())
        self.assertFalse((self.home / "version").exists())
        self.assertFalse((self.home / "upgrade.lock").exists())
        self.assertEqual((self.orch.sent, self.orch.restarted), ([], []))

    # ---------- les gardes ----------

    def test_refuse_depuis_une_session_d_agent_sans_rien_toucher(self):
        reason = self._refused(environ={"RUNWRIGHT_CALLER": "captain:acme/app:CAP-1"})
        self.assertIn("director's own session", reason)
        self._nothing_changed()

    def test_refuse_tant_qu_un_run_vit_et_liste_ses_ids(self):
        for run_id, status in (("quick-1-a", "running"), ("build-2-b", "escalated"), ("quick-3-c", "done")):
            self.ports.store.save_run({"id": run_id, "workflow": "quick", "family": "building", "project": PROJECT,
                                       "issue": 1, "status": status, "node": "code"})
        reason = self._refused()
        self.assertIn("2 run(s) still live: ", reason)
        self.assertIn("quick-1-a", reason)
        self.assertIn("build-2-b", reason)
        self.assertNotIn("quick-3-c", reason)
        self.assertFalse(self.launcher.exists())
        self.assertFalse((self.home / "version").exists())
        self.assertFalse((self.home / "upgrade.lock").exists())
        self.assertEqual(([], ["machine.docking"]), (self.orch.restarted, [m.body.get("fact") for m in self.orch.sent]))

    def test_refuse_si_un_upgrade_tient_deja_le_verrou_et_le_laisse_en_place(self):
        (self.home / "upgrade.lock").write_text("123")
        self.assertIn("already in progress", self._refused())
        self.assertTrue((self.home / "upgrade.lock").exists())

    def test_le_verrou_existe_pendant_l_upgrade_et_disparait_apres(self):
        seen = []
        self.orch.restart_in_terminal = lambda terminal, command: seen.append((self.home / "upgrade.lock").exists())
        self._upgrade()
        self.assertEqual(seen, [True, True])
        self.assertFalse((self.home / "upgrade.lock").exists())

    def test_le_verrou_est_retire_meme_quand_une_etape_echoue(self):
        def broken(terminal, command):
            raise RuntimeError("orca is down")
        self.orch.restart_in_terminal = broken
        with self.assertRaisesRegex(RuntimeError, "orca is down"):
            self._upgrade()
        self.assertFalse((self.home / "upgrade.lock").exists())
        self.assertFalse((self.home / "version").exists())  # pas notée : relancer l'upgrade refait tout

    # ---------- le quai ----------

    def test_des_runs_vivants_mettent_la_machine_a_quai_et_le_disent(self):
        self.ports.store.save_run({"id": "quick-1-a", "workflow": "quick", "family": "building", "project": PROJECT,
                                   "issue": 1, "status": "running", "node": "code"})
        reason = self._refused()
        self.assertIn("The machine is now docking", reason)
        self.assertEqual(("docking", "upgrade"), (configuring.dock_state()["state"], configuring.dock_state()["by"]))

    def test_un_upgrade_reussi_remet_la_machine_en_mer(self):
        (self.home / "dock.json").write_text(json.dumps({"state": "docked", "by": "director", "at": "2026-01-01",
                                                         "park_gated": False, "parked": []}))
        self._upgrade()
        self.assertEqual({}, configuring.dock_state())
        facts = [message.body["fact"] for message in self.orch.messages_to("first-mate", "fact")]
        self.assertEqual(["runwright.upgraded", "machine.sailing"], facts)

    # ---------- la version ----------

    def test_ecrit_la_version_qui_s_execute(self):
        self._installed("0.5.5")
        report = self._upgrade()
        self.assertEqual(report[0], "version: 0.5.5 -> 0.6.0")
        self.assertEqual((self.home / "version").read_text().strip(), "0.6.0")

    def test_version_precedente_inconnue(self):
        self.assertEqual(self._upgrade()[0], "version: unknown -> 0.6.0")

    def test_deja_a_jour_rafraichit_le_lanceur_sans_notifier_ni_relancer(self):
        self._installed("0.6.0")
        report = self._upgrade()
        self.assertEqual(report[0], "version: already on 0.6.0")
        self.assertTrue(self.launcher.exists())
        self.assertEqual((self.orch.sent, self.orch.restarted), ([], []))

    def test_installe_le_lanceur(self):
        report = self._upgrade()
        self.assertTrue(os.access(self.launcher, os.X_OK))
        self.assertIn(f"launcher {self.launcher}: installed", report)

    # ---------- les agents ----------

    def test_notifie_le_first_mate_et_les_captains_actifs_seulement(self):
        self._installed("0.5.5")
        active = self._captain("CAP-1", "running")
        self._captain("CAP-0", "closed")
        report = self._upgrade()
        facts = [(message.to, message.body["fact"]) for message in self.orch.sent if message.kind == "fact"]
        self.assertEqual(facts, [("first-mate", "runwright.upgraded"), (active, "runwright.upgraded")])
        detail = self.orch.sent[0].body["detail"]
        self.assertEqual((detail["from"], detail["to"], detail["reload"]), ("0.5.5", "0.6.0", ["skill", "charter"]))
        self.assertIn("Launcher.", detail["notes"])
        self.assertEqual(self.orch.sent[0].sender, "upgrade")
        self.assertIn(f"{active}: notified (runwright.upgraded), session kept", report)
        self.assertEqual(self.orch.closed, [])  # notifier, jamais redémarrer par défaut

    def test_une_boite_absente_ne_bloque_pas_l_upgrade(self):
        def no_box(to, kind, body, sender):
            raise KeyError(f"no box {to}")
        self.orch.send = no_box
        report = self._upgrade()
        self.assertTrue(any(line.startswith("first-mate: not notified") for line in report))
        self.assertEqual((self.home / "version").read_text().strip(), "0.6.0")

    def test_restart_sessions_ferme_et_rouvre_les_sessions_au_lieu_de_notifier(self):
        self._installed("0.5.5")
        active = self._captain("CAP-1", "running")
        self._captain("CAP-0", "closed")
        opened = []
        self.orch.open_terminal = lambda title, command, cwd: opened.append((title, command, cwd)) or f"new {title}"
        report = self._upgrade(restart_sessions=True)
        self.assertEqual(self.orch.closed, ["term-fm", "term-CAP-1"])
        self.assertEqual([title for title, _, _ in opened], ["first-mate", "captain CAP-1"])
        self.assertIn("/runwright:first-mate", opened[0][1])
        self.assertEqual(opened[0][2], str(self.home))
        self.assertIn(f"RUNWRIGHT_CALLER={active}", opened[1][1].replace("'", ""))
        self.assertIn("--model opus", opened[1][1])
        self.assertEqual(opened[1][2], "/work/app")
        agents = {agent["name"]: agent["terminal"] for agent in self.ports.store.agents()}
        self.assertEqual((agents["first-mate"], agents[active]), ("new first-mate", "new captain CAP-1"))
        self.assertEqual([m for m in self.orch.sent if m.kind == "fact"], [])
        self.assertIn("first-mate: session restarted in a new terminal (new first-mate)", report)

    def test_restart_sessions_rouvre_un_first_mate_dont_le_terminal_est_mort(self):
        self.alive.discard("term-fm")
        self._upgrade(restart_sessions=True)
        self.assertEqual(self.orch.closed, [])
        self.assertEqual(next(a["terminal"] for a in self.ports.store.agents() if a["name"] == "first-mate"),
                         "terminal:first-mate")

    # ---------- le monitor et le dashboard ----------

    def test_relance_le_dashboard_puis_le_monitor_dans_leurs_terminaux(self):
        report = self._upgrade()
        self.assertEqual(self.orch.restarted, [("term-dash", "runwright dashboard"), ("term-mon", "runwright monitor")])
        self.assertIn("monitor: restarted in its terminal (term-mon)", report)

    def test_recree_le_terminal_d_un_service_mort_ou_absent(self):
        self.alive.discard("term-dash")
        report = self._upgrade()
        self.assertEqual(self.orch.restarted, [("term-mon", "runwright monitor")])
        self.assertIn("dashboard terminal: created (terminal:dashboard)", report)

    def test_le_rapport_finit_par_les_notes_de_release(self):
        self._installed("0.5.9")
        report = self._upgrade()
        self.assertEqual(report[-2], "release notes 0.5.9 -> 0.6.0:")
        self.assertIn("## 0.5.10", report[-1])
        self.assertNotIn("## 0.5.9", report[-1])

    # ---------- les fichiers de config ----------

    def _synced_machine(self) -> tuple[Path, Path]:
        """La config de la machine et celle d'un projet inscrit, à jour pour la version précédente."""
        project = self.home.parent / "app"
        paths = (self.home / "config.toml", project / ".runwright" / "config.toml")
        paths[1].parent.mkdir(parents=True)
        paths[1].write_text('project = "acme/app"\n\n[launch]\nfallback = "refuse"\n')
        self.config["projects"] = {"app": {"project": PROJECT, "path": str(project)}}
        config_file.add_missing(paths[0], "machine")
        config_file.add_missing(paths[1], "project")
        return paths

    def _new_version_adds_a_setting(self) -> None:
        defaults = configuring._DEFAULT.read_text(encoding="utf-8")
        newer = self.home.parent / "default.toml"
        newer.write_text(defaults.replace("[launch]\n", "[launch]\nnew_option = 1  # une option neuve\n"), "utf-8")
        patcher = mock.patch.object(configuring, "_DEFAULT", newer)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_c1_un_reglage_neuf_arrive_commente_dans_la_machine_et_chaque_projet_inscrit(self):
        machine_file, project_file = self._synced_machine()
        self._new_version_adds_a_setting()
        project = str(project_file.parent.parent)
        before = effective.layered(project, None)
        self._upgrade()
        for path in (machine_file, project_file):
            self.assertIn("# new_option = 1  # une option neuve\n", path.read_text())
        self.assertEqual(before, effective.layered(project, None))

    def test_c2_le_rapport_nomme_chaque_fichier_ses_reglages_ajoutes_et_les_dit_inactifs(self):
        machine_file, project_file = self._synced_machine()
        self._new_version_adds_a_setting()
        report = self._upgrade()
        start = report.index("config: new in this version, added commented; nothing is active, uncomment what you want:")
        self.assertEqual([f"  {machine_file}: launch.new_option", f"  {project_file}: launch.new_option"],
                         report[start + 1:start + 3])

    def test_c3_sans_reglage_neuf_aucun_fichier_ne_change_et_le_rapport_le_dit_en_une_ligne(self):
        paths = self._synced_machine()
        for path in paths:
            os.utime(path, ns=(0, 0))
        before = [path.read_bytes() for path in paths]
        report = self._upgrade()
        self.assertEqual(before, [path.read_bytes() for path in paths])
        self.assertEqual([0, 0], [path.stat().st_mtime_ns for path in paths])
        self.assertEqual(["config: nothing new, no config file changed"],
                         [line for line in report if line.startswith(("config:", "  "))])

    def test_c4_un_projet_au_chemin_disparu_ou_illisible_est_nomme_et_les_autres_sont_completes(self):
        _, project_file = self._synced_machine()
        gone = self.home.parent / "gone"
        broken = self.home.parent / "broken" / ".runwright" / "config.toml"
        broken.parent.mkdir(parents=True)
        broken.write_text("project =\n")
        self.config["projects"] = {"gone": {"path": str(gone)}, "broken": {"path": str(broken.parent.parent)},
                                   "pathless": {"project": "acme/pathless"}, **self.config["projects"]}
        self._new_version_adds_a_setting()
        report = self._upgrade()
        skipped = [line for line in report if line.startswith("config: skipped")]
        self.assertEqual(f"config: skipped project gone: no {gone / '.runwright' / 'config.toml'}", skipped[0])
        self.assertTrue(skipped[1].startswith(f"config: skipped project broken: cannot complete {broken} ("), skipped[1])
        self.assertEqual("config: skipped project pathless: no path in the registry", skipped[2])
        self.assertEqual(3, len(skipped))
        self.assertFalse(gone.exists())
        self.assertEqual("project =\n", broken.read_text())
        self.assertIn("# new_option = 1", project_file.read_text())
        self.assertEqual("0.6.0", (self.home / "version").read_text().strip())

    def test_un_dossier_inscrit_deux_fois_garde_ses_ajouts_dans_le_rapport(self):
        _, project_file = self._synced_machine()
        self.config["projects"]["again"] = self.config["projects"]["app"]
        self._new_version_adds_a_setting()
        self.assertIn(f"  {project_file}: launch.new_option", self._upgrade())


class ReleaseNotesTest(unittest.TestCase):
    def test_les_entrees_apres_from_jusqu_a_to_compris_en_ordre_numerique(self):
        notes = upgrade.release_notes(RELEASE, "0.5.5", "0.5.10")
        self.assertEqual(notes, "## 0.5.10\n\n- Ten.\n\n## 0.5.9\n\n- Nine.")

    def test_sans_version_precedente_seulement_la_nouvelle(self):
        self.assertEqual(upgrade.release_notes(RELEASE, None, "0.6.0"), "## 0.6.0\n\n- Launcher.")

    def test_une_version_precedente_illisible_compte_comme_inconnue(self):
        self.assertEqual(upgrade.release_notes(RELEASE, "garbage", "0.6.0"), "## 0.6.0\n\n- Launcher.")

    def test_rien_quand_aucune_entree_ne_correspond(self):
        self.assertEqual(upgrade.release_notes(RELEASE, "0.6.0", "0.6.0"), "")

    def test_la_version_qui_s_execute_est_lue_dans_plugin_json(self):
        root = Path(upgrade.__file__).resolve().parent.parent
        expected = json.loads((root / ".claude-plugin" / "plugin.json").read_text())["version"]
        self.assertEqual(upgrade.running_version(), expected)


if __name__ == "__main__":
    unittest.main()
