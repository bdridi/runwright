"""The doctor's report kept on the machine, `~/.runwright/doctor.json`: the dashboard reads it instead of running the
doctor.

It holds `captured_at` and `checks`, each check as the doctor returns it (`status`, `scope`, `name`, `detail`,
`fix`), in its order. This module alone writes and reads it; it imports neither the doctor nor an adapter, so that the
dashboard server may import it (ADR 0003, decision 1).
"""

import dataclasses
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from runwright.config import runwright_home


def default_path() -> Path:
    """The report file: `~/.runwright/doctor.json`."""
    return runwright_home() / "doctor.json"


def write(checks: list, path: Path | None = None, now: datetime | None = None) -> bool:
    """Note these checks, in one go (the reader never sees a half-written file). False if nothing is written:
    runwright's folder does not exist (it is never created here) or the write fails; it never raises."""
    path = Path(path or default_path())
    if not path.parent.is_dir():
        return False
    captured = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat(timespec="seconds")
    return replace_file(path, json.dumps({"captured_at": captured, "checks": [dataclasses.asdict(c) for c in checks]}))


def read(path: Path) -> dict | None:
    """The last noted report; None if it is missing or cannot be read."""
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
    """Write `text` in one go (a draft then a rename); false if the write fails."""
    draft = path.with_name(f"{path.name}.tmp")
    try:
        draft.write_text(text, encoding="utf-8")
        os.replace(draft, path)
    except OSError:
        return False
    return True


def is_due(path: Path, now: datetime, every_seconds: float) -> bool:
    """True without a readable report, or when the last one is `every_seconds` old or more."""
    noted = read(path)
    return noted is None or (now - datetime.fromisoformat(noted["captured_at"])).total_seconds() >= every_seconds
