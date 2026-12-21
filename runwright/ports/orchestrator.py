"""The orchestrator port: worktrees, workers and the agents' terminals (today Orca).

The mail is its own port (`ports/mail.py`); a run is named here by its address, `run:<id>` (docs/architecture.md §6).
"""

from dataclasses import dataclass
from typing import Protocol


@dataclass
class Worker:
    id: str
    run: str  # the address of the run that launched it
    role: str
    terminal: str = ""
    status: str = "running"  # running | done | dead


class Orchestrator(Protocol):
    # worktrees
    def create_worktree(self, repo_path: str, branch: str) -> str: ...  # returns the path
    def remove_worktree(self, path: str) -> None: ...
    # workers
    def start_worker(self, run: str, role: str, prompt: str, cwd: str, cli: str, model: str) -> Worker: ...
    def worker(self, worker_id: str) -> Worker: ...
    def stop_worker(self, worker_id: str) -> None: ...
    def nudge_worker(self, worker_id: str, text: str) -> None: ...  # reask / resume
    # agent terminals (first-mate, captain, run, monitor)
    def open_folder(self, path: str) -> None: ...  # a folder where terminals can be opened (idempotent)
    def open_terminal(self, title: str, command: str, cwd: str) -> str: ...  # returns a handle
    def send_to_terminal(self, terminal: str, text: str) -> None: ...
    def terminal_alive(self, terminal: str) -> bool: ...
    def restart_in_terminal(self, terminal: str, command: str) -> None: ...  # interrupts what runs, then runs command
    def close_terminal(self, terminal: str) -> None: ...  # closes the terminal and stops what runs in it
