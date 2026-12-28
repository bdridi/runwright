"""#139: the dashboard speaks English. The pages are JavaScript: we load the page script in `node` (present on the CI),
in front of a fake document, and read the HTML it paints; without `node`, these tests are skipped."""

import json
import os
import re
import shutil
import unittest
from pathlib import Path

from tests.node_script import run_node

PAGE = Path(__file__).resolve().parent.parent / "runwright" / "dashboard" / "index.html"

FAKE_BROWSER = """
const elements = {};
const document = {documentElement:{dataset:{}}, activeElement:null, querySelector:() => null, querySelectorAll:() => [],
  getElementById:id => elements[id] ||= {innerHTML:'', textContent:'', title:'', value:'', dataset:{}, clientWidth:900, focus() {}}};
let matchMedia = () => ({matches:false});
const location = {hash:''};
const history = {replaceState:(_s, _t, url) => { location.hash = url; }};
const localStorage = {getItem:() => '', setItem() {}};
"""

# A machine at rest: no run, no mission, no project.
EMPTY_OVERVIEW = {
    "projects": [], "agents": [], "live": [], "escalations": [], "workflows": [], "missions": [], "quota": None,
    "capacity": None, "dock": {"state": "sailing"}, "plugin_version": "1.0.0",
    "costs": {"usd": 0, "runs": 0, "priced": 0,
              "periods": {name: {"usd": 0, "piloting": 0} for name in ("today", "week", "month")}},
}


def _play(body: str, overview: dict | None = None, data: dict | None = None):
    """What `body` (the body of a function) returns, played after the page script, on this overview."""
    page = PAGE.read_text()
    script = page[page.index("<script>") + len("<script>"):page.index("document.addEventListener('click'")]
    given = "const given = JSON.parse(require('fs').readFileSync(0, 'utf8')); OV = given.overview; DATA = given.data;"
    play = f"process.stdout.write(JSON.stringify((() => {{ {body} }})()));"
    done = run_node("\n".join([FAKE_BROWSER, script, given, play]),
                    input=json.dumps({"overview": overview or EMPTY_OVERVIEW, "data": data}),
                    capture_output=True, text=True, timeout=30, env={**os.environ, "TZ": "UTC"})
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


def _words(html: str) -> str:
    """The text one reads in an HTML: without its tags, blanks collapsed."""
    return " ".join(re.sub(r"<[^>]*>", " ", html).split())


def _labels(html: str, tag: str) -> list[str]:
    """The text of each `tag` element, in order."""
    return [_words(inside) for inside in re.findall(rf"<{tag}\b[^>]*>(.*?)</{tag}>", html, re.S)]


def _workflows_data(**counts) -> dict:
    """The answer of `/api/runs` for a scope without an active run nor a run passing the filters."""
    facet = {status: 0 for status in ("", "running", "needs", "parked", "done", "failed")}
    return {"scope": {"project": "", "runs": 3}, "total": 0, "page": 1, "per_page": 10, "runs": [],
            "active": {"running": 0, "needs": 0, "families": []},
            "facets": {"status": facet, "family": [], "workflow": [], "choices": 0}, **counts}


def _mission(**values) -> dict:
    """A mission as `/api/overview` returns it, without a programme."""
    return {"id": "shop#1", "name": "v1", "project": "shop", "captain": "captain:shop:1", "status": "active",
            "objective": None, "orders": {}, "started_at": "2026-12-05T16:00:00+00:00", "runs": [], "programme": [],
            "phases": {"shaping": [], "building": []}, "progress": {"done": 0, "total": 0}, "budget_usd": None,
            "spent_usd": None, "report": None, "decided_alone": [], **values}


def _ago(seconds: int) -> str:
    return _play(f"return ago(new Date(Date.now() - {seconds} * 1000).toISOString());")


def _workflow_card(runs: int, live: int = 0, escalated: int = 0) -> str:
    workflow = {"name": "build", "family": "building", "runs": runs, "live": live, "escalated": escalated, "last_at": None}
    return _words(_play("return overviewPage();", {**EMPTY_OVERVIEW, "workflows": [workflow]}))


class NoFrenchLeftTest(unittest.TestCase):
    """C2: the served page no longer shows a word of French on screen."""

    def test_the_served_page_contains_none_of_the_criterion_words(self):
        page = PAGE.read_text()
        for word in ("Aucun", "Vue", "il y a", "Coûts", "terminé"):
            self.assertNotIn(word, page)

    def test_outside_the_comments_the_page_has_no_accent_any_more(self):
        code = re.sub(r"/\*.*?\*/|<!--.*?-->|(?<![:\\])// [^\n]*$", "", PAGE.read_text(), flags=re.S | re.M)
        french = [line.strip()[:120] for line in code.splitlines() if re.search("[àâçéèêëîïôöûùüœÀÂÇÉÈÊÎÔÛ«»]", line)]
        self.assertEqual([], french)

    def test_the_page_declares_itself_in_english(self):
        self.assertIn('<html lang="en">', PAGE.read_text())


if __name__ == "__main__":
    unittest.main()
