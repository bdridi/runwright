"""Opens a command in a new window of a terminal application of this Mac: which applications it knows how to open, which
are installed, and whether there is a screen. It knows nothing of what the command does.

The command always goes through the director's own shell, as if they had typed it: a window opened by an application has
neither their PATH nor their settings. When the command fails, a prompt stays below what it said.
"""

import os
import re
import shlex
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

APPLICATION_FOLDERS = ("/System/Applications/Utilities", "/Applications", "~/Applications")
ANSWER_SECONDS = 30  # beyond that, macOS is probably asking the director whether to allow it
WATCH_SECONDS = 1.5  # what a program that cannot start takes to end
SHELLS = ("zsh", "bash", "fish", "ksh", "sh")  # those that take `-l -i -c` together: tcsh does not
FALLBACK_SHELL = "/bin/zsh"
# What a window inherits of its caller: what an application started from the Dock has. The rest (the identity of an agent,
# the tmux it runs in) would follow the director into each window they open in that application afterwards.
INHERITED = ("HOME", "USER", "LOGNAME", "SHELL", "PATH", "LANG", "TMPDIR", "SSH_AUTH_SOCK")
REMOTE = ("SSH_CONNECTION", "SSH_CLIENT", "SSH_TTY")
GRAPHICAL = re.compile(r"^\tsession = Aqua$", re.M)  # in what `launchctl` says of the user's own domain, not of a service
NOT_ALLOWED = "-1743"  # AppleScript's error number, the same in every language
AUTOMATION = "System Settings > Privacy & Security > Automation"


class Opened(NamedTuple):
    opened: bool
    message: str
    failed: bool = False  # the application itself failed: neither a choice nor a setting


@dataclass(frozen=True)
class _Terminal:
    name: str  # as the setting writes it
    application: str
    arguments: Callable[[Path, list[str], str], list[str]]  # (application, command, shell) -> what opens the window
    waits: bool = True  # False for a program that may be the application itself, and lasts as long as its window


class TerminalWindows:
    """The terminal applications of a machine. `run(args, env)` waits and returns `(exit code, what was written)`;
    `spawn(args, env)` only waits to see whether it ends at once."""

    def __init__(self, run, spawn, environ=os.environ, platform: str = sys.platform, folders=APPLICATION_FOLDERS):
        self._run, self._spawn, self._environ, self._folders = run, spawn, environ, folders
        self.platform = platform

    def has_display(self) -> bool:
        """True on a Mac whose screen this user is logged in on, unless they come over SSH; nothing is tried to know it.

        `launchctl managername` would say `Background` in any pane of tmux, in front of the screen too. A pane keeps the
        variables its server or it was started with: one started over SSH has no screen, even seen later on the Mac; one
        started on the Mac has it, even seen over SSH."""
        if self.platform != "darwin" or any(self._environ.get(name) for name in REMOTE):
            return False
        try:
            code, said = self._run(["launchctl", "print", f"gui/{os.getuid()}"], self._inherited())
        except (OSError, subprocess.SubprocessError):
            return False
        return code == 0 and bool(GRAPHICAL.search(said))

    def installed(self) -> list[str]:
        """The applications it can open here, the system's own first."""
        return [terminal.name for terminal in TERMINALS if self._application(terminal)]

    def spelled(self, name: str) -> str | None:
        """The name of an application it can open here, whatever its case; None for any other."""
        return next((known for known in self.installed() if known.lower() == name.strip().lower()), None)

    def cannot_open(self, name: str) -> str:
        return f"Runwright cannot open {name}; it can open {', '.join(self.installed()) or 'no terminal application'} here"

    def open(self, name: str, command: list[str], say=lambda line: None) -> Opened:
        """Open a new window of the application on the command; what prevents it is said, never raised, and so is, before
        the wait, what is awaited."""
        terminal = next((known for known in TERMINALS if known.name == self.spelled(name)), None)
        if terminal is None:
            return Opened(False, self.cannot_open(name))
        arguments = terminal.arguments(self._application(terminal), command, self._shell())
        if terminal.waits:
            say(f"waiting for {terminal.name}, {ANSWER_SECONDS} seconds at most; if macOS asks to allow its control, allow it")
        try:
            code, said = (self._run if terminal.waits else self._spawn)(arguments, self._inherited())
        except subprocess.TimeoutExpired:
            return Opened(False, f"{terminal.name} did not answer within {ANSWER_SECONDS} seconds: macOS may be asking to "
                                 f"allow its control ({AUTOMATION})", failed=True)
        except KeyboardInterrupt:
            return Opened(False, f"{terminal.name} had not answered yet when you interrupted it", failed=True)
        except OSError as error:
            return Opened(False, f"{terminal.name} could not be opened: {error}", failed=True)
        return _outcome(terminal.name, code, said)

    def _shell(self) -> str:
        shell = self._environ.get("SHELL", "")
        return shell if os.path.basename(shell) in SHELLS else FALLBACK_SHELL

    def _inherited(self) -> dict[str, str]:
        return {name: self._environ[name] for name in INHERITED if name in self._environ}

    def _application(self, terminal: _Terminal) -> Path | None:
        places = [Path(folder).expanduser() / terminal.application for folder in self._folders]
        return next((place for place in places if place.is_dir()), None)


def _outcome(name: str, code: int, said: str) -> Opened:
    if code == 0:
        return Opened(True, f"opened in a new {name} window")
    if NOT_ALLOWED in said:
        return Opened(False, f"macOS does not allow {name} to be controlled: allow it in {AUTOMATION}", failed=True)
    return Opened(False, f"{name} could not open a window: {said.strip()}", failed=True)


def this_machine() -> TerminalWindows:
    return TerminalWindows(_run, _spawn)


# ---------- how each application opens a window ----------

def _in_terminal(application: Path, command: list[str], shell: str) -> list[str]:
    """`do script` first: `activate` alone would open a window of its own when Terminal was not running."""
    return _applescript('tell application id "com.apple.Terminal"', f"do script {_quoted(shlex.join(command))}", "activate",
                        "end tell")


def _in_iterm(application: Path, command: list[str], shell: str) -> list[str]:
    """Typed in the shell of the new window: iTerm2 runs a window's own `command` without the director's PATH."""
    return _applescript('tell application id "com.googlecode.iterm2"',
                        "set opened to (create window with default profile)",
                        f"tell current session of opened to write text {_quoted(shlex.join(command))}", "activate", "end tell")


def _in_wezterm(application: Path, command: list[str], shell: str) -> list[str]:
    return [str(application / "Contents/MacOS/wezterm"), "start", "--", *_in_the_shell(command, shell)]


def _in_ghostty(application: Path, command: list[str], shell: str) -> list[str]:
    return ["open", "-na", str(application), "--args", "-e", *_in_the_shell(command, shell)]


def _in_kitty(application: Path, command: list[str], shell: str) -> list[str]:
    return [str(application / "Contents/MacOS/kitty"), "--single-instance", *_in_the_shell(command, shell)]


TERMINALS = (_Terminal("Terminal", "Terminal.app", _in_terminal), _Terminal("iTerm2", "iTerm.app", _in_iterm),
             _Terminal("WezTerm", "WezTerm.app", _in_wezterm, waits=False),
             _Terminal("Ghostty", "Ghostty.app", _in_ghostty), _Terminal("kitty", "kitty.app", _in_kitty, waits=False))


def _in_the_shell(command: list[str], shell: str) -> list[str]:
    """For an application that runs a program, not a line typed in a shell. Its window closes with the program: a command
    that fails leaves a prompt instead, else what it said would vanish."""
    return [shell, "-l", "-i", "-c", f"{shlex.join(command)} || exec {shlex.quote(shell)} -l"]


def _applescript(*lines: str) -> list[str]:
    return ["osascript", *(word for line in lines for word in ("-e", line))]


def _quoted(text: str) -> str:
    """The text as an AppleScript string."""
    escaped = text.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


# ---------- the machine ----------

def _run(args: list[str], env: dict[str, str]) -> tuple[int, str]:
    done = subprocess.run(args, env=env, stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", errors="replace",
                          timeout=ANSWER_SECONDS)
    return done.returncode, done.stdout or done.stderr


def _spawn(args: list[str], env: dict[str, str]) -> tuple[int, str]:
    """Start a program that outlives this one, in the home folder: the current one may be a worktree soon removed. One that
    still runs after a short while has opened its window; one that ended well has asked it of the application."""
    program = subprocess.Popen(args, env=env, cwd=Path.home(), start_new_session=True, stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        code = program.wait(WATCH_SECONDS)
    except subprocess.TimeoutExpired:
        return 0, ""
    return code, f"it ended at once (exit code {code})"
