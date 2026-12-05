"""Le port orchestrator : worktrees, workers, terminaux des agents et boîtes de messages (aujourd'hui Orca).

Les adresses (`run:<id>`, `first-mate`, `captain:<projet>:<milestone>`) sont celles de docs/architecture.md §6.
L'adapter traduit une adresse vers son transport (Run Orca, handle de terminal…).
"""

from dataclasses import dataclass
from typing import Protocol

from runwright.messages import Message


@dataclass
class Worker:
    id: str
    run: str  # l'adresse du run qui l'a lancé
    role: str
    terminal: str = ""
    status: str = "running"  # running | done | dead


class Orchestrator(Protocol):
    # boîtes
    def open_box(self, address: str, title: str) -> None: ...
    def close_box(self, address: str) -> None: ...  # rend la boîte et son courrier ; inconnue : rien à faire
    def send(self, to: str, kind: str, body: dict, sender: str) -> str: ...  # rend l'id du message
    def check(self, address: str, wait: bool = False, timeout: int = 0) -> list[Message]: ...  # lit sans consommer
    def ack(self, address: str, message_id: str) -> None: ...
    def has_unread(self, address: str) -> bool: ...
    def unread_acked(self, address: str) -> tuple[int, str]: ...  # (acquittés restés non lus, dernière erreur)
    def ask(self, run: str, body: dict, sender: str) -> str | None: ...  # question d'un worker : bloque, rend la réponse
    # worktrees
    def create_worktree(self, repo_path: str, branch: str) -> str: ...  # rend le chemin
    def remove_worktree(self, path: str) -> None: ...
    # workers
    def start_worker(self, run: str, role: str, prompt: str, cwd: str, cli: str, model: str) -> Worker: ...
    def worker(self, worker_id: str) -> Worker: ...
    def stop_worker(self, worker_id: str) -> None: ...
    def answer_worker(self, worker_id: str, ask_id: str, answer: str) -> None: ...
    def nudge_worker(self, worker_id: str, text: str) -> None: ...  # reask / resume
    # terminaux des agents (first-mate, captain, run, monitor)
    def open_folder(self, path: str) -> None: ...  # un dossier où ouvrir des terminaux (idempotent)
    def open_terminal(self, title: str, command: str, cwd: str) -> str: ...  # rend un handle
    def send_to_terminal(self, terminal: str, text: str) -> None: ...
    def terminal_alive(self, terminal: str) -> bool: ...
    def restart_in_terminal(self, terminal: str, command: str) -> None: ...  # interrompt ce qui tourne, puis lance la commande
    def close_terminal(self, terminal: str) -> None: ...  # ferme le terminal et arrête ce qui y tourne
