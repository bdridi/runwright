"""The roles (config `[roles.<name>]`) and the prompt of a role's turn (docs/architecture.md §5)."""

from dataclasses import dataclass, field

from runwright import choices, named, specs, trust
from runwright.config import plugin_root
from runwright.instructions import reading
from runwright.isolation import run_environment


@dataclass
class Role:
    name: str
    skill: str
    cli: str = "claude"
    model: str = ""
    results: list = field(default_factory=list)
    writes: str = ""


def load_roles(config: dict) -> dict[str, Role]:
    """Read the roles table of the configuration."""
    roles = {}
    for name, spec in config.get("roles", {}).items():
        roles[name] = Role(name=name, skill=spec.get("skill", name), cli=spec.get("cli", "claude"),
                           model=spec.get("model", ""), results=list(spec.get("results", [])),
                           writes=spec.get("writes", ""))
    return roles


def prompt(role: Role, state, node, instruction: str, unit_key: str = "") -> str:
    """The prompt of a turn: the skill, the item, the node, the instruction, the useful reports, how to report."""
    sections = [
        f"Load the skill /runwright:{role.skill} ({_core(role)}) and play the role {role.name}.",
        f"Item: {_item(state)}",
        f"Workflow: {state.workflow}, node: {node.name}.",
        _who_settles(state),
        f"You may write: {role.writes}." if role.writes else "",
        reading(role.name, role.skill, state.context.get("repo_path")),
        named.section(named.of(role.name, state.context.get("repo_path"))),
        f"Instruction: {instruction}" if instruction else "",
        specs.line(state.context["specs"]) if state.context.get("specs") else "",
        _reports(state.context.get("reports") or {}),
        _isolation(state.context),
        _how_to_answer(role, state, unit_key),
    ]
    return "\n\n".join(section for section in sections if section)


def _core(role: Role) -> str:
    """The file of the role's own skill: a tool that has no skill of that name reads it."""
    return str(plugin_root() / "skills" / role.skill / "SKILL.md")


def _item(state) -> str:
    if state.issue is not None and state.request:
        return f"issue {state.project}#{state.issue}\n\nRequest:\n{state.request}"
    if state.issue is not None:
        return f"issue {state.project}#{state.issue}"
    return f"request for {state.project}: {state.request}"


def _who_settles(state) -> str:
    """A building run only: a shaping is decided with the director. With the closed list of what holds the merge."""
    if state.family != "building":
        return ""
    who = ("Product and the architect settle their questions, without the director." if trust.roles_decide(state.trust)
           else f"The director decides its product questions, on product's recommendation. {_architect_part(state)}")
    return f"Trust level of this run: {state.trust}. {who}\n{choices.CANNOT_BE_UNDONE}"


def _architect_part(state) -> str:
    """Where the director decides: approving the plan decides what it says; without that wait, nothing does."""
    if state.gates.get("plan", "skip") != "skip":
        return ("The director decides the plan at its gate; after it the architect settles its technical questions "
                "alone, except what cannot be undone, which the director decides.")
    return ("The architect settles its technical questions alone, except what cannot be undone, the plan included, "
            "which the director decides.")


def _reports(reports: dict) -> str:
    if not reports:
        return ""
    lines = [f"- {node}: {report.get('result')} - {report.get('summary', '')}".replace("\n", "\n    ")
             for node, report in reports.items()]
    return "Reports so far:\n" + "\n".join(lines)


def _isolation(context: dict) -> str:
    """The run's variables to export: a session's environment only carries the worker's identity."""
    variables = run_environment(context)
    if not variables:
        return ""
    exported = " ".join(f"{name}={value}" for name, value in variables.items())
    return ("Other runs of this project may be running on this machine. Before starting any server or end-to-end test,\n"
            "export your run's variables and use its port range, as the project maps it:\n"
            f"  export {exported}")


def _how_to_answer(role: Role, state, unit_key: str) -> str:
    unit = f" --unit {unit_key}" if unit_key else ""
    results = ", ".join(role.results)
    return (
        "When you are done, report once:\n"
        f'  runwright report --run {state.id}{unit} --result <result> --summary "<what you did>" [--data-file data.json]\n'
        f"Allowed results: {results}.\n"
        "If you are blocked by a question, ask: the command waits and prints the answer; give it a 10-minute timeout.\n"
        "If it ends or is cut before the answer, run it again as it is: it waits for the same question.\n"
        f'  runwright ask --run {state.id}{unit} --to <role|owner> "<question>"\n'
        "Before a long step (starting Docker or a database, a long build), say what you are doing, so the run knows\n"
        "you are not stuck:\n"
        f'  runwright progress --run {state.id}{unit} "<what you are waiting for>"'
    )
