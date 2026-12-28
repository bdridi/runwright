"""What runwright's Claude Code sessions cost: the run workers, interactive shaping and steering.

Each session log is filed once and for all according to its first prompt (its owner):
- `run:<id>`: a worker; its prompt holds `--run <id> --unit <key>` and `play the role <role>`;
- an agent address (`first-mate`, `captain:...`): steering; its prompt holds `Your mailbox address is <address>.`;
- `shaping`: a director's session opened by `/runwright:shape`; each run it opens (`Workspace <id> on branch`)
  has its slice there, from the previous `publish` (or the start) up to its own (`Run <id> done.`), or up to now;
- empty: a session foreign to runwright, never priced nor read again.
A log is only priced again if its write time has changed, or if a line it left without a dollar is of a model whose price
is known since; its lines (one per model and per day) are then replaced as a block. The dollar is an equivalent at the
API rate (`pricing`).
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
END_OF_TIME = "~"  # after any ISO instant: the slice of a shaping not yet published runs up to now


def collect(store, root: Path = transcripts.ROOT, since: float | None = None) -> list[str]:
    """Price the logs written since `since` (by default: the first run) that have moved or whose model has gained a
    price; return what was done."""
    done, gained_a_price = [], _logs_that_gained_a_price(store)
    for path in transcripts.journals(root, _first_run_instant(store) if since is None else since):
        done += _collect_journal(store, path, str(path) in gained_a_price)
    return done


def _logs_that_gained_a_price(store) -> set[str]:
    """The logs with a line left without a dollar, whose model has a price today."""
    return {row["source"] for row in store.unpriced_costs() if pricing.has_price(row["model"])}


# ---------- one log ----------

def _collect_journal(store, path: Path, gained_a_price: bool) -> list[str]:
    mtime = path.stat().st_mtime
    seen = store.cost_session(str(path))
    if seen and (not seen["owner"] or (seen["mtime"] == mtime and not gained_a_price)):
        return []
    owner = seen["owner"] if seen else _owner_of(store, path)
    if owner is None:
        return []  # no first message yet: it will be filed on the next round
    if owner:
        store.replace_costs(str(path), _rows(store, path, owner))
    store.save_cost_session(str(path), owner, mtime)
    return [f"costed {path.name} ({owner})"] if owner else []


def _owner_of(store, path: Path) -> str | None:
    """The owner of a log according to its first prompt; None if it has none yet."""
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
    """The cost lines of a log: its answers grouped by attribution, model and day."""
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
    """The slices of a shaping session: each opened run, with the answers of its slice."""
    published = dict((run_id, at) for at, run_id in transcripts.marks(path, PUBLISHED))
    responses, start, slices = transcripts.responses(path), "", []
    for _, run_id in transcripts.marks(path, OPENED):
        end = published.get(run_id, END_OF_TIME)
        if store.load_run(run_id):
            slices.append((run_id, [response for response in responses if start < response["at"] <= end]))
        start = end
    return slices


# ---------- the grouping ----------

def _grouped(responses: list[dict], attribution: dict) -> list[dict]:
    """One line per model and per day: tokens per type, dollars (None if a price is missing), number of answers."""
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
    """The instant of the first run: older logs have nothing to do with runwright."""
    first = store.first_run_at()
    if not first:
        return datetime.now().timestamp()
    return datetime.fromisoformat(first.replace("Z", "+00:00")).timestamp()
