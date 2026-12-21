"""The fake of the orchestrator port: scriptable workers, terminals and worktrees, in memory.

`script(role, entries)`: at each `start_worker` of this role, the fake drops the next entry in the run's mailbox, in
the fake mail it was given.
An entry `{"result", "summary", "data"?}` is a report; `{"question", "to"}` a question (the next entry leaves when the
worker receives its answer); `{"silent": True}` drops nothing.
"""

import re

from runwright.ports.orchestrator import Worker


class FakeOrchestrator:
    def __init__(self, mail):
        self.mail = mail
        self.mail.on_answer = self._answered
        self.started: list[dict] = []
        self.nudges: list[tuple[str, str]] = []
        self.stopped: list[str] = []
        self.worktrees: list[str] = []
        self._scripts: dict[str, list[dict]] = {}
        self._workers: dict[str, Worker] = {}
        self._prompts: dict[str, str] = {}
        self._askers: dict[str, Worker] = {}  # ask_id -> the worker whose scripted question waits for its answer
        self.folders: list[str] = []  # the folders opened by open_folder
        self.restarted: list[tuple[str, str]] = []  # (terminal, command) of each restart_in_terminal
        self.closed: list[str] = []  # the terminals closed by close_terminal

    def script(self, role: str, entries: list[dict]) -> None:
        self._scripts.setdefault(role, []).extend(entries)

    # ---------- worktrees ----------

    def create_worktree(self, repo_path, branch):
        path = f"{repo_path}/.worktrees/{branch}"
        self.worktrees.append(path)
        return path

    def remove_worktree(self, path):
        self.worktrees = [p for p in self.worktrees if p != path]

    # ---------- workers ----------

    def start_worker(self, run, role, prompt, cwd, cli, model):
        worker = Worker(id=f"w{len(self.started) + 1}", run=run, role=role)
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

    def nudge_worker(self, worker_id, text):
        self.nudges.append((worker_id, text))

    def _answered(self, ask_id: str) -> None:
        if worker := self._askers.pop(ask_id, None):
            self._play_next(worker)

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
            self._askers[body["ask_id"]] = worker
            self.mail.send(worker.run, "question", {**body, **self._unit_of(worker)}, worker.id)
        else:
            self.mail.send(worker.run, "report", {**entry, **self._unit_of(worker)}, worker.id)

    def _unit_of(self, worker: Worker) -> dict:
        """Like a real worker: the unit key read in `--unit` of the prompt is returned in the message body."""
        found = re.search(r"--unit (\S+)", self._prompts.get(worker.id, ""))
        return {"unit": found.group(1)} if found else {}

    # ---------- terminals ----------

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
