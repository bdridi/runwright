"""`runwright upgrade` : mettre la machine sur la version du plugin qui s'exécute, sans casser ce qui tourne.

Claude Code installe la nouvelle version du plugin (`/plugin update`) ; le lanceur `~/.local/bin/runwright` prend toujours
la plus haute du cache. Ce module fait le reste : il garde, réinstalle le lanceur, complète en commentaire les fichiers de
config de la machine et des projets inscrits (`config_file`), prévient le first-mate et les captains, relance le monitor
et le dashboard (leur code Python reste chargé tant qu'on ne les relance pas) et note la version installée dans
`~/.runwright/version`.

Pourquoi aucun run vivant, et pas de --force : le lanceur résout la version à chaque appel. Un `runwright report` d'un
worker lancé avant l'upgrade passerait sur un code plus récent que celui de son run, dont le moteur tourne encore sur
l'ancien : les deux bouts d'un même run ne parleraient plus la même version.

Un upgrade refusé pour des runs vivants met la machine à quai (`runwright/dock.py`) ; un upgrade réussi la fait repartir.

Pourquoi jamais depuis un agent : le first-mate ou un captain qui lancerait l'upgrade se couperait sous lui-même.

Les agents ne sont pas redémarrés par défaut : ils reçoivent le fait `runwright.upgraded` (le monitor les réveille) et
rechargent leur skill et leur charte. Avec `restart_sessions`, leur terminal est fermé et un neuf ouvert : une session
neuve, qui charge la nouvelle version du plugin mais perd sa conversation.
"""

import json
import os
import re
from contextlib import contextmanager
from pathlib import Path

from runwright import config_file, dock, launch, machine, monitor, routing, workspace
from runwright.config import dock_state, registered_dir, runwright_home, upgrade_lock

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
SENDER = "upgrade"
FACT = "runwright.upgraded"
RELOAD = ["skill", "charter"]
SECTION = re.compile(r"^## (\d+\.\d+\.\d+)[ \t]*$", re.MULTILINE)


class UpgradeRefused(Exception):
    """Un upgrade refusé ; le message est la raison, en anglais. Rien n'a été installé."""


def upgrade(ports, config: dict, restart_sessions: bool = False, environ=None, launcher: Path | None = None,
            path_env: str | None = None, plugin_root: Path = PLUGIN_ROOT) -> list[str]:
    """Garde, puis passe la machine sur la version qui s'exécute ; rend le rapport, une ligne par étape, en anglais."""
    _refuse_from_an_agent(os.environ if environ is None else environ)
    _refuse_while_runs_live(ports)
    with _upgrade_lock():
        previous, current = installed_version(), running_version(plugin_root)
        changed = previous != current
        notes = release_notes(_release_text(plugin_root), previous, current) if changed else ""
        report = [f"version: {previous or 'unknown'} -> {current}" if changed else f"version: already on {current}"]
        report += machine.install_launcher(launcher, path_env)
        report += _sync_config_files(config)
        if restart_sessions:
            report += _restart_sessions(ports, config)
        elif changed:
            report += _notify_agents(ports, {"from": previous, "to": current, "notes": notes, "reload": RELOAD,
                                             "skills": str(plugin_root / "skills")})
        if changed:
            report += _restart_services(ports)
            report += [f"release notes {previous or 'unknown'} -> {current}:", notes or "(none)"]
        _write_installed_version(current)
    return report + (dock.sail(ports, config, by=SENDER) if dock_state() else [])  # feu vert : le verrou est levé


def installed_version() -> str | None:
    """La version notée par le dernier upgrade (`~/.runwright/version`) ; None si elle est inconnue."""
    path = runwright_home() / "version"
    if not path.is_file():
        return None
    return path.read_text().strip() or None


def running_version(plugin_root: Path = PLUGIN_ROOT) -> str:
    """La version du code qui s'exécute, lue dans `.claude-plugin/plugin.json` à la racine du plugin."""
    return json.loads((plugin_root / ".claude-plugin" / "plugin.json").read_text())["version"]


def release_notes(text: str, since: str | None, until: str) -> str:
    """Les entrées de release.md (sections `## X.Y.Z`) après `since` et jusqu'à `until` compris, dans l'ordre du
    fichier ; seulement celle de `until` quand `since` est inconnue."""
    kept = [body for version, body in _sections(text) if _between(version, since, until)]
    return "\n\n".join(kept)


# ---------- les gardes ----------

def _refuse_from_an_agent(environ) -> None:
    caller = environ.get("RUNWRIGHT_CALLER")
    if caller:
        raise UpgradeRefused(f"runwright upgrade must run from the director's own session, not from an agent "
                             f"({caller}): the agent would be upgrading the ground under its own feet")


def _refuse_while_runs_live(ports) -> None:
    """Des runs vivants : la machine se met à quai (rien de neuf ne part) et l'upgrade attendra qu'elle y soit."""
    live = [run["id"] for run in workspace.engine_runs(ports.store)]
    if live:
        dock.dock(ports, by=SENDER)
        raise UpgradeRefused(f"{len(live)} run(s) still live: {', '.join(live)}. The machine is now docking: nothing new "
                             f"starts; run runwright upgrade again once it is docked (the first-mate will tell you).")


@contextmanager
def _upgrade_lock():
    """Pose `~/.runwright/upgrade.lock` (`runwright launch` refuse tant qu'il existe) et le retire quoi qu'il arrive."""
    lock = upgrade_lock()
    lock.parent.mkdir(parents=True, exist_ok=True)
    try:
        with lock.open("x") as handle:
            handle.write(str(os.getpid()))
    except FileExistsError:
        raise UpgradeRefused(f"an upgrade is already in progress ({lock} exists); if none is, remove it and rerun")
    try:
        yield
    finally:
        lock.unlink(missing_ok=True)


# ---------- les fichiers de config ----------

def _sync_config_files(config: dict) -> list[str]:
    """Ajoute à la config de la machine et de chaque projet inscrit, en commentaire seulement, les réglages qui leur
    manquent ; rend les lignes du rapport. Un fichier qu'on ne peut pas compléter est nommé et passé."""
    added, skipped = [], []
    for owner, level, path in _config_files(config):
        try:
            added.append((path, _add_missing_settings(path, level)))
        except (OSError, ValueError) as error:
            skipped.append(f"config: skipped {owner}: {error}")
    return _sync_report(added) + skipped


def _config_files(config: dict):
    """(propriétaire, niveau, fichier) : la machine, puis chaque projet inscrit (fichier None sans `path`)."""
    yield "the machine", "machine", runwright_home() / "config.toml"
    for alias, entry in (config.get("projects") or {}).items():
        folder = entry.get("path")
        yield f"project {alias}", "project", Path(folder, ".runwright", "config.toml") if folder else None


def _add_missing_settings(path: Path | None, level: str) -> list[str]:
    """Le fichier d'un projet n'est jamais créé : son dossier a pu disparaître."""
    if path is None:
        raise FileNotFoundError("no path in the registry")
    if level == "project" and not path.is_file():
        raise FileNotFoundError(f"no {path}")
    try:
        return config_file.add_missing(path, level)
    except (OSError, ValueError) as error:
        raise OSError(f"cannot complete {path} ({error})") from error


def _sync_report(added: list[tuple[Path, list[str]]]) -> list[str]:
    lines = [f"  {path}: {', '.join(names)}" for path, names in added if names]
    if not lines:
        return ["config: nothing new, no config file changed"]
    return ["config: new in this version, added commented; nothing is active, uncomment what you want:", *lines]


# ---------- les agents : prévenir, ou redémarrer leur session ----------

def _notify_agents(ports, detail: dict) -> list[str]:
    return [_notify(ports, address, detail) for address in routing.judging_agents(ports.store)]


def _notify(ports, address: str, detail: dict) -> str:
    body = {"fact": FACT, "subject": f"runwright {detail['to']}", "detail": detail}
    try:
        ports.orchestrator.send(address, "fact", body, SENDER)
    except Exception as error:  # une boîte absente ne doit pas arrêter l'upgrade : on le dit
        return f"{address}: not notified ({error})"
    return f"{address}: notified ({FACT}), session kept"


def _restart_sessions(ports, config: dict) -> list[str]:
    model = machine.first_mate_model(config)
    report = [_restart_session(ports, routing.FIRST_MATE, routing.FIRST_MATE, machine.first_mate_command(model, machine.remote_control(config)),
                               str(runwright_home()), model)]
    for mission in routing.missions_with_a_running_captain(ports.store):
        model = _agent(ports, mission["captain"]).get("model", "")
        cwd = registered_dir(mission["project"], config) or config.get("project_dir") or os.getcwd()
        report.append(_restart_session(ports, mission["captain"], f"captain {mission['milestone']}",
                                       launch.captain_command(mission, model, machine.remote_control(config)), cwd, model))
    return report


def _restart_session(ports, name: str, title: str, command: str, cwd: str, model: str) -> str:
    """Ferme le terminal de la session (s'il vit) et en ouvre un neuf avec la même commande qu'au premier lancement."""
    old = machine.living_terminal(ports, name)
    if old:
        ports.orchestrator.close_terminal(old)
    terminal = ports.orchestrator.open_terminal(title, command, cwd)
    ports.store.save_agent(name, terminal, "running", model)
    return f"{name}: session restarted in a new terminal ({terminal})"


def _agent(ports, name: str) -> dict:
    return next((agent for agent in ports.store.agents() if agent["name"] == name), {})


# ---------- le monitor et le dashboard ----------

def _restart_services(ports) -> list[str]:
    """Le dashboard d'abord, le monitor en dernier : il réveille les agents prévenus sur le nouveau code."""
    return [_restart_service(ports, machine.DASHBOARD, machine.DASHBOARD_COMMAND),
            _restart_service(ports, monitor.AGENT_NAME, machine.MONITOR_COMMAND)]


def _restart_service(ports, name: str, command: str) -> str:
    terminal = machine.living_terminal(ports, name)
    if terminal is None:
        return machine.ensure_terminal(ports, name, command, "")  # mort ou absent : recréé comme le fait setup
    ports.orchestrator.restart_in_terminal(terminal, command)
    return f"{name}: restarted in its terminal ({terminal})"


# ---------- la version et les notes ----------

def _write_installed_version(version: str) -> None:
    (runwright_home() / "version").write_text(version + "\n")


def _release_text(plugin_root: Path) -> str:
    path = plugin_root / "release.md"
    return path.read_text() if path.is_file() else ""


def _sections(text: str) -> list[tuple[str, str]]:
    """(version, texte de la section, titre compris) pour chaque `## X.Y.Z` de release.md."""
    starts = list(SECTION.finditer(text))
    ends = [match.start() for match in starts[1:]] + [len(text)]
    return [(match.group(1), text[match.start():end].strip()) for match, end in zip(starts, ends)]


def _between(version: str, since: str | None, until: str) -> bool:
    if not since or not SECTION.match(f"## {since}"):
        return version == until
    return _key(since) < _key(version) <= _key(until)


def _key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))
