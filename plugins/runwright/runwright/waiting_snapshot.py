"""The ready issues waiting to start, `~/.runwright/waiting.json`: the monitor writes it, the dashboard reads it
(ADR 0007).

It holds `captured_at` and `waiting`, one row `{project, issue, title, url, workflow, family, trust, blockers}` per
issue, in the order to display. `blockers` are the open issues that block it, `{issue, title, not_ready}` each,
`not_ready` when only the director can move that one. `trust` is `{level, source}`, the level the run is expected to
start with, `source` being `issue`, `mission`, `default` or `run`; None when that level does not exist. This module
alone writes and reads it; it imports neither the monitor nor an adapter, so that the dashboard server may import it.
"""

import json
from datetime import datetime, timezone
from pathlib import Path

from runwright.config import runwright_home
from runwright.doctor_report import replace_file


def default_path() -> Path:
    """The snapshot file: `~/.runwright/waiting.json`."""
    return runwright_home() / "waiting.json"


def write(rows: list[dict], path: Path | None = None, now: datetime | None = None) -> bool:
    """Note these rows, in one go. False if nothing is written: runwright's folder does not exist (it is never created
    here) or the write fails."""
    path = Path(path or default_path())
    if not path.parent.is_dir():
        return False
    captured = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat(timespec="seconds")
    return replace_file(path, json.dumps({"captured_at": captured, "waiting": rows}))


def read(path: Path) -> dict | None:
    """The last snapshot; None if it is missing or cannot be read: the queue is then unknown, not empty."""
    try:
        noted = json.loads(Path(path).read_text(encoding="utf-8"))
        datetime.fromisoformat(noted["captured_at"])
        rows = noted["waiting"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not isinstance(rows, list):
        return None
    return {**noted, "waiting": [row for row in rows if isinstance(row, dict)]}
