"""The quota of the Claude subscription: the used share of the 5-hour and 7-day windows, and when they start again.

Claude Code sends its statusline, on standard input, a JSON whose `rate_limits` holds these windows
(`used_percentage`, or `utilization`; `resets_at` in seconds or milliseconds); it is the only way that gives this
figure. `runwright statusline`, passed to the sessions runwright launches (first-mate, captains), notes it in
`~/.runwright/capacity/claude.json`, then runs the statusline of the user's settings with the same input (another
tool's thus keeps getting its figures) and returns its display, failing that a short line. It never raises.
The quota is global to the account: it is a gauge, not a cost that can be attributed to a run.
"""

import json
import os
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

WINDOWS = {"five_hour": "5h", "seven_day": "7d"}
STALE_AFTER = timedelta(minutes=45)  # beyond that, the figure is dated: no runwright session has run since
CHAIN_TIMEOUT_SECONDS = 5
MILLISECONDS_FROM = 1e10  # an instant beyond this is in milliseconds
SELF = "runwright statusline"
SETTINGS = json.dumps({"statusLine": {"type": "command", "command": SELF}})  # for `claude --settings`


def default_path() -> Path:
    """Claude's quota file: `~/.runwright/capacity/claude.json`."""
    from runwright.config import runwright_home
    return runwright_home() / "capacity" / "claude.json"


def statusline(payload: str, path: Path, config_dir: Path | None = None, now: str | None = None) -> str:
    """Note the windows of Claude Code's JSON, then return the display of the user's statusline, or ours."""
    windows = _windows_of(_rate_limits_in(payload))
    if windows:
        _record(path, windows, now or datetime.now(timezone.utc).isoformat())
    return _users_statusline(payload, config_dir) or " · ".join(
        f"{WINDOWS[name]} {round(window['used_percent'])}%" for name, window in windows.items())


def read(path: Path, now: str | None = None) -> dict | None:
    """The last noted quota, `stale` if it is more than 45 minutes old; None if nothing was ever noted."""
    try:
        noted = json.loads(Path(path).read_text(encoding="utf-8"))
        captured = datetime.fromisoformat(noted["captured_at"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    moment = datetime.fromisoformat(now) if now else datetime.now(timezone.utc)
    return {**noted, "stale": moment - captured > STALE_AFTER}


# ---------- the details ----------

def _rate_limits_in(payload: str):
    try:
        found = json.loads(payload)
    except ValueError:
        return None
    return found.get("rate_limits") if isinstance(found, dict) else None


def _windows_of(rate_limits) -> dict:
    if not isinstance(rate_limits, dict):
        return {}
    found = {name: _window(rate_limits.get(name)) for name in WINDOWS}
    return {name: window for name, window in found.items() if window}


def _window(raw) -> dict | None:
    if not isinstance(raw, dict):
        return None
    used = raw.get("used_percentage", raw.get("utilization"))
    if isinstance(used, bool) or not isinstance(used, (int, float)):
        return None
    return {"used_percent": float(min(100, max(0, used))), "resets_at": _instant(raw.get("resets_at"))}


def _instant(moment) -> str:
    """The reset instant in ISO UTC; empty if it is neither a number (seconds or milliseconds) nor a date."""
    try:
        if isinstance(moment, str) and not moment.strip().replace(".", "", 1).isdigit():
            return datetime.fromisoformat(moment.replace("Z", "+00:00")).astimezone(timezone.utc).isoformat()
        seconds = float(moment)
        return datetime.fromtimestamp(seconds / 1000 if seconds > MILLISECONDS_FROM else seconds, timezone.utc).isoformat()
    except (TypeError, ValueError, OverflowError, OSError):
        return ""


def _record(path: Path, windows: dict, now: str) -> None:
    try:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps({"captured_at": now, "windows": windows}), encoding="utf-8")
    except OSError:  # an unreadable folder only costs this figure: the statusline goes on
        pass


def _users_statusline(payload: str, config_dir: Path | None) -> str:
    """The display of the statusline of the user's settings; empty if they have none, if it is ours, or if it
    fails."""
    command = _users_command(config_dir)
    if not command or SELF in command:
        return ""
    try:
        done = subprocess.run(command, shell=True, input=payload, capture_output=True, text=True,
                              timeout=CHAIN_TIMEOUT_SECONDS)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return done.stdout.rstrip("\n") if done.returncode == 0 else ""


def _users_command(config_dir: Path | None) -> str:
    folder = Path(config_dir or os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    try:
        status_line = json.loads((folder / "settings.json").read_text(encoding="utf-8")).get("statusLine")
    except (OSError, ValueError, AttributeError):
        return ""
    if isinstance(status_line, dict) and status_line.get("type") == "command":
        return status_line.get("command") or ""
    return ""
