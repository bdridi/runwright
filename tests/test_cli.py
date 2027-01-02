"""Tests of the CLI: `main([...])` with injected ports, or with `RUNWRIGHT_FAKE=1`."""

import argparse
import contextlib
import gc
import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import tomllib
import unittest
import warnings
from dataclasses import asdict
from pathlib import Path
from unittest import mock

from runwright import bridge, cli, launch as launching, monitor
from runwright.adapters.sqlite_store import SqliteStore
from runwright.config import plugin_root
from runwright.dashboard import server
from runwright.engine import Run, RunState
from runwright.launch import launch
from runwright.workspace import open_workspace
from runwright.ports.sessions import SessionsUnavailable
from runwright.terminal_window import Opened, TerminalWindows
from tests import PLUGIN
from tests.no_real_window import NO_SCREEN
from tests.test_launch import ORDERS, PROJECT, make_ports
from tests.test_tmux_adapter import FakeTmux


class _ReleasesAnOpenDatabase:
    """An empty env that holds the only reference to an open connection, drops it as soon as it is read and makes the
    garbage collector run at that precise instant (only it finalises a SQLite connection): a forgotten database,
    collected at the wrong time."""

    def __init__(self, connection):
        self._connection = connection

    def keys(self):
        self._connection = None
        gc.collect()
        return []

    def __getitem__(self, key):
        raise KeyError(key)

    def __bool__(self):
        return True


class HelpTest(unittest.TestCase):
    def test_c3_the_help_describes_runwright_in_tmux_and_never_names_orca(self):
        shown = io.StringIO()
        with contextlib.redirect_stdout(shown), self.assertRaises(SystemExit) as ended:
            cli.main(["--help"])
        self.assertEqual(0, ended.exception.code)
        self.assertIn("tmux", shown.getvalue())
        self.assertNotIn("orca", shown.getvalue().lower())


class WorkerModeTest(unittest.TestCase):
    """The permission mode a real worker starts with, through the real assembly and a `tmux` in memory."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home, self.project = Path(folder.name, "home"), Path(folder.name, "orchard")
        self.write(self.home / "config.toml", f'[projects.orchard]\nproject = "{PROJECT}"\npath = "{self.project}"\n')
        self.write(self.project / ".runwright/config.toml", f'project = "{PROJECT}"\n[workers]\npermission_mode = "plan"\n')
        environ = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": str(self.home), "RUNWRIGHT_DB": str(self.home / "r.db")})
        environ.start()
        self.addCleanup(environ.stop)
        os.environ.pop("RUNWRIGHT_FAKE", None)

    def write(self, path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def command_of_a_worker(self, ports) -> str:
        self.addCleanup(ports.store.close)
        tmux = FakeTmux()
        with mock.patch.multiple(ports.sessions, _run=tmux, _sleep=lambda seconds: None):
            ports.sessions.start_worker("run:r1", "developer", "Go.", str(self.project), "claude", "")
        return tmux.named("new-window")[-1][-1]

    def test_the_mode_of_the_project_reaches_its_workers(self):
        self.assertIn("--permission-mode plan ", self.command_of_a_worker(cli.wire(str(self.project))[0]))

    def test_without_a_setting_of_its_own_a_project_gets_the_default_mode(self):
        self.assertIn("--permission-mode bypassPermissions ", self.command_of_a_worker(cli.wire(str(self.home))[0]))

    def test_a_run_played_from_another_folder_takes_the_mode_of_its_own_project(self):
        store = SqliteStore(str(self.home / "r.db"))
        store.save_run(asdict(RunState(id="r1", workflow="quick", family="building", project=PROJECT, issue=7)))
        store.close()
        args = argparse.Namespace(project_dir=str(self.home), run_id="r1")
        self.assertIn("--permission-mode plan ", self.command_of_a_worker(cli._wire_for_run(args, cli.wire)[0]))


class ClosedSessions:
    """The tmux server is down: every call to the sessions raises."""

    def __getattr__(self, name):
        raise RuntimeError("tmux is down")


class CliCase(unittest.TestCase):
    def setUp(self):
        self.ports, self.config = make_ports()
        self.addCleanup(self.ports.store.close)
        self.ports.code_host.add_issue(PROJECT, 42, "Fix it")
        home = tempfile.TemporaryDirectory()  # never the registry nor the ~/.local/bin of the real machine
        self.addCleanup(home.cleanup)
        self.home = home.name
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": home.name, "HOME": home.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("RUNWRIGHT_WORKER", None)  # set when a worker runs the suite: it would be refused a launch
        tools = mock.patch("runwright.doctor.subprocess")  # doctor, setup and upgrade: never the real tools
        tools.start().run.return_value = mock.Mock(returncode=0, stdout="Python 3.15.2\n", stderr="")
        self.addCleanup(tools.stop)
        self.on_a_machine(NO_SCREEN)

    def on_a_machine(self, windows) -> None:
        patcher = mock.patch("runwright.terminal_window.this_machine", return_value=windows)
        patcher.start()
        self.addCleanup(patcher.stop)

    def call(self, *argv, env=None):
        out, err = io.StringIO(), io.StringIO()
        # filtered before the redirection: the garbage collector may run at any time on a database another test
        # left open, and its warning is not an output of the CLI
        with warnings.catch_warnings(action="ignore", category=ResourceWarning), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
                mock.patch.dict(os.environ, env or {}), mock.patch("runwright.actions._run", return_value=(0, "")):
            code = cli.main(list(argv), wiring=lambda _dir: (self.ports, self.config))
        return code, out.getvalue(), err.getvalue()

    def close_wired_stores(self):
        """`cli.wire` opens its database and does not close it (the process stops afterwards): the test closes its
        own."""
        def opened(path):
            store = SqliteStore(path)
            self.addCleanup(store.close)
            return store

        patcher = mock.patch.object(cli, "SqliteStore", opened)
        patcher.start()
        self.addCleanup(patcher.stop)

    def launched(self):
        return launch(self.ports, self.config, "quick", PROJECT, issue=42)


class PublishTrustTest(CliCase):
    def setUp(self):
        super().setUp()
        for name in ("RUNWRIGHT_CALLER", "RUNWRIGHT_WORKER"):  # set when an agent runs the suite
            os.environ.pop(name, None)
        self.config.update(project=PROJECT, repos=[{"name": "app", "path": "/repo"}])
        with mock.patch("runwright.actions._run", return_value=(0, "")):
            self.run_id = open_workspace(self.ports, self.config, "Let users sign in").id
        drafts = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        json.dump([{"key": "a", "title": "Sign in", "body": "Sign in."}], drafts)
        drafts.close()
        self.addCleanup(os.unlink, drafts.name)
        self.drafts = drafts.name

    def publish(self, level, env=None):
        return self.call("publish", self.run_id, "--drafts", self.drafts, "--trust", level, env=env)

    def published_trust(self):
        issue = self.ports.code_host.find_issue_by_title(PROJECT, "Sign in")
        return issue and issue.fields.get("Runwright Trust")

    def test_c1_the_director_publishes_in_a_looser_level(self):
        code, _, err = self.publish("full")
        self.assertEqual((0, "", "full"), (code, err, self.published_trust()))

    def test_c3_an_agent_cannot_loosen(self):
        for variable, value in (("RUNWRIGHT_CALLER", "first-mate"), ("RUNWRIGHT_WORKER", "tmux:0000aaaa")):
            with self.subTest(variable):
                code, _, err = self.publish("full", env={variable: value})
                self.assertEqual((1, None), (code, self.published_trust()))
                self.assertIn("is looser than the project's default 'review'", err)

    def test_c3_an_agent_can_tighten(self):
        code, _, err = self.publish("supervised", env={"RUNWRIGHT_CALLER": "first-mate"})
        self.assertEqual((0, "", "supervised"), (code, err, self.published_trust()))


class CliTest(CliCase):
    def test_file_issue_without_observation_files_an_ordinary_issue(self):
        code, out, _ = self.call("file-issue", "--project", PROJECT, "--type", "Opportunity", "--title", "Dark mode",
                                 "--body", "I want it dark.", "--size", "large", "--status", "ready", "--milestone", "v1")
        self.assertEqual(code, 0, out)
        issue = self.ports.code_host.find_issue_by_title(PROJECT, "Dark mode")
        self.assertEqual((issue.type, issue.milestone, issue.fields["Runwright Size"], issue.fields["Runwright Status"]),
                         ("Opportunity", "v1", "large", "ready"))

    def test_file_issue_takes_repeatable_labels_and_refuses_them_on_a_defect(self):
        code, out, _ = self.call("file-issue", "--project", PROJECT, "--type", "Need", "--title", "N",
                                 "--label", "journey:x", "--label", "capability:y")
        self.assertEqual(code, 0, out)
        issue = self.ports.code_host.find_issue_by_title(PROJECT, "N")
        self.assertEqual(issue.labels, ["journey:x", "capability:y", "filed-by:first-mate"])
        path = os.path.join(self.home, "o.md")
        with open(path, "w") as file:
            file.write("seen")
        code, _, err = self.call("file-issue", "--project", PROJECT, "--type", "Bug", "--title", "t", "--label", "a",
                                 "--observation-file", path, "--recommendation-file", path)
        self.assertEqual((code, err), (1, "error: a defect (--observation-file) does not take --label\n"))

    def test_file_issue_refuses_the_removed_capability_type(self):
        with self.assertRaises(SystemExit) as refused:
            self.call("file-issue", "--project", PROJECT, "--type", "Capability", "--title", "t")
        self.assertEqual(refused.exception.code, 2)

    def test_file_issue_refuses_a_run_without_observation(self):
        code, _, err = self.call("file-issue", "--project", PROJECT, "--type", "Task", "--title", "t", "--run", "x")
        self.assertEqual((code, err), (1, "error: a plain issue (no --observation-file) does not take --run\n"))

    def test_file_issue_refuses_a_defect_of_another_type(self):
        path = os.path.join(self.home, "o.md")
        with open(path, "w") as file:
            file.write("seen")
        code, _, err = self.call("file-issue", "--project", PROJECT, "--type", "Feature", "--title", "t",
                                 "--observation-file", path, "--recommendation-file", path)
        self.assertEqual(code, 1)
        self.assertIn("unknown type 'Feature'", err)

    def test_launch_prints_the_run_id(self):
        code, out, _ = self.call("launch", "quick", "--project", PROJECT, "--issue", "42")
        self.assertEqual(code, 0)
        self.assertIn("Launched run quick-42-", out)

    def test_launch_shape_takes_several_issues(self):
        for number in (120, 123):
            self.ports.code_host.add_issue(PROJECT, number, f"Idea {number}", type="Idea")
        code, out, _ = self.call("launch", "shape", "--project", PROJECT, "--issue", "120", "123")
        self.assertEqual(code, 0)
        self.assertIn("Launched run shape-120-", out)

    def test_launch_refuses_in_english_with_code_1(self):
        code, _, err = self.call("launch", "quick", "--project", PROJECT)
        self.assertEqual(code, 1)
        self.assertIn("refused:", err)

    def test_config_effective_prints_each_key_and_its_layer(self):
        code, out, _ = self.call("config", "--effective", "--project", PROJECT, "--project-dir", self.home)
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith(f"Config of {PROJECT} ("), out)
        self.assertRegex(out, r"\ncapacity\.building\.lanes +2 +plugin\n")

    def test_config_issue_without_project_is_an_error(self):
        code, _, err = self.call("config", "--effective", "--issue", "5")
        self.assertEqual((1, "error: --issue needs --project\n"), (code, err))

    def test_config_issue_with_an_unreadable_block_is_an_error(self):
        self.ports.code_host.add_issue(PROJECT, 43, "Broken", body="```toml # runwright\nworkflow =\n```", fields={"Runwright Status": "ready"})
        code, _, err = self.call("config", "--effective", "--project", PROJECT, "--issue", "43")
        self.assertEqual(code, 1)
        self.assertTrue(err.startswith("error: unreadable ```toml # runwright block: "), err)

    def test_config_issue_not_found_is_an_error(self):
        code, _, err = self.call("config", "--effective", "--project", PROJECT, "--issue", "999")
        self.assertEqual(code, 1)
        self.assertTrue(err.startswith(f"error: cannot read {PROJECT}#999: "), err)

    def test_config_issue_with_an_unknown_workflow_shows_it_then_refuses(self):
        self.ports.code_host.add_issue(PROJECT, 43, "Odd", body='```toml # runwright\nworkflow = "nope"\n```', fields={"Runwright Status": "ready"})
        code, out, err = self.call("config", "--effective", "--project", PROJECT, "--issue", "43")
        self.assertEqual(code, 1)
        self.assertIn("workflow  nope  (issue block workflow)", out)
        self.assertTrue(err.startswith("error: unknown workflow 'nope'"), err)

    def test_config_issue_prints_the_launch_after_the_config(self):
        code, out, _ = self.call("config", "--effective", "--project", PROJECT, "--issue", "42")
        self.assertEqual(code, 0)
        self.assertLess(out.index("capacity.building.lanes"), out.index(f"Launch of {PROJECT}#42"))

    def test_report_sends_to_the_run_with_the_worker_identity(self):
        run_id = self.launched()
        data = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        json.dump({"drafts": []}, data)
        data.close()
        self.addCleanup(os.unlink, data.name)
        code, _, _ = self.call("report", "--run", run_id, "--unit", "u:1", "--result", "done", "--summary", "ok",
                               "--data-file", data.name, env={"RUNWRIGHT_WORKER": "w9"})
        sent = self.ports.mail.messages_to(f"run:{run_id}", "report")[0]
        self.assertEqual((code, sent.sender, sent.body["data"]), (0, "w9", {"drafts": []}))

    def report_choices(self, run_id: str, *listed: dict, unit: str = "u:1", worker: str = "w9") -> tuple:
        data = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        json.dump({"choices": list(listed)}, data)
        data.close()
        self.addCleanup(os.unlink, data.name)
        return self.call("report", "--run", run_id, "--unit", unit, "--result", "done", "--summary", "ok",
                         "--data-file", data.name, env={"RUNWRIGHT_WORKER": worker})

    def test_c2_report_sends_the_checked_choices(self):
        """@product-decides-by-trust-C2"""
        run_id = self.launched()
        erase = {"question": "Erase them?", "choice": "yes", "reason": "asked", "refused": "keep", "spec": "issue",
                 "by": "product", "irreversible": "stored-data", "effect": "the accounts"}
        self.assertEqual(0, self.report_choices(run_id, erase)[0])
        [sent] = self.ports.mail.messages_to(f"run:{run_id}", "report")
        self.assertEqual({"merge": "ask"}, sent.body["data"]["gates"])

    def test_c1_report_checks_the_found_holds(self):
        """@one-list-for-every-role-C1"""
        run_id = self.launched()
        found = {"irreversible": "stored-data", "effect": "the accounts", "by": "reviewer"}
        data = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        json.dump({"holds": [found]}, data)
        data.close()
        self.addCleanup(os.unlink, data.name)
        self.assertEqual(0, self.call("report", "--run", run_id, "--unit", "u:1", "--result", "approved",
                                      "--summary", "ok", "--data-file", data.name,
                                      env={"RUNWRIGHT_WORKER": "w9"})[0])
        [sent] = self.ports.mail.messages_to(f"run:{run_id}", "report")
        self.assertEqual({"merge": "ask"}, sent.body["data"]["gates"])

    def test_c1_a_relayed_or_consulted_role_signs_its_own_choice_only(self):
        """@architect-decides-by-trust-C1"""
        run_id = self.launched()
        self.ports.store.append(run_id, "worker_started", "code", {"worker": "w2", "role": "architect", "repo": None})
        amended = {"question": "A table per owner?", "choice": "yes", "reason": "asked", "refused": "one",
                   "spec": "docs/adr/0004.md", "by": "architect"}
        for unit in ("u:1:relay", "u:1:consult"):
            with self.subTest(unit):
                self.assertEqual(0, self.report_choices(run_id, amended, unit=unit, worker="w2")[0])
                code, _, err = self.report_choices(run_id, {**amended, "by": "product"}, unit=unit, worker="w2")
                self.assertEqual(1, code)
                self.assertIn("you report as architect", err)
        self.assertEqual(2, len(self.ports.mail.messages_to(f"run:{run_id}", "report")))

    def test_a_refused_report_sends_nothing(self):
        run_id = self.launched()
        code, _, err = self.report_choices(run_id, {"question": "Erase them?"})
        self.assertEqual(1, code)
        self.assertIn("`choice` must be a non-empty string", err)
        self.assertEqual([], self.ports.mail.messages_to(f"run:{run_id}", "report"))

    def test_the_choices_of_a_shaping_are_not_checked(self):
        run_id = launch(self.ports, self.config, "shape", PROJECT, request="An idea")
        self.assertEqual(0, self.report_choices(run_id, {"question": "?"})[0])

    def test_report_without_identity_signs_worker_unknown(self):
        run_id = self.launched()
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("RUNWRIGHT_WORKER", None)
            self.call("report", "--run", run_id, "--unit", "u:1", "--result", "done", "--summary", "ok")
        self.assertEqual(self.ports.mail.messages_to(f"run:{run_id}")[0].sender, "worker:unknown")

    def test_report_of_an_unknown_run_is_an_error(self):
        code, _, err = self.call("report", "--run", "ghost", "--unit", "u:1", "--result", "done", "--summary", "x")
        self.assertEqual(code, 1)
        self.assertIn("unknown run", err)

    def test_report_and_ask_send_back_the_unit_key(self):
        run_id = self.launched()
        self.call("report", "--run", run_id, "--unit", "u:1", "--result", "done", "--summary", "ok")
        self.call("ask", "--run", run_id, "--unit", "u:1", "--to", "owner", "?")
        mail = self.ports.mail
        self.assertEqual(mail.messages_to(f"run:{run_id}", "report")[0].body["unit"], "u:1")
        self.assertEqual(mail.messages_to(f"run:{run_id}", "question")[0].body["unit"], "u:1")

    def test_ask_prints_the_answer(self):
        run_id = self.launched()
        self.ports.mail.answers_to_ask.append("use sqlite")
        code, out, _ = self.call("ask", "--run", run_id, "--unit", "u:1", "--to", "architect", "which db?")
        self.assertEqual((code, out.strip()), (0, "use sqlite"))

    def test_ask_without_an_answer_says_so_and_exits_with_1(self):
        run_id = self.launched()
        code, out, _ = self.call("ask", "--run", run_id, "--unit", "u:1", "--to", "architect", "which db?")
        self.assertEqual(code, 1)
        ask_id = self.ports.mail.messages_to(f"run:{run_id}", "question")[0].body["ask_id"]
        self.assertEqual(out, f"No answer yet: question {ask_id} (sent to architect) is pending. Run the same command "
                              "again to keep waiting: do not guess, do not reword it, do not report blocked.\n")

    def test_one_ask_waits_less_than_the_ten_minutes_of_a_worker_command(self):
        self.close_wired_stores()
        with tempfile.TemporaryDirectory() as home, \
                mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": home, "RUNWRIGHT_DB": f"{home}/runwright.db"}), \
                mock.patch.object(cli, "SqliteMail") as mail:
            os.environ.pop("RUNWRIGHT_FAKE", None)  # `patch.dict` puts it back on exit
            cli.wire(home)
        mail.assert_called_once_with(f"{home}/mail.db", ask_timeout=540)

    def test_monitor_plays_one_loop(self):
        self.config["monitor"] = {"interval_seconds": 0}
        loops = iter([True, False])
        with mock.patch.object(cli, "_monitor_keep_going", lambda: next(loops)), \
                mock.patch("runwright.doctor.doctor", return_value=[]):  # its probe must not probe the machine
            code, _, _ = self.call("monitor")
        self.assertEqual(code, 0)
        self.assertEqual([a["name"] for a in self.ports.store.agents()], ["monitor"])

    def test_dashboard_serves_the_database_on_the_requested_port(self):
        with mock.patch("runwright.dashboard.server.serve") as serve:
            code, _, _ = self.call("dashboard", "--port", "7911")
        self.assertEqual(code, 0)
        self.assertEqual(serve.call_args.args[1], 7911)

    def test_dashboard_migrates_the_database_before_serving_it(self):
        columns = []

        def read(db_path, *_, **__):
            with contextlib.closing(sqlite3.connect(db_path)) as base:
                columns.extend(row[1] for row in base.execute("PRAGMA table_info(runs)"))

        with mock.patch("runwright.dashboard.server.serve", read):
            self.call("dashboard", env={"RUNWRIGHT_DB": str(Path(self.home) / "base.db")})
        self.assertIn("title", columns)

    def test_dashboard_gives_the_server_the_captain_charter_read_in_its_project_config(self):
        folder = Path(self.home) / "shop"
        (folder / ".runwright").mkdir(parents=True)
        (folder / ".runwright" / "config.toml").write_text('[charters.captain]\nnever = ["deploy on a Friday"]\n')
        Path(self.home, "config.toml").write_text(f'[projects.shop]\nproject = "me/shop"\npath = "{folder}"\n')
        with mock.patch("runwright.dashboard.server.serve") as serve:
            self.call("dashboard")
        never = serve.call_args.args[-1]
        self.assertEqual(never("me/shop", {"charter": ["push"]}), ["deploy on a Friday", "push"])

    def test_dashboard_gives_the_server_the_waiting_queue_file(self):
        with mock.patch("runwright.dashboard.server.serve") as serve:
            self.call("dashboard")
        self.assertEqual("waiting.json", serve.call_args.kwargs["waiting_path"].name)

    def test_dashboard_gives_the_server_the_shipyard_reads(self):
        with mock.patch("runwright.dashboard.server.serve") as serve:
            self.call("dashboard")
        shipyard = serve.call_args.kwargs["shipyard"]
        self.assertEqual({"workflows", "workflow", "blocks", "commands", "check", "save", "delete"}, set(shipyard))
        self.assertTrue(shipyard["workflows"](None)["workflows"])
        self.assertEqual(16, len(shipyard["blocks"](None)["actions"]))
        self.assertEqual((7, 19), tuple(len(shipyard["commands"](None)[kind]) for kind in ("slash", "terminal")))

    def test_the_shipyard_save_translates_the_refusal_with_its_runs(self):
        save = cli._shipyard_write(cli.shipyard.save, self.home, lambda _dir: (self.ports, self.config), server.Refused)
        body = {"project": None, "layer": "plugin", "name": "build", "text": "", "mode": "new"}
        with self.assertRaisesRegex(server.Refused, "only a machine or project workflow can be written"):
            save(body)
        refusal = cli.shipyard.Refused("2 live runs use x", [{"id": "r1"}])
        refusing = cli._shipyard_write(mock.Mock(side_effect=refusal), self.home,
                                       lambda _dir: (self.ports, self.config), server.Refused)
        with self.assertRaises(server.Refused) as raised:
            refusing(body)
        self.assertEqual([{"id": "r1"}], raised.exception.runs)

    def test_ask_sends_a_question_with_its_ask_id(self):
        run_id = self.launched()
        code, _, _ = self.call("ask", "--run", run_id, "--unit", "u:1", "--to", "architect", "how?")
        self.assertEqual(code, 1)
        body = self.ports.mail.messages_to(f"run:{run_id}", "question")[0].body
        self.assertEqual((code, body["to"], body["question"]), (1, "architect", "how?"))
        self.assertTrue(body["ask_id"])

    def test_ask_refuses_an_unknown_recipient(self):
        run_id = self.launched()
        self.assertEqual(self.call("ask", "--run", run_id, "--unit", "u:1", "--to", "wizard", "?")[0], 1)

    def test_remedy_sends_a_valid_remedy(self):
        run_id = self.launched()
        code, _, _ = self.call("remedy", run_id, "retry", "--instruction", "again", "--decided-alone")
        body = self.ports.mail.messages_to(f"run:{run_id}", "remedy")[0].body
        self.assertEqual((code, body), (0, {"remedy": "retry", "instruction": "again", "decided_alone": True}))

    def test_remedy_refuses_an_unknown_remedy(self):
        run_id = self.launched()
        code, _, err = self.call("remedy", run_id, "explode")
        self.assertEqual(code, 1)
        self.assertIn("unknown remedy", err)

    def test_remedy_answer_without_answer_is_refused_and_points_to_answer(self):
        """#14: `answer --instruction` passed the CLI then killed the run (`Missing --body` on Orca's side)."""
        run_id = self.launched()
        code, _, err = self.call("remedy", run_id, "answer", "--instruction", "use sqlite")
        self.assertEqual(code, 1)
        self.assertIn("--answer", err)
        self.assertEqual(self.ports.mail.messages_to(f"run:{run_id}", "remedy"), [])

    def test_remedy_retry_with_node_is_refused_and_points_to_send_back(self):
        """#23: `retry --node code` answered "sent" then replayed the current node, `--node` ignored."""
        run_id = self.launched()
        code, _, err = self.call("remedy", run_id, "retry", "--node", "code", "--instruction", "rebase")
        self.assertEqual(code, 1)
        self.assertIn("send_back", err)
        self.assertEqual(self.ports.mail.messages_to(f"run:{run_id}", "remedy"), [])

    def test_status_shows_runs_escalations_and_missions(self):
        run_id = self.launched()
        state = self.ports.store.load_run(run_id)
        state.update(status="escalated")
        self.ports.store.save_run(state)
        self.ports.store.append(run_id, "escalation", "code", {"cause": "code.blocked", "context": "stuck",
                                                              "tried": {"passes": 1}, "to": "first-mate"})
        self.ports.code_host.add_mission(PROJECT, 9001, ORDERS)
        self.call("mission", "start", "--project", PROJECT, "--issue", "9001")
        _, out, _ = self.call("status", "--project", PROJECT)
        for text in (run_id, "cause code.blocked", "stuck", "acme/app#9001", "ship CAP-1"):
            self.assertIn(text, out)

    def test_mission_add_makes_issues_sub_issues_of_the_mission(self):
        host = self.ports.code_host
        host.add_mission(PROJECT, 9001, ORDERS)
        host.add_issue(PROJECT, 70, "Mine")
        host.add_issue(PROJECT, 71, "Other", parent=5)
        self.call("mission", "start", "--project", PROJECT, "--issue", "9001")
        code, out, _ = self.call("mission", "add", "--project", PROJECT, "--issue", "9001", "70", "71")
        self.assertEqual(code, 1)
        self.assertEqual(out.splitlines()[0], "added #70")
        self.assertTrue(out.splitlines()[1].startswith("#71: "))
        self.assertEqual([item["number"] for item in self.ports.store.mission("acme/app#9001")["issues"]], [70])

    def test_mission_add_from_a_milestone_takes_its_open_issues(self):
        host = self.ports.code_host
        host.add_mission(PROJECT, 9001, ORDERS)
        host.add_issue(PROJECT, 70, "Open", milestone="v1")
        host.add_issue(PROJECT, 71, "Done", milestone="v1", state="closed")
        host.add_issue(PROJECT, 72, "Elsewhere", milestone="v2")
        code, out, _ = self.call("mission", "add", "--project", PROJECT, "--issue", "9001", "--from-milestone", "v1")
        self.assertEqual((code, out), (0, "added #70\n"))
        self.assertEqual([issue.number for issue in host.sub_issues(PROJECT, 9001)], [70])

    def test_mission_add_refuses_a_missing_issue_or_one_that_is_not_a_mission(self):
        self.ports.code_host.add_issue(PROJECT, 70, "Feature", type="Feature")
        for number, reason in (("99", "issue #99 not found"), ("70", "issue #70 is a Feature, not a Mission")):
            code, _, err = self.call("mission", "add", "--project", PROJECT, "--issue", number, "1")
            self.assertEqual(code, 1)
            self.assertIn(reason, err)

    def test_status_lists_the_sub_issues_of_the_mission_in_github_order(self):
        self.ports.code_host.add_mission(PROJECT, 9001, ORDERS)
        self.ports.code_host.add_issue(PROJECT, 70, "Second", parent=9001)
        self.ports.code_host.add_issue(PROJECT, 60, "First", parent=9001, blocked_by=[70])
        self.call("mission", "start", "--project", PROJECT, "--issue", "9001")
        _, out, _ = self.call("status", "--project", PROJECT)
        self.assertLess(out.index("#70 open  Second"), out.index("#60 open  First  blocked by [70]"))

    def test_status_lists_the_parked_runs_that_can_resume(self):
        self.assertIn("Parked runs:\n  (none)\n", self.call("status")[1])
        run_id = self.launched()
        parked = {**self.ports.store.load_run(run_id), "status": "parked", "node": "code"}
        self.ports.store.save_run(parked)
        self.assertIn(f"Parked runs:\n  {run_id} ({PROJECT}#42) at code: runwright resume {run_id}\n",
                      self.call("status", "--project", PROJECT)[1])
        self.ports.store.save_run({**parked, "context": {**parked["context"], "abandoned": {"by": "director"}}})
        self.assertIn("Parked runs:\n  (none)\n", self.call("status")[1])

    def test_status_keeps_quiet_about_a_run_parked_by_its_workflow(self):
        run_id = self.launched()
        self.ports.store.save_run({**self.ports.store.load_run(run_id), "status": "parked", "node": "code",
                                   "history": [{"node": "code", "result": "done", "at": 0}]})
        flow = launching.known_workflow(self.config, "quick")
        flow.nodes["code"].on["done"].next = "park"
        with mock.patch.object(launching, "known_workflow", return_value=flow):
            self.assertIn("Parked runs:\n  (none)\n", self.call("status")[1])

    def test_dock_and_sail_print_their_report_and_status_says_the_state(self):
        _, out, _ = self.call("status")
        self.assertTrue(out.startswith("Machine: sailing\n"), out)
        run_id = self.launched()
        code, out, _ = self.call("dock", "--caller", "director")
        self.assertEqual(0, code)
        self.assertIn(run_id, out)
        self.assertIn(f"Machine: docking (1 run finishing: {run_id})", self.call("status")[1])
        code, out, _ = self.call("sail", "--caller", "director")
        self.assertEqual(0, code)
        self.assertIn("Machine: sailing", self.call("status")[1])

    def test_without_a_caller_dock_and_sail_are_the_director_s_and_the_first_mate_learns_it(self):
        with mock.patch.dict(os.environ):
            os.environ.pop("RUNWRIGHT_CALLER", None)
            self.call("dock")
            self.call("sail")
        facts = [(m.to, m.body["fact"]) for m in self.ports.mail.sent if m.kind == "fact"]
        self.assertEqual([("first-mate", "machine.docking"), ("first-mate", "machine.sailing")], facts)
        self.assertEqual(["director", "director"], [e["data"]["by"] for e in self.ports.store.events("machine", "dock")])

    def test_the_dashboard_buttons_play_dock_and_sail_and_translate_the_refusal(self):
        commands = cli._dock_commands(self.home, lambda _dir: (self.ports, self.config), server.Refused)
        run_id = self.launched()
        self.assertIn(run_id, commands["dock"](True)[0])
        self.assertEqual("sailing", commands["sail"]()[0])
        by = [e["data"]["by"] for e in self.ports.store.events("machine", "dock")]
        self.assertEqual(["director (dashboard)"] * 2, by)
        with mock.patch.object(cli.docking, "dock", side_effect=cli.docking.DockRefused("no")):
            with self.assertRaisesRegex(server.Refused, "no"):
                commands["dock"](False)

    def test_dock_is_refused_to_a_captain(self):
        code, _, err = self.call("dock", "--park-gated", env={"RUNWRIGHT_CALLER": "captain:acme/app:9001"})
        self.assertEqual(1, code)
        self.assertTrue(err.startswith("refused: a captain cannot dock or sail"), err)

    def test_the_machine_journal_says_who_docked(self):
        self.call("dock", "--caller", "director")
        self.call("sail", "--caller", "first-mate")
        code, out, _ = self.call("journal", "machine", "--full")
        self.assertEqual(0, code)
        for text in ("dock", "docking", "director", "sailing", "first-mate"):
            self.assertIn(text, out)

    def journaled(self, *events):
        """A launched run (its `run_started`), then the given events: (kind, node, data)."""
        run_id = self.launched()
        for kind, node, data in events:
            self.ports.store.append(run_id, kind, node, data)
        return run_id

    def test_journal_prints_the_header_then_one_line_per_event(self):
        run_id = self.journaled(("node_started", "frame", {"passage": 1}),
                                ("worker_started", "frame", {"worker": "w1", "role": "product", "repo": None}),
                                ("worker_report", "frame", {"result": "done", "summary": "Framed.", "repo": None}))
        state, last = self.ports.store.load_run(run_id), self.ports.store.events(run_id)[-1]
        code, out, _ = self.call("journal", run_id)
        header, *lines = out.splitlines()
        self.assertEqual((code, header), (0, f"Journal of run {run_id}: quick on {PROJECT}#42, {state['status']} "
                                             f"at node {state['node']}, 4 event(s)"))
        self.assertEqual(len(lines), 4)
        self.assertEqual(lines[-1], f"{last['id']}  {last['at']}  worker_report  frame  done: Framed.")

    def test_journal_cuts_a_long_summary_except_with_full(self):
        summary = "\n".join(["a" * 133, "b" * 133, "c" * 132])
        run_id = self.journaled(("worker_report", "frame", {"result": "done", "summary": summary}))
        _, out, _ = self.call("journal", run_id)
        line = out.splitlines()[-1]
        self.assertEqual(len(out.splitlines()), 3)
        self.assertEqual(line.split("  ", 4)[4], "done: " + "a" * 113 + "…")
        _, out, _ = self.call("journal", run_id, "--full")
        self.assertIn(f"    summary: {'a' * 133}\n      {'b' * 133}\n      {'c' * 132}\n", out)

    def test_journal_shows_a_whole_undelivered_escalation_with_full(self):
        context = "x" * 900
        run_id = self.journaled(("escalation", "review", {"cause": "review.bad_report", "context": context,
                                                          "tried": {"passes": 1}, "to": "first-mate",
                                                          "undelivered": True, "error": "box closed"}))
        _, out, _ = self.call("journal", run_id, "--kind", "escalation", "--full")
        header, line, *block = out.splitlines()
        self.assertIn("1 event(s)", header)
        self.assertEqual(line.split("  ", 4)[4],
                         f"review.bad_report to first-mate: {context} (undelivered: box closed)")
        for expected in (f"    context: {context}", '    tried: {"passes": 1}', "    undelivered: true",
                         "    error: box closed"):
            self.assertIn(expected, block)
        _, out, _ = self.call("journal", run_id, "--kind", "escalation")
        summary = out.splitlines()[-1].split("  ", 4)[4]
        self.assertEqual((len(summary), summary[-1]), (120, "…"))

    def test_journal_only_shows_the_events_of_the_asked_node(self):
        run_id = self.journaled(*(("node_started", node, {"passage": 1}) for node in ("frame", "plan", "review")),
                                ("node_result", "plan", {"result": "done"}))
        _, out, _ = self.call("journal", run_id, "--node", "plan")
        header, *lines = out.splitlines()
        self.assertTrue(header.endswith(", 2 event(s)"), header)
        self.assertEqual([line.split("  ")[2:4] for line in lines],
                         [["node_started", "plan"], ["node_result", "plan"]])

    def test_journal_only_shows_the_last_events_after_the_filters(self):
        run_id = self.journaled(*(("remedy" if n % 7 == 0 else "node_result", "code", {"remedy": "retry"})
                                  for n in range(29)))
        ids = [event["id"] for event in self.ports.store.events(run_id)]
        remedies = [event["id"] for event in self.ports.store.events(run_id, "remedy")]
        for options, expected in ((("--last", "5"), ids[-5:]), (("--kind", "remedy", "--last", "2"), remedies[-2:])):
            _, out, _ = self.call("journal", run_id, *options)
            header, *lines = out.splitlines()
            self.assertTrue(header.endswith(f", {len(expected)} event(s)"), header)
            self.assertEqual([int(line.split("  ")[0]) for line in lines], expected)

    def test_journal_says_what_the_run_ignored(self):
        run_id = self.journaled(("remedy", "code", {"ignored": "no escalation open"}),
                                ("fact", "code", {"ignored": "report", "sender": "worker:ctx_1"}))
        _, out, _ = self.call("journal", run_id)
        self.assertEqual([line.split("  ", 4)[4] for line in out.splitlines()[-2:]],
                         ["ignored: no escalation open", "ignored report from worker:ctx_1"])

    def test_journal_of_an_unknown_id_is_an_error(self):
        code, out, err = self.call("journal", "nope")
        self.assertEqual((code, out, err), (1, "", "error: unknown run 'nope'\n"))

    def test_journal_reads_a_journal_that_is_not_a_run(self):
        for issue in (1, 2):
            self.ports.store.append("defects:o/p", "issue_filed", None, {"issue": issue})
        code, out, _ = self.call("journal", "defects:o/p")
        header, *lines = out.splitlines()
        self.assertEqual((code, header), (0, "Journal defects:o/p: 2 event(s)"))
        self.assertEqual([line.split("  ", 2)[2] for line in lines],
                         ['issue_filed  -  {"issue":1}', 'issue_filed  -  {"issue":2}'])

    def test_journal_without_events_after_the_filters_says_none(self):
        run_id = self.launched()
        code, out, _ = self.call("journal", run_id, "--kind", "nothing_like_this")
        header, *lines = out.splitlines()
        self.assertEqual((code, lines), (0, ["  none"]))
        self.assertTrue(header.endswith(", 0 event(s)"), header)

    def test_journal_refuses_a_zero_last(self):
        with self.assertRaises(SystemExit) as refused:
            self.call("journal", "r", "--last", "0")
        self.assertEqual(refused.exception.code, 2)

    def test_progress_sends_a_note_to_the_run(self):
        run_id = self.launched()
        code, _, _ = self.call("progress", "--run", run_id, "--unit", "u:1", "starting Docker")
        sent = self.ports.mail.messages_to(f"run:{run_id}", "fact")[0]
        self.assertEqual((code, sent.body), (0, {"fact": "worker.progress", "text": "starting Docker", "unit": "u:1"}))

    def test_status_says_which_worker_the_run_waits_for_and_its_last_note(self):
        run_id = self.launched()
        state = self.ports.store.load_run(run_id)
        state.update(status="waiting", waiting={"units": [
            {"key": "u:1", "worker": "w7", "result": None, "repo": {"name": "web"}, "active_at": 0}]})
        self.ports.store.save_run(state)
        self.ports.store.append(run_id, "fact", "code", {"fact": "worker.progress", "text": "starting Docker",
                                                         "unit": "u:1"})
        _, out, _ = self.call("status", "--project", PROJECT)
        self.assertIn("waiting for worker w7 on web, silent", out)
        self.assertIn("last progress: starting Docker", out)

    def test_status_counts_a_silence_on_the_clock_of_the_time_awake_never_below_zero(self):
        run_id = self.launched()
        state = self.ports.store.load_run(run_id)
        state.update(status="waiting", waiting={"units": [
            {"key": "u:1", "worker": "w7", "result": None, "repo": None, "active_at": 1000.0},
            {"key": "u:2", "worker": "w8", "result": None, "repo": None, "active_at": 90_000.0}]})  # before a reboot
        self.ports.store.save_run(state)
        with mock.patch("time.monotonic", return_value=1300.0):
            _, out, _ = self.call("status", "--project", PROJECT)
        self.assertIn("waiting for worker w7, silent 5 min", out)
        self.assertIn("waiting for worker w8, silent 0 min", out)

    def test_check_prints_then_acknowledges_the_unread(self):
        self.ports.mail.send("first-mate", "fact", {"fact": "ci.red", "subject": "pr 3"}, "monitor")
        _, out, _ = self.call("check")
        self.assertIn("ci.red", out)
        self.assertFalse(self.ports.mail.has_unread("first-mate"))
        self.assertIn("No unread", self.call("check")[1])

    def test_a_note_is_told_and_read_while_the_sessions_are_down(self):
        self.ports.store.save_agent("first-mate", "term-fm", "running")
        self.ports.sessions = ClosedSessions()
        self.assertEqual(self.call("tell", "first-mate", "hello")[0], 0)
        code, out, _ = self.call("check")
        self.assertEqual(code, 0)
        self.assertIn("hello", out)

    def test_a_note_told_by_one_process_is_read_by_another_from_the_machine_folder(self):
        # the real assembly (`cli.wire`), on an empty home, without tmux
        self.close_wired_stores()
        with tempfile.TemporaryDirectory() as home, \
                mock.patch.dict(os.environ, {"HOME": home, "RUNWRIGHT_HOME": f"{home}/machine",
                                             "RUNWRIGHT_DB": f"{home}/runwright.db"}), \
                mock.patch("runwright.adapters.tmux.subprocess.run", side_effect=FileNotFoundError("tmux")), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            for variable in ("RUNWRIGHT_FAKE", "RUNWRIGHT_CALLER"):
                os.environ.pop(variable, None)  # `patch.dict` puts them back on exit
            cli.SqliteStore(f"{home}/runwright.db").save_agent("first-mate", "term-fm", "running")
            codes = [cli.main(["tell", "first-mate", "hello"]), cli.main(["check"]), cli.main(["check"])]
            self.assertTrue(os.path.isfile(f"{home}/machine/mail.db"))
        self.assertEqual(codes, [0, 0, 0])
        self.assertEqual(out.getvalue().count("hello"), 1)
        self.assertIn("No unread messages for first-mate.", out.getvalue())

    def test_check_reads_a_captain_mailbox(self):
        address = "captain:acme/app:9001"
        self.ports.mail.send(address, "escalation", {"run": "r1", "node": "code", "cause": "x",
                                                             "context": "c", "tried": {}}, "run:r1")
        _, out, _ = self.call("check", "--as", address)
        self.assertIn("cause x", out)

    def test_mission_start_report_close(self):
        self.ports.code_host.add_mission(PROJECT, 9001, ORDERS)
        code, out, _ = self.call("mission", "start", "--project", PROJECT, "--issue", "9001")
        self.assertEqual((code, out), (0, "Started mission acme/app#9001; its captain is captain:acme/app:9001.\n"))
        self.assertEqual(self.call("mission", "report", "--project", PROJECT, "--issue", "9001",
                                   "--text", "done")[0], 0)
        self.assertEqual(self.call("mission", "close", "--project", PROJECT, "--issue", "9001")[0], 0)
        self.assertEqual(self.ports.store.mission("acme/app#9001")["status"], "closed")

    def test_a_legacy_mission_is_reported_and_closed_without_its_issue(self):
        self.ports.store.save_mission({"id": f"{PROJECT}:v1", "project": PROJECT, "milestone": "v1",
                                       "captain": f"captain:{PROJECT}:v1", "status": "active", "orders": {},
                                       "budget_usd": None, "spent_usd": 0.0, "report": None})
        code, out, _ = self.call("mission", "report", "--project", PROJECT, "--text", "done")
        self.assertEqual((code, out), (0, "Report of mission acme/app:v1 saved.\n"))
        code, out, _ = self.call("mission", "close", "--project", PROJECT)
        self.assertEqual((code, out), (0, "Mission acme/app:v1 closed.\n"))
        self.assertEqual(self.ports.store.mission("acme/app:v1")["status"], "closed")
        code, _, err = self.call("mission", "close", "--project", PROJECT)
        self.assertEqual(code, 1)
        self.assertIn("acme/app has no active mission", err)

    def test_mission_start_says_a_terminal_refusal_without_traceback(self):
        """#85: an error when opening the captain is said in one line, not as a traceback."""
        self.ports.code_host.add_mission(PROJECT, 9001, ORDERS)
        self.ports.sessions.open_terminal = mock.Mock(side_effect=RuntimeError("no terminal\nfor you"))
        code, _, err = self.call("mission", "start", "--project", PROJECT, "--issue", "9001")
        self.assertEqual(code, 1)
        self.assertIn("no terminal for you", err)

    def test_mission_reload_says_the_changed_keys(self):
        self.ports.code_host.add_mission(PROJECT, 9001, ORDERS)
        self.call("mission", "start", "--project", PROJECT, "--issue", "9001")
        self.ports.code_host.add_mission(PROJECT, 9001, ORDERS.replace('["quick"]', '["quick", "build"]'))
        code, out, _ = self.call("mission", "reload", "--project", PROJECT, "--issue", "9001")
        self.assertEqual((code, out), (0, "Reloaded the orders of mission acme/app#9001: changed workflows.\n"))

    def test_mission_reload_without_change_says_so(self):
        self.ports.code_host.add_mission(PROJECT, 9001, ORDERS)
        self.call("mission", "start", "--project", PROJECT, "--issue", "9001")
        code, out, _ = self.call("mission", "reload", "--project", PROJECT, "--issue", "9001")
        self.assertEqual((code, out), (0, "Orders of mission acme/app#9001 unchanged.\n"))

    def test_tell_drops_a_note_the_monitor_signals(self):
        address = "captain:acme/app:9001"
        self.ports.store.save_agent(address, "term_c", "running")
        text = "Pause the build of #50, I review it first"
        code, out, _ = self.call("tell", address, text, "--as", "director")
        self.assertEqual((code, out), (0, f"Told {address}.\n"))
        [note] = self.ports.mail.messages_to(address)
        self.assertEqual((note.kind, note.sender), ("fact", "director"))
        self.assertEqual(note.body, {"fact": "note", "subject": "director", "detail": {"text": text}})
        self.assertEqual(monitor.wake_agents(self.ports, {}), [f"woke {address} (1 unread)"])

    def test_tell_speaks_for_the_caller_by_default(self):
        self.ports.store.save_agent("first-mate", "term_f", "running")
        self.call("tell", "first-mate", "hi", env={"RUNWRIGHT_CALLER": "captain:acme/app:9001"})
        self.assertEqual(self.ports.mail.messages_to("first-mate")[0].sender, "captain:acme/app:9001")

    def test_check_prints_a_readable_note(self):
        address = "captain:acme/app:9001"
        self.ports.store.save_agent(address, "term_c", "running")
        self.call("tell", address, "Pause the build of #50, I review it first", "--as", "director")
        _, out, _ = self.call("check", "--as", address)
        self.assertIn("\n    note from director: Pause the build of #50, I review it first\n", out)

    def test_tell_refuses_an_unknown_address_or_an_empty_message(self):
        self.ports.store.save_agent("first-mate", "term_f", "running")
        self.ports.store.save_agent("monitor", "term_m", "running")
        self.ports.store.save_agent("captain:acme/app:OLD", "term_o", "closed")
        for address in ("captain:acme/app:OLD", "captain:acme/app:NEVER", "run:improve-1", "monitor"):
            code, _, err = self.call("tell", address, "hi")
            self.assertEqual((code, err), (1, f"refused: unknown agent {address}: tell reaches the first-mate or "
                                              f"the captain of an active mission\n"))
        code, _, err = self.call("tell", "first-mate", "  ")
        self.assertEqual((code, err), (1, "refused: the message is empty\n"))
        self.assertEqual(self.ports.mail.sent, [])

    def test_workflows_validates_the_built_in_workflows(self):
        code, out, _ = self.call("workflows")
        self.assertEqual(code, 0)
        self.assertIn("quick: ok", out)

    def _machine_workflow(self, name, text):
        """A workflow in `<home>/workflows/` of a home of the test's own; return the file's path."""
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": home.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        (Path(home.name) / "workflows").mkdir()
        file = Path(home.name) / "workflows" / f"{name}.yaml"
        file.write_text(text)
        return file

    def test_c3_workflows_says_the_layer_of_each_file(self):
        self._machine_workflow("build", (plugin_root() / "workflows" / "build.yaml").read_text())
        code, out, _ = self.call("workflows")
        lines = out.splitlines()
        self.assertEqual(0, code, out)
        self.assertTrue(any(l.startswith("build: ok (building, input: issue) [machine, overrides plugin]") for l in lines))
        self.assertTrue(any(l.startswith("build: ok (building, input: issue) [plugin, overridden by machine]") for l in lines))
        self.assertTrue(any(l.startswith("quick: ok") and "[plugin]" in l for l in lines))

    def test_c3_an_invalid_machine_workflow_says_its_file_and_line_and_exits_with_1(self):
        file = self._machine_workflow("broken", "name: broken\nfamily: nope\n")
        code, out, _ = self.call("workflows")
        self.assertEqual(1, code)
        self.assertIn(f"broken: INVALID [machine], {file}: missing key 'input'", out)

    def test_c4_a_machine_workflow_does_not_use_a_project_action(self):
        """`reindex` is only declared in the project's config: the shared workflow is invalid."""
        self.config.setdefault("actions", {})["reindex"] = {"run": "echo"}
        file = self._machine_workflow("shared", "name: shared\nfamily: building\ninput: issue\nstart: index\n"
                                                "nodes:\n  index:\n    action: reindex\n    on:\n      ok: done\n")
        code, out, _ = self.call("workflows")
        self.assertEqual(1, code)
        self.assertIn(f"shared: INVALID [machine], {file}: line 7: unknown action 'reindex' in node 'index'", out)

    def test_c5_workflows_does_not_create_the_machine_folder(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        with mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": home.name}):
            code, out, _ = self.call("workflows")
        self.assertEqual(0, code, out)
        self.assertFalse((Path(home.name) / "workflows").exists())

    def test_run_plays_a_run_to_its_end_and_notes_its_process(self):
        run_id = launch(self.ports, self.config, "shape", PROJECT, request="idea")
        self.ports.sessions.script("product", [{"result": "done", "summary": "ready"}])
        self.ports.sessions.script("architect", [{"result": "agreed", "summary": "S"}])
        code, out, _ = self.call("run", run_id, env={"RUNWRIGHT_SESSION": "term_9"})
        self.assertEqual(self.ports.store.load_run(run_id)["status"], "done", out)
        self.assertEqual(code, 0)
        self.assertEqual(self.ports.store.events(run_id, "run_finished")[0]["data"]["status"], "done")

    def test_a_run_resumed_after_a_reboot_still_nudges_a_silent_worker(self):
        played, since_boot = [], [90_000.0]

        class RunOnThatClock(Run):
            def __init__(self, *args):
                super().__init__(*args, clock=lambda: since_boot[0])
                played.append(self)

            def play(self, wait=True):
                return super().play(wait=False)

        run_id = launch(self.ports, self.config, "shape", PROJECT, request="idea")
        self.ports.sessions.script("product", [{"silent": True}])
        with mock.patch.object(cli, "Run", RunOnThatClock):
            self.call("run", run_id)
            since_boot[0] = 60.0  # the machine rebooted: the clock of the time awake starts again
            self.call("run", run_id)
        since_boot[0] += 20 * 60 + 1
        played[-1].play()
        self.assertEqual(1, len(self.ports.sessions.nudges))

    def test_run_on_a_failed_run_replays_it_from_its_node_without_replaying_the_passed_ones(self):
        run_id = launch(self.ports, self.config, "shape", PROJECT, request="idea")
        self.ports.sessions.script("product", [{"result": "done", "summary": "ready"}])
        state = self.ports.store.load_run(run_id)
        state.update(status="failed", node="advice", passes={"frame": 1, "advice": 1},
                     context={"repos": {PROJECT: {"branch": "runwright/shape-x", "worktree": "/work/app-wt"}}})
        self.ports.store.save_run(state)
        self.ports.sessions.script("architect", [{"result": "agreed", "summary": "S"}])
        code, out, err = self.call("run", run_id)
        self.assertIn("resumed at node advice", out, err)
        self.assertEqual((code, self.ports.store.load_run(run_id)["status"]), (0, "done"), err)
        self.assertEqual([w["role"] for w in self.ports.sessions.started], ["architect"])

    def test_run_and_resume_take_the_config_of_the_run_project_even_launched_from_the_machine(self):
        with tempfile.TemporaryDirectory() as project_dir:
            os.makedirs(os.path.join(project_dir, ".runwright"))
            with open(os.path.join(project_dir, ".runwright", "config.toml"), "w") as handle:
                handle.write(f'project = "{PROJECT}"\n[[repos]]\nname = "api"\npath = "/r/api"\n')
            self.config["projects"] = {"app": {"project": PROJECT, "path": project_dir}}
            run_id = launch(self.ports, self.config, "shape", PROJECT, request="idea")
            self.ports.store.save_run({**self.ports.store.load_run(run_id), "status": "failed"})
            cwds, configs = [], []
            self.ports.sessions.open_terminal = lambda title, command, cwd, group: cwds.append(cwd) or "term_1"
            self.assertEqual(self.call("resume", run_id)[0], 0)
            self.assertEqual(cwds, [project_dir])
            with mock.patch("runwright.cli._play", lambda ports, config, state: configs.append(ports.config) or "done"):
                self.call("run", run_id)
            self.assertEqual([repo["name"] for repo in configs[0]["repos"]], ["api"])

    def test_resume_opens_a_terminal_for_a_failed_run(self):
        run_id = launch(self.ports, self.config, "shape", PROJECT, request="idea")
        state = self.ports.store.load_run(run_id)
        self.ports.store.save_run({**state, "status": "failed"})
        code, out, _ = self.call("resume", run_id)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.ports.store.load_run(run_id)["status"], "running")

    def test_resume_passes_its_instruction_to_the_resumed_node(self):
        run_id = self.launched()
        self.ports.store.save_run({**self.ports.store.load_run(run_id), "status": "parked", "node": "code"})
        code, _, err = self.call("resume", run_id, "--instruction", "apply the review on X")
        self.assertEqual(0, code, err)
        state = self.ports.store.load_run(run_id)
        self.assertIn("apply the review on X", state["context"]["instructions"]["code"])

    def test_abandon_prints_the_report(self):
        run_id = self.launched()
        self.ports.store.save_run({**self.ports.store.load_run(run_id), "status": "parked"})
        code, out, err = self.call("abandon", run_id, "--caller", "director")
        self.assertEqual((0, f"Abandoned run {run_id}: removed 0 worktree(s)\n"), (code, out), err)
        self.assertEqual("director", self.ports.store.load_run(run_id)["context"]["abandoned"]["by"])

    def test_abandon_accepts_an_open_interactive_shaping(self):
        self.ports.store.save_run({**self.ports.store.load_run(self.launched()), "id": "shape-req-0001",
                                   "trust": "interactive", "status": "running", "context": {}})
        code, out, err = self.call("abandon", "shape-req-0001", "--caller", "director")
        self.assertEqual((0, "Abandoned run shape-req-0001: removed 0 worktree(s)\n"), (code, out), err)
        self.assertEqual("parked", self.ports.store.load_run("shape-req-0001")["status"])

    def test_resume_of_a_live_run_is_refused(self):
        run_id = launch(self.ports, self.config, "shape", PROJECT, request="idea")
        code, _, err = self.call("resume", run_id)
        self.assertEqual(code, 1)
        self.assertIn("only a parked or failed run", err)

    def test_setup_prints_what_is_created_then_what_existed(self):
        with tempfile.TemporaryDirectory() as home:
            code, out, _ = self.call("setup", env={"RUNWRIGHT_HOME": home})
            self.assertEqual(code, 0)
            self.assertIn("first-mate terminal: created", out)
            self.assertIn(f"launcher {os.environ['HOME']}/.local/bin/runwright: installed", out)
            _, again, _ = self.call("setup", env={"RUNWRIGHT_HOME": home})
            self.assertIn("first-mate terminal: already alive", again)
            self.assertIn("already there", again)

    def test_upgrade_prints_its_report_then_refuses_from_an_agent(self):
        code, out, _ = self.call("upgrade")
        self.assertEqual(code, 0)
        self.assertIn("version: unknown -> ", out)
        code, _, err = self.call("upgrade", env={"RUNWRIGHT_CALLER": "first-mate"})
        self.assertEqual(code, 1)
        self.assertIn("refused: runwright upgrade must run from the director's own session", err)

    def test_upgrade_restart_sessions_reopens_the_first_mate_session(self):
        code, out, _ = self.call("upgrade", "--restart-sessions")
        self.assertEqual(code, 0)
        self.assertIn("first-mate: session restarted in a new terminal", out)

    def test_project_finds_the_project_folder_in_the_machine_registry(self):
        with tempfile.TemporaryDirectory() as home:
            with open(os.path.join(home, "config.toml"), "w") as handle:
                handle.write(f'[projects.app]\nproject = "{PROJECT}"\npath = "/work/app"\n')
            dirs = []
            with mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": home}), contextlib.redirect_stdout(io.StringIO()):
                cli.main(["next", "--project", PROJECT], wiring=lambda d: dirs.append(d) or (self.ports, self.config))
                cli.main(["--project-dir", "/elsewhere", "next", "--project", PROJECT],
                         wiring=lambda d: dirs.append(d) or (self.ports, self.config))
                cli.main(["next", "--project", "acme/unknown"],
                         wiring=lambda d: dirs.append(d) or (self.ports, self.config))
        self.assertEqual(dirs, ["/work/app", "/elsewhere", os.getcwd()])

    def test_next_with_a_registry_alias_reads_the_issues_of_its_github_repo(self):
        with tempfile.TemporaryDirectory() as home:
            Path(home, "config.toml").write_text(f'[projects.app]\nproject = "{PROJECT}"\npath = "/work/app"\n')
            self.ports.code_host.calls.clear()
            code, _, _ = self.call("next", "--project", "app", env={"RUNWRIGHT_HOME": home})
        self.assertEqual(0, code)
        self.assertEqual({PROJECT}, {project for _, project, *_ in self.ports.code_host.calls})

    def test_doctor_exits_with_1_as_soon_as_a_check_fails(self):
        code, out, _ = self.call("doctor")
        self.assertEqual(code, 1, out)
        self.assertIn("failing machine: terminal monitor: not alive -> runwright setup\n", out)
        self.assertRegex(out, r"\ndoctor: \d+ ok, \d+ warning\(s\), \d+ failing\n$")

    def test_doctor_without_a_runwright_folder_says_so_and_creates_nothing(self):
        # the real assembly (`cli.wire`), on an empty HOME; only the tools are simulated
        self.close_wired_stores()
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, {"HOME": home}), \
                mock.patch("runwright.adapters.tmux.subprocess.run", side_effect=FileNotFoundError("tmux")), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            for variable in ("RUNWRIGHT_HOME", "RUNWRIGHT_DB", "RUNWRIGHT_FAKE"):
                os.environ.pop(variable, None)  # `patch.dict` puts them back on exit
            code = cli.main(["doctor"])
            created = os.listdir(home)
        self.assertEqual(code, 1)
        self.assertIn(f"failing machine: home: {home}/.runwright does not exist -> runwright setup\n", out.getvalue())
        self.assertIn("failing machine: terminal monitor: not alive -> runwright setup\n", out.getvalue())
        self.assertIn("ok      machine: mailbox first-mate: readable\n", out.getvalue())
        self.assertEqual(created, [])

    def two_projects(self):
        self.config["projects"] = {"orchard": {"project": "acme/orchard", "path": "/gone/orchard"},
                                   "app": {"project": PROJECT, "path": "/gone/app"}}

    def test_e8_doctor_project_keeps_the_machine_and_that_project_only(self):
        self.two_projects()
        for name in ("orchard", "acme/orchard"):
            _, out, _ = self.call("doctor", "--project", name)
            self.assertIn(" machine: tool git: ", out)
            self.assertIn("failing orchard: registry: ", out)
            self.assertNotIn(" app: ", out)
        _, out, _ = self.call("doctor")
        self.assertIn(" app: ", out)

    def test_e8_doctor_of_an_unknown_project_is_an_error(self):
        self.two_projects()
        self.assertEqual(self.call("doctor", "--project", "nope"),
                         (1, "", "error: nope is not a registered project\n"))

    def test_e8_a_database_forgotten_elsewhere_does_not_dirty_the_doctor_stderr(self):
        """#43: the garbage collector finalises a SQLite connection another test left open while `call` enters its
        `with` (stderr already captured, ResourceWarning filter not yet set): the warning lands in the CLI's stderr.
        We replay that moment deterministically: the env passed to `call` drops the last reference to an open
        connection and runs the garbage collector when `mock.patch.dict` copies it."""
        self.two_projects()
        env = _ReleasesAnOpenDatabase(sqlite3.connect(":memory:"))
        with warnings.catch_warnings():
            warnings.simplefilter("default", ResourceWarning)  # like unittest's launcher, without -W
            result = self.call("doctor", "--project", "nope", env=env)
        self.assertEqual(result, (1, "", "error: nope is not a registered project\n"))

    def test_c3_attach_shows_the_machine_or_a_project_named_any_way(self):
        self.config["projects"] = {"orchard": {"project": "acme/orchard-specs", "path": "/work/orchard"}}
        for given in ([], ["orchard"], ["acme/orchard-specs"], ["acme/lemon"]):
            self.assertEqual(self.call("attach", *given)[0], 0)
        self.assertEqual(self.ports.sessions.attached, ["machine", "orchard", "orchard", "lemon"])

    def test_c5_trust_says_what_it_did_for_the_repositories_of_the_project(self):
        self.config.update(project=PROJECT, project_dir="/work/app")
        self.assertEqual(self.call("trust"), (0, "claude already trusts /work/app\n", ""))

    def test_trust_refuses_a_project_that_is_not_registered_or_has_no_config(self):
        code, _, err = self.call("trust", "--project", "lemon")
        self.assertEqual((code, err), (1, "error: unknown project lemon: register it in ~/.runwright/config.toml first\n"))
        self.config.pop("project", None)
        code, _, err = self.call("trust")
        self.assertEqual((code, "run /runwright:init-project first" in err), (1, True))

    def test_bridge_exits_as_tmux_does_and_needs_the_real_one(self):
        with mock.patch("runwright.bridge.open_bridge", return_value=1) as open_bridge:
            self.assertEqual(self.call("bridge")[0], 1)
            open_bridge.assert_called_once_with()
            self.assertEqual(self.call("bridge", env={"RUNWRIGHT_FAKE": "1"}),
                             (1, "", "error: the bridge needs the real tmux\n"))
            open_bridge.assert_called_once()

    def test_c1_bridge_open_opens_a_window_and_attaches_nothing(self):
        Path(self.home, "config.toml").write_text('[bridge]\nterminal = "WezTerm"\n')
        with mock.patch("runwright.bridge.open_bridge") as here, mock.patch("runwright.bridge.open_in_window") as window:
            for opened, code in ((Opened(True, "bridge: opened"), 0), (Opened(False, "bridge: already open"), 0),
                                 (Opened(False, "bridge: not allowed", failed=True), 1)):
                window.return_value = opened
                self.assertEqual(self.call("bridge", "--open"), (code, f"{opened.message}\n", ""))
        here.assert_not_called()
        self.assertEqual(window.call_args.args[0]["bridge"], {"terminal": "WezTerm"})

    def test_bridge_open_needs_the_real_tmux_too(self):
        with mock.patch("runwright.bridge.open_in_window") as window:
            self.assertEqual(self.call("bridge", "--open", env={"RUNWRIGHT_FAKE": "1"}),
                             (1, "", "error: the bridge needs the real tmux\n"))
        window.assert_not_called()

    def test_bridge_refused_says_why(self):
        with mock.patch("runwright.bridge.open_bridge", side_effect=SessionsUnavailable("nothing is open")):
            self.assertEqual(self.call("bridge"), (1, "", "refused: nothing is open\n"))

    def test_the_sidebar_is_given_the_right_pane_of_the_bridge(self):
        with mock.patch("runwright.sidebar.main", return_value=0) as main:
            self.assertEqual(self.call("sidebar", "%0")[0], 0)
        main.assert_called_once_with("%0", self.ports)

    def test_the_sidebar_needs_the_real_tmux(self):
        with mock.patch("runwright.sidebar.main") as main:
            result = self.call("sidebar", "%0", env={"RUNWRIGHT_FAKE": "1"})
        self.assertEqual(result, (1, "", "error: the bridge needs the real tmux\n"))
        main.assert_not_called()

    def test_attach_exits_as_tmux_does(self):
        self.ports.sessions.attach = lambda group: 1
        self.assertEqual(self.call("attach")[0], 1)

    def test_c1_setup_without_tmux_says_what_was_done_then_the_fix(self):
        self.ports.sessions.open_terminal = mock.Mock(side_effect=SessionsUnavailable("tmux was not found: install it"))
        code, out, err = self.call("setup")
        self.assertEqual((code, err), (1, "refused: tmux was not found: install it\n"))
        self.assertIn(f"{self.home}: already there\n", out)
        self.assertIn("launcher ", out)
        self.assertNotIn("doctor:", out)

    def test_e9_setup_and_upgrade_end_with_the_doctor_without_changing_their_code(self):
        for command, own in (("setup", "dashboard terminal: "), ("upgrade", "version: unknown -> ")):
            with self.subTest(command), tempfile.TemporaryDirectory() as home:
                self.ports.store.save_agent("monitor", "dead", "running", "")
                self.ports.sessions.terminal_alive = lambda terminal: terminal != "dead"
                self.two_projects()  # two folders gone: failures, but an exit code of 0
                code, out, _ = self.call(command, env={"RUNWRIGHT_HOME": home})
                report, doctor_lines = out.split("\n\n", 1)
                self.assertEqual(code, 0, out)
                self.assertIn(own, report)
                self.assertNotIn(" machine: ", report)
                self.assertIn("ok      machine: terminal monitor: alive", doctor_lines)
                self.assertIn("failing app: registry: ", doctor_lines)
                self.assertRegex(doctor_lines, r"\ndoctor: \d+ ok, \d+ warning\(s\), [1-9]\d* failing\n$")

    def test_statusline_never_breaks_and_exits_with_0(self):
        with mock.patch("sys.stdin", io.StringIO("not json")):
            code, out, err = self.call("statusline")
        self.assertEqual((code, err), (0, ""))

    def test_the_workspace_says_where_to_write_the_specs(self):
        self.config.update(project=PROJECT, specs={"dir": "docs/specs"}, repos=[{"name": "app", "path": "/work/app"}])
        code, out, err = self.call("workspace", "Sign in")
        self.assertEqual(0, code, err)
        self.assertIn("a feature in `docs/specs/features/<slug>.md`", out)

    def test_a_workspace_over_specs_left_at_the_root_is_refused_and_leaves_nothing(self):
        (Path(self.home) / "app" / "features").mkdir(parents=True)
        self.config.update(project=PROJECT, project_dir=str(Path(self.home) / "app"))
        code, _, err = self.call("workspace", "Sign in")
        self.assertEqual(1, code)
        self.assertIn('[specs] dir = "."', err)
        self.assertEqual([], self.ports.store.runs(PROJECT))
        self.assertEqual([], self.ports.worktrees.worktrees)

    def test_unknown_run_is_an_error(self):
        self.assertEqual(self.call("run", "ghost")[0], 1)

    def test_runwright_fake_assembles_the_fakes(self):
        self.close_wired_stores()
        with (mock.patch.dict(os.environ, {"RUNWRIGHT_FAKE": "1", "RUNWRIGHT_DB": ":memory:"}), tempfile.TemporaryDirectory() as folder,
              contextlib.redirect_stdout(io.StringIO()) as out):
            code = cli.main(["--project-dir", folder, "launch", "shape", "--project", PROJECT, "--request", "an idea"])
        self.assertEqual(code, 0)
        self.assertIn("Launched run shape-req-", out.getvalue())

    def test_a_crashing_run_sends_run_done_failed(self):
        run_id = self.launched()
        with mock.patch("runwright.cli.Run.play", side_effect=RuntimeError("boom")):
            code, _, _ = self.call("run", run_id)
        (done,) = [m for m in self.ports.mail.messages_to("first-mate", "fact") if m.body["fact"] == "run.done"]
        self.assertEqual((code, done.body["detail"]["status"]), (1, "failed"))


class BridgeTerminalTest(CliCase):
    """The terminal application of the bridge at setup, on a Mac in memory: Terminal, iTerm2 and WezTerm installed."""

    def setUp(self):
        super().setUp()
        self.applications = Path(self.home, "Applications")
        for name in ("Terminal.app", "iTerm.app", "WezTerm.app"):
            (self.applications / name).mkdir(parents=True)
        self.session, self.file = "Aqua", Path(self.home, "config.toml")
        self.on_a_machine(TerminalWindows(lambda args, env: (0, f"gui/501 = {{\n\tsession = {self.session}\n}}\n"), None, {}, "darwin", [self.applications]))
        self.real_opening = bridge.open_in_window
        opening = mock.patch("runwright.bridge.open_in_window", return_value=Opened(True, "bridge: opened in a new window"))
        self.opening = opening.start()
        self.addCleanup(opening.stop)

    def setup_(self, *options, typed: str | None = None) -> tuple[int, str, str]:
        """Run the setup; `typed` is what the director types in their terminal. Without one, the input is not theirs."""
        stdin = io.StringIO("2\n" if typed is None else typed)
        stdin.isatty = lambda: typed is not None
        with mock.patch("sys.stdin", stdin):
            return self.call("setup", *options)

    def opened_in(self) -> list[str]:
        return [bridge.terminal_of(call.args[0]) for call in self.opening.call_args_list]

    def written(self) -> dict:
        return tomllib.loads(self.file.read_text()).get("bridge", {})

    def report(self, out: str) -> list[str]:
        return out.rpartition("\n\n")[0].splitlines()

    def test_c4_a_first_setup_writes_the_terminal_it_is_given_and_opens_the_bridge_in_it(self):
        code, out, err = self.setup_("--terminal", "iterm2")
        self.assertEqual((code, err, self.written(), self.opened_in()), (0, "", {"terminal": "iTerm2"}, ["iTerm2"]))
        self.assertIn(f"bridge terminal: iTerm2, written in {self.file}", self.report(out))
        self.assertEqual(self.report(out)[-1], "bridge: opened in a new window")
        self.assertIn("# machine_lanes = 10", self.file.read_text())

    def test_c4_the_next_setup_neither_asks_nor_writes(self):
        self.setup_("--terminal", "iTerm2")
        before = self.file.read_bytes(), self.file.stat().st_mtime_ns
        for typed in (None, "3\n"):
            code, out, _ = self.setup_(typed=typed)
            self.assertNotIn("Which terminal", out)
            self.assertNotIn("bridge terminal:", out.split("\n\n")[0])
        self.assertEqual((self.file.read_bytes(), self.file.stat().st_mtime_ns), before)
        self.assertEqual(self.opening.call_count, 3)

    def test_c4_a_first_setup_in_a_terminal_asks_which_one(self):
        for typed, chosen in (("2\n", "iTerm2"), ("\n", "Terminal"), (" wezterm \n", "WezTerm"),
                              ("4\nhyper\n0\n3\n", "WezTerm")):
            with self.subTest(typed=typed):
                self.file.unlink(missing_ok=True)
                self.opening.reset_mock()
                code, out, _ = self.setup_(typed=typed)
                self.assertEqual((code, self.written(), self.opened_in()), (0, {"terminal": chosen}, [chosen]))
                self.assertIn("open the bridge in?\n  1. Terminal\n  2. iTerm2\n  3. WezTerm\nIts number (Enter: 1, Terminal): ", out)
                self.assertEqual(out.count("Type a number from 1 to 3."), typed.count("\n") - 1)

    def test_c4_a_question_left_without_an_answer_writes_and_opens_nothing_and_the_setup_goes_on(self):
        code, out, err = self.setup_(typed="")
        self.assertEqual((code, err, self.written(), self.opened_in()), (0, "", {}, []))
        self.assertIn("dashboard terminal: ", out)
        self.assertIn("bridge terminal: not chosen yet; ", out)

    def test_a_question_interrupted_stops_the_setup_before_anything_is_done(self):
        with mock.patch("builtins.input", side_effect=KeyboardInterrupt):
            code, _, err = self.setup_(typed="")
        self.assertEqual((code, err, self.file.exists()), (1, "error: interrupted; nothing was set up\n", False))

    def test_a_key_that_is_not_utf_8_is_no_answer(self):
        unreadable = UnicodeDecodeError("utf-8", b"\xe9", 0, 1, "invalid continuation byte")
        with mock.patch("builtins.input", side_effect=[unreadable, "2"]):
            code, out, _ = self.setup_(typed="")
        self.assertEqual((code, self.written()), (0, {"terminal": "iTerm2"}))
        self.assertIn("Type a number from 1 to 3.", out)

    def test_c4_a_first_setup_without_a_terminal_says_which_ones_can_be_chosen(self):
        code, out, _ = self.setup_()
        self.assertEqual((code, self.written(), self.opened_in()), (0, {}, []))
        self.assertNotIn("Which terminal", out)
        self.assertEqual(self.report(out)[-1], "bridge terminal: not chosen yet; Runwright can open Terminal, iTerm2, WezTerm "
                                               "here: run `runwright setup --terminal <name>`")

    def test_c2_a_terminal_it_cannot_open_is_refused_before_anything_is_done(self):
        for name in ("Hyper", "Ghostty", ""):
            self.assertEqual(self.setup_("--terminal", name), (
                1, "", f"error: Runwright cannot open {name}; it can open Terminal, iTerm2, WezTerm here; nothing was set up\n"))
        self.assertFalse(self.file.exists())

    def test_c3_without_a_screen_nothing_is_asked_and_the_next_setup_will(self):
        self.session = "Background"
        _, out, _ = self.setup_(typed="2\n")
        self.assertNotIn("Which terminal", out)
        self.assertEqual((self.written(), self.opening.call_count), ({}, 1))
        self.session = "Aqua"
        self.setup_(typed="2\n")
        self.assertEqual(self.written(), {"terminal": "iTerm2"})

    def test_a_file_that_leaves_no_place_for_the_choice_is_said_and_the_bridge_opens_in_it_all_the_same(self):
        self.file.write_text("bridge = {}\n")
        code, out, _ = self.setup_("--terminal", "iTerm2")
        self.assertEqual((code, self.file.read_text(), self.opened_in()), (0, "bridge = {}\n", ["iTerm2"]))
        self.assertIn(f'set [bridge] terminal = "iTerm2" in {self.file} yourself', out)

    def test_a_bridge_that_cannot_open_does_not_fail_the_setup(self):
        self.opening.side_effect = SessionsUnavailable("tmux did not answer")
        code, out, err = self.setup_("--terminal", "iTerm2")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(self.report(out)[-1], "bridge: not opened: tmux did not answer")
        self.assertIn("\ndoctor: ", out)

    def test_c4_an_upgrade_closes_the_open_bridge_and_opens_the_new_one_last(self):
        self.file.write_text('[bridge]\nterminal = "WezTerm"\n')
        code, out, _ = self.call("upgrade")
        self.assertEqual((code, self.report(out)[-1]), (0, "bridge: opened in a new window"))
        self.assertTrue(self.opening.call_args.kwargs["restart"])
        self.opening.side_effect = SessionsUnavailable("tmux did not answer")
        code, out, err = self.call("upgrade")
        self.assertEqual((code, err, self.report(out)[-1]), (0, "", "bridge: not opened: tmux did not answer"))

    def test_the_report_is_printed_before_the_window_is_attempted_whatever_happens_to_it(self):
        for command, last in (("upgrade", "version: unknown -> "), ("setup", "dashboard terminal: ")):
            with self.subTest(command=command):
                self.file.write_text('[bridge]\nterminal = "WezTerm"\n')
                shown = []

                def interrupted(*_, say, **__):
                    say("waiting for WezTerm")
                    shown.append(sys.stdout.getvalue())
                    raise KeyboardInterrupt

                self.opening.side_effect = interrupted
                with self.assertRaises(KeyboardInterrupt):
                    self.call(command)
                self.assertIn(last, shown[0])
                self.assertTrue(shown[0].endswith("\nwaiting for WezTerm\n"))

    def test_what_is_said_before_the_wait_has_already_reached_a_pipe(self):
        """The shell of an agent reads a pipe, and may end the command during the wait: `os._exit` writes nothing more."""
        for command, opening, expected in (("setup", "os._exit(0)", "report\n"), ("upgrade", "os._exit(0)", "report\n"),
                                           ("upgrade", "(say('waiting'), os._exit(0))", "report\nwaiting\n")):
            with self.subTest(command=command, opening=opening):
                code = ("import os; from unittest import mock; from tests.no_real_window import NO_SCREEN; from runwright import cli\n"
                        f"def opening(*_, say, **__): {opening}\n"
                        "def setup(ports, config, report, terminal): report.append('report')\n"
                        "with mock.patch('runwright.terminal_window.this_machine', return_value=NO_SCREEN), "
                        "mock.patch('runwright.bridge.open_in_window', opening), mock.patch('runwright.machine.setup', setup), "
                        "mock.patch('runwright.upgrade.upgrade', return_value=['report']):\n"
                        f"    cli.main(['{command}'], wiring=lambda _: (None, {{}}))\n")
                done = subprocess.run([sys.executable, "-c", code], cwd=PLUGIN.parent.parent, capture_output=True, text=True,
                                      timeout=30, env={**os.environ, "RUNWRIGHT_DB": ":memory:"})
                self.assertEqual((done.stdout, done.stderr), (expected, ""))

    def test_a_bridge_setting_that_is_not_a_table_is_a_message_and_fails_neither_setup_nor_upgrade(self):
        self.file.write_text('bridge = "WezTerm"\n')
        self.config["bridge"] = "WezTerm"
        reason = f"`bridge` is not a table in {self.file}: write [bridge] and, on the line below, terminal = \"Terminal\""
        with mock.patch("runwright.bridge.tmux.call", return_value=(0, "")) as call:
            self.opening.side_effect = lambda *args, **settings: self.real_opening(*args, call=call, **settings)
            self.assertEqual(self.call("bridge", "--open"), (1, "", f"refused: {reason}\n"))
            code, out, err = self.call("upgrade")
        self.assertEqual((code, err, self.report(out)[-1]), (0, "", f"bridge: not opened: the former one is closed; {reason}"))
        self.assertIn("version: unknown -> ", out)
        code, out, err = self.setup_()
        self.assertEqual((code, err), (0, ""))
        self.assertIn("bridge terminal: not chosen yet", self.report(out)[-1])

    def test_an_upgrade_refused_or_on_the_fakes_opens_nothing(self):
        self.assertEqual(self.call("upgrade", env={"RUNWRIGHT_CALLER": "first-mate"})[0], 1)
        self.assertEqual(self.call("upgrade", env={"RUNWRIGHT_FAKE": "1"})[0], 0)
        self.opening.assert_not_called()

    def test_a_setup_that_failed_opens_nothing(self):
        self.ports.sessions.open_terminal = mock.Mock(side_effect=SessionsUnavailable("tmux was not found"))
        self.assertEqual(self.setup_("--terminal", "iTerm2")[0], 1)
        self.opening.assert_not_called()

    def test_the_fakes_ask_and_open_nothing(self):
        with mock.patch.dict(os.environ, {"RUNWRIGHT_FAKE": "1"}):
            code, out, _ = self.setup_(typed="2\n")
        self.assertEqual((code, self.written(), self.opened_in()), (0, {}, []))
        self.assertNotIn("bridge", out.split("\n\n")[0])


class InstructionsCommandTest(unittest.TestCase):
    """`runwright instructions`: what an agent without a prompt reads, resolved as for a role's turn."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.user_home, self.home, self.project = root / "user", root / "user" / ".runwright", root / "p"
        self.write(self.home / "config.toml", f'[projects.p]\nproject = "acme/p"\npath = "{self.project}"\n')
        self.write(self.project / ".runwright" / "config.toml", 'project = "acme/p"\n')
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def write(self, path: Path, content: str = "mine\n") -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        return path

    def call(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(argv), wiring=lambda _dir: self.fail("instructions wires nothing"))
        return code, out.getvalue(), err.getvalue()

    def test_the_captain_reads_its_core_its_method_then_the_additions_with_the_precedence(self):
        extend = self.write(self.home / "roles" / "captain.extend.md")
        code, out, err = self.call("instructions", "--role", "captain", "--project", "p")
        self.assertEqual(0, code, err)
        skill = plugin_root() / "skills" / "captain"
        places = [out.index(each) for each in (f"Core: the skill /runwright:captain ({skill / 'SKILL.md'})",
                                               f"method (plugin): {skill / 'method.md'}",
                                               f"extend (machine): {extend}", "Precedence:")]
        self.assertEqual(sorted(places), places)

    def test_the_message_project_adds_its_layer_to_the_first_mate(self):
        extend = self.write(self.project / ".runwright" / "roles" / "first-mate.extend.md")
        _, out, _ = self.call("instructions", "--role", "first-mate", "--project", "p")
        self.assertIn(f"- extend (project): {extend}", out)

    def test_neither_the_machine_folder_nor_the_one_holding_it_is_a_project(self):
        self.write(self.home / "roles" / "first-mate.extend.md")
        for folder in (self.home, self.user_home):
            with self.subTest(folder=folder.name):
                code, out, _ = self.call("--project-dir", str(folder), "instructions", "--role", "first-mate")
                self.assertEqual(0, code)
                self.assertIn("extend (machine)", out)
                self.assertNotIn("(project", out)

    def test_the_last_line_says_where_the_project_specs_go(self):
        self.write(self.project / ".runwright" / "config.toml", '[specs]\ndir = "docs/specs"\n')
        code, out, err = self.call("instructions", "--role", "product", "--project", "p")
        self.assertEqual(0, code, err)
        self.assertTrue(out.splitlines()[-1].startswith("Specs: root `docs/specs` ([specs] dir)"), out)

    def test_a_project_declaring_label_prefixes_gives_them_after_the_specs_line(self):
        self.write(self.project / ".runwright" / "config.toml", '[backlog]\nlabel_prefixes = ["journey:"]\n')
        code, out, err = self.call("instructions", "--role", "product", "--project", "p")
        self.assertEqual(0, code, err)
        self.assertTrue(out.splitlines()[-1].startswith("Backlog labels: use only the repo's existing labels with "
                                                        "the prefixes `journey:`"), out)

    def test_a_project_declaring_none_has_no_backlog_labels_line(self):
        _, out, _ = self.call("instructions", "--role", "product", "--project", "p")
        self.assertNotIn("Backlog labels", out)

    def test_specs_left_at_the_root_are_said_to_stop_shaping_without_failing(self):
        (self.project / "features").mkdir()
        code, out, err = self.call("instructions", "--role", "product", "--project", "p")
        self.assertEqual(0, code, err)
        self.assertTrue(out.splitlines()[-1].startswith("Specs: shaping stops here: "), out)

    def test_an_unknown_role_is_refused_with_the_known_names(self):
        code, _, err = self.call("instructions", "--role", "nobody")
        self.assertEqual(1, code)
        self.assertIn("unknown role 'nobody' (one of: product, architect, developer, diagnoser, reviewer, first-mate, "
                      "captain)", err)

    def test_the_agents_and_the_shaping_ask_the_command_for_their_files(self):
        def skill(name):
            return (plugin_root() / "skills" / name / "SKILL.md").read_text(encoding="utf-8")

        for agent in ("first-mate", "captain"):
            self.assertIn(f"runwright instructions --role {agent}", skill(agent))
            self.assertNotIn(f"roles/{agent}.md", skill(agent))
        for role in ("product", "architect"):
            self.assertIn(f"runwright instructions --role {role}", skill("shape"))


if __name__ == "__main__":
    unittest.main()
