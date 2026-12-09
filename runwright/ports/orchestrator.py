"""The orchestrator port: worktrees, workers, the agents' terminals and message mailboxes (today Orca).

The addresses (`run:<id>`, `first-mate`, `captain:<project>:<milestone>`) are those of docs/architecture.md §6.
The adapter translates an address to its transport (Orca Run, terminal handle…).
"""

from dataclasses import dataclass
from typing import Protocol

from runwright.messages import Message


@dataclass
class Worker:
    id: str
    run: str  # the address of the run that launched it
    role: str
    terminal: str = ""
    status: str = "running"  # running | done | dead


class Orchestrator(Protocol):
    # mailboxes
    def open_box(self, address: str, title: str) -> None: ...
    def close_box(self, address: str) -> None: ...  # gives back the mailbox and its mail; unknown: nothing to do
    def send(self, to: str, kind: str, body: dict, sender: str) -> str: ...  # returns the message id
    def check(self, address: str, wait: bool = False, timeout: int = 0) -> list[Message]: ...  # reads without consuming
    def ack(self, address: str, message_id: str) -> None: ...
    def has_unread(self, address: str) -> bool: ...
    def unread_acked(self, address: str) -> tuple[int, str]: ...  # (acknowledged left unread, last error)
    def ask(self, run: str, body: dict, sender: str) -> str | None: ...  # worker's question: blocks, returns answer
    # worktrees
    def create_worktree(self, repo_path: str, branch: str) -> str: ...  # returns the path
    def remove_worktree(self, path: str) -> None: ...
    # workers
    def start_worker(self, run: str, role: str, prompt: str, cwd: str, cli: str, model: str) -> Worker: ...
    def worker(self, worker_id: str) -> Worker: ...
    def stop_worker(self, worker_id: str) -> None: ...
    def answer_worker(self, worker_id: str, ask_id: str, answer: str) -> None: ...
    def nudge_worker(self, worker_id: str, text: str) -> None: ...  # reask / resume
    # agent terminals (first-mate, captain, run, monitor)
    def open_folder(self, path: str) -> None: ...  # a folder where terminals can be opened (idempotent)
    def open_terminal(self, title: str, command: str, cwd: str) -> str: ...  # returns a handle
    def send_to_terminal(self, terminal: str, text: str) -> None: ...
    def terminal_alive(self, terminal: str) -> bool: ...
    def restart_in_terminal(self, terminal: str, command: str) -> None: ...  # interrupts what runs, then runs command
    def close_terminal(self, terminal: str) -> None: ...  # closes the terminal and stops what runs in it
