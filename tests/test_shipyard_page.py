"""#161: the Shipyard page (Workflows tab). It runs in `node`, like the other pages; without it, these tests are
skipped."""

import html
import json
import os
import re
import shutil
import tempfile
import unittest
from unittest import mock

from runwright import cli, commands, shipyard
from tests import no_real_window  # noqa: F401 (no test of this module reaches a real application)
from tests.node_script import run_node
from tests.test_dashboard_english import EMPTY_OVERVIEW, FAKE_BROWSER, PAGE, _labels, _play, _words

PLUGIN = ["build", "heal", "qualify", "quick", "shape", "strict-quick"]
DESCRIPTIONS = {"build": "Plan, code, prove and review an issue.", "shape": "Frame a request into issues."}


def _row(name, layer, family="building", input="issue", **more):
    return {"name": name, "layer": layer, "family": family, "input": input, "description": DESCRIPTIONS.get(name, ""),
            "valid": True, "error": None, "line": None, "overrides": [], "overridden_by": None, **more}


def _orchard() -> dict:
    """The project `acme/orchard`: the 6 workflows of the plugin, `review-only` of the machine, `build` of the
    project."""
    plugin = [_row(name, "plugin", "shaping" if name == "shape" else "building",
                   "request" if name == "shape" else "issue or request" if name == "quick" else "issue",
                   **({"overridden_by": "project"} if name == "build" else {})) for name in PLUGIN]
    plugin[3]["input"] = "issue_or_request"
    return {"project": "acme/orchard", "project_layer": True,
            "workflows": plugin + [_row("review-only", "machine"), _row("build", "project", overrides=["plugin"])]}


def _list(found: dict, project: str = "all") -> str:
    return _play(f"project = {json.dumps(project)}; return shipyardPage();", {**EMPTY_OVERVIEW, "aliases": {}}, found)


def _sections(html: str) -> dict:
    return {_words(title): body for title, body in
            re.findall(r'<section class="card sy-group"><h3>(.*?)</h3>(.*?)</section>', html, re.S)}


def _open(found: dict, project: str = "all") -> str:
    hash_ = f"#/shipyard/workflows/{found.get('layer', 'plugin')}/{found.get('name', 'build')}"
    return _play(f"project = {json.dumps(project)}; location.hash = {json.dumps(hash_)}; DATA = given.data; return shipyardPage();",
                 {**EMPTY_OVERVIEW, "aliases": {}}, found)


def _build() -> dict:
    """The `build` workflow of the plugin, as the provider serves it (its YAML and its drawing)."""
    return shipyard.workflow(None, "plugin", "build")


def _boxes(html: str) -> dict:
    pattern = r'<div class="gn bp([^"]*)" style="[^"]*left:([\d.]+)px;top:([\d.]+)px;.*?<b>([^<]*)</b>'
    return {name: {"kind": kind.strip(), "x": float(x), "y": float(y)} for kind, x, y, name in re.findall(pattern, html, re.S)}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ShipyardWorkflowTest(unittest.TestCase):


    def test_c3_each_node_is_at_rest_and_the_run_page_drawing_does_not_move(self):
        html = _open(_build())
        self.assertEqual(html.count('<div class="gn '), html.count('<div class="gn bp'))
        self.assertNotIn('class="gn now', html)

    def test_c3_the_yaml_is_numbered_and_keeps_its_comments(self):
        found = _build()
        html = _open(found)
        lines = re.findall(r'<div class="yl"><i>(\d+)</i>', html)
        self.assertEqual([str(i) for i in range(1, len(found["text"].rstrip("\n").split("\n")) + 1)], lines)
        self.assertIn("<em>#", html)


    def test_c3_a_workflow_not_found_says_so(self):
        self.assertIn("not found any more", _open({"error": "not found"}))


def _play_async(body: str):
    """Like `_play`, for a body that waits (`loadRoute`): `fetch` notes each address asked and returns `{}`."""
    page = PAGE.read_text()
    script = page[page.index("<script>") + len("<script>"):page.index("document.addEventListener('click'")]
    fetching = "const urls = []; globalThis.fetch = async url => (urls.push(url), {json: async () => ({workflows: []})});"
    play = f"(async () => {{ {body} process.stdout.write(JSON.stringify(urls)); }})();"
    done = run_node("\n".join([FAKE_BROWSER, script, fetching, "OV = " + json.dumps(EMPTY_OVERVIEW) + ";", play]),
                    capture_output=True, text=True, timeout=30, env={**os.environ, "TZ": "UTC"})
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


def _capacity_overview() -> dict:
    """orchard on the plugin (2 lanes), bakery at 3 lanes by its project, the machine at 10 (plugin)."""
    row = lambda lanes, layer, mission=None: {"mission": mission, "building": {"lanes": lanes, "layer": layer},
                                              "shaping": {"lanes": 2, "layer": "plugin"}}
    capacity = {"machine": {"building": 10, "shaping": 10}, "machine_layer": {"building": "plugin", "shaping": "plugin"},
                "projects": {"acme/bakery": row(3, "project"), "acme/orchard": row(2, "plugin"),
                             "bdridi/mission": row(4, "mission", "m1")},
                "findings": [], "used": {"acme/bakery": {"building": 1}, "acme/orchard": {"building": 0}}}
    return {**EMPTY_OVERVIEW, "aliases": {}, "capacity": capacity}


def _play_clicks(body: str):
    """Like `_play`, for an `async` body: the browser is fake, the clipboard and timers too."""
    page = PAGE.read_text()
    script = page[page.index("<script>") + len("<script>"):page.index("document.addEventListener('click'")]
    play = f"(async () => {{ const out = await (async () => {{ {body} }})(); process.stdout.write(JSON.stringify(out)); }})();"
    done = run_node("\n".join([FAKE_BROWSER, script, play]), capture_output=True, text=True, timeout=30)
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


if __name__ == "__main__":
    unittest.main()
