"""The subcommands of `bin/runwright` (docs/architecture.md §8): each assembles the ports and tells its story."""

import argparse
import json
import os
import sys
import time
import tomllib
import uuid
from dataclasses import asdict, replace
from pathlib import Path

from runwright import (actions, backlog, bridge, building, capacity, choices, commands as director_commands, config_file, defects, dock as docking, feedback as feedbacks, finish, folder_trust, launch as launching, machine,
                       publish as publishing, quota, rework, doctor as doctoring, doctor_report, effective, filing,
                       drafts as issue_drafts, instructions, journal, named, routing, scope, shipyard, upgrade as upgrading, workflow as workflows,
                       specs, terminal_window, waiting_snapshot, workspace as workspaces)
from runwright.adapters.fake_code_host import FakeCodeHost
from runwright.adapters.fake_mail import FakeMail
from runwright.adapters.fake_sessions import FakeSessions
from runwright.adapters.fake_worktrees import FakeWorktrees
from runwright.adapters.git_worktrees import GitWorktrees
from runwright.adapters.github import GitHub
from runwright.adapters.sqlite_mail import SqliteMail
from runwright.adapters.sqlite_store import SqliteStore, default_path, existing_path
from runwright.adapters.tmux import Tmux
from runwright.config import (captain_never, dock_file, github_repo, load_config, merge, project_config, project_name, registered_dir, registry_aliases,
                              release_notes, runwright_home)
from runwright.engine import FINAL, Ports, Run, RunState
from runwright.launch import LaunchRefused
from runwright.messages import Remedy
from runwright.ports.sessions import MACHINE_GROUP, SessionsUnavailable
from runwright.roles import load_roles


class CommandError(Exception):
    """A command that cannot succeed; the message is displayed as it is, in English."""


ASK_WAIT_SECONDS = 540  # one `runwright ask`: under the 10 minutes a worker's shell tool allows a command
REFUSALS = (LaunchRefused, upgrading.UpgradeRefused, defects.DefectRefused, docking.DockRefused,
            SessionsUnavailable)


# ---------- the assembly ----------

def wire(project_dir: str, store_path=default_path) -> tuple[Ports, dict]:
    """Assemble the real adapters (or the fakes with `RUNWRIGHT_FAKE=1`) and the project's config."""
    config = load_config(project_dir)
    config["project_dir"] = os.path.abspath(project_dir)
    if os.environ.get("RUNWRIGHT_FAKE"):
        store = SqliteStore(os.environ.get("RUNWRIGHT_DB") or ":memory:")
        mail = FakeMail()
        return Ports(FakeCodeHost(), mail, FakeWorktrees(), FakeSessions(mail), store, config), config
    mail = SqliteMail(str(runwright_home() / "mail.db"), ask_timeout=ASK_WAIT_SECONDS)
    worktrees = GitWorktrees(runwright_home() / "worktrees")
    sessions = Tmux(prompts=runwright_home() / "sessions", permission_mode=_worker_mode(config))
    return Ports(GitHub(), mail, worktrees, sessions, SqliteStore(store_path()), config), config


def _worker_mode(config: dict) -> str:
    return config.get("workers", {}).get("permission_mode", "")


def wire_read_only(project_dir: str) -> tuple[Ports, dict]:
    """Like `wire`, creating nothing on the machine: a missing database is read empty, in memory."""
    return wire(project_dir, store_path=existing_path)


def main(argv: list[str] | None = None, wiring=None) -> int:
    """Read the command line, play the subcommand, return the exit code."""
    args = _parser().parse_args(argv)
    args.project_dir = _project_dir(args)
    if getattr(args, "project", None):
        args.project = github_repo(args.project, load_config(None))  # the handlers and the adapters know owner/repo
    try:
        return args.handler(args, wiring or args.wiring)
    except (*REFUSALS, CommandError, workflows.WorkflowError) as error:
        refused = isinstance(error, REFUSALS)
        print(f"refused: {error}" if refused else f"error: {error}", file=sys.stderr)
        return 1


def _project_dir(args) -> str:
    """The project's folder: `--project-dir` if given, else the one the machine registry records for `--project`,
    else the current folder. The first-mate lives in `~/.runwright/` and serves every registered project."""
    project = getattr(args, "project", None)
    if args.project_dir or not project:
        return args.project_dir or os.getcwd()
    return registered_dir(project, load_config(None)) or os.getcwd()


# ---------- the subcommands ----------

def _refuse_from_a_worker() -> None:
    """A run is launched or resumed by the director, the first-mate or a captain, never by a role inside a run."""
    worker = os.environ.get("RUNWRIGHT_WORKER")
    if worker:
        raise LaunchRefused(f"a worker ({worker}) never launches nor resumes a run: the director, the first-mate or "
                            f"a captain does")


def _director_present() -> bool:
    """Agents carry `RUNWRIGHT_CALLER` (first-mate, captains) or `RUNWRIGHT_WORKER`: neither is the director's own
    session."""
    return not (os.environ.get("RUNWRIGHT_CALLER") or os.environ.get("RUNWRIGHT_WORKER"))


def _launch(args, wiring) -> int:
    _refuse_from_a_worker()
    ports, config = wiring(args.project_dir)
    first, *others = args.issue or [None]
    run_id = launching.launch(ports, config, args.workflow, args.project, first, args.request, args.trust,
                              args.caller, _gate_options(args.gate), more_issues=tuple(others))
    print(f"Launched run {run_id}. Follow it with `runwright status --project {args.project}`.")
    for warning in launching.unread_warnings(ports.store, run_id):
        print(warning)
    return 0


def _next(args, wiring) -> int:
    _refuse_from_a_worker()
    ports, config = wiring(args.project_dir)
    lines = building.start_next(ports, config, args.project, args.issue, args.caller)
    print("\n".join(lines) if lines else f"Nothing waiting in {args.project}.")
    return 0


def _rework(args, wiring) -> int:
    ports, config = wiring(args.project_dir)
    if not args.anyway:
        _refuse_while_spiked(ports, args.project, args.issue)
    refused = defects.set_state(ports, project_config(args.project, config), args.project, args.issue, "rework")
    if refused:
        raise CommandError(f"#{args.issue} is not set to rework{refused}")
    print(f"#{args.issue} set to rework: the monitor starts its last workflow again")
    return 0


def _refuse_while_spiked(ports, project: str, number: int) -> None:
    spikes = rework.running_spikes(ports, project, number)
    if spikes:
        questions = [f"#{spike} is still running on #{number}: rework now, without its result?" for spike in spikes]
        raise CommandError("\n".join([*questions, "(--anyway to rework all the same)"]))


def _file_issue(args, wiring) -> int:
    ports, config = wiring(args.project_dir)
    home = (config.get("defects") or {}).get("home")
    project = args.project or home
    if not project:
        raise CommandError("pass --project <owner/repo>, or --runwright with [defects] home in the config")
    if home and project.casefold() == home.casefold():  # GitHub ignores the case of a repo's name
        defects.check_may_write(ports, home)
    file = _file_defect if args.observation_file else _file_plain
    print(file(ports, config, project, args))
    return 0


def _file_defect(ports, config: dict, project: str, args) -> str:
    _refuse_options(args, ("body", "body_file", "status", "size", "milestone", "label"), "a defect (--observation-file)")
    if not args.recommendation_file:
        raise CommandError("a defect needs --recommendation-file")
    defect = defects.Defect(project=project, type=args.type, title=args.title,
                            observation=_read_text(args.observation_file), recommendation=_read_text(args.recommendation_file),
                            run=args.run, signature=args.signature, trust=args.trust, repos=args.repos or [],
                            caller=args.caller)
    return defects.file_issue(ports, config, defect, release_notes())


def _file_plain(ports, config: dict, project: str, args) -> str:
    _refuse_options(args, ("recommendation_file", "run", "signature", "repos"), "a plain issue (no --observation-file)")
    plain = filing.Plain(project=project, type=args.type, title=args.title,
                         body=_read_text(args.body_file) if args.body_file else args.body or "",
                         state=args.status, size=args.size, milestone=args.milestone, trust=args.trust,
                         caller=args.caller, labels=args.label)
    return filing.file_plain(ports, config, plain)


def _refuse_options(args, names: tuple, what: str) -> None:
    given = [f"--{name.replace('_', '-')}" for name in names if getattr(args, name)]
    if given:
        raise CommandError(f"{what} does not take {', '.join(given)}")


def _feedback(args, wiring) -> int:
    ports, config = wiring(args.project_dir)
    written = feedbacks.Feedback(kind=args.kind, title=args.title, seen=_read_text(args.seen_file),
                                 expected=_read_text(args.expected_file),
                                 reproduce=_read_text(args.reproduce_file) if args.reproduce_file else "",
                                 run=args.run, confirm=args.confirm)
    print(feedbacks.send_feedback(ports, config, written))
    return 0


def _migrate_fields(args, wiring) -> int:
    ports, config = wiring(args.project_dir)
    for line in building.migrate_fields(ports, config, args.project, args.status_from, args.mode_from):
        print(line)
    return 0


def _workspace(args, wiring) -> int:
    ports, config = wiring(args.project_dir)
    try:
        state = workspaces.open_workspace(ports, config, " ".join(args.subject))
    except workspaces.WorkspaceError as error:
        raise CommandError(str(error)) from error
    slot = state.context["repos"][scope.home_repo(config["repos"])["name"]]
    print(f"Workspace {state.id} on branch {slot['branch']}.\nWorktree: {slot['worktree']}\n"
          f"{specs.line(specs.root(config))}\n"
          f"Write them there (one commit per feature, never push), then `runwright publish {state.id} --drafts <file>`.")
    return 0


def _publish(args, wiring) -> int:
    ports, config = wiring(args.project_dir)
    drafts = _read_json(args.drafts)
    try:
        published = publishing.publish(ports, config, args.run_id, drafts["drafts"] if isinstance(drafts, dict) else drafts,
                                     args.publish_as, args.trust, _director_present())
    except publishing.PublishError as error:
        raise CommandError(str(error)) from error
    print(f"Run {args.run_id} done. Published {len(published)} issue(s):")
    for key, number in published.items():
        print(f"  #{number}  ({key})")
    return 0


def _run(args, wiring) -> int:
    ports, config, state = _wire_for_run(args, wiring)
    if state.status == "failed":
        launching.revive(ports, state)
        print(f"Run {state.id} resumed at node {state.node}.")
    elif state.status in FINAL:
        print(f"Run {state.id} is already {state.status}.")
        return 0
    launching.stop_lost_workers(ports, state)
    _note_process(ports, state)
    status = _play(ports, config, state)
    print(f"Run {state.id} finished: {status}.", flush=True)
    if status == "done":
        _tear_down(ports, state)
    return 0 if status in ("done", "parked") else 1


def _resume(args, wiring) -> int:
    _refuse_from_a_worker()
    ports, config, _ = _wire_for_run(args, wiring)
    run_id = launching.resume(ports, config, args.run_id, args.instruction)
    print(f"Resumed run {run_id} in a new terminal. Follow it with `runwright status`.")
    return 0


def _abandon(args, wiring) -> int:
    ports, _, _ = _wire_for_run(args, wiring)
    print("\n".join(launching.abandon(ports, args.run_id, args.caller)))
    return 0


def _dock(args, wiring) -> int:
    ports, _ = wiring(args.project_dir)
    print("\n".join(docking.dock(ports, args.caller, args.park_gated)))
    return 0


def _sail(args, wiring) -> int:
    ports, config = wiring(args.project_dir)
    print("\n".join(docking.sail(ports, config, args.caller)))
    return 0


def _setup(args, wiring) -> int:
    ports, config = wiring(args.project_dir)
    terminal, open_bridge = _bridge_of_setup(args.terminal, config)
    done: list[str] = []
    try:
        machine.setup(ports, config, report=done, terminal=terminal)
    finally:  # without tmux, no session opens: what was done before is said all the same
        print("\n".join(done), flush=True)
    if open_bridge:
        print(open_bridge())
    _append_doctor(ports, config)
    return 0


def _bridge_of_setup(named: str | None, config: dict) -> tuple:
    """The terminal application to write in the machine's file, when it has just been chosen, and what opens the bridge
    at the end of the setup. The director is asked once: the first time, on a machine with a screen."""
    if os.environ.get("RUNWRIGHT_FAKE"):
        return None, None
    windows = terminal_window.this_machine()
    if named is not None:
        chosen = _known_terminal(named, windows)
    elif config_file.is_set(runwright_home() / "config.toml", "bridge", "terminal") or not windows.has_display():
        return None, lambda: _open_bridge(config, windows)
    else:
        chosen = _ask_terminal(windows.installed()) if sys.stdin.isatty() else None
    if chosen is None:
        return None, lambda: ("bridge terminal: not chosen yet; Runwright can open "
                              f"{', '.join(windows.installed())} here: run `runwright setup --terminal <name>`")
    return chosen, lambda: _open_bridge(merge(config, {"bridge": {"terminal": chosen}}), windows)


def _known_terminal(name: str, windows: terminal_window.TerminalWindows) -> str:
    known = windows.spelled(name)
    if known is None:
        raise CommandError(f"{windows.cannot_open(name)}; nothing was set up")
    return known


def _ask_terminal(names: list[str]) -> str | None:
    """The director's choice by its number or its name, Enter for the first; None when they leave the question (Ctrl-D)."""
    print("Which terminal application should Runwright open the bridge in?")
    for number, name in enumerate(names, 1):
        print(f"  {number}. {name}")
    answers = {"": names[0]} | {name.lower(): name for name in names} | {str(at): name for at, name in enumerate(names, 1)}
    while True:
        try:
            answer = input(f"Its number (Enter: 1, {names[0]}): ").strip().lower()
        except EOFError:
            print()
            return None
        except KeyboardInterrupt:
            print()
            raise CommandError("interrupted; nothing was set up") from None
        except UnicodeDecodeError:  # a key of another encoding: no answer
            answer = None
        if answer in answers:
            return answers[answer]
        print(f"Type a number from 1 to {len(names)}.")


def _open_bridge(config: dict, windows: terminal_window.TerminalWindows, restart: bool = False) -> str:
    """The last line of a setup or of an upgrade, whose report is printed before: the application may never answer. A
    bridge that cannot open fails neither."""
    try:
        return bridge.open_in_window(config, windows, restart=restart, say=_say).message
    except SessionsUnavailable as error:
        return f"bridge: not opened: {error}"


def _say(line: str) -> None:
    print(line, flush=True)


def _upgrade(args, wiring) -> int:
    ports, config = wiring(args.project_dir)
    print("\n".join(upgrading.upgrade(ports, config, restart_sessions=args.restart_sessions)), flush=True)
    if not os.environ.get("RUNWRIGHT_FAKE"):
        print(_open_bridge(config, terminal_window.this_machine(), restart=True))
    _append_doctor(ports, config)
    return 0


def _attach(args, wiring) -> int:
    ports, config = wiring(args.project_dir)
    return ports.sessions.attach(project_name(args.project, config) if args.project else MACHINE_GROUP)


def _bridge(args, wiring) -> int:
    _refuse_a_bridge_without_tmux()
    if not args.open:
        return bridge.open_bridge()
    opened = bridge.open_in_window(load_config(None), terminal_window.this_machine(), say=_say)
    print(opened.message)
    return 1 if opened.failed else 0


def _sidebar(args, wiring) -> int:
    _refuse_a_bridge_without_tmux()
    from runwright import sidebar  # here only: it needs curses, which the other commands do without
    ports, _ = wiring(str(runwright_home()))  # the machine's: the bridge opens from any folder
    return sidebar.main(args.right_pane, ports)


def _refuse_a_bridge_without_tmux() -> None:
    if os.environ.get("RUNWRIGHT_FAKE"):
        raise CommandError("the bridge needs the real tmux")


def _trust(args, wiring) -> int:
    ports, config = wiring(args.project_dir)
    if args.project and args.project != config.get("project") and not registered_dir(args.project, config):
        raise CommandError(f"unknown project {args.project}: register it in ~/.runwright/config.toml first")
    if not config.get("project"):
        raise CommandError(f"no .runwright/config.toml in {args.project_dir}: run /runwright:init-project first")
    for line in folder_trust.give(ports, config):
        print(line, flush=True)  # the director reads where to answer while the command waits
    return 0


def _append_doctor(ports: Ports, config: dict) -> None:
    """The doctor's report after that of setup or upgrade: it informs, it never blocks."""
    print()
    checks = doctoring.doctor(ports, config)
    _print_doctor(checks)
    doctor_report.write(checks)


def _print_doctor(checks: list) -> None:
    print("\n".join(doctoring.format_report(checks)))


def _doctor(args, wiring) -> int:
    # runwright's folder, not a project's: a broken project config is a check, not a failure
    ports, config = wiring(str(runwright_home()))
    try:
        checks = doctoring.doctor(ports, config, args.project)
    except doctoring.UnknownProject as error:
        raise CommandError(str(error)) from error
    _print_doctor(checks)
    if args.project is None:  # checking a single project would erase the checks of the machine and the others
        doctor_report.write(checks)
    return 1 if doctoring.has_failure(checks) else 0


def _report(args, wiring) -> int:
    ports, _ = wiring(args.project_dir)
    _require_run(ports, args.run)
    body = {"result": args.result, "summary": args.summary, **_unit_of(args)}
    if args.data_file:
        body["data"] = _checked_data(ports, args, _read_json(args.data_file))
    ports.mail.send(f"run:{args.run}", "report", body, _worker_identity())
    print(f"Report {args.result!r} sent to run {args.run}.")
    return 0


def _checked_data(ports: Ports, args, data):
    """The data of a report as it is sent: the choices and holds of a building run are checked first."""
    run = ports.store.load_run(args.run)
    if run["family"] != "building" or not isinstance(data, dict) or not {"choices", "holds"} & data.keys():
        return data
    try:
        return choices.checked(data, run, ports.store.events(args.run), args.unit, _worker_identity())
    except choices.ChoiceError as error:
        raise CommandError(str(error)) from error


def _ask(args, wiring) -> int:
    ports, config = wiring(args.project_dir)
    _require_run(ports, args.run)
    if args.to != "owner" and args.to not in config.get("roles", {}):
        raise CommandError(f"unknown addressee {args.to!r}: use `owner` or one of {', '.join(config.get('roles', {}))}")
    body = {"to": args.to, "question": args.question, "ask_id": uuid.uuid4().hex[:8], **_unit_of(args)}
    answer = ports.mail.ask(f"run:{args.run}", body, _worker_identity())
    if answer is None:
        print(f"No answer yet: question {body['ask_id']} (sent to {args.to}) is pending. "
              "Run the same command again to keep waiting: do not guess, do not reword it, do not report blocked.")
        return 1
    print(answer)
    return 0


def _progress(args, wiring) -> int:
    ports, _ = wiring(args.project_dir)
    _require_run(ports, args.run)
    body = {"fact": "worker.progress", "text": args.text, **_unit_of(args)}
    ports.mail.send(f"run:{args.run}", "fact", body, _worker_identity())
    print(f"Progress noted on run {args.run}.")
    return 0


def _remedy(args, wiring) -> int:
    ports, _ = wiring(args.project_dir)
    _require_run(ports, args.run)
    body = _remedy_body(args)
    try:
        Remedy.from_body(body)
    except ValueError as error:
        raise CommandError(str(error)) from error
    ports.mail.send(f"run:{args.run}", "remedy", body, args.caller)
    print(f"Remedy {args.remedy!r} sent to run {args.run}.")
    return 0


def _config(args, wiring) -> int:
    if args.complete:
        return _complete_config(args)
    if args.machine:
        raise CommandError("--machine goes with --complete")
    if args.attach_example:
        return _attach_example(args)
    if args.issue is not None and not args.project:
        raise CommandError("--issue needs --project")
    ports, config = wiring(args.project_dir)
    _print_effective_config(ports, config, args)
    if args.issue is not None:
        _print_launch_view(ports, config, args)
    return 0


def _complete_config(args) -> int:
    """Writes, and only comments: no database nor port."""
    if args.issue is not None:
        raise CommandError("--issue goes with --effective")
    if args.machine:
        print(config_file.complete(runwright_home() / "config.toml", "machine"))
        return 0
    folder = _project_layer(args.project_dir)
    if not folder:
        folder = os.path.abspath(args.project_dir)
        raise CommandError(f"no .runwright/config.toml in {folder}: run /runwright:init-project first")
    path = Path(folder) / ".runwright" / "config.toml"
    try:
        print(config_file.complete(path, "project"))
    except tomllib.TOMLDecodeError as error:
        raise CommandError(f"unreadable {path}: {error}") from error
    return 0


def _attach_example(args) -> int:
    """Writes the machine's file only, on the director's yes to the setup: no database nor port."""
    if args.project or args.issue is not None:
        raise CommandError("--attach-example writes the machine's file: it takes neither --project nor --issue")
    path = runwright_home() / "config.toml"
    _refuse_roles_already_attached(path)
    _refuse_an_unreadable_example()
    try:
        roles = config_file.attach_example(path)
    except (ValueError, OSError) as error:
        raise CommandError(f"nothing attached: {error}") from error
    print(f"{path}: example attached to {', '.join(roles)}")
    return 0


def _refuse_roles_already_attached(path: Path) -> None:
    try:
        attached = config_file.attached_roles(path)
    except ValueError as error:  # not TOML, or not UTF-8
        raise CommandError(f"unreadable {path}: {error}") from error
    if attached:
        raise CommandError(f"nothing attached: {attached[0]} already names a rule or a skill in {path}")


def _refuse_an_unreadable_example() -> None:
    """What the roles would name once the example is attached must be read; what the agents name is not its matter."""
    attached = merge(load_config(None), config_file.example())
    findings = [finding for finding, _ in named.problems(attached, agents=False)]
    if findings:
        raise CommandError(f"nothing attached: the example names what cannot be read: {'; '.join(findings)}")


def _print_effective_config(ports: Ports, config: dict, args) -> None:
    project = args.project or config.get("project") or ""
    mission = ports.store.active_mission(project) if project else None
    folder = os.path.abspath(args.project_dir)
    print(f"Config of {project or os.path.basename(folder)} ({folder})")
    print("\n".join(effective.render(effective.layered(folder, mission))))


def _print_launch_view(ports: Ports, config: dict, args) -> None:
    try:
        print("\n".join(effective.launch_view(ports, config, args.project, args.issue)))
    except effective.LaunchViewError as error:
        for line in error.lines:
            print(line)
        raise CommandError(str(error)) from error


def _instructions(args, wiring) -> int:
    """Reads only files: no database nor port, `wiring` is not used."""
    project_dir = _project_layer(args.project_dir)
    skills = instructions.role_and_agent_skills(load_config(project_dir))
    if args.role not in skills:
        raise CommandError(f"unknown role '{args.role}' (one of: {', '.join(skills)})")
    print(instructions.describe(args.role, skills[args.role], project_dir))
    print(_specs_line({**load_config(project_dir), "project_dir": os.path.abspath(args.project_dir)}))
    if backlog_line := backlog.line(load_config(project_dir)):
        print(backlog_line)
    return 0


def _specs_line(config: dict) -> str:
    """Where the specs go, or why shaping stops: said, never a failure, the agents read the same command."""
    if refusal := specs.refusal(config):
        return f"Specs: shaping stops here: {refusal}"
    return specs.line(specs.root(config))


def _drafts(args, wiring) -> int:
    """Reads only files: no database, no port, no GitHub, `wiring` is not used."""
    project_dir = _project_layer(args.project_dir)
    config = load_config(project_dir) if project_dir else None
    found = _read_drafts(args.drafts)
    try:
        issues = issue_drafts.issues(found, config, args.repo)
    except ValueError as error:
        raise CommandError(str(error)) from error
    labels = _capability_labels(config, project_dir)
    print(json.dumps({"runwright": config is not None, "labels": labels, "issues": issues}, ensure_ascii=False,
                     indent=2))
    return 0


def _capability_labels(config: dict | None, project_dir: str | None) -> list[str]:
    """The labels a shaping of this project creates before its issues; none without a project config."""
    if config is None:
        return []
    home = specs.home_folder({**config, "project_dir": project_dir})
    return backlog.capability_labels(config, home)


def _read_drafts(path: str) -> list[dict]:
    text = _read_text(path)
    try:
        return issue_drafts.read(text)
    except ValueError as error:
        raise CommandError(f"{error} in {path}") from error


def _project_layer(folder: str) -> str | None:
    """The folder if it holds a project's config; neither `~/.runwright/`, where the first-mate lives, nor `~`, whose
    `.runwright/` is the machine's."""
    settings = Path(folder) / ".runwright"
    if not (settings / "config.toml").is_file() or settings.resolve() == runwright_home().resolve():
        return None
    return os.path.abspath(folder)


def _status(args, wiring) -> int:
    ports, config = wiring(args.project_dir)
    print(f"Machine: {docking.describe(ports)}")
    for section in (_live_runs_section(ports, args.project), _escalations_section(ports, args.project),
                    _parked_runs_section(ports, config, args.project), _missions_section(ports, args.project)):
        print(section)
    return 0


def _journal(args, wiring) -> int:
    ports, _ = wiring(args.project_dir)
    run = ports.store.load_run(args.run)
    if run is None and not ports.store.events(args.run):
        raise CommandError(f"unknown run {args.run!r}")
    events = journal.select(ports.store.events(args.run, args.kind), args.node, args.last)
    print("\n".join(journal.render(run, args.run, events, args.full)))
    return 0


def _check(args, wiring) -> int:
    ports, _ = wiring(args.project_dir)
    messages = ports.mail.check(args.caller)
    if not messages:
        print(f"No unread messages for {args.caller}.")
        return 0
    print(f"{len(messages)} unread message(s) for {args.caller}:")
    for message in messages:
        print(_describe_message(message))
        ports.mail.ack(args.caller, message.id)
    return 0


def _tell(args, wiring) -> int:
    ports, _ = wiring(args.project_dir)
    _check_note(ports, args.address, args.text)
    body = {"fact": "note", "subject": args.sender, "detail": {"text": args.text}}
    ports.mail.send(args.address, "fact", body, args.sender)
    print(f"Told {args.address}.")
    return 0


def _mission_start(args, wiring) -> int:
    ports, config = wiring(args.project_dir)
    mission = launching.start_mission(ports, config, args.project, args.issue)
    print(f"Started mission {mission}; its captain is {launching.captain_address(args.project, args.issue)}.")
    return 0


def _mission_report(args, wiring) -> int:
    ports, _ = wiring(args.project_dir)
    text = args.text if args.text is not None else sys.stdin.read()
    if not text.strip():
        raise CommandError("the report is empty: pass --text or pipe it on the standard input")
    mission = launching.mission_report(ports, args.project, args.issue, text)
    print(f"Report of mission {mission} saved.")
    return 0


def _mission_close(args, wiring) -> int:
    ports, _ = wiring(args.project_dir)
    # said and flushed before the captain's terminal closes, which the command may come from
    launching.close_mission(ports, args.project, args.issue,
                            announce=lambda mission: print(f"Mission {mission} closed.", flush=True))
    return 0


def _mission_add(args, wiring) -> int:
    ports, _ = wiring(args.project_dir)
    added = launching.add_to_mission(ports, args.project, args.issue, args.numbers, args.from_milestone)
    for number, error in added:
        print(f"added #{number}" if error is None else f"#{number}: {error}")
    return 1 if any(error for _, error in added) else 0


def _mission_reload(args, wiring) -> int:
    ports, _ = wiring(args.project_dir)
    changed = launching.reload_mission(ports, args.project, args.issue, _caller())
    mission = launching.mission_id(args.project, args.issue)
    print(f"Reloaded the orders of mission {mission}: changed {', '.join(changed)}." if changed
          else f"Orders of mission {mission} unchanged.")
    return 0


def _statusline(args, wiring) -> int:
    """The statusline of runwright's sessions: note the quota, return the line; never raises, always exits with 0."""
    try:
        print(quota.statusline(sys.stdin.read(), quota.default_path()))
    except Exception:  # a statusline must never break a session: no line rather than a traceback
        print("")
    return 0


def _monitor(args, wiring) -> int:
    from runwright import monitor  # written apart: lazy import
    ports, config = wiring(args.project_dir)
    monitor.main(ports, config, keep_going=_monitor_keep_going)
    return 0


def _monitor_keep_going() -> bool:
    """The monitor runs endlessly; tests replace this function to play a single loop."""
    return True


def _dashboard(args, wiring) -> int:
    from runwright.dashboard import server
    config = load_config(args.project_dir)
    SqliteStore(default_path()).close()  # the server reads in `mode=ro`: the database is migrated here, once
    server.serve(default_path(), args.port or config.get("dashboard", {}).get("port", 7800), dock_file(),
                 _dock_commands(args.project_dir, wiring, server.Refused), _lanes_view(args.project_dir, wiring),
                 doctor_report.default_path(), _aliases_view(), _charter_view(),
                 shipyard={"workflows": shipyard.workflows, "workflow": shipyard.workflow, "blocks": shipyard.blocks,
                           "check": shipyard.check,
                           "save": _shipyard_write(shipyard.save, args.project_dir, wiring, server.Refused),
                           "delete": _shipyard_write(shipyard.delete, args.project_dir, wiring, server.Refused),
                           "commands": lambda _project: director_commands.view(_parser())},
                 waiting_path=waiting_snapshot.default_path())
    return 0


def _lanes_view(project_dir: str, wiring):
    """The lanes the dashboard displays. Like the dock buttons, each call assembles its ports (other thread)."""
    def view() -> dict:
        ports, _ = wiring(project_dir)
        try:
            return capacity.view(ports.store, load_config(None))
        finally:
            ports.store.close()

    return view


def _aliases_view():
    """The registry aliases the dashboard displays, read again on each call: a changed registry shows without a
    restart."""
    return lambda: registry_aliases(load_config(None))


def _charter_view():
    """What the captain of each mission never does, read again on each call in its project's config."""
    def never(project: str, orders: dict) -> list[str]:
        config = project_config(project, load_config(None))
        return captain_never(launching.config_of_mission(config, {"orders": orders}), orders)

    return never


def _dock_commands(project_dir: str, wiring, refused: type) -> dict:
    """The dashboard buttons play the same code as `runwright dock` and `sail`. Each call assembles its ports: the
    server answers in another thread, and a SQLite connection does not change thread."""
    def play(command) -> list[str]:
        ports, config = wiring(project_dir)
        try:
            return command(ports, config)
        except docking.DockRefused as error:
            raise refused(str(error)) from error

    by = "director (dashboard)"
    return {"dock": lambda park_gated: play(lambda ports, _: docking.dock(ports, by, park_gated)),
            "sail": lambda: play(lambda ports, config: docking.sail(ports, config, by))}


def _shipyard_write(write, project_dir: str, wiring, refused: type):
    """A Shipyard write (save, delete). Like the dock buttons, each call assembles its ports (the server answers in
    another thread)."""
    def save(body: dict) -> dict:
        ports, _ = wiring(project_dir)
        try:
            return write(ports.store, body)
        except shipyard.Refused as error:
            raise refused(str(error), error.runs) from error
        finally:
            ports.store.close()

    return save


def _workflows(args, wiring) -> int:
    _, project_config = wiring(args.project_dir)
    machine_config = load_config(None)  # a workflow of the machine depends on no project
    invalid = 0
    for file in workflows.layered(args.project_dir):
        tag = _layer_tag(file)
        try:
            flow = shipyard.load_file(file, project_config, machine_config)
            print(f"{file.name}: ok ({flow.family}, input: {flow.input}) [{tag}] {flow.description}".rstrip())
        except workflows.WorkflowError as error:
            invalid += 1
            print(f"{file.name}: INVALID [{tag}], {file.path}: {error}")
    return 1 if invalid else 0


def _layer_tag(file: workflows.WorkflowFile) -> str:
    """`machine, overrides plugin`: the file's layer, what it replaces and what replaces it."""
    parts = [file.layer]
    if file.overrides:
        parts.append(f"overrides {', '.join(file.overrides)}")
    if file.overridden_by:
        parts.append(f"overridden by {file.overridden_by}")
    return ", ".join(parts)


# ---------- the run ----------

def _wire_for_run(args, wiring) -> tuple[Ports, dict, RunState]:
    """A run plays with its project's config (the machine registry gives its folder), wherever it is launched from:
    the first-mate, who lives in `~/.runwright/`, resumes the runs of every project. Without it, the run would not know
    the project's repos and its `for_each` nodes would have nothing to play, and its workers would not start in the
    permission mode the project asks for."""
    ports, config = wiring(args.project_dir)
    state = _load_state(ports, args.run_id)
    config = project_config(state.project, config)
    sessions = ports.sessions.with_permission_mode(_worker_mode(config))
    return replace(ports, config=config, sessions=sessions), config, state


def _load_state(ports: Ports, run_id: str) -> RunState:
    saved = ports.store.load_run(run_id)
    if saved is None:
        raise CommandError(f"unknown run {run_id!r}")
    return RunState(**saved)


def _note_process(ports: Ports, state: RunState) -> None:
    terminal = os.environ.get("RUNWRIGHT_SESSION") or state.context.get("terminal")
    ports.store.set_run_process(state.id, os.getpid(), terminal)


def _play(ports: Ports, config: dict, state: RunState) -> str:
    flow = _workflow_of(config, state.workflow)
    run = Run(flow, state, ports, actions.registry(config), load_roles(config))
    _restart_silences(run)
    try:
        return run.play()
    except Exception as error:  # a run that crashes is noted, not lost: `runwright run` resumes it
        state.status = "failed"
        ports.store.save_run(asdict(state))
        ports.store.append(state.id, "run_finished", state.node, {"status": "failed", "error": str(error)})
        finish.announce(ports, state, f"run:{state.id}")
        print(f"Run {state.id} crashed: {error}", file=sys.stderr)
        return "failed"


def _restart_silences(run: Run) -> None:
    """The clock of the silences restarts with the machine: the silence of each awaited worker starts again with the
    process that waits for it, so an instant saved by another process is never compared with it."""
    for unit in (run.state.waiting or {}).get("units", []):
        if unit.get("worker") and unit["result"] is None:
            for awaited in filter(None, (unit, unit.get("relay"))):
                awaited["active_at"] = run.clock()


def _workflow_of(config: dict, name: str):
    found = workflows.discover(config.get("project_dir"))
    if name not in found:
        raise CommandError(f"workflow {name!r} is not found any more")
    return workflows.load(found[name], roles=set(config.get("roles", {})), actions=set(actions.registry(config)))


# ---------- the cleanup of a finished run ----------

def _tear_down(ports: Ports, state: RunState) -> None:
    """Stop the workers of a `done` run, note it, then close its terminal. Closing it kills this process: nothing
    after."""
    stopped, failed = launching.stop_workers(ports, state.id)
    terminal = _terminal_verdict(state)
    ports.store.append(state.id, "teardown", state.node,
                       {"stopped": stopped, "failed": failed, "terminal": terminal})
    if terminal["closed"]:
        _close_terminal(ports, terminal["terminal"])


def _terminal_verdict(state: RunState) -> dict:
    """The run's terminal is only closed if `runwright run` runs in it: relaunched by hand from elsewhere, neither the
    calling session nor the old terminal is surely to be closed."""
    terminal = state.context.get("terminal")
    current = os.environ.get("RUNWRIGHT_SESSION")
    if current and current == terminal:
        return {"terminal": terminal, "closed": True}
    return {"terminal": terminal, "closed": False, "reason": "not the run's terminal"}


def _close_terminal(ports: Ports, terminal: str) -> None:
    try:
        ports.sessions.close_terminal(terminal)
    except Exception as error:  # the run is `done`: a terminal left open does not change its issue
        print(f"Could not close terminal {terminal}: {error}", file=sys.stderr)


# ---------- the messages ----------

def _require_run(ports: Ports, run_id: str) -> None:
    if ports.store.load_run(run_id) is None:
        raise CommandError(f"unknown run {run_id!r}")


def _unit_of(args) -> dict:
    return {"unit": args.unit} if args.unit else {}


def _worker_identity() -> str:
    return os.environ.get("RUNWRIGHT_WORKER") or "worker:unknown"


def _read_text(path: str) -> str:
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read()
    except OSError as error:
        raise CommandError(f"cannot read {path}: {error}") from error


def _read_json(path: str):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, json.JSONDecodeError) as error:
        raise CommandError(f"cannot read the data file {path}: {error}") from error


def _gate_options(options: list[str]) -> dict:
    """`--gate merge=ask` repeated: {gate: policy}."""
    gates = {}
    for option in options:
        gate, _, policy = option.partition("=")
        if not gate or not policy:
            raise CommandError(f"--gate expects GATE=POLICY, got {option!r}")
        gates[gate.strip()] = policy.strip()
    return gates


def _remedy_body(args) -> dict:
    body = {"remedy": args.remedy, "node": args.node, "instruction": args.instruction, "role": args.role,
            "answer": args.answer, "repo": args.repo}
    body = {key: value for key, value in body.items() if value is not None}
    return {**body, "decided_alone": True} if args.decided_alone else body


def _describe_message(message) -> str:
    body = message.body
    lines = [f"- [{message.kind}] from {message.sender} (id {message.id})"]
    if message.kind == "escalation":
        lines += [f"    run {body.get('run')} at node {body.get('node')}, cause {body.get('cause')}",
                  f"    item: {body.get('item')}", f"    context: {body.get('context')}",
                  f"    tried: {body.get('tried')}"]
        lines += [f"    recommendation: {body['recommendation']}"] if body.get("recommendation") else []
        lines.append(f"    answer with: runwright remedy {body.get('run')} <remedy>")
    elif message.kind == "fact" and body.get("fact") == "note":
        lines.append(f"    note from {body.get('subject')}: {body.get('detail', {}).get('text')}")
    elif message.kind == "fact":
        lines.append(f"    {body.get('fact')} on {body.get('subject')}: {json.dumps(body.get('detail', {}))}")
    else:
        lines.append(f"    {json.dumps(body)}")
    return "\n".join(lines)


def _check_note(ports: Ports, address: str, text: str) -> None:
    """A note has a text and goes to the first-mate or to the captain of a mission, recorded `running`."""
    if not text.strip():
        raise LaunchRefused("the message is empty")
    reachable = address == routing.FIRST_MATE or address.startswith("captain:")
    running = any(agent["name"] == address and agent["status"] == "running" for agent in ports.store.agents())
    if not (reachable and running):
        raise LaunchRefused(f"unknown agent {address}: tell reaches the first-mate or the captain of an active mission")


# ---------- the status ----------

def _live_runs_section(ports: Ports, project: str | None) -> str:
    runs = ports.store.runs(project, live_only=True)
    lines = [f"Live runs ({len(runs)}):"]
    for run in runs:
        item = f"{run['project']}#{run['issue']}" if run["issue"] is not None else f"request in {run['project']}"
        lines.append(f"  {run['id']}  {run['workflow']} ({run['family']})  {item}  node {run['node']}  "
                     f"{run['status']}  trust {run.get('trust', '?')}")
        lines += _awaited_workers(ports, run)
    return "\n".join(lines + (["  none"] if not runs else []))


def _awaited_workers(ports: Ports, run: dict) -> list[str]:
    """The workers a run is waiting for: since when it has said nothing, and its last progress note."""
    units = (run.get("waiting") or {}).get("units", [])
    awaited = [u for u in units if u.get("worker") and u.get("result") is None]
    notes = {e["data"].get("unit"): e["data"].get("text") for e in ports.store.events(run["id"], "fact")
             if e["data"].get("fact") == "worker.progress"}
    lines = []
    for unit in awaited:
        silent = int(max(0, time.monotonic() - unit.get("active_at", time.monotonic())) // 60)
        repo = f" on {unit['repo']['name']}" if unit.get("repo") else ""
        lines.append(f"    waiting for worker {unit['worker']}{repo}, silent {silent} min"
                     + (f" - last progress: {notes[unit['key']]}" if notes.get(unit["key"]) else ""))
    return lines


def _escalations_section(ports: Ports, project: str | None) -> str:
    escalated = [run for run in ports.store.runs(project, live_only=True) if run["status"] == "escalated"]
    lines = [f"Open escalations ({len(escalated)}):"]
    for run in escalated:
        event = _last_escalation(ports, run["id"])
        lines.append(f"  {run['id']}  node {run['node']}  cause {event.get('cause', '?')}")
        lines.append(f"    context: {event.get('context', '')}")
        lines.append(f"    tried: {event.get('tried', {})}   to: {event.get('to') or '?'}")
    return "\n".join(lines + (["  none"] if not escalated else []))


def _last_escalation(ports: Ports, run_id: str) -> dict:
    events = ports.store.events(run_id, "escalation")
    return events[-1]["data"] if events else {}


def _parked_runs_section(ports: Ports, config: dict, project: str | None) -> str:
    """Only the parked runs `resume` would accept, judged with the config of their own project."""
    lines = []
    for run in ports.store.runs(project):
        if run["status"] != "parked":
            continue
        state = RunState(**ports.store.load_run(run["id"]))
        if launching.resume_refusal(state, project_config(state.project, config)):
            continue
        item = f"{state.project}#{state.issue}" if state.issue is not None else f"request in {state.project}"
        lines.append(f"  {state.id} ({item}) at {state.node}: runwright resume {state.id}")
    return "\n".join(["Parked runs:", *(lines or ["  (none)"])])


def _missions_section(ports: Ports, project: str | None) -> str:
    active = [m for m in ports.store.missions() if m["status"] == "active" and project in (None, m["project"])]
    lines = [f"Active missions ({len(active)}):"]
    for mission in active:
        orders = mission.get("orders") or {}
        budget = f"{mission['spent_usd'] or 0:.2f}/{mission['budget_usd']} USD" if mission["budget_usd"] else "no budget"
        lines.append(f"  {mission['id']}  captain {mission['captain']}  {budget}  objective: {orders.get('objective', '')}")
        lines += _item_lines(ports, mission) if project else []
    return "\n".join(lines + (["  none"] if not active else []))


def _item_lines(ports: Ports, mission: dict) -> list[str]:
    if mission.get("issue") is None:
        return ["    (a milestone mission: it has no sub-issues; see `runwright doctor`)"]
    try:
        issues = ports.code_host.sub_issues(mission["project"], mission["issue"])
    except Exception as error:
        return [f"    (cannot list the sub-issues of the mission: {error})"]
    lines = []
    for issue in issues:
        live = ports.store.live_run_for_issue(mission["project"], issue.number)
        blocked = f"  blocked by {issue.blocked_by}" if issue.blocked_by else ""
        played = f"  run {live['id']}" if live else ""
        lines.append(f"    #{issue.number} {issue.state}  {issue.title}{blocked}{played}")
    return lines


# ---------- the command line ----------

def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="runwright", description="Runwright: runs workflows with agents, in tmux and on GitHub.")
    parser.add_argument("--project-dir", help="the project's folder (default: the one the machine registers for "
                                                "--project, else the current one)")
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")
    _add_launch(commands)
    _add_run_commands(commands)
    _add_messaging(commands)
    _add_mission(commands)
    _add_machine(commands)
    return parser


def _command(commands, name: str, handler, help: str, examples: list[str] | None = None) -> argparse.ArgumentParser:
    """`examples`: the lines to type, for a director's command (the Shipyard lists them, `--help` shows them);
    without `examples`, the command is a run's or an agent's and the Shipyard does not list it."""
    epilog = None if examples is None else "examples:\n" + "\n".join(f"  {line}" for line in examples)
    sub = commands.add_parser(name, help=help, description=help, epilog=epilog,
                              formatter_class=argparse.RawDescriptionHelpFormatter)
    sub.examples = examples
    sub.set_defaults(handler=handler, wiring=wire)
    sub.add_argument("--project-dir", default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    return sub


def _add_launch(commands) -> None:
    sub = _command(commands, "launch", _launch, "Launch a workflow on an issue or a request, in its own terminal.")
    sub.add_argument("workflow")
    sub.add_argument("--project", required=True, help="alias or owner/repo")
    sub.add_argument("--issue", type=int, nargs="+", help="the issue; several only for a shaping (shape)")
    sub.add_argument("--request")
    sub.add_argument("--trust", help="a stricter trust level than the issue's (full, review, supervised…); it can only "
                                     "tighten: loosen by editing the issue or the config")
    sub.add_argument("--gate", action="append", default=[], metavar="GATE=POLICY",
                     help="tighten one gate (skip, park, ask), e.g. --gate merge=ask; repeatable")
    sub.add_argument("--caller", default=_caller(), help="who launches (default: $RUNWRIGHT_CALLER or first-mate)")
    sub = _command(commands, "file-issue", _file_issue, "File an issue of any type. With --observation-file, a defect "
                                                        "(Bug or Task): deduplicated by its signature, queued by "
                                                        "[queue] file_as.")
    target = sub.add_mutually_exclusive_group(required=True)
    target.add_argument("--project", help="alias or owner/repo of the project the defect is in")
    target.add_argument("--runwright", action="store_const", const=None, dest="project_from_config",
                        help="a defect of Runwright itself: the repo of [defects] home")
    sub.add_argument("--type", required=True, choices=filing.TYPES)
    sub.add_argument("--title", required=True)
    sub.add_argument("--observation-file", help="defect: what you saw (markdown, in English)")
    sub.add_argument("--recommendation-file", help="defect: what you recommend (markdown, in English)")
    words = sub.add_mutually_exclusive_group()
    words.add_argument("--body", help="plain issue: its text, kept verbatim")
    words.add_argument("--body-file", help="plain issue: its text, from a file")
    sub.add_argument("--status", choices=filing.STATES, help="plain issue: its queue state (default: proposed; none for an Idea or a Need)")
    sub.add_argument("--size", choices=filing.SIZES, help="plain issue: its Size")
    sub.add_argument("--milestone", help="plain issue: its milestone")
    sub.add_argument("--label", action="append", default=[],
                     help="plain issue: a label of the repo, repeatable; an unknown one files nothing")
    sub.add_argument("--run", help="the run where you saw it: its context and escalation are attached")
    sub.add_argument("--signature", help="<cause>@<workflow>.<node>; default: the run's last escalation")
    sub.add_argument("--trust", help="a trust level for the work, never looser than the project's default")
    sub.add_argument("--repos", nargs="+", help="the repositories the fix touches (a project with several repos)")
    sub.add_argument("--caller", default=_caller(), help="who files (default: $RUNWRIGHT_CALLER or first-mate)")
    _add_feedback(commands)
    sub = _command(commands, "migrate-fields", _migrate_fields, "Copy the older fields (status, Size, Trust, Mode) into the "
                                                                "[fields] ones, open and closed issues (docked).",
                   examples=['runwright migrate-fields --project acme/orchard'])
    sub.add_argument("--project", required=True, help="alias or owner/repo")
    sub.add_argument("--status-from", default="Runwright status",
                     help="the older status field (default: Runwright status)")
    sub.add_argument("--mode-from", default="Mode", help="the older mode field (default: Mode)")
    sub = _command(commands, "next", _next, "Launch the issues a run published (or the given ones), by the size rule.")
    sub.add_argument("--project", required=True, help="alias or owner/repo")
    sub.add_argument("--issue", type=int, nargs="+")
    sub.add_argument("--caller", default=_caller(), help="who launches (default: $RUNWRIGHT_CALLER or first-mate)")
    sub = _command(commands, "rework", _rework, "Send an issue back: set its status to rework, unless a spike on it "
                                                "still runs.",
                   examples=['runwright rework --project orchard --issue 90'])
    sub.add_argument("--project", required=True, help="alias or owner/repo")
    sub.add_argument("--issue", type=int, required=True)
    sub.add_argument("--anyway", action="store_true", help="rework even while a spike on the issue still runs")
    sub.add_argument("--caller", default=_caller(), help="who asks (default: $RUNWRIGHT_CALLER or first-mate)")
    run = _command(commands, "run", _run, "Play a run until it ends (the terminal of a run).")
    run.add_argument("run_id")
    sub = _command(commands, "workspace", _workspace, "Open an interactive shaping: a branch and its worktree on the home repo.")
    sub.add_argument("subject", nargs="+", help="what to shape")
    sub = _command(commands, "publish", _publish, "Publish an interactive shaping: PR of the specs, merge, issues, cleanup (rerunnable).")
    sub.add_argument("run_id")
    sub.add_argument("--drafts", required=True, help="a JSON file: the product's drafts (`{\"drafts\": [...]}` or a list)")
    sub.add_argument("--as", dest="publish_as", choices=("ready", "proposed"),
                     help="the state the issues are published in (default: [queue] publish_as of the config)")
    sub.add_argument("--trust", help="the trust level of every issue, a draft's own `trust` replacing it; looser than "
                                     "the project's default only from the director's own session")
    resume = _command(commands, "resume", _resume, "Resume a parked or failed run on its node, in a new terminal.",
                   examples=['runwright resume build-212-913a --instruction "the CI token is fixed, retry"'])
    resume.add_argument("run_id")
    resume.add_argument("--instruction", help="given to the worker of the node it resumes (ignored on a gate or an action node)")
    sub = _command(commands, "abandon", _abandon, "Give up a parked or failed run, or an open interactive shaping: remove its worktrees.",
                   examples=['runwright abandon shape-req-eca2'])
    sub.add_argument("run_id")
    sub.add_argument("--caller", default=_caller(), help="who abandons (default: $RUNWRIGHT_CALLER or first-mate)")


def _add_feedback(commands) -> None:
    sub = _command(commands, "feedback", _feedback, "Show, then send, what an outside machine says about Runwright: "
                                                    "a public issue of [defects] home, in a fixed format.")
    sub.add_argument("--kind", required=True, choices=feedbacks.KINDS)
    sub.add_argument("--title", required=True, help="one sentence")
    sub.add_argument("--seen-file", required=True, help="what happened (markdown, in English)")
    sub.add_argument("--expected-file", required=True, help="what should have happened (markdown, in English)")
    sub.add_argument("--reproduce-file", help="the steps to reproduce, when known")
    sub.add_argument("--run", help="the run where you saw it: its workflow, node and cause are added")
    sub.add_argument("--confirm", metavar="CODE", help="send the text the preview showed under this code")


def _add_run_commands(commands) -> None:
    _add_config(commands)
    _add_instructions(commands)
    _add_drafts(commands)
    sub = _command(commands, "status", _status, "Show the live runs, the open escalations, the parked runs and the active missions.",
                   examples=['runwright status --project orchard'])
    sub.add_argument("--project")
    _add_journal(commands)
    _add_dock(commands)
    sub = _command(commands, "workflows", _workflows, "List and validate the workflows.",
                   examples=['runwright workflows'])
    sub.add_argument("--project", help="accepted for compatibility; the project is the current folder")
    sub = _command(commands, "remedy", _remedy, "Send a remedy to a run.",
                   examples=['runwright remedy build-215-77aa retry', 'runwright remedy build-215-77aa send_back --node code --instruction "keep the old API"'])
    sub.add_argument("run")
    sub.add_argument("remedy")
    sub.add_argument("--node", help="the node to go back to (send_back only)")
    sub.add_argument("--instruction")
    sub.add_argument("--role")
    sub.add_argument("--answer")
    sub.add_argument("--repo", help="replay only this repository (retry, send_back)")
    sub.add_argument("--decided-alone", action="store_true")
    sub.add_argument("--caller", default=_caller())


def _positive(text: str) -> int:
    if not text.isdigit() or int(text) < 1:
        raise argparse.ArgumentTypeError(f"expected an integer >= 1, got {text!r}")
    return int(text)


def _add_journal(commands) -> None:
    sub = _command(commands, "journal", _journal, "Print a run's events, one line each (read-only).",
                   examples=['runwright journal build-212-913a --last 20'])
    sub.add_argument("run", help="a run id, or any journal id that has events")
    sub.add_argument("--node", help="only the events of this node")
    sub.add_argument("--kind", help="only the events of this kind (worker_report, escalation, remedy, ...)")
    sub.add_argument("--last", type=_positive, metavar="N", help="only the last N events left after the filters")
    sub.add_argument("--full", action="store_true", help="under each line, every field of the event's data, whole")


def _add_dock(commands) -> None:
    sub = _command(commands, "dock", _dock, "Dock the machine before an upgrade: nothing new starts, live runs finish.",
                   examples=['runwright dock', 'runwright dock --park-gated'])
    sub.add_argument("--park-gated", action="store_true",
                     help="also park the runs waiting on a director gate; `sail` relaunches them")
    _add_dock_caller(sub)
    sub = _command(commands, "sail", _sail, "Leave the dock: launches resume and the parked runs are relaunched.",
                   examples=['runwright sail'])
    _add_dock_caller(sub)


def _add_dock_caller(sub) -> None:
    """Agents always have `RUNWRIGHT_CALLER`: without it, it is the director in their terminal, and the first-mate must
    learn of it."""
    sub.add_argument("--caller", default=os.environ.get("RUNWRIGHT_CALLER") or "director",
                     help="who asks (default: $RUNWRIGHT_CALLER or director)")


def _add_config(commands) -> None:
    sub = _command(commands, "config", _config,
                   "Show the project's config, complete a config file with comments, or attach the example harness.",
                   examples=['runwright config --effective --project orchard --issue 12',
                             'runwright config --complete --project orchard', 'runwright config --complete --machine',
                             'runwright config --attach-example'])
    action = sub.add_mutually_exclusive_group(required=True)
    action.add_argument("--effective", action="store_true",
                        help="every effective value, the layer it comes from and the values it overrides (read-only)")
    action.add_argument("--complete", action="store_true",
                        help="add to the config file every setting it lacks, commented out (safe to rerun)")
    action.add_argument("--attach-example", action="store_true",
                        help="make the example's rules and skills of the roles active in the machine's file, when no "
                             "role names any")
    sub.add_argument("--machine", action="store_true",
                     help="with --complete: the machine's file (~/.runwright/config.toml), not the project's")
    sub.add_argument("--project", help="alias or owner/repo (default: the current folder's project)")
    sub.add_argument("--issue", type=int, help="also show what a launch of this issue would resolve (needs --project)")


def _add_instructions(commands) -> None:
    sub = _command(commands, "instructions", _instructions, "Print what a turn of a role reads: its core, its method "
                                                            "and the layers' files, with their precedence.")
    sub.add_argument("--role", required=True, help="a role of the config, first-mate or captain")
    sub.add_argument("--project", help="alias or owner/repo (default: the current folder's project, if it is one)")


def _add_drafts(commands) -> None:
    sub = _command(commands, "drafts", _drafts, "Print, as JSON, the issues to create from a drafts file, in order "
                                                "(read-only).")
    sub.add_argument("--repo", required=True, help="owner/name of the repository that holds the specs")
    sub.add_argument("--drafts", required=True, help="a drafts JSON, or the specs pull request's description")


def _add_messaging(commands) -> None:
    sub = _command(commands, "report", _report, "A worker reports its result to its run.")
    sub.add_argument("--run", required=True)
    sub.add_argument("--unit", required=True, help="the unit key given in your prompt")
    sub.add_argument("--result", required=True)
    sub.add_argument("--summary", required=True)
    sub.add_argument("--data-file")
    sub = _command(commands, "ask", _ask, "A worker asks a role (or the owner) a question through its run.")
    sub.add_argument("--run", required=True)
    sub.add_argument("--unit", required=True, help="the unit key given in your prompt")
    sub.add_argument("--to", required=True)
    sub.add_argument("question")
    sub = _command(commands, "progress", _progress, "A worker says what it is doing on a long step (not silent).")
    sub.add_argument("--run", required=True)
    sub.add_argument("--unit", required=True, help="the unit key given in your prompt")
    sub.add_argument("text")
    sub = _command(commands, "check", _check, "Read and acknowledge the unread messages of an agent's mailbox.")
    sub.add_argument("--as", dest="caller", default=_caller(), help="first-mate or captain:<project>:<mission issue>")
    sub = _command(commands, "tell", _tell, "Drop a free-text note in the mailbox of the first-mate or of a captain.",
                   examples=['runwright tell first-mate "hold the heals until Monday"'])
    sub.add_argument("address", help="first-mate or captain:<project>:<mission issue>")
    sub.add_argument("text")
    sub.add_argument("--as", dest="sender", default=_caller(),
                     help="who speaks (default: $RUNWRIGHT_CALLER or first-mate)")


def _add_mission(commands) -> None:
    mission = _command(commands, "mission", lambda *_: 2, "Start, report, close, reload a mission (a Mission issue) or add issues to it.")
    steps = mission.add_subparsers(dest="step", required=True, metavar="step")
    for name, handler in (("start", _mission_start), ("report", _mission_report), ("close", _mission_close),
                          ("reload", _mission_reload)):
        sub = steps.add_parser(name, help=f"{name} a mission")
        sub.set_defaults(handler=handler)
        sub.add_argument("--project", required=True)
        sub.add_argument("--issue", required=name in ("start", "reload"), type=int,
                         help="the number of the Mission issue" + ("" if name in ("start", "reload")
                                                                   else " (default: the project's active mission)"))
        sub.add_argument("--project-dir", default=argparse.SUPPRESS, help=argparse.SUPPRESS)
        if name == "report":
            sub.add_argument("--text", help="the report (default: the standard input)")
    _add_mission_add(steps)


def _add_mission_add(steps) -> None:
    sub = steps.add_parser("add", help="make issues sub-issues of a mission")
    sub.set_defaults(handler=_mission_add)
    sub.add_argument("--project", required=True)
    sub.add_argument("--issue", required=True, type=int, help="the number of the Mission issue")
    sub.add_argument("numbers", nargs="*", type=int, metavar="N", help="the issues to put in the mission")
    sub.add_argument("--from-milestone", metavar="M", help="every open issue of this milestone (to migrate a legacy mission)")
    sub.add_argument("--project-dir", default=argparse.SUPPRESS, help=argparse.SUPPRESS)


def _add_machine(commands) -> None:
    sub = _command(commands, "setup", _setup, "Prepare the machine: ~/.runwright, the launcher, the first-mate, the monitor "
                                              "and the dashboard, then open the bridge (safe to rerun).",
                   examples=['runwright setup', 'runwright setup --terminal iTerm2'])
    sub.add_argument("--terminal", metavar="NAME", help="the terminal application the bridge opens in, written in "
                                                        "~/.runwright/config.toml (asked once without it)")
    sub = _command(commands, "upgrade", _upgrade, "Move the machine to the installed plugin's version: launcher, "
                                                  "agents notified, monitor, dashboard and bridge restarted (no live run).",
                   examples=['runwright upgrade', 'runwright upgrade --restart-sessions'])
    sub.add_argument("--restart-sessions", action="store_true",
                     help="also close and reopen the first-mate's and the captains' sessions (fresh sessions, "
                          "their conversation is lost) instead of only notifying them")
    sub = _command(commands, "attach", _attach, "Show the agents of a project (or the machine's own) in this terminal; "
                                                "leaving stops nothing.",
                   examples=['runwright attach', 'runwright attach orchard'])
    sub.add_argument("project", nargs="?", help="alias or owner/repo (default: the first-mate, the monitor and the dashboard)")
    sub.set_defaults(wiring=wire_read_only)
    sub = _command(commands, "bridge", _bridge, "Show every open session in one view: the list on the left, by project, a click "
                                          "or Enter to show one; closing it stops nothing.",
                   examples=['runwright bridge', 'runwright bridge --open'])
    sub.add_argument("--open", action="store_true", help="open it in a new window of the terminal application of the "
                                                         "director ([bridge] terminal), unless one is open already")
    sub = _command(commands, "sidebar", _sidebar, "The list of the sessions, in the left pane of the bridge.")
    sub.add_argument("right_pane", help="the pane of the bridge that shows the sessions")
    sub.set_defaults(wiring=wire_read_only)
    sub = _command(commands, "trust", _trust, "Have each agent tool ask, once, whether it trusts each repository of the "
                                              "project; answer it with `runwright attach`.",
                   examples=['runwright trust --project orchard'])
    sub.add_argument("--project", help="alias or owner/repo (default: the current folder's project)")
    sub = _command(commands, "doctor", _doctor,
                   "Check the health of the machine and of each registered project (read-only).",
                   examples=['runwright doctor', 'runwright doctor --project orchard'])
    sub.add_argument("--project", help="alias or owner/repo of a registered project (default: all of them)")
    sub.set_defaults(wiring=wire_read_only)
    _command(commands, "monitor", _monitor, "Run the monitor loop.")
    _command(commands, "statusline", _statusline, "Claude Code's status line for runwright's sessions: records the quota.")
    sub = _command(commands, "dashboard", _dashboard, "Serve the dashboard on 127.0.0.1.",
                   examples=['runwright dashboard', 'runwright dashboard --port 7801'])
    sub.add_argument("--port", type=int)


def _caller() -> str:
    return os.environ.get("RUNWRIGHT_CALLER") or "first-mate"
