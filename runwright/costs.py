"""Ce que coûtent les sessions de Claude Code de runwright : les workers des runs, le shaping interactif et le pilotage.

Chaque journal de session est rangé une fois pour toutes d'après son premier prompt (son propriétaire) :
- `run:<id>` : un worker ; son prompt porte `--run <id> --unit <clé>` et `play the role <rôle>` ;
- une adresse d'agent (`first-mate`, `captain:...`) : le pilotage ; son prompt porte `Your mailbox address is <adresse>.` ;
- `shaping` : une session du director ouverte par `/runwright:shape` ; chaque run qu'elle ouvre (`Workspace <id> on branch`)
  y a sa tranche, depuis le `publish` précédent (ou le début) jusqu'au sien (`Run <id> done.`), ou jusqu'à maintenant ;
- vide : une session étrangère à runwright, jamais chiffrée ni relue.
Un journal n'est rechiffré que si son instant d'écriture a changé ; ses lignes (une par modèle et par jour) sont alors
remplacées d'un bloc. Le dollar est un équivalent au tarif de l'API (`pricing`).
"""

import re
from datetime import datetime
from pathlib import Path

from runwright import pricing, transcripts

WORKER = re.compile(r"--run (\S+) --unit (\S+)")
ROLE = re.compile(r"play the role (\S+?)\.")
AGENT = re.compile(r"Your mailbox address is (first-mate|captain:.+?)\.\s")
SHAPE_COMMAND = "<command-name>/runwright:shape</command-name>"
OPENED = r"Workspace (\S+) on branch"
PUBLISHED = r"Run (\S+) done\. Published"
SHAPING = "shaping"
END_OF_TIME = "~"  # après tout instant ISO : la tranche d'un shaping pas encore publié court jusqu'à maintenant


def collect(store, root: Path = transcripts.ROOT, since: float | None = None) -> list[str]:
    """Chiffre les journaux écrits depuis `since` (par défaut : le premier run) qui ont bougé ; rend ce qui a été fait."""
    done = []
    for path in transcripts.journals(root, _first_run_instant(store) if since is None else since):
        done += _collect_journal(store, path)
    return done


# ---------- un journal ----------

def _collect_journal(store, path: Path) -> list[str]:
    mtime = path.stat().st_mtime
    seen = store.cost_session(str(path))
    if seen and (not seen["owner"] or seen["mtime"] == mtime):
        return []
    owner = seen["owner"] if seen else _owner_of(store, path)
    if owner is None:
        return []  # pas encore de premier message : il sera rangé au prochain tour
    if owner:
        store.replace_costs(str(path), _rows(store, path, owner))
    store.save_cost_session(str(path), owner, mtime)
    return [f"costed {path.name} ({owner})"] if owner else []


def _owner_of(store, path: Path) -> str | None:
    """Le propriétaire d'un journal d'après son premier prompt ; None s'il n'en a pas encore."""
    prompt = transcripts.first_prompt(path)
    if prompt is None:
        return None
    worker, agent = WORKER.search(prompt), AGENT.search(prompt)
    if worker:
        return f"run:{worker.group(1)}" if store.load_run(worker.group(1)) else ""
    if agent:
        return agent.group(1)
    return SHAPING if SHAPE_COMMAND in prompt else ""


def _rows(store, path: Path, owner: str) -> list[dict]:
    """Les lignes de coût d'un journal : ses réponses regroupées par attribution, modèle et jour."""
    if owner == SHAPING:
        return [row for run_id, responses in _shaping_slices(store, path) for row in
                _grouped(responses, {"run_id": run_id, "node": SHAPING, "role": "director"})]
    if owner.startswith("run:"):
        return _grouped(transcripts.responses(path), _worker_attribution(path, owner))
    return _grouped(transcripts.responses(path), {"agent": owner, "role": owner.split(":")[0]})


def _worker_attribution(path: Path, owner: str) -> dict:
    prompt = transcripts.first_prompt(path) or ""
    unit = WORKER.search(prompt).group(2)
    role = ROLE.search(prompt)
    return {"run_id": owner.removeprefix("run:"), "unit": unit, "node": (unit.split(":") + [""])[1],
            "role": role.group(1) if role else ""}


def _shaping_slices(store, path: Path) -> list[tuple[str, list[dict]]]:
    """Les tranches d'une session de shaping : chaque run ouvert, avec les réponses de sa tranche."""
    published = dict((run_id, at) for at, run_id in transcripts.marks(path, PUBLISHED))
    responses, start, slices = transcripts.responses(path), "", []
    for _, run_id in transcripts.marks(path, OPENED):
        end = published.get(run_id, END_OF_TIME)
        if store.load_run(run_id):
            slices.append((run_id, [response for response in responses if start < response["at"] <= end]))
        start = end
    return slices


# ---------- le regroupement ----------

def _grouped(responses: list[dict], attribution: dict) -> list[dict]:
    """Une ligne par modèle et par jour : tokens par type, dollars (None si un prix manque), nombre de réponses."""
    rows: dict[tuple[str, str], dict] = {}
    for response in responses:
        key = (response["model"], response["at"][:10])
        row = rows.setdefault(key, _empty_row(attribution, *key))
        _add(row, response)
    return list(rows.values())


def _empty_row(attribution: dict, model: str, day: str) -> dict:
    return {"run_id": None, "agent": None, "unit": "", "node": "", "role": "", **attribution, "model": model,
            "day": day, "tokens_in": 0, "tokens_out": 0, "cache_read": 0, "cache_write": 0, "usd": 0.0,
            "responses": 0, "at": ""}


def _add(row: dict, response: dict) -> None:
    tokens = pricing.tokens_of(response["usage"])
    usd = pricing.dollars(response["model"], tokens, response["speed"])
    row["tokens_in"] += tokens["input"]
    row["tokens_out"] += tokens["output"]
    row["cache_read"] += tokens["cache_read"]
    row["cache_write"] += tokens["cache_write_5m"] + tokens["cache_write_1h"]
    row["usd"] = None if usd is None or row["usd"] is None else row["usd"] + usd
    row["responses"] += 1
    row["at"] = max(row["at"], response["at"])


def _first_run_instant(store) -> float:
    """L'instant du premier run : les journaux plus anciens n'ont rien à voir avec runwright."""
    first = store.first_run_at()
    if not first:
        return datetime.now().timestamp()
    return datetime.fromisoformat(first.replace("Z", "+00:00")).timestamp()
