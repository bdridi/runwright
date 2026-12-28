"""The installation of the machine: `~/.runwright/`, the `runwright` launcher, the terminals of the first-mate, the
monitor and the dashboard.

The first-mate, the monitor and the dashboard belong to the machine, not to a project: their terminals live in
`~/.runwright/`, and a command names its project (`--project`), whose folder the machine registry gives.

Deterministic and safe to rerun: what already lives is not recreated (architecture §8).
"""

import os
import shlex
import sys
from pathlib import Path

from runwright import config_file, monitor, quota, routing
from runwright.config import runwright_home
from runwright.ports.sessions import MACHINE_GROUP

FIRST_MATE_PROMPT = ("Load the skill /runwright:first-mate. You are the first-mate of this machine. "
                     "Your mailbox address is first-mate. Check it now with `runwright check`, then go back to sleep.")
AGENT_CLI = "claude"  # the agent tool of the first-mate and the captains
DASHBOARD = "dashboard"  # the name of the dashboard's agent and terminal: neither woken nor judged
MONITOR_COMMAND = "runwright monitor"
DASHBOARD_COMMAND = "runwright dashboard"
LAUNCHER_SOURCE = Path(__file__).resolve().parent.parent / "bin" / "runwright-launcher"
LAUNCHER_MARK = "# runwright-launcher"


def setup(ports, config: dict, launcher: Path | None = None, path_env: str | None = None,
          report: list[str] | None = None, terminal: str | None = None) -> list[str]:
    """Prepare the machine; return a report, one line per element (created or already there), in English.

    `terminal` is the application the director has just chosen for the bridge, to be written in the machine's file.

    `report`, when given, is filled step by step: it says what was done even when a step is refused."""
    report = [] if report is None else report
    report += [_ensure_home(), _ensure_machine_config(), *_bare_roles()]
    if terminal:
        report.append(_write_bridge_terminal(terminal))
    report += install_launcher(launcher, path_env)
    report += remove_closed_captains(ports)
    report.append(f"mailbox {routing.FIRST_MATE}: ready")
    model = first_mate_model(config)
    report.append(ensure_terminal(ports, routing.FIRST_MATE, first_mate_command(model, remote_control(config)), model,
                                  AGENT_CLI))
    report.append(ensure_terminal(ports, monitor.AGENT_NAME, MONITOR_COMMAND, ""))
    report.append(ensure_terminal(ports, DASHBOARD, DASHBOARD_COMMAND, ""))
    return report


def install_launcher(target: Path | None = None, path_env: str | None = None) -> list[str]:
    """Copy the launcher to `~/.local/bin/runwright` (executable); replace a symbolic link (the old installation) or a
    previous launcher, never a foreign file. Return the report, plus a warning if its folder is not in the PATH."""
    target = Path(target or launcher_path())
    if target.exists() and not target.is_symlink() and not is_launcher(target):
        return [f"launcher: {target} exists and is not runwright's launcher: left alone (move it away, then rerun)"]
    report = [f"launcher {target}: {_write_launcher(target)}"]
    return report + _path_warning(target.parent, os.environ.get("PATH", "") if path_env is None else path_env)


def launcher_path() -> Path:
    """The location of the launcher on the machine."""
    return Path.home() / ".local" / "bin" / "runwright"


def is_launcher(path: Path) -> bool:
    """True when the file holds the marker of runwright's launcher."""
    try:
        return LAUNCHER_MARK in path.read_text(errors="replace").splitlines()[:2]
    except OSError:
        return False


def ensure_terminal(ports, name: str, command: str, model: str, cli: str = "") -> str:
    """Open the terminal of agent `name` in `~/.runwright/`, unless it already lives; record it in the database."""
    alive = living_terminal(ports, name)
    if alive:
        return f"{name} terminal: already alive ({alive})"
    close_terminal_if_any(ports, name, registered_terminal(ports, name))  # judged dead, it may stay on screen
    terminal = ports.sessions.open_terminal(name, command, str(runwright_home()), MACHINE_GROUP, cli=cli, model=model)
    ports.store.save_agent(name, terminal, "running", model)
    return f"{name} terminal: created ({terminal})"


def remove_closed_captains(ports) -> list[str]:
    """Remove the captains still recorded `closed` (closed before `mission close` removed them), except that of an
    active mission; one report line per removed captain, in English."""
    active = {mission["captain"] for mission in ports.store.missions() if mission["status"] == "active"}
    closed = [agent["name"] for agent in ports.store.agents()
              if agent["name"].startswith("captain:") and agent["status"] == "closed" and agent["name"] not in active]
    for name in closed:
        retire_agent(ports, name)
    return [f"{name}: closed captain removed" for name in closed]


def retire_agent(ports, name: str, announce=lambda: None) -> None:
    """Remove agent `name`: its row, its mailbox, then its terminal, last (the caller may be running in it: `announce`
    speaks before). A terminal or mailbox that cannot be closed is reported, stopping nothing."""
    terminal = registered_terminal(ports, name)
    ports.store.delete_agent(name)
    _best_effort(f"close the mailbox of {name}", ports.mail.close_box, name)
    announce()
    close_terminal_if_any(ports, name, terminal)


def registered_terminal(ports, name: str) -> str:
    """The recorded terminal of agent `name`, alive or not; "" without it."""
    return next((agent["terminal"] or "" for agent in ports.store.agents() if agent["name"] == name), "")


def close_terminal_if_any(ports, name: str, terminal: str) -> None:
    if terminal:
        _best_effort(f"close the terminal of {name}", ports.sessions.close_terminal, terminal)


def living_terminal(ports, name: str) -> str | None:
    """The recorded terminal of agent `name` if it still lives; else None."""
    for agent in ports.store.agents():
        if agent["name"] == name and agent.get("terminal") and ports.sessions.terminal_alive(agent["terminal"]):
            return agent["terminal"]
    return None


def first_mate_model(config: dict) -> str:
    return config.get("agents", {}).get(routing.FIRST_MATE, {}).get("model", "")


def remote_control(config: dict) -> bool:
    """The `[agents] remote_control` setting: long sessions start with Remote Control, unless set to `false`."""
    return config.get("agents", {}).get("remote_control", True)


def first_mate_command(model: str, remote: bool = True) -> str:
    """The command that launches the first-mate's session (with the statusline that notes Claude's quota)."""
    model_option = f"--model {shlex.quote(model)} " if model else ""
    settings = f"--settings {shlex.quote(quota.SETTINGS)} "
    remote_option = f"--remote-control {routing.FIRST_MATE} " if remote else ""
    return f"RUNWRIGHT_CALLER={routing.FIRST_MATE} {AGENT_CLI} {model_option}{remote_option}{settings}{shlex.quote(FIRST_MATE_PROMPT)}"


# ---------- the details ----------

def _best_effort(what: str, close, target: str) -> None:
    try:
        close(target)
    except Exception as error:  # already gone, or tmux down: the removal goes on
        print(f"warning: could not {what}: {error}", file=sys.stderr)


def _ensure_home() -> str:
    home = runwright_home()
    existed = home.is_dir()
    home.mkdir(parents=True, exist_ok=True)
    return f"{home}: {'already there' if existed else 'created'}"


def _ensure_machine_config() -> str:
    """The machine's file, all its settings as comments; never rewritten if it exists."""
    path = runwright_home() / "config.toml"
    if path.exists():
        return f"{path}: already there (left untouched; `runwright config --complete --machine` adds what it lacks)"
    config_file.complete(path, "machine")
    return f"{path}: created, every setting commented"


def _bare_roles() -> list[str]:
    """The line that lets the setup skill offer a harness: none as soon as one role names a rule or a skill."""
    path = runwright_home() / "config.toml"
    if config_file.attached_roles(path):
        return []
    return [f"roles: bare (no rule and no skill named in {path})"]


def _write_bridge_terminal(name: str) -> str:
    path = runwright_home() / "config.toml"
    try:
        config_file.write_value(path, "bridge", "terminal", name)
    except (OSError, ValueError) as error:
        return f'bridge terminal: {name}, not written ({error}): set [bridge] terminal = "{name}" in {path} yourself'
    return f"bridge terminal: {name}, written in {path}"


def _write_launcher(target: Path) -> str:
    """Write the launcher aside then put it in place in one go (`os.replace`): a call in progress is never cut."""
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
