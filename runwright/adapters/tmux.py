"""The tmux adapter of the sessions port: a session is a window of Runwright's own tmux server (ADR 0011).

The server has its own socket: the director's tmux sessions never meet it. A group is a tmux session, `machine` or the
name of a project. A window is found again by the handle Runwright mints and writes on it (the option `@runwright`),
never by its id, which a new server gives again, nor by its name, which is the director's.
"""

import os
import secrets
import shlex
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from runwright import tool_trust
from runwright.ports.sessions import INSTALL_TMUX, MACHINE_GROUP, SessionsUnavailable, Worker

SOCKET = "runwright"
HANDLE_OPTION = "@runwright"
CALLERS_TMUX = ("TMUX", "TMUX_PANE")  # the tmux Runwright is called from is never the factory's
WINDOW_FORMAT = f"#{{{HANDLE_OPTION}}} #{{pane_dead}} #{{window_id}} #{{session_name}}"
KEEPER = "exec sleep 2147483647"  # a server whose last window closes exits
SERVER_OPTIONS = (("remain-on-exit", "on"),  # a session that ended keeps its last screen, until its window is closed
                  ("detach-on-destroy", "off"), ("automatic-rename", "off"), ("allow-rename", "off"))
ENTER_PAUSE = 0.5  # seconds between a text and its Enter: together, the Enter is sometimes swallowed
START_CHECK_SECONDS = 4  # what an agent's CLI takes to show its first screen
LET_IT_TRUST = "let it trust the repository once (`runwright trust --project <its project>`), then retry"
START_QUESTIONS = {  # what stops an agent's CLI at its start -> its fix; the table grows as questions are met
    "Trust this repository?": LET_IT_TRUST, "Trust this folder?": LET_IT_TRUST,
    "Do you trust the files in this folder?": LET_IT_TRUST,
    "WARNING: Claude Code running in Bypass Permissions mode":
        'accept the mode once: set "skipDangerousModePermissionPrompt": true in ~/.claude/settings.json, then retry'}
LAST_WORDS = 3  # lines told of a worker whose session ended at once


@dataclass
class _Window:
    id: str
    alive: bool
    session: str


def _tmux(args: list[str], socket: str, env: dict) -> tuple[int, str]:
    """Run `tmux <args>` on the socket; return its exit code and what it wrote."""
    try:
        done = subprocess.run(["tmux", "-L", socket, *args], capture_output=True, encoding="utf-8", errors="replace",
                              env=env)
    except FileNotFoundError:
        raise SessionsUnavailable(f"tmux was not found on PATH: {INSTALL_TMUX}") from None
    return done.returncode, done.stdout or done.stderr


class Tmux:
    def __init__(self, socket: str = SOCKET, run=_tmux, sleep=time.sleep, prompts: Path | None = None,
                 permission_mode: str = "", environ=os.environ):
        self._socket, self._run, self._sleep = socket, run, sleep
        self._prompts, self._permission_mode, self._environ = prompts, permission_mode, environ

    # ---------- the sessions ----------

    def open_terminal(self, title: str, command: str, cwd: str, group: str) -> str:
        """Open a window that runs `command` in the tmux session of the group; return its handle."""
        handle = _new_handle()
        self._open_window(title, command, cwd, _session_name(group), {"RUNWRIGHT_SESSION": handle})
        return handle

    def send_to_terminal(self, terminal: str, text: str) -> None:
        """Type one line and enter it; a session at work reads it at its next turn."""
        window = self._windows().get(terminal)
        if window is None or not window.alive:
            raise SessionsUnavailable(f"session {terminal} is gone")
        self._act_on(terminal, ["send-keys", "-t", window.id, "-l", "--", " ".join(text.splitlines())])
        self._sleep(ENTER_PAUSE)
        self._act_on(terminal, ["send-keys", "-t", window.id, "Enter"])

    def restart_in_terminal(self, terminal: str, command: str) -> None:
        """Replace what runs in the window, ended or not; the window and its handle stay."""
        window = self._windows().get(terminal)
        if window is None:
            raise SessionsUnavailable(f"session {terminal} is gone")
        self._act_on(terminal, ["respawn-pane", "-k", "-t", window.id, "-e", f"RUNWRIGHT_SESSION={terminal}", command])

    def terminal_alive(self, terminal: str) -> bool:
        window = self._windows().get(terminal)
        return window is not None and window.alive

    def close_terminal(self, terminal: str) -> None:
        window = self._windows().get(terminal)
        if window is None:
            return
        code, output = self._call(["kill-window", "-t", window.id])
        if code != 0 and terminal in self._windows():
            raise SessionsUnavailable(f"tmux could not close the session {terminal}: {output.strip()}")

    def attach(self, group: str) -> int:
        """Show the group's windows on the caller's terminal until they leave, which stops nothing."""
        if not sys.stdin.isatty():
            raise SessionsUnavailable("attach needs a terminal: run it in your own terminal application")
        session = _session_name(group)
        if not self._has_session(session):
            raise SessionsUnavailable(self._why_not_open(session))
        return subprocess.call(["tmux", "-L", self._socket, "attach-session", "-t", f"={session}"], env=self._env())

    # ---------- the workers ----------

    def start_worker(self, run: str, role: str, prompt: str, cwd: str, cli: str, model: str) -> Worker:
        """Open an agent's CLI on its prompt, beside the run that starts it; refuse one that cannot start."""
        _check_cli(cli)
        _check_folder(cwd)
        handle = _new_handle()
        try:
            command = self._worker_command(cli, model, self._write_prompt(handle, prompt))
            self._open_window(f"{role} {run.removeprefix('run:')}", command, cwd, self._session_of_caller(),
                              {"RUNWRIGHT_SESSION": handle, "RUNWRIGHT_WORKER": handle})
            self._check_start(handle, cli, cwd)
        except Exception:
            self.stop_worker(handle)
            raise
        return Worker(id=handle, run=run, role=role, terminal=handle)

    def stop_worker(self, worker_id: str) -> None:
        self._prompt_file(worker_id).unlink(missing_ok=True)
        self.close_terminal(worker_id)

    def nudge_worker(self, worker_id: str, text: str) -> None:
        """Type a line to a worker; to one that is gone, nothing: its silence is what the run watches."""
        if self.terminal_alive(worker_id):
            self.send_to_terminal(worker_id, text)

    # ---------- the agent tools ----------

    def trusts(self, cli: str, folder: str) -> str:
        return tool_trust.status(cli, folder, environ=self._environ)

    # ---------- the start of a worker ----------

    def _prompt_file(self, handle: str) -> Path:
        return Path(self._prompts, f"{handle.removeprefix('tmux:')}.prompt")

    def _write_prompt(self, handle: str, prompt: str) -> Path:
        """A file, not an argument: tmux refuses a long one, and `ps` shows it."""
        path = self._prompt_file(handle)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as file:
            file.write(prompt.encode())
        return path

    def _worker_command(self, cli: str, model: str, prompt_file: Path) -> str:
        options = [("--model", model), ("--permission-mode", self._permission_mode)]
        words = [word for name, value in options if value for word in (name, shlex.quote(value))]
        return " ".join(["exec", cli, *words, "<", shlex.quote(str(prompt_file))])

    def _session_of_caller(self) -> str:
        """The tmux session of the run that starts the worker; the machine's for a run played outside the factory."""
        window = self._windows().get(self._environ.get("RUNWRIGHT_SESSION", ""))
        return window.session if window else MACHINE_GROUP

    def _check_start(self, handle: str, cli: str, cwd: str) -> None:
        self._sleep(START_CHECK_SECONDS)
        window = self._windows().get(handle)
        if window is None:
            raise SessionsUnavailable(f"the session of {cli} in {cwd} was closed at once")
        if not window.alive:
            raise SessionsUnavailable(f"the session of {cli} in {cwd} ended at once: {self._last_words(window)}")
        if question := _question_in(self._call(["capture-pane", "-p", "-J", "-t", window.id])[1]):
            raise SessionsUnavailable(f"{cli} asks « {question} » in {cwd}: {START_QUESTIONS[question]}")

    def _last_words(self, window: _Window) -> str:
        """The end of what the session wrote, its history included: tmux's own last line scrolls the screen."""
        written = self._call(["capture-pane", "-p", "-J", "-S", "-", "-t", window.id])[1]
        return " / ".join([line.strip() for line in written.splitlines() if line.strip()][-LAST_WORDS:])

    # ---------- the details ----------

    def _windows(self) -> dict[str, _Window]:
        """The windows that carry a handle, by handle; none when tmux lists nothing: no server runs."""
        code, output = self._call(["list-windows", "-a", "-F", WINDOW_FORMAT])
        found = [line.split(" ", 3) for line in output.splitlines()] if code == 0 else []
        return {handle: _Window(window_id, dead == "0", session) for handle, dead, window_id, session in found if handle}

    def _act_on(self, terminal: str, command: list[str]) -> None:
        code, output = self._call(command)
        if code != 0:
            raise SessionsUnavailable(f"tmux could not reach the session {terminal}: {output.strip()}")

    def _open_window(self, title: str, command: str, cwd: str, session: str, identity: dict) -> None:
        _check_folder(cwd)
        self._ensure_server()
        variables = [word for name, value in identity.items() for word in ("-e", f"{name}={value}")]
        window_id = self._create_window(session, ["-n", _literal(title), "-c", _literal(cwd), *variables,
                                                  "-P", "-F", "#{window_id}", command])
        self._mark(window_id, identity["RUNWRIGHT_SESSION"])

    def _why_not_open(self, session: str) -> str:
        code, output = self._call(["list-sessions", "-F", "#{session_name}"])
        if code != 0:
            return "no session is open: run `runwright setup`"
        return f"no session {session!r} is open; open: {', '.join(output.splitlines())}"

    def _ensure_server(self) -> None:
        """Start the server if it does not run: the machine's tmux session, its keeper and the options, in one go."""
        if self._has_session(MACHINE_GROUP):
            return
        options = [["set-option", "-g", name, value] for name, value in SERVER_OPTIONS]
        code, output = self._call(["new-session", "-d", "-s", MACHINE_GROUP, "-n", "keeper", KEEPER], *options)
        if code != 0 and not self._has_session(MACHINE_GROUP):  # else another process has just started it
            raise SessionsUnavailable(f"could not start Runwright's tmux server: {output.strip()}")

    def _has_session(self, name: str) -> bool:
        return self._call(["has-session", "-t", f"={name}"])[0] == 0

    def _create_window(self, session: str, options: list[str]) -> str:
        """Create the window, and its tmux session if it is the first one; return the window's id.

        Another process may open or close the same tmux session in between: the second attempt sees it."""
        for _ in range(2):
            known = self._has_session(session)
            where = ["new-window", "-d", "-t", f"={session}:"] if known else ["new-session", "-d", "-s", _literal(session)]
            code, output = self._call([*where, *options])
            if code == 0:
                if not known:
                    self._forget_identity(session)
                return output.strip()
        raise SessionsUnavailable(f"tmux could not open a window in the session {session}: {output.strip()}")

    def _forget_identity(self, session: str) -> None:
        """tmux keeps the variables of `new-session` for the next windows too: one the director opens there by hand would
        pass for the first agent."""
        self._call(["set-environment", "-t", f"={session}", "-u", "RUNWRIGHT_SESSION"])

    def _mark(self, window_id: str, handle: str) -> None:
        """Write the handle on the window; one that cannot carry it would never be found again: it is closed."""
        code, output = self._call(["set-option", "-w", "-t", window_id, HANDLE_OPTION, handle])
        if code != 0:
            self._call(["kill-window", "-t", window_id])
            raise SessionsUnavailable(f"tmux could not mark the window {window_id}: {output.strip()}")

    def _call(self, *commands: list[str]) -> tuple[int, str]:
        """Run the tmux commands in one invocation."""
        args = [word for command in commands for word in (";", *map(_uncut, command))][1:]
        return self._run(args, self._socket, self._env())

    def _env(self) -> dict[str, str]:
        return {name: value for name, value in self._environ.items() if name not in CALLERS_TMUX}


def _new_handle() -> str:
    return f"tmux:{secrets.token_hex(4)}"


def _session_name(group: str) -> str:
    """The tmux session of a group: tmux itself replaces `.` and `:`, and would not find the name it was given."""
    return group.replace(".", "_").replace(":", "_")


def _check_folder(cwd: str) -> None:
    """tmux opens a window whose folder is missing in the home folder, without a word."""
    if not os.path.isdir(cwd):
        raise SessionsUnavailable(f"the folder {cwd} does not exist: no session can be opened there")


def _check_cli(cli: str) -> None:
    if cli != "claude":
        raise SessionsUnavailable(f"cli {cli!r} is not supported yet: only claude was tried in tmux")


def _question_in(screen: str) -> str | None:
    """The known question an agent's CLI waits on: it starts its line, which a prompt that quotes it rarely does."""
    lines = [line.strip(" │") for line in screen.splitlines()]
    return next((question for question in START_QUESTIONS if any(line.startswith(question) for line in lines)), None)


def _literal(text: str) -> str:
    """The text of an option tmux expands as a format (`#S`, `#{...}`, `#(...)`)."""
    return text.replace("#", "##")


def _uncut(word: str) -> str:
    """tmux reads a `;` at the end of an argument as the end of the command."""
    return f"{word[:-1]}\\;" if word.endswith(";") else word
