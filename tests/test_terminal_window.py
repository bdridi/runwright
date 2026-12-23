"""Tests of `runwright/terminal_window.py`: the exact arguments of each application, never one of them started. What the
director's shell receives is read back from real shells, run on a made-up command."""

import ast
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import warnings
from pathlib import Path
from unittest import mock

from runwright import bridge, terminal_window
from runwright.adapters import tmux
from runwright.terminal_window import TerminalWindows
from tests import no_real_window

TESTS = Path(__file__).resolve().parent
REACHES_THE_MACHINE = re.compile(r"runwright\.(cli|bridge|sidebar|terminal_window)\b")
PROTECTED = re.compile(r"^from tests import no_real_window\b|^from tests\.no_real_window import|^from tests\.test_launch import", re.M)
ODD_HOMES = ("/Users/ada", "/Users/Ada L", "/Users/o'neil", '/Users/a"b', "/Users/a\\b", "/Users/a\\nb", "/Users/zoé",
             "/Users/$HOME `x` #;&")


# what `launchctl print gui/<uid>` says, cut: the session in its first lines, then every service of the director
GUI_DOMAIN = """\
gui/501 = {{
\ttype = login
\tcreator = loginwindow[168]
{}\tservices = {{
\t\t     391      - \tcom.apple.UserEventAgent-Aqua
\t\tsession = Aqua
\t}}
}}
"""


class Machine:
    """The tools of a Mac, in memory: records what is run, answers what the test says."""

    def __init__(self):
        self.calls: list[list[str]] = []
        self.spawned: list[list[str]] = []
        self.envs: list[dict] = []
        self.session, self.answer = "\tsession = Aqua\n", (0, "tab 1 of window id 12\n")

    def __call__(self, args, env):
        self.calls.append(args)
        self.envs.append(env)
        answer = (0, GUI_DOMAIN.format(self.session)) if args[0] == "launchctl" else self.answer
        if isinstance(answer, BaseException):
            raise answer
        return answer

    def spawn(self, args, env):
        self.spawned.append(args)
        self.envs.append(env)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


class TerminalWindowCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder, self.machine = Path(folder.name), Machine()
        self.install("Terminal.app")

    def install(self, *applications: str) -> None:
        for application in applications:
            (self.folder / application).mkdir()

    def windows(self, environ=None, platform="darwin") -> TerminalWindows:
        return TerminalWindows(self.machine, self.machine.spawn, {} if environ is None else environ, platform, [str(self.folder)])


class DisplayTest(TerminalWindowCase):
    def test_c1_a_graphical_session_of_a_mac_has_a_screen(self):
        self.assertTrue(self.windows().has_display())
        self.assertEqual(self.machine.calls, [["launchctl", "print", f"gui/{os.getuid()}"]])

    def test_c3_a_machine_reached_over_ssh_or_that_is_no_mac_has_none_and_nothing_is_run(self):
        for environ in ({"SSH_CONNECTION": "10.0.0.2 1 10.0.0.1 22"}, {"SSH_TTY": "/dev/ttys001"}, {"SSH_CLIENT": "x"}):
            self.assertFalse(self.windows(environ).has_display(), environ)
        self.assertFalse(self.windows(platform="linux").has_display())
        self.assertEqual(self.machine.calls, [])

    def test_c1_a_pane_of_tmux_has_the_screen_of_its_mac_unless_its_server_was_started_over_ssh(self):
        pane = {"TMUX": "/private/tmp/tmux-501/runwright,1,0", "RUNWRIGHT_SESSION": "tmux:0000aaaa"}
        self.assertTrue(self.windows(pane).has_display())
        self.assertFalse(self.windows(pane | {"SSH_CONNECTION": "10.0.0.2 1 10.0.0.1 22"}).has_display())

    def test_c3_a_session_without_the_screen_has_none(self):
        for session in ("\tsession = Background\n", "\tsession = Aquarium\n", "\tlast session = Aqua\n", "\tsession = \n", ""):
            self.machine.session = session
            self.assertFalse(self.windows().has_display(), session)

    def test_c3_a_launchctl_that_fails_is_missing_or_never_answers_is_no_screen(self):
        def failing(args, env):
            return 113, GUI_DOMAIN.format("\tsession = Aqua\n")
        self.assertFalse(TerminalWindows(failing, None, {}, "darwin").has_display())
        for error in (FileNotFoundError("launchctl"), subprocess.TimeoutExpired("launchctl", 30)):
            def raising(args, env):
                raise error
            self.assertFalse(TerminalWindows(raising, None, {}, "darwin").has_display())


class TerminalTest(TerminalWindowCase):
    def test_c1_terminal_runs_the_command_in_a_new_window(self):
        opened = self.windows().open("Terminal", ["/Users/ada/.local/bin/runwright", "bridge"])
        self.assertEqual(self.machine.calls, [["osascript", "-e", 'tell application id "com.apple.Terminal"',
                                               "-e", 'do script "/Users/ada/.local/bin/runwright bridge"',
                                               "-e", "activate", "-e", "end tell"]])
        self.assertEqual(opened, (True, "opened in a new Terminal window", False))

    def test_the_command_is_quoted_for_the_shell_then_for_applescript(self):
        self.windows().open("Terminal", ["/Users/a \"b\\c/runwright", "bridge"])
        self.assertIn("""do script "'/Users/a \\"b\\\\c/runwright' bridge\"""", self.machine.calls[0])

    def test_c1_an_application_macos_forbids_to_control_is_said_with_the_setting(self):
        self.machine.answer = (1, "36:80: execution error: Terminal a reçu une erreur : non autorisé. (-1743)\n")
        self.assertEqual(self.windows().open("Terminal", ["x"]), (
            False, "macOS does not allow Terminal to be controlled: allow it in "
                   "System Settings > Privacy & Security > Automation", True))

    def test_any_other_error_is_said_as_it_is(self):
        self.machine.answer = (1, "execution error: Terminal got an error: AppleEvent handler failed. (-10000)\n")
        self.assertEqual(self.windows().open("Terminal", ["x"]), (
            False, "Terminal could not open a window: execution error: Terminal got an error: AppleEvent handler failed. "
                   "(-10000)", True))

    def test_an_application_that_never_answers_is_given_up_and_the_question_of_macos_is_named(self):
        self.machine.answer = subprocess.TimeoutExpired("osascript", 30)
        opened = self.windows().open("Terminal", ["x"])
        self.assertEqual((opened.opened, opened.failed), (False, True))
        self.assertIn("did not answer within 30 seconds: macOS may be asking to allow its control", opened.message)

    def test_a_wait_the_director_interrupts_is_said_never_raised(self):
        self.machine.answer = KeyboardInterrupt()
        self.assertEqual(self.windows().open("Terminal", ["x"]), (
            False, "Terminal had not answered yet when you interrupted it", True))

    def test_what_is_awaited_is_said_before_the_wait(self):
        said = []
        self.machine.answer = KeyboardInterrupt()
        self.windows().open("Terminal", ["x"], lambda line: said.append((line, len(self.machine.calls))))
        self.assertEqual(said, [("waiting for Terminal, 30 seconds at most; if macOS asks to allow its control, allow it", 0)])

    def test_a_missing_tool_is_said_never_raised(self):
        self.machine.answer = FileNotFoundError(2, "No such file or directory", "osascript")
        opened = self.windows().open("Terminal", ["x"])
        self.assertEqual((opened.opened, opened.failed), (False, True))
        self.assertIn("osascript", opened.message)


class OtherTerminalsTest(TerminalWindowCase):
    COMMAND = ["/Users/ada/.local/bin/runwright", "bridge"]
    IN_THE_SHELL = ["/bin/bash", "-l", "-i", "-c", "/Users/ada/.local/bin/runwright bridge || exec /bin/bash -l"]

    def setUp(self):
        super().setUp()
        self.install("iTerm.app", "WezTerm.app", "Ghostty.app", "kitty.app")

    def open(self, name: str) -> terminal_window.Opened:
        return self.windows({"SHELL": "/bin/bash"}).open(name, self.COMMAND)

    def test_c2_iterm_types_the_command_in_the_shell_of_a_new_window(self):
        self.assertEqual(self.open("iTerm2"), (True, "opened in a new iTerm2 window", False))
        self.assertEqual(self.machine.calls, [[
            "osascript", "-e", 'tell application id "com.googlecode.iterm2"',
            "-e", "set opened to (create window with default profile)",
            "-e", 'tell current session of opened to write text "/Users/ada/.local/bin/runwright bridge"',
            "-e", "activate", "-e", "end tell"]])

    def test_c2_ghostty_is_opened_with_the_command_in_the_directors_shell(self):
        self.assertEqual(self.open("Ghostty"), (True, "opened in a new Ghostty window", False))
        self.assertEqual(self.machine.calls, [["open", "-na", f"{self.folder}/Ghostty.app", "--args", "-e", *self.IN_THE_SHELL]])

    def test_c2_wezterm_and_kitty_are_started_and_not_waited_for(self):
        for name, program in (("WezTerm", ["WezTerm.app/Contents/MacOS/wezterm", "start", "--"]),
                              ("kitty", ["kitty.app/Contents/MacOS/kitty", "--single-instance"])):
            self.assertEqual(self.open(name), (True, f"opened in a new {name} window", False))
            self.assertEqual(self.machine.spawned.pop(), [f"{self.folder}/{program[0]}", *program[1:], *self.IN_THE_SHELL])
        self.assertEqual(self.machine.calls, [])

    def test_nothing_is_said_of_a_wait_when_there_is_none(self):
        for name in ("WezTerm", "kitty", "Hyper"):
            self.windows().open(name, self.COMMAND, self.fail)

    def test_c2_the_case_of_the_name_does_not_matter(self):
        for name in ("iterm2", "ITERM2", " iTerm2 "):
            self.assertEqual(self.open(name).message, "opened in a new iTerm2 window")

    def test_c2_a_terminal_it_does_not_know_or_that_is_not_installed_opens_nothing_and_says_which_it_can(self):
        (self.folder / "WezTerm.app").rmdir()
        for name in ("Hyper", "WezTerm", "Term", ""):
            self.assertEqual(self.open(name), (
                False, f"Runwright cannot open {name}; it can open Terminal, iTerm2, Ghostty, kitty here", False))
        self.assertEqual((self.machine.calls, self.machine.spawned), ([], []))

    def test_an_installed_application_without_its_program_is_said(self):
        self.machine.answer = FileNotFoundError(2, "No such file or directory", "wezterm")
        opened = self.open("WezTerm")
        self.assertEqual((opened.opened, opened.failed), (False, True))
        self.assertIn("WezTerm could not be opened: ", opened.message)

    def test_a_program_that_ends_at_once_on_an_error_is_not_said_to_be_open(self):
        self.machine.answer = (3, "it ended at once (exit code 3)")
        self.assertEqual(self.open("WezTerm"), (False, "WezTerm could not open a window: it ended at once (exit code 3)", True))

    def test_a_shell_not_known_to_take_the_options_is_replaced(self):
        for shell, used in (("/bin/tcsh", "/bin/zsh"), ("", "/bin/zsh"), ("/opt/homebrew/bin/fish", "/opt/homebrew/bin/fish")):
            self.machine.spawned.clear()
            self.windows({"SHELL": shell}).open("WezTerm", self.COMMAND)
            self.assertEqual(self.machine.spawned[0][3:5], [used, "-l"])

    def test_the_identity_of_an_agent_and_its_tmux_never_reach_the_application(self):
        caller = {"HOME": "/Users/ada", "PATH": "/bin", "SHELL": "/bin/zsh", "TMUX": "/tmp/runwright,1,0", "TMUX_PANE": "%7",
                  "RUNWRIGHT_SESSION": "tmux:0000aaaa", "RUNWRIGHT_CALLER": "first-mate", "CLAUDECODE": "1"}
        for name in ("Terminal", "iTerm2", "WezTerm", "Ghostty", "kitty"):
            self.windows(caller).open(name, self.COMMAND)
        self.assertEqual(self.machine.envs, [{"HOME": "/Users/ada", "PATH": "/bin", "SHELL": "/bin/zsh"}] * 5)


class ShellTest(TerminalWindowCase):
    """The command as real shells read it, whatever the home folder is called."""

    ARGUMENTS = "import sys; print(ascii(sys.argv[1:]))"

    def read_by(self, shell: list[str], line: str) -> str:
        return subprocess.run([*shell, line], capture_output=True, encoding="utf-8", timeout=20,
                              env={"PATH": os.environ["PATH"], "HOME": str(self.folder), "LC_ALL": "en_US.UTF-8"}).stdout

    def in_a_window_of_its_own(self, name: str, shell: str, command: list[str], typed: str = "") -> str:
        """What an application that runs a program shows, without the application."""
        self.windows({"SHELL": shell}).open(name, command)
        [arguments] = self.machine.spawned
        done = subprocess.run(arguments[arguments.index(shell):], input=typed, capture_output=True, encoding="utf-8",
                              env={"PATH": os.environ["PATH"], "HOME": str(self.folder), "LC_ALL": "en_US.UTF-8"},
                              timeout=20, start_new_session=True)
        return done.stdout

    def test_a_program_of_wezterm_or_kitty_reaches_the_command_whole(self):
        self.install("WezTerm.app")
        for shell in filter(None, map(shutil.which, ("zsh", "bash"))):
            for home in ODD_HOMES:
                with self.subTest(home=home, shell=shell):
                    self.machine.spawned.clear()
                    said = self.in_a_window_of_its_own("WezTerm", shell, [sys.executable, "-c", self.ARGUMENTS, home])
                    self.assertIn(ascii([home]), said)

    def test_a_command_that_fails_leaves_a_prompt_below_what_it_said_and_one_that_ends_well_does_not(self):
        self.install("WezTerm.app")
        for shell in filter(None, map(shutil.which, ("zsh", "bash"))):
            for code, prompt in (("print('refused'); raise SystemExit(1)", True), ("print('done')", False)):
                with self.subTest(shell=shell, code=code):
                    self.machine.spawned.clear()
                    said = self.in_a_window_of_its_own("WezTerm", shell, [sys.executable, "-c", code], "echo still $((40+2))\n")
                    self.assertEqual("still 42" in said, prompt, said)

    def test_the_command_has_the_path_of_the_directors_shell(self):
        self.install("WezTerm.app")
        (self.folder / ".zshrc").write_text("export PATH=/their/own/folder:$PATH\n")
        (self.folder / ".bash_profile").write_text("export PATH=/their/own/folder:$PATH\n")
        for shell in filter(None, map(shutil.which, ("zsh", "bash"))):
            with self.subTest(shell=shell):
                self.machine.spawned.clear()
                code = "import os; print(os.environ['PATH'])"
                self.assertIn("/their/own/folder", self.in_a_window_of_its_own("WezTerm", shell, [sys.executable, "-c", code]))

    def test_the_line_typed_in_terminal_reaches_the_command_whole(self):
        shells = [[path, *options] for name, options in (("zsh", ["-fc"]), ("bash", ["--norc", "-c"]), ("sh", ["-c"]))
                  if (path := shutil.which(name))]
        for home in ODD_HOMES:
            self.machine.calls.clear()
            self.windows().open("Terminal", [sys.executable, "-c", self.ARGUMENTS, f"{home}/runwright", "bridge"])
            [script] = [word for word in self.machine.calls[0] if word.startswith("do script ")]
            for shell in shells:
                with self.subTest(home=home, shell=shell[0]):
                    self.assertEqual(self.read_by(shell, applescript_text(script.removeprefix("do script "))),
                                     f"{ascii([f'{home}/runwright', 'bridge'])}\n")


def applescript_text(literal: str) -> str:
    """The text of an AppleScript string, read as AppleScript does: it ends at the first quote that is not escaped."""
    found = re.fullmatch(r'"((?:[^"\\]|\\.)*)"', literal)
    escapes = {"n": "\n", "t": "\t", "r": "\r"}
    return re.sub(r"\\(.)", lambda escaped: escapes.get(escaped[1], escaped[1]), found[1])


class InstalledTest(unittest.TestCase):
    def test_c1_the_applications_are_looked_for_where_macos_and_the_director_put_them(self):
        looked = []
        with mock.patch.dict(os.environ, {"HOME": "/Users/ada"}), \
                mock.patch.object(Path, "is_dir", autospec=True, side_effect=lambda path: looked.append(str(path))):
            self.assertEqual(TerminalWindows(None, None, {}, "darwin").installed(), [])
        self.assertEqual(looked[:3], ["/System/Applications/Utilities/Terminal.app", "/Applications/Terminal.app",
                                      "/Users/ada/Applications/Terminal.app"])


def reaches_the_machine(text: str) -> bool:
    """True for a module that imports, or names in a string, what can reach the command line, the bridge or a terminal."""
    named = []
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Import):
            named += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            named += [node.module or "", *(f"{node.module}.{alias.name}" for alias in node.names)]
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            named.append(node.value)
    return any(REACHES_THE_MACHINE.match(name) for name in named)


class RealToolTest(unittest.TestCase):
    def test_a_tool_that_never_answers_is_given_up(self):
        with mock.patch("runwright.terminal_window.ANSWER_SECONDS", 0.2), self.assertRaises(subprocess.TimeoutExpired):
            no_real_window.REAL_RUN([sys.executable, "-c", "import time; time.sleep(5)"], {})

    def test_a_tool_does_not_read_what_the_director_types(self):
        reading, writing = os.pipe()
        os.write(writing, b"typed\n")
        os.close(writing)
        kept = os.dup(0)
        try:
            os.dup2(reading, 0)
            said = no_real_window.REAL_RUN([sys.executable, "-c", "import sys; print(repr(sys.stdin.read()))"], {})
        finally:
            os.dup2(kept, 0)
            os.close(kept)
            os.close(reading)
        self.assertEqual(said, (0, "''\n"))

    def test_a_tool_is_waited_for_and_what_it_says_is_read(self):
        self.assertEqual(no_real_window.REAL_RUN([sys.executable, "-c", "print('yes')"], {}), (0, "yes\n"))
        self.assertEqual(no_real_window.REAL_RUN([sys.executable, "-c", "import sys; sys.exit('no')"], {}), (1, "no\n"))

    def test_a_program_that_lasts_is_not_waited_for_and_starts_in_the_home_folder_in_a_session_of_its_own(self):
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, {"HOME": home}):
            told, started = Path(home, "told"), time.monotonic()
            code = "import os, time; open('written', 'w').write(f'{os.getcwd()} {os.getsid(0) == os.getpid()}'); os.rename('written', 'told'); time.sleep(5)"
            with warnings.catch_warnings(action="ignore", category=ResourceWarning):
                self.assertEqual(no_real_window.REAL_SPAWN([sys.executable, "-c", code], {"HOME": home}), (0, ""))
            deadline = time.monotonic() + 10
            while not told.exists() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertEqual(told.read_text(), f"{os.path.realpath(home)} True")
            self.assertLess(time.monotonic() - started, 4)

    def test_a_program_that_ends_at_once_says_its_exit_code(self):
        self.assertEqual(no_real_window.REAL_SPAWN([sys.executable, "-c", "raise SystemExit(3)"], {}),
                         (3, "it ended at once (exit code 3)"))


class NoRealWindowTest(unittest.TestCase):
    def test_a_test_that_reaches_the_real_applications_fails(self):
        windows = terminal_window.this_machine()
        for real in (windows._run, windows._spawn):
            with self.assertRaisesRegex(AssertionError, "a test reached the real applications"):
                real(["osascript"], {})

    def test_tmux_asked_with_the_environment_of_the_tests_never_meets_the_directors_servers(self):
        folder = Path(os.environ["TMUX_TMPDIR"])
        self.assertEqual(folder.parent, Path(tempfile.gettempdir()))
        sockets = {path.name for path in folder.rglob("*")}  # those of the real servers of other tests, all named apart
        self.assertEqual(sockets & {tmux.SOCKET, bridge.SOCKET}, set())
        if shutil.which("tmux"):
            for socket in (tmux.SOCKET, bridge.SOCKET):
                self.assertNotEqual(tmux.call(["has-session"], socket, tmux.outside_tmux(os.environ))[0], 0, socket)

    def test_every_module_that_drives_the_commands_is_protected(self):
        texts = {path.name: path.read_text(encoding="utf-8") for path in sorted(TESTS.glob("*.py"))}
        self.assertEqual([name for name, text in texts.items() if name != "no_real_window.py"
                          and reaches_the_machine(text) and not PROTECTED.search(text)], [])
        self.assertRegex(texts["test_launch.py"], r"(?m)^from tests import no_real_window\b")

    def test_whatever_way_a_module_names_the_commands_it_is_seen(self):
        for text in ("from runwright import (actions,\n    cli)\n", "from runwright import cli as command\n", "import runwright.cli\n",
                     "from runwright.cli import main\n", "def test():\n    from runwright import bridge\n",
                     "mock.patch('runwright.cli.main')\n", "patch(f'runwright.bridge.{name}')\n"):
            self.assertTrue(reaches_the_machine(text), text)
        for text in ("from runwright import config\n", 'role["cli"]  # runwright.cli\n'):
            self.assertFalse(reaches_the_machine(text), text)


if __name__ == "__main__":
    unittest.main()
