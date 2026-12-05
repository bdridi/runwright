"""Le fake du port orchestrator : boîtes en mémoire et workers scriptables.

`script(role, entrées)` : à chaque `start_worker` de ce rôle, le fake dépose l'entrée suivante dans la boîte du run.
Une entrée `{"result", "summary", "data"?}` est un rapport ; `{"question", "to"}` une question (l'entrée suivante part
quand le worker reçoit sa réponse) ; `{"silent": True}` ne dépose rien.
"""

import re
from datetime import datetime, timezone

from runwright.messages import Message
from runwright.ports.orchestrator import Worker


class FakeOrchestrator:
    def __init__(self):
        self.boxes: dict[str, list[Message]] = {}
        self.sent: list[Message] = []
        self.started: list[dict] = []
        self.answers: list[tuple[str, str, str]] = []
        self.asked: list[dict] = []
        self.answers_to_ask: list[str] = []  # les réponses que `ask` rend, dans l'ordre (rien -> None)
        self.nudges: list[tuple[str, str]] = []
        self.stopped: list[str] = []
        self.worktrees: list[str] = []
        self.on_timeout = None  # appelé quand une attente avec délai expire (les tests y avancent l'horloge)
        self._scripts: dict[str, list[dict]] = {}
        self._workers: dict[str, Worker] = {}
        self._prompts: dict[str, str] = {}
        self._counter = 0
        self.opened: list[str] = []  # les boîtes ouvertes par open_box
        self.closed_boxes: list[str] = []  # les boîtes rendues par close_box
        self.folders: list[str] = []  # les dossiers ouverts par open_folder
        self.restarted: list[tuple[str, str]] = []  # (terminal, commande) de chaque restart_in_terminal
        self.closed: list[str] = []  # les terminaux fermés par close_terminal

    def script(self, role: str, entries: list[dict]) -> None:
        self._scripts.setdefault(role, []).extend(entries)

    def messages_to(self, address: str, kind: str | None = None) -> list[Message]:
        return [m for m in self.sent if m.to == address and (kind is None or m.kind == kind)]

    # ---------- boîtes ----------

    def open_box(self, address, title):
        self.opened.append(address)
        self.boxes.setdefault(address, [])

    def close_box(self, address):
        if self.boxes.pop(address, None) is not None:
            self.closed_boxes.append(address)

    def send(self, to, kind, body, sender):
        self._counter += 1
        message = Message(f"m{self._counter}", sender, to, kind, body, datetime.now(timezone.utc).isoformat())
        self.boxes.setdefault(to, []).append(message)
        self.sent.append(message)
        return message.id

    def check(self, address, wait=False, timeout=0):
        unread = list(self.boxes.get(address, []))
        if unread or not wait:
            return unread
        if timeout <= 0:
            raise RuntimeError(f"check(wait=True) on {address!r}: the box is empty and nothing will ever arrive")
        if self.on_timeout:
            self.on_timeout()
        return []

    def ask(self, run, body, sender):
        self.asked.append(body)
        self.send(run, "question", body, sender)
        return self.answers_to_ask.pop(0) if self.answers_to_ask else None

    def ack(self, address, message_id):
        self.boxes[address] = [m for m in self.boxes.get(address, []) if m.id != message_id]

    def has_unread(self, address):
        return bool(self.boxes.get(address))

    def unread_acked(self, address):
        return 0, ""  # un acquittement du fake consomme toujours

    # ---------- worktrees ----------

    def create_worktree(self, repo_path, branch):
        path = f"{repo_path}/.worktrees/{branch}"
        self.worktrees.append(path)
        return path

    def remove_worktree(self, path):
        self.worktrees = [p for p in self.worktrees if p != path]

    # ---------- workers ----------

    def start_worker(self, run, role, prompt, cwd, cli, model):
        self._counter += 1
        worker = Worker(id=f"w{self._counter}", run=run, role=role)
        self._workers[worker.id] = worker
        self.started.append({"worker": worker.id, "run": run, "role": role, "prompt": prompt, "cwd": cwd,
                             "cli": cli, "model": model})
        self._prompts[worker.id] = prompt
        self._play_next(worker)
        return worker

    def worker(self, worker_id):
        return self._workers[worker_id]

    def stop_worker(self, worker_id):
        self.stopped.append(worker_id)
        self._workers[worker_id].status = "done"

    def answer_worker(self, worker_id, ask_id, answer):
        if not answer:  # comme Orca : `orchestration reply` sans `--body`
            raise ValueError("Missing --body")
        self.answers.append((worker_id, ask_id, answer))
        self._play_next(self._workers[worker_id])

    def nudge_worker(self, worker_id, text):
        self.nudges.append((worker_id, text))

    def _play_next(self, worker: Worker) -> None:
        queue = self._scripts.get(worker.role)
        if not queue:
            return
        entry = queue.pop(0)
        if entry.get("silent"):
            return
        if "question" in entry:
            body = {"to": entry.get("to", "owner"), "question": entry["question"],
                    "ask_id": entry.get("ask_id", f"ask-{worker.id}")}
            self.send(worker.run, "question", {**body, **self._unit_of(worker)}, worker.id)
        else:
            self.send(worker.run, "report", {**entry, **self._unit_of(worker)}, worker.id)

    def _unit_of(self, worker: Worker) -> dict:
        """Comme un vrai worker : la clé d'unité lue dans `--unit` du prompt est rendue dans le corps du message."""
        found = re.search(r"--unit (\S+)", self._prompts.get(worker.id, ""))
        return {"unit": found.group(1)} if found else {}

    # ---------- terminaux ----------

    def open_folder(self, path):
        if path not in self.folders:
            self.folders.append(path)

    def open_terminal(self, title, command, cwd):
        return f"terminal:{title}"

    def send_to_terminal(self, terminal, text):
        pass

    def terminal_alive(self, terminal):
        return True

    def restart_in_terminal(self, terminal, command):
        self.restarted.append((terminal, command))

    def close_terminal(self, terminal):
        self.closed.append(terminal)
