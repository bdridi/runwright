"""Les issues prêtes qui attendent de démarrer, `~/.runwright/waiting.json` : le monitor l'écrit, le dashboard le lit
(ADR 0007).

Il porte `captured_at` et `waiting`, une ligne `{project, issue, title, url, workflow}` par issue, dans l'ordre à
afficher. Ce module seul l'écrit et le relit ; il n'importe ni le monitor ni un adapter, pour que le serveur du
dashboard puisse l'importer.
"""

import json
from datetime import datetime, timezone
from pathlib import Path

from runwright.config import runwright_home
from runwright.doctor_report import replace_file


def default_path() -> Path:
    """Le fichier de l'instantané : `~/.runwright/waiting.json`."""
    return runwright_home() / "waiting.json"


def write(rows: list[dict], path: Path | None = None, now: datetime | None = None) -> bool:
    """Note ces lignes, d'un coup. Faux si rien n'est écrit : le dossier de runwright n'existe pas (il n'est jamais créé
    ici) ou l'écriture échoue."""
    path = Path(path or default_path())
    if not path.parent.is_dir():
        return False
    captured = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat(timespec="seconds")
    return replace_file(path, json.dumps({"captured_at": captured, "waiting": rows}))


def read(path: Path) -> dict | None:
    """Le dernier instantané ; None s'il manque ou ne se lit pas : la file est alors inconnue, pas vide."""
    try:
        noted = json.loads(Path(path).read_text(encoding="utf-8"))
        datetime.fromisoformat(noted["captured_at"])
        rows = noted["waiting"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not isinstance(rows, list):
        return None
    return {**noted, "waiting": [row for row in rows if isinstance(row, dict)]}
