"""Where Claude Code has installed a plugin, read from its own list of installed plugins (ADR 0013)."""

import json
import os
from pathlib import Path


class NotInstalled(Exception):
    """Why a plugin gives no folder, and what to do about it."""

    def __init__(self, finding: str, remedy: str):
        super().__init__(finding)
        self.finding, self.remedy = finding, remedy


def folder(plugin: str) -> Path:
    """The folder of the version installed for the user of a plugin, named `<plugin>` or `<plugin>@<marketplace>`."""
    listed = _listed_as(plugin)
    if not listed:
        raise _not_installed(plugin)
    if len(listed) > 1:
        raise _several(plugin, list(listed))
    [(plugin_id, entries)] = listed.items()
    path = next((entry["installPath"] for entry in entries if entry["scope"] == "user"), None)
    if path is None:
        raise _for_a_project_only(plugin, plugin_id)
    return Path(path)


def _listed_as(plugin: str) -> dict[str, list[dict]]:
    """The plugins of the list that go by this name and have an entry, under their `<plugin>@<marketplace>`."""
    listed = {plugin_id: entries for plugin_id, entries in _installed().items()
              if _is_named(plugin_id, plugin) and entries != []}
    if not all(_well_formed(entries) for entries in listed.values()):
        raise _unreadable()
    return listed


def _installed() -> dict:
    """The plugins of Claude Code's list; a list that is not there holds none."""
    try:
        content = json.loads(_list_file().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        raise _unreadable() from None
    if not (isinstance(content, dict) and content.get("version") == 2 and isinstance(content.get("plugins"), dict)):
        raise _unreadable()
    return content["plugins"]


def _well_formed(entries) -> bool:
    return isinstance(entries, list) and all(
        isinstance(entry, dict) and isinstance(entry.get("scope"), str) and isinstance(entry.get("installPath"), str)
        for entry in entries)


def _list_file() -> Path:
    claude = os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude"
    return Path(claude) / "plugins" / "installed_plugins.json"


def _is_named(plugin_id: str, plugin: str) -> bool:
    return plugin in (plugin_id, plugin_id.partition("@")[0])


def _not_installed(plugin: str) -> NotInstalled:
    name, _, marketplace = plugin.partition("@")
    command = f"claude plugin install {name}@{marketplace or '<marketplace>'}"
    return NotInstalled(f"the plugin '{plugin}' is not installed",
                        f"install it in Claude Code ({command}), or remove the entry")


def _for_a_project_only(plugin: str, plugin_id: str) -> NotInstalled:
    return NotInstalled(f"the plugin '{plugin}' is installed for a project only",
                        f"install it for the user (claude plugin install {plugin_id}), or remove the entry")


def _several(plugin: str, plugin_ids: list[str]) -> NotInstalled:
    number, names = ("two", "two names") if len(plugin_ids) == 2 else (str(len(plugin_ids)), "names")
    return NotInstalled(f"{number} installed plugins are named '{plugin}' ({', '.join(plugin_ids)})",
                        f"write one of these {names} before the ':'")


def _unreadable() -> NotInstalled:
    return NotInstalled(f"Claude Code's list of installed plugins cannot be read ({_list_file()})",
                        "check that file (Runwright reads its version 2), or name a path")
