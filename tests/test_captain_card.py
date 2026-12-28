"""#148: a mission's sheet introduces its captain. The page plays in `node`, as for the English one (#139)."""

import json
import re
import shutil
import sqlite3
import unittest

from runwright import config as configs, launch
from runwright.dashboard import server
from tests.test_dashboard import SCHEMA
from tests.test_dashboard_english import EMPTY_OVERVIEW, _play, _words
from tests.test_mission_voyage import _card, _row, _sourced, _voyaging


def _captain(mission: dict) -> str:
    """The captain's card, as the mission sheet shows it."""
    return re.search(r'<div class="card captain">.*?(?=<div class="phases">)', _card(mission), re.S).group(0)


def _bubble(mission: dict) -> str:
    return _words(re.search(r'<p class="bubble">(.*?)</p>', _captain(mission), re.S).group(1))


def _held(state: str, worker: dict | None, node: str = "review") -> dict:
    """The mission of the first three issues taken, #73 in progress, held by `worker`."""
    mission = _voyaging("done", "done", "done", state, "todo", "todo", "todo")
    mission["programme"][3] = _row(73, state, node=node, worker=worker)
    return mission


PLUGIN_NEVER = ["merge without a green proof", "contradict the validated spec", "leave the mission's objective",
                "exceed the mission's budget"]
ONE_AT_A_TIME = "launch two issues at the same time"


def _lines_of(orders: dict) -> list[str]:
    """What the captain of these orders never does, on the plugin's config alone."""
    config = dict(configs.layers(None))["plugin"]
    return configs.captain_never(launch.config_of_mission(config, {"orders": orders}), orders)


class CharterLinesTest(unittest.TestCase):
    """C2: the lines, the plugin's then those of the orders."""

    def test_without_a_charter_in_the_orders_there_are_only_those_of_the_config(self):
        self.assertEqual(PLUGIN_NEVER, _lines_of({"objective": "ship"}))

    def test_the_orders_charter_is_added_after(self):
        self.assertEqual(PLUGIN_NEVER + [ONE_AT_A_TIME, "touch the engine"],
                         _lines_of({"charter": [ONE_AT_A_TIME, "touch the engine"]}))

    def test_an_already_shown_line_is_not_repeated(self):
        orders = {"charter": ["merge without a green proof", ONE_AT_A_TIME, ONE_AT_A_TIME]}
        self.assertEqual(PLUGIN_NEVER + [ONE_AT_A_TIME], _lines_of(orders))

    def test_what_is_not_a_text_is_ignored(self):
        self.assertEqual(PLUGIN_NEVER + [ONE_AT_A_TIME], _lines_of({"charter": ["", "  ", 3, ["x"], ONE_AT_A_TIME]}))

    def test_a_charter_that_is_not_a_list_is_ignored(self):
        self.assertEqual(PLUGIN_NEVER, _lines_of({"charter": "default"}))

    def test_the_orders_config_replaces_the_list_as_for_the_captain(self):
        orders = {"config": {"charters": {"captain": {"never": ["deploy"]}}}, "charter": [ONE_AT_A_TIME]}
        self.assertEqual(["deploy", ONE_AT_A_TIME], _lines_of(orders))


def _base(orders: dict) -> sqlite3.Connection:
    """A database holding mission `cap7` of `shop` with these orders."""
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.executescript(SCHEMA)
    connection.execute("INSERT INTO missions(id, project, issue, title, captain, status, orders_json) VALUES "
                       "('cap7', 'shop', 7, 'CAP-007', 'captain:shop:7', 'active', ?)", (json.dumps(orders),))
    return connection


def _failing(project: str, orders: dict) -> list[str]:
    raise OSError("unreadable config")


class ServedCharterTest(unittest.TestCase):
    """C2: the server holds the lines of its caller's provider, mission by mission."""

    def setUp(self):
        self.connection = _base({"objective": "ship"})
        self.addCleanup(self.connection.close)

    def test_each_mission_holds_the_lines_of_its_project_and_its_orders(self):
        overview = server.overview(self.connection, charter=lambda project, orders: [project, orders["objective"]])
        self.assertEqual(["shop", "ship"], overview["missions"][0]["never"])

    def test_without_a_provider_or_when_it_fails_the_page_still_has_the_mission(self):
        for charter in (None, _failing):
            self.assertIsNone(server.overview(self.connection, charter=charter)["missions"][0]["never"])

    def test_a_changing_charter_refreshes_the_page(self):
        first = server.overview(self.connection, charter=lambda *_: ["deploy"])
        same = server.overview(self.connection, first["version"], charter=lambda *_: ["deploy"])
        changed = server.overview(self.connection, first["version"], charter=lambda *_: ["push"])
        self.assertTrue(same["unchanged"])
        self.assertEqual(["push"], changed["missions"][0]["never"])


def _never(mission: dict) -> str:
    return re.search(r"<h4>Never</h4>(.*?)</div>", _captain(mission), re.S).group(1)


def _decision(run: str, remedy: str, instruction: str | None) -> dict:
    """A decision taken alone, as the server returns it: the two fields the engine journals."""
    return {"id": 1, "run": run, "at": "2026-12-07T10:00:00+00:00", "node": "publish",
            "data": {"remedy": remedy, "instruction": instruction}}


RETRY = _decision("build-72-a3e3", "retry", "Retry after a GitHub rate limit")
BLOCK = _decision("build-71-a4e2", "block", "Add Blocked-by #72 on #73")


def _alone(*decisions: dict) -> str:
    card = _captain(_sourced(decided_alone=list(decisions)))
    return re.search(r"<div><h4>Decided alone.*?</div>", card, re.S).group(0)


def _fact(title: str, mission: dict, agents: list[dict] = ()) -> str:
    """A fact of the card, title and content, on a machine that has these agents."""
    page = _play("return captainCard(OV.missions[0]);", {**EMPTY_OVERVIEW, "agents": list(agents), "missions": [mission]})
    return re.search(rf"<div><h4>{title}</h4>(.*?)(?=\s*<div><h4>|\s*</div></div>$)", page, re.S).group(1)


def _agent(name: str, model: str | None) -> dict:
    return {"name": name, "terminal": "term", "status": "running", "model": model, "updated_at": None}


def _filled(spent: float, budget: float) -> tuple[str, float]:
    """The class and the width, in %, of the fill of the budget bar."""
    fact = _fact("Budget", _sourced(spent_usd=spent, budget_usd=budget))
    kind, width = re.search(r'<i class="(\w*)" style="width:([\d.]+)%">', fact).groups()
    return kind, float(width)


if __name__ == "__main__":
    unittest.main()
