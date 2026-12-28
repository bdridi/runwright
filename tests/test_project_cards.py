"""#143: the project cards of the sidebar. The page runs in `node`, as for English (#139)."""

import re
import shutil
import sqlite3
import unittest

from runwright.dashboard import server
from tests.test_dashboard import SCHEMA
from tests.test_dashboard_english import EMPTY_OVERVIEW, PAGE, _play, _words

ORCHARD, BAKERY = "acme/orchard-specs", "acme/bakery"
ALIASES = {ORCHARD: "orchard", BAKERY: "bakery"}


def _runs(project: str, running: int = 0, needing: int = 0) -> list[dict]:
    """The live runs of a project: those running, then those waiting for a decision."""
    statuses = ["running"] * running + ["escalated"] * needing
    return [{"id": f"{project}-{i}", "project": project, "status": status} for i, status in enumerate(statuses)]


def _overview(*live, **values) -> dict:
    """The overview of these live runs, with the aliases of the registry."""
    runs = [run for group in live for run in group]
    escalations = [{"run": run["id"], "project": run["project"]} for run in runs if run["status"] == "escalated"]
    return {**EMPTY_OVERVIEW, "projects": [ORCHARD, BAKERY], "aliases": ALIASES, "live": runs,
            "escalations": escalations, **values}


def _sidebar(overview: dict, chosen: str = "all") -> list[str]:
    """The cards of the sidebar, in order, this project chosen."""
    painted = _play(f"project = '{chosen}'; paintSide(); return elements['all-projects'].innerHTML + elements.projects.innerHTML;",
                    overview)
    return re.findall(r"<button\b.*?</button>", painted, re.S)


def _title(card: str) -> str:
    return re.search(r"<b>(.*?)</b>", card).group(1)


def _second_line(card: str) -> str | None:
    found = re.search(r"<small>(.*?)</small>", card)
    return found and found.group(1)


def _counters(card: str) -> str | None:
    """The counter line of a card, as it is read; None when it has none."""
    found = re.findall(r'<span class="(?:w \w+|sep)"[^>]*>(.*?)</span>', card, re.S)
    return " ".join(map(_words, found)) or None


def _rule(selector: str) -> str:
    """The first CSS rule of this selector."""
    return re.search(rf"^\s*{re.escape(selector)} \{{([^}}]*)\}}", PAGE.read_text(), re.M).group(1)


def _orchard(running: int = 0, needing: int = 0) -> str:
    """The card of `orchard`, with these live runs."""
    return _sidebar(_overview(_runs(ORCHARD, running, needing)))[1]


def _capacity(used: dict, building: int = 3, shaping: int = 2) -> dict:
    """The capacity of the overview: the lanes of `bakery` and those taken."""
    row = {"mission": None, "building": {"lanes": building, "layer": "project"},
           "shaping": {"lanes": shaping, "layer": "project"}}
    return {"machine": {"building": 10, "shaping": 10}, "projects": {BAKERY: row}, "used": {BAKERY: used},
            "findings": []}


def _lanes(card: str) -> list[tuple]:
    """Per lane of the card: what is read of it and its segments, taken or not."""
    found = re.findall(r'<span class="pc-lane (?:.*?)<span class="pc-segs"[^>]*>(.*?)</span>', card, re.S)
    labels = re.findall(r'<span class="pc-lane-t">(<span>.*?</span><b>.*?</b>)</span>', card, re.S)
    return [(_words(label), [taken == "on" for taken in re.findall(r'<i class="(\w*)">', segments)])
            for label, segments in zip(labels, found, strict=True)]


HARBOR = "acme-labs/harbor-api"


def _served(aliases) -> dict:
    """The overview the server returns from a database where `orchard` and `harbor-api` have a run, with this
    provider."""
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.executescript(SCHEMA)
    connection.executemany("INSERT INTO runs(id, workflow, family, project, status) VALUES (?, 'build', 'building', ?, 'running')",
                           [("r1", ORCHARD), ("r2", HARBOR)])
    overview = server.overview(connection, aliases=aliases)
    connection.close()
    return {**EMPTY_OVERVIEW, **{key: overview[key] for key in ("projects", "live", "escalations", "aliases")}}


def _names(cards: list[str]) -> list[tuple]:
    return [(_title(card), _second_line(card)) for card in cards[1:]]
