"""Opens a command in a new window of a terminal application of this Mac: which applications it knows how to open, which
are installed, and whether there is a screen. It knows nothing of what the command does.

The command always goes through the director's own shell, as if they had typed it: a window opened by an application has
neither their PATH nor their settings. When the command fails, a prompt stays below what it said.
"""

import os
import shlex
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

APPLICATION_FOLDERS = ("/System/Applications/Utilities", "/Applications", "~/Applications")
ANSWER_SECONDS = 30  # beyond that, macOS is probably asking the director whether to allow it
REMOTE = ("SSH_CONNECTION", "SSH_CLIENT", "SSH_TTY")
GRAPHICAL = "Aqua"  # how `launchctl` names the session that has the screen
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
    arguments: Callable[[Path, list[str]], list[str]]  # (the application, the command) -> what opens the window


class TerminalWindows:
    """The terminal applications of a machine. `run(args)` waits and returns `(exit code, what was written)`."""

    def __init__(self, run, environ=os.environ, platform: str = sys.platform, folders=APPLICATION_FOLDERS):
        self._run, self._environ, self._folders = run, environ, folders
        self.platform = platform

    def has_display(self) -> bool:
        """True in a graphical session of a Mac; nothing is tried to know it."""
        if self.platform != "darwin" or any(self._environ.get(name) for name in REMOTE):
            return False
        try:
            code, session = self._run(["launchctl", "managername"])
        except (OSError, subprocess.SubprocessError):
            return False
        return code == 0 and session.strip() == GRAPHICAL

    def open(self, name: str, command: list[str]) -> Opened:
        """Open a new window of the application on the command; what prevents it is said, never raised."""
        terminal, application = self._find(name)
        try:
            code, said = self._run(terminal.arguments(application, command))
        except subprocess.TimeoutExpired:
            return Opened(False, f"{terminal.name} did not answer within {ANSWER_SECONDS} seconds: macOS may be asking to "
                                 f"allow its control ({AUTOMATION})", failed=True)
        except OSError as error:
            return Opened(False, f"{terminal.name} could not be opened: {error}", failed=True)
        if code == 0:
            return Opened(True, f"opened in a new {terminal.name} window")
        if NOT_ALLOWED in said:
            return Opened(False, f"macOS does not allow {terminal.name} to be controlled: allow it in {AUTOMATION}", failed=True)
        return Opened(False, f"{terminal.name} could not open a window: {said.strip()}", failed=True)

    def _find(self, name: str) -> tuple[_Terminal, Path]:
        terminal = TERMINALS[0]
        return terminal, self._application(terminal)

    def _application(self, terminal: _Terminal) -> Path | None:
        places = [Path(folder).expanduser() / terminal.application for folder in self._folders]
        return next((place for place in places if place.is_dir()), None)


def this_machine() -> TerminalWindows:
    return TerminalWindows(_run)


# ---------- how each application opens a window ----------

def _in_terminal(application: Path, command: list[str]) -> list[str]:
    """`do script` first: `activate` alone would open a window of its own when Terminal was not running."""
    return _applescript('tell application id "com.apple.Terminal"', f"do script {_quoted(shlex.join(command))}", "activate",
                        "end tell")


TERMINALS = (_Terminal("Terminal", "Terminal.app", _in_terminal),)


def _applescript(*lines: str) -> list[str]:
    return ["osascript", *(word for line in lines for word in ("-e", line))]


def _quoted(text: str) -> str:
    """The text as an AppleScript string."""
    escaped = text.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


# ---------- the machine ----------

def _run(args: list[str]) -> tuple[int, str]:
    done = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", errors="replace",
                          timeout=ANSWER_SECONDS)
    return done.returncode, done.stdout or done.stderr
