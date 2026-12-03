"""Les rôles (config `[roles.<nom>]`) et le prompt d'un tour de rôle (docs/architecture.md §5)."""

from dataclasses import dataclass, field
from pathlib import Path

from runwright.config import runwright_home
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
    """Lit la table des rôles de la configuration."""
    roles = {}
    for name, spec in config.get("roles", {}).items():
        roles[name] = Role(name=name, skill=spec.get("skill", name), cli=spec.get("cli", "claude"),
                           model=spec.get("model", ""), results=list(spec.get("results", [])),
                           writes=spec.get("writes", ""))
    return roles


def prompt(role: Role, state, node, instruction: str, unit_key: str = "") -> str:
    """Le prompt d'un tour : le skill, l'élément, le nœud, la consigne, les rapports utiles, comment rendre."""
    sections = [
        f"Load the skill /runwright:{role.skill} and play the role {role.name}.",
        f"Item: {_item(state)}",
        f"Workflow: {state.workflow}, node: {node.name}.",
        f"You may write: {role.writes}." if role.writes else "",
        _custom_instructions(role.name, state.context.get("repo_path")),
        f"Instruction: {instruction}" if instruction else "",
        _reports(state.context.get("reports") or {}),
        _isolation(state.context),
        _how_to_answer(role, state, unit_key),
    ]
    return "\n\n".join(section for section in sections if section)


def instruction_files(role: str, project_dir: str | None) -> list[Path]:
    """Les instructions propres à un rôle, de la plus générale à la plus précise : la machine, puis le projet."""
    places = [runwright_home() / "roles"] + ([Path(project_dir) / ".runwright" / "roles"] if project_dir else [])
    return [place / f"{role}.md" for place in places if (place / f"{role}.md").is_file()]


def _custom_instructions(role: str, project_dir: str | None) -> str:
    files = instruction_files(role, project_dir)
    if not files:
        return ""
    listed = "\n".join(f"- {path}" for path in files)
    return (f"Read these instructions for your role before you start; they add to your skill, and the later one wins "
            f"when they disagree:\n{listed}")


def _item(state) -> str:
    if state.issue is not None:
        return f"issue {state.project}#{state.issue}"
    return f"request for {state.project}: {state.request}"


def _reports(reports: dict) -> str:
    if not reports:
        return ""
    lines = [f"- {node}: {report.get('result')} - {report.get('summary', '')}" for node, report in reports.items()]
    return "Reports so far:\n" + "\n".join(lines)


def _isolation(context: dict) -> str:
    """Les variables du run à exporter : l'orchestrateur ne pose pas l'environnement d'un worker, le prompt le dit."""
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
        "If you are blocked by a question, ask: the command waits and prints the answer:\n"
        f'  runwright ask --run {state.id}{unit} --to <role|owner> "<question>"\n'
        "Before a long step (starting Docker or a database, a long build), say what you are doing, so the run knows\n"
        "you are not stuck:\n"
        f'  runwright progress --run {state.id}{unit} "<what you are waiting for>"'
    )
