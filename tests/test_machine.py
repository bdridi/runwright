"""Tests of `runwright setup` (the three terminals, the launcher; rerunnable without recreating anything) and
of the installation of the launcher (never in the real `~/.local/bin`: the target is injected)."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from runwright import machine, monitor
from tests.test_launch import make_ports


class SetupTest(unittest.TestCase):
    def setUp(self):
        self.ports, self.config = make_ports()
        self.addCleanup(self.ports.store.close)
        self.mail, self.sessions = self.ports.mail, self.ports.sessions
        self.opened: list[tuple[str, str]] = []
        self.dead: set[str] = set()
        self.cwds: set[str] = set()
        self.groups: set[str] = set()
        self.tools: dict[str, tuple[str, str]] = {}
        self.sessions.open_terminal = self._open
        self.sessions.terminal_alive = lambda terminal: terminal not in self.dead
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.home = home.name
        self.launcher = Path(home.name, "bin", "runwright")
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": home.name})
        patcher.start()
        self.addCleanup(patcher.stop)

    def _open(self, title, command, cwd, group, cli="", model=""):
        self.tools[title] = (cli, model)
        self.cwds.add(cwd)
        self.groups.add(group)
        self.opened.append((title, command))
        return f"term-{len(self.opened)}"

    def _setup(self, config=None):
        return machine.setup(self.ports, config or self.config, launcher=self.launcher,
                             path_env=str(self.launcher.parent))

    def test_opens_the_three_terminals_and_registers_them(self):
        report = self._setup()
        commands = dict(self.opened)
        self.assertIn("RUNWRIGHT_CALLER=first-mate claude --model opus", commands["first-mate"])
        self.assertIn("/runwright:first-mate", commands["first-mate"])
        self.assertIn("--settings", commands["first-mate"])
        self.assertIn("runwright statusline", commands["first-mate"])  # its statusline notes the quota
        self.assertEqual(commands["monitor"], "runwright monitor")
        self.assertEqual(commands["dashboard"], "runwright dashboard")
        agents = {a["name"]: a for a in self.ports.store.agents()}
        self.assertEqual([agents[name]["terminal"] for name in ("first-mate", "monitor", "dashboard")],
                         ["term-1", "term-2", "term-3"])
        self.assertEqual(agents["first-mate"]["model"], "opus")
        self.assertTrue(any("first-mate terminal: created" in line for line in report))

    def test_the_first_mate_starts_without_remote_control_when_the_setting_turns_it_off(self):
        self._setup({**self.config, "agents": {**self.config.get("agents", {}), "remote_control": False}})
        self.assertNotIn("--remote-control", dict(self.opened)["first-mate"])

    def test_installs_the_launcher_before_the_terminals(self):
        report = self._setup()
        self.assertTrue(os.access(self.launcher, os.X_OK))
        self.assertLess(next(i for i, line in enumerate(report) if line.startswith("launcher")),
                        next(i for i, line in enumerate(report) if "terminal" in line))

    def test_the_first_mate_and_the_services_live_in_the_runwright_folder_not_in_a_project(self):
        self._setup({**self.config, "project_dir": "/work/app"})
        self.assertEqual(self.cwds, {self.home})

    def test_c1_the_first_mate_the_monitor_and_the_dashboard_open_in_the_group_machine(self):
        self._setup()
        self.assertEqual((len(self.opened), self.groups), (3, {"machine"}))

    def test_c1_only_the_first_mate_runs_an_agent_tool(self):
        self._setup()
        self.assertEqual(self.tools, {"first-mate": ("claude", "opus"), "monitor": ("", ""), "dashboard": ("", "")})

    def test_rerunning_does_not_recreate_a_live_terminal(self):
        self._setup()
        report = self._setup()
        self.assertEqual(len(self.opened), 3)
        self.assertTrue(any("monitor terminal: already alive" in line for line in report))
        self.assertTrue(any("dashboard terminal: already alive" in line for line in report))

    def test_removes_the_closed_captains_only_once_without_touching_the_others(self):
        self._setup()
        for name, status in (("captain:acme/app:OLD", "closed"), ("captain:acme/app:NOW", "running")):
            self.mail.send(name, "fact", {"fact": "note"}, "director")
            self.ports.store.save_agent(name, f"term-{name}", status)
        report = self._setup()
        self.assertEqual([line for line in report if "captain" in line], ["captain:acme/app:OLD: closed captain removed"])
        self.assertEqual(self.sessions.closed, ["term-captain:acme/app:OLD"])
        self.assertEqual(self.mail.closed_boxes, ["captain:acme/app:OLD"])
        self.assertTrue(self.mail.has_unread("captain:acme/app:NOW"))
        self.assertEqual(sorted(a["name"] for a in self.ports.store.agents()),
                         ["captain:acme/app:NOW", "dashboard", "first-mate", "monitor"])
        self.assertFalse(any("captain" in line for line in self._setup()))

    def test_c4_a_first_setup_writes_the_chosen_terminal_below_the_commented_settings(self):
        report = machine.setup(self.ports, self.config, launcher=self.launcher, path_env="", terminal="iTerm2")
        path = Path(self.home, "config.toml")
        self.assertIn(f"{path}: created, every setting commented", report)
        self.assertIn(f"bridge terminal: iTerm2, written in {path}", report)
        self.assertTrue(path.read_text().endswith('\n\n[bridge]\nterminal = "iTerm2"\n'))

    def test_c2_it_says_the_roles_are_bare_right_after_the_machine_s_file(self):
        """@setup-offers-the-harness-C2"""
        config = Path(self.home, "config.toml")
        report = self._setup()
        at = next(i for i, line in enumerate(report) if line.startswith(f"{config}: "))
        self.assertEqual(f"roles: bare (no rule and no skill named in {config})", report[at + 1])

    def test_c2_it_says_nothing_of_the_roles_once_one_names_a_rule(self):
        """@setup-offers-the-harness-C2"""
        config = Path(self.home, "config.toml")
        config.write_text('[roles.reviewer]\nrules = ["r"]\n', encoding="utf-8")
        report = self._setup()
        self.assertFalse([line for line in report if line.startswith("roles:")])
        self.assertEqual('[roles.reviewer]\nrules = ["r"]\n', config.read_text(encoding="utf-8"))

    def test_recreates_a_dead_terminal(self):
        self._setup()
        self.dead.add("term-3")
        self._setup()
        self.assertEqual([title for title, _ in self.opened], ["first-mate", "monitor", "dashboard", "dashboard"])

    def test_a_note_to_the_first_mate_is_still_unread_in_its_new_terminal(self):
        self._setup()
        note = self.mail.send("first-mate", "fact", {"fact": "note", "detail": {"text": "hello"}}, "director")
        self.dead.add("term-1")
        self._setup()
        self.assertEqual([title for title, _ in self.opened], ["first-mate", "monitor", "dashboard", "first-mate"])
        self.assertEqual([message.id for message in self.mail.check("first-mate")], [note])

    def test_the_dashboard_is_neither_woken_nor_judged(self):
        index = Path(machine.__file__).parent / "dashboard" / "index.html"
        self._setup()
        self.assertNotIn(machine.DASHBOARD, [a["name"] for a in monitor._judging_agents(self.ports)])
        status = next(a["status"] for a in self.ports.store.agents() if a["name"] == machine.DASHBOARD)
        self.assertIn(f"'{status}'", next(line for line in index.read_text().splitlines()
                                          if line.startswith("const AGENT_OK")))


class InstallLauncherTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.bin = Path(folder.name, "bin")
        self.target = self.bin / "runwright"

    def _install(self, path_env=None):
        return machine.install_launcher(self.target, str(self.bin) if path_env is None else path_env)

    def test_copies_the_executable_launcher(self):
        self.assertEqual(self._install(), [f"launcher {self.target}: installed"])
        self.assertEqual(self.target.read_text(), machine.LAUNCHER_SOURCE.read_text())
        self.assertTrue(os.access(self.target, os.X_OK))
        self.assertEqual(self._install(), [f"launcher {self.target}: already up to date"])

    def test_replaces_an_old_launcher_carrying_the_marker(self):
        self.bin.mkdir()
        self.target.write_text(f"#!/usr/bin/env python3\n{machine.LAUNCHER_MARK}\nold\n")
        self.assertEqual(self._install(), [f"launcher {self.target}: updated"])
        self.assertEqual(self.target.read_text(), machine.LAUNCHER_SOURCE.read_text())

    def test_replaces_the_link_of_the_old_installation_without_touching_its_target(self):
        old = self.bin.parent / "release" / "bin" / "runwright"
        old.parent.mkdir(parents=True)
        old.write_text("old entry point")
        self.bin.mkdir()
        self.target.symlink_to(old)
        self.assertIn("replaced the link to", self._install()[0])
        self.assertFalse(self.target.is_symlink())
        self.assertEqual(old.read_text(), "old entry point")

    def test_leaves_a_foreign_file_intact_and_says_so(self):
        self.bin.mkdir()
        self.target.write_text("#!/bin/sh\necho mine\n")
        report = self._install()
        self.assertIn("is not runwright's launcher: left alone", report[0])
        self.assertEqual(self.target.read_text(), "#!/bin/sh\necho mine\n")

    def test_warns_when_the_folder_is_not_in_the_path(self):
        report = self._install(path_env="/usr/bin:/bin")
        self.assertIn(f"warning: {self.bin} is not in your PATH", report[-1])


if __name__ == "__main__":
    unittest.main()
