"""L'adapter Orca du port orchestrator : worktrees, workers, terminaux et boîtes de messages, par la CLI `orca`.

Adresses (architecture §6) -> Orca. Orca route le courrier vers une Run (`run:<id Orca>`), un dispatch ou un terminal.
- `run:<id>`            : une Run Orca par run Runwright ; `open_box` la crée (`orchestration run-create`).
- `first-mate`, `captain:...` : une boîte nommée = un terminal titré + une Run Orca liée à ce terminal (comme la boîte
  de Maestro en V1). On y écrit par `--to run:<id Orca>`, on la lit par `check --terminal <t> --run <r>`.
La table adresse -> identifiants Orca vit dans un fichier JSON (`~/.runwright/orca-boxes.json`, chemin injectable) :
`{"boxes": {adresse: {"run", "terminal"?}}, "workers": {dispatch: {"run", "role", "terminal"}}, "acked": {adresse: [ids]},
"held": {adresse: [messages Orca]}, "failures": {adresse: dernière erreur de consommation}}`. Il est partagé par tous les process de la machine : toute modification passe par
`_updating`, sous un verrou (`orca-boxes.json.lock`).

Format d'un message dans le texte Orca (`--body`) : une ligne d'en-tête JSON, puis le corps JSON de l'enveloppe :
    {"runwright": "message", "kind": "report", "from": "worker:d1", "to": "run:r1"}
    {"result": "done", "summary": "..."}
Le sujet Orca est `<kind> from <sender>`. Un message sans cet en-tête (venu de `orca orchestration ask`/`worker_done`
natifs) est traduit : worker_done -> report, question -> question (`ask_id` = id du message Orca), escalation ->
escalation, le reste -> fact.

Orca n'a pas d'accusé par message : `ack` est tenu ici (liste `acked` du fichier) et `check` ne consomme rien (`--peek`).
`--peek` ne rend que les 100 plus anciens non lus : `check` lit aussi `inbox` (les plus récents d'abord, avec leur drapeau
`read`), sans quoi du courrier acquitté resté non lu cacherait tout ce qui arrive après lui.
Pour qu'un message acquitté ne réveille plus les `--wait`, `ack` consomme ensuite le plus ancien lot non lu d'Orca.
Les messages non lus pas encore acquittés sont d'abord gardés dans le fichier (`held`), d'où `check` les rend jusqu'à
leur `ack`. Si la consommation n'a pas pris, un `--wait` qui ne rend que de l'acquitté patiente
(2 s, doublées jusqu'à 30 s) au lieu de tourner à vide. Fenêtre restante : un message arrivé entre ce `--peek` et la consommation est perdu si la réponse de
celle-ci se perd (ou si le process meurt avant de l'enregistrer).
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
INTERRUPT_PAUSE = 2  # secondes laissées à un process interrompu pour rendre son terminal
IDLE_PAUSE, MAX_IDLE_PAUSE = 2, 30  # secondes, quand un `--wait` ne se réveille que sur de l'acquitté
INBOX_LIMIT = 1000  # les messages les plus récents d'une boîte relus à chaque `check`
ASK_TIMEOUT_MS = 1_800_000  # le maximum d'Orca pour une attente : 30 minutes
DONE_STATES = ("done", "completed", "complete", "succeeded", "finished")
DEAD_STATES = ("failed", "stopped", "fenced", "abandoned", "dead", "cancelled", "released")


class OrcaError(Exception):
    pass


AGENT_SESSION_IDENTITY = ("ORCA_AGENT_SESSION_ID", "ORCA_AGENT_SESSION_SPAWN_TOKEN", "ORCA_STRUCTURED_SESSION")
# ce dont la CLI orca tire la preuve de son appelant ; sans aucune de ces variables, Orca ne vérifie pas `--from`
CALLER_EVIDENCE = ("ORCA_TERMINAL_HANDLE", "ORCA_PANE_KEY", "ORCA_AGENT_LAUNCH_TOKEN",
                   "ORCA_ORCHESTRATION_COMPATIBILITY_HOST_KIND", "ORCA_ORCHESTRATION_COMPATIBILITY_HOST_ID",
                   "ORCA_ORCHESTRATION_COMPATIBILITY_HOST_INCARNATION", "ORCA_ORCHESTRATION_COMPATIBILITY_ATTACHMENT")


CALLER_OPTIONS = ("--from", "--terminal")  # une commande d'orchestration qui les passe nomme elle-même son appelant


def caller_env(args: list[str], env) -> dict:
    """L'environnement d'une commande orca : une commande d'orchestration qui nomme son appelant (`--from`,
    `--terminal`) n'emporte ni l'identité de la session agent qui lance runwright ni celle de son terminal, sinon Orca
    la refuse (`consumer_fenced`)."""
    if args[:1] != ["orchestration"] or not set(CALLER_OPTIONS) & set(args):
        return dict(env)
    return {name: value for name, value in env.items() if name not in AGENT_SESSION_IDENTITY + CALLER_EVIDENCE}


def subprocess_runner(args: list[str], input: str | None = None) -> str:
    """Lance `orca <args>` et rend sa sortie ; une commande qui échoue lève OrcaError."""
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
        self._idle_pauses: dict[str, int] = {}  # la dernière pause d'attente de chaque boîte
        self._claimed: set[str] = set()  # les Runs Orca déjà rattachées au terminal de ce process

    # --- boîtes ---------------------------------------------------------------------------------------------

    def open_box(self, address: str, title: str) -> None:
        """Crée la boîte de l'adresse (idempotent) : une Run Orca, avec un terminal titré pour une boîte nommée."""
        state = self._load()
        if address in state["boxes"]:
            return self._claim_run(address, state["boxes"][address])
        box = {}
        if not address.startswith("run:"):
            box["terminal"] = self._create_box_terminal(title)
        try:
            box["run"] = self._create_run(title, box.get("terminal"))
        except OrcaError:
            self._close_orphan_terminal(box.get("terminal"))
            raise
        with self._updating() as state:  # relu : d'autres ont pu écrire pendant les commandes Orca
            state["boxes"][address] = box

    def _claim_run(self, address: str, box: dict) -> None:
        """Une Run reprise dans un nouveau terminal est rattachée à ce terminal (`run-use`), sinon Orca la refuse
        (`consumer_fenced`) : elle reste liée à l'ancien appelant."""
        if address.startswith("run:") and address not in self._claimed:
            self._runner(["orchestration", "run-use", "--id", box["run"], "--json"], None)
            self._claimed.add(address)

    def close_box(self, address: str) -> None:
        """Oublie la boîte (idempotent) et ferme son terminal. La CLI orca ne sait pas terminer une Run : elle reste,
        sans coordinateur."""
        with self._updating() as state:
            box = state["boxes"].pop(address, {})
            for mail in ("acked", "held", "failures"):
                state[mail].pop(address, None)
        try:
            self._close_orphan_terminal(box.get("terminal"))
        except OrcaError as error:  # déjà fermé, ou Orca en panne : la boîte est rendue quand même
            print(f"warning: could not close the mailbox terminal of {address}: {error}", file=sys.stderr)

    def send(self, to: str, kind: str, body: dict, sender: str) -> str:
        """Écrit un message dans la boîte `to` et rend l'id Orca du message."""
        run = self._box(to)["run"]
        text = encode_message(kind, body, sender, to)
        if kind == "question":
            command = ["orchestration", "ask", "--question", text, "--to", f"run:{run}", "--json"]
        else:
            command = ["orchestration", "send", "--to", f"run:{run}", "--type", "status",
                       "--subject", f"{kind} from {sender}", "--body", text, "--json"]
        return _first_text(self._json(command), ("messageId", "id")) or ""

    def ask(self, run: str, body: dict, sender: str) -> str | None:
        """Pose la question d'un worker par le `ask` natif d'Orca, qui bloque (`--wait`) et rend la réponse."""
        text = encode_message("question", body, sender, run)
        command = ["orchestration", "ask", "--question", text, "--to", f"run:{self._box(run)['run']}",
                   "--wait", "--timeout-ms", str(ASK_TIMEOUT_MS), "--json"]
        try:
            return _first_text(self._json(command), ("answer", "reply", "body"))
        except OrcaError as error:
            if "timed out" in str(error).lower() or "timeout" in str(error).lower():
                return None  # la question reste en attente côté Orca
            raise

    def check(self, address: str, wait: bool = False, timeout: int = 0) -> list[Message]:
        """Les messages pas encore acquittés de la boîte, gardés ou non lus, sans rien consommer."""
        state = self._load()
        held = state["held"].get(address, [])
        wait = wait and not held  # un message gardé n'est plus non lu côté Orca : l'attendre bloquerait à tort
        command = ["orchestration", "check", *self._mailbox_options(address), "--peek", "--json"]
        if wait:
            command += ["--wait", *(["--timeout-ms", str(timeout * 1000)] if timeout else [])]
        recent = self._recent_unread(address)  # avant le `--peek` : une attente se termine sur lui
        unread = self._messages_of(command)
        pending = _pending(held + recent + unread, state["acked"].get(address, []))
        if pending:
            self._idle_pauses.pop(address, None)
        elif wait and unread:
            self._pause_idle_wait(address, timeout)
        return [decode_message(item, address) for item in pending]

    def ack(self, address: str, message_id: str) -> None:
        """Acquitte le message, puis le consomme côté Orca : à réserver à qui lit la boîte pour son compte (le run, ou
        `runwright check`).
        Une consommation qui échoue ne défait pas l'acquittement : elle est signalée, le prochain `ack` réessaie."""
        self._record_ack(address, message_id)
        try:
            self._consume_batch(address)
        except OrcaError as error:
            print(f"warning: could not mark mail of {address} as read in Orca: {error}", file=sys.stderr)
            self._record_failure(address, str(error))
        else:
            self._record_failure(address, "")

    def unread_acked(self, address: str) -> tuple[int, str]:
        """Le nombre de messages acquittés qu'Orca tient encore pour non lus, et la dernière erreur de consommation."""
        state = self._load()
        acked = set(state["acked"].get(address, []))
        stuck = sum(item.get("id") in acked for item in self._recent_unread(address))
        return stuck, state["failures"].get(address, "")

    def _recent_unread(self, address: str) -> list[dict]:
        """Les non lus parmi les messages les plus récents de la boîte, dans leur ordre d'arrivée, même ceux que la
        fenêtre de `--peek` ne montre pas."""
        command = ["orchestration", "inbox", "--terminal", f"run:{self._box(address)['run']}",
                   "--limit", str(INBOX_LIMIT), "--full", "--json"]
        newest_first = _find_list(self._json(command), "messages")
        return [item for item in reversed(newest_first) if not item.get("read")]

    def _pause_idle_wait(self, address: str, timeout: int) -> None:
        """Freine une attente réveillée par du courrier déjà acquitté, sans dépasser son échéance."""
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
        """Garde le non lu avant de le consommer : une réponse perdue ne perd alors rien de ce qui était déjà là."""
        check = ["orchestration", "check", *self._mailbox_options(address)]
        self._hold(address, _find_list(self._json([*check, "--peek", "--json"]), "messages"))
        self._hold(address, _find_list(self._json([*check, "--json"]), "messages"))  # sans `--peek` : marque lu

    def _hold(self, address: str, messages: list[dict]) -> None:
        with self._updating() as state:
            held = state["held"].get(address, [])
            state["held"][address] = _pending(held + messages, state["acked"].get(address, []))

    def has_unread(self, address: str) -> bool:
        return bool(self.check(address))

    # --- worktrees ------------------------------------------------------------------------------------------

    def create_worktree(self, repo_path: str, branch: str) -> str:
        """Crée le worktree de la branche et rend son chemin."""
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
        """Retire le worktree ; idempotent : `selector_not_found` veut dire qu'Orca ne l'a déjà plus."""
        try:
            self._runner(["worktree", "rm", "--worktree", f"path:{path}", "--force", "--json"], None)
        except OrcaError as error:
            if "selector_not_found" not in str(error):
                raise

    # --- workers --------------------------------------------------------------------------------------------

    def start_worker(self, run: str, role: str, prompt: str, cwd: str, cli: str, model: str) -> Worker:
        """Lance un worker supervisé sous la Run du run, dans `cwd` ; le prompt part par l'entrée standard."""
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
        """Répond à la question d'un worker par le `reply` natif d'Orca (le worker est réveillé avec la réponse)."""
        command = ["orchestration", "reply", "--id", ask_id, "--body", answer]
        run = self._load()["workers"].get(worker_id, {}).get("run")
        if run:
            command += ["--run", self._box(run)["run"]]
        self._runner(command + ["--json"], None)

    def nudge_worker(self, worker_id: str, text: str) -> None:
        """Relance un worker : par son terminal, ou par un message Orca quand c'est un worker de chat (sans terminal)."""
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

    # --- terminaux ------------------------------------------------------------------------------------------

    def open_folder(self, path: str) -> None:
        """Inscrit le dossier dans Orca (un dossier simple, pas un repo) : Orca n'ouvre un terminal que là où il connaît
        le dossier. `repo add` d'un dossier déjà inscrit rend l'inscription existante."""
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
        """Interrompt (Ctrl-C) ce qui tourne dans le terminal, laisse le temps au shell de reprendre la main, puis lance `command`."""
        self._runner(["terminal", "send", "--terminal", terminal, "--interrupt", "--text", "\x03"], None)
        self._sleep(INTERRUPT_PAUSE)
        self.send_to_terminal(terminal, command)

    def close_terminal(self, terminal: str) -> None:
        """Ferme le terminal : Orca arrête le process qui y tourne (une session Claude, par exemple)."""
        self._runner(["terminal", "close", "--terminal", terminal], None)

    def terminal_alive(self, terminal: str) -> bool:
        return terminal in _texts(self._json(["terminal", "list", "--json"]))

    # --- détails privés -------------------------------------------------------------------------------------

    def _create_box_terminal(self, title: str) -> str:
        """Le terminal d'une boîte nommée naît à côté du fichier des boîtes (`~/.runwright/`), jamais dans le dossier d'où
        l'on lance : la boîte est celle de la machine, pas d'un projet."""
        command = ["terminal", "create", "--title", title, "--worktree", f"path:{self._path.parent}", "--json"]
        return self._terminal_handle(self._json(command))

    def _close_orphan_terminal(self, terminal: str | None) -> None:
        """Un terminal de boîte rattaché à rien (Run jamais née, ou boîte rendue) est fermé."""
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
                return []  # une attente qui expire n'est pas une panne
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
        """Lit, laisse modifier puis enregistre le fichier des boîtes, un seul process à la fois."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with open(f"{self._path}.lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)  # rendu à la fermeture du fichier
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


# --- encodage des messages ------------------------------------------------------------------------------------

def encode_message(kind: str, body: dict, sender: str, to: str) -> str:
    """Le texte Orca d'un message : la ligne d'en-tête JSON, puis le corps JSON."""
    header = {"runwright": "message", "kind": kind, "from": sender, "to": to}
    return json.dumps(header) + "\n" + json.dumps(body)


def decode_message(item: dict, address: str) -> Message:
    """Un message Orca devient un Message ; sans en-tête Runwright, on le traduit depuis son type natif."""
    text = item.get("body") or ""
    first, _, rest = text.partition("\n")
    header = _header_of(first)
    at = str(item.get("createdAt") or item.get("created_at") or item.get("at") or "")
    if header:
        body = _body_of(rest)
        if header["kind"] == "question":
            body["ask_id"] = item["id"]  # c'est l'id du message Orca que `reply` attend
        return Message(id=item["id"], sender=header.get("from", ""), to=address, kind=header["kind"], body=body, at=at)
    kind, body = _native(item, text)
    return Message(id=item["id"], sender=_native_sender(item), to=address, kind=kind, body=body, at=at)


def _header_of(line: str) -> dict | None:
    try:
        header = json.loads(line)
    except json.JSONDecodeError:
        return None
    tagged = isinstance(header, dict) and "message" in (header.get("runwright"), header.get("adze"))  # also accepts the adze tag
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
    """Les messages pas encore acquittés, une seule fois chacun, dans leur ordre d'arrivée."""
    unique = {item.get("id"): item for item in items}
    return [item for message_id, item in unique.items() if message_id not in acked]


def _status_of(state: str) -> str:
    state = state.lower()
    if state in DONE_STATES:
        return "done"
    return "dead" if state in DEAD_STATES else "running"


# --- lecture des reçus JSON d'Orca ------------------------------------------------------------------------------

def _texts(value):
    """Toutes les chaînes d'un reçu JSON, où qu'elles soient."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _texts(item)
    elif isinstance(value, list):
        for item in value:
            yield from _texts(item)


def _first_text(value, keys: tuple[str, ...]) -> str | None:
    """La première valeur texte d'une des clés, où qu'elle soit dans le reçu."""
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
