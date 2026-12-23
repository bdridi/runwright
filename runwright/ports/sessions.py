"""The sessions port: where the agents run, can be seen and typed to (today tmux windows, ADR 0011).

A session is named by the handle `open_terminal` returns. A run is named here by its address, `run:<id>`
(docs/architecture.md §6); a worker is a session that runs an agent's CLI, and its id is its handle.
"""

from dataclasses import dataclass
from typing import Protocol

# said wherever tmux is missing or too old
INSTALL_TMUX = ("install tmux 3.8 or later (macOS: `brew install tmux`; Linux: a distribution may be behind, then "
                "build it from https://github.com/tmux/tmux/releases)")
MACHINE_GROUP = "machine"  # the group of the machine's own agents: first-mate, monitor, dashboard


class SessionsUnavailable(Exception):
    """No session can be opened or found; the message says why and how to fix it, and is displayed as it is."""


@dataclass
class Worker:
    id: str
    run: str  # the address of the run that launched it
    role: str
    terminal: str = ""
    status: str = "running"  # running | done | dead


class Sessions(Protocol):
    # the sessions of the agents: first-mate, monitor, dashboard, captains, runs
    def open_terminal(self, title: str, command: str, cwd: str, group: str, cli: str = "", model: str = "") -> str:
        """Return its handle. `cli` and `model` are the agent tool `command` runs, if any: shown, never acted on."""
    def send_to_terminal(self, terminal: str, text: str) -> None: ...
    def terminal_alive(self, terminal: str) -> bool: ...
    def restart_in_terminal(self, terminal: str, command: str) -> None: ...  # replaces what runs in it
    def close_terminal(self, terminal: str) -> None: ...  # stops what runs in it; already gone: nothing to do
    def attach(self, group: str) -> int: ...  # shows the group's sessions on the caller's terminal, until they leave
    # workers
    def start_worker(self, run: str, role: str, prompt: str, cwd: str, cli: str, model: str) -> Worker: ...
    def with_permission_mode(self, mode: str) -> "Sessions": ...  # the same sessions, whose next workers start in it
    def stop_worker(self, worker_id: str) -> None: ...
    def nudge_worker(self, worker_id: str, text: str) -> None: ...  # reask / resume
    # the agent tools
    def trusts(self, cli: str, folder: str) -> str: ...  # trusted | untrusted | unknown; only read, never given
