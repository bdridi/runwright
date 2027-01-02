"""The monitor: it observes and sends facts, it never decides nor launches (vision §5.1, architecture §3, §6).

At rest no token is consumed: the monitor looks at the mailboxes without consuming them, wakes in its terminal the
agent that judges (first-mate, captains) only once per batch, and signals to the right addresses what changes in the
world (dead process, CI, PR).
"""

import os
import sys
import time
from datetime import datetime, timedelta, timezone
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import NamedTuple

from runwright import (building, capacity, costs, defects, dock, doctor_report, escalations, launch as launching, rework,
                       routing, triggers, waiting_snapshot, writers)
from runwright.round_cache import RoundCache
from runwright.config import REWORK, dock_state, project_config, queue_settings, registered_projects, release_notes

AGENT_NAME = "monitor"
SENDER = "monitor"
ENDED_STATUSES = ("done", "parked", "failed")
WAKE_TEXT = "You have unread messages in your runwright mailbox. Check it now with `runwright check` and handle them."
GITHUB_INTERVAL = 120  # seconds between two GitHub rounds (`[monitor] github_interval_seconds`)
MISSION_INTERVAL = 300  # seconds between two reads of a mission's sub-issues (`[monitor] mission_interval_seconds`)
DOCTOR_INTERVAL = 600  # seconds between two doctor reports (`[monitor] doctor_interval_seconds`)
BUDGET_WARNING = 0.8  # the share of a mission's budget at which its captain is warned
SHORTEST_SLEEP = 10  # seconds: a shorter gap between the two clocks is an adjustment of the wall clock


def tick(ports, config, now, memory: dict | None = None, pid_alive=None, probes=None, github: bool = True) -> list[str]:
    """One round: wake the agents, redeliver the escalations and the `run.done`, watch the live runs, run the project
    probes; return what was done. A failing step is said, and the following ones still run.

    `github=False`: a round without the periodic GitHub reads (PR, CI, merge, queue, project probes); the loop runs
    them every `[monitor] github_interval_seconds`. `memory`, `pid_alive` and `probes` can be injected.
    """
    memory = memory if memory is not None else {}
    pid_alive = pid_alive or _pid_alive
    probes = PROBES if probes is None else probes
    ports = replace(ports, code_host=RoundCache(ports.code_host))  # one list per project and per round
    done = _pause_while_limited(ports) if github else []
    github = github and not done
    done += _step("wake", partial(wake_agents, ports, memory))
    done += _step("redeliver", partial(redeliver_escalations, ports))
    done += _step("run.done", partial(redeliver_run_done, ports))
    done += _step("watch", partial(watch_runs, ports, pid_alive, config, github))
    done += _step("probes", partial(run_probes, ports, config, now, probes, github))
    return done


def _pause_while_limited(ports) -> list[str]:
    """Under a GitHub rate limit, the GitHub round does not happen: a line says so, the rest of the round runs."""
    until = ports.code_host.rate_limited_until()
    if until is None:
        return []
    return [f"GitHub is rate limited until {datetime.fromtimestamp(until, timezone.utc):%H:%M:%S} UTC: GitHub checks paused"]


def _step(name: str, step) -> list[str]:
    try:
        return step()
    except Exception as error:  # a failing step must not deprive the round of the following ones
        return [f"error in {name}: {error}"]


def main(ports, config, sleep=time.sleep, keep_going=lambda: True, clock=lambda: datetime.now(timezone.utc)) -> None:
    """The monitor's loop: record itself as an agent, then one round per interval, log on the output.

    Mailboxes and deaths are seen on each round; GitHub is only queried every `github_interval_seconds`. Each round
    starts by recording the sleep of the machine since the previous one."""
    interval = config["monitor"]["interval_seconds"]
    terminal = next((a["terminal"] for a in ports.store.agents() if a["name"] == AGENT_NAME), "")
    ports.store.save_agent(AGENT_NAME, terminal, "running")  # keep the terminal `runwright setup` recorded
    memory: dict = {}
    last_github = None
    previous = None  # the two clocks at the previous round: the wall one and the one of the time awake
    while keep_going():
        now = clock()
        current = (now, time.monotonic())
        _say(_step("sleep", partial(_record_sleep, ports.store, previous, current)))
        previous = current
        github = _github_due(last_github, now, config)
        last_github = now if github else last_github
        _run_one_tick(ports, config, memory, now, github)
        sleep(interval)


def _record_sleep(store, previous: tuple | None, current: tuple) -> list[str]:
    """The machine slept for the time the wall clock counted and the clock of the time awake did not; it woke about
    now."""
    if previous is None:
        return []
    (then, awake_then), (now, awake_now) = previous, current
    asleep = (now - then).total_seconds() - (awake_now - awake_then)
    if asleep < SHORTEST_SLEEP:
        return []
    store.record_sleep(now - timedelta(seconds=asleep), now)
    return [f"the machine slept {round(asleep)} s"]


def _github_due(last, now, config) -> bool:
    """True on the first round, then once per `[monitor] github_interval_seconds`."""
    every = config["monitor"].get("github_interval_seconds", GITHUB_INTERVAL)
    return last is None or (now - last).total_seconds() >= every


# ---------- 1. wake the agents that judge ----------

def wake_agents(ports, memory: dict) -> list[str]:
    """Wake each agent whose mailbox has unread messages, only once for the same batch."""
    done = []
    for agent in _judging_agents(ports):
        try:
            done += _wake(ports, memory, agent)
        except Exception as error:  # a failing mailbox must not keep the others from being woken
            done.append(f"error on {agent['name']}: {error}")
    return done


def _wake(ports, memory: dict, agent: dict) -> list[str]:
    lot = _unread_lot(ports, agent["name"])
    if not lot:
        memory.pop(agent["name"], None)  # mailbox emptied: the next batch will wake
        return []
    if memory.get(agent["name"]) == lot:
        return []
    ports.sessions.send_to_terminal(agent["terminal"], WAKE_TEXT)
    memory[agent["name"]] = lot
    return [f"woke {agent['name']} ({len(lot)} unread)"]


def _judging_agents(ports) -> list[dict]:
    """Those of `routing.judging_agents` that have a terminal: a `closed` captain keeps its own but is no longer
    judged."""
    judging = set(routing.judging_agents(ports.store))
    return [a for a in ports.store.agents() if a.get("terminal") and a["name"] in judging]


def _unread_lot(ports, address: str) -> tuple:
    """The fingerprint of the unread (the message ids), empty if the mailbox is read."""
    if not ports.mail.has_unread(address):
        return ()
    return tuple(message.id for message in ports.mail.check(address))


# ---------- 1 bis. the undelivered escalations ----------

def redeliver_escalations(ports) -> list[str]:
    """Redeliver, as soon as the send goes through, the escalation of the still `escalated` runs that could not
    leave."""
    done = []
    for run in ports.store.runs(live_only=True):
        if run["status"] == "escalated":
            done += escalations.redeliver(ports, run["id"])
    return done


# ---------- 1 ter. the undelivered `run.done` ----------

def redeliver_run_done(ports) -> list[str]:
    """Redeliver, as soon as the send goes through, the `run.done` a finished run could not send, once."""
    done = []
    for run_id, lost in _lost_run_done(ports.store).items():
        if ports.store.load_run(run_id)["status"] in ENDED_STATUSES:  # a resumed run will announce its next end
            done += _redeliver_one_run_done(ports, run_id, lost)
    return done


def _lost_run_done(store) -> dict[str, dict]:
    """Per run, the event of the `run.done` still to deliver: neither delivered since, nor outdated by a more recent
    end.

    An event without `body` (from before the fix of #107) kept nothing to send again."""
    kinds = ("run_finished", "run_done_undelivered", "run_done_delivered")
    events = sorted((event for kind in kinds for event in store.events(kind=kind)), key=lambda event: event["id"])
    latest = {event["run_id"]: event for event in events}
    return {run_id: event for run_id, event in latest.items()
            if event["kind"] == "run_done_undelivered" and "body" in event["data"]}


def _redeliver_one_run_done(ports, run_id: str, lost: dict) -> list[str]:
    data = lost["data"]
    address = partial(routing.address_of_saved_run, ports.store, ports.code_host, run_id, data["to"])
    delivery = routing.deliver(ports.mail, address, "fact", data["body"], f"run:{run_id}")
    if "undelivered" in delivery:
        return []  # still unreachable: the next round tries again
    ports.store.append(run_id, "run_done_delivered", lost["node"], delivery)
    return [f"delivered the run.done of run:{run_id} to {delivery['to']}"]


# ---------- 2. the live runs ----------

def watch_runs(ports, pid_alive, config: dict | None = None, github: bool = True) -> list[str]:
    """For each live run: signal its death; and, on GitHub rounds, what becomes of the PR it awaits, the merge decision
    and the status of its issue."""
    done = []
    for run in ports.store.runs(live_only=True):
        try:
            done += _signal_death(ports, run, pid_alive) or (_github_signals(ports, run) if github else [])
            done += _queue_status(ports, config or {}, run) if github else []
        except Exception as error:  # an unreadable run must not stop the watch of the others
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
        return []  # a dead run stays so until resumed: no GitHub read to say it again
    owner = routing.owner_of(ports.store, ports.code_host, run["project"], run.get("issue"), run.get("mission"))
    detail = {"reason": reason, "run": run["id"], "project": run["project"], "issue": run.get("issue")}
    return _send_once(ports, key, run["id"], owner, "run.dead", f"run:{run['id']}", detail)


def _death_of(ports, run: dict, pid_alive) -> str | None:
    pid, terminal = _process_of(run)
    if pid is not None and not pid_alive(pid):
        return f"process {pid} is gone"
    if terminal and not ports.sessions.terminal_alive(terminal):
        return f"terminal {terminal} is gone"
    return None


def _process_of(run: dict) -> tuple[int | None, str | None]:
    """The pid and terminal of the run, where the store exposes them (top of the run, else its context)."""
    context = run.get("context") or {}
    return run.get("pid", context.get("pid")), run.get("terminal", context.get("terminal"))


def _signal_pull_request(ports, run: dict) -> list[str]:
    if run["status"] != "waiting":
        return []
    sent = []
    for project, pr in _pull_requests(run):
        sent += _signal_one_pull_request(ports, run, project, pr, _pushed_commit(run, project, pr))
    return sent


def _pull_requests(run: dict) -> list[tuple[str, int]]:
    """The PRs of the run, one per repo (`context["repos"]`), or the old flat PR."""
    context = run.get("context") or {}
    found = [(repo.get("project") or run["project"], repo["pr"]) for repo in (context.get("repos") or {}).values()
             if repo.get("pr") is not None]
    return found or ([(run["project"], context["pr"])] if context.get("pr") is not None else [])


def _pushed_commit(run: dict, project: str, pr: int) -> str:
    """The commit last pushed on the branch of this PR, empty when the run does not say."""
    slots = ((run.get("context") or {}).get("repos") or {}).values()
    return next((slot.get("pushed", "") for slot in slots
                 if (slot.get("project") or run["project"], slot.get("pr")) == (project, pr)), "")


def _signal_one_pull_request(ports, run: dict, project: str, pr: int, pushed: str) -> list[str]:
    fact = _pull_request_fact(ports.code_host, project, pr)
    # Each new wait gets the fact once: a new pass on the node, or a new commit pushed within the same pass.
    key = f"pr:{run['id']}:{project}:{pr}:{_visit(run)}:{pushed}"
    if _last_fact(ports.store, run["id"], key) == fact:
        return []
    if fact == "ci.pending":
        _remember_fact(ports.store, run["id"], key, fact)  # the CI starts again: the next red counts anew
        return []
    address = routing.address_for_fact(ports.store, ports.code_host, {"run": run["id"]})
    detail = {"pr": pr, "project": project, "issue": run.get("issue")}
    _send_fact(ports, run["id"], key, address, fact, f"pr:{pr}", detail)
    return [f"sent {fact} to {address}"]


def _visit(run: dict) -> str:
    """The run's pass on its node: `<node>:<n>`."""
    return f"{run.get('node')}:{run.get('passes', {}).get(run.get('node'), 1)}"


def _pull_request_fact(code_host, project: str, pr: int) -> str:
    """The fact that describes the PR: its closing first, else the state of its CI."""
    state = code_host.pull_request(project, pr).state
    if state in ("merged", "closed"):
        return f"pr.{state}"
    return {"green": "ci.green", "red": "ci.red"}.get(code_host.ci_status(project, pr), "ci.pending")


# ---------- 2 bis. the `merge` gate waiting for the director ----------

def _merge_decision(ports, run: dict) -> list[str]:
    """A run stopped at the `merge` gate: when the director has merged all its PRs on GitHub, that is their yes: the
    monitor sends the `approve` remedy to the run (once); else, a review that requests changes sends the `revise`
    remedy."""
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
    ports.mail.send(f"run:{run['id']}", "remedy", {"remedy": "approve"}, SENDER)
    _remember_fact(ports.store, run["id"], key, "merge.approved")
    return [f"approved the merge gate of run:{run['id']}: the director merged its pull requests"]


def _revise_on_review(ports, run: dict) -> list[str]:
    """The reviews not yet handled of those who can write make a single `revise`; each is noted, once and for all."""
    found = _unhandled_reviews(ports, run)
    if not found:
        return []
    instruction = "\n\n".join(_review_block(project, pr, review) for project, pr, review in found)
    ports.mail.send(f"run:{run['id']}", "remedy", {"remedy": "revise", "instruction": instruction}, SENDER)
    for project, pr, review in found:
        _remember_fact(ports.store, run["id"], _review_key(run, project, pr, review), "review.handled")
    ids = ", ".join(str(review.id) for _, _, review in found)
    return [f"revised the merge gate of run:{run['id']}: the director requested changes (review {ids})"]


def _unhandled_reviews(ports, run: dict) -> list[tuple]:
    """(project, PR, review) to relay, from all the run's PRs, the oldest first."""
    found = [(project, pr, review) for project, pr in _pull_requests(run)
             for review in _reviews_to_relay(ports, run, project, pr)]
    return sorted(found, key=lambda one: one[2].submitted_at)


def _reviews_to_relay(ports, run: dict, project: str, pr: int) -> list:
    """The unhandled reviews of those who can write. The others are journaled; one whose permission could not be read
    stays unhandled, so that it leaves once the code host answers."""
    unhandled = [review for review in ports.code_host.change_requests(project, pr)
                 if _last_fact(ports.store, run["id"], _review_key(run, project, pr, review)) is None]
    passed, left_out = writers.split(ports.code_host, project, unhandled)
    writers.journal(ports.store, run["id"], run["node"], left_out)
    for refused in (one.text for one in left_out if not one.unreadable):
        _remember_fact(ports.store, run["id"], _review_key(run, project, pr, refused), "review.handled")
    return passed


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


# ---------- 2 ter. the issue's status says who must act ----------

def _queue_status(ports, config: dict, run: dict) -> list[str]:
    """A building run: `to-approve` when a gate waits, `blocked` on another escalation, `running` once it is answered.
    Each value is set once; `approved`, set by the director, approves the gate; `rework` answers what the run is
    waiting for, whether it is a building or a shaping run."""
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
        return []  # the remedy has left, the run has not read it yet
    if noted != f"to_approve@{visit}":
        return _mark_status(ports, queue, run, "to_approve", f"to_approve@{visit}")
    value = ports.code_host.get_issue(run["project"], run["issue"]).fields.get(queue["field"])
    if not queue["approved"] or value != queue["approved"]:
        return []
    ports.mail.send(f"run:{run['id']}", "remedy", {"remedy": "approve"}, SENDER)
    done = [f"approved the gate of run:{run['id']}: the director set {value!r} on the issue"]
    return done + _mark_status(ports, queue, run, "in_progress", f"approved@{visit}")


def _rework_waiting_run(ports, queue: dict, run: dict, escalation: dict) -> list[str] | None:
    """The run waits and the director has put the issue in `rework`: their comments since the wait began answer the
    escalation (`rework.remedy_for`), once per wait. None when none of that applies."""
    began = _wait_began(ports.store, run["id"])
    if began is None:
        return None
    fact = f"reworked@{began['id']}"
    if _last_fact(ports.store, run["id"], _status_key(run)) == fact:
        return []  # the remedy has left, the run has not read it yet
    issue = ports.code_host.get_issue(run["project"], run["issue"])
    if str(issue.fields.get(queue["field"]) or "").lower() != REWORK:
        return None
    comments, left_out = rework.comments_since(ports.code_host, run["project"], run["issue"], began["at"])
    writers.journal(ports.store, run["id"], run["node"], left_out)
    text = rework.instruction(run["issue"], comments, left_out, "this run began waiting")
    remedy = rework.remedy_for(escalation, text)
    ports.mail.send(f"run:{run['id']}", "remedy", remedy, SENDER)
    done = [f"sent the director's rework to run:{run['id']} ({remedy['remedy']})"]
    return done + _mark_status(ports, queue, run, "in_progress", fact)


def _wait_began(store, run_id: str) -> dict | None:
    """The escalation the run waits at: the last of the journal that is not a redelivery."""
    began = [event for event in store.events(run_id, "escalation") if not event["data"].get("resent")]
    return began[-1] if began else None


def _back_to_running(ports, queue: dict, run: dict) -> list[str]:
    noted = _last_fact(ports.store, run["id"], _status_key(run))
    if noted is None or noted == "running" or noted.startswith(("approved@", "reworked@")):
        return []
    return _mark_status(ports, queue, run, "in_progress", "running")


def _mark_status(ports, queue: dict, run: dict, name: str, fact: str) -> list[str]:
    """Set the queue value `name`, once per `fact`; an empty value in `[queue]` writes nothing."""
    value, key = queue[name], _status_key(run)
    if _last_fact(ports.store, run["id"], key) == fact:
        return []
    _remember_fact(ports.store, run["id"], key, fact)
    if not value:
        return []
    try:
        ports.code_host.set_field(run["project"], run["issue"], queue["field"], value)
    except Exception as error:  # the field does not have this value: the queue does not move, nor does the run
        return [f"cannot mark {run['project']}#{run['issue']} {value!r}: {error}"]
    return [f"marked {run['project']}#{run['issue']} {value!r}"]


def _status_key(run: dict) -> str:
    return f"queue.status:{run['id']}"


# ---------- 3. the project facts (machine) ----------

def run_probes(ports, config, now, probes, github: bool = True) -> list[str]:
    """Extension point: each probe `(ports, config, now) -> list[str]` observes the project and sends its facts.
    Outside a GitHub round, the probes of `GITHUB_PROBES` do not run."""
    done = []
    for probe in [p for p in probes if github or p not in GITHUB_PROBES]:
        done += probe(ports, config, now)
    return done


def probe_issues(ports, config, now) -> list[str]:
    """`issue.triggered` and `issue.unblocked`: one read of the queue per project and per round, for both facts and for
    the snapshot of the waiting issues."""
    return _probe_triggered(ports, config, now, (_signal_triggered, _signal_unblocked))


def probe_unblocked(ports, config, now) -> list[str]:
    """`issue.unblocked`: a triggered issue, without a run, whose blockers (open on the previous round) are closed."""
    return _probe_triggered(ports, config, now, (_signal_unblocked,))


def _shaping_lane_free(ports, settings: dict, project: str) -> bool:
    mission = ports.store.active_mission(project)
    settings = launching.config_of_mission(settings, mission)
    return capacity.refusal(ports.store, settings, mission, "shaping", project) is None


def known_projects(ports, config) -> list[str]:
    """The projects of the runs in the database, plus those the machine registry records (`[projects.<alias>]`)."""
    return sorted({run["project"] for run in ports.store.runs()} | set(registered_projects(config)))


def _probe_triggered(ports, config, now, signals) -> list[str]:
    """The queue is read and noted even at the dock; at the dock, no signal is sent nor noted (the field migration sets
    `ready` values): it leaves after `sail`."""
    queues, done = _read_queues(ports, config)
    if not done:  # a partly read queue never erases the last snapshot (ADR 0007)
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
    """A project's queue, read once in the round: its config and its triggered issues."""
    project: str
    settings: dict
    found: list


def _read_queues(ports, config) -> tuple[list[_Queue], list[str]]:
    """The queues read, and one line per project whose queue was not."""
    queues, errors = [], []
    for project in known_projects(ports, config):
        try:
            settings = project_config(project, config)
            triggers.check(settings, capacity.layers_of(settings, None))
            queues.append(_Queue(project, settings, building.triggered_issues(ports, settings, project)))
        except Exception as error:  # an unreadable project must not stop the others
            errors.append(f"error on {project}: {error}")
    return queues, errors


def _record_waiting(ports, config, now, queues: list[_Queue]) -> list[str]:
    rows = [row for queue in _in_registry_order(config, queues)
            for row in building.waiting_rows(ports, queue.settings, queue.project, queue.found)]
    if waiting_snapshot.write(rows, now=now):
        return []
    return [f"waiting snapshot not written: {waiting_snapshot.default_path()}"]


def _in_registry_order(config, queues: list[_Queue]) -> list[_Queue]:
    """The registered projects in the registry's order, then the others, in the order received."""
    registry = registered_projects(config)
    return sorted(queues, key=lambda queue: registry.index(queue.project) if queue.project in registry else len(registry))


def _safely(ports, project: str, issue, signal) -> list[str]:
    try:
        return signal(ports, project, issue)
    except Exception as error:  # an unreadable issue must not stop the others
        return [f"error on {project}#{issue.number}: {error}"]


def _signal_triggered(ports, project: str, issue, triggered, settings: dict) -> list[str]:
    """Once per issue, per status and per attempt; a shaping is only signalled if a lane is free, and again as soon as a
    shaping ends (a launch refused for lack of a lane leaves when one frees up)."""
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
        return []  # never seen blocked, or already signalled
    owner = routing.owner_of(ports.store, ports.code_host, project, issue.number)
    _send_fact(ports, journal, key, owner, "issue.unblocked", f"{project}#{issue.number}",
               {"project": project, "issue": issue.number, "title": issue.title})
    return [f"sent issue.unblocked to {owner}"]


def _journal_of(project: str, number: int) -> str:
    """The journal of an issue without a run: it is where the deduplication of its facts hangs in the database."""
    return f"issue:{project}#{number}"


def probe_dock(ports, config, now) -> list[str]:
    """The dock: `docking` becomes `docked` when no run is live any more (`runwright/dock.py`)."""
    return dock.settle(ports)


def probe_costs(ports, config, now) -> list[str]:
    """Price the Claude Code logs that have moved, or whose model has gained a price (`[costs] transcripts`); without
    this setting, nothing is read."""
    root = (config.get("costs") or {}).get("transcripts")
    return costs.collect(ports.store, Path(root).expanduser()) if root else []


def probe_budgets(ports, config, now) -> list[str]:
    """The budget of the active missions: `spent_usd` follows the costs; the captain is warned at 80 %, then when it is
    spent, once each (after which `runwright launch` refuses any new run of the mission)."""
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


def probe_missions(ports, config, now) -> list[str]:
    """The sub-issues of each active mission, noted on the mission for the dashboard's programme; a mission is only read
    again once per `[monitor] mission_interval_seconds`. A legacy mission (no Mission issue) is skipped."""
    every = config.get("monitor", {}).get("mission_interval_seconds", MISSION_INTERVAL)
    done = []
    for mission in ports.store.missions():
        if mission["status"] == "active" and mission.get("issue") is not None and _mission_due(mission, now, every):
            done += _record_mission(ports, mission)
    return done


def _mission_due(mission: dict, now, every: int) -> bool:
    read_at = _MISSIONS.get(mission["id"])
    due = read_at is None or (now - read_at).total_seconds() >= every
    if due:
        _MISSIONS[mission["id"]] = now  # even a failing read: we do not hammer GitHub
    return due


def _record_mission(ports, mission: dict) -> list[str]:
    try:
        changed = launching.record_mission_issues(ports, mission)
    except Exception as error:  # an unreadable mission keeps its list and does not stop the others
        return [f"error on {mission['id']}: {error}"]
    return [f"mission {mission['id']}: {len(mission['issues'])} issues"] if changed else []


def probe_defects(ports, config, now) -> list[str]:
    """`defect.recurred`: an escalation whose signature is that of an already closed Runwright defect, seen on a version
    that holds its fix (or whose fix is unknown). Once per issue and per run, to the first-mate, who files it again
    (`runwright file-issue` reopens it). The known signatures are read again every `[defects] recheck_minutes`."""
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
    """{signature: closed issue} of the Runwright defects, read again at most every `recheck_minutes`."""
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
        return []  # seen on a version from before the fix: it is not a recurrence
    detail = {"issue": issue.number, "project": home, "signature": signature, "run": event["run_id"],
              "version": version, "fixed_in": fixed}
    return _send_once(ports, f"defect.recurred:{home}#{issue.number}:{event['run_id']}", event["run_id"],
                      routing.FIRST_MATE, "defect.recurred", f"{home}#{issue.number}", detail)


def probe_doctor(ports, config, now) -> list[str]:
    """The report the dashboard displays: the doctor is replayed when `doctor.json` is `[monitor]
    doctor_interval_seconds` old. The age is the file's: a `runwright doctor` run by hand counts."""
    path = doctor_report.default_path()
    every = config.get("monitor", {}).get("doctor_interval_seconds", DOCTOR_INTERVAL)
    return _record_doctor(ports, config, now, path) if doctor_report.is_due(path, now, every) else []


def _record_doctor(ports, config, now, path: Path) -> list[str]:
    from runwright import doctor  # the doctor imports the monitor (its agent name): lazy import
    checks = doctor.doctor(ports, config)
    if not doctor_report.write(checks, path, now):
        return [f"doctor report not written: {path}"]
    problems = sum(check.status in (doctor.WARNING, doctor.FAILING) for check in checks)
    return [f"doctor report written: {problems} problem(s)"]


_DEFECTS: dict = {"read_at": None, "known": {}, "last_event": 0}  # the probe's cache, for the life of the process
_MISSIONS: dict[str, datetime] = {}  # {mission: instant of its last read}, for the life of the process


GITHUB_PROBES = {probe_issues, probe_unblocked, probe_missions, probe_defects, probe_doctor}
PROBES: list = [probe_dock, probe_issues, probe_costs, probe_budgets, probe_missions, probe_defects, probe_doctor]


# ---------- deduplicated send ----------

def _already_sent(ports, run_id: str, key: str, fact: str) -> bool:
    """The fact is already noted under this key: to test before any GitHub read (the owner of the issue)."""
    return _last_fact(ports.store, run_id, key) == fact


def _send_once(ports, key: str, run_id: str, address: str, fact: str, subject: str, detail: dict) -> list[str]:
    if _already_sent(ports, run_id, key, fact):
        return []
    _send_fact(ports, run_id, key, address, fact, subject, detail)
    return [f"sent {fact} to {address}"]


def _send_fact(ports, run_id: str, key: str, address: str, fact: str, subject: str, detail: dict) -> None:
    ports.mail.send(address, "fact", {"fact": fact, "subject": subject, "detail": detail}, SENDER)
    _remember_fact(ports.store, run_id, key, fact)


def _remember_fact(store, run_id: str, key: str, fact: str) -> None:
    store.append(run_id, "fact", None, {"key": key, "fact": fact, "by": SENDER})


def _last_fact(store, run_id: str, key: str) -> str | None:
    """The last fact noted under this key in the database (survives a restart of the monitor)."""
    noted = [e["data"]["fact"] for e in store.events(run_id=run_id, kind="fact") if e["data"].get("key") == key]
    return noted[-1] if noted else None


# ---------- details ----------

def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # the process exists, it belongs to another user
    return True


def _say(lines: list[str]) -> None:
    for line in lines:
        print(f"[monitor] {line}", flush=True)


def _run_one_tick(ports, config, memory: dict, now, github: bool) -> None:
    try:
        _say(tick(ports, config, now, memory, github=github))
    except Exception as error:  # the loop never stops on a passing failure
        print(f"[monitor] tick failed: {error}", file=sys.stderr, flush=True)
