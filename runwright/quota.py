"""Le quota de l'abonnement Claude : la part utilisée des fenêtres de 5 heures et de 7 jours, et quand elles repartent.

Claude Code envoie à sa statusline, sur l'entrée standard, un JSON dont `rate_limits` porte ces fenêtres
(`used_percentage`, ou `utilization` ; `resets_at` en secondes ou millisecondes) ; c'est la seule voie qui donne ce
chiffre. `runwright statusline`, passée aux sessions que runwright lance (first-mate, captains), le note dans
`~/.runwright/capacity/claude.json`, puis lance la statusline des réglages de l'utilisateur avec la même entrée (celle d'Orca
continue ainsi de lui poster ses chiffres) et rend son affichage, à défaut une ligne courte. Elle ne lève jamais.
Le quota est global au compte : c'est une jauge, pas un coût attribuable à un run.
"""

import json
import os
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

WINDOWS = {"five_hour": "5h", "seven_day": "7d"}
STALE_AFTER = timedelta(minutes=45)  # au-delà, le chiffre date : aucune session de runwright n'a tourné depuis
CHAIN_TIMEOUT_SECONDS = 5
MILLISECONDS_FROM = 1e10  # un instant au-delà est en millisecondes
SELF = "runwright statusline"
SETTINGS = json.dumps({"statusLine": {"type": "command", "command": SELF}})  # pour `claude --settings`


def default_path() -> Path:
    """Le fichier du quota de Claude : `~/.runwright/capacity/claude.json`."""
    from runwright.config import runwright_home
    return runwright_home() / "capacity" / "claude.json"


def statusline(payload: str, path: Path, config_dir: Path | None = None, now: str | None = None) -> str:
    """Note les fenêtres du JSON de Claude Code, puis rend l'affichage de la statusline de l'utilisateur, ou la nôtre."""
    windows = _windows_of(_rate_limits_in(payload))
    if windows:
        _record(path, windows, now or datetime.now(timezone.utc).isoformat())
    return _users_statusline(payload, config_dir) or " · ".join(
        f"{WINDOWS[name]} {round(window['used_percent'])}%" for name, window in windows.items())


def read(path: Path, now: str | None = None) -> dict | None:
    """Le dernier quota noté, `stale` s'il date de plus de 45 minutes ; None si rien n'a jamais été noté."""
    try:
        noted = json.loads(Path(path).read_text(encoding="utf-8"))
        captured = datetime.fromisoformat(noted["captured_at"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    moment = datetime.fromisoformat(now) if now else datetime.now(timezone.utc)
    return {**noted, "stale": moment - captured > STALE_AFTER}


# ---------- les détails ----------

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
    """L'instant de remise à zéro en ISO UTC ; vide s'il n'est ni un nombre (secondes ou millisecondes) ni une date."""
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
    except OSError:  # un dossier illisible ne coûte que ce chiffre : la statusline continue
        pass


def _users_statusline(payload: str, config_dir: Path | None) -> str:
    """L'affichage de la statusline des réglages de l'utilisateur ; vide s'il n'en a pas, si c'est la nôtre, ou si elle
    échoue."""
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
