"""The backlog labels a project declares: the line its agents read, the capability labels a shaping creates."""

from pathlib import Path

from runwright import specs

CAPABILITY = "capability:"


def prefixes(config: dict) -> list[str]:
    """The label prefixes of the project's backlog (`[backlog] label_prefixes`); none by default."""
    return list((config.get("backlog") or {}).get("label_prefixes") or [])


def line(config: dict) -> str:
    """The line every agent reads about backlog labels; "" when the project declares none."""
    declared = prefixes(config)
    if not declared:
        return ""
    listed = ", ".join(f"`{prefix}`" for prefix in declared)
    return (f"Backlog labels: use only the repo's existing labels with the prefixes {listed} "
            f"([backlog] label_prefixes), never create one; list them with "
            f"`gh label list --repo <project> --search <prefix>`.")


def capability_labels(config: dict, home: Path) -> list[str]:
    """`capability:<slug>` for each capability spec of the home folder; [] unless `capability:` is declared."""
    if CAPABILITY not in prefixes(config):
        return []
    folder = Path(home) / specs.root(config) / "capabilities"
    return sorted(f"{CAPABILITY}{path.stem}" for path in folder.glob("*.md"))
