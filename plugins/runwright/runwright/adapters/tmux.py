"""The tmux adapter of the sessions port: a session is a window of Runwright's own tmux server (ADR 0011).

The server has its own socket: the director's tmux sessions never meet it. A group is a tmux session, `machine` or the
name of a project. An agent is found again by the handle Runwright mints and writes on its pane, never by an id, which a
new server gives again, nor by a name, which is the director's. What is typed, read, restarted or closed is that pane,
whatever the director opened beside it; the handle is on the window too, for who lists the windows.
"""

import os
import re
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
CLI_OPTION, MODEL_OPTION = "@runwright_cli", "@runwright_model"  # on the window: what the bridge says of the agent
WINDOW_OPTION, PANE_OPTION = "@runwright", "@runwright_agent"  # two names: a pane reads the options of its window
CALLERS_TMUX = ("TMUX", "TMUX_PANE")  # the tmux Runwright is called from is never the factory's
PANE_FORMAT = f"#{{{PANE_OPTION}}} #{{pane_dead}} #{{pane_id}} #{{session_name}}"
KEEPER = "exec sleep 2147483647"  # a server whose last window closes exits
SERVER_OPTIONS = (("remain-on-exit", "on"),  # a session that ended keeps its last screen, until its window is closed
                  ("detach-on-destroy", "off"), ("automatic-rename", "off"), ("allow-rename", "off"))
ANSWER_SECONDS = 10  # beyond that, tmux waits for something nobody will give it
ENTER_PAUSE = 0.5  # seconds between a text and its Enter: together, the Enter is sometimes swallowed
START_CHECK_SECONDS = 4  # what an agent's CLI takes to show its first screen
LET_IT_TRUST = "let it trust the repository once (`runwright trust --project <its project>`), then retry"
START_QUESTIONS = {  # what stops an agent's CLI at its start -> its fix; the table grows as questions are met
    "Trust this repository?": LET_IT_TRUST, "Trust this folder?": LET_IT_TRUST,
    "Do you trust the files in this folder?": LET_IT_TRUST,
    "WARNING: Claude Code running in Bypass Permissions mode":
        'accept the mode once: set "skipDangerousModePermissionPrompt": true in ~/.claude/settings.json, then retry',
    "No, exit": "answer it once in that folder, in your own terminal, then retry"}  # last: the line of the question is cut
REFUSAL_CHOICE = re.compile(r"(❯\s*)?(\d\.\s*)?No, exit")  # selected by default: an Enter typed there ends the agent
LAST_WORDS = 3  # lines told of a worker whose session ended at once


@dataclass
class _Pane:
    id: str
    alive: bool
    session: str


def call(args: list[str], socket: str, env: dict) -> tuple[int, str]:
    """Run `tmux <args>` on the socket; return its exit code and what it wrote."""
    try:
        done = subprocess.run(["tmux", "-L", socket, *args], capture_output=True, encoding="utf-8", errors="replace",
                              env=env, timeout=ANSWER_SECONDS)
    except subprocess.TimeoutExpired:
        raise SessionsUnavailable(f"tmux did not answer within {ANSWER_SECONDS} seconds: {shlex.join(args)[:90]}") from None
    except FileNotFoundError:
        raise SessionsUnavailable(f"tmux was not found on PATH: {INSTALL_TMUX}") from None
    return done.returncode, done.stdout or done.stderr


def outside_tmux(environ) -> dict[str, str]:
    """The environment of a call to tmux, which would otherwise aim at the caller's own server."""
    return {name: value for name, value in environ.items() if name not in CALLERS_TMUX}


class Tmux:
    def __init__(self, socket: str = SOCKET, run=call, sleep=time.sleep, prompts: Path | None = None,
                 permission_mode: str = "", environ=os.environ):
        self._socket, self._run, self._sleep = socket, run, sleep
        self._prompts, self._permission_mode, self._environ = prompts, permission_mode, environ

    # ---------- the sessions ----------

    def open_terminal(self, title: str, command: str, cwd: str, group: str, cli: str = "", model: str = "") -> str:
        """Open a window that runs `command` in the tmux session of the group; return its handle."""
        handle = _new_handle()
        self._open_window(title, command, cwd, _session_name(group), {"RUNWRIGHT_SESSION": handle}, cli, model)
        return handle

    def send_to_terminal(self, terminal: str, text: str) -> None:
        """Type one line and enter it; a session at work reads it at its next turn."""
        pane = self._panes().get(terminal)
        if pane is None or not pane.alive:
            raise SessionsUnavailable(f"session {terminal} is gone")
        self._type(terminal, pane, ["-l", "--", " ".join(text.splitlines())])
        self._sleep(ENTER_PAUSE)
        self._type(terminal, pane, ["Enter"])

    def restart_in_terminal(self, terminal: str, command: str) -> None:
        """Replace what runs in the pane, ended or not; the window and the handle stay."""
        pane = self._panes().get(terminal)
        if pane is None:
            raise SessionsUnavailable(f"session {terminal} is gone")
        self._act_on(terminal, ["respawn-pane", "-k", "-t", pane.id, "-e", f"RUNWRIGHT_SESSION={terminal}", command])

    def terminal_alive(self, terminal: str) -> bool:
        pane = self._panes().get(terminal)
        return pane is not None and pane.alive

    def close_terminal(self, terminal: str) -> None:
        """Close the agent's pane, and its window with it unless the director opened something beside it."""
        pane = self._panes().get(terminal)
        if pane is None:
            return
        code, output = self._call(["set-option", "-w", "-u", "-t", pane.id, WINDOW_OPTION], ["kill-pane", "-t", pane.id])
        if code != 0 and terminal in self._panes():
            raise SessionsUnavailable(f"tmux could not close the session {terminal}: {output.strip()}")

    def attach(self, group: str) -> int:
        """Show the group's windows on the caller's terminal until they leave, which stops nothing."""
        if not sys.stdin.isatty():
            raise SessionsUnavailable("attach needs a terminal: run it in your own terminal application")
        session = _session_name(group)
        if not self._has_session(session):
            raise SessionsUnavailable(self._why_not_open(session))
        return subprocess.call(["tmux", "-L", self._socket, "attach-session", "-t", f"={session}"],
                               env=outside_tmux(self._environ))

    # ---------- the workers ----------

    def start_worker(self, run: str, role: str, prompt: str, cwd: str, cli: str, model: str) -> Worker:
        """Open an agent's CLI on its prompt, beside the run that starts it; refuse one that cannot start."""
        _check_cli(cli)
        _check_folder(cwd)
        handle, title = _new_handle(), f"{role} {run.removeprefix('run:')}"
        try:
            command = self._worker_command(cli, model, self._write_prompt(handle, prompt))
            self._open_window(title, command, cwd, self._session_of_caller(),
                              {"RUNWRIGHT_SESSION": handle, "RUNWRIGHT_WORKER": handle}, cli, model)
            self._check_start(handle, cli, cwd)
        except Exception as error:
            self._close_failed_start(handle, title, error)
            raise
        return Worker(id=handle, run=run, role=role, terminal=handle)

    def with_permission_mode(self, mode: str) -> "Tmux":
        return Tmux(self._socket, self._run, self._sleep, self._prompts, mode, self._environ)

    def stop_worker(self, worker_id: str) -> None:
        self._prompt_file(worker_id).unlink(missing_ok=True)
        self.close_terminal(worker_id)

    def nudge_worker(self, worker_id: str, text: str) -> None:
        """Type a line to a worker. One that cannot be typed is said in the run's own window and raises nothing: the
        worker's silence, which the run watches, goes on up to `worker.dead`."""
        try:
            self.send_to_terminal(worker_id, text)
        except SessionsUnavailable as error:
            print(f"warning: could not nudge the worker {worker_id}: {error}", file=sys.stderr, flush=True)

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
        pane = self._panes().get(self._environ.get("RUNWRIGHT_SESSION", ""))
        return pane.session if pane else MACHINE_GROUP

    def _check_start(self, handle: str, cli: str, cwd: str) -> None:
        self._sleep(START_CHECK_SECONDS)
        pane = self._panes().get(handle)
        if pane is None:
            raise SessionsUnavailable(f"the session of {cli} in {cwd} was closed at once")
        if not pane.alive:
            raise SessionsUnavailable(f"the session of {cli} in {cwd} ended at once: {self._last_words(pane)}")
        if question := _question_in(self._call(["capture-pane", "-p", "-J", "-t", pane.id])[1]):
            raise SessionsUnavailable(f"{cli} asks « {question} » in {cwd}: {START_QUESTIONS[question]}")

    def _close_failed_start(self, handle: str, title: str, error: Exception) -> None:
        try:
            self.stop_worker(handle)
        except SessionsUnavailable:  # nothing else knows this worker: the refusal is what leads to it
            raise SessionsUnavailable(f"{error}; its session « {title} » ({handle}) could not be closed and may still run: "
                                      "close its window") from error

    def _last_words(self, pane: _Pane) -> str:
        """The end of what the session wrote, its history included: tmux's own last line scrolls the screen."""
        written = self._call(["capture-pane", "-p", "-J", "-S", "-", "-t", pane.id])[1]
        return " / ".join([line.strip() for line in written.splitlines() if line.strip()][-LAST_WORDS:])

    # ---------- the details ----------

    def _panes(self) -> dict[str, _Pane]:
        """The panes of the agents, by handle; none when tmux lists nothing: no server runs. A group may hold what
        `splitlines` takes for the end of a line: a line that cannot be read hides no other session."""
        code, output = self._call(["list-panes", "-a", "-F", PANE_FORMAT])
        found = [line.split(" ", 3) for line in output.split("\n")] if code == 0 else []
        return {fields[0]: _Pane(fields[2], fields[1] == "0", fields[3])
                for fields in found if len(fields) == 4 and fields[0]}

    def _type(self, terminal: str, pane: _Pane, keys: list[str]) -> None:
        """tmux keeps the keys of a pane left in a mode (scrolled up, in a menu) for itself: it leaves the mode first."""
        self._check_listens(terminal, pane)
        self._act_on(terminal, ["copy-mode", "-q", "-t", pane.id], ["send-keys", "-t", pane.id, *keys])

    def _check_listens(self, terminal: str, pane: _Pane) -> None:
        """An Enter on a question of the start answers it « No, exit »; so does one typed before the CLI asks it."""
        screen = self._call(["capture-pane", "-p", "-J", "-t", pane.id])[1]
        if not screen.strip():
            raise SessionsUnavailable(f"session {terminal} has shown nothing yet: it is starting")
        if question := _question_in(screen):
            attach = "runwright attach" if pane.session == MACHINE_GROUP else f"runwright attach {pane.session}"
            raise SessionsUnavailable(f"session {terminal} waits on « {question} »: answer it in `{attach}`")

    def _act_on(self, terminal: str, *commands: list[str]) -> None:
        code, output = self._call(*commands)
        if code != 0:
            raise SessionsUnavailable(f"tmux could not reach the session {terminal}: {output.strip()}")

    def _open_window(self, title: str, command: str, cwd: str, session: str, identity: dict, cli: str,
                     model: str) -> None:
        _check_folder(cwd)
        self._ensure_server()
        variables = [word for name, value in identity.items() for word in ("-e", f"{name}={value}")]
        pane_id = self._create_window(session, ["-n", _literal(title), "-c", _literal(cwd), *variables,
                                                "-P", "-F", "#{pane_id}", command])
        self._mark(pane_id, identity["RUNWRIGHT_SESSION"], cli, model)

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
        """Create the window, and its tmux session if it is the first one; return the id of its pane.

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

    def _mark(self, pane_id: str, handle: str, cli: str, model: str) -> None:
        """Write the handle on the pane and on its window, and there the agent's tool and model; a pane that cannot carry
        it would never be found again: it is closed. Its lines stay its own, even in a window whose panes the director
        synchronises."""
        on_window = [(WINDOW_OPTION, handle), (CLI_OPTION, cli), (MODEL_OPTION, model)]
        code, output = self._call(*(["set-option", "-w", "-t", pane_id, name, value] for name, value in on_window if value),
                                  ["set-option", "-p", "-t", pane_id, PANE_OPTION, handle],
                                  ["set-option", "-p", "-t", pane_id, "synchronize-panes", "off"])
        if code != 0:
            self._call(["kill-pane", "-t", pane_id])
            raise SessionsUnavailable(f"tmux could not mark the pane {pane_id}: {output.strip()}")

    def _call(self, *commands: list[str]) -> tuple[int, str]:
        """Run the tmux commands in one invocation."""
        args = [word for command in commands for word in (";", *map(uncut, command))][1:]
        return self._run(args, self._socket, outside_tmux(self._environ))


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
    """The question an agent's CLI waits on at its start: its choices are the last thing shown. A conversation that quotes
    them is followed by the input box, whose border is a rule."""
    lines = [line.strip(" │") for line in screen.splitlines()]
    choices = [index for index, line in enumerate(lines) if REFUSAL_CHOICE.match(line)]
    if not choices or any("──" in line for line in lines[choices[-1]:]):
        return None
    shown = " ".join(lines)
    return next((question for question in START_QUESTIONS if question in shown))


def _literal(text: str) -> str:
    """The text of an option tmux expands as a format (`#S`, `#{...}`, `#(...)`)."""
    return text.replace("#", "##")


def uncut(word: str) -> str:
    """tmux reads a `;` at the end of an argument as the end of the command."""
    return f"{word[:-1]}\\;" if word.endswith(";") else word
