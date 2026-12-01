"""Le run : exécute bêtement un workflow validé (docs/architecture.md §4).

Le moteur ne connaît ni GitHub ni Orca : tout passe par les ports. Le protocole (boîte, dédoublonnage, relais des
questions, relance, idempotence, escalade, remèdes) vit ici, jamais dans le YAML.
"""

import math
import time
from dataclasses import asdict, dataclass, field

from adze import escalations, finish, interactive, issue_block, routing, scope, units as unit_tools
from adze.messages import SUCCESS, Escalation, Remedy
from adze.roles import prompt as role_prompt

FINAL = ("done", "parked", "failed")
RELAY = unit_tools.RELAY
NUDGES = ("Are you still working? Reply with a short status, then continue.",
          "Resume your task where you stopped, then report with `adze report`.")


@dataclass
class RunState:
    id: str
    workflow: str
    family: str
    project: str
    issue: int | None = None
    request: str | None = None
    mission: str | None = None
    owner: str | None = None  # à qui vont ses escalades : posé au début du run, lu par le dashboard
    mode: str = "autopilot"
    node: str = ""
    status: str = "running"  # running | waiting | escalated | done | parked | failed
    passes: dict = field(default_factory=dict)
    context: dict = field(default_factory=dict)
    waiting: dict | None = None  # {"units": [...], "escalation": {...} | None, "consult": {...}?}
    history: list = field(default_factory=list)


@dataclass
class Ports:
    code_host: object
    orchestrator: object
    store: object
    config: dict


@dataclass
class ActionContext:
    state: RunState
    ports: Ports
    config: dict
    repo: dict  # {"name", "path"}


@dataclass
class ActionResult:
    result: str
    data: dict = field(default_factory=dict)


class Run:
    def __init__(self, workflow, state: RunState, ports: Ports, actions: dict, roles: dict, mode: str | None = None,
                 clock=time.time):
        self.workflow, self.state, self.ports = workflow, state, ports
        self.actions, self.roles, self.clock = actions, roles, clock
        self.orch, self.store = ports.orchestrator, ports.store
        self.address = f"run:{state.id}"
        state.mode = mode or state.mode

    def play(self, wait: bool = True) -> str:
        """Joue jusqu'à une fin ; avec `wait=False`, rend la main dès que le run attend et que sa boîte est vide."""
        self._begin()
        while True:
            self._read_mailbox()
            self._run_steps()
            self._watch_silence()
            if self.state.status in FINAL:
                return self.state.status
            if not self.orch.has_unread(self.address):
                if not wait:
                    return self.state.status
                self.orch.check(self.address, wait=True, timeout=self._next_deadline())

    # ---------- l'histoire d'un run ----------

    def _begin(self) -> None:
        # Orca lie une Run à qui la crée et refuse (consumer_fenced) qu'un autre la lise : la boîte du run s'ouvre ici,
        # dans le process qui la lit, même pour un run lancé (`adze launch`) ou repris. open_box est idempotent.
        self.orch.open_box(self.address, f"{self.state.workflow} {self.state.id}")
        if self.state.node:
            return
        self.state.owner = self.state.owner or self._owner("")
        self.state.node = self.workflow.start
        self.state.passes[self.workflow.start] = 1
        self._log("run_started", None, workflow=self.state.workflow, mode=self.state.mode)
        self._save()

    def _read_mailbox(self) -> None:
        for message in self.orch.check(self.address):
            if not self.store.seen(message.id):
                self._apply(message)
                self._save()
                self.store.record_message(message.id, self.state.id)
            self.orch.ack(self.address, message.id)
            if self.state.status in FINAL:
                return

    def _run_steps(self) -> None:
        while self.state.status == "running":
            self._step()
            self._save()

    def _step(self) -> None:
        node = self.workflow.nodes[self.state.node]
        if self.state.waiting is None:
            try:
                units = self._units(node)
            except ValueError as error:  # repos de l'issue inconnus ou ambigus
                return self._escalate("repos.unknown", str(error))
            self.state.waiting = {"units": units, "escalation": None}
            self._log("node_started", node.name, passage=self.state.passes.get(node.name, 1))
        if node.kind == "gate":
            self._play_gate(node)
        else:
            self._advance_units(node)

    # ---------- les messages ----------

    def _apply(self, message) -> None:
        handlers = {"report": self._on_report, "question": self._on_question, "remedy": self._on_remedy,
                    "fact": lambda m: self._log("fact", self.state.node, m.body)}
        handler = handlers.get(message.kind)
        if handler and self.state.status not in FINAL:
            handler(message)
        consulting = (self.state.waiting or {}).get("consult")
        if self.state.status == "waiting" and not consulting:
            self.state.status = "running"  # le pas suivant décide s'il faut encore attendre

    def _on_report(self, message) -> None:
        waiting = self.state.waiting or {}
        consult = waiting.get("consult")
        if consult and unit_tools.comes_from(message, consult["unit"], consult["worker"]):
            summary = message.body.get("summary", "")
            waiting["consult"] = None
            return self._restart(self.state.node, f"Answer of the {consult['role']}: {summary}")
        unit = self._unit_of(message)
        if unit is None:
            return self._log("fact", self.state.node, ignored="report", sender=message.sender)
        unit["active_at"] = self.clock()
        if unit_tools.from_relay(unit, message):
            return self._end_relay(unit, message)
        self._accept_report(unit, message.body)

    def _accept_report(self, unit: dict, body: dict) -> None:
        node = self.workflow.nodes[unit["node"]]
        role, result = self.roles[node.target], body.get("result")
        self._log("worker_report", node.name, result=result, summary=body.get("summary", ""))
        if result not in role.results:
            return self._escalate(f"{node.name}.bad_report", f"result {result!r} is not one of {role.results}")
        unit["result"] = result
        self.state.context.setdefault("reports", {})[node.name] = body
        data = body.get("data") or {}
        if data.get("drafts"):
            self.state.context["drafts"] = data["drafts"]
        if data.get("repos"):
            self._correct_repos(data["repos"])

    def _correct_repos(self, reported: list) -> None:
        try:
            self.state.context["in_play"] = scope.resolve_in_play(self._configured(), None, list(reported))
        except ValueError as error:
            self._escalate("repos.unknown", str(error))

    def _on_question(self, message) -> None:
        unit = self._unit_of(message)
        if unit is None:
            return self._log("fact", self.state.node, ignored="question", sender=message.sender)
        unit["active_at"] = self.clock()
        body = message.body
        self._log("question", unit["node"], body)
        relayed = unit_tools.from_relay(unit, message)
        if body.get("to") in self.roles and not relayed:
            return self._relay_question(unit, body)
        asker = unit["relay"]["worker"] if relayed else unit["worker"]
        self._escalate("question", body.get("question", ""), {"worker": asker, "ask_id": body.get("ask_id")})

    def _relay_question(self, unit: dict, body: dict) -> None:
        node = self.workflow.nodes[unit["node"]]
        unit["rounds"] += 1
        if unit["rounds"] > self.ports.config.get("max_exchange_rounds", 3):
            return self._escalate(f"{node.name}.loop", f"too many questions: {body.get('question', '')}")
        asker = self.roles[node.target].name
        instruction = f"Answer this question from the {asker}: {body.get('question', '')}"
        worker = self._start_worker(self.roles[body["to"]], node, instruction, self._cwd(unit), unit["key"] + RELAY)
        unit["relay"] = {"worker": worker.id, "ask_id": body.get("ask_id"), "role": body["to"]}

    def _end_relay(self, unit: dict, message) -> None:
        answer = message.body.get("summary", "")
        interactive.answer(self.orch, unit["worker"], unit["relay"]["ask_id"], answer, self.address)
        self._log("answer", unit["node"], ask_id=unit["relay"]["ask_id"], answer=answer, by=unit["relay"]["role"])
        unit["relay"] = None

    # ---------- les remèdes ----------

    def _on_remedy(self, message) -> None:
        try:
            remedy = Remedy.from_body(message.body)
        except ValueError as error:
            return self._log("remedy", self.state.node, ignored=str(error))
        self._log("remedy", self.state.node, message.body)
        if remedy.decided_alone:
            self._record_decided_alone(remedy)
        node, name = self.workflow.nodes[self.state.node], remedy.remedy
        if name in ("approve", "revise"):
            if node.kind != "gate":
                return None
            self._carry_revision(node, remedy)
            return self._finish_node(node, name)
        simple = {"retry": lambda: self._restart(node.name, remedy.instruction, remedy.repo),
                  "send_back": lambda: remedy.node in self.workflow.nodes
                  and self._restart(remedy.node, remedy.instruction, remedy.repo),
                  "answer": lambda: self._answer(remedy),
                  "consult": lambda: self._consult(remedy, node),
                  "reask": lambda: self._nudge(NUDGES[0]), "resume": lambda: self._nudge(NUDGES[1]),
                  "rerun_ci": lambda: self._rerun_ci(remedy, node),
                  "override": lambda: self._override(remedy, node),
                  "park": lambda: self._end("parked")}
        simple[name]()

    def _carry_revision(self, node, remedy: Remedy) -> None:
        """La consigne d'un `revise` est portée au tour du nœud où le gate renvoie."""
        back = node.on.get("revise")
        if remedy.remedy == "revise" and remedy.instruction and back:
            self.state.context.setdefault("instructions", {})[back.next] = remedy.instruction

    def _record_decided_alone(self, remedy: Remedy) -> None:
        self._log("decided_alone", self.state.node, remedy=remedy.remedy, instruction=remedy.instruction)
        if self.state.issue is not None:
            self.ports.code_host.add_label(self.state.project, self.state.issue, "decided-alone")

    def _restart(self, name: str, instruction: str | None, repo: str | None = None) -> None:
        self._stop_workers()
        if repo:  # un remède `--repo` ne rejoue que ce repo
            scope.focus_on(self.state.context, self.state.node, repo)
        if instruction:
            self.state.context.setdefault("instructions", {})[name] = instruction
        self.state.node, self.state.waiting, self.state.status = name, None, "running"
        self.state.passes[name] = self.state.passes.get(name, 0) + 1

    def _answer(self, remedy: Remedy) -> None:
        escalation = (self.state.waiting or {}).get("escalation")
        if not escalation or escalation["cause"] != "question":
            return
        interactive.answer(self.orch, escalation["worker"], escalation["ask_id"], remedy.answer or "", self.address)
        self._log("answer", self.state.node, ask_id=escalation["ask_id"], answer=remedy.answer, by="owner")
        self.state.waiting["escalation"], self.state.status = None, "running"

    def _consult(self, remedy: Remedy, node) -> None:
        role = self.roles[remedy.role]
        key = f"{self.state.id}:{node.name}:{self.state.passes.get(node.name, 1)}:consult"
        worker = self._start_worker(role, node, remedy.instruction or "", self._cwd(None), key)
        self.state.waiting = self.state.waiting or {"units": []}
        self.state.waiting.update(consult={"worker": worker.id, "role": role.name, "unit": key}, escalation=None)
        self.state.status = "waiting"

    def _nudge(self, text: str) -> None:
        for unit in unit_tools.pending_workers(self.state.waiting):
            self.orch.nudge_worker(unit["worker"], text)
            unit["active_at"] = self.clock()
        self.state.waiting = self.state.waiting and {**self.state.waiting, "escalation": None}
        self.state.status = "running"

    def _rerun_ci(self, remedy: Remedy, node) -> None:
        for repo in self._in_play():
            if (pr := scope.slot(self.state.context, repo["name"]).get("pr")) is not None:
                self.ports.code_host.rerun_ci(repo.get("project") or self.state.project, pr)
        self._restart(node.name, remedy.instruction)

    def _override(self, remedy: Remedy, node) -> None:
        self.state.context.setdefault("overrides", {})[node.name] = True
        self._restart(node.name, remedy.instruction)

    # ---------- les nœuds ----------

    def _units(self, node) -> list[dict]:
        passage = self.state.passes.get(self.state.node, 1)
        branches = ([(name, None) for name in node.target] if node.kind == "parallel"
                    else [(node.name, repo) for repo in self._in_play()] if node.for_each else [(node.name, None)])
        return [unit_tools.new_unit(name, repo, self._unit_key(name, passage, repo)) for name, repo in branches]

    def _unit_key(self, node: str, passage: int, repo: dict | None) -> str:
        """La clé opaque et déterministe d'une unité : `<run>:<nœud>:<passage>[:<dépôt>]`."""
        return ":".join([self.state.id, node, str(passage)] + ([repo["name"]] if repo else []))

    def _advance_units(self, node) -> None:
        units = self.state.waiting["units"]
        sequential = node.kind != "parallel"
        for unit in units:
            if unit["result"] is None:
                self._play_unit(unit)
            if self.state.status != "running":
                return
            if sequential and (unit["result"] is None or unit["result"] not in SUCCESS and len(units) > 1):
                break
        result = unit_tools.combine(node, units, sequential)
        if result is None:
            self.state.status = "waiting"
        else:
            self._finish_node(node, result)

    def _play_unit(self, unit: dict) -> None:
        node = self.workflow.nodes[unit["node"]]
        if node.kind == "action":
            self._run_actions(unit, node)
        elif unit["worker"] is None:
            self._start_turn(unit, node)

    def _start_turn(self, unit: dict, node) -> None:
        instruction = self._instruction(node, unit)
        role, cwd = self.roles[node.target], self._cwd(unit)
        if interactive.plays_in_session(self.state, role.name):
            text = role_prompt(role, self.state, node, instruction, unit["key"])
            worker = interactive.deposit_turn(self.ports, self.state, node.name, unit, text, cwd, self.address)
        else:
            worker = self._start_worker(role, node, instruction, cwd, unit["key"]).id
        unit.update(worker=worker, active_at=self.clock(), nudges=0)

    def _start_worker(self, role, node, instruction: str, cwd: str, unit_key: str):
        text = role_prompt(role, self.state, node, instruction, unit_key)
        worker = self.orch.start_worker(self.address, role.name, text, cwd, role.cli, role.model)
        self._log("worker_started", node.name, worker=worker.id, role=role.name)
        return worker

    def _instruction(self, node, unit: dict) -> str:
        parts = [node.prompt or "", self.state.context.get("instructions", {}).pop(node.name, "")]
        if unit["repo"]:
            parts.append(f"Work on the repository {unit['repo']['name']} only.")
        return "\n".join(part for part in parts if part)

    def _run_actions(self, unit: dict, node) -> None:
        names = [node.target] if isinstance(node.target, str) else node.target
        result = "ok"
        for name in names:
            result = self._run_action(unit, name, suffix=name if len(names) > 1 else "")
            if result != "ok":
                break
        if self.state.status == "running" and result != "wait":
            unit["result"] = result

    def _run_action(self, unit: dict, name: str, suffix: str) -> str:
        key = unit["key"] + (f":{suffix}" if suffix else "")
        noted = self.store.action_done(key)
        if noted:
            return noted["result"]
        context = ActionContext(self.state, self.ports, self.ports.config, unit["repo"] or scope.home_repo(self._configured()))
        try:
            outcome = self.actions[name](context)
        except Exception as error:  # une action qui plante remonte au propriétaire
            self._escalate("action.error", f"{name}: {error}")
            return "error"
        self._log("action_result", unit["node"], action=name, result=outcome.result)
        if outcome.result != "wait":
            self._log("action_done", unit["node"], key=key, result=outcome.result, data=outcome.data)
        return outcome.result

    def _play_gate(self, node) -> None:
        policy = self._gate_policy(node.target)
        self._log("gate", node.name, gate=node.target, policy=policy)
        if policy == "skip":
            self._finish_node(node, "approve")
        elif policy == "park":
            self._end("parked")
        else:
            self._escalate(f"gate.{node.target}", f"decision needed at gate {node.target}: approve or revise")

    def _gate_policy(self, gate: str) -> str:
        modes = self.ports.config.get("modes", {}).get(self.state.mode, {})
        return interactive.forced_policy(self.state, gate) or modes.get(gate) or ("ask" if self.state.mode == "assisted" else "skip")

    def _finish_node(self, node, result: str) -> None:
        self._log("node_result", node.name, result=result)
        self.state.history.append({"node": node.name, "result": result, "at": self.clock()})
        units = (self.state.waiting or {}).get("units", [])
        self.state.waiting = None
        self._take(node, result, units)

    def _take(self, node, result: str, units: list[dict]) -> None:
        transition = node.on.get(result)
        if transition is None:
            return self._escalate(f"{node.name}.{result}", f"node {node.name} returned {result!r}")
        if transition.max:
            key = f"{node.name}.{result}"
            self.state.passes[key] = self.state.passes.get(key, 0) + 1
            if self.state.passes[key] > transition.max:
                return self._escalate(f"{node.name}.loop", f"{key} came back more than {transition.max} times")
        scope.update_focus(self.state.context, node.name, result, bool(transition.max), units)
        target = transition.next
        if target == "done":
            self._end("done")
        elif target == "park":
            self._end("parked")
        elif target == "escalate":
            self._escalate(f"{node.name}.{result}", f"workflow sends {node.name}.{result} to the owner")
        else:
            self.state.node, self.state.status = target, "running"
            self.state.passes[target] = self.state.passes.get(target, 0) + 1

    # ---------- escalade, silence, fin ----------

    def _escalate(self, cause: str, context: str = "", extra: dict | None = None) -> None:
        state = self.state
        state.waiting = state.waiting or {"units": []}
        state.waiting["escalation"] = {"cause": cause, **(extra or {})}
        state.status = "escalated"
        item = f"{state.project}#{state.issue}" if state.issue is not None else f"run:{state.id}"
        body = Escalation(item, state.id, state.node, cause, context,
                          {"passes": state.passes.get(state.node, 1)}).body()
        owner = self._owner(cause)
        delivery = escalations.send(self.orch, owner, body, self.address)  # non livrée : le monitor relivre
        self._log("escalation", state.node, body, to=owner, **delivery)

    def _owner(self, cause: str) -> str:
        if cause == "integrity":
            return "director"
        if interactive.is_interactive(self.state):
            return interactive.address(self.state.id)
        if self.state.issue is None:
            return "first-mate"
        return routing.owner_of(self.store, self.ports.code_host, self.state.project, self.state.issue)

    def _watch_silence(self) -> None:
        if self.state.status != "waiting":
            return
        for unit in unit_tools.pending_workers(self.state.waiting):
            if self.clock() - unit["active_at"] <= self._silence_seconds():
                continue
            if unit["nudges"] < len(NUDGES):
                self.orch.nudge_worker(unit["worker"], NUDGES[unit["nudges"]])
                self._log("remedy", unit["node"], remedy=("reask", "resume")[unit["nudges"]], by="run")
                unit["nudges"] += 1
                unit["active_at"] = self.clock()
            else:
                self._escalate("worker.dead", f"worker {unit['worker']} is silent", {"worker": unit["worker"]})
                break
        self._save()

    def _next_deadline(self) -> int:
        pending = unit_tools.pending_workers(self.state.waiting)
        if not pending:
            return 0
        left = min(unit["active_at"] + self._silence_seconds() - self.clock() for unit in pending)
        return max(1, math.ceil(left) + 1)

    def _silence_seconds(self) -> float:
        return self.ports.config.get("worker_silence_minutes", 20) * 60

    def _end(self, status: str) -> None:
        self._stop_workers()
        self.state.status, self.state.waiting = status, None
        self._log("run_finished", self.state.node, status=status)
        finish.announce(self.ports, self.state, self.address)

    def _stop_workers(self) -> None:
        for unit in (self.state.waiting or {}).get("units", []):
            for worker in (unit["worker"], (unit["relay"] or {}).get("worker")):
                if worker and unit["result"] is None and not interactive.in_session(worker):
                    self.orch.stop_worker(worker)

    # ---------- petits outils ----------

    def _unit_of(self, message) -> dict | None:
        return unit_tools.of_message((self.state.waiting or {}).get("units", []), message)

    def _configured(self) -> list[dict]:
        repos = self.ports.config.get("repos")
        return repos or [{"name": self.state.project, "path": self.state.context.get("repo_path", "")}]

    def _in_play(self) -> list[dict]:
        """Les repos qu'un nœud `for_each` joue maintenant (les repos de l'issue, restreints par le focus)."""
        context = self.state.context
        if "in_play" not in context:
            context["in_play"] = scope.resolve_in_play(self._configured(), self._issue_repos())
        return scope.repos_to_play(self._configured(), context["in_play"], context.get("focus") or [])

    def _issue_repos(self) -> list[str]:
        issue = self.state.issue and self.ports.code_host.get_issue(self.state.project, self.state.issue)
        return list(issue_block.read(issue.body).get("repos") or []) if issue else []

    def _cwd(self, unit: dict | None) -> str:
        repo = (unit or {}).get("repo") or scope.home_repo(self._configured())
        return scope.working_dir(self.state.context, repo)

    def _log(self, kind: str, node: str | None, data: dict | None = None, **extra) -> None:
        self.store.append(self.state.id, kind, node, {**(data or {}), **extra})

    def _save(self) -> None:
        self.store.save_run(asdict(self.state))
