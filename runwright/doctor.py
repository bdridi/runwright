"""`runwright doctor` : le contrôle de santé, en lecture seule, de la machine et de chaque projet inscrit.

Une panne d'infrastructure (boîte clôturée, secret de CI absent, registre périmé, terminal mort) se voit ici avant
qu'un run ne tombe dessus. Rien n'est réparé, acquitté ni consommé : une ligne par contrôle, avec quoi faire.
"""

import re
import subprocess
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from runwright import actions, branches, capacity, instructions, machine, monitor, philosophy, routing, triggers, upgrade
from runwright import workflow as workflows
from runwright.config import FIELD_VALUES, director_statuses, field_names, load_config, queue_settings, runwright_home

MACHINE = "machine"
OK, WARNING, FAILING = "ok", "warning", "failing"
TOOLS = ("git", "python3", "gh", "claude", "orca")
MINIMUM_PYTHON = (3, 15)
SECRET_REFERENCE = re.compile(r"secrets\.([A-Za-z_][A-Za-z0-9_]*)")
INIT_PROJECT = "/runwright:init-project"


class UnknownProject(ValueError):
    """Un `--project` que le registre n'inscrit pas ; le message est affiché tel quel, en anglais."""


@dataclass
class Check:
    status: str  # ok | warning | failing
    scope: str  # machine, ou l'alias du projet
    name: str
    detail: str
    fix: str = ""


def _probe(args: list[str]) -> tuple[int, str]:
    """Lance un outil et rend son code de sortie et ce qu'il a écrit."""
    try:
        done = subprocess.run(args, capture_output=True, text=True)
    except FileNotFoundError:
        return 127, "not on PATH"
    return done.returncode, done.stdout or done.stderr


def doctor(ports, config: dict, project: str | None = None, probe=_probe) -> list[Check]:
    """Les contrôles de la machine, puis ceux de chaque projet inscrit (ou du seul `project`)."""
    projects = _selected(config.get("projects") or {}, project)
    checks = _machine_checks(ports, probe) + _guarded(MACHINE, "roles", _machine_roles)
    checks += _guarded(MACHINE, "philosophy", partial(_philosophy, MACHINE, None))
    if workflows.machine_dir().is_dir():  # sans dossier, rien à dire (et rien n'est créé)
        checks += _guarded(MACHINE, "workflows", _machine_workflows)
    for alias, entry in projects.items():
        checks += _guarded(alias, "registry", partial(_project_checks, ports, alias, entry))
    return checks


def format_report(checks: list[Check]) -> list[str]:
    """Une ligne par contrôle, puis le décompte ; en anglais."""
    counts = {status: sum(check.status == status for check in checks) for status in (OK, WARNING, FAILING)}
    summary = f"doctor: {counts[OK]} ok, {counts[WARNING]} warning(s), {counts[FAILING]} failing"
    return [_line(check) for check in checks] + [summary]


def has_failure(checks: list[Check]) -> bool:
    """Vrai dès qu'un contrôle est en échec : `runwright doctor` sort alors en 1."""
    return any(check.status == FAILING for check in checks)


def _selected(projects: dict, project: str | None) -> dict:
    """Les entrées du registre à contrôler : toutes, ou celle que `project` nomme (alias ou owner/repo)."""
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
    """Les contrôles de `run` ; ce qu'il lève devient un échec, et n'arrête pas les contrôles suivants."""
    try:
        found = run()
    except Exception as error:
        return [Check(FAILING, scope, name, _reason(error))]
    return found if isinstance(found, list) else [found]


def _read_from_code_host(scope: str, name: str, run) -> list[Check]:
    """Comme `_guarded`, mais une lecture du codeHost qui échoue ne prouve aucune panne : un simple avertissement."""
    try:
        return run()
    except Exception as error:
        return [Check(WARNING, scope, name, f"could not check: {_reason(error)}")]


def _reason(error: Exception) -> str:
    return str(error) or type(error).__name__


# ---------- la machine ----------

def _machine_checks(ports, probe) -> list[Check]:
    checks = [check for tool in TOOLS for check in _guarded(MACHINE, f"tool {tool}", partial(_tool, tool, probe))]
    for name, run in (("gh auth", partial(_gh_auth, probe)), ("home", _home), ("launcher", _launcher),
                      ("version", _version)):
        checks += _guarded(MACHINE, name, run)
    for name in (routing.FIRST_MATE, monitor.AGENT_NAME, machine.DASHBOARD):
        checks += _guarded(MACHINE, f"terminal {name}", partial(_terminal, ports, name))
    return checks + _guarded(MACHINE, "agents", partial(_agent_checks, ports))


def _agent_checks(ports) -> list[Check]:
    """La boîte du first-mate et de chaque captain inscrit `running`, puis le terminal de chaque captain."""
    checks = []
    for address in routing.judging_agents(ports.store):
        checks += _guarded(MACHINE, f"mailbox {address}", partial(_mailbox, ports, address))
    for mission in routing.missions_with_a_running_captain(ports.store):
        checks += _guarded(MACHINE, f"captain {mission['milestone']}", partial(_captain, ports, mission))
    return checks


def _tool(tool: str, probe) -> Check:
    code, output = probe([tool, "--version"])
    first = _first_line(output)
    status = OK if code == 0 else FAILING
    if status == OK and tool == "python3" and _python_version(first) < MINIMUM_PYTHON:
        return Check(FAILING, MACHINE, f"tool {tool}", f"{first}: Python 3.15 or later is required")
    return Check(status, MACHINE, f"tool {tool}", first)


def _python_version(line: str) -> tuple[int, ...]:
    found = re.search(r"(\d+)\.(\d+)", line)
    return (int(found[1]), int(found[2])) if found else (0, 0)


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


def _mailbox(ports, address: str) -> Check:
    ports.orchestrator.check(address)  # lecture seule : ni attente ni accusé
    stuck, error = ports.orchestrator.unread_acked(address)
    if stuck:
        cause = f" (last error: {error})" if error else ""
        return Check(WARNING, MACHINE, f"mailbox {address}", f"{stuck} acked message(s) still unread in Orca{cause}",
                     "new mail is still delivered; check the box terminal's binding to its Run "
                     "(`orca orchestration run-use`)")
    return Check(OK, MACHINE, f"mailbox {address}", "readable")


def _captain(ports, mission: dict) -> Check:
    name = f"captain {mission['milestone']}"
    terminal = machine.living_terminal(ports, mission["captain"])
    if terminal is None:
        return Check(FAILING, MACHINE, name, "terminal not alive",
                     "ask the first-mate to restart the captain, or `runwright upgrade --restart-sessions`")
    return Check(OK, MACHINE, name, f"alive ({terminal})")


def _machine_roles() -> list[Check]:
    return _role_files(MACHINE, runwright_home() / "roles", load_config(None))


# ---------- les fichiers de rôle d'une couche ----------

def _role_files(scope: str, folder: Path, settings: dict) -> list[Check]:
    """Les noms des fichiers de rôle et les titres des overrides, jamais leur prose."""
    problems = instructions.layer_problems(folder, instructions.role_and_agent_skills(settings))
    found = [Check(WARNING, scope, "roles", detail, fix) for detail, fix in problems]
    count = len(list(folder.glob("*.md")))
    return found or [Check(OK, scope, "roles", f"{count} role file(s)" if count else "no role file")]


# ---------- la philosophie d'une couche ----------

def _philosophy(scope: str, project_dir: str | None, repos: list[dict] = ()) -> list[Check]:
    """La structure de la philosophie de la machine, ou d'un projet, jamais sa prose ; pour un projet, aussi les sets
    que ses `AGENTS.md` nomment sans que sa config les liste."""
    problems = [*philosophy.layer_problems(project_dir), *_unlisted_sets(project_dir, repos)]
    found = [Check(WARNING, scope, "philosophy", detail, fix) for detail, fix in problems]
    return found or [Check(OK, scope, "philosophy", philosophy.layer_summary(project_dir))]


def _unlisted_sets(project_dir: str | None, repos: list[dict]) -> list[tuple[str, str]]:
    if not repos:
        return []
    return [(f"AGENTS.md names '{name}' but [philosophy] sets lacks it",
             f'add "{name}" to [philosophy] sets in .runwright/config.toml')
            for name in philosophy.unlisted_sets(project_dir, repos)]


# ---------- un projet ----------

def _project_checks(ports, alias: str, entry: dict) -> list[Check]:
    """Le registre d'abord, puis la config : sans l'un ou l'autre, les autres contrôles du projet sont sautés."""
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
    checks += _guarded(alias, "philosophy", partial(_philosophy, alias, str(path), settings["repos"]))
    for repo in settings["repos"]:
        checks += _guarded(alias, f"repo {repo.get('name')}", partial(_repo, alias, path, repo))
    checks += _read_from_code_host(alias, f"queue field {queue_settings(settings)['field']}",
                                   partial(_queue_fields, ports, alias, path, settings))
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
    """Les couloirs du projet ; les ordres d'une mission sont vérifiés à `mission start`, pas ici."""
    settings = {**settings, "project_dir": str(path)}
    layers = capacity.layers_of(settings, None)
    found = [Check(FAILING, alias, "capacity", error, "fix .runwright/config.toml")
             for error in capacity.errors(settings, layers)]
    found += [Check(WARNING, alias, "capacity", warning, _lower_lanes(warning))
              for warning in capacity.warnings(settings, layers)]
    return found or [Check(OK, alias, "capacity", _lanes_of_each_family(settings, layers))]


def _triggers(alias: str, path: Path, settings: dict) -> list[Check]:
    """La table `[triggers]` de chaque couche, et ce qui reste de `[launch.by_type]` ou `[launch.by_size]`."""
    settings = {**settings, "project_dir": str(path)}
    found = [Check(FAILING, alias, "triggers", error, "fix .runwright/config.toml")
             for error in triggers.errors(settings, capacity.layers_of(settings, None))]
    return found or [Check(OK, alias, "triggers", f"{len(settings.get('triggers') or {})} cells")]


def _branches(alias: str, path: Path, settings: dict) -> list[Check]:
    """La table `[branches]` : chaque préfixe doit pouvoir commencer un nom de branche."""
    settings = {**settings, "project_dir": str(path)}
    found = [Check(FAILING, alias, "branches", error, "fix [branches] in that layer's config")
             for error in branches.errors(settings)]
    return found or [Check(OK, alias, "branches", f"{len(settings.get('branches') or {})} prefixes")]


def _lower_lanes(warning: str) -> str:
    key = warning.split()[0]  # `capacity.<famille>.lanes`, en tête du message
    return f"lower {key} or raise machine_lanes in ~/.runwright/config.toml"


def _lanes_of_each_family(settings: dict, layers: list) -> str:
    found = [capacity.lanes_of(settings, layers, family) for family in capacity.FAMILIES]
    return ", ".join(f"{each.family} {each.lanes}/{each.machine_lanes}" for each in found)


def _workflows(alias: str, path: Path, settings: dict) -> Check:
    """Les workflows du projet seul : ceux du plugin et de la machine sont contrôlés dans la section de la machine."""
    own = [file for file in workflows.layered(str(path)) if file.layer == "project"]
    return _workflow_files(alias, own, settings, "no project workflow", lambda file, error: f"fix {file.path}")


def _machine_workflows() -> Check:
    """Les workflows de la machine, contrôlés avec les blocs du plugin et de ceux de la machine seulement."""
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


def _queue_fields(ports, alias: str, path: Path, settings: dict) -> list[Check]:
    found = ports.code_host.issue_field_options(settings["project"])
    expected = {**FIELD_VALUES, "status": _status_values(settings)}
    # sans le champ de la file, le monitor ne voit jamais une issue prête
    checks = [_queue_field(alias, name, found.get(name), expected[key], FAILING if key == "status" else WARNING)
              for key, name in field_names(settings).items()]
    return checks + _director_status_checks(alias, path, settings, found.get(field_names(settings)["status"]))


def _director_status_checks(alias: str, path: Path, settings: dict, options: list | None) -> list[Check]:
    """Un statut du director que le champ n'offre pas : rien ne casse, mais le director ne peut pas le poser."""
    if options is None:  # le champ manque : `_queue_field` l'a déjà dit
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
        return []  # déjà dit par le contrôle du repo
    used = _secrets_used(path)
    if not used:
        return [Check(OK, alias, name, "no secret used")]
    project = repo.get("project") or settings["project"]
    known = {secret.upper() for secret in ports.code_host.secret_names(project)}  # GitHub ignore la casse
    missing = [secret for secret in used if secret.upper() not in known]
    if not missing:
        return [Check(OK, alias, name, f"{len(used)} secret(s) present")]
    return [Check(WARNING, alias, name,
                  f"{secret} not among the repo's secrets (organization and environment secrets are not seen)",
                  f"gh secret set {secret} -R {project}") for secret in missing]


def _secrets_used(repo_path: Path) -> list[str]:
    """Les `secrets.NOM` que lisent les workflows GitHub du repo, hors le jeton fourni par GitHub."""
    folder = repo_path / ".github" / "workflows"
    names = set()
    for file in [*folder.glob("*.yml"), *folder.glob("*.yaml")]:
        names.update(SECRET_REFERENCE.findall(file.read_text(errors="replace")))
    return sorted(names - {"GITHUB_TOKEN"})
