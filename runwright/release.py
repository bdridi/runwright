"""La release au merge : les fragments de `changes/` deviennent une version (docs/architecture.md §8.3).

Une PR n'écrit jamais la version : elle ajoute `changes/<fix|feat>-<issue>-<slug>.md` (la note, en anglais).
Au merge sur `main`, l'action GitHub `release` appelle `bin/release` : la version monte (minor s'il y a un `feat`,
sinon patch), la section `## X.Y.Z` entre en tête de `release.md`, les fragments partent ; l'action commite, tague
`vX.Y.Z` et publie la release GitHub avec ces notes.

    release(root) -> (version, notes) | None    # None : aucun fragment, rien à sortir
"""

import json
import re
from pathlib import Path

FRAGMENT = re.compile(r"^(fix|feat)-(?:(\d+)-)?([a-z0-9][a-z0-9-]*)\.md$")
HEADINGS = {"feat": "Features", "fix": "Fixes"}


def release(root: Path):
    """Sort une version des fragments de `root/changes/` ; rend (version, notes), ou None sans fragment."""
    fragments = _fragments(root / "changes")
    if not fragments:
        return None
    plugin = root / ".claude-plugin" / "plugin.json"
    text = plugin.read_text()
    version = bump(json.loads(text)["version"], minor=any(kind == "feat" for kind, _, _ in fragments))
    notes = _notes(fragments)
    _prepend(root / "release.md", f"## {version}\n\n{notes}\n")
    plugin.write_text(re.sub(r'("version"\s*:\s*)"[^"]*"', rf'\g<1>"{version}"', text, count=1))  # le reste intact
    for _, _, path in fragments:
        path.unlink()
    return version, notes


def bump(version: str, minor: bool) -> str:
    major, middle, patch = (int(part) for part in version.split("."))
    return f"{major}.{middle + 1}.0" if minor else f"{major}.{middle}.{patch + 1}"


def _fragments(folder: Path) -> list:
    """(genre, note, chemin) de chaque fragment, dans l'ordre des noms ; un nom hors format est refusé."""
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
