"""Les fichiers d'instructions effectifs d'un projet, nommés par couche, et leur empreinte (ADR 0002)."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from runwright.config import plugin_root, runwright_home
from runwright.scope import home_repo

COMMON_RULES = ("tdd", "bdd", "ddd", "clean-code", "ux")


@dataclass(frozen=True)
class InstructionFile:
    name: str  # `<couche>:<chemin dans la couche>`, jamais un chemin absolu
    path: Path


def role_files(role: str, project_dir: str | None) -> list[Path]:
    """Les instructions propres à un rôle, de la plus générale à la plus précise : la machine, puis le projet."""
    places = [runwright_home() / "roles"] + ([Path(project_dir) / ".runwright" / "roles"] if project_dir else [])
    return [place / f"{role}.md" for place in places if (place / f"{role}.md").is_file()]


def effective_files(config: dict, plugin_dir: Path | None = None) -> list[InstructionFile]:
    """Les fichiers qui existent, dans l'ordre : les skills du plugin, les rôles de la machine puis du projet, les
    `AGENTS.md` des repos."""
    return [*_plugin_files(config, plugin_dir or plugin_root()), *_role_overrides(config), *_agents_files(config)]


def fingerprint(store, config: dict, plugin_dir: Path | None = None) -> dict:
    """L'empreinte des instructions effectives, `{hash, files: [{path, hash}]}` ; la base garde chaque texte."""
    files = [{"path": file.name, "hash": _keep_text(store, file.path)}
             for file in effective_files(config, plugin_dir)]
    return {"hash": _set_hash(files), "files": files}


def _plugin_files(config: dict, plugin_dir: Path) -> list[InstructionFile]:
    role_skills = [spec.get("skill", role) for role, spec in config.get("roles", {}).items()]
    names = [f"skills/{skill}/SKILL.md" for skill in dict.fromkeys([*role_skills, *COMMON_RULES])]
    return [InstructionFile(f"plugin:{name}", plugin_dir / name) for name in names if (plugin_dir / name).is_file()]


def _role_overrides(config: dict) -> list[InstructionFile]:
    """Les fichiers de rôle de la machine, puis ceux du projet, tels que le prompt les cite."""
    found = [path for role in config.get("roles", {}) for path in role_files(role, config.get("project_dir"))]
    machine = runwright_home() / "roles"
    return ([InstructionFile(f"machine:roles/{path.name}", path) for path in found if path.parent == machine]
            + [InstructionFile(f"project:roles/{path.name}", path) for path in found if path.parent != machine])


def _agents_files(config: dict) -> list[InstructionFile]:
    """L'`AGENTS.md` de chaque repo, le repo home d'abord ; un autre repo est nommé par son nom, jamais son chemin."""
    project_dir, repos = config.get("project_dir"), config.get("repos")
    if not project_dir or not repos:
        return []
    home = home_repo(repos)
    named = [("project:AGENTS.md", home)]
    named += [(f"project:repos/{repo['name']}/AGENTS.md", repo) for repo in repos if repo is not home]
    files = [InstructionFile(name, Path(project_dir) / repo["path"] / "AGENTS.md") for name, repo in named]
    return [file for file in files if file.path.is_file()]


def _keep_text(store, path: Path) -> str:
    content = path.read_bytes()
    digest = sha256(content).hexdigest()
    store.keep_instruction_text(digest, content.decode("utf-8", errors="replace"))
    return digest


def _set_hash(files: list[dict]) -> str:
    pairs = sorted((file["path"], file["hash"]) for file in files)
    return sha256("\n".join(f"{path}\t{digest}" for path, digest in pairs).encode()).hexdigest()
