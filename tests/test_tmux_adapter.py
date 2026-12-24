"""The tmux adapter of the sessions port (ADR 0011): on a fake `tmux` that keeps its windows in memory, then, where tmux
is installed, on a real server of its own, never Runwright's nor the director's."""

import contextlib
import io
import os
import pty
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from runwright.adapters.tmux import Tmux, call
from runwright.ports.sessions import MACHINE_GROUP, SessionsUnavailable

HANDLE = re.compile(r"tmux:[0-9a-f]{8}")


class FakeTmux:
    """Runs `tmux <args>` in memory: its sessions and their panes; records each call and its environment."""

    def __init__(self):
        self.calls: list[list[str]] = []
        self.envs: list[dict] = []
        self.sessions: set[str] = set()
        self.panes: dict[str, dict] = {}  # pane id -> {"handle", "dead", "session", "screen"}
        self.before: dict[str, object] = {}  # the first word of a command -> what happens just before it runs, once
        self.failing: set[str] = set()  # the first words of the commands that fail
        self.screen = "❯"  # what a new pane shows
        self._born = 0

    def __call__(self, args, socket, env):
        self.calls.append(args)
        self.envs.append(env)
        self.socket = socket
        for command in commands_of(args):  # like tmux, stop at the first one that fails
            if happening := self.before.pop(command[0], None):
                happening()
            if command[0] in self.failing:
                return 1, f"{command[0]} failed"
            code, output = getattr(self, command[0].replace("-", "_"))(command)
            if code:
                break
        return code, output

    def named(self, name: str) -> list[list[str]]:
        return [command for call in self.calls for command in commands_of(call) if command[0] == name]

    def pane_of(self, handle: str) -> dict:
        return next(pane for pane in self.panes.values() if pane["handle"] == handle)

    def stop(self) -> None:
        """The server dies; the ids of the next one start again at %0."""
        self.sessions, self.panes, self._born = set(), {}, 0

    def has_session(self, args):
        return (0, "") if option(args, "-t").removeprefix("=") in self.sessions else (1, "no such session")

    def list_sessions(self, args):
        return (0, "".join(f"{name}\n" for name in sorted(self.sessions))) if self.sessions else (1, "no server")

    def new_session(self, args):
        name = option(args, "-s")
        if name in self.sessions:
            return 1, f"duplicate session: {name}"
        self.sessions.add(name)
        return self._new(name)

    def new_window(self, args):
        name = option(args, "-t").removeprefix("=").removesuffix(":")
        return self._new(name) if name in self.sessions else (1, f"can't find session: {name}")

    def _new(self, session):
        pane_id = f"%{self._born}"
        self._born += 1
        self.panes[pane_id] = {"handle": "", "dead": 0, "session": session, "screen": self.screen}
        return 0, f"{pane_id}\n"

    def set_option(self, args):
        if "-p" in args and "@runwright_agent" in args:
            self.panes[option(args, "-t")]["handle"] = args[-1]
        return 0, ""

    def set_environment(self, args):
        return 0, ""

    def kill_pane(self, args):
        gone = self.panes.pop(option(args, "-t"), None) is None
        return (1, "no such pane") if gone else (0, "")

    def copy_mode(self, args):
        return 0, ""

    def send_keys(self, args):
        return 0, ""

    def respawn_pane(self, args):
        self.panes[option(args, "-t")]["dead"] = 0
        return 0, ""

    def capture_pane(self, args):
        return 0, self.panes[option(args, "-t")]["screen"]

    def list_panes(self, args):
        if not self.sessions:
            return 1, "whatever this version of tmux says without a server"
        return 0, "".join(f"{pane['handle']} {pane['dead']} {pane_id} {pane['session']}\n"
                          for pane_id, pane in self.panes.items())


def commands_of(args: list[str]) -> list[list[str]]:
    """The commands of one invocation, `;` between them."""
    commands: list[list[str]] = [[]]
    for word in args:
        if word == ";":
            commands.append([])
        else:
            commands[-1].append(word)
    return commands


def option(args: list[str], name: str) -> str:
    return args[args.index(name) + 1]


class TmuxCase(unittest.TestCase):
    def setUp(self):
        self.tmux = FakeTmux()
        self.slept: list[float] = []
        self.sleep = self.slept.append
        self.environ: dict[str, str] = {"PATH": "/bin"}
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.cwd = folder.name
        self.sessions = self.adapter()

    def adapter(self, **settings) -> Tmux:
        return Tmux(run=self.tmux, sleep=lambda seconds: self.sleep(seconds), environ=self.environ, **settings)

    def open(self, title="run build-12", command="runwright run build-12", group="orchard") -> str:
        return self.sessions.open_terminal(title, command, self.cwd, group)


class OpenTest(TmuxCase):
    def test_c2_the_first_session_starts_the_server_with_its_keeper_and_its_options_in_one_invocation(self):
        self.open()
        starts = [call for call in self.tmux.calls if "keeper" in call]
        self.assertEqual(starts, [[
            "new-session", "-d", "-s", "machine", "-n", "keeper", "exec sleep 2147483647",
            ";", "set-option", "-g", "remain-on-exit", "on", ";", "set-option", "-g", "detach-on-destroy", "off",
            ";", "set-option", "-g", "automatic-rename", "off", ";", "set-option", "-g", "allow-rename", "off"]])
        self.assertEqual(self.tmux.socket, "runwright")

    def test_a_second_session_does_not_start_the_server_again(self):
        self.open()
        self.open()
        self.assertEqual(len([call for call in self.tmux.named("new-session") if "keeper" in call]), 1)

    def test_c2_a_new_group_is_a_tmux_session_and_a_known_one_gets_a_window(self):
        self.open()
        self.open("developer build-12")
        created, = [call for call in self.tmux.named("new-session") if option(call, "-s") == "orchard"]
        added, = self.tmux.named("new-window")
        self.assertIn("-d", created)
        self.assertEqual(added[:4], ["new-window", "-d", "-t", "=orchard:"])

    def test_c1_the_agents_of_the_machine_join_the_keepers_session(self):
        self.open("monitor", "runwright monitor", MACHINE_GROUP)
        self.assertEqual(option(self.tmux.named("new-window")[0], "-t"), "=machine:")

    def test_the_title_the_folder_the_command_and_the_handle_are_given_to_the_window(self):
        handle = self.open()
        call = self.tmux.named("new-session")[-1]
        self.assertEqual((option(call, "-n"), option(call, "-c"), option(call, "-e"), call[-1]),
                         ("run build-12", self.cwd, f"RUNWRIGHT_SESSION={handle}", "runwright run build-12"))

    def test_the_handle_is_minted_and_written_on_the_window(self):
        first, second = self.open(), self.open()
        self.assertRegex(first, HANDLE)
        self.assertNotEqual(first, second)
        self.assertEqual({pane["handle"] for pane in self.tmux.panes.values()}, {"", first, second})
        self.assertIn([  # on the window for who lists the windows, on the pane for who types: the director may split it
            "set-option", "-w", "-t", "%1", "@runwright", first, ";", "set-option", "-p", "-t", "%1", "@runwright_agent", first,
            ";", "set-option", "-p", "-t", "%1", "synchronize-panes", "off"], self.tmux.calls)

    def test_c1_the_agent_tool_and_the_model_are_written_with_the_handle_each_when_there_is_one(self):
        for tool, written in ((("claude", "opus"), ["@runwright_cli claude", "@runwright_model opus"]),
                              (("claude", ""), ["@runwright_cli claude"]), (("", ""), [])):
            with self.subTest(tool=tool):
                self.sessions.open_terminal("captain #40", "claude", self.cwd, "orchard", *tool)
                [marking] = [commands_of(call) for call in self.tmux.calls[-2:] if "@runwright" in call]
                self.assertEqual([" ".join(command[-2:]) for command in marking if command[-2] in
                                  ("@runwright_cli", "@runwright_model") and command[1] == "-w"], written)

    def test_a_window_opened_by_hand_in_a_group_does_not_inherit_the_identity_of_its_first_agent(self):
        self.open()
        self.open()
        self.assertEqual(self.tmux.named("set-environment"),
                         [["set-environment", "-t", "=orchard", "-u", "RUNWRIGHT_SESSION"]])

    def test_a_window_that_cannot_be_marked_is_closed_and_refused(self):
        self.tmux.failing = {"set-option"}
        with self.assertRaisesRegex(SessionsUnavailable, "set-option failed"):
            self.open()
        self.assertEqual([pane["session"] for pane in self.tmux.panes.values()], ["machine"])

    def test_a_dot_or_a_colon_in_a_group_becomes_the_underscore_tmux_puts_there(self):
        self.open(group="my.app:v2")
        self.open(group="my.app:v2")
        self.assertIn("my_app_v2", self.tmux.sessions)
        self.assertEqual(len(self.tmux.named("new-window")), 1)

    def test_what_tmux_would_expand_or_cut_is_passed_as_it_is(self):
        folder = Path(self.cwd, "c#D")
        folder.mkdir()
        self.sessions.open_terminal("captain #S;", "echo #S;", str(folder), "orchard")
        call = self.tmux.named("new-session")[-1]
        self.assertEqual((option(call, "-n"), option(call, "-c"), call[-1]),
                         ("captain ##S\\;", f"{self.cwd}/c##D", "echo #S\\;"))

    def test_the_tmux_runwright_is_called_from_never_reaches_tmux(self):
        self.environ.update(TMUX="/tmp/x,1,0", TMUX_PANE="%1")
        self.open()
        self.assertEqual({frozenset(env) for env in self.tmux.envs}, {frozenset({"PATH"})})

    def test_a_missing_folder_is_refused_before_tmux_is_called(self):
        """tmux would open the session in the home folder, without a word."""
        with self.assertRaisesRegex(SessionsUnavailable, "/gone does not exist"):
            self.sessions.open_terminal("run r1", "runwright run r1", f"{self.cwd}/gone", "orchard")
        self.assertEqual(self.tmux.calls, [])

    def test_a_server_another_process_starts_in_between_is_used(self):
        self.tmux.before["new-session"] = lambda: self.tmux.sessions.add(MACHINE_GROUP)
        self.assertRegex(self.open(), HANDLE)

    def test_a_group_another_process_opens_in_between_gets_the_window(self):
        self.open(group=MACHINE_GROUP)
        self.tmux.before["new-session"] = lambda: self.tmux.sessions.add("orchard")
        handle = self.open()
        self.assertEqual(self.tmux.pane_of(handle)["session"], "orchard")

    def test_what_tmux_says_when_it_opens_nothing_is_told(self):
        self.tmux.failing = {"new-session"}
        with self.assertRaisesRegex(SessionsUnavailable, "new-session failed"):
            self.open()

    def test_c1_without_tmux_the_refusal_names_the_fix(self):
        with mock.patch("runwright.adapters.tmux.subprocess.run", side_effect=FileNotFoundError("tmux")), \
                self.assertRaisesRegex(SessionsUnavailable, "tmux was not found on PATH: install tmux 3.8 or later"):
            Tmux().open_terminal("run r1", "runwright run r1", self.cwd, "orchard")

    def test_a_tmux_that_does_not_answer_is_given_up(self):
        never = mock.patch("runwright.adapters.tmux.subprocess.run", side_effect=subprocess.TimeoutExpired("tmux", 10))
        with never as run, self.assertRaisesRegex(SessionsUnavailable, "tmux did not answer within 10 seconds"):
            Tmux().terminal_alive("tmux:00000000")  # not « gone »: nothing is known of it
        self.assertEqual(run.call_args.kwargs["timeout"], 10)


class AliveTest(TmuxCase):
    def test_c4_a_session_is_alive_while_its_process_runs(self):
        handle = self.open()
        self.assertTrue(self.sessions.terminal_alive(handle))
        self.tmux.pane_of(handle)["dead"] = 1  # `remain-on-exit`: the window stays, with its last screen
        self.assertFalse(self.sessions.terminal_alive(handle))

    def test_a_missing_window_and_a_missing_server_are_not_alive(self):
        handle = self.open()
        self.assertFalse(self.sessions.terminal_alive("tmux:00000000"))
        self.assertFalse(self.sessions.terminal_alive(""))  # the keeper carries no handle
        self.tmux.stop()
        self.assertFalse(self.sessions.terminal_alive(handle))

    def test_a_handle_of_a_former_server_is_not_alive_although_its_window_id_is_given_again(self):
        former = self.open()
        self.tmux.stop()
        self.open()
        self.assertFalse(self.sessions.terminal_alive(former))

    def test_the_space_of_a_tmux_session_name_does_not_hide_its_windows(self):
        self.assertTrue(self.sessions.terminal_alive(self.open(group="my app")))

    def test_what_a_group_holds_never_hides_the_sessions(self):
        handle = self.open()
        for separator in "\u2028\x85\x0b\n":
            with self.subTest(separator=separator):
                beside = self.open(group=f"my{separator}app")
                self.assertTrue(self.sessions.terminal_alive(beside))
                self.assertTrue(self.sessions.terminal_alive(handle))
                if separator != "\n":  # tmux itself ends its lines with it
                    self.assertEqual(self.sessions._panes()[beside].session, f"my{separator}app")


class CloseTest(TmuxCase):
    def test_c4_closing_a_session_removes_its_window_and_can_be_repeated(self):
        kept, closed = self.open(), self.open()
        self.sessions.close_terminal(closed)
        self.sessions.close_terminal(closed)
        self.assertEqual({pane["handle"] for pane in self.tmux.panes.values()}, {"", kept})
        self.assertEqual(len(self.tmux.named("kill-pane")), 1)

    def test_a_dead_session_is_closed_too(self):
        handle = self.open()
        self.tmux.pane_of(handle)["dead"] = 1
        self.sessions.close_terminal(handle)
        self.assertEqual({pane["handle"] for pane in self.tmux.panes.values()}, {""})

    def test_a_window_that_goes_in_between_and_a_missing_server_are_not_errors(self):
        handle = self.open()
        self.tmux.before["kill-pane"] = self.tmux.panes.clear
        self.sessions.close_terminal(handle)
        self.tmux.stop()
        self.sessions.close_terminal(handle)

    def test_a_window_tmux_does_not_close_is_said(self):
        handle = self.open()
        self.tmux.failing = {"kill-pane"}
        with self.assertRaisesRegex(SessionsUnavailable, "kill-pane failed"):
            self.sessions.close_terminal(handle)


TRUST_DIALOG = """
────────────────────────────────────────
 Trust this folder?

 /r/app

 ❯ No, exit
   Yes, I trust this folder

 enter to confirm · esc to cancel

"""
NARROW_DIALOG = """
 Trust this folder?
 │ /r/app
 ❯ No, exit
   Yes, I trust this
   folder
 enter to confirm · esc
 to cancel
"""
NUMBERED_DIALOG = """
 Do you trust the files in this folder?

 ❯ 1. Yes, proceed
   2. No, exit

 Enter to confirm · Esc to exit
"""
BYPASS_DIALOG = """
  WARNING: Claude Code running in Bypass Permissions mode

  ❯ No, exit
    Yes, I accept

  enter to confirm · esc to cancel
"""
CUT_DIALOG = BYPASS_DIALOG.replace("WARNING: Claude Code running in ", "")  # its first line has left a small terminal
INPUT_BOX = """
────────────────────────────────────────
❯
────────────────────────────────────────
  ⏵⏵ bypass permissions on
"""


class TypeTest(TmuxCase):
    def setUp(self):
        super().setUp()
        self.handle = self.open()
        self.pane_id = list(self.tmux.panes)[-1]

    def test_c4_the_line_is_typed_then_entered_in_a_second_call_after_a_pause(self):
        self.sleep = lambda seconds: self.tmux.calls.append(["sleep", seconds])
        self.sessions.send_to_terminal(self.handle, "check your mailbox")
        self.assertEqual([call for call in self.tmux.calls if {"send-keys", "sleep"} & set(call)], [
            ["copy-mode", "-q", "-t", self.pane_id, ";", "send-keys", "-t", self.pane_id, "-l", "--", "check your mailbox"],
            ["sleep", 0.5], ["copy-mode", "-q", "-t", self.pane_id, ";", "send-keys", "-t", self.pane_id, "Enter"]])

    def test_a_text_is_typed_as_it_is_whatever_it_looks_like(self):
        for text, typed in (("-l Enter", "-l Enter"), ("two\nlines", "two lines"), ("stop;", "stop\\;")):
            with self.subTest(text=text):
                self.sessions.send_to_terminal(self.handle, text)
                self.assertEqual(self.tmux.named("send-keys")[-2][-3:], ["-l", "--", typed])

    def test_nothing_is_typed_into_a_session_that_is_gone_or_ended(self):
        self.tmux.pane_of(self.handle)["dead"] = 1
        for handle in (self.handle, "tmux:00000000"):
            with self.subTest(handle=handle), self.assertRaisesRegex(SessionsUnavailable, f"session {handle} is gone"):
                self.sessions.send_to_terminal(handle, "hello")
        self.assertEqual(self.tmux.named("send-keys"), [])

    def refused(self, screen: str) -> str:
        self.tmux.pane_of(self.handle)["screen"] = screen
        with self.assertRaises(SessionsUnavailable) as raised:
            self.sessions.send_to_terminal(self.handle, "check your mailbox")
        return str(raised.exception)

    def test_nothing_is_typed_into_a_session_that_waits_on_a_question_of_its_start(self):
        """The Enter of the line would choose « No, exit »: the agent would be gone."""
        for screen, question in ((TRUST_DIALOG, "« Trust this folder? »"), (NARROW_DIALOG, "« Trust this folder? »"),
                                 (NUMBERED_DIALOG, "« Do you trust the files in this folder? »"),
                                 (BYPASS_DIALOG, "Bypass Permissions mode »"), (CUT_DIALOG, "« No, exit »")):
            with self.subTest(screen=screen):
                refusal = self.refused(screen)
                self.assertIn(question, refusal)
                self.assertRegex(refusal, f"^session {self.handle} waits on « .* »: answer it in `runwright attach orchard`$")
        self.assertEqual(self.tmux.named("send-keys"), [])

    def test_the_question_of_an_agent_of_the_machine_is_answered_without_naming_a_project(self):
        self.handle = self.open("first-mate", group=MACHINE_GROUP)
        self.assertIn("`runwright attach`", self.refused(TRUST_DIALOG))

    def test_nothing_is_typed_into_a_session_that_has_shown_nothing_yet(self):
        """Its CLI is starting: it would read the line, then its Enter, as the answer of the question it is about to ask."""
        self.assertIn("has shown nothing yet", self.refused("\n\n"))
        self.assertEqual(self.tmux.named("send-keys"), [])

    def test_a_question_that_comes_up_after_the_text_does_not_get_its_enter(self):
        self.sleep = lambda _: self.tmux.pane_of(self.handle).update(screen=TRUST_DIALOG)
        self.assertIn("waits on", self.refused("❯"))
        self.assertEqual([keys[-1] for keys in self.tmux.named("send-keys")], ["check your mailbox"])

    def test_an_agent_whose_conversation_quotes_a_question_is_woken(self):
        for said in (TRUST_DIALOG, NUMBERED_DIALOG, "The dialog reads « Trust this folder? », then:\n ❯ No, exit",
                     "Trust this folder?"):
            with self.subTest(said=said):
                self.tmux.pane_of(self.handle)["screen"] = said + INPUT_BOX
                self.sessions.send_to_terminal(self.handle, "check your mailbox")
        self.assertEqual(len(self.tmux.named("send-keys")), 8)

    def test_a_line_tmux_does_not_type_is_said(self):
        self.tmux.failing = {"send-keys"}
        with self.assertRaisesRegex(SessionsUnavailable, "send-keys failed"):
            self.sessions.send_to_terminal(self.handle, "hello")


class RestartTest(TmuxCase):
    def test_c4_a_restart_replaces_what_runs_and_keeps_the_window_and_the_handle(self):
        handle = self.open("monitor", "runwright monitor", MACHINE_GROUP)
        self.sessions.restart_in_terminal(handle, "runwright monitor")
        self.assertEqual(self.tmux.named("respawn-pane"), [
            ["respawn-pane", "-k", "-t", "%1", "-e", f"RUNWRIGHT_SESSION={handle}", "runwright monitor"]])
        self.assertTrue(self.sessions.terminal_alive(handle))

    def test_an_ended_session_is_restarted_in_its_window(self):
        handle = self.open()
        self.tmux.pane_of(handle)["dead"] = 1
        self.sessions.restart_in_terminal(handle, "runwright monitor")
        self.assertTrue(self.sessions.terminal_alive(handle))

    def test_a_restart_that_does_not_happen_is_said(self):
        with self.assertRaisesRegex(SessionsUnavailable, "session tmux:00000000 is gone"):
            self.sessions.restart_in_terminal("tmux:00000000", "runwright monitor")
        handle = self.open()
        self.tmux.failing = {"respawn-pane"}
        with self.assertRaisesRegex(SessionsUnavailable, "respawn-pane failed"):
            self.sessions.restart_in_terminal(handle, "runwright monitor")


class WorkerTest(TmuxCase):
    def setUp(self):
        super().setUp()
        self.prompts = Path(self.cwd, "sessions")
        self.sessions = self.adapter(prompts=self.prompts, permission_mode="bypassPermissions")

    def start(self, prompt="Load the skill.", model="sonnet", cli="claude", cwd=None):
        return self.sessions.start_worker("run:build-12-913a", "developer", prompt, cwd or self.cwd, cli, model)

    def test_c2_a_worker_is_its_session(self):
        worker = self.start()
        self.assertRegex(worker.id, HANDLE)
        self.assertEqual((worker.terminal, worker.run, worker.role), (worker.id, "run:build-12-913a", "developer"))
        call = self.tmux.named("new-window")[-1]
        self.assertEqual([call[i + 1] for i, word in enumerate(call) if word == "-e"],
                         [f"RUNWRIGHT_SESSION={worker.id}", f"RUNWRIGHT_WORKER={worker.id}"])
        self.assertEqual((option(call, "-n"), option(call, "-c")), ("developer build-12-913a", self.cwd))

    def test_c1_the_window_of_a_worker_says_its_agent_tool_and_its_model(self):
        self.start(cli="claude", model="opus")
        self.assertEqual([command[-2:] for command in self.tmux.named("set-option") if "@runwright_" in command[-2]
                          and "-w" in command], [["@runwright_cli", "claude"], ["@runwright_model", "opus"]])

    def test_the_prompt_reaches_the_worker_byte_for_byte_in_a_file_only_its_user_reads(self):
        prompt = "it's \"quoted\" $HOME `date` é\r\n; " * 700
        self.start(prompt)
        file, = self.prompts.iterdir()
        self.assertEqual(file.read_bytes(), prompt.encode())
        self.assertEqual(file.stat().st_mode & 0o777, 0o600)

    def test_the_command_is_the_agents_cli_reading_the_prompt(self):
        worker = self.start()
        file = self.prompts / f"{worker.id.removeprefix('tmux:')}.prompt"
        self.assertEqual(self.tmux.named("new-window")[-1][-1],
                         f"exec claude --model sonnet --permission-mode bypassPermissions < {file}")

    def test_a_prompt_folder_with_a_space_is_quoted(self):
        self.sessions = self.adapter(prompts=Path(self.cwd, "my home"), permission_mode="plan")
        self.start(model="")
        self.assertRegex(self.tmux.named("new-window")[-1][-1],
                         r"^exec claude --permission-mode plan < '/.*/my home/[0-9a-f]{8}\.prompt'$")

    def test_without_a_permission_mode_nor_a_model_the_cli_decides(self):
        self.sessions = self.adapter(prompts=self.prompts)
        self.start(model="")
        self.assertRegex(self.tmux.named("new-window")[-1][-1], r"^exec claude < \S+\.prompt$")

    def test_c2_a_worker_opens_beside_the_run_that_starts_it(self):
        self.environ["RUNWRIGHT_SESSION"] = self.open(group="my.app")
        self.assertEqual(self.tmux.pane_of(self.start().id)["session"], "my_app")

    def test_a_run_played_outside_the_factory_opens_its_workers_beside_the_machines_agents(self):
        for handle in (None, "tmux:00000000"):
            with self.subTest(handle=handle):
                self.environ.update({"RUNWRIGHT_SESSION": handle} if handle else {})
                self.assertEqual(self.tmux.pane_of(self.start().id)["session"], "machine")

    def test_c5_a_worker_that_waits_on_a_question_is_closed_and_the_question_is_named_with_its_fix(self):
        for pane, words in ((TRUST_DIALOG, ("« Trust this folder? »", self.cwd, "runwright trust")),
                            (TRUST_DIALOG.replace("folder?", "repository?"), ("« Trust this repository? »", "runwright trust")),
                            (BYPASS_DIALOG, ("Bypass Permissions mode", "skipDangerousModePermissionPrompt"))):
            with self.subTest(pane=pane):
                self.tmux.screen = pane
                with self.assertRaises(SessionsUnavailable) as refused:
                    self.start()
                for word in words:
                    self.assertIn(word, str(refused.exception))
                self.assertEqual({pane["session"] for pane in self.tmux.panes.values()}, {"machine"})
                self.assertEqual(len(self.tmux.panes), 1)
                self.assertEqual(list(self.prompts.iterdir()), [])
        self.assertNotIn("runwright trust", str(refused.exception))  # the mode's question has its own fix
        self.assertEqual(self.slept, [4, 4, 4])

    def test_a_worker_whose_prompt_quotes_a_question_works(self):
        self.tmux.screen = "❯ Fix « Trust this folder? »: Trust this folder?\n  Is « Trust this repository? » asked?"
        self.assertTrue(self.sessions.terminal_alive(self.start().id))

    def test_c5_a_worker_whose_session_ends_at_once_is_refused_with_its_last_words(self):
        self.sleep = lambda _: self.tmux.panes["%1"].update(dead=1, screen="zsh: command not found: claude\n\n")
        with self.assertRaisesRegex(SessionsUnavailable, "ended at once.*command not found: claude"):
            self.start()
        self.assertEqual((len(self.tmux.panes), list(self.prompts.iterdir())), (1, []))

    def test_c5_a_worker_is_refused_in_a_folder_that_does_not_exist(self):
        with self.assertRaisesRegex(SessionsUnavailable, "/gone does not exist"):
            self.start(cwd=f"{self.cwd}/gone")
        self.assertEqual((self.tmux.named("new-window"), list(self.prompts.glob("*"))), ([], []))

    def test_a_start_that_tmux_stops_answering_says_the_session_may_still_run(self):
        """It is in no journal: only this message leads to it."""
        silent = SessionsUnavailable("tmux did not answer within 10 seconds")
        self.sleep = lambda _: setattr(self.sessions, "_run", mock.Mock(side_effect=silent))
        with self.assertRaises(SessionsUnavailable) as refused:
            self.start()
        handle = next(pane["handle"] for pane in self.tmux.panes.values() if pane["handle"])
        self.assertEqual(str(refused.exception), f"{silent}; its session « developer build-12-913a » ({handle}) could not be "
                                                 "closed and may still run: close its window")

    def test_a_cli_nobody_tried_is_refused(self):
        with self.assertRaisesRegex(SessionsUnavailable, "cli 'codex' is not supported yet: only claude was tried"):
            self.start(cli="codex")
        self.assertEqual(self.tmux.calls, [])

    def test_a_stopped_worker_leaves_neither_window_nor_prompt(self):
        worker = self.start()
        self.sessions.stop_worker(worker.id)
        self.assertEqual((len(self.tmux.panes), list(self.prompts.iterdir())), (1, []))

    def test_a_worker_already_gone_is_stopped_in_silence(self):
        worker = self.start()
        self.tmux.stop()
        self.sessions.stop_worker(worker.id)
        self.sessions.stop_worker(worker.id)
        self.assertEqual(list(self.prompts.iterdir()), [])

    def test_c4_a_nudge_is_typed_into_the_workers_session(self):
        self.sessions.nudge_worker(self.start().id, "are you there?")
        self.assertEqual(self.tmux.named("send-keys")[0][-1], "are you there?")

    def test_a_nudge_that_cannot_be_typed_is_said_and_does_not_end_the_run(self):
        """Its silence is what the run watches: a refusal raised here would end the run `failed`."""
        worker = self.start()
        for happens, reason in ((lambda: self.tmux.failing.add("send-keys"), "send-keys failed"),
                                (self.tmux.stop, f"session {worker.id} is gone")):
            happens()
            with self.subTest(reason=reason), contextlib.redirect_stderr(io.StringIO()) as said:
                self.sessions.nudge_worker(worker.id, "are you there?")
            self.assertIn(f"warning: could not nudge the worker {worker.id}: ", said.getvalue())
            self.assertIn(reason, said.getvalue())


class AttachTest(TmuxCase):
    def attach(self, group, terminal=True):
        with mock.patch("runwright.adapters.tmux.sys.stdin", isatty=lambda: terminal), \
                mock.patch("runwright.adapters.tmux.subprocess.call", return_value=0) as call:
            self.attached = call
            return self.sessions.attach(group)

    def test_c3_the_group_is_shown_on_the_callers_terminal(self):
        self.environ.update(TMUX="/tmp/x,1,0", TERM="xterm")
        self.open(group="my.app")
        self.assertEqual(self.attach("my.app"), 0)
        self.attached.assert_called_once_with(["tmux", "-L", "runwright", "attach-session", "-t", "=my_app"],
                                              env={"PATH": "/bin", "TERM": "xterm"})

    def test_without_a_terminal_it_is_refused(self):
        self.open()
        with self.assertRaisesRegex(SessionsUnavailable, "attach needs a terminal"):
            self.attach("orchard", terminal=False)
        self.attached.assert_not_called()

    def test_a_group_without_a_session_names_those_that_are_open(self):
        self.open()
        with self.assertRaisesRegex(SessionsUnavailable, "no session 'lemon' is open; open: machine, orchard"):
            self.attach("lemon")
        self.attached.assert_not_called()

    def test_without_a_server_the_fix_is_named(self):
        with self.assertRaisesRegex(SessionsUnavailable, "no session is open: run `runwright setup`"):
            self.attach(MACHINE_GROUP)


class TrustsTest(TmuxCase):
    def test_c5_the_trust_is_read_with_the_environment_of_the_sessions(self):
        with mock.patch("runwright.tool_trust.status", return_value="untrusted") as status:
            self.assertEqual(self.sessions.trusts("claude", "/r/app"), "untrusted")
        status.assert_called_once_with("claude", "/r/app", environ=self.environ)


@unittest.skipUnless(shutil.which("tmux"), "tmux is not installed")
class RealTmuxTest(unittest.TestCase):
    """A server of its own, in a temporary folder that also is its home: no `~/.tmux.conf`, no `claude`."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="rw")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.socket = f"runwright-test-{os.getpid()}"
        self.environ = {"PATH": f"{self.root}:{os.environ['PATH']}", "HOME": str(self.root), "SHELL": "/bin/sh",
                        "TMUX_TMPDIR": str(self.root), "TERM": "xterm", "LANG": os.environ.get("LANG", "C")}
        self.addCleanup(self.tmux, "kill-server")
        self.sessions = Tmux(socket=self.socket, sleep=lambda seconds: time.sleep(min(seconds / 4, 1)), environ=self.environ,
                             prompts=self.root / "sessions")

    def tmux(self, *args) -> str:
        return call(list(args), self.socket, self.environ)[1]

    def open(self, command="exec sleep 60", title="run r1", group="orchard") -> str:
        return self.sessions.open_terminal(title, command, str(self.root), group)

    def screen(self, handle: str) -> str:
        shown = self.tmux("capture-pane", "-p", "-J", "-t", self.pane(handle))
        return "\n".join(line.rstrip() for line in shown.splitlines())  # an older tmux pads the joined lines

    def pane(self, handle: str) -> str:
        """The agent's own pane, whatever stands beside it in its window."""
        lines = self.tmux("list-panes", "-a", "-F", "#{@runwright_agent} #{pane_id}").splitlines()
        return next(line.split(" ")[1] for line in lines if line.startswith(f"{handle} "))

    def window(self, handle: str, shown: str) -> str | None:
        lines = self.tmux("list-windows", "-a", "-F", f"#{{@runwright}} {shown}").splitlines()
        return next((line.split(" ", 1)[1] for line in lines if line.startswith(f"{handle} ")), None)

    def until(self, happens) -> None:
        deadline = time.monotonic() + 15
        while not happens():
            self.assertLess(time.monotonic(), deadline, self.tmux("list-windows", "-a"))
            time.sleep(0.05)

    def test_c2_a_session_is_a_window_of_its_group_in_its_folder(self):
        first, second = self.open("pwd; exec sleep 60"), self.open(title="captain #S; 100%", group="my.app")
        self.assertTrue(self.sessions.terminal_alive(first))
        self.assertEqual(self.window(first, "#{session_name} #{window_name}"), "orchard run r1")
        self.assertEqual(self.window(second, "#{session_name} #{window_name}"), "my_app captain #S; 100%")
        self.until(lambda: str(self.root) in self.screen(first).replace("\n", ""))

    def test_an_ended_session_keeps_its_window_and_is_not_alive(self):
        handle = self.open("true")
        self.until(lambda: not self.sessions.terminal_alive(handle))
        self.assertEqual(self.window(handle, "#{pane_dead}"), "1")

    def reader(self) -> str:
        """A session that shows it is ready, then reads its lines."""
        handle = self.open("echo ready; exec cat")
        self.until(lambda: "ready" in self.screen(handle))
        return handle

    def test_a_question_of_the_start_is_left_to_the_director_who_answers_then_the_line_arrives(self):
        self.agent(f"cat <<'END'\n{TRUST_DIALOG}END\nread answer; clear; echo \"answered [$answer]\"; exec cat")
        handle = self.open("sleep 0.3; exec claude")
        for shown in ("nothing yet", "waits on « Trust this folder. »"):
            with self.assertRaisesRegex(SessionsUnavailable, shown):
                self.sessions.send_to_terminal(handle, "check your mailbox")
            self.until(lambda: "esc to cancel" in self.screen(handle))
        self.tmux("send-keys", "-t", self.pane(handle), "yes", "Enter")
        self.until(lambda: "answered [yes]" in self.screen(handle))
        self.sessions.send_to_terminal(handle, "check your mailbox")
        self.until(lambda: self.screen(handle).count("check your mailbox") == 2)

    def test_c4_a_line_typed_into_a_session_reaches_what_runs_there(self):
        handle = self.reader()
        self.sessions.send_to_terminal(handle, "-l it's $HOME #S;")
        self.until(lambda: self.screen(handle).count("-l it's $HOME #S;") == 2)  # the echo, then what `cat` read

    MODES = (("copy-mode",), ("copy-mode", "-u"), ("choose-tree",), ("clock-mode",), ("run-shell", "echo a view"))

    def test_c4_a_line_reaches_an_agent_whose_pane_the_director_left_in_a_mode(self):
        """tmux gives the keys of a pane in a mode to its own bindings, not to what runs in it."""
        for keys in ("emacs", "vi"):
            for client in (False, True):
                handle = self.open("seq 1 100; exec cat")
                self.until(lambda: "100" in self.screen(handle))
                self.tmux("set-option", "-g", "mode-keys", keys)
                if client:
                    pid, terminal = self.attached("orchard")
                    threading.Thread(target=drained, args=(terminal,), daemon=True).start()
                    self.until(lambda: self.tmux("list-clients") != "")
                for mode in self.MODES:
                    with self.subTest(keys=keys, client=client, mode=mode):
                        self.tmux(mode[0], "-t", self.pane(handle), *mode[1:])
                        self.until(lambda: self.tmux("display-message", "-p", "-t", self.pane(handle), "#{pane_in_mode}") == "1\n")
                        line = f"qg?/ {' '.join(mode)}: run `runwright check`"
                        self.sessions.send_to_terminal(handle, line)
                        self.until(lambda: self.screen(handle).count(line) == 2)
                if client:
                    self.tmux("detach-client", "-s", "=orchard")
                    os.waitpid(pid, 0)
                self.sessions.close_terminal(handle)

    def test_c4_a_shell_the_director_opens_beside_an_agent_is_not_the_agent(self):
        handle = self.reader()
        beside = self.split(handle)
        self.sessions.send_to_terminal(handle, "echo `echo run`")
        self.until(lambda: self.screen(handle).count("echo `echo run`") == 2)
        self.assertNotIn("run", self.tmux("capture-pane", "-p", "-t", beside))

        self.sessions.restart_in_terminal(handle, "echo I am $RUNWRIGHT_SESSION; exec sleep 60")
        self.until(lambda: f"I am {handle}" in self.screen(handle))
        self.sessions.restart_in_terminal(handle, "true")
        self.until(lambda: not self.sessions.terminal_alive(handle))  # although the shell beside it lives
        self.assertIn(f"{beside} 0", self.tmux("list-panes", "-a", "-F", "#{pane_id} #{pane_dead}"))

    def test_c4_closing_an_agent_leaves_the_shell_the_director_opened_beside_it(self):
        handle = self.open()
        beside = self.split(handle)
        self.sessions.close_terminal(handle)
        self.assertFalse(self.sessions.terminal_alive(handle))
        self.assertIn(f"{beside} 0", self.tmux("list-panes", "-a", "-F", "#{pane_id} #{pane_dead}"))
        self.assertIsNone(self.window(handle, "#{window_id}"))  # no list of the agents shows it any more

    def test_an_agent_whose_pane_was_closed_by_hand_is_not_alive_although_its_window_stays(self):
        handle = self.open()
        self.split(handle)
        self.tmux("kill-pane", "-t", self.pane(handle))
        self.assertFalse(self.sessions.terminal_alive(handle))

    def test_a_window_whose_panes_are_synchronised_does_not_give_the_agents_line_to_the_others(self):
        handle = self.reader()
        beside = self.split(handle)
        self.tmux("set-option", "-w", "-t", beside, "synchronize-panes", "on")
        self.sessions.send_to_terminal(handle, "check your mailbox")
        self.until(lambda: self.screen(handle).count("check your mailbox") == 2)
        self.assertNotIn("mailbox", self.tmux("capture-pane", "-p", "-t", beside))

    def split(self, handle: str) -> str:
        """The director's `prefix %`: a pane beside the agent's, which becomes the active one of the window."""
        return self.tmux("split-window", "-t", self.pane(handle), "-P", "-F", "#{pane_id}", "exec cat").strip()

    def test_c4_a_restart_replaces_the_process_in_the_same_window(self):
        handle = self.open("true")
        before = self.window(handle, "#{window_id}")
        self.until(lambda: not self.sessions.terminal_alive(handle))
        self.sessions.restart_in_terminal(handle, "echo I am $RUNWRIGHT_SESSION; exec sleep 60")
        self.until(lambda: f"I am {handle}" in self.screen(handle))
        self.assertTrue(self.sessions.terminal_alive(handle))
        self.assertEqual(self.window(handle, "#{window_id}"), before)

    def test_c1_the_agent_tool_and_the_model_are_on_the_window_and_stay_after_a_restart(self):
        handle = self.sessions.open_terminal("captain #40", "true", str(self.root), "orchard", cli="claude", model="opus")
        tool = "#{@runwright_cli} #{@runwright_model}"
        self.assertEqual(self.window(handle, tool), "claude opus")
        self.sessions.restart_in_terminal(handle, "exec sleep 60")
        self.assertEqual(self.window(handle, tool), "claude opus")
        self.assertEqual(self.window(self.open(), tool), " ")

    def test_c4_the_server_outlives_the_last_session(self):
        handles = [self.open(), self.open(group=MACHINE_GROUP)]
        for handle in handles:
            self.sessions.close_terminal(handle)
            self.sessions.close_terminal(handle)
            self.assertFalse(self.sessions.terminal_alive(handle))
        self.assertEqual(self.tmux("list-windows", "-a", "-F", "#{session_name} #{window_name}"), "machine keeper\n")

    def test_the_sessions_opened_at_the_same_instant_all_open(self):
        handles: list[str] = []
        threads = [threading.Thread(target=lambda: handles.append(self.open())) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual([self.sessions.terminal_alive(handle) for handle in handles], [True] * 8)

    def test_a_window_the_director_opens_by_hand_has_no_identity(self):
        self.open()
        self.tmux("new-window", "-d", "-t", "=orchard:", "-n", "hand", "echo \"[$RUNWRIGHT_SESSION]\"; exec sleep 60")
        self.until(lambda: "[]" in self.tmux("capture-pane", "-p", "-t", "=orchard:hand"))

    def test_c2_a_worker_reads_its_prompt_beside_its_run(self):
        self.agent('echo "$RUNWRIGHT_WORKER $# $1 $2"; cat; exec sleep 60')
        self.environ["RUNWRIGHT_SESSION"] = self.open()
        worker = self.sessions.start_worker("run:r1", "developer", "Load the skill.\n", str(self.root), "claude", "opus")
        self.assertEqual(self.window(worker.id, "#{session_name} #{window_name}"), "orchard developer r1")
        self.until(lambda: f"{worker.id} 2 --model opus\nLoad the skill." in self.screen(worker.id))
        self.sessions.stop_worker(worker.id)
        self.assertFalse(self.sessions.terminal_alive(worker.id))

    def test_c5_a_worker_that_waits_or_ends_at_its_start_is_refused(self):
        for script, said in ((f"cat <<'END'\n{TRUST_DIALOG}END\nexec sleep 60", "asks « Trust this folder\\? »"),
                             ("echo no such model; exit 1", "ended at once: no such model")):
            with self.subTest(script=script):
                self.agent(script)
                self.sessions._sleep = lambda _: self.until(self.worker_has_started)  # a loaded machine is slow
                with self.assertRaisesRegex(SessionsUnavailable, said):
                    self.sessions.start_worker("run:r1", "developer", "Go.", str(self.root), "claude", "")
                self.assertEqual(self.tmux("list-windows", "-a", "-F", "#{window_name}"), "keeper\n")

    def worker_has_started(self) -> bool:
        """The agent's session has ended, or shows its whole dialog."""
        dead = self.tmux("list-panes", "-a", "-f", "#{@runwright_agent}", "-F", "#{pane_dead}").strip()
        shown = self.tmux("capture-pane", "-p", "-J", "-t", "=machine:{end}")
        return dead == "1" or TRUST_DIALOG.strip().splitlines()[-1].strip() in shown

    def agent(self, script: str) -> None:
        """A stand-in for `claude`, first on the PATH of the server."""
        path = self.root / "claude"
        path.write_text(f"#!/bin/sh\n{script}\n")
        path.chmod(0o755)

    def test_c3_the_director_attaches_and_nothing_dies_when_their_terminal_closes(self):
        handle = self.open()
        for _ in range(2):  # a second attach shows it again
            pid, terminal = self.attached("orchard")
            self.until(lambda: self.tmux("list-clients", "-F", "#{session_name}") == "orchard\n")
            os.close(terminal)
            self.until(lambda: self.tmux("list-clients") == "")
            os.waitpid(pid, 0)
            self.assertTrue(self.sessions.terminal_alive(handle))

    def attached(self, group: str) -> tuple[int, int]:
        """A process that attaches in a terminal of its own; its pid and the other end of its terminal."""
        code = f"from runwright.adapters.tmux import Tmux; Tmux(socket={self.socket!r}).attach({group!r})"
        pid, terminal = pty.fork()
        if pid == 0:
            os.execve(sys.executable, [sys.executable, "-c", code],
                      {**self.environ, "PYTHONPATH": str(Path(__file__).resolve().parent.parent)})
        return pid, terminal


def drained(terminal: int) -> None:
    """Read what tmux draws, as a terminal application does."""
    with contextlib.suppress(OSError):
        while os.read(terminal, 4096):
            pass


if __name__ == "__main__":
    unittest.main()
