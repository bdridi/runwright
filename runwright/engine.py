"""The run: executes a validated workflow, dumbly (docs/architecture.md §4).

The engine knows neither GitHub nor Orca: everything goes through the ports. The protocol (mailbox, deduplication,
question relay, nudge, idempotence, escalation, remedies) lives here, never in the YAML.
"""

import math
import time
from dataclasses import asdict, dataclass, field

from runwright import escalations, finish, issue_block, scope, trust, units as unit_tools
from runwright.messages import SUCCESS, Remedy
from runwright.roles import prompt as role_prompt
from runwright.trust import POLICIES

FINAL = ("done", "parked", "failed")
ENDINGS = {"done": "done", "park": "parked"}  # a transition's `next` that ends the run, and the run's final status
RELAY = ":relay"  # suffix of the unit key of the worker that answers another's question
NUDGES = {"reask": "Are you still working? Reply with a short status, then continue.",
          "resume": "Resume your task where you stopped, then report with `runwright report`."}


def _is_from(relay: dict | None, sender: str) -> bool:
    """Does the message come from the awaited relay? `runwright` does not always know who sends it (`worker:unknown`); a
    named worker must be the relay's."""
    return bool(relay) and sender in ("worker:unknown", relay["worker"])


@dataclass
class RunState:
    id: str
    workflow: str
    family: str
    project: str
    issue: int | None = None
    request: str | None = None
    mission: str | None = None
    owner: str | None = None  # who gets its escalations: set by the launch, read by the dashboard
    trust: str = "full"  # the trust level, frozen at launch (runwright/trust.py)
    gates: dict = field(default_factory=dict)  # the policy of each gate: skip | park | ask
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
    def __init__(self, workflow, state: RunState, ports: Ports, actions: dict, roles: dict, clock=time.time):
        self.workflow, self.state, self.ports = workflow, state, ports
        self.actions, self.roles, self.clock = actions, roles, clock
        self.orch, self.store = ports.orchestrator, ports.store
        self.address = f"run:{state.id}"

    def play(self, wait: bool = True) -> str:
        """Play up to an end; with `wait=False`, give back control as soon as the run waits and its mailbox is empty."""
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

    # ---------- the story of a run ----------

    def _begin(self) -> None:
        # Orca binds a Run to whoever creates it and refuses (consumer_fenced) that another reads it: the run's mailbox
        # opens here, in the process that reads it, even for a launched (`runwright launch`) or resumed run. open_box
        # is idempotent.
        self.orch.open_box(self.address, f"{self.state.workflow} {self.state.id}")
        if self.state.node:
            return
        self._enter(self.workflow.start)
        self._log("run_started", None, workflow=self.state.workflow, trust=self.state.trust, gates=self.state.gates)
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
            except ValueError as error:  # repos of the issue unknown or ambiguous
                return self._escalate("repos.unknown", str(error))
            except Exception as error:  # the issue could not be read (GitHub): `retry` will read again
                return self._escalate("issue.unreadable", str(error))
            self.state.waiting = {"units": units, "escalation": None}
            self._log("node_started", node.name, passage=self.state.passes.get(node.name, 1))
        if node.kind == "gate":
            self._play_gate(node)
        else:
            self._advance_units(node)

    # ---------- the messages ----------

    def _apply(self, message) -> None:
        handlers = {"report": self._on_report, "question": self._on_question, "remedy": self._on_remedy,
                    "fact": self._on_fact}
        if message.kind in handlers and self.state.status not in FINAL:
            handlers[message.kind](message)
        if self.state.status == "waiting" and not (self.state.waiting or {}).get("consult"):
            self.state.status = "running"  # the next step decides whether to wait further

    def _on_fact(self, message) -> None:
        if message.body.get("unit"):  # a progress note from a worker: it is not silent
            self._live_unit(message)
        self._log("fact", self.state.node, message.body)

    def _live_unit(self, message) -> dict | None:
        """The unit of the current step the message's `unit` key designates; else it is ignored. A relay's key only
        designates it if it awaits that relay."""
        key, units = message.body.get("unit"), (self.state.waiting or {}).get("units", [])
        unit = next((u for u in units if key == u["key"]
                     or key == u["key"] + RELAY and _is_from(u["relay"], message.sender)), None)
        if unit is None:
            self._log("fact", self.state.node, ignored=message.kind, sender=message.sender, body=str(message.body)[:90])
        else:  # each its own silence: the relay and the asker
            (unit["relay"] if key != unit["key"] else unit)["active_at"] = self.clock()
        return unit

    def _on_report(self, message) -> None:
        consult = (self.state.waiting or {}).get("consult")
        if consult and message.body.get("unit") == consult["unit"]:
            self.state.waiting["consult"] = None
            self._correct_repos(scope.widened_in_play(self.state.context, (message.body.get("data") or {}).get("repos")))
            return self._restart(self.state.node, f"Answer of the {consult['role']}: {message.body.get('summary', '')}")
        relayed = str(message.body.get("unit")).endswith(RELAY)
        unit = self._live_unit(message)
        if unit is None:
            return self._keep_late_answer(message) if relayed else None
        if relayed:
            return self._end_relay(unit, message)
        if message.body.get("result") == "blocked" and unit["relay"]:  # it still awaits its answer
            unit["relay"]["held"] = message.body.get("summary", "")
            return self._log("fact", unit["node"], held="blocked", summary=message.body.get("summary", ""))
        self._accept_report(unit, message.body)

    def _accept_report(self, unit: dict, body: dict) -> None:
        node = self.workflow.nodes[unit["node"]]
        role, result = self.roles[node.target], body.get("result")
        self._log("worker_report", node.name, body.get("data"), result=result, summary=body.get("summary", ""),
                  repo=(unit["repo"] or {}).get("name"))
        if result not in role.results:
            return self._escalate(f"{node.name}.bad_report", f"result {result!r} is not one of {role.results}")
        unit["result"] = result
        reports = self.state.context.setdefault("reports", {})
        reports.pop(node.name, None)  # the order of the dict is that of the last pass of each node
        reports[node.name] = body
        data = body.get("data") or {}
        if data.get("drafts"):
            self.state.context["drafts"] = data["drafts"]
        self._correct_repos(data.get("repos"))
        if isinstance(data.get("gates"), dict):
            self._tighten_gates(data["gates"])

    def _tighten_gates(self, wanted: dict) -> None:
        """A role may tighten the remaining gates (skip < park < ask), never loosen them."""
        known = {gate: policy for gate, policy in wanted.items() if gate in self.state.gates and policy in POLICIES}
        self.state.gates = trust.tighten(self.state.gates, known)
        self._log("gates", self.state.node, gates=self.state.gates)

    def _correct_repos(self, reported: list | None) -> None:
        """The repos a role reports replace those in play; nothing reported, nothing changes."""
        if not reported:
            return
        try:
            self.state.context["in_play"] = scope.resolve_in_play(self._configured(), None, list(reported))
        except ValueError as error:
            self._escalate("repos.unknown", str(error))

    def _on_question(self, message) -> None:
        body, consult = message.body, (self.state.waiting or {}).get("consult")
        if consult and body.get("unit") == consult["unit"]:  # the consulted role asks the owner
            return self._escalate("question", body.get("question", ""),
                                  {"worker": consult["worker"], "ask_id": body.get("ask_id")})
        unit = self._live_unit(message)
        if unit is None:
            return
        self._log("question", unit["node"], body)
        relayed = body["unit"].endswith(RELAY)
        if body.get("to") in self.roles and not relayed:
            return self._relay_question(unit, body)
        asker = unit["relay"]["worker"] if relayed else unit["worker"]
        self._escalate("question", body.get("question", ""), {"worker": asker, "ask_id": body.get("ask_id")})

    def _relay_question(self, unit: dict, body: dict) -> None:
        node = self.workflow.nodes[unit["node"]]
        if relay := unit["relay"]:  # only one question relayed at a time (already journaled)
            if (body["to"], body.get("question")) != (relay["role"], relay.get("question")):
                self._refuse_question(unit, body.get("ask_id"), relay["role"])
            return
        unit["rounds"] += 1
        if unit["rounds"] > self.ports.config.get("max_exchange_rounds", 3):
            return self._escalate(f"{node.name}.loop", f"too many questions: {body.get('question', '')}")
        instruction = f"Answer this question from the {self.roles[node.target].name}: {body.get('question', '')}"
        worker = self._start_worker(self.roles[body["to"]], node, instruction, self._cwd(None),
                                    unit["key"] + RELAY, unit["repo"])
        unit["relay"] = {"worker": worker.id, "ask_id": body.get("ask_id"), "role": body["to"],
                         "question": body.get("question"), "active_at": self.clock(), "nudges": 0}

    def _refuse_question(self, unit: dict, ask_id: str, pending_role: str) -> None:
        answer = (f"Not relayed: your question to {pending_role} is still pending. "
                  "Wait for its answer, then ask this one again if you still need it.")
        try:
            self.orch.answer_worker(unit["worker"], ask_id, answer)
            self._log("answer", unit["node"], ask_id=ask_id, answer=answer, by="run")
        except Exception as error:  # an undelivered answer does not kill the run
            self._log("fact", unit["node"], undelivered=str(error))

    def _end_relay(self, unit: dict, message) -> None:
        relay, answer = unit["relay"], message.body.get("summary", "")
        self.orch.answer_worker(unit["worker"], relay["ask_id"], answer)
        self._log("answer", unit["node"], ask_id=relay["ask_id"], answer=answer, by=relay["role"])
        unit.update(relay=None, active_at=self.clock())
        self._correct_repos(scope.widened_in_play(self.state.context, (message.body.get("data") or {}).get("repos")))

    def _keep_late_answer(self, message) -> None:
        """The answer of a relay nobody awaits any more: kept in the journal and on the open escalation."""
        answer = {"answer": message.body.get("summary", ""), "by": message.sender}
        self._log("answer", self.state.node, late=True, **answer)
        if escalation := (self.state.waiting or {}).get("escalation"):
            escalation.setdefault("late_answers", []).append(answer)

    # ---------- the remedies ----------

    def _on_remedy(self, message) -> None:
        try:
            remedy = Remedy.from_body(message.body)
        except ValueError as error:
            return self._refuse_remedy(str(error))
        self._log("remedy", self.state.node, message.body)
        if remedy.decided_alone:
            self._log("decided_alone", self.state.node, remedy=remedy.remedy, instruction=remedy.instruction)
            if self.state.issue is not None:
                self.ports.code_host.add_label(self.state.project, self.state.issue, "decided-alone")
        effects = {"approve": self._decide, "revise": self._decide, "retry": self._retry, "send_back": self._send_back,
                   "answer": self._answer, "consult": self._consult, "reask": self._nudge, "resume": self._nudge,
                   "rerun_ci": self._rerun_ci, "override": self._override, "park": self._park}
        effects[remedy.remedy](remedy, self.workflow.nodes[self.state.node])

    def _refuse_remedy(self, reason: str) -> None:
        """Journal the inapplicable remedy; the open escalation goes back to the owner, who thus knows its failure."""
        self._log("remedy", self.state.node, ignored=reason)
        if (self.state.waiting or {}).get("escalation"):
            escalations.requeue(self.ports, self.state)

    def _decide(self, remedy: Remedy, node) -> None:
        if node.kind != "gate":
            return
        target = node.on[remedy.remedy].next if remedy.remedy in node.on else None
        if remedy.instruction and target:  # the instruction of a `revise` goes to the node that takes over
            self.state.context.setdefault("instructions", {})[target] = remedy.instruction
        self._finish_node(node, remedy.remedy)

    def _retry(self, remedy: Remedy, node) -> None:
        self._restart(node.name, remedy.instruction, remedy.repo)

    def _send_back(self, remedy: Remedy, node) -> None:
        if remedy.node in self.workflow.nodes:
            self._restart(remedy.node, remedy.instruction, remedy.repo)

    def _park(self, remedy: Remedy, node) -> None:
        self._end("parked")

    def _restart(self, name: str, instruction: str | None, repo: str | None = None) -> None:
        self._stop_workers()
        if repo:  # a `--repo` remedy only replays that repo
            scope.refocus(self.state.context, self.state.node, repo)
        if instruction:
            self.state.context.setdefault("instructions", {})[name] = instruction
        self._enter(name)

    def _answer(self, remedy: Remedy, node) -> None:
        escalation = (self.state.waiting or {}).get("escalation")
        if not escalation or escalation["cause"] != "question":
            return
        try:
            self.orch.answer_worker(escalation["worker"], escalation["ask_id"], remedy.answer)
        except Exception as error:  # an undelivered answer does not kill the run
            return self._refuse_remedy(f"answer not delivered: {error}")
        self._log("answer", node.name, ask_id=escalation["ask_id"], answer=remedy.answer, by="owner")
        self.state.waiting["escalation"], self.state.status = None, "waiting"  # _apply resumes it if no consult

    def _consult(self, remedy: Remedy, node) -> None:
        role = self.roles[remedy.role]
        key = f"{self.state.id}:{node.name}:{self.state.passes.get(node.name, 1)}:consult"
        worker = self._start_worker(role, node, remedy.instruction or "", self._cwd(None), key)
        self.state.waiting = self.state.waiting or {"units": []}
        self.state.waiting.update(consult={"worker": worker.id, "role": role.name, "unit": key}, escalation=None)
        self.state.status = "waiting"

    def _nudge(self, remedy: Remedy, node) -> None:
        consult = (self.state.waiting or {}).get("consult")
        if not (targets := [consult] if consult else self._pending_workers()):
            return self._refuse_remedy(f"nobody to {remedy.remedy} at node {node.name}")
        for unit in targets:
            self._nudge_worker(unit, remedy.remedy)
        self.state.waiting["escalation"], self.state.status = None, "waiting"  # _apply resumes it if no consult

    def _nudge_worker(self, unit: dict, nudge: str) -> None:
        self.orch.nudge_worker(unit["worker"], NUDGES[nudge])
        unit["active_at"] = self.clock()

    def _rerun_ci(self, remedy: Remedy, node) -> None:
        for repo in self._in_play(node):
            if (pr := scope.slot(self.state.context, repo["name"]).get("pr")) is not None:
                self.ports.code_host.rerun_ci(repo.get("project") or self.state.project, pr)
        self._restart(node.name, remedy.instruction)

    def _override(self, remedy: Remedy, node) -> None:
        self.state.context.setdefault("overrides", {})[node.name] = True
        self._restart(node.name, remedy.instruction)

    # ---------- the nodes: one same sequence of units, one per worker, per repo or per branch ----------

    def _units(self, node) -> list[dict]:
        if node.kind == "parallel":
            branches = [(name, None) for name in node.target]
        elif node.for_each:
            branches = [(node.name, repo) for repo in self._in_play(node)]
        else:
            branches = [(node.name, None)]
        passage = self.state.passes.get(node.name, 1)
        return [unit_tools.new_unit(self.state.id, name, passage, repo) for name, repo in branches]

    def _advance_units(self, node) -> None:
        units = self.state.waiting["units"]
        for unit in units:
            if unit["result"] is None:
                self._play_unit(unit)
            if self.state.status != "running":
                return
            if node.kind != "parallel" and unit["result"] not in SUCCESS:
                break
        result = unit_tools.combine(node, units)
        if result is None:
            self.state.status = "waiting"
        else:
            self._finish_node(node, result)

    def _play_unit(self, unit: dict) -> None:
        node = self.workflow.nodes[unit["node"]]
        if node.kind == "action":
            self._run_actions(unit, node)
        elif unit["worker"] is None:
            worker = self._start_worker(self.roles[node.target], node, self._instruction(node, unit),
                                        self._cwd(unit), unit["key"], unit["repo"])
            unit.update(worker=worker.id, active_at=self.clock(), nudges=0)

    def _start_worker(self, role, node, instruction: str, cwd: str, unit_key: str, repo: dict | None = None):
        text = role_prompt(role, self.state, node, instruction, unit_key)
        worker = self.orch.start_worker(self.address, role.name, text, cwd, role.cli, role.model)
        self._log("worker_started", node.name, worker=worker.id, role=role.name, repo=(repo or {}).get("name"))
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
        if noted := self.store.action_done(key):
            return noted["result"]
        repo = unit["repo"] or scope.home_repo(self._configured())
        try:
            outcome = self.actions[name](ActionContext(self.state, self.ports, self.ports.config, repo))
        except Exception as error:  # an action that crashes goes up to the owner
            self._escalate("action.error", f"{name}: {error}")
            return "error"
        self._log("action_result", unit["node"], action=name, result=outcome.result,
                  repo=(unit["repo"] or {}).get("name"))
        if outcome.result != "wait":
            self._log("action_done", unit["node"], key=key, result=outcome.result, data=outcome.data)
        return outcome.result

    def _play_gate(self, node) -> None:
        gates = self.state.gates  # `*`: a run from before 0.8.0; a gate the launch did not resolve waits
        policy = gates.get(node.target) or gates.get("*", "ask")
        self._log("gate", node.name, gate=node.target, policy=policy)
        if policy == "skip":
            self._finish_node(node, "approve")
        elif policy == "park":
            self._end("parked")
        else:
            self._escalate(f"gate.{node.target}", f"decision needed at gate {node.target}: approve or revise")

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
        scope.update_focus(self.state.context, node.name, result, bool(transition.max), units)
        if transition.max:
            key = f"{node.name}.{result}"
            self.state.passes[key] = self.state.passes.get(key, 0) + 1
            if self.state.passes[key] > transition.max:
                return self._escalate(f"{node.name}.loop", f"{key} came back more than {transition.max} times")
        if transition.next in ENDINGS:
            self._end(ENDINGS[transition.next])
        elif transition.next == "escalate":
            said = self.state.context.get("reports", {}).get(node.name, {}).get("summary")
            cause = f"{node.name}.{result}"
            self._escalate(cause, f"workflow sends {cause} to the owner" + (f": {said}" if said else ""))
        else:
            self._enter(transition.next)

    def _enter(self, name: str) -> None:
        self.state.node, self.state.waiting, self.state.status = name, None, "running"
        self.state.passes[name] = self.state.passes.get(name, 0) + 1

    # ---------- escalation, silence, end ----------

    def _escalate(self, cause: str, context: str = "", extra: dict | None = None) -> None:
        self.state.waiting = self.state.waiting or {"units": []}
        self.state.waiting["escalation"] = {"cause": cause, **(extra or {})}
        self.state.status = "escalated"
        escalations.escalate(self.ports, self.state, cause, context, self.address)

    def _watch_silence(self) -> None:
        if self.state.status != "waiting":
            return
        for unit in self._pending_workers():
            if self.clock() - unit.get("active_at", 0) <= self._silence_seconds():
                continue
            if unit.get("nudges", 0) < len(NUDGES):
                nudge = tuple(NUDGES)[unit.get("nudges", 0)]
                self._nudge_worker(unit, nudge)
                self._log("remedy", self.state.node, remedy=nudge, by="run")
                unit["nudges"] = unit.get("nudges", 0) + 1
            else:
                held = f"; held blocked report: {unit['held']}" if "held" in unit else ""
                self._escalate("worker.dead", f"worker {unit['worker']} is silent{held}", {"worker": unit["worker"]})
                break
        self._save()

    def _next_deadline(self) -> int:
        left = [u.get("active_at", 0) + self._silence_seconds() - self.clock() for u in self._pending_workers()]
        return max(1, math.ceil(min(left)) + 1) if left else 0

    def _silence_seconds(self) -> float:
        return self.ports.config.get("worker_silence_minutes", 20) * 60

    def _pending_workers(self) -> list[dict]:
        units = (self.state.waiting or {}).get("units", [])
        return [u["relay"] or u for u in units if u["worker"] and u["result"] is None]  # whom we are waiting for

    def _end(self, status: str) -> None:
        self._stop_workers()
        self.state.status, self.state.waiting = status, None
        self._log("run_finished", self.state.node, status=status)
        finish.announce(self.ports, self.state, self.address)

    def _stop_workers(self) -> None:
        for unit in (self.state.waiting or {}).get("units", []):
            for worker in (unit["worker"], (unit["relay"] or {}).get("worker")):
                if worker and unit["result"] is None:
                    self.orch.stop_worker(worker)

    # ---------- small tools ----------

    def _configured(self) -> list[dict]:
        repos = scope.repos_for_run(self.ports.config.get("repos") or [], self.state.context)
        return repos or [{"name": self.state.project, "path": self.state.context.get("repo_path", "")}]

    def _in_play(self, node=None) -> list[dict]:
        """The repos a `for_each` node plays now (the repos of the issue, narrowed by the focus)."""
        context = self.state.context
        if "in_play" not in context:
            context["in_play"] = scope.resolve_in_play(self._configured(), self._issue_repos())
        return scope.repos_to_play(self._configured(), context["in_play"], scope.focus_of(context, node, self.actions))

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
