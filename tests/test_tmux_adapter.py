"""The tmux adapter of the sessions port, on a fake `tmux` that keeps its windows in memory (ADR 0011)."""

import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from runwright.adapters.tmux import Tmux
from runwright.ports.sessions import MACHINE_GROUP, SessionsUnavailable

HANDLE = re.compile(r"tmux:[0-9a-f]{8}")


class FakeTmux:
    """Runs `tmux <args>` in memory: its sessions and its windows; records each call and its environment."""

    def __init__(self):
        self.calls: list[list[str]] = []
        self.envs: list[dict] = []
        self.sessions: set[str] = set()
        self.windows: dict[str, dict] = {}  # window id -> {"handle", "dead", "session", "pane"}
        self.before: dict[str, object] = {}  # the first word of a command -> what happens just before it runs, once
        self.failing: set[str] = set()  # the first words of the commands that fail
        self.pane = ""  # what a new window shows
        self._born = 0

    def __call__(self, args, socket, env):
        self.calls.append(args)
        self.envs.append(env)
        self.socket = socket
        if happening := self.before.pop(args[0], None):
            happening()
        if args[0] in self.failing:
            return 1, f"{args[0]} failed"
        return getattr(self, args[0].replace("-", "_"))(args)

    def named(self, command: str) -> list[list[str]]:
        return [call for call in self.calls if call[0] == command]

    def window_of(self, handle: str) -> dict:
        return next(window for window in self.windows.values() if window["handle"] == handle)

    def stop(self) -> None:
        """The server dies; the ids of the next one start again at @0."""
        self.sessions, self.windows, self._born = set(), {}, 0

    def has_session(self, args):
        return (0, "") if option(args, "-t").removeprefix("=") in self.sessions else (1, "no such session")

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
        window_id = f"@{self._born}"
        self._born += 1
        self.windows[window_id] = {"handle": "", "dead": 0, "session": session, "pane": self.pane}
        return 0, f"{window_id}\n"

    def set_option(self, args):
        self.windows[option(args, "-t")]["handle"] = args[args.index("@runwright") + 1]
        return 0, ""

    def set_environment(self, args):
        return 0, ""

    def kill_window(self, args):
        gone = self.windows.pop(option(args, "-t"), None) is None
        return (1, "no such window") if gone else (0, "")

    def send_keys(self, args):
        return 0, ""

    def respawn_pane(self, args):
        self.windows[option(args, "-t")]["dead"] = 0
        return 0, ""

    def capture_pane(self, args):
        return 0, self.windows[option(args, "-t")]["pane"]

    def list_windows(self, args):
        if not self.sessions:
            return 1, "whatever this version of tmux says without a server"
        return 0, "".join(f"{window['handle']} {window['dead']} {window_id} {window['session']}\n"
                          for window_id, window in self.windows.items())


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
        starts = [call for call in self.tmux.named("new-session") if option(call, "-s") == MACHINE_GROUP]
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
        self.assertEqual({window["handle"] for window in self.tmux.windows.values()}, {"", first, second})

    def test_a_window_opened_by_hand_in_a_group_does_not_inherit_the_identity_of_its_first_agent(self):
        self.open()
        self.open()
        self.assertEqual(self.tmux.named("set-environment"),
                         [["set-environment", "-t", "=orchard", "-u", "RUNWRIGHT_SESSION"]])

    def test_a_window_that_cannot_be_marked_is_closed_and_refused(self):
        self.tmux.failing = {"set-option"}
        with self.assertRaisesRegex(SessionsUnavailable, "set-option failed"):
            self.open()
        self.assertEqual([window["session"] for window in self.tmux.windows.values()], ["machine"])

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
        self.assertEqual(self.tmux.window_of(handle)["session"], "orchard")

    def test_what_tmux_says_when_it_opens_nothing_is_told(self):
        self.tmux.failing = {"new-session"}
        with self.assertRaisesRegex(SessionsUnavailable, "new-session failed"):
            self.open()

    def test_c1_without_tmux_the_refusal_names_the_fix(self):
        with mock.patch("runwright.adapters.tmux.subprocess.run", side_effect=FileNotFoundError("tmux")), \
                self.assertRaisesRegex(SessionsUnavailable, "tmux was not found on PATH: install tmux 3.2 or later"):
            Tmux().open_terminal("run r1", "runwright run r1", self.cwd, "orchard")


class AliveTest(TmuxCase):
    def test_c4_a_session_is_alive_while_its_process_runs(self):
        handle = self.open()
        self.assertTrue(self.sessions.terminal_alive(handle))
        self.tmux.window_of(handle)["dead"] = 1  # `remain-on-exit`: the window stays, with its last screen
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


class CloseTest(TmuxCase):
    def test_c4_closing_a_session_removes_its_window_and_can_be_repeated(self):
        kept, closed = self.open(), self.open()
        self.sessions.close_terminal(closed)
        self.sessions.close_terminal(closed)
        self.assertEqual({window["handle"] for window in self.tmux.windows.values()}, {"", kept})
        self.assertEqual(len(self.tmux.named("kill-window")), 1)

    def test_a_dead_session_is_closed_too(self):
        handle = self.open()
        self.tmux.window_of(handle)["dead"] = 1
        self.sessions.close_terminal(handle)
        self.assertEqual({window["handle"] for window in self.tmux.windows.values()}, {""})

    def test_a_window_that_goes_in_between_and_a_missing_server_are_not_errors(self):
        handle = self.open()
        self.tmux.before["kill-window"] = self.tmux.windows.clear
        self.sessions.close_terminal(handle)
        self.tmux.stop()
        self.sessions.close_terminal(handle)

    def test_a_window_tmux_does_not_close_is_said(self):
        handle = self.open()
        self.tmux.failing = {"kill-window"}
        with self.assertRaisesRegex(SessionsUnavailable, "kill-window failed"):
            self.sessions.close_terminal(handle)


class TypeTest(TmuxCase):
    def setUp(self):
        super().setUp()
        self.handle = self.open()
        self.window_id = list(self.tmux.windows)[-1]

    def test_c4_the_line_is_typed_then_entered_in_a_second_call_after_a_pause(self):
        self.sleep = lambda seconds: self.tmux.calls.append(["sleep", seconds])
        self.sessions.send_to_terminal(self.handle, "check your mailbox")
        self.assertEqual(self.tmux.calls[-3:], [
            ["send-keys", "-t", self.window_id, "-l", "--", "check your mailbox"], ["sleep", 0.5],
            ["send-keys", "-t", self.window_id, "Enter"]])

    def test_a_text_is_typed_as_it_is_whatever_it_looks_like(self):
        for text, typed in (("-l Enter", "-l Enter"), ("two\nlines", "two lines"), ("stop;", "stop\\;")):
            with self.subTest(text=text):
                self.sessions.send_to_terminal(self.handle, text)
                self.assertEqual(self.tmux.named("send-keys")[-2][-3:], ["-l", "--", typed])

    def test_nothing_is_typed_into_a_session_that_is_gone_or_ended(self):
        self.tmux.window_of(self.handle)["dead"] = 1
        for handle in (self.handle, "tmux:00000000"):
            with self.subTest(handle=handle), self.assertRaisesRegex(SessionsUnavailable, f"session {handle} is gone"):
                self.sessions.send_to_terminal(handle, "hello")
        self.assertEqual(self.tmux.named("send-keys"), [])

    def test_a_line_tmux_does_not_type_is_said(self):
        self.tmux.failing = {"send-keys"}
        with self.assertRaisesRegex(SessionsUnavailable, "send-keys failed"):
            self.sessions.send_to_terminal(self.handle, "hello")


class RestartTest(TmuxCase):
    def test_c4_a_restart_replaces_what_runs_and_keeps_the_window_and_the_handle(self):
        handle = self.open("monitor", "runwright monitor", MACHINE_GROUP)
        self.sessions.restart_in_terminal(handle, "runwright monitor")
        self.assertEqual(self.tmux.named("respawn-pane"), [
            ["respawn-pane", "-k", "-t", "@1", "-e", f"RUNWRIGHT_SESSION={handle}", "runwright monitor"]])
        self.assertTrue(self.sessions.terminal_alive(handle))

    def test_an_ended_session_is_restarted_in_its_window(self):
        handle = self.open()
        self.tmux.window_of(handle)["dead"] = 1
        self.sessions.restart_in_terminal(handle, "runwright monitor")
        self.assertTrue(self.sessions.terminal_alive(handle))

    def test_a_restart_that_does_not_happen_is_said(self):
        with self.assertRaisesRegex(SessionsUnavailable, "session tmux:00000000 is gone"):
            self.sessions.restart_in_terminal("tmux:00000000", "runwright monitor")
        handle = self.open()
        self.tmux.failing = {"respawn-pane"}
        with self.assertRaisesRegex(SessionsUnavailable, "respawn-pane failed"):
            self.sessions.restart_in_terminal(handle, "runwright monitor")


TRUST_DIALOG = """
────────────────────────────────────────
 Trust this folder?

 /r/app
 ❯ No, exit
   Yes, I trust this folder
"""
BYPASS_DIALOG = """
  WARNING: Claude Code running in Bypass Permissions mode

  ❯ No, exit
    Yes, I accept
"""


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
        self.assertEqual(self.tmux.window_of(self.start().id)["session"], "my_app")

    def test_a_run_played_outside_the_factory_opens_its_workers_beside_the_machines_agents(self):
        for handle in (None, "tmux:00000000"):
            with self.subTest(handle=handle):
                self.environ.update({"RUNWRIGHT_SESSION": handle} if handle else {})
                self.assertEqual(self.tmux.window_of(self.start().id)["session"], "machine")

    def test_c5_a_worker_that_waits_on_a_question_is_closed_and_the_question_is_named_with_its_fix(self):
        for pane, words in ((TRUST_DIALOG, ("« Trust this folder? »", self.cwd, "runwright trust")),
                            (TRUST_DIALOG.replace("folder?", "repository?"), ("« Trust this repository? »", "runwright trust")),
                            (BYPASS_DIALOG, ("Bypass Permissions mode", "skipDangerousModePermissionPrompt"))):
            with self.subTest(pane=pane):
                self.tmux.pane = pane
                with self.assertRaises(SessionsUnavailable) as refused:
                    self.start()
                for word in words:
                    self.assertIn(word, str(refused.exception))
                self.assertEqual({window["session"] for window in self.tmux.windows.values()}, {"machine"})
                self.assertEqual(len(self.tmux.windows), 1)
                self.assertEqual(list(self.prompts.iterdir()), [])
        self.assertNotIn("runwright trust", str(refused.exception))  # the mode's question has its own fix
        self.assertEqual(self.slept, [4, 4, 4])

    def test_a_worker_whose_prompt_quotes_a_question_works(self):
        self.tmux.pane = "❯ Fix « Trust this folder? »: Trust this folder?\n  Is « Trust this repository? » asked?"
        self.assertTrue(self.sessions.terminal_alive(self.start().id))

    def test_c5_a_worker_whose_session_ends_at_once_is_refused_with_its_last_words(self):
        self.sleep = lambda _: self.tmux.windows["@1"].update(dead=1, pane="zsh: command not found: claude\n\n")
        with self.assertRaisesRegex(SessionsUnavailable, "ended at once.*command not found: claude"):
            self.start()
        self.assertEqual((len(self.tmux.windows), list(self.prompts.iterdir())), (1, []))

    def test_c5_a_worker_is_refused_in_a_folder_that_does_not_exist(self):
        with self.assertRaisesRegex(SessionsUnavailable, "/gone does not exist"):
            self.start(cwd=f"{self.cwd}/gone")
        self.assertEqual((self.tmux.named("new-window"), list(self.prompts.glob("*"))), ([], []))

    def test_a_cli_nobody_tried_is_refused(self):
        with self.assertRaisesRegex(SessionsUnavailable, "cli 'codex' is not supported yet: only claude was tried"):
            self.start(cli="codex")
        self.assertEqual(self.tmux.calls, [])

    def test_a_stopped_worker_leaves_neither_window_nor_prompt(self):
        worker = self.start()
        self.sessions.stop_worker(worker.id)
        self.assertEqual((len(self.tmux.windows), list(self.prompts.iterdir())), (1, []))

    def test_a_worker_already_gone_is_stopped_in_silence(self):
        worker = self.start()
        self.tmux.stop()
        self.sessions.stop_worker(worker.id)
        self.sessions.stop_worker(worker.id)
        self.assertEqual(list(self.prompts.iterdir()), [])

    def test_c4_a_nudge_is_typed_into_the_workers_session(self):
        self.sessions.nudge_worker(self.start().id, "are you there?")
        self.assertEqual(self.tmux.named("send-keys")[0][-1], "are you there?")

    def test_a_worker_that_is_gone_is_nudged_for_nothing(self):
        """Its silence goes on, and the run escalates `worker.dead`: a refusal here would end the run instead."""
        worker = self.start()
        self.sessions.stop_worker(worker.id)
        self.sessions.nudge_worker(worker.id, "are you there?")
        self.assertEqual(self.tmux.named("send-keys"), [])


class TrustsTest(TmuxCase):
    def test_c5_the_trust_is_read_with_the_environment_of_the_sessions(self):
        with mock.patch("runwright.tool_trust.status", return_value="untrusted") as status:
            self.assertEqual(self.sessions.trusts("claude", "/r/app"), "untrusted")
        status.assert_called_once_with("claude", "/r/app", environ=self.environ)


if __name__ == "__main__":
    unittest.main()
