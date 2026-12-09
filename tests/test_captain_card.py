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


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class BubbleTest(unittest.TestCase):
    """C1: the bubble speaks according to the mission's state."""

    def test_an_issue_with_an_agent_is_named_with_its_role(self):
        mission = _held("running", {"kind": "agent", "role": "reviewer"})
        self.assertEqual("Land ho! #73 is with the reviewer.", _bubble(mission))

    def test_with_nothing_in_progress_it_counts_the_islands_taken(self):
        mission = _voyaging("done", "done", "done", "todo", "todo", "todo", "todo")
        self.assertEqual("All hands: 3 of 7 islands taken.", _bubble(mission))

    def test_at_the_start(self):
        mission = _voyaging(*["todo"] * 7)
        self.assertEqual("Weighing anchor: no island taken yet.", _bubble(mission))

    def test_without_a_programme_neither(self):
        self.assertEqual("Weighing anchor: no island taken yet.", _bubble(_sourced()))

    def test_at_the_end_of_the_voyage(self):
        mission = _voyaging(*["done"] * 7)
        self.assertEqual("Anchored at the treasure: the mission is complete.", _bubble(mission))

    def test_an_issue_in_the_hands_of_a_script_says_its_node(self):
        mission = _held("running", {"kind": "script", "node": "proof"}, node="proof")
        self.assertEqual("Land ho! #73 is waiting on a script (proof).", _bubble(mission))

    def test_an_issue_held_by_nobody_known_is_on_its_way(self):
        self.assertEqual("Land ho! #73 is underway.", _bubble(_held("running", None)))

    def test_a_decision_the_director_holds_calls_them(self):
        mission = _held("escalated", {"kind": "decision", "holder": "director", "cause": "gate.merge"})
        self.assertEqual("Trouble off #73: it needs a decision, director.", _bubble(mission))

    def test_a_decision_the_captain_holds_does_not_call_the_director(self):
        mission = _held("escalated", {"kind": "decision", "holder": "captain", "cause": "proof.loop"})
        self.assertEqual("Trouble off #73: it needs a decision.", _bubble(mission))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class MeetYourCaptainTest(unittest.TestCase):
    """The card: the avatar and the short name of the mission."""

    def test_it_names_the_captain_after_the_milestone_code(self):
        self.assertIn("Meet your captain Captain of CAP-007", _words(_captain(_sourced())))

    def test_a_milestone_without_a_code_keeps_its_whole_name(self):
        card = _captain(_sourced(milestone="Dashboard voyage"))
        self.assertIn("Captain of Dashboard voyage", _words(card))

    def test_the_avatar_describes_itself(self):
        self.assertIn('aria-label="The captain: a cheerful young pirate in a big straw hat"', _captain(_sourced()))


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
    connection.execute("INSERT INTO missions(id, project, milestone, captain, status, orders_json) VALUES "
                       "('cap7', 'shop', 'CAP-007', 'captain:shop:CAP-007', 'active', ?)", (json.dumps(orders),))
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


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class NeverTest(unittest.TestCase):
    """C2: the card shows each line, in order."""

    def test_each_line_reads_in_order(self):
        lines = PLUGIN_NEVER + [ONE_AT_A_TIME]
        shown = re.findall(r"<li>(.*?)</li>", _never(_sourced(never=lines)))
        self.assertEqual(lines, shown)

    def test_a_line_cannot_write_into_the_page(self):
        self.assertIn("&lt;b&gt;", _never(_sourced(never=["<b>"])))

    def test_an_unreadable_charter_is_said(self):
        self.assertEqual("Not available.", _words(_never(_sourced(never=None))))

    def test_an_empty_charter_too(self):
        self.assertEqual("No line in the charter.", _words(_never(_sourced(never=[]))))

    def test_the_objective_is_not_repeated_in_the_card(self):
        self.assertNotIn("nothing beyond them", _captain(_sourced()))


def _decision(run: str, remedy: str, instruction: str | None) -> dict:
    """A decision taken alone, as the server returns it: the two fields the engine journals."""
    return {"id": 1, "run": run, "at": "2026-12-07T10:00:00+00:00", "node": "publish",
            "data": {"remedy": remedy, "instruction": instruction}}


RETRY = _decision("build-72-a3e3", "retry", "Retry after a GitHub rate limit")
BLOCK = _decision("build-71-a4e2", "block", "Add Blocked-by #72 on #73")


def _alone(*decisions: dict) -> str:
    card = _captain(_sourced(decided_alone=list(decisions)))
    return re.search(r"<div><h4>Decided alone.*?</div>", card, re.S).group(0)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class DecidedAloneTest(unittest.TestCase):
    """C3: what the captain decided alone is in their card."""

    def test_the_title_counts_them(self):
        self.assertEqual("Decided alone · 2", _words(re.search(r"<h4>(.*?)</h4>", _alone(RETRY, BLOCK)).group(1)))

    def test_each_line_has_its_run_its_remedy_and_its_instruction(self):
        lines = [_words(line) for line in re.findall(r"<li>(.*?)</li>", _alone(RETRY, BLOCK), re.S)]
        self.assertEqual(["build-72-a3e3 remedy: retry · instruction: “Retry after a GitHub rate limit”",
                          "build-71-a4e2 remedy: block · instruction: “Add Blocked-by #72 on #73”"], lines)

    def test_each_line_leads_to_its_run(self):
        self.assertEqual(["#/run/build-72-a3e3", "#/run/build-71-a4e2"],
                         re.findall(r'href="([^"]*)"', _alone(RETRY, BLOCK)))

    def test_a_decision_without_an_instruction_only_says_its_remedy(self):
        alone = _alone(_decision("build-72-a3e3", "retry", None))
        self.assertEqual("build-72-a3e3 remedy: retry", _words(re.search(r"<li>(.*?)</li>", alone, re.S).group(1)))

    def test_without_a_decision(self):
        self.assertEqual("Decided alone · 0 Nothing yet.", _words(_alone()))

    def test_the_old_card_is_no_longer_on_the_sheet(self):
        page = _card(_sourced(decided_alone=[RETRY]))
        self.assertEqual(1, page.count("Decided alone"))
        self.assertNotIn("to review", _words(page.replace(_captain(_sourced(decided_alone=[RETRY])), "")))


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


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class BudgetAndModelTest(unittest.TestCase):
    """C4: the budget and the model."""

    def test_the_spent_out_of_the_budget(self):
        self.assertEqual("$40 / $120", _words(_fact("Budget", _sourced(spent_usd=40.0, budget_usd=120))))

    def test_the_cents_are_kept(self):
        self.assertEqual("$87.91 / $120", _words(_fact("Budget", _sourced(spent_usd=87.91, budget_usd=120))))

    def test_the_bar_is_one_third_full(self):
        kind, width = _filled(40, 120)
        self.assertEqual("", kind)
        self.assertAlmostEqual(100 / 3, width, places=3)

    def test_an_exceeded_budget_shows(self):
        self.assertEqual(("over", 100.0), _filled(150, 120))

    def test_without_budget_nor_spending(self):
        self.assertEqual("$0 / —", _words(_fact("Budget", _sourced(spent_usd=None, budget_usd=None))))

    def test_the_model_is_that_of_the_captain_agent(self):
        agents = [_agent("first-mate", "sonnet"), _agent("captain:shop:v1", "opus")]
        self.assertEqual("opus", _words(_fact("Model", _sourced(), agents)))

    def test_a_removed_captain_has_no_model_any_more(self):
        self.assertEqual("—", _words(_fact("Model", _sourced(), [_agent("first-mate", "sonnet")])))

    def test_the_budget_card_is_no_longer_on_the_sheet(self):
        page = _card(_sourced(spent_usd=40.0, budget_usd=120))
        self.assertNotIn("<h3>Budget</h3>", page)
        self.assertEqual(1, page.count("Budget</h4>"))
        self.assertIn("<h3>Captain's report</h3>", page)


if __name__ == "__main__":
    unittest.main()
