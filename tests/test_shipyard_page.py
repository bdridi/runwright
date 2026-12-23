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


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ShipyardListTest(unittest.TestCase):
    def test_c1_the_sections_by_layer_with_their_count(self):
        sections = _sections(_list(_orchard(), "acme/orchard"))
        self.assertEqual(["Plugin 6", "Machine 1", "Project orchard 1"], list(sections))

    def test_c1_a_row_says_the_name_family_input_and_description(self):
        plugin = _sections(_list(_orchard(), "acme/orchard"))["Plugin 6"]
        rows = {_words(row).split()[0]: _words(row) for row in re.findall(r'<a class="sy-row.*?</a>', plugin, re.S)}
        self.assertIn("build building input: issue Plan, code, prove and review an issue.", rows["build"])
        self.assertIn("shape shaping input: request Frame a request into issues.", rows["shape"])
        self.assertIn("input: issue or request", rows["quick"])
        self.assertIn('class="wfb"', plugin)

    def test_c1_the_plugin_build_is_greyed_and_the_project_one_replaces_the_plugin(self):
        sections = _sections(_list(_orchard(), "acme/orchard"))
        under = re.search(r'<a class="sy-row under".*?</a>', sections["Plugin 6"], re.S).group()
        self.assertIn("overridden by project", _words(under))
        self.assertEqual(1, sections["Plugin 6"].count("sy-row under"))
        self.assertIn("overrides plugin", _words(sections["Project orchard 1"]))
        self.assertNotIn("sy-row under", sections["Project orchard 1"])

    def test_c1_under_all_projects_the_project_layer_is_replaced_by_a_note(self):
        found = {**_orchard(), "project": None, "project_layer": False,
                 "workflows": [w for w in _orchard()["workflows"] if w["layer"] != "project"]}
        html = _list(found)
        self.assertEqual(["Plugin 6", "Machine 1"], list(_sections(html)))
        self.assertIn("Choose a project to see its own workflows.", _words(html))

    def test_c1_a_workflow_with_an_unknown_family_has_no_chip(self):
        found = {"project": None, "project_layer": False, "workflows": [_row("odd", "machine", family=None, input=None)]}
        machine = _sections(_list(found))["Machine 1"]
        self.assertNotIn('class="wfb"', machine)

    def test_c1_the_shipyard_is_only_read_on_a_route_or_project_change(self):
        keys = _play("const keys = []; location.hash = '#/shipyard/workflows'; keys.push(shipyardKey());"
                     "project = 'acme/orchard'; keys.push(shipyardKey());"
                     "location.hash = '#/shipyard/workflows/plugin/build'; keys.push(shipyardKey()); return keys;")
        self.assertEqual(["shipyard/workflows//@all", "shipyard/workflows//@acme/orchard",
                          "shipyard/workflows/plugin/build@acme/orchard"], keys)

    def test_c1_a_shipyard_route_is_read_and_decoded(self):
        route = _play("location.hash = '#/shipyard/workflows/machine/review%20only'; return [route().page, shipyardRoute()];")
        self.assertEqual(["shipyard", {"view": "workflows", "layer": "machine", "name": "review only", "from": ""}], route)
        self.assertEqual("#/shipyard/workflows", _play("return sectionHref('shipyard');"))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ShipyardValidityTest(unittest.TestCase):
    def _orchard_with_broken_review(self):
        message = "line 41: node 'review': unknown target node 'ship'"
        found = _orchard()
        found["workflows"][-1].update(valid=False, error=message, line=41)
        return _sections(_list(found, "acme/orchard")), message

    def test_c2_an_invalid_workflow_has_a_badge_with_icon_and_word_and_the_reason_with_its_line(self):
        sections, message = self._orchard_with_broken_review()
        project = sections["Project orchard 1"]
        self.assertIn('<span class="sy-v bad"><i class="fa-solid fa-triangle-exclamation"></i>invalid</span>', project)
        self.assertIn(f'<span class="err">{message}</span>', project)

    def test_c2_each_valid_row_says_valid_without_an_error(self):
        sections, _ = self._orchard_with_broken_review()
        for layer in ("Plugin 6", "Machine 1"):
            self.assertEqual(len(re.findall(r'<a class="sy-row', sections[layer])), sections[layer].count(">valid<"))
            self.assertNotIn("invalid", sections[layer])
            self.assertNotIn('class="err"', sections[layer])

    def test_c2_an_error_without_a_line_is_said_as_is(self):
        found = {"project": None, "project_layer": False, "workflows": [
            _row("odd", "machine", valid=False, error="missing key 'input'", line=0)]}
        self.assertIn('<span class="err">missing key \'input\'</span>',
                      _sections(_list(found))["Machine 1"])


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
    def test_c3_the_nominal_path_fits_on_one_line_from_home_worktree_to_done_in_order(self):
        boxes = _boxes(_open(_build()))
        nominal = [n for n in ("home_worktree", "plan", "plan_gate", "worktree", "code", "proof", "publish", "review", "wait_ci",
                               "merge", "done") if n in boxes]
        self.assertEqual("home_worktree", nominal[0])
        self.assertEqual("done", nominal[-1])
        self.assertEqual({boxes["home_worktree"]["y"]}, {boxes[n]["y"] for n in nominal})
        self.assertEqual(sorted(boxes[n]["x"] for n in nominal), [boxes[n]["x"] for n in nominal])

    def test_c3_the_returns_are_dashed_with_their_max_and_the_ends_are_below(self):
        html = _open(_build())
        boxes = _boxes(html)
        self.assertIn("escalate", boxes)
        self.assertEqual(html.count("stroke-dasharray:6 4"), html.count('class="gl bk"'))  # each return: an arch and its chip
        self.assertGreaterEqual(html.count("back ≤2</span>"), 2)
        for end in [name for name in ("escalate", "park") if name in boxes]:
            self.assertGreater(boxes[end]["y"], boxes["done"]["y"])
        self.assertIn("title=\"rejected → code, at most 2 times\"", html)
        self.assertIn("title=\"red → code, at most 2 times\"", html)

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

    def test_c3_an_invalid_workflow_marks_its_line_and_has_no_graph(self):
        found = {**_build(), "valid": False, "flow": None, "line": 3, "error": "line 3: node 'review': unknown target node 'ship'"}
        html = _open(found)
        self.assertEqual(1, html.count('<div class="yl bad"><i>3</i>'))
        self.assertIn("No graph: the workflow does not load", _words(html))
        self.assertNotIn('class="gn', html)
        self.assertIn("line 3: node 'review': unknown target node 'ship'", _words(html))

    def test_c3_an_error_without_a_line_marks_no_line(self):
        html = _open({**_build(), "valid": False, "flow": None, "line": 0, "error": "missing key 'input'"})
        self.assertNotIn('yl bad', html)
        self.assertIn("No graph", html)

    def test_c3_the_address_opens_the_workflow_and_the_shipyard_asks_the_server_for_it(self):
        route = _play("location.hash = '#/shipyard/workflows/plugin/build'; return shipyardRoute();")
        self.assertEqual({"view": "workflows", "layer": "plugin", "name": "build", "from": ""}, route)
        asked = _play("location.hash = '#/shipyard/workflows/machine/review-only'; project = 'acme/orchard';"
                      "const one = shipyardUrl(); location.hash = '#/shipyard/workflows'; project = 'all'; return [one, shipyardUrl()];")
        self.assertEqual(["/api/shipyard/workflow?project=acme%2Forchard&layer=machine&name=review-only",
                          "/api/shipyard/workflows?project="], asked)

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


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ShipyardPollTest(unittest.TestCase):
    def test_c3_a_reread_of_the_overview_does_not_reread_the_shipyard_but_another_project_does(self):
        urls = _play_async("location.hash = '#/shipyard/workflows'; await loadRoute(); await loadRoute(); await loadRoute();"
                           "project = 'acme/orchard'; await loadRoute(); await loadRoute();")
        self.assertEqual(["/api/shipyard/workflows?project=", "/api/shipyard/workflows?project=acme%2Forchard"], urls)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ShipyardPhoneTest(unittest.TestCase):
    def test_c4_a_project_without_its_own_workflow_says_so(self):
        found = {**_orchard(), "workflows": [w for w in _orchard()["workflows"] if w["layer"] != "project"]}
        project = _sections(_list(found, "acme/orchard"))["Project orchard 0"]
        self.assertEqual("No project workflow: the plugin's and the machine's apply", _words(project))

    def test_c4_on_a_phone_the_list_fits_in_one_column(self):
        phone = PAGE.read_text().split("@media (max-width:900px) {\n    .sy-row")[1].split("\n  }")[0]
        self.assertIn("grid-template-columns:minmax(0, 1fr)", phone.split("}")[0])
        self.assertIn("min-height:44px", phone)

    def test_c4_the_open_workflow_shows_the_graph_before_the_yaml_and_the_graph_scrolls_sideways(self):
        html = _open(_build())
        self.assertLess(html.index("<h3>Graph</h3>"), html.index("<h3>YAML"))
        self.assertLess(html.index('class="gwrap"'), html.index('class="ycode"'))
        self.assertRegex(PAGE.read_text(), r"\.gwrap \{ overflow-x:auto;")



def _capacity_overview() -> dict:
    """orchard on the plugin (2 lanes), bakery at 3 lanes by its project, the machine at 10 (plugin)."""
    row = lambda lanes, layer, mission=None: {"mission": mission, "building": {"lanes": lanes, "layer": layer},
                                              "shaping": {"lanes": 2, "layer": "plugin"}}
    capacity = {"machine": {"building": 10, "shaping": 10}, "machine_layer": {"building": "plugin", "shaping": "plugin"},
                "projects": {"acme/bakery": row(3, "project"), "acme/orchard": row(2, "plugin"),
                             "bdridi/mission": row(4, "mission", "m1")},
                "findings": [], "used": {"acme/bakery": {"building": 1}, "acme/orchard": {"building": 0}}}
    return {**EMPTY_OVERVIEW, "aliases": {}, "capacity": capacity}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ShipyardCapacityTest(unittest.TestCase):
    """#162: the capacity is a tab of the Shipyard, read only, and says the layer of each value."""

    @classmethod
    def setUpClass(cls):
        cls.page = _play("location.hash = '#/shipyard/capacity'; return [shipyardPage(), menu(route()).sub];",
                         _capacity_overview())

    def test_c1_the_shipyard_has_the_capacity_tab_and_says_it_is_open(self):
        sub = self.page[1]
        self.assertEqual(["Workflows", "Building blocks", "Commands", "Capacity"], _labels(sub, "a"))
        self.assertEqual(["false", "false", "false", "true"], re.findall(r'aria-selected="(\w+)"', sub))

    def test_c2_each_value_says_its_layer(self):
        cells = {_words(row).split()[0]: _words(row) for row in re.findall(r"<tr><td>.*?</tr>", self.page[0], re.S)}
        self.assertIn("1/3 project", cells["acme/bakery"])
        self.assertIn("0/2 plugin", cells["acme/orchard"])
        self.assertIn("4 mission", cells["bdridi/mission"])
        self.assertIn("1 / 10 on the machine · plugin", _words(self.page[0]))

    def test_c3_read_only_with_the_note_under_the_table(self):
        html = self.page[0]
        self.assertNotRegex(html, r"<(input|button|select|textarea)")
        self.assertRegex(_words(html), r"Set in \.runwright/config\.toml or ~/\.runwright/config\.toml \.$")


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ShipyardBlocksTest(unittest.TestCase):
    """#163: the Building blocks tab renders what the provider reads, writing nothing by hand in the page."""

    @classmethod
    def setUpClass(cls):
        home = tempfile.TemporaryDirectory()  # the machine config of whoever runs the tests does not enter here
        cls.addClassCleanup(home.cleanup)
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": home.name})
        patcher.start()
        cls.addClassCleanup(patcher.stop)
        cls.blocks = {**shipyard.blocks(None), "project_actions": [
            {"name": "reindex", "what": "A project action: runs its command in the worktree.", "command": "make reindex",
             "results": ["ok", "red"], "plays": "per repo or once", "layer": "project"}]}
        cls.page = _play("project = 'acme/orchard'; location.hash = '#/shipyard/blocks'; return [shipyardPage(), menu(route()).sub];",
                         {**EMPTY_OVERVIEW, "aliases": {"acme/orchard": "orchard"}}, cls.blocks)
        cls.all_projects = _play("project = 'all'; location.hash = '#/shipyard/blocks'; return shipyardPage();", {**EMPTY_OVERVIEW, "aliases": {}},
                                 shipyard.blocks(None))

    def _rows(self, html):
        return {_words(row).split()[0]: _words(row) for row in re.findall(r"<tr><td class=\"nm\">.*?</tr>", html, re.S)}

    def test_c1_the_tab_is_open_and_the_eleven_actions_are_listed(self):
        self.assertEqual(["Workflows", "Building blocks", "Commands", "Capacity"], _labels(self.page[1], "a"))
        self.assertEqual(["false", "true", "false", "false"], re.findall(r'aria-selected="(\w+)"', self.page[1]))
        rows = self._rows(self.page[0])
        for name in ("worktree", "proof", "push", "open_pull_request", "wait_ci", "merge", "publish_issues",
                     "comment_report", "mark_verdict", "mark_qualified", "cleanup"):
            self.assertIn(name, rows)
        self.assertIn("ok conflict base_modified", rows["merge"])

    def test_c1_the_project_action_is_under_project_with_its_command_and_not_for_all_projects(self):
        self.assertRegex(self.page[0], r"<td colspan=\"4\">Project orchard</td>")
        self.assertIn("reindex A project action: runs its command in the worktree. make reindex", self._rows(self.page[0])["reindex"])
        self.assertNotIn("Project orchard", self.all_projects)
        self.assertNotIn("reindex", self.all_projects)

    def test_c2_the_roles_say_skill_model_results_and_layer(self):
        self.assertIn("reviewer reviewer · sonnet approved rejected escalate plugin", self._rows(self.page[0])["reviewer"])

    def test_c3_gates_parallel_and_ends(self):
        rows = self._rows(self.page[0])
        self.assertIn("approve revise", rows["gate"])
        for name in ("parallel", "done", "escalate", "park"):
            self.assertIn(name, rows)

    def test_read_only(self):
        self.assertNotRegex(self.page[0], r"<(input|button|select|textarea)")


def _play_clicks(body: str):
    """Like `_play`, for an `async` body: the browser is fake, the clipboard and timers too."""
    page = PAGE.read_text()
    script = page[page.index("<script>") + len("<script>"):page.index("document.addEventListener('click'")]
    play = f"(async () => {{ const out = await (async () => {{ {body} }})(); process.stdout.write(JSON.stringify(out)); }})();"
    done = run_node("\n".join([FAKE_BROWSER, script, play]), capture_output=True, text=True, timeout=30)
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ShipyardCommandsTest(unittest.TestCase):
    """#164: the Commands tab renders what the skills and the CLI read; it copies, it launches nothing."""

    @classmethod
    def setUpClass(cls):
        cls.found = commands.view(cli._parser())
        cls.page = _play("location.hash = '#/shipyard/commands'; return [shipyardPage(), menu(route()).sub];",
                         {**EMPTY_OVERVIEW, "aliases": {}}, cls.found)

    def _group(self, title):
        return re.search(rf"<h3>{title} .*?</section>", self.page[0], re.S).group(0)

    def test_c1_the_tab_is_open_and_the_slash_commands_are_listed_with_examples(self):
        self.assertEqual(["Workflows", "Building blocks", "Commands", "Capacity"], _labels(self.page[1], "a"))
        self.assertEqual(["false", "false", "true", "false"], re.findall(r'aria-selected="(\w+)"', self.page[1]))
        slash = html.unescape(_words(self._group("Slash commands")))
        for line in ('/runwright:launch <workflow> #<issue> [#<issue>…] | "<request>" [full|review|supervised]', "/runwright:shape",
                     "/runwright:setup", "/runwright:upgrade", "/runwright:init-project", "/runwright:launch quick #42"):
            self.assertIn(line, slash)
        self.assertNotIn("/runwright:product", slash)

    def test_c2_the_terminal_lists_the_director_commands_with_examples(self):
        terminal = html.unescape(_words(self._group("Terminal")))
        self.assertIn("runwright resume build-212-913a --instruction", terminal)
        self.assertIn("runwright config --effective --project orchard --issue 12", terminal)
        self.assertEqual(len(self.found["terminal"]), len(re.findall(r'class="sy-cmd"', self._group("Terminal"))))
        self.assertNotIn("runwright report", terminal)

    def test_c3_each_example_has_a_copy_button_and_the_page_launches_nothing(self):
        examples = sum(len(c["examples"]) for c in self.found["slash"] + self.found["terminal"])
        self.assertEqual(examples, self.page[0].count('data-copy="'))
        self.assertEqual(examples, len(re.findall(r"<button [^>]*>\s*<i [^>]*></i>Copy</button>", self.page[0])))
        self.assertEqual(examples, len(re.findall(r"<button", self.page[0])))
        self.assertNotRegex(self.page[0], r"<(input|select|textarea|form)")

    def test_c3_copy_puts_the_line_in_the_clipboard_then_says_copy_again_after_two_seconds(self):
        out = _play_clicks("""
          let copied = null, later = null, delay = null;
          Object.defineProperty(globalThis, 'navigator', {value:{clipboard:{writeText: async text => { copied = text; }}}, configurable:true});
          globalThis.setTimeout = (fn, ms) => { later = fn; delay = ms; };
          const button = {dataset:{copy:'runwright doctor --project orchard'}, innerHTML:'Copy', classList:{add() {}, remove() {}}};
          await copyExample(button);
          const during = button.innerHTML; later();
          return {copied, during, after: button.innerHTML, delay};""")
        self.assertEqual("runwright doctor --project orchard", out["copied"])
        self.assertIn("Copied", out["during"])
        self.assertEqual(2000, out["delay"])
        self.assertIn("Copy", out["after"])
        self.assertNotIn("Copied", out["after"])

    def test_c3_when_the_browser_refuses_the_clipboard_the_command_is_selected(self):
        out = _play_clicks("""
          let selected = null;
          Object.defineProperty(globalThis, 'navigator', {value:{clipboard:{writeText: async () => { throw new Error('denied'); }}}, configurable:true});
          const code = {};
          document.createRange = () => ({selectNodeContents: node => { selected = node; }});
          globalThis.getSelection = () => ({removeAllRanges() {}, addRange() {}});
          const button = {dataset:{copy:'x'}, innerHTML:'Copy', previousElementSibling: code, classList:{add() {}, remove() {}}};
          await copyExample(button);
          return {selectedCode: selected === code, label: button.innerHTML};""")
        self.assertEqual({"selectedCode": True, "label": "Copy"}, out)


if __name__ == "__main__":
    unittest.main()
