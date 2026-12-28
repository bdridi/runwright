"""`runwright doctor`: the read-only health check of the machine and of each registered project.

An infrastructure failure (unreadable mailbox, missing CI secret, stale registry, dead terminal) shows here before a run
falls on it. Nothing is repaired, acknowledged nor consumed: one line per check, with what to do.
"""

import re
import subprocess
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import partial
from pathlib import Path

from runwright import actions, branches, bridge, capacity, filing, instructions, launch, machine, monitor, named, pricing, routing, terminal_window, tool_trust, triggers, upgrade
from runwright import workflow as workflows
from runwright.config import FIELD_VALUES, director_statuses, field_names, layers as config_layers, load_config, queue_settings, runwright_home
from runwright.ports.sessions import INSTALL_TMUX

MACHINE = "machine"
OK, WARNING, FAILING = "ok", "warning", "failing"
TOOLS = ("git", "python3", "gh", "claude", "tmux")
VERSION_ARGUMENTS = {"tmux": ["-V"]}  # what asks a tool its version, when it is not `--version`
MINIMUM_PYTHON = (3, 15)
MINIMUM_TMUX = (3, 8)
SECRET_REFERENCE = re.compile(r"secrets\.([A-Za-z_][A-Za-z0-9_]*)")
INIT_PROJECT = "/runwright:init-project"
RECENT_DAYS = 7  # a model not used since then is no longer worth a warning


class UnknownProject(ValueError):
    """A `--project` the registry does not record; the message is displayed as it is, in English."""


@dataclass
class Check:
    status: str  # ok | warning | failing
    scope: str  # machine, or the project's alias
    name: str
    detail: str
    fix: str = ""


def _probe(args: list[str]) -> tuple[int, str]:
    """Run a tool and return its exit code and what it wrote."""
    try:
        done = subprocess.run(args, capture_output=True, text=True)
    except FileNotFoundError:
        return 127, "not on PATH"
    return done.returncode, done.stdout or done.stderr


def doctor(ports, config: dict, project: str | None = None, probe=_probe, windows=None) -> list[Check]:
    """The checks of the machine, then those of each registered project (or of `project` alone)."""
    projects = _selected(config.get("projects") or {}, project)
    windows = windows or terminal_window.this_machine()
    checks = _machine_checks(ports, probe) + _guarded(MACHINE, "bridge terminal", partial(_bridge_terminal, config, windows))
    checks += _guarded(MACHINE, "roles", _machine_roles)
    checks += _guarded(MACHINE, "philosophy", partial(_old_philosophy, MACHINE, runwright_home(), None))
    checks += _guarded(MACHINE, "rules and skills", partial(_named, MACHINE, load_config(None)))
    if workflows.machine_dir().is_dir():  # without a folder, nothing to say (and nothing is created)
        checks += _guarded(MACHINE, "workflows", _machine_workflows)
    for alias, entry in projects.items():
        checks += _guarded(alias, "registry", partial(_project_checks, ports, alias, entry))
    return checks


def format_report(checks: list[Check]) -> list[str]:
    """One line per check, then the count; in English."""
    counts = {status: sum(check.status == status for check in checks) for status in (OK, WARNING, FAILING)}
    summary = f"doctor: {counts[OK]} ok, {counts[WARNING]} warning(s), {counts[FAILING]} failing"
    return [_line(check) for check in checks] + [summary]


def has_failure(checks: list[Check]) -> bool:
    """True as soon as a check fails: `runwright doctor` then exits with 1."""
    return any(check.status == FAILING for check in checks)


def _selected(projects: dict, project: str | None) -> dict:
    """The registry entries to check: all, or the one `project` names (alias or owner/repo)."""
    if project is None:
        return projects
    found = {alias: entry for alias, entry in projects.items() if project in (alias, entry.get("project"))}
    if not found:
        raise UnknownProject(f"{project} is not a registered project")
    return found


def _line(check: Check) -> str:
    line = f"{check.status:<7} {check.scope}: {check.name}: {' '.join(check.detail.split())}"
    return f"{line} -> {check.fix}" if check.fix and check.status != OK else line


def _guarded(scope: str, name: str, run) -> list[Check]:
    """The checks of `run`; what it raises becomes a failure, and does not stop the following checks."""
    try:
        found = run()
    except Exception as error:
        return [Check(FAILING, scope, name, _reason(error))]
    return found if isinstance(found, list) else [found]


def _read_from_code_host(scope: str, name: str, run) -> list[Check]:
    """Like `_guarded`, but a failing codeHost read proves no failure: a mere warning."""
    try:
        return run()
    except Exception as error:
        return [Check(WARNING, scope, name, f"could not check: {_reason(error)}")]


def _reason(error: Exception) -> str:
    return str(error) or type(error).__name__


# ---------- the machine ----------

def _machine_checks(ports, probe) -> list[Check]:
    checks = [check for tool in TOOLS for check in _guarded(MACHINE, f"tool {tool}", partial(_tool, tool, probe))]
    for name, run in (("gh auth", partial(_gh_auth, probe)), ("home", _home), ("launcher", _launcher),
                      ("version", _version)):
        checks += _guarded(MACHINE, name, run)
    for name in (routing.FIRST_MATE, monitor.AGENT_NAME, machine.DASHBOARD):
        checks += _guarded(MACHINE, f"terminal {name}", partial(_terminal, ports, name))
    checks += _guarded(MACHINE, "agents", partial(_agent_checks, ports))
    return checks + _guarded(MACHINE, "model prices", partial(_model_prices, ports))


def _agent_checks(ports) -> list[Check]:
    """The mailbox of the first-mate and of each captain recorded `running`, then the terminal of each captain."""
    checks = []
    for address in routing.judging_agents(ports.store):
        checks += _guarded(MACHINE, f"mailbox {address}", partial(_mailbox, ports, address))
    for mission in routing.missions_with_a_running_captain(ports.store):
        checks += _guarded(MACHINE, f"captain {launch.mission_name(mission)}", partial(_captain, ports, mission))
    return checks + _legacy_mission_checks(ports)


def _legacy_mission_checks(ports) -> list[Check]:
    """An active mission started from a milestone routes nothing and is not read any more (ADR 0008): a warning."""
    return [Check(WARNING, MACHINE, f"mission {mission['id']}", "is a milestone mission",
                  "create a Mission issue with the milestone's block, `runwright mission add --project <p> --issue <N> "
                  "--from-milestone \"<m>\"`, `runwright mission close --project <p>`, "
                  "`runwright mission start --project <p> --issue <N>`")
            for mission in ports.store.missions() if mission["status"] == "active" and mission.get("issue") is None]


def _tool(tool: str, probe) -> Check:
    code, output = probe([tool, *VERSION_ARGUMENTS.get(tool, ["--version"])])
    first = _first_line(output)
    status = OK if code == 0 else FAILING
    if status == OK and tool == "python3" and (_version_in(first) or (0, 0)) < MINIMUM_PYTHON:
        return Check(FAILING, MACHINE, f"tool {tool}", f"{first}: Python 3.15 or later is required")
    if tool == "tmux":
        return _tmux(status, first)
    return Check(status, MACHINE, f"tool {tool}", first)


def _tmux(status: str, line: str) -> Check:
    """A version without a number is a development build: recent enough."""
    if status == OK and (_version_in(line) or MINIMUM_TMUX) < MINIMUM_TMUX:
        return Check(FAILING, MACHINE, "tool tmux", f"{line}: tmux 3.8 or later is required", INSTALL_TMUX)
    return Check(status, MACHINE, "tool tmux", line, INSTALL_TMUX)


def _version_in(line: str) -> tuple[int, int] | None:
    found = re.search(r"(\d+)\.(\d+)", line)
    return (int(found[1]), int(found[2])) if found else None


def _first_line(text: str) -> str:
    return next(iter(text.strip().splitlines()), "")


def _gh_auth(probe) -> Check:
    code, output = probe(["gh", "auth", "status"])
    if code != 0:
        return Check(FAILING, MACHINE, "gh auth", _first_line(output), "gh auth login")
    return Check(OK, MACHINE, "gh auth", "logged in")


def _home() -> Check:
    home = runwright_home()
    if not home.is_dir():
        return Check(FAILING, MACHINE, "home", f"{home} does not exist", "runwright setup")
    return Check(OK, MACHINE, "home", str(home))


def _launcher() -> Check:
    path = machine.launcher_path()
    if not machine.is_launcher(path):
        problem = "is not runwright's launcher" if path.exists() else "is missing"
        return Check(FAILING, MACHINE, "launcher", f"{path} {problem}", "runwright setup")
    if path.read_text() != machine.LAUNCHER_SOURCE.read_text():
        return Check(WARNING, MACHINE, "launcher", f"{path} differs from the plugin's launcher", "runwright upgrade")
    return Check(OK, MACHINE, "launcher", str(path))


def _version() -> Check:
    installed, running = upgrade.installed_version(), upgrade.running_version()
    if installed != running:
        return Check(WARNING, MACHINE, "version", f"installed {installed or 'unknown'}, running {running}",
                     "runwright upgrade")
    return Check(OK, MACHINE, "version", running)


def _terminal(ports, name: str) -> Check:
    terminal = machine.living_terminal(ports, name)
    if terminal is None:
        return Check(FAILING, MACHINE, f"terminal {name}", "not alive", "runwright setup")
    return Check(OK, MACHINE, f"terminal {name}", f"alive ({terminal})")


def _model_prices(ports) -> Check:
    """The models used recently whose price Runwright does not know: their tokens are counted, not their dollars."""
    since = (datetime.now(timezone.utc) - timedelta(days=RECENT_DAYS)).date().isoformat()
    unknown = sorted({row["model"] for row in ports.store.unpriced_costs()
                      if row["day"] >= since and not pricing.has_price(row["model"])})
    if not unknown:
        return Check(OK, MACHINE, "model prices", f"known for every model used in the last {RECENT_DAYS} days")
    return Check(WARNING, MACHINE, "model prices",
                 f"no known price for {', '.join(unknown)}: their cost is missing from the dashboard and from the "
                 "missions' budgets",
                 "/runwright:upgrade; if the latest version has no price for them either, file an issue on "
                 "bdridi/runwright")


def _bridge_terminal(config: dict, windows: terminal_window.TerminalWindows) -> Check:
    """The application `runwright bridge --open` opens; nothing is run to know it."""
    if windows.platform != "darwin":
        return Check(OK, MACHINE, "bridge terminal", f"not used on {windows.platform}")
    name = bridge.terminal_of(config)
    known = windows.spelled(name)
    if known is None:
        return Check(FAILING, MACHINE, "bridge terminal", windows.cannot_open(name),
                     f"set [bridge] terminal in {runwright_home() / 'config.toml'}, or type `runwright bridge` in "
                     "your own terminal")
    return Check(OK, MACHINE, "bridge terminal", known)


def _mailbox(ports, address: str) -> Check:
    ports.mail.check(address)  # read-only: neither wait nor acknowledgement
    return Check(OK, MACHINE, f"mailbox {address}", "readable")


def _captain(ports, mission: dict) -> Check:
    name = f"captain {launch.mission_name(mission)}"
    terminal = machine.living_terminal(ports, mission["captain"])
    if terminal is None:
        return Check(FAILING, MACHINE, name, "terminal not alive",
                     "ask the first-mate to restart the captain, or `runwright upgrade --restart-sessions`")
    return Check(OK, MACHINE, name, f"alive ({terminal})")


def _machine_roles() -> list[Check]:
    return _role_files(MACHINE, runwright_home() / "roles", load_config(None))


# ---------- the role files of a layer ----------

def _role_files(scope: str, folder: Path, settings: dict) -> list[Check]:
    """The names of the role files and the headings of the overrides, never their prose."""
    problems = instructions.layer_problems(folder, instructions.role_and_agent_skills(settings))
    found = [Check(WARNING, scope, "roles", detail, fix) for detail, fix in problems]
    count = len(list(folder.glob("*.md")))
    return found or [Check(OK, scope, "roles", f"{count} role file(s)" if count else "no role file")]


# ---------- what is left of the philosophy ----------

def _old_philosophy(scope: str, folder: Path, project_dir: str | None) -> list[Check]:
    """Runwright ships bare since #281: a `philosophy/` folder and `[philosophy] sets` are no longer read. Said, never
    silently ignored; nothing to say, no line."""
    where = f"{'~/.runwright' if scope == MACHINE else '.runwright'}/config.toml"
    attach = f"name the rules and skills of each role in {where} ([roles.<role>] rules and skills)"
    found = []
    if (folder / "philosophy").is_dir():
        found.append(Check(WARNING, scope, "philosophy", f"{folder / 'philosophy'} is no longer read",
                           f"{attach}, then remove the folder"))
    if _own_layer(project_dir).get("philosophy"):
        found.append(Check(WARNING, scope, "philosophy", f"[philosophy] of {where} is no longer read",
                           f"{attach}, then remove the table"))
    return found


def _own_layer(project_dir: str | None) -> dict:
    """What the config file of the scope itself gives: the machine's without a project, else the project's."""
    return dict(config_layers(project_dir))["project" if project_dir else "machine"]


# ---------- the rules and skills the config names ----------

def _named(scope: str, settings: dict) -> list[Check]:
    """What a role or an agent is named and cannot read; a project says only what the machine did not already say."""
    problems = named.problems(settings)
    if scope != MACHINE:
        known = named.problems(load_config(None))
        problems = [problem for problem in problems if problem not in known]
    found = [Check(WARNING, scope, "rules and skills", detail, fix) for detail, fix in problems]
    return found or [Check(OK, scope, "rules and skills", "every named rule and skill is readable")]


# ---------- one project ----------

def _project_checks(ports, alias: str, entry: dict) -> list[Check]:
    """The registry first, then the config: without one or the other, the project's other checks are skipped."""
    path = Path(entry.get("path") or "")
    if not entry.get("path") or not (path / ".runwright" / "config.toml").is_file():
        return [_stale_registry(alias, f"{entry.get('path') or '(no path)'} has no .runwright/config.toml")]
    try:
        settings = load_config(str(path))
    except Exception as error:
        return [Check(FAILING, alias, "config", str(error), "fix .runwright/config.toml")]
    if settings.get("project") != entry.get("project"):
        return [_stale_registry(alias, f"{path} holds {settings.get('project') or '(no project)'}, "
                                       f"not {entry.get('project') or '(no project)'}")]
    return [Check(OK, alias, "registry", str(path)), *_settings_checks(ports, alias, path, settings)]


def _stale_registry(alias: str, problem: str) -> Check:
    return Check(FAILING, alias, "registry", problem, f"fix [projects.{alias}] in ~/.runwright/config.toml")


def _settings_checks(ports, alias: str, path: Path, settings: dict) -> list[Check]:
    checks = _guarded(alias, "config", partial(_config, alias, settings))
    checks += _guarded(alias, "capacity", partial(_capacity, alias, path, settings))
    checks += _guarded(alias, "triggers", partial(_triggers, alias, path, settings))
    checks += _guarded(alias, "branches", partial(_branches, alias, path, settings))
    checks += _guarded(alias, "workflows", partial(_workflows, alias, path, settings))
    checks += _guarded(alias, "roles", partial(_role_files, alias, path / ".runwright" / "roles", settings))
    checks += _guarded(alias, "philosophy", partial(_old_philosophy, alias, path / ".runwright", str(path)))
    checks += _guarded(alias, "rules and skills", partial(_named, alias, {**settings, "project_dir": str(path)}))
    for repo in settings["repos"]:
        checks += _guarded(alias, f"repo {repo.get('name')}", partial(_repo, alias, path, repo))
    checks += _guarded(alias, "trust", partial(_trusts, ports, alias, path, settings))
    checks += _read_from_code_host(alias, f"queue field {queue_settings(settings)['field']}",
                                   partial(_queue_fields, ports, alias, path, settings))
    checks += _read_from_code_host(alias, "issue types", partial(_issue_types, ports, alias, settings))
    for repo in settings["repos"]:
        checks += _read_from_code_host(alias, f"ci secrets {repo.get('name')}",
                                       partial(_ci_secrets, ports, alias, path, repo, settings))
    return checks


def _config(alias: str, settings: dict) -> Check:
    if not (settings.get("proof") or {}).get("command", "").strip():
        return Check(WARNING, alias, "config", "[proof] command is empty",
                     "set [proof] command in .runwright/config.toml")
    return Check(OK, alias, "config", "loaded")


def _capacity(alias: str, path: Path, settings: dict) -> list[Check]:
    """The project's lanes; the orders of a mission are checked at `mission start`, not here."""
    settings = {**settings, "project_dir": str(path)}
    layers = capacity.layers_of(settings, None)
    found = [Check(FAILING, alias, "capacity", error, "fix .runwright/config.toml")
             for error in capacity.errors(settings, layers)]
    found += [Check(WARNING, alias, "capacity", warning, _lower_lanes(warning))
              for warning in capacity.warnings(settings, layers)]
    return found or [Check(OK, alias, "capacity", _lanes_of_each_family(settings, layers))]


def _triggers(alias: str, path: Path, settings: dict) -> list[Check]:
    """The `[triggers]` table of each layer, and what remains of `[launch.by_type]` or `[launch.by_size]`."""
    settings = {**settings, "project_dir": str(path)}
    found = [Check(FAILING, alias, "triggers", error, "fix .runwright/config.toml")
             for error in triggers.errors(settings, capacity.layers_of(settings, None))]
    return found or [Check(OK, alias, "triggers", f"{len(settings.get('triggers') or {})} cells")]


def _branches(alias: str, path: Path, settings: dict) -> list[Check]:
    """The `[branches]` table: each prefix must be able to start a branch name."""
    settings = {**settings, "project_dir": str(path)}
    found = [Check(FAILING, alias, "branches", error, "fix [branches] in that layer's config")
             for error in branches.errors(settings)]
    return found or [Check(OK, alias, "branches", f"{len(settings.get('branches') or {})} prefixes")]


def _lower_lanes(warning: str) -> str:
    key = warning.split()[0]  # `capacity.<family>.lanes`, at the head of the message
    return f"lower {key} or raise machine_lanes in ~/.runwright/config.toml"


def _lanes_of_each_family(settings: dict, layers: list) -> str:
    found = [capacity.lanes_of(settings, layers, family) for family in capacity.FAMILIES]
    return ", ".join(f"{each.family} {each.lanes}/{each.machine_lanes}" for each in found)


def _workflows(alias: str, path: Path, settings: dict) -> Check:
    """The project's own workflows: those of the plugin and the machine are checked in the machine's section."""
    own = [file for file in workflows.layered(str(path)) if file.layer == "project"]
    return _workflow_files(alias, own, settings, "no project workflow", lambda file, error: f"fix {file.path}")


def _machine_workflows() -> Check:
    """The machine's workflows, checked with the blocks of the plugin and of the machine only."""
    own = [file for file in workflows.layered(None) if file.layer == "machine"]
    return _workflow_files(MACHINE, own, load_config(None), "no machine workflow", _machine_fix)


def _machine_fix(file: workflows.WorkflowFile, error: workflows.WorkflowError) -> str:
    for block in ("action", "role"):
        if error.message.startswith(f"unknown {block} "):
            return (f"move it to the project's .runwright/workflows/ or declare the {block} in "
                    f"~/.runwright/config.toml")
    path, home = file.path, Path.home()
    return f"fix ~/{path.relative_to(home)}" if path.is_relative_to(home) else f"fix {path}"


def _workflow_files(scope: str, files: list, settings: dict, empty: str, fix) -> Check:
    roles, known = set(settings.get("roles", {})), set(actions.registry(settings))
    for file in files:
        try:
            workflows.load(file.path, roles=roles, actions=known)
        except workflows.WorkflowError as error:
            return Check(FAILING, scope, "workflows", f"{file.name}: {error}", fix(file, error))
    return Check(OK, scope, "workflows", f"{len(files)} valid" if files else empty)


def _repo(alias: str, project_dir: Path, repo: dict) -> Check:
    name = repo["name"]
    if not repo.get("path"):
        return Check(FAILING, alias, f"repo {name}", "no path", "fix its [[repos]] entry in .runwright/config.toml")
    path = project_dir / repo["path"]
    if not path.is_dir():
        return Check(FAILING, alias, f"repo {name}", f"{path} does not exist",
                     "fix its path in .runwright/config.toml")
    return Check(OK, alias, f"repo {name}", str(path))


def _trusts(ports, alias: str, path: Path, settings: dict) -> list[Check]:
    """One check per agent tool of the roles and per repository; a missing folder is already said by the repo check."""
    needed = tool_trust.required({**settings, "project_dir": str(path)})
    return [_trust(alias, cli, repo, folder, ports.sessions.trusts(cli, folder))
            for cli, repo, folder in needed if Path(folder).is_dir()]


def _trust(alias: str, cli: str, repo: str, folder: str, status: str) -> Check:
    name = f"trust {cli} {repo}"
    if status == tool_trust.UNTRUSTED:
        return Check(FAILING, alias, name, f"{cli} does not trust {folder} yet", f"runwright trust --project {alias}")
    if status == tool_trust.TRUSTED:
        return Check(OK, alias, name, f"trusted ({folder})")
    return Check(OK, alias, name, f"unknown (Runwright cannot read {cli}'s trust)")


def _queue_fields(ports, alias: str, path: Path, settings: dict) -> list[Check]:
    found = ports.code_host.issue_field_options(settings["project"])
    expected = {**FIELD_VALUES, "status": _status_values(settings)}
    # without the queue's field, the monitor never sees a ready issue
    checks = [_queue_field(alias, name, found.get(name), expected[key], FAILING if key == "status" else WARNING)
              for key, name in field_names(settings).items()]
    return checks + _director_status_checks(alias, path, settings, found.get(field_names(settings)["status"]))


def _director_status_checks(alias: str, path: Path, settings: dict, options: list | None) -> list[Check]:
    """A director's status the field does not offer: nothing breaks, but the director cannot set it."""
    if options is None:  # the field is missing: `_queue_field` already said so
        return []
    settings = {**settings, "project_dir": str(path)}
    lacking = [status for status in director_statuses(settings, capacity.layers_of(settings, None))
               if status not in _status_values(settings) and status not in options]
    field = field_names(settings)["status"]
    return [Check(WARNING, alias, "director statuses",
                  f"status '{status}' is in [queue] director but not an option of the field '{field}': "
                  "add it in the field's settings") for status in lacking]


def _status_values(settings: dict) -> list[str]:
    queue = queue_settings(settings)
    keys = ("proposed", "qualified", "ready", "in_progress", "to_approve", "approved", "blocked")
    return [queue[key] for key in keys if queue[key]]


def _issue_types(ports, alias: str, settings: dict) -> list[Check]:
    """A type the repo lacks breaks nothing until someone files it: a warning."""
    found = ports.code_host.issue_types(settings["project"])
    lacking = [name for name in (*filing.TYPES, launch.MISSION_TYPE) if name not in found]
    if lacking:
        return [Check(WARNING, alias, "issue types", f"lacks {', '.join(lacking)}", INIT_PROJECT)]
    return [Check(OK, alias, "issue types", "present")]


def _queue_field(alias: str, name: str, options: list | None, values: list, if_wrong: str) -> Check:
    if options is None:
        return Check(if_wrong, alias, f"queue field {name}", "missing", INIT_PROJECT)
    lacking = [value for value in values if value not in options]
    if lacking:
        return Check(if_wrong, alias, f"queue field {name}", f"lacks {', '.join(lacking)}",
                     "add the option(s) in the owner's issue field settings on GitHub")
    return Check(OK, alias, f"queue field {name}", "present")


def _ci_secrets(ports, alias: str, project_dir: Path, repo: dict, settings: dict) -> list[Check]:
    name, path = f"ci secrets {repo['name']}", project_dir / (repo.get("path") or "")
    if not repo.get("path") or not path.is_dir():
        return []  # already said by the repo check
    used = _secrets_used(path)
    if not used:
        return [Check(OK, alias, name, "no secret used")]
    project = repo.get("project") or settings["project"]
    known = {secret.upper() for secret in ports.code_host.secret_names(project)}  # GitHub ignores case
    missing = [secret for secret in used if secret.upper() not in known]
    if not missing:
        return [Check(OK, alias, name, f"{len(used)} secret(s) present")]
    return [Check(WARNING, alias, name,
                  f"{secret} not among the repo's secrets (organization and environment secrets are not seen)",
                  f"gh secret set {secret} -R {project}") for secret in missing]


def _secrets_used(repo_path: Path) -> list[str]:
    """The `secrets.NAME` the repo's GitHub workflows read, except the token GitHub provides."""
    folder = repo_path / ".github" / "workflows"
    names = set()
    for file in [*folder.glob("*.yml"), *folder.glob("*.yaml")]:
        names.update(SECRET_REFERENCE.findall(file.read_text(errors="replace")))
    return sorted(names - {"GITHUB_TOKEN"})
