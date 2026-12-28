"""Where Claude Code has installed a plugin, read from its own list of installed plugins (ADR 0013)."""

import json
import os
from pathlib import Path


def folder(plugin: str) -> Path:
    """The folder of the version installed for the user of a plugin, named `<plugin>` or `<plugin>@<marketplace>`."""
    entries = next(entries for plugin_id, entries in _installed().items() if _is_named(plugin_id, plugin))
    return Path(next(entry["installPath"] for entry in entries if entry["scope"] == "user"))


def _installed() -> dict[str, list[dict]]:
    return json.loads(_list_file().read_text(encoding="utf-8"))["plugins"]


def _list_file() -> Path:
    claude = os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude"
    return Path(claude) / "plugins" / "installed_plugins.json"


def _is_named(plugin_id: str, plugin: str) -> bool:
    return plugin in (plugin_id, plugin_id.partition("@")[0])
