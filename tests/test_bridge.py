"""`runwright bridge` (specs/features/bridge-sidebar.md): the view's own tmux server, on a fake `tmux`, then, where tmux
is installed, on real servers of its own, never Runwright's nor the director's."""

import fcntl
import os
import pty
import re
import shutil
import struct
import sys
import tempfile
import termios
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from runwright import bridge
from runwright.adapters.tmux import Tmux, call
from runwright.cells import cells
from runwright.ports.sessions import MACHINE_GROUP, SessionsUnavailable
from runwright.terminal_window import Opened, TerminalWindows
from tests import no_real_window  # noqa: F401 (no test of this module reaches a real application)
from tests.test_tmux_adapter import commands_of, drained


class FakeServers:
    """The factory's server and the bridge's, in memory; records `(socket, args)`."""

    def __init__(self):
        self.factory_runs = True
        self.panes: dict[str, bool] = {}  # the panes of the bridge -> is it the sidebar
        self.watched = False  # a terminal shows the bridge
        self._born = 0
        self.calls: list[tuple[str, list[str]]] = []
        self.envs: list[dict] = []
        self.failing = ""  # the first word of the command that fails

    def __call__(self, args, socket, env):
        self.calls.append((socket, args))
        self.envs.append(env)
        return self.answer(args, socket)

    def answer(self, args, socket):
        words = [command[0] for command in commands_of(args)]
        if self.failing in words:
            return 1, f"{self.failing} failed"
        if words == ["kill-server"]:
            was_open, self.panes, self.watched = bool(self.panes), {}, False
            return (0, "") if was_open else (1, "no server running")
        if "list-clients" in words:
            return (0, "/dev/ttys004: bridge [120x40 xterm-256color] (attached)\n" if self.watched else "") if self.panes \
                else (1, "no server running")
        if "has-session" in words:
            return (0, "") if (self.factory_runs if socket == "runwright" else self.panes) else (1, "no server running")
        if "list-panes" in words:
            listed = "".join(f"{pane} {'yes' if sidebar else ''}\n" for pane, sidebar in self.panes.items())
            return (0, listed) if self.panes else (1, "no server running")
        if "new-session" in words or "split-window" in words:
            pane, self._born = f"%{self._born}", self._born + 1
            self.panes[pane] = ["set-option", "-p", "-t", "=bridge:.{left}", "@bridge_sidebar", "yes"] in commands_of(args)
            return 0, f"{pane}\n"
        if "kill-pane" in words:
            del self.panes[args[args.index("-t") + 1]]
        return 0, ""

    def on(self, socket: str) -> list[list[str]]:
        return [command for to, args in self.calls if to == socket for command in commands_of(args)]


class OpenBridgeTest(unittest.TestCase):
    def setUp(self):
        self.servers = FakeServers()
        self.environ = {"PATH": "/bin", "TERM_PROGRAM": "iTerm.app"}
        self.size = (120, 40)

    def open(self, terminal=True, clipboard="/usr/bin/pbcopy") -> int:
        with mock.patch("runwright.bridge.subprocess.call", return_value=0) as self.attached, \
                mock.patch("runwright.bridge.shutil.which", return_value=clipboard):
            return bridge.open_bridge(self.servers, self.environ, lambda: terminal, lambda: self.size)

    def test_c1_the_first_start_is_one_invocation_every_option_before_the_session(self):
        self.open()
        [start] = [args for _, args in self.servers.calls if "new-session" in args]
        self.assertEqual(start[:3], ["-f", "/dev/null", "start-server"])
        commands = commands_of(start)
        self.assertEqual([command[1:] for command in commands[1:-1]], [
            ["-g", "default-shell", "/bin/sh"], ["-g", "prefix", "None"], ["-g", "prefix2", "None"], ["-g", "status", "off"],
            ["-g", "mouse", "on"], ["-g", "default-terminal", "tmux-256color"], ["-s", "escape-time", "0"],
            ["-s", "extended-keys", "on"], ["-s", "set-clipboard", "on"], ["-g", "focus-events", "on"],
            ["-g", "alternate-screen", "off"], ["-g", "history-limit", "0"],
            ["-g", "pane-border-status", "top"], ["-g", "pane-border-lines", "heavy"],
            ["-g", "pane-border-format", " #[bold]#{E:@bridge_title}#[nobold] "],
            ["-g", "pane-border-style", "fg=colour240"], ["-g", "pane-active-border-style", "fg=colour173"]])
        self.assertEqual(commands[-1][:8], ["new-session", "-d", "-s", "bridge", "-x", "120", "-y", "40"])

    def test_c1_the_right_pane_attaches_to_the_factory_again_and_again_and_ends_with_it(self):
        self.open()
        [start] = [command for command in self.servers.on("runwright-bridge") if command[0] == "new-session"]
        self.assertEqual(start[-1], "while tmux -L runwright has-session 2>/dev/null; do "
                                    "env -u TMUX -u TMUX_PANE tmux -u -L runwright attach-session -t =machine || sleep 1; done; "
                                    "tmux -L runwright-bridge kill-server")

    def test_c1_the_sidebar_is_on_the_left_and_keeps_its_width(self):
        self.open()
        commands = self.servers.on("runwright-bridge")
        [split] = [command for command in commands if command[0] == "split-window"]
        self.assertEqual(split[:-1], ["split-window", "-h", "-b", "-d", "-l", "36", "-t", "%0", "-P", "-F", "#{pane_id}"])
        self.assertRegex(split[-1], r"^exec \S*python\S* \S+/bin/runwright sidebar %0$")
        self.assertIn(["set-hook", "-g", "window-layout-changed", "resize-pane -t %1 -x 36"], commands)

    def test_the_sidebar_is_marked_in_the_invocation_that_opens_it(self):
        self.open()
        [opening] = [commands_of(args) for _, args in self.servers.calls if "split-window" in args]
        left = ["-p", "-t", "=bridge:.{left}"]
        self.assertEqual(opening[1:], [["set-option", *left, "@bridge_sidebar", "yes"],
                                       ["set-option", *left, "@bridge_title", "sessions"]])

    def test_c2_a_click_gives_the_keyboard_to_the_session_and_none_of_tmuxs_own_keys_is_left(self):
        self.open()
        commands = self.servers.on("runwright-bridge")
        keys = [command[2] for command in commands if command[0] == "bind-key"]
        self.assertLess(commands.index(["unbind-key", "-a", "-T", "root"]),
                        next(index for index, command in enumerate(commands) if command[0] == "bind-key"))
        self.assertEqual(keys, ["F12", "MouseDrag1Pane", "MouseDown1Pane", "MouseDown2Pane", "MouseDown3Pane"])
        self.assertEqual(commands[-3], ["bind-key", "-n", "MouseDown3Pane",
                                        "copy-mode -q -t %0 ; select-pane -t %0 ; send-keys -M"])

    def test_c2_the_keyboard_reaches_the_sidebar(self):
        self.open()
        self.assertIn(["bind-key", "-n", "F12", "select-pane -t :.+"], self.servers.on("runwright-bridge"))

    def test_c4_a_second_bridge_shows_the_same_view(self):
        self.open()
        self.servers.calls.clear()
        self.assertEqual(self.open(), 0)
        self.assertEqual([command[0] for command in self.servers.on("runwright-bridge")], ["list-panes", "set-option", "has-session"])
        self.assertEqual(self.attached.call_args.args[0],
                         ["tmux", "-u", "-L", "runwright-bridge", "attach-session", "-t", "=bridge"])

    def test_a_bridge_that_lost_its_sidebar_gets_a_new_one(self):
        self.open()
        del self.servers.panes["%1"]
        self.servers.calls.clear()
        self.open()
        self.assertEqual(self.servers.panes, {"%0": False, "%2": True})
        self.assertNotIn("new-session", [command[0] for command in self.servers.on("runwright-bridge")])

    def test_a_bridge_that_lost_its_session_gets_a_new_one_and_a_sidebar_that_knows_it(self):
        self.open()
        del self.servers.panes["%0"]
        self.servers.calls.clear()
        self.open()
        self.assertEqual(self.servers.panes, {"%2": False, "%3": True})
        commands = self.servers.on("runwright-bridge")
        [client, sidebar] = [command for command in commands if command[0] == "split-window"]
        self.assertIn("attach-session -t =machine", client[-1])
        self.assertRegex(sidebar[-1], " sidebar %2$")

    def test_the_terminal_is_told_what_it_can_take_at_each_opening(self):
        for program, features in (("Apple_Terminal", "xterm*:title"), ("iTerm.app", "xterm*:extkeys"), (None, "xterm*:extkeys")):
            with self.subTest(program=program):
                self.environ = {"PATH": "/bin"} | ({"TERM_PROGRAM": program} if program else {})
                self.open()
                self.assertEqual(self.servers.on("runwright-bridge")[-2],
                                 ["set-option", "-s", "terminal-features[20]", features])

    def test_what_is_copied_in_a_session_goes_to_the_clipboard_where_there_is_one(self):
        self.open()
        self.assertIn(["set-option", "-s", "copy-command", "pbcopy"], self.servers.on("runwright"))
        self.servers.calls.clear()
        self.open(clipboard=None)
        self.assertEqual(self.servers.on("runwright"), [["has-session"]])

    def test_the_directors_own_tmux_never_reaches_tmux(self):
        self.environ |= {"TMUX": "/tmp/tmux-501/default,1,0", "TMUX_PANE": "%7"}
        self.open()
        for env in (*self.servers.envs, self.attached.call_args.kwargs["env"]):
            self.assertEqual(set(env), {"PATH", "TERM_PROGRAM"})

    def test_closing_the_bridge_is_no_error_a_terminal_tmux_cannot_use_is(self):
        def attached(closing: bool) -> int:
            with mock.patch("runwright.bridge.shutil.which"), mock.patch("runwright.bridge.subprocess.call") as attach:
                attach.side_effect = lambda *_, **__: (self.servers.panes.clear() if closing else None) or 1
                return bridge.open_bridge(self.servers, self.environ, lambda: True, lambda: self.size)
        self.assertEqual((attached(closing=True), attached(closing=False)), (0, 1))

    def refused(self, sentence: str, **open_) -> None:
        with self.assertRaisesRegex(SessionsUnavailable, sentence):
            self.open(**open_)
        self.attached.assert_not_called()
        self.assertEqual(self.servers.on("runwright-bridge"), [])

    def test_it_is_refused_without_a_terminal(self):
        self.refused("the bridge needs a terminal: run it in your own terminal application", terminal=False)

    def test_it_is_refused_inside_the_factory(self):
        for inside in ({"RUNWRIGHT_SESSION": "tmux:0000aaaa"}, {"TMUX": "/tmp/tmux-501/runwright,1,0"}):
            with self.subTest(inside=inside):
                self.environ = {"PATH": "/bin"} | inside
                self.refused("open the bridge from your own terminal")

    def test_it_is_refused_when_nothing_is_open(self):
        self.servers.factory_runs = False
        self.refused("nothing is open: run `runwright setup`")

    def test_it_is_refused_in_a_terminal_too_narrow_for_a_session_beside_the_list(self):
        self.size = (76, 40)
        self.refused("this terminal has 76 columns, the bridge needs 77: widen it, or use `runwright attach`")
        self.size = (77, 40)
        self.assertEqual(self.open(), 0)

    def test_a_view_tmux_cannot_build_is_said(self):
        for failing in ("new-session", "split-window", "set-hook"):
            with self.subTest(failing=failing):
                self.servers = FakeServers()
                self.servers.failing = failing
                with self.assertRaisesRegex(SessionsUnavailable, f"tmux could not open the bridge: {failing} failed"):
                    self.open()
                self.attached.assert_not_called()


class FakeWindows:
    """The terminal applications of a Mac, in memory; records what they are asked to open."""

    def __init__(self, display=True):
        self.display, self.answer = display, Opened(True, "opened in a new window")
        self.opened: list[tuple[str, list[str]]] = []

    def has_display(self) -> bool:
        return self.display

    def open(self, name: str, command: list[str], say) -> Opened:
        say(f"waiting for {name}")
        self.opened.append((name, command))
        return self.answer


class OpenInWindowTest(unittest.TestCase):
    def setUp(self):
        self.servers, self.windows, self.config = FakeServers(), FakeWindows(), {}
        environ = mock.patch.dict(os.environ, {"HOME": "/Users/ada", "RUNWRIGHT_HOME": "/Users/ada/.runwright"})
        environ.start()
        self.addCleanup(environ.stop)

    def open(self, **settings) -> Opened:
        environ = {"PATH": "/bin", "TMUX": "/tmp/tmux-501/default,1,0"}
        return bridge.open_in_window(self.config, self.windows, call=self.servers, **{"environ": environ, **settings})

    def is_open(self, watched: bool) -> None:
        self.servers.panes, self.servers.watched = {"%0": False, "%1": True}, watched

    def killed(self) -> list[str]:
        return [socket for socket, args in self.servers.calls if args == ["kill-server"]]

    def test_c1_without_a_setting_the_bridge_opens_in_the_systems_terminal(self):
        for self.config in ({}, {"bridge": {"terminal": ""}}):
            self.windows.opened.clear()
            self.assertEqual(self.open(), (True, "bridge: opened in a new window", False))
            self.assertEqual(self.windows.opened, [("Terminal", ["/Users/ada/.local/bin/runwright", "bridge"])])

    def test_c2_it_opens_in_the_terminal_of_the_director(self):
        self.config = {"bridge": {"terminal": "WezTerm"}}
        self.open()
        self.assertEqual([name for name, _ in self.windows.opened], ["WezTerm"])

    def test_c2_a_terminal_that_cannot_open_says_the_command_and_the_setting(self):
        self.windows.answer = Opened(False, "Runwright cannot open Hyper; it can open Terminal here")
        self.assertEqual(self.open(), (
            False, "bridge: Runwright cannot open Hyper; it can open Terminal here; type `runwright bridge` in your own terminal, "
                   "or set [bridge] terminal in /Users/ada/.runwright/config.toml", False))

    def test_a_setting_that_is_not_a_table_is_a_message_and_leaves_the_view_open(self):
        self.is_open(watched=False)
        for self.config in ({"bridge": "WezTerm"}, {"bridge": [{"terminal": "WezTerm"}]}):
            with self.assertRaisesRegex(SessionsUnavailable, r"`bridge` is not a table in /Users/ada/.runwright/config.toml: "
                                                             r'write \[bridge\] and, on the line below, terminal = "Terminal"'):
                self.open()
        self.assertEqual((self.windows.opened, self.killed()), ([], []))

    def test_what_is_awaited_is_told(self):
        said = []
        self.open(say=said.append)
        self.assertEqual(said, ["waiting for Terminal"])

    def test_an_application_that_fails_says_the_command_and_to_try_again(self):
        self.windows.answer = Opened(False, "Terminal did not answer", failed=True)
        self.assertEqual(self.open(), (
            False, "bridge: Terminal did not answer; then run `runwright bridge --open` again, or type `runwright bridge` "
                   "in your own terminal", True))

    def test_c3_without_a_screen_no_window_and_the_command_to_type_here(self):
        self.windows.display = False
        self.is_open(watched=False)
        self.assertEqual(self.open(), (False, "bridge: no screen here: type `runwright bridge` in this terminal", False))
        self.assertEqual((self.windows.opened, self.killed()), ([], []))

    def test_c3_without_a_screen_inside_the_factory_the_command_is_for_another_terminal(self):
        """Typed in a session the bridge shows, `runwright bridge` is refused."""
        self.windows.display = False
        for inside in ({"RUNWRIGHT_SESSION": "tmux:0000aaaa"}, {"TMUX": "/private/tmp/tmux-501/runwright,1,0"}):
            self.assertEqual(self.open(environ={"PATH": "/bin"} | inside).message,
                             "bridge: no screen here: type `runwright bridge` in your own terminal, not in this one: it is a "
                             "session the bridge shows")

    def test_a_window_opened_from_a_session_of_an_agent_is_not_taken_for_one(self):
        agent = {"PATH": "/bin", "HOME": "/Users/ada", "SHELL": "/bin/zsh", "TERM": "tmux-256color", "TERM_PROGRAM": "tmux",
                 "TMUX": "/private/tmp/tmux-501/runwright,1,0", "TMUX_PANE": "%1", "RUNWRIGHT_SESSION": "tmux:0000aaaa",
                 "RUNWRIGHT_WORKER": "tmux:0000aaaa", "RUNWRIGHT_CALLER": "first-mate", "CLAUDECODE": "1"}
        given = []

        def started(args, env):
            given.append(env)
            return 0, "\tsession = Aqua\n"

        with tempfile.TemporaryDirectory() as folder:
            for name, application in (("Terminal", "Terminal"), ("iTerm2", "iTerm"), ("WezTerm", "WezTerm"),
                                      ("Ghostty", "Ghostty"), ("kitty", "kitty")):
                Path(folder, f"{application}.app").mkdir()
                self.config = {"bridge": {"terminal": name}}
                self.windows = TerminalWindows(started, started, agent, "darwin", [folder])
                self.assertTrue(self.open(environ=agent).opened, name)
                self.assertEqual(given[-1], {"PATH": "/bin", "HOME": "/Users/ada", "SHELL": "/bin/zsh"}, name)
        with mock.patch("runwright.bridge.subprocess.call", return_value=0), mock.patch("runwright.bridge.shutil.which"):
            self.assertEqual(bridge.open_bridge(FakeServers(), given[-1], lambda: True, lambda: (80, 24)), 0)
            with self.assertRaisesRegex(SessionsUnavailable, "open the bridge from your own terminal"):
                bridge.open_bridge(FakeServers(), agent, lambda: True, lambda: (80, 24))

    def test_c4_a_bridge_somebody_looks_at_is_not_opened_twice(self):
        self.is_open(watched=True)
        self.assertEqual(self.open(), (False, "bridge: already open in a window", False))
        self.assertEqual((self.windows.opened, self.killed()), ([], []))

    def test_c1_a_bridge_nobody_looks_at_is_closed_first_so_the_new_one_starts_on_the_first_mate(self):
        self.is_open(watched=False)
        self.assertTrue(self.open().opened)
        self.assertEqual((self.killed(), len(self.windows.opened)), (["runwright-bridge"], 1))

    def test_c4_a_restart_closes_the_open_bridge_then_opens_the_new_one(self):
        self.is_open(watched=True)
        self.assertTrue(self.open(restart=True).opened)
        self.assertEqual((set(self.killed()), len(self.windows.opened)), ({"runwright-bridge"}, 1))

    def test_c4_a_restart_without_a_screen_closes_the_former_bridge_all_the_same(self):
        """Typed by hand, `runwright bridge` would otherwise show the one that runs the former code."""
        self.windows.display = False
        self.is_open(watched=True)
        self.assertEqual(self.open(restart=True).message,
                         "bridge: the former one is closed; no screen here: type `runwright bridge` in this terminal")
        self.assertEqual(self.killed(), ["runwright-bridge"])
        self.assertNotIn("closed", self.open(restart=True).message)  # none was open

    def test_c4_a_restart_that_opens_nothing_says_the_former_bridge_is_closed(self):
        self.windows.answer = Opened(False, "Terminal did not answer", failed=True)
        self.is_open(watched=True)
        self.assertTrue(self.open(restart=True).message.startswith(
            "bridge: the former one is closed; Terminal did not answer; then run"))

    def test_c4_a_restart_that_is_refused_says_the_former_bridge_is_closed_too(self):
        self.is_open(watched=True)
        self.servers.factory_runs = False
        with self.assertRaisesRegex(SessionsUnavailable, "^the former one is closed; nothing is open: "):
            self.open(restart=True)
        self.servers.factory_runs, self.config = True, {"bridge": "WezTerm"}
        self.is_open(watched=True)
        with self.assertRaisesRegex(SessionsUnavailable, "^the former one is closed; `bridge` is not a table"):
            self.open(restart=True)

    def test_no_window_is_opened_on_a_factory_that_does_not_run(self):
        self.servers.factory_runs = False
        with self.assertRaisesRegex(SessionsUnavailable, "nothing is open: run `runwright setup`"):
            self.open()
        self.assertEqual(self.windows.opened, [])

    def test_the_callers_tmux_never_reaches_tmux(self):
        self.open()
        self.assertTrue(all(env == {"PATH": "/bin"} for env in self.servers.envs))


LEFT_CLICK, MOVE = 0, 35
FRAMED_FIRST_MATE = ["╭─────────────────────────────────╮",
                     "│ ✻ first-mate                    │",
                     "│   sonnet                        │",
                     "╰─────────────────────────────────╯"]
SIDEBAR = """\
import curses, sys
from types import SimpleNamespace
from runwright import sidebar
from runwright.adapters import tmux
_, right_pane, factory, view, first_mate = sys.argv
store = SimpleNamespace(agents=lambda: [{"name": "first-mate", "terminal": first_mate}])
servers = sidebar.Factory(right_pane, tmux.call, SimpleNamespace(store=store), factory=factory, view=view)
curses.wrapper(sidebar.run, servers)
servers.close_bridge()
"""


@unittest.skipUnless(shutil.which("tmux"), "tmux is not installed")
class RealBridgeTest(unittest.TestCase):
    """Two servers of its own, in a temporary folder that also is their home, and a terminal the test types in."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="rw")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.factory, self.view = f"rw-factory-{os.getpid()}", f"rw-view-{os.getpid()}"
        self.environ = {"PATH": os.environ["PATH"], "HOME": str(self.root), "SHELL": "/bin/sh", "TMUX_TMPDIR": str(self.root),
                        "TERM": "xterm-256color", "LC_ALL": "C.UTF-8", "PYTHONPATH": str(Path(__file__).resolve().parent.parent)}
        self.addCleanup(self.tmux, self.factory, "kill-server")
        self.sessions = Tmux(socket=self.factory, sleep=lambda seconds: None, environ=self.environ)
        self.first_mate = self.open("first-mate", MACHINE_GROUP, "sonnet")
        self.developer = self.open("developer build-12-913a", "orchard", "opus")
        (self.root / "sidebar.py").write_text(SIDEBAR)

    def tmux(self, socket: str, *args) -> str:
        return call(list(args), socket, self.environ)[1]

    def open(self, title: str, group: str, model: str) -> str:
        return self.sessions.open_terminal(title, f"echo I am {title}; exec cat", str(self.root), group, "claude", model)

    def bridge(self, columns: int = 100, lines: int = 30) -> int:
        """Open the bridge in a terminal of its own; return the other end of the terminal."""
        code = (f"import sys; from runwright import bridge; sys.exit(bridge.open_bridge(factory={self.factory!r}, view={self.view!r}, "
                f"sidebar=lambda pane: f'exec {sys.executable} {self.root}/sidebar.py {{pane}} {self.factory} {self.view} "
                f"{self.first_mate}'))")
        pid, terminal = pty.fork()
        if pid == 0:
            resize(0, lines, columns)
            os.execve(sys.executable, [sys.executable, "-c", code], self.environ)
        self.left = []
        self.addCleanup(self.leave, pid)
        self.leaving = lambda: self.leave(pid)
        threading.Thread(target=drained, args=(terminal,), daemon=True).start()
        return terminal

    def leave(self, pid: int) -> int:
        """Close the bridge; return the exit code of the command that opened it."""
        if not self.left:
            self.tmux(self.view, "kill-server")
            self.left.append(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]))
        return self.left[0]

    def until(self, happens) -> None:
        deadline = time.monotonic() + 15
        while not happens():
            self.assertLess(time.monotonic(), deadline, self.tmux(self.view, "capture-pane", "-p", "-t", "=bridge:.0"))
            time.sleep(0.05)

    def rows(self) -> list[str]:
        return self.tmux(self.view, "capture-pane", "-p", "-t", "=bridge:.0").rstrip().splitlines()

    def shown(self) -> str:
        """The session the list says is shown."""
        return next((row.strip("│ ✻▪") for row in self.rows() if row.startswith("│ ")), "")

    def row(self, name: str) -> int:
        """The row of the terminal, the first one is the header's."""
        return next(number for number, row in enumerate(self.rows(), 2) if name in row)

    def header(self) -> str:
        """The header above the main area, its styles left out."""
        said = self.tmux(self.view, "display-message", "-p", "-t", "=bridge:.1", "#{E:pane-border-format}")
        return re.sub(r"#\[[^]]*\]", "", said).strip()

    def mouse(self, terminal: int, button: int, row: int) -> None:
        os.write(terminal, f"\033[<{button};6;{row}M".encode())

    def click(self, terminal: int, row: int, button: int = LEFT_CLICK) -> None:
        self.mouse(terminal, button, row)
        os.write(terminal, f"\033[<{button};6;{row}m".encode())

    def active(self) -> str:
        return self.tmux(self.view, "display-message", "-p", "-t", "=bridge:", "#{pane_index}").strip()

    def main(self) -> str:
        """The main area, as the director sees it."""
        return self.tmux(self.view, "capture-pane", "-p", "-t", "=bridge:.1")

    def screen(self, title: str) -> str:
        return self.tmux(self.factory, "capture-pane", "-p", "-t", title)

    def test_c1_c2_c3_a_click_shows_a_session_and_the_first_mate_comes_back_when_it_closes(self):
        terminal = self.bridge()
        self.until(lambda: self.rows() == ["machine", *FRAMED_FIRST_MATE,
                                           "orchard", "", "  ✻ build-12-913a developer", "    opus"])
        self.assertEqual(self.tmux(self.view, "display-message", "-p", "-t", "=bridge:.0", "#{pane_width}"), "36\n")

        self.mouse(terminal, LEFT_CLICK, self.row("developer"))
        self.until(lambda: self.shown() == "build-12-913a developer")
        self.until(lambda: self.header() == "✻ build-12-913a developer · orchard · opus")
        os.write(terminal, b"hello\r")
        self.until(lambda: self.screen("=orchard:").count("hello") == 2)  # the echo, then what `cat` read

        self.sessions.close_terminal(self.developer)
        self.until(lambda: self.rows() == ["machine", *FRAMED_FIRST_MATE])
        os.write(terminal, b"welcome back\r")
        self.until(lambda: self.screen("=machine:first-mate").count("welcome back") == 2)

    def in_window(self) -> tuple[Opened, list]:
        windows = FakeWindows()
        opened = bridge.open_in_window({}, windows, environ=self.environ, factory=self.factory, view=self.view)
        return opened, windows.opened

    def test_c4_an_open_bridge_is_known_and_closing_it_is_no_error(self):
        self.bridge()
        self.until(lambda: "first-mate" in self.shown())
        self.assertEqual(self.in_window(), (Opened(False, "bridge: already open in a window"), []))
        self.assertEqual(self.leaving(), 0)

    def test_c1_a_bridge_left_without_a_terminal_is_closed_for_the_new_window(self):
        self.tmux(self.view, "-f", "/dev/null", "new-session", "-d", "-s", "bridge", "sleep 60")
        self.addCleanup(self.tmux, self.view, "kill-server")
        opened, windows = self.in_window()
        self.assertEqual((opened.opened, len(windows)), (True, 1))
        self.assertNotEqual(call(["has-session"], self.view, self.environ)[0], 0)

    def test_c3_the_header_says_a_name_as_it_is_and_follows_a_session_chosen_inside_the_factory(self):
        captain = self.open("captain #40 #{pid} 100%H", "orchard;", "opus plan")
        self.bridge()
        self.until(lambda: self.header() == "✻ first-mate · machine · sonnet")
        windows = self.tmux(self.factory, "list-windows", "-a", "-F", "#{@runwright} #{window_id}").splitlines()
        self.tmux(self.factory, "switch-client", "-t", dict(map(str.split, windows[1:]))[captain])
        self.until(lambda: self.header() == "✻ captain #40 #{pid} 100%H · orchard; · opus_plan")
        self.assertEqual(self.shown(), "captain #40 #{pid} 100%H")

    def size_of_the_session(self) -> str:
        """The size the nested client draws for."""
        return self.tmux(self.factory, "list-clients", "-F", "#{client_width}x#{client_height}").strip()

    def test_c3_the_session_is_drawn_at_the_size_of_the_main_area_its_header_taken_off(self):
        self.bridge()
        self.until(lambda: self.shown() == "first-mate")
        self.until(lambda: self.size_of_the_session() == "63x29")  # tmux spaces the resizes it tells

    def test_the_session_has_the_size_of_its_pane_after_another_terminal_brings_a_lost_pane_back(self):
        """The resizes come one after the other while a new client starts in the pane: none may be forgotten."""
        self.bridge(200, 50)
        for lost, columns, lines in ((0, 110, 30), (1, 200, 50), (0, 90, 24), (1, 130, 40), (0, 200, 50), (1, 110, 30)):
            self.until(lambda: self.shown() == "first-mate" and "I am first-mate" in self.main())
            self.tmux(self.view, "kill-pane", "-t", f"=bridge:.{lost}")
            self.bridge(columns, lines)
            with self.subTest(lost=lost, columns=columns):
                self.until(lambda: self.size_of_the_session() == f"{columns - 37}x{lines - 1}")
                time.sleep(0.6)  # it stays so once tmux has told every resize
                self.assertEqual(self.size_of_the_session(), f"{columns - 37}x{lines - 1}")

    def test_the_list_outlives_whatever_a_name_or_a_model_holds(self):
        self.sessions.open_terminal("captain a\u2028b\x85c\x9b2J\u202ed", "exec cat", str(self.root), "orch\u2028ard",
                                    "my \ntool", "op\033[2J\nus \u2028x")
        terminal = self.bridge()
        self.until(lambda: self.shown() == "first-mate")
        self.until(lambda: any("captain" in row for row in self.rows()))
        self.click(terminal, self.row("captain"))
        self.until(lambda: self.header().startswith("▪ captain"))
        self.assertEqual(self.rows()[0], "machine")
        self.assertEqual(self.shown(), "captain abc2Jd")
        self.assertRegex(self.header(), "^▪ captain abc2Jd · orchard · op_\\[2J_us_+x$")

    def test_c2_the_frame_is_whole_around_signs_drawn_wider_than_expected(self):
        self.sessions.open_terminal("captain " + "✌" * 20, "exec cat", str(self.root), "orchard", "claude", "opus")
        terminal = self.bridge()
        self.until(lambda: any("captain" in row for row in self.rows()))
        self.click(terminal, self.row("captain"))
        self.until(lambda: self.shown().startswith("captain"))
        self.until(lambda: any(row.startswith("│") and "captain" in row for row in self.rows()))
        rows = self.rows()
        above = next(number for number, row in enumerate(rows) if "captain" in row) - 1
        self.assertEqual([row[-1:] for row in rows[above:above + 4]], ["╮", "│", "│", "╯"])

    def test_c2_the_frame_is_whole_around_a_name_with_accents_and_emojis(self):
        names = ["✅ 🚀 Ship 日本語", "e\u0301te\u0301 ❤\ufe0f 👩\u200d💻 👍🏽 🇫🇷 ⚡\ufe0f", "日本語" * 9]
        for name in names:
            self.open(f"captain {name}", "orchard", "opus")
        terminal = self.bridge()
        self.until(lambda: self.shown() == "first-mate")
        listed = [number for number, row in enumerate(self.rows(), 2) if "captain" in row]
        for name, number in zip(names, listed, strict=True):
            with self.subTest(name=name):
                self.click(terminal, number)
                self.until(lambda: self.rows()[number - 2].startswith("│ ✻ captain"))
                for row in self.rows()[number - 3:number + 1]:
                    self.assertEqual((row[-1] in "╮│╯", cells(row)), (True, 35), row)

    def test_c2_no_gesture_of_the_mouse_leaves_the_keyboard_in_the_list(self):
        terminal = self.bridge()
        self.until(lambda: self.shown() == "first-mate")
        middle, right, control, option = 1, 2, 16, 8
        for button, times in ((LEFT_CLICK, 1), (LEFT_CLICK, 2), (LEFT_CLICK, 3), (middle, 1), (right, 1), (control, 1),
                              (option + right, 1), (option, 1)):
            with self.subTest(button=button, times=times):
                for _ in range(times):
                    self.click(terminal, self.row("first-mate"), button)
                time.sleep(0.5)  # tmux waits 0.3 second before it says a double click
                self.assertEqual(self.active(), "1")
        self.assertEqual(self.tmux(self.view, "list-panes", "-t", "=bridge:", "-F", "#{pane_width}"), "36\n63\n")
        os.write(terminal, b"\033[24~")
        self.until(lambda: self.active() == "0")
        self.click(terminal, self.row("first-mate"))
        self.until(lambda: self.active() == "1")

    def test_c2_a_question_or_a_menu_left_open_is_not_answered_by_what_is_typed_in_the_next_session(self):
        terminal = self.bridge()
        self.until(lambda: self.shown() == "first-mate")

        def ask():
            os.write(terminal, b"\002&")

        def menu():
            client = self.tmux(self.factory, "list-clients", "-F", "#{client_tty}").strip()
            threading.Thread(target=self.tmux, daemon=True, args=(
                self.factory, "display-menu", "-c", client, "-t", client, "-x", "2", "-y", "9", "kill it", "y", "kill-window")).start()
        for opened, seen in ((ask, "kill-window developer"), (menu, "kill it")):
            with self.subTest(seen=seen):
                self.click(terminal, self.row("developer"))
                self.until(lambda: "I am developer" in self.main() and self.shown().endswith("developer"))
                opened()
                self.until(lambda: seen in self.main())
                self.click(terminal, self.row("first-mate"))
                self.until(lambda: "I am first-mate" in self.main())
                os.write(terminal, f"yes, {seen}\r".encode())
                self.until(lambda: self.screen("=machine:first-mate").count(f"yes, {seen}") == 2)
                self.assertTrue(self.sessions.terminal_alive(self.developer))
        self.assertNotIn("^[", self.screen("=machine:first-mate"))  # no Escape was sent to close them

    def test_c2_option_enter_reaches_the_agent_as_it_is(self):
        """Claude reads it as a new line; an Enter alone would send the message half written."""
        heard = self.root / "heard"
        (self.root / "listen.py").write_text(
            "import os, tty\ntty.setraw(0)\nprint('listening', flush=True)\n"
            f"while True:\n    with open({str(heard)!r}, 'ab') as file:\n        file.write(os.read(0, 100))\n")
        self.sessions.open_terminal("listener", f"exec {sys.executable} {self.root}/listen.py", str(self.root), MACHINE_GROUP)
        terminal = self.bridge()
        self.until(lambda: "  ▪ listener" in self.rows())
        self.click(terminal, self.row("listener"))
        self.until(lambda: "listening" in self.main())
        os.write(terminal, b"\033\r")
        time.sleep(0.2)
        os.write(terminal, b".")
        self.until(lambda: heard.exists() and heard.read_bytes().endswith(b"."))
        self.assertEqual(heard.read_bytes(), b"\033\r.")

    def test_c4_a_key_typed_right_after_a_click_is_never_a_command_of_the_list(self):
        terminal = self.bridge()
        self.until(lambda: self.shown() == "first-mate")
        for pause in (0, 0.01, 0.03, 0.05):
            self.click(terminal, self.row("developer" if self.shown() == "first-mate" else "first-mate"))
            time.sleep(pause)
            os.write(terminal, b"q")
            time.sleep(0.3)
            self.assertEqual(call(["has-session"], self.view, self.environ)[0], 0, pause)

    def test_the_list_is_whole_and_as_wide_after_the_terminal_is_resized(self):
        terminal = self.bridge()
        self.until(lambda: self.shown() == "first-mate")
        listed = self.rows()
        for columns in (*range(60, 200, 5), 90):
            resize(terminal, 30, columns)
        self.until(lambda: self.tmux(self.view, "display-message", "-p", "-t", "=bridge:", "#{window_width}") == "90\n")
        self.until(lambda: self.tmux(self.view, "display-message", "-p", "-t", "=bridge:.0", "#{pane_width}") == "36\n")
        self.until(lambda: self.rows() == listed)

    def test_c4_a_bridge_that_lost_a_pane_is_whole_again_when_it_is_opened_again(self):
        self.bridge()
        for lost in ("0", "1"):
            self.until(lambda: self.shown() == "first-mate" and "I am first-mate" in self.main())
            self.tmux(self.view, "kill-pane", "-t", f"=bridge:.{lost}")
            self.until(lambda: len(self.tmux(self.view, "list-panes", "-t", "=bridge:").splitlines()) == 1)
            self.bridge()
        self.until(lambda: self.shown() == "first-mate" and "I am first-mate" in self.main())
        self.until(lambda: self.size_of_the_session() == "63x29")  # tmux spaces the resizes it tells
        self.assertEqual(self.tmux(self.view, "list-panes", "-t", "=bridge:", "-F", "#{pane_width}"), "36\n63\n")

    def test_c5_the_line_under_the_mouse_is_lit_then_goes_out(self):
        terminal = self.bridge()
        self.until(lambda: self.shown() == "first-mate")
        lit = "\033[38;5;16m\033[48;5;250m ✻ build-12"

        def drawn() -> str:
            return self.tmux(self.view, "capture-pane", "-p", "-e", "-t", "=bridge:.0")
        self.assertNotIn(lit, drawn())
        self.mouse(terminal, MOVE, self.row("developer"))
        self.until(lambda: lit in drawn())
        self.until(lambda: lit not in drawn())

    def test_c4_closing_the_bridge_or_its_terminal_stops_no_session(self):
        for close in ("the terminal", "q"):
            terminal = self.bridge()
            self.until(lambda: self.tmux(self.view, "list-clients") != "" and self.shown() == "first-mate")
            if close == "q":
                os.write(terminal, b"\033[24~")  # F12: the sidebar has the keyboard
                self.until(lambda: self.tmux(self.view, "display-message", "-p", "-t", "=bridge:", "#{pane_index}") == "0\n")
                os.write(terminal, b"q")
                self.until(lambda: call(["has-session"], self.view, self.environ)[0] != 0)
            else:
                os.close(terminal)
                self.until(lambda: self.tmux(self.view, "list-clients") == "")
            self.assertTrue(self.sessions.terminal_alive(self.first_mate))
            self.assertTrue(self.sessions.terminal_alive(self.developer))


def resize(terminal: int, rows: int, columns: int) -> None:
    fcntl.ioctl(terminal, termios.TIOCSWINSZ, struct.pack("HHHH", rows, columns, 0, 0))


if __name__ == "__main__":
    unittest.main()
