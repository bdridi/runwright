"""`runwright dock` : mettre la machine à quai le temps d'un upgrade ; son état et ses transitions.

`docking` : rien de neuf ne part (`launch` le refuse), les runs vivants finissent. L'état vit dans `~/.runwright/dock.json`
(absent : la machine navigue), pour survivre à un redémarrage du monitor, du dashboard ou d'un agent ; chaque transition
est journalisée sur `machine`. `dock`, `sail` et `settle` jouent un à la fois (verrou `dock.lock`) : aucun n'écrit
par-dessus une transition faite pendant qu'il travaillait.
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
    """Un `dock` ou un `sail` refusé ; le message est la raison, en anglais. Rien n'a été modifié."""


@contextmanager
def _one_transition_at_a_time():
    """Entre processus (CLI, monitor, dashboard) comme entre fils : le suivant attend, puis lit l'état à jour."""
    path = dock_file().with_suffix(".lock")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)  # rendu à la fermeture
        yield


@_one_transition_at_a_time()
def dock(ports, by: str, park_gated: bool = False) -> list[str]:
    """Met la machine à quai et le dit aux agents ; rend le rapport, en anglais. Relançable : l'instant et l'auteur restent."""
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
    """Remet la machine en mer, relance les runs que le quai a parqués et le dit aux agents ; rend le rapport."""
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
    """Le tour du monitor pendant le quai : parque les runs arrivés à un gate depuis, puis constate le quai quand plus
    aucun run ne vit ; rend ce qui a été fait."""
    state = dock_state()
    if state.get("state") != "docking":
        return []
    report = _park_gated_runs(ports, state, SENDER) if state["park_gated"] else []
    return report if workspace.engine_runs(ports.store) else report + _arrive(ports, state)


# ---------- repartir ----------

def _relaunch(ports, config: dict, marked: list[dict]) -> tuple[list[dict], list[dict]]:
    """Les runs marqués relancés (avec leur propriétaire) et ceux qui ne le sont pas (avec la raison) ; ne lève jamais
    pour un run."""
    relaunched, refused = [], []
    for one in marked:
        try:
            launch.relaunch_parked(ports, config, one["run"])
        except Exception as error:
            refused.append({"run": one["run"], "reason": str(error)})
        else:
            relaunched.append(one)
    return relaunched, refused


# ---------- à quai ----------

def _arrive(ports, state: dict) -> list[str]:
    """`docking` -> `docked`, une seule fois (le changement d'état fait le dédoublonnage), et le first-mate l'apprend."""
    docked = {**state, "state": "docked"}
    _write(docked)
    _journal(ports, docked, docked["by"])
    detail = {"since": docked["at"], "by": docked["by"]}
    return ["machine docked"] + _tell(ports, [routing.FIRST_MATE], "machine.docked", detail)


def describe(ports) -> str:
    """La ligne d'état de `runwright status`, en anglais."""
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


# ---------- parquer les runs qui attendent le director ----------

def _park_gated_runs(ports, state: dict, by: str) -> list[str]:
    """Envoie le remède `park` à chaque run en gate pas encore marqué, et le marque pour que `sail` le relance."""
    marked = {one["run"] for one in state["parked"]}
    report = []
    for run in workspace.engine_runs(ports.store):
        if run["id"] not in marked and _gate_of(run):
            report.append(_park(ports, state, run, by))
    return report


def _park(ports, state: dict, run: dict, by: str) -> str:
    try:  # le propriétaire d'abord : un run parqué sans marque ne serait jamais relancé
        owner = routing.owner_of(ports.store, ports.code_host, run["project"], run.get("issue"), run.get("mission"))
        ports.orchestrator.send(f"run:{run['id']}", "remedy", {"remedy": "park"}, by)
    except Exception as error:  # le prochain tour du monitor réessaie
        return f"not parked {run['id']}: {error}"
    state["parked"].append({"run": run["id"], "owner": owner})
    _write(state)
    return f"parking {run['id']} (waits on {_gate_of(run)})"


def _gate_of(run: dict) -> str | None:
    """La cause `gate.<nom>` sur laquelle le run attend une décision ; None s'il n'attend pas à un gate."""
    cause = ((run.get("waiting") or {}).get("escalation") or {}).get("cause") or ""
    return cause if cause.startswith("gate.") else None


# ---------- les gardes et l'état ----------

def _refuse_a_captain(by: str) -> None:
    if by.startswith("captain:"):
        raise DockRefused("a captain cannot dock or sail the machine: ask the director")


def _docking_state(old: dict, by: str, park_gated: bool) -> dict:
    new = {"state": "docking", "by": by, "at": datetime.now(UTC).isoformat(timespec="seconds"), "park_gated": False,
           "parked": []}
    state = {**new, **old}
    return {**state, "park_gated": state["park_gated"] or park_gated}


def _write(state: dict) -> None:
    """D'un bloc : un lecteur ne voit jamais un fichier à moitié écrit."""
    path = dock_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = path.with_name(f"{path.name}.{os.getpid()}")
    draft.write_text(json.dumps(state))
    os.replace(draft, path)


def _journal(ports, state: dict, by: str) -> None:
    data = {"state": state["state"], "by": by, "park_gated": state["park_gated"], "parked": state["parked"]}
    ports.store.append(JOURNAL, "dock", None, data)


# ---------- dire ----------

def _summary(state: dict, live: list[str]) -> str:
    finishing = f"{len(live)} run(s) finishing: {', '.join(live)}" if live else "no live run"
    return f"{state['state']}: nothing new starts; {finishing}"


def _tell(ports, addresses: list[str], fact: str, detail: dict, but: str = "") -> list[str]:
    return [_send(ports, address, fact, detail) for address in addresses if address != but]


def _send(ports, address: str, fact: str, detail: dict) -> str:
    body = {"fact": fact, "subject": "machine", "detail": detail}
    try:
        ports.orchestrator.send(address, "fact", body, SENDER)
    except Exception as error:  # une boîte absente n'arrête pas la transition : on le dit
        return f"{address}: not told ({error})"
    return f"{address}: told ({fact})"
