"""Tests of `runwright doctor`: the machine and the registered projects, never launching a real tool."""

import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from runwright.config import FIELD_VALUES
from runwright import doctor, filing, machine, upgrade
from runwright.ports.sessions import INSTALL_TMUX, SessionsUnavailable
from runwright.terminal_window import TerminalWindows
from tests.test_launch import make_ports

PROJECT = "acme/orchard"
API = "acme/orchard-api"
VERSIONS = {"git": "git version 2.50.0", "python3": "Python 3.15.2", "gh": "gh version 2.80.0",
            "claude": "2.1.0 (Claude Code)", "tmux": "tmux 3.8a"}


def fields_of(*names):
    return {f"Runwright {name}": list(FIELD_VALUES[name.lower()]) for name in names}


ROOT = Path(__file__).resolve().parent.parent


class DoctorCase(unittest.TestCase):
    """A healthy machine and a registered `orchard` project; each test breaks what it looks at."""

    def setUp(self):
        self.ports, self.config = make_ports()
        self.addCleanup(self.ports.store.close)
        self.mail, self.sessions, self.host = self.ports.mail, self.ports.sessions, self.ports.code_host
        self.dead: set[str] = set()
        self.sessions.terminal_alive = lambda terminal: terminal not in self.dead
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.home = self.root / "runwright-home"
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": str(self.home), "HOME": str(self.root)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.versions = dict(VERSIONS)
        self.config["projects"] = {}
        self.healthy_machine()
        self.api = self.root / "orchard-api"
        self.project_dir = self.add_project("orchard", PROJECT,
                                            f'[[repos]]\nname = "orchard-api"\npath = "{self.api}"\nproject = "{API}"\n')
        self.add_workflow_file(self.api, "run: echo ${{ secrets.SPECS_READ_TOKEN }} ${{ secrets.GITHUB_TOKEN }}\n")
        self.host.secrets[API] = ["SPECS_READ_TOKEN"]
        self.host.issue_types_of[PROJECT] = [*filing.TYPES, "Mission"]

    def healthy_machine(self):
        machine.setup(self.ports, self.config, path_env="")
        self.home.mkdir(exist_ok=True)
        (self.home / "version").write_text(upgrade.running_version() + "\n")

    def add_project(self, alias, project, extra="", proof="make test"):
        path = self.root / alias
        (path / ".runwright").mkdir(parents=True)
        (path / ".runwright" / "config.toml").write_text(
            f'project = "{project}"\n[proof]\ncommand = "{proof}"\n{extra}')
        self.config["projects"][alias] = {"project": project, "path": str(path)}
        self.host.issue_fields[project] = fields_of("Status", "Size", "Trust")
        return path

    def add_workflow_file(self, repo, text, name="ci.yml"):
        folder = repo / ".github" / "workflows"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text)

    def probe(self, args):
        tool = args[0]
        if tool not in self.versions:
            return 127, "not on PATH"
        return 0, self.versions[tool] + "\n"

    def terminals(self, *applications, platform="darwin") -> TerminalWindows:
        """A machine with these applications; a doctor that runs one of them fails the test."""
        folder = Path(tempfile.mkdtemp(dir=self.root))
        for application in applications:
            (folder / application).mkdir()
        return TerminalWindows(self.fail, self.fail, {}, platform, [folder])

    def run_doctor(self, project=None, windows=None):
        windows = windows or self.terminals("Terminal.app")
        checks = doctor.doctor(self.ports, self.config, project, probe=self.probe, windows=windows)
        return checks, doctor.format_report(checks)


class HealthyTest(DoctorCase):
    def test_e1_a_healthy_machine_and_project_only_return_ok(self):
        checks, lines = self.run_doctor()
        self.assertEqual([line for line in lines[:-1] if not line.startswith("ok ")], [])
        self.assertEqual(lines[-1], f"doctor: {len(lines) - 1} ok, 0 warning(s), 0 failing")
        self.assertFalse(doctor.has_failure(checks))
        names = [line.split(": ")[1] for line in lines[:-1]]
        self.assertEqual(names, ["tool git", "tool python3", "tool gh", "tool claude", "tool tmux", "gh auth", "home",
                                 "launcher", "version", "terminal first-mate", "terminal monitor",
                                 "terminal dashboard", "mailbox first-mate", "model prices", "bridge terminal", "roles", "philosophy", "rules and skills",
                                 "registry", "config",
                                 "capacity", "triggers", "branches", "workflows", "roles", "philosophy", "rules and skills",
                                 "repo orchard-api", "trust claude orchard-api", "queue field Runwright Status", "queue field Runwright Size",
                                 "queue field Runwright Trust", "issue types", "ci secrets orchard-api"])


class TmuxTest(DoctorCase):
    FIX = (" -> install tmux 3.8 or later (macOS: `brew install tmux`; Linux: a distribution may be behind, then "
           "build it from https://github.com/tmux/tmux/releases)")

    def line(self) -> str:
        return next(line for line in self.run_doctor()[1] if ": tool tmux: " in line)

    def test_c1_tmux_is_asked_its_version_the_way_it_understands(self):
        asked, probe = [], self.probe
        self.probe = lambda args: asked.append(args) or probe(args)
        self.run_doctor()
        self.assertIn(["tmux", "-V"], asked)
        self.assertIn(["git", "--version"], asked)
        self.assertNotIn("orca", [args[0] for args in asked])

    def test_c1_a_recent_tmux_is_enough_a_development_build_too(self):
        for version in ("tmux next-3.8", "tmux 3.8", "tmux 3.8a", "tmux 3.10", "tmux master"):
            with self.subTest(version=version):
                self.versions["tmux"] = version
                self.assertEqual(self.line(), f"ok      machine: tool tmux: {version}")

    def test_c1_an_old_tmux_fails_with_the_fix(self):
        for version in ("tmux 3.7c", "tmux 3.6a", "tmux 3.2", "tmux 2.9a"):
            with self.subTest(version=version):
                self.versions["tmux"] = version
                self.assertEqual(self.line(),
                                 f"failing machine: tool tmux: {version}: tmux 3.8 or later is required{self.FIX}")

    def test_c1_a_missing_tmux_fails_with_the_fix(self):
        del self.versions["tmux"]
        self.assertEqual(self.line(), f"failing machine: tool tmux: not on PATH{self.FIX}")


class ModelPricesTest(DoctorCase):
    def used(self, model, days_ago=0, usd=None):
        day = (datetime.now(timezone.utc) - timedelta(days=days_ago)).date().isoformat()
        self.ports.store.replace_costs(f"{model}-{days_ago}", [{"model": model, "day": day, "usd": usd}])

    def line(self) -> str:
        return next(line for line in self.run_doctor()[1] if ": model prices: " in line)

    def test_the_recent_models_without_a_price_are_named_with_what_it_means_and_what_to_do(self):
        self.used("claude-unknown-9")
        self.used("claude-unknown-9", days_ago=1)
        self.used("claude-unknown-10", days_ago=6)
        self.assertEqual(self.line(), (
            "warning machine: model prices: no known price for claude-unknown-10, claude-unknown-9: their cost is "
            "missing from the dashboard and from the missions' budgets -> /runwright:upgrade; if the latest version "
            "has no price for them either, file an issue on bdridi/runwright"))

    def test_a_priced_model_and_an_old_one_say_nothing(self):
        self.used("claude-sonnet-5-5", usd=1.5)
        self.used("claude-unknown-9", days_ago=30)
        self.assertEqual(self.line(), "ok      machine: model prices: known for every model used in the last 7 days")

    def test_a_line_left_without_a_price_by_a_deleted_log_says_nothing_once_its_model_has_one(self):
        self.used("claude-opus-5-6")
        self.assertTrue(self.line().startswith("ok "))


class BridgeTerminalTest(DoctorCase):
    def line(self, terminal: str, windows: TerminalWindows) -> str:
        self.config["bridge"] = {"terminal": terminal}
        return next(line for line in self.run_doctor(windows=windows)[1] if ": bridge terminal: " in line)

    def test_c2_the_terminal_of_the_bridge_is_said(self):
        windows = self.terminals("Terminal.app", "iTerm.app")
        self.assertEqual(self.line("", windows), "ok      machine: bridge terminal: Terminal")
        self.assertEqual(self.line("iterm2", windows), "ok      machine: bridge terminal: iTerm2")

    def test_c2_one_it_cannot_open_fails_with_the_fix(self):
        for name in ("Hyper", "Ghostty"):
            self.assertEqual(self.line(name, self.terminals("Terminal.app", "iTerm.app")), (
                f"failing machine: bridge terminal: Runwright cannot open {name}; it can open Terminal, iTerm2 here -> "
                f"set [bridge] terminal in {self.home}/config.toml, or type `runwright bridge` in your own terminal"))

    def test_a_setting_that_is_not_a_table_fails_with_what_to_write(self):
        self.config["bridge"] = "WezTerm"
        self.assertIn(f"failing machine: bridge terminal: `bridge` is not a table in {self.home}/config.toml: write [bridge] "
                      'and, on the line below, terminal = "Terminal"', self.run_doctor()[1])

    def test_c2_it_is_not_used_elsewhere_than_on_a_mac(self):
        self.assertEqual(self.line("Hyper", self.terminals(platform="linux")),
                         "ok      machine: bridge terminal: not used on linux")


class MachineTest(DoctorCase):
    def test_e2_a_dead_terminal_fails_with_setup(self):
        self.dead.add("terminal:monitor")
        checks, lines = self.run_doctor()
        self.assertIn("failing machine: terminal monitor: not alive -> runwright setup", lines)
        self.assertTrue(doctor.has_failure(checks))

    def test_e3_an_unreadable_mailbox_fails_without_stopping_the_checks_or_consuming_anything(self):
        self.mail.send("first-mate", "fact", {"fact": "x"}, "monitor")
        before = list(self.mail.boxes["first-mate"])

        def check(address, wait=False, timeout=0):
            self.assertFalse(wait)
            raise RuntimeError("database disk image\nis malformed")

        self.mail.check = check
        self.mail.ack = lambda *_: self.fail("doctor must not ack")
        _, lines = self.run_doctor()
        self.assertIn("failing machine: mailbox first-mate: database disk image is malformed", lines)
        self.assertTrue(any(line.startswith("ok      orchard: ci secrets") for line in lines))
        self.assertEqual(self.mail.boxes["first-mate"], before)

    def test_a_mailbox_with_acknowledged_mail_and_an_unread_note_is_readable_and_keeps_its_note(self):
        self.mail.ack("first-mate", self.mail.send("first-mate", "fact", {"fact": "old"}, "monitor"))
        note = self.mail.send("first-mate", "fact", {"fact": "note"}, "director")
        checks, lines = self.run_doctor()
        self.assertIn("ok      machine: mailbox first-mate: readable", lines)
        self.assertFalse(doctor.has_failure(checks))
        self.assertEqual([message.id for message in self.mail.check("first-mate")], [note])

    def test_a_registered_captain_has_its_box_and_terminal_checked(self):
        address = f"captain:{PROJECT}:12"
        self.ports.store.save_agent(address, "terminal:captain", "running", "opus")
        self.ports.store.save_mission({"id": f"{PROJECT}#12", "project": PROJECT, "issue": 12, "title": "M1",
                                       "captain": address, "status": "active", "orders": {}, "budget_usd": None,
                                       "spent_usd": 0, "report": ""})
        self.dead.add("terminal:captain")
        _, lines = self.run_doctor()
        self.assertIn(f"ok      machine: mailbox {address}: readable", lines)
        self.assertIn("failing machine: captain M1: terminal not alive -> ask the first-mate to restart the captain, "
                      "or `runwright upgrade --restart-sessions`", lines)

    def test_an_active_milestone_mission_is_a_warning_with_the_way_out(self):
        self.ports.store.save_mission({"id": f"{PROJECT}:M1", "project": PROJECT, "milestone": "M1",
                                       "captain": f"captain:{PROJECT}:M1", "status": "active", "orders": {},
                                       "budget_usd": None, "spent_usd": 0, "report": ""})
        self.ports.store.save_mission({"id": f"{PROJECT}#12", "project": PROJECT, "issue": 12, "title": "Ok",
                                       "captain": f"captain:{PROJECT}:12", "status": "closed", "orders": {},
                                       "budget_usd": None, "spent_usd": 0, "report": ""})
        checks, lines = self.run_doctor()
        [line] = [line for line in lines if f"mission {PROJECT}:M1" in line]
        self.assertTrue(line.startswith(f"warning machine: mission {PROJECT}:M1: is a milestone mission -> "), line)
        self.assertIn("mission add --project <p> --issue <N> --from-milestone", line)
        self.assertFalse(any(f"{PROJECT}#12" in line for line in lines))
        self.assertFalse(doctor.has_failure(checks))

    def test_e4_an_outdated_installed_version_is_a_warning(self):
        (self.home / "version").write_text("0.13.1\n")
        with mock.patch("runwright.upgrade.running_version", return_value="0.14.0"):
            checks, lines = self.run_doctor()
        self.assertIn("warning machine: version: installed 0.13.1, running 0.14.0 -> runwright upgrade", lines)
        self.assertFalse(doctor.has_failure(checks))

    def test_a_missing_foreign_or_stale_launcher(self):
        launcher = machine.launcher_path()
        launcher.write_text(f"#!/usr/bin/env python3\n{machine.LAUNCHER_MARK}\nold\n")
        self.assertIn(f"warning machine: launcher: {launcher} differs from the plugin's launcher -> runwright upgrade",
                      self.run_doctor()[1])
        launcher.write_text("mine")
        self.assertIn(f"failing machine: launcher: {launcher} is not runwright's launcher -> runwright setup",
                      self.run_doctor()[1])
        launcher.unlink()
        self.assertIn(f"failing machine: launcher: {launcher} is missing -> runwright setup", self.run_doctor()[1])

    def test_gh_not_logged_in_and_a_too_old_python_fail(self):
        self.versions["python3"] = "Python 3.9.6"
        probe = self.probe
        self.probe = lambda args: (1, "You are not logged in") if args[1] == "auth" else probe(args)
        _, lines = self.run_doctor()
        self.assertIn("failing machine: gh auth: You are not logged in -> gh auth login", lines)
        self.assertIn("failing machine: tool python3: Python 3.9.6: Python 3.15 or later is required", lines)


class ProjectTest(DoctorCase):
    def test_e5_a_secret_read_by_a_workflow_and_missing_from_the_repo_is_a_warning(self):
        self.host.secrets[API] = []
        checks, lines = self.run_doctor()
        self.assertIn("warning orchard: ci secrets orchard-api: SPECS_READ_TOKEN not among the repo's secrets "
                      "(organization and environment secrets are not seen) -> gh secret set SPECS_READ_TOKEN "
                      "-R acme/orchard-api", lines)
        self.assertFalse(doctor.has_failure(checks))

    def test_one_line_per_missing_secret_and_yaml_is_read_too(self):
        self.add_workflow_file(self.api, "x: ${{ secrets.OTHER }}\n", "cd.yaml")
        self.host.secrets[API] = []
        _, lines = self.run_doctor()
        self.assertEqual(len([line for line in lines if "ci secrets orchard-api" in line]), 2)

    def test_without_a_secret_read_github_is_not_queried(self):
        self.add_workflow_file(self.api, "run: make ${{ secrets.GITHUB_TOKEN }}\n")
        self.host.secret_names = lambda project: self.fail("not needed")
        _, lines = self.run_doctor()
        self.assertIn("ok      orchard: ci secrets orchard-api: no secret used", lines)

    def test_e6_a_missing_queue_field_fails_the_size_alone_is_a_warning(self):
        self.host.issue_fields[PROJECT] = fields_of("Size", "Trust")
        checks, lines = self.run_doctor()
        self.assertIn("failing orchard: queue field Runwright Status: missing -> /runwright:init-project", lines)
        self.assertTrue(doctor.has_failure(checks))
        self.host.issue_fields[PROJECT] = fields_of("Status", "Trust")
        checks, lines = self.run_doctor()
        self.assertIn("warning orchard: queue field Runwright Size: missing -> /runwright:init-project", lines)
        self.assertFalse(doctor.has_failure(checks))

    def test_a_repo_lacking_issue_types_gets_a_warning_naming_them(self):
        self.host.issue_types_of[PROJECT] = [kind for kind in (*filing.TYPES, "Mission") if kind not in ("Idea", "Need")]
        checks, lines = self.run_doctor()
        self.assertIn("warning orchard: issue types: lacks Idea, Need -> /runwright:init-project", lines)
        self.assertFalse(doctor.has_failure(checks))

    def test_a_repo_without_the_mission_type_gets_a_warning(self):
        self.host.issue_types_of[PROJECT] = list(filing.TYPES)
        checks, lines = self.run_doctor()
        self.assertIn("warning orchard: issue types: lacks Mission -> /runwright:init-project", lines)
        self.assertFalse(doctor.has_failure(checks))

    def test_a_failing_read_of_the_issue_types_is_a_warning(self):
        def down(project):
            raise RuntimeError("no network")

        self.host.issue_types = down
        _, lines = self.run_doctor()
        self.assertIn("warning orchard: issue types: could not check: no network", lines)

    def test_a_missing_value_is_named(self):
        self.host.issue_fields[PROJECT]["Runwright Status"].remove("blocked")
        checks, lines = self.run_doctor()
        self.assertIn("failing orchard: queue field Runwright Status: lacks blocked -> add the option(s) in the "
                      "owner's issue field settings on GitHub", lines)

    def test_e7_a_project_whose_folder_vanished_has_only_its_line_and_the_next_is_checked(self):
        self.config["projects"] = {"gone": {"project": "acme/gone", "path": str(self.root / "gone")},
                                   **self.config["projects"]}
        _, lines = self.run_doctor()
        self.assertEqual([line for line in lines if " gone: " in line],
                         [f"failing gone: registry: {self.root / 'gone'} has no .runwright/config.toml -> "
                          "fix [projects.gone] in ~/.runwright/config.toml"])
        self.assertIn("ok      orchard: ci secrets orchard-api: 1 secret(s) present", lines)

    def test_a_project_different_from_the_registered_one_fails_and_its_checks_are_skipped(self):
        self.config["projects"]["orchard"]["project"] = "acme/other"
        _, lines = self.run_doctor()
        found = [line for line in lines if " orchard: " in line]
        self.assertEqual(len(found), 1)
        self.assertIn(f"failing orchard: registry: {self.project_dir} holds {PROJECT}, not acme/other", found[0])

    def test_an_unreadable_toml_is_a_config_failure(self):
        (self.project_dir / ".runwright" / "config.toml").write_text("project =\n")
        _, lines = self.run_doctor()
        found = [line for line in lines if " orchard: " in line]
        self.assertEqual(len(found), 1)
        self.assertTrue(found[0].startswith("failing orchard: config: "), found[0])

    def test_empty_proof_invalid_workflow_and_missing_repo(self):
        folder = self.add_project("app", "acme/app", '[[repos]]\nname = "web"\npath = "/nowhere"\n', proof="")
        (folder / ".runwright" / "workflows").mkdir()
        (folder / ".runwright" / "workflows" / "bad.yaml").write_text("name: bad\n")
        _, lines = self.run_doctor()
        self.assertIn("warning app: config: [proof] command is empty -> set [proof] command in "
                      ".runwright/config.toml", lines)
        self.assertTrue(any(line.startswith("failing app: workflows: bad: ") for line in lines), lines)
        self.assertIn("failing app: repo web: /nowhere does not exist -> fix its path in .runwright/config.toml",
                      lines)
        self.assertFalse(any("app: ci secrets web" in line for line in lines))


    def test_a_repo_without_a_path_says_what_to_fix_and_only_once(self):
        self.add_project("app", "acme/app", '[[repos]]\nname = "web"\n')
        _, lines = self.run_doctor()
        self.assertEqual([line for line in lines if " app: " in line and " web: " in line],
                         ["failing app: repo web: no path -> fix its [[repos]] entry in .runwright/config.toml"])


class TrustTest(DoctorCase):
    def lines(self) -> list[str]:
        return [line for line in self.run_doctor()[1] if ": trust " in line]

    def test_c5_a_trusted_repository_is_ok(self):
        self.assertEqual(self.lines(), [f"ok      orchard: trust claude orchard-api: trusted ({self.api})"])

    def test_c5_an_untrusted_repository_fails_with_the_fix(self):
        self.sessions.untrusted = {str(self.api)}
        self.assertEqual(self.lines(), [f"failing orchard: trust claude orchard-api: claude does not trust {self.api} yet "
                                        "-> runwright trust --project orchard"])

    def test_c5_a_trust_runwright_cannot_read_is_not_a_problem(self):
        self.sessions.trusts = lambda cli, folder: "unknown"
        self.assertEqual(self.lines(),
                         ["ok      orchard: trust claude orchard-api: unknown (Runwright cannot read claude's trust)"])

    def test_a_repository_that_does_not_exist_is_only_said_once(self):
        self.api.joinpath(".github").rename(self.root / "moved")
        self.api.rmdir()
        self.assertEqual(self.lines(), [])


class RoleFilesTest(DoctorCase):
    """The structure of the role files: their names and the headings of the overrides, never their prose."""

    def project_role_file(self, name, text="mine\n"):
        return self.role_file(self.project_dir / ".runwright" / "roles", name, text)

    def machine_role_file(self, name, text="mine\n"):
        return self.role_file(self.home / "roles", name, text)

    def role_file(self, folder, name, text):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text)

    def role_lines(self, scope):
        _, lines = self.run_doctor()
        return [line for line in lines if f" {scope}: roles: " in line]

    def test_an_override_redefining_a_core_section_is_a_warning(self):
        self.project_role_file("reviewer.override.md", "## Finish\n\nSay it your way.\n")
        self.assertEqual(["warning orchard: roles: reviewer.override.md: an override cannot redefine the core section "
                          "'Finish' -> drop that section: the core always wins"], self.role_lines("orchard"))

    def test_an_override_with_only_its_own_headings_is_healthy(self):
        self.project_role_file("reviewer.override.md", "## My way\n\nRead twice.\n")
        self.assertEqual(["ok      orchard: roles: 1 role file(s)"], self.role_lines("orchard"))

    def test_the_heading_is_compared_without_case_and_not_inside_a_code_block(self):
        self.project_role_file("reviewer.override.md", "```\n## Decide\n```\n### FINISH\n")
        self.assertEqual(["warning orchard: roles: reviewer.override.md: an override cannot redefine the core section "
                          "'Finish' -> drop that section: the core always wins"], self.role_lines("orchard"))

    def test_the_prose_of_an_override_is_never_judged(self):
        self.project_role_file("developer.override.md", "## Pushing\n\nAlways push your branch.\n")
        self.assertEqual(["ok      orchard: roles: 1 role file(s)"], self.role_lines("orchard"))

    def test_an_unknown_suffix_is_a_warning(self):
        self.project_role_file("developer.replace.md")
        self.assertEqual(["warning orchard: roles: developer.replace.md: unknown suffix '.replace.md' -> name it "
                          "developer.override.md, developer.extend.md or developer.md"], self.role_lines("orchard"))

    def test_two_files_extending_the_same_role_are_to_be_merged(self):
        self.machine_role_file("developer.md")
        self.machine_role_file("developer.extend.md")
        self.assertEqual(["warning machine: roles: developer.md and developer.extend.md both extend developer -> merge "
                          "them into developer.extend.md"], self.role_lines("machine"))


class NamedRulesAndSkillsTest(DoctorCase):
    """What a role or an agent is named and cannot read (`named-rules-and-skills`, C3)."""

    def named_lines(self):
        checks, lines = self.run_doctor()
        self.assertFalse(doctor.has_failure(checks))
        return [line for line in lines if ": rules and skills: " in line and not line.startswith("ok ")]

    def test_c3_the_machine_says_once_what_its_config_names_and_cannot_read(self):
        (self.home / "config.toml").write_text('[roles.developer]\nrules = ["/nowhere/tddd"]\nskills = ["tdx"]\n'
                                               '[agents.first-mate]\nskills = ["watch"]\n')
        self.assertEqual(
            ["warning machine: rules and skills: developer: skill 'tdx' not found -> install it in a folder of "
             "[skills] paths, or give its path in skills in [roles.developer]",
             "warning machine: rules and skills: developer: rule '/nowhere/tddd' not found -> fix the path, or remove "
             "it from rules in [roles.developer]",
             "warning machine: rules and skills: first-mate: skill 'watch' not found -> install it in a folder of "
             "[skills] paths, or give its path in skills in [agents.first-mate]"], self.named_lines())

    def test_c3_a_project_says_what_its_own_config_names_and_cannot_read(self):
        with (self.project_dir / ".runwright" / "config.toml").open("a") as file:
            file.write('[roles.reviewer]\nrules = ["rules/ours"]\n')
        self.assertEqual(["warning orchard: rules and skills: reviewer: rule 'rules/ours' not found -> fix the path, "
                          "or remove it from rules in [roles.reviewer]"], self.named_lines())


class PhilosophyTest(DoctorCase):
    """The structure of a layer's philosophy: names, front matter, moments and cap, never the prose."""

    def project_text(self, name, content="mine\n"):
        self.text(self.project_dir / ".runwright" / "philosophy" / name, content)

    def machine_text(self, name, content="mine\n"):
        self.text(self.home / "philosophy" / name, content)

    def text(self, path, content):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)

    def meditation(self, name, when="[red]"):
        self.project_text(f"meditations/{name}.md", f"---\nline: A line.\nwhen: {when}\n---\nWhy.\n")

    def philosophy_lines(self, scope="orchard"):
        checks, lines = self.run_doctor()
        self.assertFalse(doctor.has_failure(checks))
        return [line for line in lines if f" {scope}: philosophy: " in line]

    def test_a_rule_without_an_id_in_its_name_is_a_warning(self):
        self.project_text("rules/red-test.md")
        self.assertEqual(["warning orchard: philosophy: rules/red-test.md: a rule with no id in its file name -> name "
                          "it R-<kebab-case>.md, e.g. R-red-test.md"], self.philosophy_lines())

    def test_an_unknown_moment_is_a_warning(self):
        self.meditation("patience", "[later]")
        self.assertEqual(["warning orchard: philosophy: meditations/patience.md: unknown moment 'later' -> use one of: "
                          "start, scope, ask, blocked, red, report"], self.philosophy_lines())

    def test_a_meditation_without_a_line_is_a_warning(self):
        self.project_text("meditations/patience.md", "---\nwhen: [red]\n---\nWhy.\n")
        self.assertEqual(["warning orchard: philosophy: meditations/patience.md: a meditation with no line -> add "
                          "'line: <one sentence>' to its front matter"], self.philosophy_lines())

    def test_an_off_file_needs_no_line(self):
        self.project_text("meditations/amor-fati.md", "---\noff: true\n---\n")
        self.assertEqual(["ok      orchard: philosophy: 0 rule(s), 1 meditation(s)"], self.philosophy_lines())

    def test_more_meditations_in_force_than_the_cap_is_a_warning(self):
        for number in range(4):  # 9 meditations of the plugin, 4 of the project
            self.meditation(f"mine-{number}")
        self.assertEqual(["warning orchard: philosophy: meditations/: 13 meditations in effect, the cap is 12 -> "
                          "remove one, or turn one off with a file of the same name holding 'off: true'"],
                         self.philosophy_lines())

    def test_the_cap_is_counted_after_the_merge_without_the_off_ones(self):
        for number in range(4):
            self.meditation(f"mine-{number}")
        self.project_text("meditations/amor-fati.md", "---\noff: true\n---\n")
        self.assertEqual(["ok      orchard: philosophy: 0 rule(s), 5 meditation(s)"], self.philosophy_lines())

    def test_a_malformed_front_matter_is_a_warning(self):
        self.project_text("values.md", "---\nnever closed\n")
        self.assertEqual(["warning orchard: philosophy: values.md: malformed front matter -> close the block with '---' "
                          "and write each of its lines as 'key: value'"], self.philosophy_lines())

    def test_the_machine_layer_is_checked_under_the_machine(self):
        self.machine_text("rules/red-test.md")
        self.assertEqual(["warning machine: philosophy: rules/red-test.md: a rule with no id in its file name -> name "
                          "it R-<kebab-case>.md, e.g. R-red-test.md"], self.philosophy_lines("machine"))
        self.assertEqual(["ok      orchard: philosophy: none of its own, inherits the machine's"],
                         self.philosophy_lines())

    def test_a_layer_without_text_says_it_inherits_from_the_plugin(self):
        for scope in ("machine", "orchard"):
            with self.subTest(scope=scope):
                self.assertEqual([f"ok      {scope}: philosophy: none of its own, inherits the plugin's"],
                                 self.philosophy_lines(scope))

    def test_a_layer_with_only_values_counts_neither_a_rule_nor_a_meditation_too_many(self):
        self.machine_text("values.md", "Readability first.\n")
        self.assertEqual(["ok      machine: philosophy: values, 0 rule(s), 0 meditation(s)"],
                         self.philosophy_lines("machine"))

    def test_a_healthy_layer_is_ok(self):
        self.project_text("values.md", "Readability first.\n")
        self.project_text("rules/R-red-test.md", "Anything at all, never judged.\n")
        self.meditation("patience")
        self.assertEqual(["ok      orchard: philosophy: values, 1 rule(s), 1 meditation(s)"], self.philosophy_lines())


class UnlistedSetTest(DoctorCase):
    """An `AGENTS.md` naming a set that `[philosophy] sets` lacks: its rules do not apply."""

    def agents_md(self, content):
        (self.api / "AGENTS.md").write_text(content)

    def lists(self, written):
        with (self.project_dir / ".runwright" / "config.toml").open("a") as config:
            config.write(f"[philosophy]\nsets = {written}\n")

    def warning(self, name):
        return (f"warning orchard: philosophy: AGENTS.md names '{name}' but [philosophy] sets lacks it -> "
                f'add "{name}" to [philosophy] sets in .runwright/config.toml')

    def philosophy_lines(self):
        _, lines = self.run_doctor()
        return [line for line in lines if " orchard: philosophy: " in line]

    def test_a_named_and_unlisted_set_is_a_warning(self):
        self.agents_md("We do TDD.\n")
        self.lists('["clean-code"]')
        self.assertEqual([self.warning("tdd")], self.philosophy_lines())

    def test_a_named_and_listed_set_is_not_one(self):
        self.agents_md("We do TDD.\n")
        self.lists('["tdd"]')
        self.assertEqual(["ok      orchard: philosophy: none of its own, inherits the plugin's"],
                         self.philosophy_lines())

    def test_clean_code_in_prose_counts_but_not_a_file_name(self):
        self.agents_md("Write clean code; see test_tdd.py and docs/ux-notes.md.\n")
        self.lists("[]")
        self.assertEqual([self.warning("clean-code")], self.philosophy_lines())


class NoTmuxTest(DoctorCase):
    def test_e10_without_tmux_each_check_that_needs_it_is_a_failure_and_never_a_traceback(self):
        def missing(*_, **__):
            raise SessionsUnavailable("tmux was not found on PATH: install tmux")

        self.sessions.terminal_alive = missing
        real = doctor._probe

        def run(args, **_):
            if args[0] == "tmux":
                raise FileNotFoundError(args[0])
            return mock.Mock(returncode=0, stdout=self.versions[args[0]], stderr="")

        with mock.patch("runwright.doctor.subprocess.run", side_effect=run):
            self.probe = real
            _, lines = self.run_doctor()
        self.assertIn(f"failing machine: tool tmux: not on PATH -> {INSTALL_TMUX}", lines)
        for name in ("terminal first-mate", "terminal monitor", "terminal dashboard"):
            self.assertIn(f"failing machine: {name}: tmux was not found on PATH: install tmux", lines)
        self.assertIn("ok      machine: mailbox first-mate: readable", lines)


class GitHubDownTest(DoctorCase):
    def test_e11_an_unreachable_github_is_only_a_warning(self):
        def down(project):
            raise RuntimeError("error connecting to api.github.com")

        self.host.issue_field_options = self.host.secret_names = down
        checks, lines = self.run_doctor()
        for name in ("queue field Runwright Status", "ci secrets orchard-api"):
            self.assertIn(f"warning orchard: {name}: could not check: error connecting to api.github.com", lines)
        self.assertFalse(doctor.has_failure(checks))


class CapacityTest(DoctorCase):
    def lines(self, text: str) -> list[str]:
        file = self.project_dir / ".runwright" / "config.toml"
        file.write_text(file.read_text() + text)
        _, lines = self.run_doctor()
        return [line for line in lines if ": capacity: " in line]

    def test_healthy_lanes_are_said_per_family(self):
        self.assertEqual(["ok      orchard: capacity: building 2/10, shaping 2/10"], self.lines(""))

    def test_above_the_machine_cap_fails(self):
        self.assertEqual(["failing orchard: capacity: capacity.building.lanes is 11 (project), above "
                          "capacity.building.machine_lanes 10 -> fix .runwright/config.toml"],
                         self.lines("[capacity.building]\nlanes = 11\n"))

    def test_half_the_machine_is_a_warning(self):
        self.assertEqual(["warning orchard: capacity: capacity.shaping.lanes is 5 (project), 50% of "
                          "capacity.shaping.machine_lanes 10: one project can take half the machine -> lower "
                          "capacity.shaping.lanes or raise machine_lanes in ~/.runwright/config.toml"],
                         self.lines("[capacity.shaping]\nlanes = 5\n"))

    def test_machine_lanes_in_a_project_fails(self):
        (line,) = self.lines("[capacity.shaping]\nmachine_lanes = 20\n")
        self.assertTrue(line.startswith("failing orchard: capacity: capacity.shaping.machine_lanes is set in the "
                                        "project config"), line)


class MachineWorkflowsTest(DoctorCase):
    def put(self, name, text, folder=None):
        folder = folder or self.home / "workflows"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{name}.yaml").write_text(text)

    def lines(self, scope):
        return [line for line in self.run_doctor()[1] if f" {scope}: workflows: " in line]

    def test_c5_without_a_folder_there_is_no_check_and_nothing_is_created(self):
        self.assertEqual([], self.lines("machine"))
        self.assertFalse((self.home / "workflows").exists())

    def test_c3_valid_machine_workflows_are_ok(self):
        self.put("review-only", (ROOT / "workflows" / "quick.yaml").read_text().replace("name: quick", "name: review-only"))
        self.assertEqual(["ok      machine: workflows: 1 valid"], self.lines("machine"))

    def test_c3_an_invalid_machine_workflow_says_its_file(self):
        self.put("bad", "name: bad\n")
        (line,) = self.lines("machine")
        self.assertTrue(line.startswith("failing machine: workflows: bad: "), line)
        self.assertTrue(line.endswith(f"-> fix ~/{self.home.name}/workflows/bad.yaml"), line)

    def test_c4_a_machine_workflow_does_not_use_a_project_action(self):
        """`reindex` is only declared by `orchard`: the machine refuses it and says where to put it."""
        file = self.project_dir / ".runwright" / "config.toml"
        file.write_text(file.read_text() + '[actions.reindex]\nrun = "echo"\n')
        self.put("shared", "name: shared\nfamily: building\ninput: issue\nstart: index\nnodes:\n  index:\n"
                           "    action: reindex\n    on:\n      ok: done\n")
        (line,) = self.lines("machine")
        self.assertEqual("failing machine: workflows: shared: line 7: unknown action 'reindex' in node 'index' -> "
                         "move it to the project's .runwright/workflows/ or declare the action in "
                         "~/.runwright/config.toml", line)

    def test_the_project_only_checks_its_own_workflows(self):
        self.put("bad", "name: bad\n")  # an invalid file of the machine is not the project's
        self.assertEqual(["ok      orchard: workflows: no project workflow"], self.lines("orchard"))
        self.put("mine", (ROOT / "workflows" / "quick.yaml").read_text().replace("name: quick", "name: mine"),
                 self.project_dir / ".runwright" / "workflows")
        self.assertEqual(["ok      orchard: workflows: 1 valid"], self.lines("orchard"))


class TriggersTest(DoctorCase):
    def lines(self, text: str, alias: str = "orchard") -> list[str]:
        file = self.project_dir / ".runwright" / "config.toml"
        file.write_text(file.read_text() + text)
        _, lines = self.run_doctor()
        return [line for line in lines if f"{alias}: triggers: " in line]

    def test_c4_a_healthy_table_is_ok(self):
        self.assertEqual(["ok      orchard: triggers: 11 cells"], self.lines(""))

    def test_c1_a_machine_workflow_is_not_unknown(self):
        (self.home / "workflows").mkdir(parents=True)
        (self.home / "workflows" / "review-only.yaml").write_text("name: review-only\n")
        self.assertEqual(["ok      orchard: triggers: 12 cells"], self.lines('[triggers]\n"ready.Task.small" = "review-only"\n'))

    def test_c4_an_unknown_workflow_fails(self):
        self.assertEqual(['failing orchard: triggers: unknown workflow \'biuld\' in [triggers] "ready.Task.large" (project) '
                          '-> fix .runwright/config.toml'], self.lines('[triggers]\n"ready.Task.large" = "biuld"\n'))

    def test_c1_a_cell_on_an_internal_status_fails(self):
        self.assertEqual(['failing orchard: triggers: [triggers] "qualified.Opportunity" (project): \'qualified\' is an internal '
                          "status, set by the runs; only director statuses trigger (proposed, ready, rework) "
                          "-> fix .runwright/config.toml"], self.lines('[triggers]\n"qualified.Opportunity" = "shape"\n'))

    def test_c4_a_broken_project_does_not_prevent_checking_the_next(self):
        other = self.add_project("other", "acme/other")
        self.project_dir.joinpath(".runwright", "config.toml").write_text(
            'project = "acme/orchard"\n[launch.by_size]\nsmall = "quick"\n')
        _, lines = self.run_doctor()
        self.assertTrue(any(line.startswith("failing orchard: triggers: [launch.by_type] and [launch.by_size] are replaced")
                            for line in lines), lines)
        self.assertIn("ok      other: triggers: 11 cells", lines)


class DirectorStatusesTest(DoctorCase):
    WARNING_LINE = ("warning orchard: director statuses: status 'to-spike' is in [queue] director but not an option of "
                    "the field 'Runwright Status': add it in the field's settings")

    def lines(self, text: str) -> list[str]:
        file = self.project_dir / ".runwright" / "config.toml"
        file.write_text(file.read_text() + text)
        _, lines = self.run_doctor()
        return [line for line in lines if "orchard: director statuses" in line]

    def test_c2_a_director_status_missing_from_the_field_is_a_warning(self):
        self.assertEqual([self.WARNING_LINE], self.lines('[queue]\ndirector = ["to-spike"]\n'))

    def test_c2_with_the_field_option_there_is_no_extra_line(self):
        self.host.issue_fields[PROJECT]["Runwright Status"].append("to-spike")
        self.assertEqual([], self.lines('[queue]\ndirector = ["to-spike"]\n'))

    def test_c4_without_the_rework_option_the_plugin_warns_exactly(self):
        self.host.issue_fields[PROJECT]["Runwright Status"].remove("rework")
        self.assertEqual(["warning orchard: director statuses: status 'rework' is in [queue] director but not an option "
                          "of the field 'Runwright Status': add it in the field's settings"], self.lines(""))

    def test_c2_without_an_added_status_there_is_no_line(self):
        self.assertEqual([], self.lines(""))


class BranchesTest(DoctorCase):
    def test_c5_an_invalid_prefix_fails_with_the_key_the_value_and_the_layer(self):
        file = self.project_dir / ".runwright" / "config.toml"
        file.write_text(file.read_text() + '[branches]\nBug = "my fix"\n')
        checks, lines = self.run_doctor()
        self.assertIn('failing orchard: branches: invalid branch prefix "my fix" for branches.Bug (project): '
                      "use letters, digits, '.', '_', '-' or an inner '/' -> fix [branches] in that layer's config", lines)
        self.assertTrue(doctor.has_failure(checks))


if __name__ == "__main__":
    unittest.main()
