"""Le monitor : il observe et envoie des faits, il ne décide ni ne lance jamais (vision §5.1, architecture §3, §6).

Au repos aucun token n'est consommé : le monitor regarde les boîtes sans les consommer, réveille dans son terminal
l'agent qui juge (first-mate, captains) une seule fois par lot, et signale aux bonnes adresses ce qui change dans
le monde (processus mort, CI, PR).
"""

import os
import sys
import time
from datetime import datetime, timezone
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import NamedTuple

from runwright import (building, capacity, costs, defects, dock, doctor_report, escalations, launch as launching, rework,
                       routing, triggers, waiting_snapshot)
from runwright.round_cache import RoundCache
from runwright.config import REWORK, dock_state, project_config, queue_settings, registered_projects, release_notes

AGENT_NAME = "monitor"
SENDER = "monitor"
ENDED_STATUSES = ("done", "parked", "failed")
WAKE_TEXT = "You have unread messages in your runwright mailbox. Check it now with `runwright check` and handle them."
GITHUB_INTERVAL = 120  # secondes entre deux tours GitHub (`[monitor] github_interval_seconds`)
MILESTONE_INTERVAL = 300  # secondes entre deux lectures du milestone d'une mission (`[monitor] milestone_interval_seconds`)
DOCTOR_INTERVAL = 600  # secondes entre deux rapports du doctor (`[monitor] doctor_interval_seconds`)
BUDGET_WARNING = 0.8  # la part du budget d'une mission à laquelle son captain est prévenu


def tick(ports, config, now, memory: dict | None = None, pid_alive=None, probes=None, github: bool = True) -> list[str]:
    """Un tour : réveille les agents, relivre les escalades et les `run.done`, surveille les runs vivants, passe les
    sondes de projet ; rend ce qui a été fait. Une étape en panne est dite, et les suivantes passent quand même.

    `github=False` : un tour sans lecture périodique de GitHub (PR, CI, merge, file, sondes de projet) ; la boucle les
    passe toutes les `[monitor] github_interval_seconds`. `memory`, `pid_alive` et `probes` sont injectables.
    """
    memory = memory if memory is not None else {}
    pid_alive = pid_alive or _pid_alive
    probes = PROBES if probes is None else probes
    ports = replace(ports, code_host=RoundCache(ports.code_host))  # une liste par projet et par tour
    done = _pause_while_limited(ports) if github else []
    github = github and not done
    done += _step("wake", partial(wake_agents, ports, memory))
    done += _step("redeliver", partial(redeliver_escalations, ports))
    done += _step("run.done", partial(redeliver_run_done, ports))
    done += _step("watch", partial(watch_runs, ports, pid_alive, config, github))
    done += _step("probes", partial(run_probes, ports, config, now, probes, github))
    return done


def _pause_while_limited(ports) -> list[str]:
    """Sous une limite de débit de GitHub, le tour GitHub n'a pas lieu : une ligne le dit, le reste du tour passe."""
    until = ports.code_host.rate_limited_until()
    if until is None:
        return []
    return [f"GitHub is rate limited until {datetime.fromtimestamp(until, timezone.utc):%H:%M:%S} UTC: GitHub checks paused"]


def _step(name: str, step) -> list[str]:
    try:
        return step()
    except Exception as error:  # une étape en panne ne doit pas priver le tour des suivantes
        return [f"error in {name}: {error}"]


def main(ports, config, sleep=time.sleep, keep_going=lambda: True, clock=lambda: datetime.now(timezone.utc)) -> None:
    """La boucle du monitor : s'enregistre comme agent, puis un tour par intervalle, journal sur la sortie.

    Les boîtes et les morts sont vus à chaque tour ; GitHub n'est interrogé que toutes les `github_interval_seconds`."""
    interval = config["monitor"]["interval_seconds"]
    terminal = next((a["terminal"] for a in ports.store.agents() if a["name"] == AGENT_NAME), "")
    ports.store.save_agent(AGENT_NAME, terminal, "running")  # garde le terminal que `runwright setup` a inscrit
    memory: dict = {}
    last_github = None
    while keep_going():
        now = clock()
        github = _github_due(last_github, now, config)
        last_github = now if github else last_github
        _run_one_tick(ports, config, memory, now, github)
        sleep(interval)


def _github_due(last, now, config) -> bool:
    """Vrai au premier tour, puis une fois par `[monitor] github_interval_seconds`."""
    every = config["monitor"].get("github_interval_seconds", GITHUB_INTERVAL)
    return last is None or (now - last).total_seconds() >= every


# ---------- 1. réveiller les agents qui jugent ----------

def wake_agents(ports, memory: dict) -> list[str]:
    """Réveille chaque agent dont la boîte a du non-lu, une seule fois pour le même lot."""
    done = []
    for agent in _judging_agents(ports):
        try:
            done += _wake(ports, memory, agent)
        except Exception as error:  # une boîte en panne ne doit pas empêcher de réveiller les autres
            done.append(f"error on {agent['name']}: {error}")
    return done


def _wake(ports, memory: dict, agent: dict) -> list[str]:
    lot = _unread_lot(ports, agent["name"])
    if not lot:
        memory.pop(agent["name"], None)  # boîte vidée : le prochain lot réveillera
        return []
    if memory.get(agent["name"]) == lot:
        return []
    ports.orchestrator.send_to_terminal(agent["terminal"], WAKE_TEXT)
    memory[agent["name"]] = lot
    return [f"woke {agent['name']} ({len(lot)} unread)"]


def _judging_agents(ports) -> list[dict]:
    """Ceux de `routing.judging_agents` qui ont un terminal : un captain `closed` garde le sien mais n'est plus jugé."""
    judging = set(routing.judging_agents(ports.store))
    return [a for a in ports.store.agents() if a.get("terminal") and a["name"] in judging]


def _unread_lot(ports, address: str) -> tuple:
    """L'empreinte du non-lu (les ids des messages), vide si la boîte est lue."""
    if not ports.orchestrator.has_unread(address):
        return ()
    return tuple(message.id for message in ports.orchestrator.check(address))


# ---------- 1 bis. les escalades non livrées ----------

def redeliver_escalations(ports) -> list[str]:
    """Relivre, dès que l'envoi passe, l'escalade des runs encore `escalated` qui n'avait pas pu partir."""
    done = []
    for run in ports.store.runs(live_only=True):
        if run["status"] == "escalated":
            done += escalations.redeliver(ports, run["id"])
    return done


# ---------- 1 ter. les `run.done` non livrés ----------

def redeliver_run_done(ports) -> list[str]:
    """Relivre, dès que l'envoi passe, le `run.done` qu'un run fini n'avait pas pu envoyer, une fois."""
    done = []
    for run_id, lost in _lost_run_done(ports.store).items():
        if ports.store.load_run(run_id)["status"] in ENDED_STATUSES:  # un run repris annoncera sa prochaine fin
            done += _redeliver_one_run_done(ports, run_id, lost)
    return done


def _lost_run_done(store) -> dict[str, dict]:
    """Par run, l'événement du `run.done` encore à livrer : ni livré depuis, ni périmé par une fin plus récente.

    Un événement sans `body` (d'avant le correctif de #107) n'a rien gardé à renvoyer."""
    kinds = ("run_finished", "run_done_undelivered", "run_done_delivered")
    events = sorted((event for kind in kinds for event in store.events(kind=kind)), key=lambda event: event["id"])
    latest = {event["run_id"]: event for event in events}
    return {run_id: event for run_id, event in latest.items()
            if event["kind"] == "run_done_undelivered" and "body" in event["data"]}


def _redeliver_one_run_done(ports, run_id: str, lost: dict) -> list[str]:
    data = lost["data"]
    address = partial(routing.address_of_saved_run, ports.store, ports.code_host, run_id, data["to"])
    delivery = routing.deliver(ports.orchestrator, address, "fact", data["body"], f"run:{run_id}")
    if "undelivered" in delivery:
        return []  # toujours injoignable : le prochain tour réessaie
    ports.store.append(run_id, "run_done_delivered", lost["node"], delivery)
    return [f"delivered the run.done of run:{run_id} to {delivery['to']}"]


# ---------- 2. les runs vivants ----------

def watch_runs(ports, pid_alive, config: dict | None = None, github: bool = True) -> list[str]:
    """Pour chaque run vivant : signale sa mort ; et, aux tours GitHub, ce que devient la PR qu'il attend, la
    décision de merge et le statut de son issue."""
    done = []
    for run in ports.store.runs(live_only=True):
        try:
            done += _signal_death(ports, run, pid_alive) or (_github_signals(ports, run) if github else [])
            done += _queue_status(ports, config or {}, run) if github else []
        except Exception as error:  # un run illisible ne doit pas arrêter la surveillance des autres
            done.append(f"error on run:{run['id']}: {error}")
    return done


def _github_signals(ports, run: dict) -> list[str]:
    return _signal_pull_request(ports, run) or _merge_decision(ports, run)


def _signal_death(ports, run: dict, pid_alive) -> list[str]:
    reason = _death_of(ports, run, pid_alive)
    if not reason:
        return []
    key = f"run.dead:{run['id']}:{run.get('pid')}"
    if _already_sent(ports, run["id"], key, "run.dead"):
        return []  # un run mort le reste jusqu'à sa reprise : aucune lecture GitHub pour le redire
    owner = routing.owner_of(ports.store, ports.code_host, run["project"], run.get("issue"), run.get("mission"))
    detail = {"reason": reason, "run": run["id"], "project": run["project"], "issue": run.get("issue")}
    return _send_once(ports, key, run["id"], owner, "run.dead", f"run:{run['id']}", detail)


def _death_of(ports, run: dict, pid_alive) -> str | None:
    pid, terminal = _process_of(run)
    if pid is not None and not pid_alive(pid):
        return f"process {pid} is gone"
    if terminal and not ports.orchestrator.terminal_alive(terminal):
        return f"terminal {terminal} is gone"
    return None


def _process_of(run: dict) -> tuple[int | None, str | None]:
    """Le pid et le terminal du run, là où le store les expose (haut du run, sinon son contexte)."""
    context = run.get("context") or {}
    return run.get("pid", context.get("pid")), run.get("terminal", context.get("terminal"))


def _signal_pull_request(ports, run: dict) -> list[str]:
    if run["status"] != "waiting":
        return []
    sent = []
    for project, pr in _pull_requests(run):
        sent += _signal_one_pull_request(ports, run, project, pr)
    return sent


def _pull_requests(run: dict) -> list[tuple[str, int]]:
    """Les PR du run, une par repo (`context["repos"]`), ou l'ancienne PR à plat."""
    context = run.get("context") or {}
    found = [(repo.get("project") or run["project"], repo["pr"]) for repo in (context.get("repos") or {}).values()
             if repo.get("pr") is not None]
    return found or ([(run["project"], context["pr"])] if context.get("pr") is not None else [])


def _signal_one_pull_request(ports, run: dict, project: str, pr: int) -> list[str]:
    fact = _pull_request_fact(ports.code_host, project, pr)
    key = f"pr:{run['id']}:{project}:{pr}:{_visit(run)}"  # chaque nouvelle attente reçoit le fait une fois
    if _last_fact(ports.store, run["id"], key) == fact:
        return []
    if fact == "ci.pending":
        _remember_fact(ports.store, run["id"], key, fact)  # la CI repart : le prochain rouge compte à nouveau
        return []
    address = routing.address_for_fact(ports.store, ports.code_host, {"run": run["id"]})
    detail = {"pr": pr, "project": project, "issue": run.get("issue")}
    _send_fact(ports, run["id"], key, address, fact, f"pr:{pr}", detail)
    return [f"sent {fact} to {address}"]


def _visit(run: dict) -> str:
    """Le passage du run à son nœud : `<nœud>:<n>`."""
    return f"{run.get('node')}:{run.get('passes', {}).get(run.get('node'), 1)}"


def _pull_request_fact(code_host, project: str, pr: int) -> str:
    """Le fait qui décrit la PR : sa clôture d'abord, sinon l'état de sa CI."""
    state = code_host.pull_request(project, pr).state
    if state in ("merged", "closed"):
        return f"pr.{state}"
    return {"green": "ci.green", "red": "ci.red"}.get(code_host.ci_status(project, pr), "ci.pending")


# ---------- 2 bis. le gate `merge` qui attend le director ----------

def _merge_decision(ports, run: dict) -> list[str]:
    """Un run arrêté au gate `merge` : quand le director a
    mergé toutes ses PR sur GitHub, c'est son oui : le monitor envoie le remède `approve` au run (une fois) ; sinon, une
    review qui demande des changements envoie le remède `revise`."""
    if ((run.get("waiting") or {}).get("escalation") or {}).get("cause") != "gate.merge":
        return []
    prs = _pull_requests(run)
    if prs and all(ports.code_host.pull_request(project, pr).state == "merged" for project, pr in prs):
        return _approve_merged(ports, run)
    return _revise_on_review(ports, run)


def _approve_merged(ports, run: dict) -> list[str]:
    key = f"merge.approved:{run['id']}:{run.get('passes', {}).get(run['node'], 1)}"
    if _last_fact(ports.store, run["id"], key) == "merge.approved":
        return []
    ports.orchestrator.send(f"run:{run['id']}", "remedy", {"remedy": "approve"}, SENDER)
    _remember_fact(ports.store, run["id"], key, "merge.approved")
    return [f"approved the merge gate of run:{run['id']}: the director merged its pull requests"]


def _revise_on_review(ports, run: dict) -> list[str]:
    """Les reviews du director pas encore traitées font un seul `revise` ; chacune est notée, une fois pour toutes."""
    found = _unhandled_reviews(ports, run)
    if not found:
        return []
    instruction = "\n\n".join(_review_block(project, pr, review) for project, pr, review in found)
    ports.orchestrator.send(f"run:{run['id']}", "remedy", {"remedy": "revise", "instruction": instruction}, SENDER)
    for project, pr, review in found:
        _remember_fact(ports.store, run["id"], _review_key(run, project, pr, review), "review.handled")
    ids = ", ".join(str(review.id) for _, _, review in found)
    return [f"revised the merge gate of run:{run['id']}: the director requested changes (review {ids})"]


def _unhandled_reviews(ports, run: dict) -> list[tuple]:
    """(projet, PR, review) de toutes les PR du run, les plus anciennes d'abord."""
    found = [(project, pr, review) for project, pr in _pull_requests(run)
             for review in ports.code_host.change_requests(project, pr)
             if _last_fact(ports.store, run["id"], _review_key(run, project, pr, review)) is None]
    return sorted(found, key=lambda one: one[2].submitted_at)


def _review_key(run: dict, project: str, pr: int, review) -> str:
    return f"review.handled:{run['id']}:{project}:{pr}:{review.id}"


def _review_block(project: str, pr: int, review) -> str:
    lines = [f"The director requested changes on pull request {project}#{pr} (review {review.id}):"]
    lines += [review.body] if review.body else []
    if review.comments:
        lines += ["Inline comments:"] + [_comment_line(comment) for comment in review.comments]
    return "\n".join(lines)


def _comment_line(comment) -> str:
    where = comment.path if comment.line is None else f"{comment.path}:{comment.line}"
    return f"- {where}: {comment.body}"


# ---------- 2 ter. le statut de l'issue dit qui doit agir ----------

def _queue_status(ports, config: dict, run: dict) -> list[str]:
    """Un run de building : `to-approve` quand un gate attend, `blocked` sur une autre escalade, `running` une fois
    qu'elle est répondue. Chaque valeur est posée une fois ; `approved`, posée par le director, approuve le gate ;
    `rework` répond à ce que le run attend, qu'il soit de building ou de shaping."""
    if run.get("issue") is None:
        return []
    queue = queue_settings(project_config(run["project"], config))
    escalation = (run.get("waiting") or {}).get("escalation")
    if escalation and (answered := _rework_waiting_run(ports, queue, run, escalation)) is not None:
        return answered
    if run.get("family") == "shaping":
        return []
    cause = (escalation or {}).get("cause")
    if cause is None:
        return _back_to_running(ports, queue, run)
    if cause.startswith("gate."):
        return _at_gate(ports, queue, run)
    return _mark_status(ports, queue, run, "blocked", "blocked")


def _at_gate(ports, queue: dict, run: dict) -> list[str]:
    visit = _visit(run)
    noted = _last_fact(ports.store, run["id"], _status_key(run))
    if noted == f"approved@{visit}":
        return []  # le remède est parti, le run ne l'a pas encore lu
    if noted != f"to_approve@{visit}":
        return _mark_status(ports, queue, run, "to_approve", f"to_approve@{visit}")
    value = ports.code_host.get_issue(run["project"], run["issue"]).fields.get(queue["field"])
    if not queue["approved"] or value != queue["approved"]:
        return []
    ports.orchestrator.send(f"run:{run['id']}", "remedy", {"remedy": "approve"}, SENDER)
    done = [f"approved the gate of run:{run['id']}: the director set {value!r} on the issue"]
    return done + _mark_status(ports, queue, run, "in_progress", f"approved@{visit}")


def _rework_waiting_run(ports, queue: dict, run: dict, escalation: dict) -> list[str] | None:
    """Le run attend et le director a mis l'issue en `rework` : ses commentaires depuis le début de l'attente répondent à
    l'escalade (`rework.remedy_for`), une fois par attente. None quand rien de cela ne s'applique."""
    began = _wait_began(ports.store, run["id"])
    if began is None:
        return None
    fact = f"reworked@{began['id']}"
    if _last_fact(ports.store, run["id"], _status_key(run)) == fact:
        return []  # le remède est parti, le run ne l'a pas encore lu
    issue = ports.code_host.get_issue(run["project"], run["issue"])
    if str(issue.fields.get(queue["field"]) or "").lower() != REWORK:
        return None
    comments = rework.comments_since(ports.code_host, run["project"], run["issue"], began["at"])
    remedy = rework.remedy_for(escalation, rework.instruction(run["issue"], comments, "this run began waiting"))
    ports.orchestrator.send(f"run:{run['id']}", "remedy", remedy, SENDER)
    done = [f"sent the director's rework to run:{run['id']} ({remedy['remedy']})"]
    return done + _mark_status(ports, queue, run, "in_progress", fact)


def _wait_began(store, run_id: str) -> dict | None:
    """L'escalade où le run attend : la dernière du journal qui n'est pas une relivraison."""
    began = [event for event in store.events(run_id, "escalation") if not event["data"].get("resent")]
    return began[-1] if began else None


def _back_to_running(ports, queue: dict, run: dict) -> list[str]:
    noted = _last_fact(ports.store, run["id"], _status_key(run))
    if noted is None or noted == "running" or noted.startswith(("approved@", "reworked@")):
        return []
    return _mark_status(ports, queue, run, "in_progress", "running")


def _mark_status(ports, queue: dict, run: dict, name: str, fact: str) -> list[str]:
    """Pose la valeur de file `name`, une fois par `fact` ; une valeur vide dans `[queue]` n'écrit rien."""
    value, key = queue[name], _status_key(run)
    if _last_fact(ports.store, run["id"], key) == fact:
        return []
    _remember_fact(ports.store, run["id"], key, fact)
    if not value:
        return []
    try:
        ports.code_host.set_field(run["project"], run["issue"], queue["field"], value)
    except Exception as error:  # le champ n'a pas cette valeur : la file ne bouge pas, le run non plus
        return [f"cannot mark {run['project']}#{run['issue']} {value!r}: {error}"]
    return [f"marked {run['project']}#{run['issue']} {value!r}"]


def _status_key(run: dict) -> str:
    return f"queue.status:{run['id']}"


# ---------- 3. les faits de projet (machine) ----------

def run_probes(ports, config, now, probes, github: bool = True) -> list[str]:
    """Point d'extension : chaque sonde `(ports, config, now) -> list[str]` observe le projet et envoie ses faits.
    Hors d'un tour GitHub, les sondes de `GITHUB_PROBES` ne passent pas."""
    done = []
    for probe in [p for p in probes if github or p not in GITHUB_PROBES]:
        done += probe(ports, config, now)
    return done


def probe_issues(ports, config, now) -> list[str]:
    """`issue.triggered` et `issue.unblocked` : une lecture de la file par projet et par tour, pour les deux faits et pour
    l'instantané des issues qui attendent."""
    return _probe_triggered(ports, config, now, (_signal_triggered, _signal_unblocked))


def probe_unblocked(ports, config, now) -> list[str]:
    """`issue.unblocked` : une issue déclenchée, sans run, dont les bloqueurs (ouverts au tour d'avant) sont fermés."""
    return _probe_triggered(ports, config, now, (_signal_unblocked,))


def _shaping_lane_free(ports, settings: dict, project: str) -> bool:
    mission = ports.store.active_mission(project)
    settings = launching.config_of_mission(settings, mission)
    return capacity.refusal(ports.store, settings, mission, "shaping", project) is None


def known_projects(ports, config) -> list[str]:
    """Les projets des runs en base, plus ceux que le registre de la machine inscrit (`[projects.<alias>]`)."""
    return sorted({run["project"] for run in ports.store.runs()} | set(registered_projects(config)))


def _probe_triggered(ports, config, now, signals) -> list[str]:
    """La file est lue et notée même à quai ; à quai, aucun signal n'est envoyé ni noté (la migration des champs pose des
    `ready`) : il part après `sail`."""
    queues, done = _read_queues(ports, config)
    if not done:  # une file lue en partie n'efface jamais le dernier instantané (ADR 0007)
        done = _step("waiting", partial(_record_waiting, ports, config, now, queues))
    if dock_state():
        return done
    for queue in queues:
        for triggered in queue.found:
            for signal in signals:
                done += _safely(ports, queue.project, triggered.issue,
                                partial(signal, triggered=triggered, settings=queue.settings))
    return done


class _Queue(NamedTuple):
    """La file d'un projet, lue une fois dans le tour : sa config et ses issues déclenchées."""
    project: str
    settings: dict
    found: list


def _read_queues(ports, config) -> tuple[list[_Queue], list[str]]:
    """Les files lues, et une ligne par projet qui ne l'a pas été."""
    queues, errors = [], []
    for project in known_projects(ports, config):
        try:
            settings = project_config(project, config)
            triggers.check(settings, capacity.layers_of(settings, None))
            queues.append(_Queue(project, settings, building.triggered_issues(ports, settings, project)))
        except Exception as error:  # un projet illisible ne doit pas arrêter les autres
            errors.append(f"error on {project}: {error}")
    return queues, errors


def _record_waiting(ports, config, now, queues: list[_Queue]) -> list[str]:
    rows = [row for queue in _in_registry_order(config, queues)
            for row in building.waiting_rows(ports, queue.settings, queue.project, queue.found)]
    if waiting_snapshot.write(rows, now=now):
        return []
    return [f"waiting snapshot not written: {waiting_snapshot.default_path()}"]


def _in_registry_order(config, queues: list[_Queue]) -> list[_Queue]:
    """Les projets inscrits dans l'ordre du registre, puis les autres, dans l'ordre reçu."""
    registry = registered_projects(config)
    return sorted(queues, key=lambda queue: registry.index(queue.project) if queue.project in registry else len(registry))


def _safely(ports, project: str, issue, signal) -> list[str]:
    try:
        return signal(ports, project, issue)
    except Exception as error:  # une issue illisible ne doit pas arrêter les autres
        return [f"error on {project}#{issue.number}: {error}"]


def _signal_triggered(ports, project: str, issue, triggered, settings: dict) -> list[str]:
    """Une fois par issue, par statut et par essai ; un shaping n'est signalé que si un couloir est libre, et de nouveau
    dès qu'un shaping finit (un lancement refusé faute de couloir repart quand un se libère)."""
    shaping = triggered.family == "shaping"
    if shaping and not _shaping_lane_free(ports, settings, project):
        return []
    key = f"issue.triggered:{project}#{issue.number}:{triggered.status}:{building.attempts(ports.store, project, issue.number)}"
    key += f":{capacity.ended_runs(ports.store, 'shaping')}" if shaping else ""
    if _already_sent(ports, _journal_of(project, issue.number), key, "issue.triggered"):
        return []
    owner = routing.owner_of(ports.store, ports.code_host, project, issue.number)
    detail = {"project": project, "issue": issue.number, "title": issue.title, "status": triggered.status,
              "workflow": triggered.route.workflow if triggered.route else None}
    return _send_once(ports, key, _journal_of(project, issue.number), owner, "issue.triggered",
                      f"{project}#{issue.number}", detail)


def _signal_unblocked(ports, project: str, issue, triggered, settings: dict) -> list[str]:
    if not issue.blocked_by:
        return []
    journal = _journal_of(project, issue.number)
    key = f"issue.unblocked:{project}#{issue.number}"
    if any(ports.code_host.get_issue(project, n).state == "open" for n in issue.blocked_by):
        if _last_fact(ports.store, journal, key) != "issue.blocked":
            _remember_fact(ports.store, journal, key, "issue.blocked")
        return []
    if _last_fact(ports.store, journal, key) != "issue.blocked":
        return []  # jamais vue bloquée, ou déjà signalée
    owner = routing.owner_of(ports.store, ports.code_host, project, issue.number)
    _send_fact(ports, journal, key, owner, "issue.unblocked", f"{project}#{issue.number}",
               {"project": project, "issue": issue.number, "title": issue.title})
    return [f"sent issue.unblocked to {owner}"]


def _journal_of(project: str, number: int) -> str:
    """Le journal d'une issue sans run : c'est là que le dédoublonnage de ses faits s'accroche en base."""
    return f"issue:{project}#{number}"


def probe_dock(ports, config, now) -> list[str]:
    """Le quai : `docking` devient `docked` quand plus aucun run ne vit (`runwright/dock.py`)."""
    return dock.settle(ports)


def probe_costs(ports, config, now) -> list[str]:
    """Chiffre les journaux de Claude Code qui ont bougé (`[costs] transcripts`) ; sans ce réglage, rien n'est lu."""
    root = (config.get("costs") or {}).get("transcripts")
    return costs.collect(ports.store, Path(root).expanduser()) if root else []


def probe_budgets(ports, config, now) -> list[str]:
    """Le budget des missions actives : `spent_usd` suit les coûts ; le captain est prévenu à 80 %, puis quand il est
    dépensé, une fois chacun (après quoi `runwright launch` refuse tout nouveau run de la mission)."""
    done = []
    for mission in ports.store.missions():
        if mission["status"] == "active":
            spent = ports.store.mission_spent(mission["id"], mission["captain"])
            if spent != mission.get("spent_usd"):
                ports.store.save_mission({**mission, "spent_usd": spent})
            done += _budget_fact(ports, mission, spent)
    return done


def _budget_fact(ports, mission: dict, spent: float) -> list[str]:
    budget = mission.get("budget_usd")
    if not budget or spent < BUDGET_WARNING * budget:
        return []
    fact = "mission.budget_spent" if spent >= budget else "mission.budget_warning"
    subject = f"mission {mission['id']} has spent {spent:.2f} of its {budget:.2f} USD"
    return _send_once(ports, f"budget:{mission['id']}", f"mission:{mission['id']}", mission["captain"], fact, subject,
                      {"mission": mission["id"], "spent_usd": round(spent, 2), "budget_usd": budget})


def probe_milestones(ports, config, now) -> list[str]:
    """Les issues du milestone de chaque mission active, notées sur la mission pour le programme du dashboard ;
    une mission n'est relue qu'une fois par `[monitor] milestone_interval_seconds`."""
    every = config.get("monitor", {}).get("milestone_interval_seconds", MILESTONE_INTERVAL)
    done = []
    for mission in ports.store.missions():
        if mission["status"] == "active" and _milestone_due(mission, now, every):
            done += _record_milestone(ports, mission)
    return done


def _milestone_due(mission: dict, now, every: int) -> bool:
    read_at = _MILESTONES.get(mission["id"])
    due = read_at is None or (now - read_at).total_seconds() >= every
    if due:
        _MILESTONES[mission["id"]] = now  # même une lecture en échec : on ne martèle pas GitHub
    return due


def _record_milestone(ports, mission: dict) -> list[str]:
    try:
        changed = launching.record_milestone_issues(ports, mission)
    except Exception as error:  # un milestone illisible garde sa liste et n'arrête pas les autres
        return [f"error on {mission['id']}: {error}"]
    return [f"milestone {mission['id']}: {len(mission['issues'])} issues"] if changed else []


def probe_defects(ports, config, now) -> list[str]:
    """`defect.recurred` : une escalade dont la signature est celle d'un défaut de Runwright déjà fermé, vue sur une
    version qui porte son correctif (ou dont le correctif est inconnu). Une fois par issue et par run, au first-mate,
    qui la redépose (`runwright file-issue` la rouvre). Les signatures connues sont relues toutes les
    `[defects] recheck_minutes`."""
    settings = config.get("defects") or {}
    if not settings.get("home"):
        return []
    known = _known_defects(ports, settings, now)
    done = []
    for event in ports.store.events(kind="escalation", since_id=_DEFECTS["last_event"]):
        _DEFECTS["last_event"] = max(_DEFECTS["last_event"], event["id"])
        done += _recurrence(ports, settings["home"], known, event)
    return done


def _known_defects(ports, settings: dict, now) -> dict:
    """{signature: issue fermée} des défauts de Runwright, relus au plus toutes les `recheck_minutes`."""
    read_at, every = _DEFECTS["read_at"], 60 * settings.get("recheck_minutes", 60)
    if read_at is None or (now - read_at).total_seconds() >= every:
        issues = ports.code_host.issues_with_label(settings["home"], defects.LABEL)
        _DEFECTS["known"] = {defects.block_of(i).get("signature"): i for i in issues if i.state == "closed"}
        _DEFECTS["read_at"] = now
    return _DEFECTS["known"]


def _recurrence(ports, home: str, known: dict, event: dict) -> list[str]:
    run = ports.store.load_run(event["run_id"]) or {}
    signature = defects.signature_of(event["data"].get("cause"), run.get("workflow"), event["node"],
                                     event["data"].get("context", ""))
    issue = known.get(signature)
    if issue is None:
        return []
    version = defects.run_context(ports, event["run_id"]).get("version") or ""
    fixed = defects.fixed_in(release_notes(), issue.number)
    if fixed and version and defects.version_key(version) < defects.version_key(fixed):
        return []  # vu sur une version d'avant le correctif : ce n'est pas une récidive
    detail = {"issue": issue.number, "project": home, "signature": signature, "run": event["run_id"],
              "version": version, "fixed_in": fixed}
    return _send_once(ports, f"defect.recurred:{home}#{issue.number}:{event['run_id']}", event["run_id"],
                      routing.FIRST_MATE, "defect.recurred", f"{home}#{issue.number}", detail)


def probe_doctor(ports, config, now) -> list[str]:
    """Le rapport que le dashboard affiche : le doctor est rejoué quand `doctor.json` a `[monitor]
    doctor_interval_seconds`. L'âge est celui du fichier : un `runwright doctor` lancé à la main compte."""
    path = doctor_report.default_path()
    every = config.get("monitor", {}).get("doctor_interval_seconds", DOCTOR_INTERVAL)
    return _record_doctor(ports, config, now, path) if doctor_report.is_due(path, now, every) else []


def _record_doctor(ports, config, now, path: Path) -> list[str]:
    from runwright import doctor  # le doctor importe le monitor (son nom d'agent) : import paresseux
    checks = doctor.doctor(ports, config)
    if not doctor_report.write(checks, path, now):
        return [f"doctor report not written: {path}"]
    problems = sum(check.status in (doctor.WARNING, doctor.FAILING) for check in checks)
    return [f"doctor report written: {problems} problem(s)"]


_DEFECTS: dict = {"read_at": None, "known": {}, "last_event": 0}  # le cache de la sonde, le temps du processus
_MILESTONES: dict[str, datetime] = {}  # {mission: instant de sa dernière lecture}, le temps du processus


GITHUB_PROBES = {probe_issues, probe_unblocked, probe_milestones, probe_defects, probe_doctor}
PROBES: list = [probe_dock, probe_issues, probe_costs, probe_budgets, probe_milestones, probe_defects, probe_doctor]


# ---------- envoi dédoublonné ----------

def _already_sent(ports, run_id: str, key: str, fact: str) -> bool:
    """Le fait est déjà noté sous cette clé : à tester avant toute lecture de GitHub (le propriétaire de l'issue)."""
    return _last_fact(ports.store, run_id, key) == fact


def _send_once(ports, key: str, run_id: str, address: str, fact: str, subject: str, detail: dict) -> list[str]:
    if _already_sent(ports, run_id, key, fact):
        return []
    _send_fact(ports, run_id, key, address, fact, subject, detail)
    return [f"sent {fact} to {address}"]


def _send_fact(ports, run_id: str, key: str, address: str, fact: str, subject: str, detail: dict) -> None:
    ports.orchestrator.send(address, "fact", {"fact": fact, "subject": subject, "detail": detail}, SENDER)
    _remember_fact(ports.store, run_id, key, fact)


def _remember_fact(store, run_id: str, key: str, fact: str) -> None:
    store.append(run_id, "fact", None, {"key": key, "fact": fact, "by": SENDER})


def _last_fact(store, run_id: str, key: str) -> str | None:
    """Le dernier fait noté sous cette clé dans la base (survit à un redémarrage du monitor)."""
    noted = [e["data"]["fact"] for e in store.events(run_id=run_id, kind="fact") if e["data"].get("key") == key]
    return noted[-1] if noted else None


# ---------- détails ----------

def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # le processus existe, il est à un autre utilisateur
    return True


def _run_one_tick(ports, config, memory: dict, now, github: bool) -> None:
    try:
        for line in tick(ports, config, now, memory, github=github):
            print(f"[monitor] {line}", flush=True)
    except Exception as error:  # la boucle ne s'arrête jamais sur une panne passagère
        print(f"[monitor] tick failed: {error}", file=sys.stderr, flush=True)
