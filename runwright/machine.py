"""L'installation de la machine : `~/.runwright/`, le lanceur `runwright`, la boîte et le terminal du first-mate, les
terminaux du monitor et du dashboard.

Le first-mate, le monitor et le dashboard sont ceux de la machine, pas d'un projet : leurs terminaux vivent dans
`~/.runwright/`, et une commande nomme son projet (`--project`), dont le registre de la machine donne le dossier.

Déterministe et relançable sans risque : ce qui vit déjà n'est pas recréé (architecture §8).
"""

import os
import shlex
import sys
from pathlib import Path

from runwright import config_file, monitor, quota, routing
from runwright.config import runwright_home

FIRST_MATE_PROMPT = ("Load the skill /runwright:first-mate. You are the first-mate of this machine. "
                     "Your mailbox address is first-mate. Check it now with `runwright check`, then go back to sleep.")
DASHBOARD = "dashboard"  # le nom de l'agent et du terminal du dashboard : ni réveillé, ni jugé
MONITOR_COMMAND = "runwright monitor"
DASHBOARD_COMMAND = "runwright dashboard"
LAUNCHER_SOURCE = Path(__file__).resolve().parent.parent / "bin" / "runwright-launcher"
LAUNCHER_MARK = "# runwright-launcher"


def setup(ports, config: dict, launcher: Path | None = None, path_env: str | None = None) -> list[str]:
    """Prépare la machine ; rend un rapport, une ligne par élément (créé ou déjà là), en anglais."""
    report = [_ensure_home(), _ensure_machine_config()]
    report += install_launcher(launcher, path_env)
    ports.orchestrator.open_folder(str(runwright_home()))  # idempotent
    ports.orchestrator.open_box(routing.FIRST_MATE, "first-mate")  # idempotent
    report += remove_closed_captains(ports)
    report.append(f"mailbox {routing.FIRST_MATE}: ready")
    model = first_mate_model(config)
    report.append(ensure_terminal(ports, routing.FIRST_MATE, first_mate_command(model, remote_control(config)), model))
    report.append(ensure_terminal(ports, monitor.AGENT_NAME, MONITOR_COMMAND, ""))
    report.append(ensure_terminal(ports, DASHBOARD, DASHBOARD_COMMAND, ""))
    return report


def install_launcher(target: Path | None = None, path_env: str | None = None) -> list[str]:
    """Copie le lanceur dans `~/.local/bin/runwright` (exécutable) ; remplace un lien symbolique (l'ancienne installation)
    ou un lanceur précédent, jamais un fichier étranger. Rend le rapport, plus un avertissement si son dossier n'est
    pas dans le PATH."""
    target = Path(target or launcher_path())
    if target.exists() and not target.is_symlink() and not is_launcher(target):
        return [f"launcher: {target} exists and is not runwright's launcher: left alone (move it away, then rerun)"]
    report = [f"launcher {target}: {_write_launcher(target)}"]
    return report + _path_warning(target.parent, os.environ.get("PATH", "") if path_env is None else path_env)


def launcher_path() -> Path:
    """L'emplacement du lanceur sur la machine."""
    return Path.home() / ".local" / "bin" / "runwright"


def is_launcher(path: Path) -> bool:
    """Vrai quand le fichier porte le marqueur du lanceur de runwright."""
    try:
        return LAUNCHER_MARK in path.read_text(errors="replace").splitlines()[:2]
    except OSError:
        return False


def ensure_terminal(ports, name: str, command: str, model: str) -> str:
    """Ouvre le terminal de l'agent `name` dans `~/.runwright/`, sauf s'il vit déjà ; l'inscrit en base."""
    alive = living_terminal(ports, name)
    if alive:
        return f"{name} terminal: already alive ({alive})"
    close_terminal_if_any(ports, name, registered_terminal(ports, name))  # jugé mort, il peut rester à l'écran
    terminal = ports.orchestrator.open_terminal(name, command, str(runwright_home()))
    ports.store.save_agent(name, terminal, "running", model)
    return f"{name} terminal: created ({terminal})"


def remove_closed_captains(ports) -> list[str]:
    """Retire les captains restés inscrits `closed` (clos avant que `mission close` ne les retire), sauf celui d'une
    mission active ; une ligne de rapport par captain retiré, en anglais."""
    active = {mission["captain"] for mission in ports.store.missions() if mission["status"] == "active"}
    closed = [agent["name"] for agent in ports.store.agents()
              if agent["name"].startswith("captain:") and agent["status"] == "closed" and agent["name"] not in active]
    for name in closed:
        retire_agent(ports, name)
    return [f"{name}: closed captain removed" for name in closed]


def retire_agent(ports, name: str, announce=lambda: None) -> None:
    """Retire l'agent `name` : sa ligne, sa boîte, puis son terminal, en dernier (l'appelant peut y tourner : `announce`
    parle avant). Un terminal ou une boîte qu'Orca refuse de fermer est signalé, sans rien arrêter."""
    terminal = registered_terminal(ports, name)
    ports.store.delete_agent(name)
    _best_effort(f"close the mailbox of {name}", ports.orchestrator.close_box, name)
    announce()
    close_terminal_if_any(ports, name, terminal)


def registered_terminal(ports, name: str) -> str:
    """Le terminal inscrit de l'agent `name`, vivant ou non ; "" sans lui."""
    return next((agent["terminal"] or "" for agent in ports.store.agents() if agent["name"] == name), "")


def close_terminal_if_any(ports, name: str, terminal: str) -> None:
    if terminal:
        _best_effort(f"close the terminal of {name}", ports.orchestrator.close_terminal, terminal)


def living_terminal(ports, name: str) -> str | None:
    """Le terminal inscrit de l'agent `name` s'il vit encore ; sinon None."""
    for agent in ports.store.agents():
        if agent["name"] == name and agent.get("terminal") and ports.orchestrator.terminal_alive(agent["terminal"]):
            return agent["terminal"]
    return None


def first_mate_model(config: dict) -> str:
    return config.get("agents", {}).get(routing.FIRST_MATE, {}).get("model", "")


def remote_control(config: dict) -> bool:
    """Le réglage `[agents] remote_control` : les sessions longues démarrent avec Remote Control, sauf à `false`."""
    return config.get("agents", {}).get("remote_control", True)


def first_mate_command(model: str, remote: bool = True) -> str:
    """La commande qui lance la session du first-mate (avec la statusline qui note le quota de Claude)."""
    model_option = f"--model {shlex.quote(model)} " if model else ""
    settings = f"--settings {shlex.quote(quota.SETTINGS)} "
    remote_option = f"--remote-control {routing.FIRST_MATE} " if remote else ""
    return f"RUNWRIGHT_CALLER={routing.FIRST_MATE} claude {model_option}{remote_option}{settings}{shlex.quote(FIRST_MATE_PROMPT)}"


# ---------- les détails ----------

def _best_effort(what: str, close, target: str) -> None:
    try:
        close(target)
    except Exception as error:  # déjà parti, ou Orca en panne : le retrait continue
        print(f"warning: could not {what}: {error}", file=sys.stderr)


def _ensure_home() -> str:
    home = runwright_home()
    existed = home.is_dir()
    home.mkdir(parents=True, exist_ok=True)
    return f"{home}: {'already there' if existed else 'created'}"


def _ensure_machine_config() -> str:
    """Le fichier de la machine, tous ses réglages en commentaire ; jamais réécrit s'il existe."""
    path = runwright_home() / "config.toml"
    if path.exists():
        return f"{path}: already there (left untouched; `runwright config --complete --machine` adds what it lacks)"
    config_file.complete(path, "machine")
    return f"{path}: created, every setting commented"


def _write_launcher(target: Path) -> str:
    """Écrit le lanceur à côté puis le met en place d'un coup (`os.replace`) : un appel en cours n'est jamais coupé."""
    source = LAUNCHER_SOURCE.read_text()
    if target.is_symlink():
        outcome = f"installed (replaced the link to {os.readlink(target)})"
    elif target.exists():
        outcome = "already up to date" if target.read_text() == source else "updated"
    else:
        outcome = "installed"
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = target.with_name(f".{target.name}.new")
    staging.write_text(source)
    staging.chmod(0o755)
    os.replace(staging, target)
    return outcome


def _path_warning(folder: Path, path_env: str) -> list[str]:
    if str(folder) in path_env.split(os.pathsep):
        return []
    return [f"warning: {folder} is not in your PATH: add `export PATH=\"{folder}:$PATH\"` to your shell profile"]
