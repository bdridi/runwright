"""L'installation de la machine : `~/.adze/`, la boîte et le terminal du first-mate, le terminal du monitor.

Le first-mate et le monitor sont ceux de la machine, pas d'un projet : leurs terminaux vivent dans `~/.adze/`, et une
commande nomme son projet (`--project`), dont le registre de la machine donne le dossier.

Déterministe et relançable sans risque : ce qui vit déjà n'est pas recréé (architecture §8).
"""

import shlex

from adze import monitor, quota, routing
from adze.config import adze_home

FIRST_MATE_PROMPT = ("Load the skill /adze:first-mate. You are the first-mate of this machine. "
                     "Your mailbox address is first-mate. Check it now with `adze check`, then go back to sleep.")


def setup(ports, config: dict) -> list[str]:
    """Prépare la machine ; rend un rapport, une ligne par élément (créé ou déjà là), en anglais."""
    report = [_ensure_home()]
    ports.orchestrator.open_folder(str(adze_home()))  # idempotent
    ports.orchestrator.open_box(routing.FIRST_MATE, "first-mate")  # idempotent
    report.append(f"mailbox {routing.FIRST_MATE}: ready")
    model = config.get("agents", {}).get(routing.FIRST_MATE, {}).get("model", "")
    report.append(_ensure_terminal(ports, routing.FIRST_MATE, _first_mate_command(model), model))
    report.append(_ensure_terminal(ports, monitor.AGENT_NAME, "adze monitor", ""))
    return report


# ---------- les détails ----------

def _ensure_home() -> str:
    home = adze_home()
    existed = home.is_dir()
    home.mkdir(parents=True, exist_ok=True)
    return f"{home}: {'already there' if existed else 'created'}"


def _ensure_terminal(ports, name: str, command: str, model: str) -> str:
    alive = _living_terminal(ports, name)
    if alive:
        return f"{name} terminal: already alive ({alive})"
    terminal = ports.orchestrator.open_terminal(name, command, str(adze_home()))
    ports.store.save_agent(name, terminal, "running", model)
    return f"{name} terminal: created ({terminal})"


def _living_terminal(ports, name: str) -> str | None:
    for agent in ports.store.agents():
        if agent["name"] == name and agent.get("terminal") and ports.orchestrator.terminal_alive(agent["terminal"]):
            return agent["terminal"]
    return None


def _first_mate_command(model: str) -> str:
    model_option = f"--model {shlex.quote(model)} " if model else ""
    settings = f"--settings {shlex.quote(quota.SETTINGS)} "  # sa statusline note le quota de Claude
    return f"ADZE_CALLER={routing.FIRST_MATE} claude {model_option}{settings}{shlex.quote(FIRST_MATE_PROMPT)}"
