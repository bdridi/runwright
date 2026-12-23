"""Tests of `runwright upgrade`: the guards, the lock, the version, the notification without restart (or the restart of
the sessions on demand), the relaunch of the dashboard then the monitor, the release notes.

Everything goes through make_ports and the fake: no real terminal, no real `~/.runwright` nor `~/.local/bin`."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from runwright import config_file, dock, effective, upgrade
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
        self.mail, self.sessions = self.ports.mail, self.ports.sessions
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
        self.sessions.terminal_alive = lambda terminal: terminal in self.alive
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

    def _captain(self, issue: int, status: str) -> str:
        milestone, address = f"CAP-{issue}", captain_address(PROJECT, issue)
        self.ports.store.save_mission({"id": f"{PROJECT}#{issue}", "project": PROJECT, "issue": issue, "title": milestone,
                                       "captain": address, "status": "active" if status == "running" else "closed",
                                       "orders": {}, "budget_usd": None, "spent_usd": 0.0, "report": None})
        self.ports.store.save_agent(address, f"term-{milestone}", status, "opus")
        self.alive.add(f"term-{milestone}")
        return address

    def _nothing_changed(self):
        self.assertFalse(self.launcher.exists())
        self.assertFalse((self.home / "version").exists())
        self.assertFalse((self.home / "upgrade.lock").exists())
        self.assertEqual((self.mail.sent, self.sessions.restarted), ([], []))

    # ---------- the guards ----------

    def test_refuses_from_an_agent_session_without_touching_anything(self):
        reason = self._refused(environ={"RUNWRIGHT_CALLER": "captain:acme/app:9001"})
        self.assertIn("director's own session", reason)
        self._nothing_changed()

    def test_refuses_while_a_run_lives_and_lists_its_ids(self):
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
        self.assertEqual(([], ["machine.docking"]), (self.sessions.restarted, [m.body.get("fact") for m in self.mail.sent]))

    def test_refuses_if_an_upgrade_already_holds_the_lock_and_leaves_it_in_place(self):
        (self.home / "upgrade.lock").write_text("123")
        self.assertIn("already in progress", self._refused())
        self.assertTrue((self.home / "upgrade.lock").exists())

    def test_the_lock_exists_during_the_upgrade_and_disappears_after(self):
        seen = []
        self.sessions.restart_in_terminal = lambda terminal, command: seen.append((self.home / "upgrade.lock").exists())
        self._upgrade()
        self.assertEqual(seen, [True, True])
        self.assertFalse((self.home / "upgrade.lock").exists())

    def test_the_lock_is_removed_even_when_a_step_fails(self):
        def broken(terminal, command):
            raise RuntimeError("tmux is down")
        self.sessions.restart_in_terminal = broken
        with self.assertRaisesRegex(RuntimeError, "tmux is down"):
            self._upgrade()
        self.assertFalse((self.home / "upgrade.lock").exists())
        self.assertFalse((self.home / "version").exists())  # not noted: rerunning the upgrade does everything again

    # ---------- the dock ----------

    def test_live_runs_dock_the_machine_and_say_so(self):
        self.ports.store.save_run({"id": "quick-1-a", "workflow": "quick", "family": "building", "project": PROJECT,
                                   "issue": 1, "status": "running", "node": "code"})
        reason = self._refused()
        self.assertIn("The machine is now docking", reason)
        self.assertEqual(("docking", "upgrade"), (configuring.dock_state()["state"], configuring.dock_state()["by"]))

    def test_a_successful_upgrade_puts_the_machine_back_to_sea(self):
        (self.home / "dock.json").write_text(json.dumps({"state": "docked", "by": "director", "at": "2026-01-01",
                                                         "park_gated": False, "parked": []}))
        self._upgrade()
        self.assertEqual({}, configuring.dock_state())
        facts = [message.body["fact"] for message in self.mail.messages_to("first-mate", "fact")]
        self.assertEqual(["runwright.upgraded", "machine.sailing"], facts)

    # ---------- the version ----------

    def test_writes_the_running_version(self):
        self._installed("0.5.5")
        report = self._upgrade()
        self.assertEqual(report[0], "version: 0.5.5 -> 0.6.0")
        self.assertEqual((self.home / "version").read_text().strip(), "0.6.0")

    def test_unknown_previous_version(self):
        self.assertEqual(self._upgrade()[0], "version: unknown -> 0.6.0")

    def test_already_up_to_date_refreshes_the_launcher_without_notifying_or_relaunching(self):
        self._installed("0.6.0")
        report = self._upgrade()
        self.assertEqual(report[0], "version: already on 0.6.0")
        self.assertTrue(self.launcher.exists())
        self.assertEqual((self.mail.sent, self.sessions.restarted), ([], []))

    def test_installs_the_launcher(self):
        report = self._upgrade()
        self.assertTrue(os.access(self.launcher, os.X_OK))
        self.assertIn(f"launcher {self.launcher}: installed", report)

    # ---------- the agents ----------

    def test_notifies_the_first_mate_and_the_active_captains_only(self):
        self._installed("0.5.5")
        active = self._captain(1, "running")
        self._captain(0, "closed")
        report = self._upgrade()
        facts = [(message.to, message.body["fact"]) for message in self.mail.sent if message.kind == "fact"]
        self.assertEqual(facts, [("first-mate", "runwright.upgraded"), (active, "runwright.upgraded")])
        detail = self.mail.sent[0].body["detail"]
        self.assertEqual((detail["from"], detail["to"], detail["reload"]), ("0.5.5", "0.6.0", ["skill", "charter"]))
        self.assertIn("Launcher.", detail["notes"])
        self.assertEqual(self.mail.sent[0].sender, "upgrade")
        self.assertIn(f"{active}: notified (runwright.upgraded), session kept", report)
        self.assertEqual(self.sessions.closed, [])  # notify, never restart by default

    def test_a_failed_send_does_not_block_the_upgrade(self):
        def refuse(to, kind, body, sender):
            raise RuntimeError("disk full")
        self.mail.send = refuse
        report = self._upgrade()
        self.assertTrue(any(line.startswith("first-mate: not notified") for line in report))
        self.assertEqual((self.home / "version").read_text().strip(), "0.6.0")

    def _legacy_captain(self) -> str:
        address = captain_address(PROJECT, "M1")
        self.ports.store.save_mission({"id": f"{PROJECT}:M1", "project": PROJECT, "milestone": "M1", "captain": address,
                                       "status": "active", "orders": {}, "budget_usd": None, "spent_usd": 0.0,
                                       "report": None})
        self.ports.store.save_agent(address, "term-M1", "running", "opus")
        self.alive.add("term-M1")
        return address

    def test_restart_sessions_leaves_a_milestone_captain_and_says_so(self):
        self._installed("0.5.5")
        self._legacy_captain()
        opened = []
        self.sessions.open_terminal = lambda title, *_, **tool: opened.append(title) or f"new {title}"
        report = self._upgrade(restart_sessions=True)
        self.assertEqual(opened, ["first-mate"])
        self.assertNotIn("term-M1", self.sessions.closed)
        self.assertIn("captain M1: milestone mission, not restarted: close it and start it again from a Mission issue",
                      report)

    def test_restart_sessions_closes_and_reopens_the_sessions_instead_of_notifying(self):
        self._installed("0.5.5")
        active = self._captain(1, "running")
        self._captain(0, "closed")
        opened = []
        self.sessions.open_terminal = lambda *window, **tool: opened.append((*window, tool)) or f"new {window[0]}"
        report = self._upgrade(restart_sessions=True)
        self.assertEqual(self.sessions.closed, ["term-fm", "term-CAP-1"])
        self.assertEqual([(title, group) for title, _, _, group, _ in opened],
                         [("first-mate", "machine"), ("captain CAP-1", "app")])
        self.assertEqual([tool for *_, tool in opened],
                         [{"cli": "claude", "model": "sonnet"}, {"cli": "claude", "model": "opus"}])
        self.assertIn("/runwright:first-mate", opened[0][1])
        self.assertEqual(opened[0][2], str(self.home))
        self.assertIn(f"RUNWRIGHT_CALLER={active}", opened[1][1].replace("'", ""))
        self.assertIn("--model opus", opened[1][1])
        self.assertEqual(opened[1][2], "/work/app")
        agents = {agent["name"]: agent["terminal"] for agent in self.ports.store.agents()}
        self.assertEqual((agents["first-mate"], agents[active]), ("new first-mate", "new captain CAP-1"))
        self.assertEqual([m for m in self.mail.sent if m.kind == "fact"], [])
        self.assertIn("first-mate: session restarted in a new terminal (new first-mate)", report)

    def test_restart_sessions_reopens_a_first_mate_whose_terminal_is_dead(self):
        self.alive.discard("term-fm")
        self._upgrade(restart_sessions=True)
        self.assertEqual(self.sessions.closed, [])
        self.assertEqual(next(a["terminal"] for a in self.ports.store.agents() if a["name"] == "first-mate"),
                         "terminal:first-mate")

    # ---------- the monitor and the dashboard ----------

    def test_relaunches_the_dashboard_then_the_monitor_in_their_terminals(self):
        report = self._upgrade()
        self.assertEqual(self.sessions.restarted, [("term-dash", "runwright dashboard"), ("term-mon", "runwright monitor")])
        self.assertIn("monitor: restarted in its terminal (term-mon)", report)

    def test_recreates_the_terminal_of_a_dead_or_missing_service(self):
        self.alive.discard("term-dash")
        report = self._upgrade()
        self.assertEqual(self.sessions.restarted, [("term-mon", "runwright monitor")])
        self.assertIn("dashboard terminal: created (terminal:dashboard)", report)

    def test_the_report_ends_with_the_release_notes(self):
        self._installed("0.5.9")
        report = self._upgrade()
        self.assertEqual(report[-2], "release notes 0.5.9 -> 0.6.0:")
        self.assertIn("## 0.5.10", report[-1])
        self.assertNotIn("## 0.5.9", report[-1])

    # ---------- the bridge ----------

    def test_c4_the_bridge_opens_again_last_once_everything_it_shows_runs(self):
        seen = []

        def open_bridge():
            seen.append((list(self.sessions.restarted), configuring.upgrade_lock().exists(), configuring.dock_state()))
            return "bridge: opened in a new Terminal window"

        dock.dock(self.ports, by="director")
        report = self._upgrade(open_bridge=open_bridge)
        self.assertEqual(report[-1], "bridge: opened in a new Terminal window")
        self.assertEqual(seen, [([("term-dash", "runwright dashboard"), ("term-mon", "runwright monitor")], False, {})])
        self.assertEqual(self._upgrade(open_bridge=open_bridge)[-1], report[-1])  # the same version: again

    def test_a_refused_upgrade_opens_nothing(self):
        self._refused(environ={"RUNWRIGHT_CALLER": "first-mate"}, open_bridge=self.fail)
        self.ports.store.save_run({"id": "r1", "workflow": "build", "family": "building", "project": PROJECT, "issue": 7,
                                   "status": "running"})
        self._refused(open_bridge=self.fail)

    # ---------- the config files ----------

    def _synced_machine(self) -> tuple[Path, Path]:
        """The config of the machine and of a registered project, up to date for the previous version."""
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
        newer.write_text(defaults.replace("[launch]\n", "[launch]\nnew_option = 1  # a new option\n"), "utf-8")
        patcher = mock.patch.object(configuring, "_DEFAULT", newer)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_c1_a_new_setting_arrives_commented_in_the_machine_and_each_registered_project(self):
        machine_file, project_file = self._synced_machine()
        self._new_version_adds_a_setting()
        project = str(project_file.parent.parent)
        before = effective.layered(project, None)
        self._upgrade()
        for path in (machine_file, project_file):
            self.assertIn("# new_option = 1  # a new option\n", path.read_text())
        self.assertEqual(before, effective.layered(project, None))

    def test_c2_the_report_names_each_file_its_added_settings_and_says_them_inactive(self):
        machine_file, project_file = self._synced_machine()
        self._new_version_adds_a_setting()
        report = self._upgrade()
        start = report.index("config: new in this version, added commented; nothing is active, uncomment what you want:")
        self.assertEqual([f"  {machine_file}: launch.new_option", f"  {project_file}: launch.new_option"],
                         report[start + 1:start + 3])

    def test_c3_without_a_new_setting_no_file_changes_and_the_report_says_so_in_one_line(self):
        paths = self._synced_machine()
        for path in paths:
            os.utime(path, ns=(0, 0))
        before = [path.read_bytes() for path in paths]
        report = self._upgrade()
        self.assertEqual(before, [path.read_bytes() for path in paths])
        self.assertEqual([0, 0], [path.stat().st_mtime_ns for path in paths])
        self.assertEqual(["config: nothing new, no config file changed"],
                         [line for line in report if line.startswith(("config:", "  "))])

    def test_c4_a_project_with_a_gone_or_unreadable_path_is_named_and_others_completed(self):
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

    def test_a_folder_registered_twice_keeps_its_additions_in_the_report(self):
        _, project_file = self._synced_machine()
        self.config["projects"]["again"] = self.config["projects"]["app"]
        self._new_version_adds_a_setting()
        self.assertIn(f"  {project_file}: launch.new_option", self._upgrade())


class ReleaseNotesTest(unittest.TestCase):
    def test_the_entries_after_from_up_to_to_included_in_numeric_order(self):
        notes = upgrade.release_notes(RELEASE, "0.5.5", "0.5.10")
        self.assertEqual(notes, "## 0.5.10\n\n- Ten.\n\n## 0.5.9\n\n- Nine.")

    def test_without_a_previous_version_only_the_new_one(self):
        self.assertEqual(upgrade.release_notes(RELEASE, None, "0.6.0"), "## 0.6.0\n\n- Launcher.")

    def test_an_unreadable_previous_version_counts_as_unknown(self):
        self.assertEqual(upgrade.release_notes(RELEASE, "garbage", "0.6.0"), "## 0.6.0\n\n- Launcher.")

    def test_nothing_when_no_entry_matches(self):
        self.assertEqual(upgrade.release_notes(RELEASE, "0.6.0", "0.6.0"), "")

    def test_the_running_version_is_read_from_plugin_json(self):
        root = Path(upgrade.__file__).resolve().parent.parent
        expected = json.loads((root / ".claude-plugin" / "plugin.json").read_text())["version"]
        self.assertEqual(upgrade.running_version(), expected)


if __name__ == "__main__":
    unittest.main()
