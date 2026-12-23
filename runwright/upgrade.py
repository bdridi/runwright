"""`runwright upgrade`: put the machine on the version of the running plugin, without breaking what runs.

Claude Code installs the new version of the plugin (`/plugin update`); the launcher `~/.local/bin/runwright` always
takes the highest of the cache. This module does the rest: it guards, reinstalls the launcher, completes with comments
the config files of the machine and of the registered projects (`config_file`), tells the first-mate and the captains,
restarts the monitor and the dashboard (their Python code stays loaded until they are restarted), notes the installed
version in `~/.runwright/version` and, last, opens the bridge again, whose list runs the former code too.

Why no live run, and no --force: the launcher resolves the version on each call. A `runwright report` from a worker
launched before the upgrade would run on code newer than that of its run, whose engine still runs on the old one: the
two ends of a same run would no longer speak the same version.

An upgrade refused for live runs puts the machine at the dock (`runwright/dock.py`); a successful upgrade makes it sail.

Why never from an agent: the first-mate or a captain launching the upgrade would cut the ground from under itself.

Agents are not restarted by default: they receive the `runwright.upgraded` fact (the monitor wakes them) and reload
their skill and their charter. With `restart_sessions`, their terminal is closed and a new one opened: a new session,
which loads the new version of the plugin but loses its conversation.
"""

import json
import os
import re
from contextlib import contextmanager
from pathlib import Path

from runwright import config_file, dock, launch, machine, monitor, routing, workspace
from runwright.config import dock_state, project_name, registered_dir, runwright_home, upgrade_lock
from runwright.ports.sessions import MACHINE_GROUP

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
SENDER = "upgrade"
FACT = "runwright.upgraded"
RELOAD = ["skill", "charter"]
SECTION = re.compile(r"^## (\d+\.\d+\.\d+)[ \t]*$", re.MULTILINE)


class UpgradeRefused(Exception):
    """A refused upgrade; the message is the reason, in English. Nothing was installed."""


def upgrade(ports, config: dict, restart_sessions: bool = False, environ=None, launcher: Path | None = None,
            path_env: str | None = None, plugin_root: Path = PLUGIN_ROOT, open_bridge=None) -> list[str]:
    """Guard, then put the machine on the running version; return the report, one line per step, in English.

    `open_bridge()` closes the open bridge, opens the new one and returns its line; without it, no window opens."""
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
    if dock_state():  # green light: the lock is lifted
        report += dock.sail(ports, config, by=SENDER)
    return report + ([open_bridge()] if open_bridge else [])


def installed_version() -> str | None:
    """The version noted by the last upgrade (`~/.runwright/version`); None if it is unknown."""
    path = runwright_home() / "version"
    if not path.is_file():
        return None
    return path.read_text().strip() or None


def running_version(plugin_root: Path = PLUGIN_ROOT) -> str:
    """The version of the running code, read in `.claude-plugin/plugin.json` at the root of the plugin."""
    return json.loads((plugin_root / ".claude-plugin" / "plugin.json").read_text())["version"]


def release_notes(text: str, since: str | None, until: str) -> str:
    """The entries of release.md (`## X.Y.Z` sections) after `since` and up to `until` included, in the order of the
    file; only that of `until` when `since` is unknown."""
    kept = [body for version, body in _sections(text) if _between(version, since, until)]
    return "\n\n".join(kept)


# ---------- the guards ----------

def _refuse_from_an_agent(environ) -> None:
    caller = environ.get("RUNWRIGHT_CALLER")
    if caller:
        raise UpgradeRefused(f"runwright upgrade must run from the director's own session, not from an agent "
                             f"({caller}): the agent would be upgrading the ground under its own feet")


def _refuse_while_runs_live(ports) -> None:
    """Live runs: the machine puts itself at the dock (nothing new leaves) and the upgrade will wait for it to be
    there."""
    live = [run["id"] for run in workspace.engine_runs(ports.store)]
    if live:
        dock.dock(ports, by=SENDER)
        raise UpgradeRefused(f"{len(live)} run(s) still live: {', '.join(live)}. The machine is now docking: nothing new "
                             f"starts; run runwright upgrade again once it is docked (the first-mate will tell you).")


@contextmanager
def _upgrade_lock():
    """Set `~/.runwright/upgrade.lock` (`runwright launch` refuses while it exists) and remove it whatever happens."""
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


# ---------- the config files ----------

def _sync_config_files(config: dict) -> list[str]:
    """Add to the config of the machine and of each registered project, as comments only, the settings they lack;
    return the report lines. A file that cannot be completed is named and skipped."""
    added, skipped = [], []
    for owner, level, path in _config_files(config):
        try:
            added.append((path, _add_missing_settings(path, level)))
        except (OSError, ValueError) as error:
            skipped.append(f"config: skipped {owner}: {error}")
    return _sync_report(added) + skipped


def _config_files(config: dict):
    """(owner, level, file): the machine, then each registered project (file None without `path`)."""
    yield "the machine", "machine", runwright_home() / "config.toml"
    for alias, entry in (config.get("projects") or {}).items():
        folder = entry.get("path")
        yield f"project {alias}", "project", Path(folder, ".runwright", "config.toml") if folder else None


def _add_missing_settings(path: Path | None, level: str) -> list[str]:
    """A project's file is never created: its folder may have disappeared."""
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


# ---------- the agents: warn them, or restart their session ----------

def _notify_agents(ports, detail: dict) -> list[str]:
    return [_notify(ports, address, detail) for address in routing.judging_agents(ports.store)]


def _notify(ports, address: str, detail: dict) -> str:
    body = {"fact": FACT, "subject": f"runwright {detail['to']}", "detail": detail}
    try:
        ports.mail.send(address, "fact", body, SENDER)
    except Exception as error:  # a failed send must not stop the upgrade: we say so
        return f"{address}: not notified ({error})"
    return f"{address}: notified ({FACT}), session kept"


def _restart_sessions(ports, config: dict) -> list[str]:
    model = machine.first_mate_model(config)
    report = [_restart_session(ports, routing.FIRST_MATE, routing.FIRST_MATE, machine.first_mate_command(model, machine.remote_control(config)),
                               str(runwright_home()), MACHINE_GROUP, model)]
    for mission in routing.missions_with_a_running_captain(ports.store):
        if mission.get("issue") is None:  # a milestone mission has no Mission issue to give its captain (ADR 0008)
            report.append(f"captain {launch.mission_name(mission)}: milestone mission, not restarted: close it and "
                          f"start it again from a Mission issue")
            continue
        model = _agent(ports, mission["captain"]).get("model", "")
        cwd = registered_dir(mission["project"], config) or config.get("project_dir") or os.getcwd()
        report.append(_restart_session(ports, mission["captain"], f"captain {launch.mission_name(mission)}",
                                       launch.captain_command(mission, model, machine.remote_control(config)), cwd,
                                       project_name(mission["project"], config), model))
    return report


def _restart_session(ports, name: str, title: str, command: str, cwd: str, group: str, model: str) -> str:
    """Close the session's terminal (if it lives) and open a new one with the same command as at the first launch."""
    old = machine.living_terminal(ports, name)
    if old:
        ports.sessions.close_terminal(old)
    terminal = ports.sessions.open_terminal(title, command, cwd, group, cli=machine.AGENT_CLI, model=model)
    ports.store.save_agent(name, terminal, "running", model)
    return f"{name}: session restarted in a new terminal ({terminal})"


def _agent(ports, name: str) -> dict:
    return next((agent for agent in ports.store.agents() if agent["name"] == name), {})


# ---------- the monitor and the dashboard ----------

def _restart_services(ports) -> list[str]:
    """The dashboard first, the monitor last: it wakes the warned agents on the new code."""
    return [_restart_service(ports, machine.DASHBOARD, machine.DASHBOARD_COMMAND),
            _restart_service(ports, monitor.AGENT_NAME, machine.MONITOR_COMMAND)]


def _restart_service(ports, name: str, command: str) -> str:
    terminal = machine.living_terminal(ports, name)
    if terminal is None:
        return machine.ensure_terminal(ports, name, command, "")  # dead or missing: recreated as setup does
    ports.sessions.restart_in_terminal(terminal, command)
    return f"{name}: restarted in its terminal ({terminal})"


# ---------- the version and the notes ----------

def _write_installed_version(version: str) -> None:
    (runwright_home() / "version").write_text(version + "\n")


def _release_text(plugin_root: Path) -> str:
    path = plugin_root / "release.md"
    return path.read_text() if path.is_file() else ""


def _sections(text: str) -> list[tuple[str, str]]:
    """(version, text of the section, heading included) for each `## X.Y.Z` of release.md."""
    starts = list(SECTION.finditer(text))
    ends = [match.start() for match in starts[1:]] + [len(text)]
    return [(match.group(1), text[match.start():end].strip()) for match, end in zip(starts, ends)]


def _between(version: str, since: str | None, until: str) -> bool:
    if not since or not SECTION.match(f"## {since}"):
        return version == until
    return _key(since) < _key(version) <= _key(until)


def _key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))
