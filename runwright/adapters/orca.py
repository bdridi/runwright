"""The Orca adapter of the orchestrator port: worktrees, workers, terminals and message mailboxes, through the `orca`
CLI.

Addresses (architecture §6) -> Orca. Orca routes mail to a Run (`run:<Orca id>`), a dispatch or a terminal.
- `run:<id>`            : one Orca Run per Runwright run; `open_box` creates it (`orchestration run-create`).
- `first-mate`, `captain:...`: a named mailbox = a titled terminal + an Orca Run bound to that terminal.
  We write to it with `--to run:<Orca id>`, we read it with `check --terminal <t> --run <r>`.
The table address -> Orca identifiers lives in a JSON file (`~/.runwright/orca-boxes.json`, injectable path):
`{"boxes": {address: {"run", "terminal"?}}, "workers": {dispatch: {"run", "role", "terminal"}}, "acked": {address:
[ids]},
"held": {address: [Orca messages]}, "failures": {address: last consumption error}}`. It is shared by all the processes
of the machine: every change goes through `_updating`, under a lock (`orca-boxes.json.lock`).

Format of a message in the Orca text (`--body`): one JSON header line, then the JSON body of the envelope:
    {"runwright": "message", "kind": "report", "from": "worker:d1", "to": "run:r1"}
    {"result": "done", "summary": "..."}
The Orca subject is `<kind> from <sender>`. A message without this header (from the native `orca orchestration
ask`/`worker_done`) is translated: worker_done -> report, question -> question (`ask_id` = id of the Orca message),
escalation -> escalation, the rest -> fact.

Orca has no per-message acknowledgement: `ack` is kept here (the file's `acked` list) and `check` consumes nothing
(`--peek`). `--peek` only returns the 100 oldest unread: `check` also reads `inbox` (the most recent first, with their
`read` flag), without which acknowledged mail left unread would hide everything that arrives after it.
So that an acknowledged message no longer wakes the `--wait`s, `ack` then consumes Orca's oldest unread batch.
The unread messages not yet acknowledged are first kept in the file (`held`), from which `check` returns them until
their `ack`. If the consumption did not take, a `--wait` that only returns acknowledged mail waits
(2 s, doubled up to 30 s) instead of spinning. Remaining window: a message arrived between that `--peek` and the
consumption is lost if the answer of the latter is lost (or if the process dies before recording it).
"""

import fcntl
import json
import os
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from runwright.messages import Message
from runwright.ports.orchestrator import Worker

DEFAULT_BOXES_PATH = "~/.runwright/orca-boxes.json"
TERMINAL_ID_PREFIX = "term_"
INTERRUPT_PAUSE = 2  # seconds left to an interrupted process to give its terminal back
IDLE_PAUSE, MAX_IDLE_PAUSE = 2, 30  # seconds, when a `--wait` only wakes on acknowledged mail
INBOX_LIMIT = 1000  # the most recent messages of a mailbox read again at each `check`
ASK_TIMEOUT_MS = 1_800_000  # Orca's maximum for a wait: 30 minutes
DONE_STATES = ("done", "completed", "complete", "succeeded", "finished")
DEAD_STATES = ("failed", "stopped", "fenced", "abandoned", "dead", "cancelled", "released")


class OrcaError(Exception):
    pass


AGENT_SESSION_IDENTITY = ("ORCA_AGENT_SESSION_ID", "ORCA_AGENT_SESSION_SPAWN_TOKEN", "ORCA_STRUCTURED_SESSION")
# what the orca CLI draws the proof of its caller from; without any of these variables, Orca does not check `--from`
CALLER_EVIDENCE = ("ORCA_TERMINAL_HANDLE", "ORCA_PANE_KEY", "ORCA_AGENT_LAUNCH_TOKEN",
                   "ORCA_ORCHESTRATION_COMPATIBILITY_HOST_KIND", "ORCA_ORCHESTRATION_COMPATIBILITY_HOST_ID",
                   "ORCA_ORCHESTRATION_COMPATIBILITY_HOST_INCARNATION", "ORCA_ORCHESTRATION_COMPATIBILITY_ATTACHMENT")


CALLER_OPTIONS = ("--from", "--terminal")  # an orchestration command that passes these names its caller itself


def _mails_a_run(args: list[str]) -> bool:
    """#259: an `orchestration send` to a `run:` mailbox. Sent with a worker's identity, Orca 1.4.315 records it as a
    passive progress note of the worker's dispatch, never as mail: the run never gets the report."""
    return args[:2] == ["orchestration", "send"] and "--to" in args and \
        args[args.index("--to") + 1:][:1] != [] and args[args.index("--to") + 1].startswith("run:")


def caller_env(args: list[str], env) -> dict:
    """The environment of an orca command: an orchestration command that names its caller (`--from`, `--terminal`)
    carries neither the identity of the agent session that runs runwright nor that of its terminal, else Orca refuses
    it (`consumer_fenced`)."""
    if args[:1] != ["orchestration"] or not (set(CALLER_OPTIONS) & set(args) or _mails_a_run(args)):
        return dict(env)
    return {name: value for name, value in env.items() if name not in AGENT_SESSION_IDENTITY + CALLER_EVIDENCE}


def subprocess_runner(args: list[str], input: str | None = None) -> str:
    """Run `orca <args>` and return its output; a failing command raises OrcaError."""
    try:
        done = subprocess.run(["orca", *args], input=input, capture_output=True, text=True,
                              env=caller_env(args, os.environ))
    except FileNotFoundError:
        raise OrcaError("the orca CLI was not found on PATH") from None
    if done.returncode != 0:
        raise OrcaError(f"orca {' '.join(args[:3])} failed: {(done.stderr or done.stdout).strip()}")
    return done.stdout


class Orca:
    def __init__(self, runner=subprocess_runner, boxes_path: str = DEFAULT_BOXES_PATH,
                 base_branch: str = "origin/main", sleep=time.sleep):
        self._runner = runner
        self._sleep = sleep
        self._path = Path(boxes_path).expanduser()
        self._base_branch = base_branch
        self._idle_pauses: dict[str, int] = {}  # the last wait pause of each mailbox
        self._claimed: set[str] = set()  # the Orca Runs already attached to this process's terminal

    # --- mailboxes ------------------------------------------------------------------------------------------

    def open_box(self, address: str, title: str) -> None:
        """Create the address's mailbox (idempotent): an Orca Run, with a titled terminal for a named mailbox."""
        state = self._load()
        if address in state["boxes"]:
            self._rebind_lost_terminal(address, title, state["boxes"][address])
            return self._claim_run(address, state["boxes"][address])
        box = {}
        if not address.startswith("run:"):
            box["terminal"] = self._create_box_terminal(title)
        try:
            box["run"] = self._create_run(title, box.get("terminal"))
        except OrcaError:
            self._close_orphan_terminal(box.get("terminal"))
            raise
        with self._updating() as state:  # read again: others may have written during the Orca commands
            state["boxes"][address] = box

    def _rebind_lost_terminal(self, address: str, title: str, box: dict) -> None:
        """A named box whose terminal Orca lost (an update: missing or `orphaned`) gets a fresh terminal, and its
        Run (with its mail) is re-claimed from it. A live terminal is left alone."""
        if address.startswith("run:") or not box.get("terminal") or self.terminal_alive(box["terminal"]):
            return
        terminal = self._create_box_terminal(title)
        self._runner(["orchestration", "run-use", "--id", box["run"], "--from", terminal, "--json"], None)
        box["terminal"] = terminal
        with self._updating() as state:
            state["boxes"].setdefault(address, box)["terminal"] = terminal

    def _claim_run(self, address: str, box: dict) -> None:
        """A Run taken over in a new terminal is attached to that terminal (`run-use`), else Orca refuses it
        (`consumer_fenced`): it stays bound to the old caller."""
        if address.startswith("run:") and address not in self._claimed:
            self._runner(["orchestration", "run-use", "--id", box["run"], "--json"], None)
            self._claimed.add(address)

    def close_box(self, address: str) -> None:
        """Forget the mailbox (idempotent) and close its terminal. The orca CLI cannot end a Run: it stays,
        without a coordinator."""
        with self._updating() as state:
            box = state["boxes"].pop(address, {})
            for mail in ("acked", "held", "failures"):
                state[mail].pop(address, None)
        try:
            self._close_orphan_terminal(box.get("terminal"))
        except OrcaError as error:  # already closed, or Orca down: the mailbox is given back anyway
            print(f"warning: could not close the mailbox terminal of {address}: {error}", file=sys.stderr)

    def send(self, to: str, kind: str, body: dict, sender: str) -> str:
        """Write a message in mailbox `to` and return the Orca id of the message."""
        run = self._box(to)["run"]
        text = encode_message(kind, body, sender, to)
        if kind == "question":
            command = ["orchestration", "ask", "--question", text, "--to", f"run:{run}", "--json"]
        else:
            command = ["orchestration", "send", "--to", f"run:{run}", "--type", "status",
                       "--subject", f"{kind} from {sender}", "--body", text, "--json"]
        response = self._json(command)
        if _find_key(response, "recorded") is not None:  # #259: Orca kept it as a note, nobody gets it
            raise OrcaError(f"orca kept the {kind} for {to} as a progress note, not as mail: it was not delivered")
        return _first_text(response, ("messageId", "id")) or ""

    def ask(self, run: str, body: dict, sender: str) -> str | None:
        """Ask a worker's question with Orca's native `ask`, which blocks (`--wait`) and returns the answer."""
        text = encode_message("question", body, sender, run)
        command = ["orchestration", "ask", "--question", text, "--to", f"run:{self._box(run)['run']}",
                   "--wait", "--timeout-ms", str(ASK_TIMEOUT_MS), "--json"]
        try:
            return _first_text(self._json(command), ("answer", "reply", "body"))
        except OrcaError as error:
            if "timed out" in str(error).lower() or "timeout" in str(error).lower():
                return None  # the question stays pending on the Orca side
            raise

    def check(self, address: str, wait: bool = False, timeout: int = 0) -> list[Message]:
        """The messages of the mailbox not yet acknowledged, held or unread, consuming nothing."""
        state = self._load()
        held = state["held"].get(address, [])
        wait = wait and not held  # held is no longer unread for Orca: waiting would block
        command = ["orchestration", "check", *self._mailbox_options(address), "--peek", "--json"]
        if wait:
            command += ["--wait", *(["--timeout-ms", str(timeout * 1000)] if timeout else [])]
        recent = self._recent_unread(address)  # before the `--peek`: a wait ends on it
        unread = self._messages_of(command)
        pending = _pending(held + recent + unread, state["acked"].get(address, []))
        if pending:
            self._idle_pauses.pop(address, None)
        elif wait and unread:
            self._pause_idle_wait(address, timeout)
        return [decode_message(item, address) for item in pending]

    def ack(self, address: str, message_id: str) -> None:
        """Acknowledge the message, then consume it on the Orca side: reserved to whoever reads the mailbox for
        itself (the run, or `runwright check`).
        A failing consumption does not undo the acknowledgement: it is reported, the next `ack` tries again."""
        self._record_ack(address, message_id)
        try:
            self._consume_batch(address)
        except OrcaError as error:
            print(f"warning: could not mark mail of {address} as read in Orca: {error}", file=sys.stderr)
            self._record_failure(address, str(error))
        else:
            self._record_failure(address, "")

    def unread_acked(self, address: str) -> tuple[int, str]:
        """The number of acknowledged messages Orca still holds as unread, and the last consumption error."""
        state = self._load()
        acked = set(state["acked"].get(address, []))
        stuck = sum(item.get("id") in acked for item in self._recent_unread(address))
        return stuck, state["failures"].get(address, "")

    def _recent_unread(self, address: str) -> list[dict]:
        """The unread among the most recent messages of the mailbox, in their order of arrival, even those the
        `--peek` window does not show."""
        command = ["orchestration", "inbox", "--terminal", f"run:{self._box(address)['run']}",
                   "--limit", str(INBOX_LIMIT), "--full", "--json"]
        newest_first = _find_list(self._json(command), "messages")
        return [item for item in reversed(newest_first) if not item.get("read")]

    def _pause_idle_wait(self, address: str, timeout: int) -> None:
        """Slow down a wait woken by already acknowledged mail, without going past its deadline."""
        pause = min(self._idle_pauses.get(address, IDLE_PAUSE // 2) * 2, MAX_IDLE_PAUSE)
        self._idle_pauses[address] = pause
        self._sleep(min(pause, timeout) if timeout else pause)

    def _record_ack(self, address: str, message_id: str) -> None:
        with self._updating() as state:
            known = state["acked"].setdefault(address, [])
            if message_id not in known:
                known.append(message_id)
            state["held"][address] = _pending(state["held"].get(address, []), known)

    def _record_failure(self, address: str, error: str) -> None:
        with self._updating() as state:
            if error:
                state["failures"][address] = error
            else:
                state["failures"].pop(address, None)

    def _consume_batch(self, address: str) -> None:
        """Keep the unread before consuming it: a lost answer then loses nothing of what was already there."""
        check = ["orchestration", "check", *self._mailbox_options(address)]
        self._hold(address, _find_list(self._json([*check, "--peek", "--json"]), "messages"))
        self._hold(address, _find_list(self._json([*check, "--json"]), "messages"))  # without `--peek`: marks read

    def _hold(self, address: str, messages: list[dict]) -> None:
        with self._updating() as state:
            held = state["held"].get(address, [])
            state["held"][address] = _pending(held + messages, state["acked"].get(address, []))

    def has_unread(self, address: str) -> bool:
        return bool(self.check(address))

    # --- worktrees ------------------------------------------------------------------------------------------

    def create_worktree(self, repo_path: str, branch: str) -> str:
        """Create the worktree of the branch and return its path."""
        receipt = self._json(["worktree", "create", "--name", branch.replace("/", "-").replace(".", "-"),
                              "--repo", f"path:{repo_path}", "--base-branch", self._base_branch,
                              "--branch", branch, "--no-parent", "--json"])
        path = _first_text(receipt, ("path", "worktreePath"))
        if not path:
            shown = self._json(["worktree", "show", "--worktree", f"branch:{branch}", "--json"])
            path = _first_text(shown, ("path", "worktreePath"))
        if not path:
            raise OrcaError(f"orca did not report the path of the worktree for branch {branch}")
        return path

    def remove_worktree(self, path: str) -> None:
        """Remove the worktree; idempotent: `selector_not_found` means Orca no longer has it."""
        try:
            self._runner(["worktree", "rm", "--worktree", f"path:{path}", "--force", "--json"], None)
        except OrcaError as error:
            if "selector_not_found" not in str(error):
                raise

    # --- workers --------------------------------------------------------------------------------------------

    def start_worker(self, run: str, role: str, prompt: str, cwd: str, cli: str, model: str) -> Worker:
        """Launch a supervised worker under the run's Run, in `cwd`; the prompt goes through standard input."""
        command = ["orchestration", "worker-start", "--spec-file", "-", "--run", self._box(run)["run"],
                   "--worktree", f"path:{cwd}", "--agent", cli, "--task-title", role, "--json"]
        if model:
            command += ["--model", model]
        receipt = self._json(command, prompt)
        dispatch = _first_text(receipt, ("dispatchId",))
        if not dispatch:
            raise OrcaError(f"orca worker-start returned no dispatch id: {json.dumps(receipt)[:300]}")
        terminal = _first_text(receipt, ("terminalHandle", "terminal", "handle")) or ""
        self._remember_worker(dispatch, run, role, terminal)
        return Worker(id=dispatch, run=run, role=role, terminal=terminal)

    def worker(self, worker_id: str) -> Worker:
        known = self._load()["workers"].get(worker_id, {})
        shown = self._json(["orchestration", "worker-show", "--dispatch", worker_id, "--json"])
        terminal = _first_text(shown, ("terminalHandle", "terminal", "handle")) or known.get("terminal", "")
        return Worker(id=worker_id, run=known.get("run", ""), role=known.get("role", ""), terminal=terminal,
                      status=_status_of(_first_text(shown, ("status", "state")) or ""))

    def stop_worker(self, worker_id: str) -> None:
        self._runner(["orchestration", "worker-stop", "--dispatch", worker_id, "--json"], None)

    def answer_worker(self, worker_id: str, ask_id: str, answer: str) -> None:
        """Answer a worker's question with Orca's native `reply` (the worker is woken with the answer)."""
        command = ["orchestration", "reply", "--id", ask_id, "--body", answer]
        run = self._load()["workers"].get(worker_id, {}).get("run")
        if run:
            command += ["--run", self._box(run)["run"]]
        self._runner(command + ["--json"], None)

    def nudge_worker(self, worker_id: str, text: str) -> None:
        """Nudge a worker: through its terminal, or through an Orca message when it is a chat worker (no terminal)."""
        terminal = self.worker(worker_id).terminal
        if terminal.startswith(TERMINAL_ID_PREFIX):
            try:
                return self.send_to_terminal(terminal, text)
            except OrcaError as error:
                if "chat worker" not in str(error):
                    raise
        self._send_to_dispatch(worker_id, text)

    def _send_to_dispatch(self, worker_id: str, text: str) -> None:
        run = self._load()["workers"].get(worker_id, {}).get("run")
        command = ["orchestration", "send", "--to", f"dispatch:{worker_id}", "--subject", "nudge", "--body", text]
        if run:
            command += ["--run", self._box(run)["run"]]
        self._runner(command + ["--json"], None)

    # --- terminals ------------------------------------------------------------------------------------------

    def open_folder(self, path: str) -> None:
        """Record the folder in Orca (a plain folder, not a repo): Orca only opens a terminal where it knows the folder.
        `repo add` of an already recorded folder returns the existing record."""
        self._json(["repo", "add", "--path", path, "--kind", "folder", "--json"])

    def open_terminal(self, title: str, command: str, cwd: str) -> str:
        args = ["terminal", "create", "--title", title, "--keep-open", "--json"]
        if command:
            args += ["--command", command]
        if cwd:
            args += ["--worktree", f"path:{cwd}"]
        return self._terminal_handle(self._json(args))

    def send_to_terminal(self, terminal: str, text: str) -> None:
        self._runner(["terminal", "send", "--terminal", terminal, "--text", text, "--enter"], None)

    def restart_in_terminal(self, terminal: str, command: str) -> None:
        """Interrupt (Ctrl-C) what runs in the terminal, give the shell time to take over again, then run `command`."""
        self._runner(["terminal", "send", "--terminal", terminal, "--interrupt", "--text", "\x03"], None)
        self._sleep(INTERRUPT_PAUSE)
        self.send_to_terminal(terminal, command)

    def close_terminal(self, terminal: str) -> None:
        """Close the terminal: Orca stops the process running in it (a Claude session, for example)."""
        self._runner(["terminal", "close", "--terminal", terminal], None)

    def terminal_alive(self, terminal: str) -> bool:
        """Listed and not `orphaned` (Orca keeps listing a terminal it lost after an update)."""
        listed = _find_terminals(self._json(["terminal", "list", "--json"]))
        return any(t.get("handle") == terminal and not t.get("orphaned") for t in listed)

    # --- private details ------------------------------------------------------------------------------------

    def _create_box_terminal(self, title: str) -> str:
        """The terminal of a named mailbox is born beside the mailbox file (`~/.runwright/`), never in the folder we
        launch from: the mailbox is the machine's, not a project's."""
        command = ["terminal", "create", "--title", title, "--worktree", f"path:{self._path.parent}", "--json"]
        return self._terminal_handle(self._json(command))

    def _close_orphan_terminal(self, terminal: str | None) -> None:
        """A mailbox terminal attached to nothing (Run never born, or mailbox given back) is closed."""
        if terminal:
            self._json(["terminal", "close", "--terminal", terminal, "--json"])

    def _create_run(self, title: str, terminal: str | None) -> str:
        command = ["orchestration", "run-create", "--objective", title]
        if terminal:
            command += ["--from", terminal]
        command.append("--json")
        run = next((t for t in _texts(self._json(command)) if t.startswith("run_")), None)
        if not run:
            raise OrcaError("orca run-create returned no run_… id")
        return run

    def _terminal_handle(self, receipt) -> str:
        handle = next((t for t in _texts(receipt) if t.startswith(TERMINAL_ID_PREFIX)), None)
        if not handle:
            raise OrcaError(f"orca terminal create returned no {TERMINAL_ID_PREFIX}… handle")
        return handle

    def _mailbox_options(self, address: str) -> list[str]:
        box = self._box(address)
        terminal = ["--terminal", box["terminal"]] if box.get("terminal") else []
        return [*terminal, "--run", box["run"]]

    def _box(self, address: str) -> dict:
        box = self._load()["boxes"].get(address)
        if not box:
            raise OrcaError(f"unknown address {address!r}: open its box first")
        return box

    def _messages_of(self, command: list[str]) -> list[dict]:
        try:
            return _find_list(self._json(command), "messages")
        except OrcaError as error:
            if "timed out" in str(error).lower() or "timeout" in str(error).lower():
                return []  # an expiring wait is not a failure
            raise

    def _remember_worker(self, dispatch: str, run: str, role: str, terminal: str) -> None:
        with self._updating() as state:
            state["workers"][dispatch] = {"run": run, "role": role, "terminal": terminal}

    def _json(self, command: list[str], input: str | None = None):
        output = self._runner(command, input)
        try:
            return json.loads(output)
        except json.JSONDecodeError:
            raise OrcaError(f"orca {' '.join(command[:3])} did not return JSON: {output[:200]!r}") from None

    @contextmanager
    def _updating(self):
        """Read, let modify then save the mailbox file, one process at a time."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with open(f"{self._path}.lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)  # released when the file closes
            state = self._load()
            yield state
            self._save(state)

    def _load(self) -> dict:
        try:
            state = json.loads(self._path.read_text())
        except (FileNotFoundError, json.JSONDecodeError):
            state = {}
        return {"boxes": state.get("boxes", {}), "workers": state.get("workers", {}),
                "acked": state.get("acked", {}), "held": state.get("held", {}),
                "failures": state.get("failures", {})}

    def _save(self, state: dict) -> None:
        with tempfile.NamedTemporaryFile("w", dir=self._path.parent, delete=False, suffix=".tmp") as tmp:
            json.dump(state, tmp, indent=1)
        os.replace(tmp.name, self._path)


# --- message encoding -----------------------------------------------------------------------------------------

def encode_message(kind: str, body: dict, sender: str, to: str) -> str:
    """The Orca text of a message: the JSON header line, then the JSON body."""
    header = {"runwright": "message", "kind": kind, "from": sender, "to": to}
    return json.dumps(header) + "\n" + json.dumps(body)


def decode_message(item: dict, address: str) -> Message:
    """An Orca message becomes a Message; without a Runwright header, we translate it from its native type."""
    text = item.get("body") or ""
    first, _, rest = text.partition("\n")
    header = _header_of(first)
    at = str(item.get("createdAt") or item.get("created_at") or item.get("at") or "")
    if header:
        body = _body_of(rest)
        if header["kind"] == "question":
            body["ask_id"] = item["id"]  # it is the Orca message id `reply` expects
        return Message(id=item["id"], sender=header.get("from", ""), to=address, kind=header["kind"], body=body, at=at)
    kind, body = _native(item, text)
    return Message(id=item["id"], sender=_native_sender(item), to=address, kind=kind, body=body, at=at)


def _header_of(line: str) -> dict | None:
    try:
        header = json.loads(line)
    except json.JSONDecodeError:
        return None
    tagged = isinstance(header, dict) and "message" in (header.get("runwright"), header.get("adze"))  # adze too
    return header if tagged and header.get("kind") else None


def _body_of(text: str) -> dict:
    try:
        body = json.loads(text)
    except json.JSONDecodeError:
        return {"text": text}
    return body if isinstance(body, dict) else {"text": text}


def _native(item: dict, text: str) -> tuple[str, dict]:
    kind = item.get("type")
    payload = _payload_of(item)
    if kind == "worker_done":
        failed = payload.get("outcome") == "failed"
        return "report", {"result": "failed" if failed else "done", "summary": text}
    if kind == "question":
        return "question", {"to": "owner", "question": text, "ask_id": item["id"]}
    if kind == "escalation":
        return "escalation", {"cause": "worker.escalation", "context": text}
    return "fact", {"fact": f"orca.{kind}", "subject": _native_sender(item), "detail": {"text": text}}


def _native_sender(item: dict) -> str:
    dispatch = _payload_of(item).get("dispatchId")
    return f"worker:{dispatch}" if dispatch else item.get("from_handle") or ""


def _payload_of(item: dict) -> dict:
    payload = item.get("payload")
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError:
            return {}
    return payload if isinstance(payload, dict) else {}


def _pending(items: list[dict], acked: list[str]) -> list[dict]:
    """The messages not yet acknowledged, once each, in their order of arrival."""
    unique = {item.get("id"): item for item in items}
    return [item for message_id, item in unique.items() if message_id not in acked]


def _status_of(state: str) -> str:
    state = state.lower()
    if state in DONE_STATES:
        return "done"
    return "dead" if state in DEAD_STATES else "running"


# --- reading Orca's JSON receipts -----------------------------------------------------------------------------

def _texts(value):
    """All the strings of a JSON receipt, wherever they are."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _texts(item)
    elif isinstance(value, list):
        for item in value:
            yield from _texts(item)


def _first_text(value, keys: tuple[str, ...]) -> str | None:
    """The first text value of one of the keys, wherever it is in the receipt."""
    if isinstance(value, dict):
        for key in keys:
            if isinstance(value.get(key), str):
                return value[key]
        value = list(value.values())
    if isinstance(value, list):
        return next((found for item in value if (found := _first_text(item, keys))), None)
    return None


def _find_list(value, key: str) -> list:
    if isinstance(value, dict):
        if isinstance(value.get(key), list):
            return value[key]
        return next((found for item in value.values() if (found := _find_list(item, key))), [])
    return []


def _find_terminals(node) -> list[dict]:
    """Every terminal entry (a dict with a `handle`) of an Orca listing, wherever it is nested."""
    if isinstance(node, dict):
        return ([node] if "handle" in node else []) + [t for v in node.values() for t in _find_terminals(v)]
    if isinstance(node, list):
        return [t for v in node for t in _find_terminals(v)]
    return []


def _find_key(value, key: str):
    """The value of the first `key` anywhere in a JSON response, else None."""
    if isinstance(value, dict):
        if key in value:
            return value[key]
        value = list(value.values())
    if isinstance(value, list):
        for item in value:
            found = _find_key(item, key)
            if found is not None:
                return found
    return None
