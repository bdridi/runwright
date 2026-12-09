"""`runwright dock`: put the machine at the dock while upgrading; its state and its transitions.

`docking`: nothing new leaves (`launch` refuses it), the live runs finish. The state lives in `~/.runwright/dock.json`
(absent: the machine sails), to survive a restart of the monitor, the dashboard or an agent; each transition is
journaled on `machine`. `dock`, `sail` and `settle` play one at a time (lock `dock.lock`): none writes over a
transition made while it was working.
"""

import fcntl
import json
import os
from contextlib import contextmanager
from datetime import UTC, datetime

from runwright import launch, routing, workspace
from runwright.config import dock_file, dock_state

SENDER = "dock"
JOURNAL = "machine"


class DockRefused(Exception):
    """A refused `dock` or `sail`; the message is the reason, in English. Nothing was changed."""


@contextmanager
def _one_transition_at_a_time():
    """Between processes (CLI, monitor, dashboard) as between threads: the next one waits, then reads the up-to-date
    state."""
    path = dock_file().with_suffix(".lock")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)  # released on close
        yield


@_one_transition_at_a_time()
def dock(ports, by: str, park_gated: bool = False) -> list[str]:
    """Put the machine at the dock and tell the agents; return the report, in English. Rerunnable: instant and author
    stay."""
    _refuse_a_captain(by)
    state = _docking_state(dock_state(), by, park_gated)
    _write(state)
    _journal(ports, state, by)
    live = [run["id"] for run in workspace.engine_runs(ports.store)]
    report = [_summary(state, live)] + (_park_gated_runs(ports, state, by) if state["park_gated"] else [])
    detail = {"by": by, "at": state["at"], "park_gated": state["park_gated"], "live": live,
              "parked": [one["run"] for one in state["parked"]]}
    return report + _tell(ports, routing.judging_agents(ports.store), "machine.docking", detail, but=by)


@_one_transition_at_a_time()
def sail(ports, config: dict, by: str) -> list[str]:
    """Put the machine back to sea, relaunch the runs the dock parked and tell the agents; return the report."""
    _refuse_a_captain(by)
    state = dock_state()
    if not state:
        return ["already sailing"]
    dock_file().unlink(missing_ok=True)
    _journal(ports, {**state, "state": "sailing"}, by)
    relaunched, refused = _relaunch(ports, config, state["parked"])
    report = ["sailing"] + [f"relaunched {one['run']}" for one in relaunched]
    report += [f"not relaunched {one['run']}: {one['reason']}" for one in refused]
    detail = {"by": by, "relaunched": relaunched, "not_relaunched": refused}
    return report + _tell(ports, routing.judging_agents(ports.store), "machine.sailing", detail, but=by)


@_one_transition_at_a_time()
def settle(ports) -> list[str]:
    """The monitor's round while at the dock: park the runs that have reached a gate since, then record the dock once no
    run is live any more; return what was done."""
    state = dock_state()
    if state.get("state") != "docking":
        return []
    report = _park_gated_runs(ports, state, SENDER) if state["park_gated"] else []
    return report if workspace.engine_runs(ports.store) else report + _arrive(ports, state)


# ---------- leave again ----------

def _relaunch(ports, config: dict, marked: list[dict]) -> tuple[list[dict], list[dict]]:
    """The marked runs that were relaunched (with their owner) and those that were not (with the reason); never raises
    for a run."""
    relaunched, refused = [], []
    for one in marked:
        try:
            launch.relaunch_parked(ports, config, one["run"])
        except Exception as error:
            refused.append({"run": one["run"], "reason": str(error)})
        else:
            relaunched.append(one)
    return relaunched, refused


# ---------- at the dock ----------

def _arrive(ports, state: dict) -> list[str]:
    """`docking` -> `docked`, only once (the change of state does the deduplication), and the first-mate learns of
    it."""
    docked = {**state, "state": "docked"}
    _write(docked)
    _journal(ports, docked, docked["by"])
    detail = {"since": docked["at"], "by": docked["by"]}
    return ["machine docked"] + _tell(ports, [routing.FIRST_MATE], "machine.docked", detail)


def describe(ports) -> str:
    """The state line of `runwright status`, in English."""
    state = dock_state().get("state")
    if not state:
        return "sailing"
    if state == "docked":
        return "docked (idle, ready to upgrade: run /runwright:upgrade)"
    return f"docking ({_finishing(workspace.engine_runs(ports.store))})"


def _finishing(live: list[dict]) -> str:
    runs = [run["id"] + (f" (waits on {_gate_of(run)})" if _gate_of(run) else "") for run in live]
    count = f"{len(runs)} run{'' if len(runs) == 1 else 's'} finishing"
    return f"{count}: {', '.join(runs)}" if runs else count


# ---------- park the runs waiting for the director ----------

def _park_gated_runs(ports, state: dict, by: str) -> list[str]:
    """Send the `park` remedy to each run at a gate not yet marked, and mark it so that `sail` relaunches it."""
    marked = {one["run"] for one in state["parked"]}
    report = []
    for run in workspace.engine_runs(ports.store):
        if run["id"] not in marked and _gate_of(run):
            report.append(_park(ports, state, run, by))
    return report


def _park(ports, state: dict, run: dict, by: str) -> str:
    try:  # the owner first: a run parked without a mark would never be relaunched
        owner = routing.owner_of(ports.store, ports.code_host, run["project"], run.get("issue"), run.get("mission"))
        ports.orchestrator.send(f"run:{run['id']}", "remedy", {"remedy": "park"}, by)
    except Exception as error:  # the next monitor round tries again
        return f"not parked {run['id']}: {error}"
    state["parked"].append({"run": run["id"], "owner": owner})
    _write(state)
    return f"parking {run['id']} (waits on {_gate_of(run)})"


def _gate_of(run: dict) -> str | None:
    """The `gate.<name>` cause on which the run waits for a decision; None if it is not waiting at a gate."""
    cause = ((run.get("waiting") or {}).get("escalation") or {}).get("cause") or ""
    return cause if cause.startswith("gate.") else None


# ---------- the guards and the state ----------

def _refuse_a_captain(by: str) -> None:
    if by.startswith("captain:"):
        raise DockRefused("a captain cannot dock or sail the machine: ask the director")


def _docking_state(old: dict, by: str, park_gated: bool) -> dict:
    new = {"state": "docking", "by": by, "at": datetime.now(UTC).isoformat(timespec="seconds"), "park_gated": False,
           "parked": []}
    state = {**new, **old}
    return {**state, "park_gated": state["park_gated"] or park_gated}


def _write(state: dict) -> None:
    """In one go: a reader never sees a half-written file."""
    path = dock_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = path.with_name(f"{path.name}.{os.getpid()}")
    draft.write_text(json.dumps(state))
    os.replace(draft, path)


def _journal(ports, state: dict, by: str) -> None:
    data = {"state": state["state"], "by": by, "park_gated": state["park_gated"], "parked": state["parked"]}
    ports.store.append(JOURNAL, "dock", None, data)


# ---------- tell ----------

def _summary(state: dict, live: list[str]) -> str:
    finishing = f"{len(live)} run(s) finishing: {', '.join(live)}" if live else "no live run"
    return f"{state['state']}: nothing new starts; {finishing}"


def _tell(ports, addresses: list[str], fact: str, detail: dict, but: str = "") -> list[str]:
    return [_send(ports, address, fact, detail) for address in addresses if address != but]


def _send(ports, address: str, fact: str, detail: dict) -> str:
    body = {"fact": fact, "subject": "machine", "detail": detail}
    try:
        ports.orchestrator.send(address, "fact", body, SENDER)
    except Exception as error:  # a missing mailbox does not stop the transition: we say so
        return f"{address}: not told ({error})"
    return f"{address}: told ({fact})"
