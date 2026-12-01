"""Les journaux de Claude Code : ce qu'une session a dit et ce que chaque réponse a consommé.

Claude Code écrit chaque session dans `~/.claude/projects/<dossier>/<session>.jsonl`, le dossier étant le chemin où la
session a été lancée, tout caractère hors lettres et chiffres devenu `-` ; ses sous-agents sont écrits à côté, dans
`<session>/subagents/*.jsonl`. Une même réponse est écrite sur plusieurs lignes : on garde la dernière par `message.id`.

Le module ne fait que lire ; un journal illisible ou une ligne mal formée sont sautés.
"""

import json
import re
from pathlib import Path

ROOT = Path.home() / ".claude" / "projects"
SYNTHETIC = "<synthetic>"  # les réponses fabriquées par Claude Code lui-même : aucun appel au modèle


def folder_name(path: str) -> str:
    """Le nom du dossier des journaux d'une session lancée dans `path`."""
    return re.sub(r"[^A-Za-z0-9]", "-", str(path))


def journals(root: Path, since: float) -> list[Path]:
    """Les journaux de session (pas ceux des sous-agents) écrits depuis l'instant `since` (secondes epoch)."""
    found = []
    for path in sorted(Path(root).glob("*/*.jsonl")):
        try:
            if path.stat().st_mtime >= since:
                found.append(path)
        except OSError:
            continue
    return found


def first_prompt(path: Path) -> str | None:
    """Le texte du premier message de l'utilisateur ; None tant que la session n'en a pas écrit."""
    for record in _records(path):
        if record.get("type") == "user":
            return _text_of(record["message"].get("content"))
    return None


def responses(path: Path) -> list[dict]:
    """Les réponses du modèle de la session et de ses sous-agents, une par message, dans l'ordre du temps."""
    found = {}
    for journal in [path, *sorted(path.with_suffix("").glob("subagents/*.jsonl"))]:
        for record in _records(journal):
            response = _response_of(record)
            if response:
                found[response["id"]] = response
    return sorted(found.values(), key=lambda response: response["at"])


def marks(path: Path, pattern: str) -> list[tuple[str, str]]:
    """Où le motif apparaît dans les messages de l'utilisateur (résultats d'outil compris) : (instant, premier groupe)."""
    found = []
    for record in _records(path):
        if record.get("type") == "user":
            found += [(record.get("timestamp", ""), match.group(1))
                      for match in re.finditer(pattern, _text_of(record["message"].get("content")))]
    return found


# ---------- les détails ----------

def _records(path: Path):
    try:
        with open(path, encoding="utf-8") as lines:
            for line in lines:
                try:
                    record = json.loads(line)
                except ValueError:
                    continue
                if isinstance(record, dict) and isinstance(record.get("message"), dict):
                    yield record
    except OSError:
        return


def _response_of(record: dict) -> dict | None:
    message = record["message"]
    if record.get("type") != "assistant" or not message.get("usage") or message.get("model") in (None, SYNTHETIC):
        return None
    return {"id": message.get("id") or record.get("uuid"), "model": message["model"], "at": record.get("timestamp", ""),
            "usage": message["usage"], "speed": message["usage"].get("speed")}


def _text_of(content) -> str:
    """Le texte d'un contenu de message : une chaîne, ou les textes de ses blocs (résultats d'outil compris)."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(_text_of(block.get("text", block.get("content"))) for block in content if isinstance(block, dict))
    return ""
