"""Tests of `runwright/terminal_window.py`: the exact arguments of each application, never one of them started. What the
director's shell receives is read back from real shells, run on a made-up command."""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from runwright import terminal_window
from runwright.terminal_window import TerminalWindows
from tests import no_real_window

TESTS = Path(__file__).resolve().parent
DRIVES_THE_COMMANDS = re.compile(r"^\s*(from|import) .*\b(cli|bridge|terminal_window)\b|\bcli\.main\(", re.M)
ODD_HOMES = ("/Users/ada", "/Users/Ada L", "/Users/o'neil", '/Users/a"b', "/Users/a\\b", "/Users/a\\nb", "/Users/zoé",
             "/Users/$HOME `x` #;&")


class Machine:
    """The tools of a Mac, in memory: records what is run, answers what the test says."""

    def __init__(self):
        self.calls: list[list[str]] = []
        self.session, self.answer = "Aqua\n", (0, "tab 1 of window id 12\n")

    def __call__(self, args):
        self.calls.append(args)
        answer = (0, self.session) if args[0] == "launchctl" else self.answer
        if isinstance(answer, Exception):
            raise answer
        return answer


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
        return TerminalWindows(self.machine, {} if environ is None else environ, platform, [str(self.folder)])


class DisplayTest(TerminalWindowCase):
    def test_c1_a_graphical_session_of_a_mac_has_a_screen(self):
        self.assertTrue(self.windows().has_display())
        self.assertEqual(self.machine.calls, [["launchctl", "managername"]])

    def test_c3_a_machine_reached_over_ssh_or_that_is_no_mac_has_none_and_nothing_is_run(self):
        for environ in ({"SSH_CONNECTION": "10.0.0.2 1 10.0.0.1 22"}, {"SSH_TTY": "/dev/ttys001"}, {"SSH_CLIENT": "x"}):
            self.assertFalse(self.windows(environ).has_display(), environ)
        self.assertFalse(self.windows(platform="linux").has_display())
        self.assertEqual(self.machine.calls, [])

    def test_c3_a_session_without_the_screen_has_none(self):
        for session in ("Background\n", "StandardIO\n", ""):
            self.machine.session = session
            self.assertFalse(self.windows().has_display(), session)

    def test_c3_a_launchctl_that_fails_is_missing_or_never_answers_is_no_screen(self):
        def failing(args):
            return 1, "Aqua"
        self.assertFalse(TerminalWindows(failing, {}, "darwin").has_display())
        for error in (FileNotFoundError("launchctl"), subprocess.TimeoutExpired("launchctl", 30)):
            def raising(args):
                raise error
            self.assertFalse(TerminalWindows(raising, {}, "darwin").has_display())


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

    def test_a_missing_tool_is_said_never_raised(self):
        self.machine.answer = FileNotFoundError(2, "No such file or directory", "osascript")
        opened = self.windows().open("Terminal", ["x"])
        self.assertEqual((opened.opened, opened.failed), (False, True))
        self.assertIn("osascript", opened.message)


class ShellTest(TerminalWindowCase):
    """The command as real shells read it, whatever the home folder is called."""

    ARGUMENTS = "import sys; print(ascii(sys.argv[1:]))"

    def read_by(self, shell: list[str], line: str) -> str:
        return subprocess.run([*shell, line], capture_output=True, encoding="utf-8", timeout=20,
                              env={"PATH": os.environ["PATH"], "HOME": str(self.folder), "LC_ALL": "en_US.UTF-8"}).stdout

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


class RealToolTest(unittest.TestCase):
    def test_a_tool_is_waited_for_and_what_it_says_is_read(self):
        self.assertEqual(no_real_window.REAL_RUN([sys.executable, "-c", "print('é')"])[0], 0)
        self.assertEqual(no_real_window.REAL_RUN([sys.executable, "-c", "import sys; sys.exit('no')"]), (1, "no\n"))


class NoRealWindowTest(unittest.TestCase):
    def test_a_test_that_reaches_the_real_applications_fails(self):
        with self.assertRaisesRegex(AssertionError, "a test reached the real applications"):
            TerminalWindows(terminal_window.this_machine()._run, {}, "darwin").has_display()

    def test_every_module_that_drives_the_commands_is_protected(self):
        unprotected = [path.name for path in sorted(TESTS.glob("test_*.py"))
                       if DRIVES_THE_COMMANDS.search(text := path.read_text(encoding="utf-8"))
                       and "no_real_window" not in text and "from tests.test_launch import" not in text]
        self.assertEqual(unprotected, [])
        self.assertIn("no_real_window", (TESTS / "test_launch.py").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
