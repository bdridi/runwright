"""The release on merge: the fragments of `changes/` become a version (docs/architecture.md §8.3).

A PR never writes the version: it adds `changes/<fix|feat>-<issue>-<slug>.md` (the note, in English).
On merge to `main`, the GitHub action `release` calls `bin/release`: the version goes up (minor if there is a `feat`,
else patch), the section `## X.Y.Z` enters at the top of the plugin's `release.md`, the fragments leave; the action commits, tags
`vX.Y.Z` and publishes the GitHub release with these notes.

The version and the notes are those of the plugin's folder, `plugins/runwright/`; this module stays outside it (ADR 0012).

    release(root) -> (version, notes) | None    # root: the repository's; None: no fragment, nothing to release
"""

import json
import re
from pathlib import Path

FRAGMENT = re.compile(r"^(fix|feat)-(?:(\d+)-)?([a-z0-9][a-z0-9-]*)\.md$")
HEADINGS = {"feat": "Features", "fix": "Fixes"}


def release(root: Path):
    """Release a version from the fragments of `root/changes/`; return (version, notes), or None without a fragment."""
    fragments = _fragments(root / "changes")
    if not fragments:
        return None
    plugin = root / "plugins" / "runwright"
    manifest = plugin / ".claude-plugin" / "plugin.json"
    text = manifest.read_text()
    version = bump(json.loads(text)["version"], minor=any(kind == "feat" for kind, _, _ in fragments))
    notes = _notes(fragments)
    _prepend(plugin / "release.md", f"## {version}\n\n{notes}\n")
    manifest.write_text(re.sub(r'("version"\s*:\s*)"[^"]*"', rf'\g<1>"{version}"', text, count=1))  # the rest intact
    for _, _, path in fragments:
        path.unlink()
    return version, notes


def bump(version: str, minor: bool) -> str:
    major, middle, patch = (int(part) for part in version.split("."))
    return f"{major}.{middle + 1}.0" if minor else f"{major}.{middle}.{patch + 1}"


def _fragments(folder: Path) -> list:
    """(kind, note, path) of each fragment, in the order of the names; a name out of format is refused."""
    found = []
    for path in sorted(folder.glob("*.md")) if folder.is_dir() else []:
        if path.name == "README.md":
            continue
        match = FRAGMENT.match(path.name)
        if not match:
            raise ValueError(f"{path.name}: a fragment is named <fix|feat>-<issue>-<slug>.md (or <fix|feat>-<slug>.md)")
        issue = match.group(2)
        found.append((match.group(1), _with_issue(path.read_text().strip(), issue), path))
    return found


def _with_issue(note: str, issue: str | None) -> str:
    first, _, rest = note.partition("\n")
    first = first if not issue or f"#{issue}" in first else f"{first} (#{issue})"
    return f"{first}\n{rest}".rstrip() if rest else first


def _notes(fragments: list) -> str:
    sections = []
    for kind, heading in HEADINGS.items():
        notes = [note for found, note, _ in fragments if found == kind]
        if notes:
            bullets = "\n".join(_bullet(note) for note in notes)
            sections.append(f"### {heading}\n\n{bullets}")
    return "\n\n".join(sections)


def _bullet(note: str) -> str:
    lines = note.splitlines()
    return "\n".join([f"- {lines[0].removeprefix('- ')}"] + [f"  {line}" if line else "" for line in lines[1:]])


def _prepend(path: Path, section: str) -> None:
    text = path.read_text() if path.is_file() else "# Release notes\n"
    title, _, rest = text.partition("\n")
    path.write_text(f"{title}\n\n{section}\n{rest.lstrip()}")
