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


class TrustsTest(TmuxCase):
    def test_c5_the_trust_is_read_with_the_environment_of_the_sessions(self):
        with mock.patch("runwright.tool_trust.status", return_value="untrusted") as status:
            self.assertEqual(self.sessions.trusts("claude", "/r/app"), "untrusted")
        status.assert_called_once_with("claude", "/r/app", environ=self.environ)


if __name__ == "__main__":
    unittest.main()
