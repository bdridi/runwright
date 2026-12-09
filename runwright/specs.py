"""Where a project's specs live: their root (`[specs] dir`), and the one line every reader of the specs is given."""

import posixpath
from pathlib import Path

from runwright import scope
from runwright.config import layers

FOLDERS = ("features", "capabilities")


def root(config: dict) -> str:
    """The root of the specs, relative to the home repo's folder; "." is that folder itself."""
    return config["specs"]["dir"]


def line(root: str) -> str:
    """Where to write and read the specs under this root."""
    feature, capability = (posixpath.normpath(posixpath.join(root, folder, "<slug>.md"))
                           for folder in FOLDERS)
    return (f"Specs: root `{root}` ([specs] dir), from the home repo's folder: a feature in `{feature}`, "
            f"a capability in `{capability}`.")


def refusal(config: dict) -> str | None:
    """Why no spec may be written yet: they sit at the home root and nothing says whether they stay; else None."""
    home = Path(config["project_dir"]) / scope.home_repo(config["repos"])["path"]
    if _root_is_chosen(config["project_dir"]) or (home / "specs").is_dir():
        return None
    if not any((home / folder).is_dir() for folder in FOLDERS):
        return None
    return (f"{home} has specs at its root (`features/` or `capabilities/`), no `specs/` folder and no `[specs] dir` "
            f'setting. Either set `[specs] dir = "."` in `.runwright/config.toml` to keep them there, or move '
            f"`features/` and `capabilities/` into `specs/`. Nothing was written.")


def _root_is_chosen(project_dir: str) -> bool:
    """A layer above the plugin sets the root, even to the plugin's own value."""
    return any("dir" in values.get("specs", {}) for name, values in layers(project_dir) if name != "plugin")
