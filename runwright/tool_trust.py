"""Whether an agent tool trusts a folder, read in the tool's own file and never written (ADR 0011, decision 7).

The tool gives its trust itself, when it asks its question (`runwright trust`). Only Claude Code is read: it records the
trust on the main repository, and its worktrees inherit it. What cannot be read is `unknown`, never a failure.
"""

import json
import os
import unicodedata
from pathlib import Path

from runwright.roles import load_roles

TRUSTED, UNTRUSTED, UNKNOWN = "trusted", "untrusted", "unknown"


def status(cli: str, folder: str, home: Path | None = None, environ=os.environ) -> str:
    """`trusted`, `untrusted` or `unknown`: does the agent tool `cli` trust this folder?"""
    if cli != "claude" or environ.get("CLAUDE_CONFIG_DIR"):  # where the variable moves the file is not established
        return UNKNOWN
    projects = _claude_projects(Path(home or Path.home()) / ".claude.json")
    if projects is None:
        return UNKNOWN
    return TRUSTED if any(_accepted(projects.get(key)) for key in _keys(Path(folder))) else UNTRUSTED


def required(config: dict) -> list[tuple[str, str, str]]:
    """What a project's workers need: each agent tool of its roles, on each of its repositories, `(cli, repo, path)`."""
    home = config["project_dir"]
    repos = config.get("repos") or [{"name": Path(home).name, "path": home}]
    tools = dict.fromkeys(role.cli for role in load_roles(config).values())
    return [(cli, repo["name"], os.path.normpath(Path(home, repo["path"])))
            for repo in repos if repo.get("path") for cli in tools]


def _claude_projects(path: Path) -> dict | None:
    """What Claude Code recorded of each folder; None when it cannot be read or has another shape."""
    try:
        content = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    projects = content.get("projects") if isinstance(content, dict) else None
    if not isinstance(projects, dict):
        return None
    return {_normalised(key): entry for key, entry in projects.items()}


def _accepted(entry) -> bool:
    return isinstance(entry, dict) and entry.get("hasTrustDialogAccepted") is True


def _keys(folder: Path) -> list[str]:
    """The names the folder may have been trusted under: its path, its real path, the root of its main repository."""
    real = Path(os.path.realpath(folder))
    return [_normalised(path) for path in (os.path.abspath(folder), real, _main_repository(real))]


def _normalised(path) -> str:
    return unicodedata.normalize("NFC", str(path))


def _main_repository(folder: Path) -> Path:
    """The root of the repository that holds the folder, or of the one its worktree belongs to; else the folder."""
    root = next((parent for parent in (folder, *folder.parents) if (parent / ".git").exists()), folder)
    link = root / ".git"
    if not link.is_file():
        return root
    git_dir = Path(os.path.realpath(root / link.read_text(errors="replace").removeprefix("gitdir:").strip()))
    is_worktree = git_dir.parent.name == "worktrees" and git_dir.parent.parent.name == ".git"
    return git_dir.parent.parent.parent if is_worktree else root
