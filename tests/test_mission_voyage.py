"""#147: the page of a mission has a light head, and its programme reads like a voyage at sea. The page runs in `node`,
as for English (#139)."""

import re
import shutil
import unittest
import xml.etree.ElementTree as ElementTree

from tests.test_dashboard_english import EMPTY_OVERVIEW, PAGE, _mission, _play, _words
from tests.test_project_cards import _rule
from tests.test_project_list import _drive

MILESTONE = "CAP-007 · Sourced assumptions"
OBJECTIVE = "Deliver the issues of this milestone, nothing beyond them, in the proposed order."


def _sourced(**values) -> dict:
    return _mission(**{"id": "cap7", "name": MILESTONE, "objective": OBJECTIVE, **values})


def _card(mission: dict) -> str:
    return _play("return missionCard(OV.missions[0]);", {**EMPTY_OVERVIEW, "missions": [mission]})


def _fitted(scroll_height: int, client_height: int) -> bool:
    """Is "more" hidden after painting an objective of this height, cut at this height?"""
    return _play("const more = {hidden:true};"
                 f"const text = {{scrollHeight:{scroll_height}, clientHeight:{client_height}, nextElementSibling:more}};"
                 "document.querySelectorAll = asked => asked === '.obj-t.clamp' ? [text] : [];"
                 "fitObjectives(); return more.hidden;")


SLUGS = {
    70: "market-returns · Market returns follow the official statistics",
    71: "sourced-engine-values · Every engine value carries its source",
    72: "assumptions · The assumptions behind the trajectory",
    73: "retirement-age-by-birth-year · Retirement age follows the birth year",
    74: "unemployment-allowance-rule · Unemployment allowance follows the insurer's rules",
    75: "capital-taxes-2026 · Capital taxes and the 2026 property tax",
    76: "household-expenses-from-income · Household expenses follow income",
}


def _row(issue, state, **values) -> dict:
    return {"issue": issue, "title": SLUGS.get(issue), "key": None, "state": state, "blocked_by": [], "run": None,
            "node": None, "worker": None, **values}


def _voyaging(*states: str) -> dict:
    """The mission of the seven issues #70 to #76, each in this state."""
    programme = [_row(issue, state) for issue, state in zip(SLUGS, states)]
    return _sourced(programme=programme, progress={"done": states.count("done"), "total": len(programme)})


UNDERWAY = _voyaging("done", "done", "done", "running", "todo", "todo", "todo")


def _crowded(count: int) -> dict:
    """A mission of `count` issues, from #100, whose fourth is under way."""
    rows = [_row(100 + i, "done" if i < 3 else "running" if i == 3 else "todo") for i in range(count)]
    return _sourced(programme=rows, progress={"done": 3, "total": count})


def _sea(mission: dict, width: int = 900):
    """The drawing of the voyage, read as XML, on a page of this width."""
    svg = _play(f"document.getElementById('page').clientWidth = {width}; return voyage(OV.missions[0]);",
                {**EMPTY_OVERVIEW, "missions": [mission]})
    return ElementTree.fromstring(svg)


def _classed(sea, name: str) -> list:
    return [part for part in sea.iter() if name in part.get("class", "").split()]


def _place(part) -> tuple[float, float]:
    x, y = re.search(r"translate\(([-\d.]+) ([-\d.]+)\)", part.get("transform")).groups()
    return float(x), float(y)


def _islands(sea) -> list:
    """The islands of the issues, the treasure apart."""
    return [isle for isle in _classed(sea, "isl") if "treasure" not in isle.get("class")]


def _label(isle) -> str:
    return "".join(text.text for text in isle.iter("text"))


def _ship_x(sea) -> float:
    return _place(_classed(sea, "ship")[0])[0]


def _counter(mission: dict) -> str:
    bar = re.search(r'<div class="v-bar">(.*?)</div>', _card(mission), re.S).group(1)
    return _words(bar)


def _pointing(gesture: str) -> list:
    """The tip after this gesture on island #73, then after the same gesture beside it."""
    return _drive("const tip = document.getElementById('tip'); tip.hidden = true; tip.style = {};"
                  "const isle = {dataset:{tip:'#73 · title'}, getBoundingClientRect:() => ({left:100, top:200, width:44})};"
                  f"fire('{gesture}', {{target:{{closest:asked => asked === '[data-tip]' ? isle : null}}}});"
                  "const shown = [tip.hidden, tip.textContent];"
                  f"fire('{gesture}', {{target:{{closest:() => null}}}}); return [...shown, tip.hidden];")


START = _voyaging(*["todo"] * 7)
COMPLETE = _voyaging(*["done"] * 7)


def _mission_style() -> str:
    """The rules of the page of a mission: from its comment to the next rule, the graph's."""
    page = PAGE.read_text()
    return page[page.index("/* The mission: the title"):page.index("  .graph-note {")]


def _animated(style: str) -> set[str]:
    rules = re.findall(r"^\s*([^{}\n]+?) \{([^{}]*)\}", style, re.M)
    return {one.strip() for selectors, body in rules if re.search(r"animation:(?!none)", body) for one in selectors.split(",")}


PHONE_PAGE = 358  # the page on a 390 px screen, margins removed


def _targets(sea) -> list[tuple[float, float, float]]:
    return [(*_place(isle), float(_classed(isle, "hit")[0].get("r"))) for isle in _classed(sea, "isl")]


if __name__ == "__main__":
    unittest.main()
