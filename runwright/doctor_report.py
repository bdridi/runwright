"""Le rapport du doctor gardé sur la machine, `~/.runwright/doctor.json` : le dashboard le lit au lieu de lancer le doctor.

Il porte `captured_at` et `checks`, chaque contrôle tel que le doctor le rend (`status`, `scope`, `name`, `detail`,
`fix`), dans son ordre. Ce module seul l'écrit et le relit ; il n'importe ni le doctor ni un adapter, pour que le
serveur du dashboard puisse l'importer (ADR 0003, décision 1).
"""

import dataclasses
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from runwright.config import runwright_home


def default_path() -> Path:
    """Le fichier du rapport : `~/.runwright/doctor.json`."""
    return runwright_home() / "doctor.json"


def write(checks: list, path: Path | None = None, now: datetime | None = None) -> bool:
    """Note ces contrôles, d'un coup (le lecteur ne voit jamais un fichier à moitié écrit). Faux si rien n'est écrit :
    le dossier de runwright n'existe pas (il n'est jamais créé ici) ou l'écriture échoue ; elle ne lève jamais."""
    path = Path(path or default_path())
    if not path.parent.is_dir():
        return False
    captured = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat(timespec="seconds")
    return replace_file(path, json.dumps({"captured_at": captured, "checks": [dataclasses.asdict(c) for c in checks]}))


def read(path: Path) -> dict | None:
    """Le dernier rapport noté ; None s'il manque ou ne se lit pas."""
    try:
        noted = json.loads(Path(path).read_text(encoding="utf-8"))
        datetime.fromisoformat(noted["captured_at"])
        checks = noted["checks"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not isinstance(checks, list):
        return None
    return {**noted, "checks": [check for check in checks if isinstance(check, dict)]}


def replace_file(path: Path, text: str) -> bool:
    """Écrit `text` d'un coup (un brouillon puis un renommage) ; faux si l'écriture échoue."""
    draft = path.with_name(f"{path.name}.tmp")
    try:
        draft.write_text(text, encoding="utf-8")
        os.replace(draft, path)
    except OSError:
        return False
    return True


def is_due(path: Path, now: datetime, every_seconds: float) -> bool:
    """Vrai sans rapport lisible, ou quand le dernier a `every_seconds` ou plus."""
    noted = read(path)
    return noted is None or (now - datetime.fromisoformat(noted["captured_at"])).total_seconds() >= every_seconds
