"""#165: the workflow editor of the Shipyard. The page runs in `node`, with a fake browser and server; without `node`,
these tests are skipped. The verdict and refusals are the real provider's, passed as is to the page."""

import json
import os
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from runwright import shipyard
from tests.node_script import run_node
from tests.test_dashboard_english import EMPTY_OVERVIEW, FAKE_BROWSER, PAGE, _words
from tests.test_shipyard_page import _orchard, _row

HINT = "a workflow name is lowercase letters, digits and hyphens (e.g. review-only)"
ALIASES = {**EMPTY_OVERVIEW, "aliases": {"acme/orchard": "orchard"}}

# The elements the page touches, with what it takes to paint them; `fetch` notes each call and answers by
# `given.respond[<route>]` (a queue: the last answer repeats).
PRELUDE = """
const given = JSON.parse(require('fs').readFileSync(0, 'utf8')); OV = given.overview;
for (const id of ['sy-name', 'sy-save', 'sy-banner', 'sy-validity', 'sy-graph', 'sy-file', 'sy-name-hint', 'sy-gutter'])
  document.getElementById(id);
Object.assign(document.getElementById('sy-mark'), {style:{}});
Object.assign(document.getElementById('sy-modal'), {remove() {}});
const area = Object.assign(document.getElementById('sy-text'), {scrollTop:0, clientHeight:440, listeners:{},
  addEventListener(type, fn) { this.listeners[type] = fn; }});
document.getElementById('sy-name').addEventListener = function (type, fn) { this.listener = fn; };
const calls = [], modals = [];
globalThis.fetch = async (url, init) => {
  const route = url.replace('/api/shipyard/', '').split('?')[0], queue = given.respond[route] || [{}];
  const reply = queue.length > 1 ? queue.shift() : queue[0];
  calls.push({route, url, body: init?.body ? JSON.parse(init.body) : null});
  return {ok: reply.status === undefined, json: async () => reply.body ?? reply};
};
openModal = html => modals.push(html);
const wait = ms => new Promise(done => setTimeout(done, ms));
"""


def _editor(body: str, respond: dict | None = None, overview: dict | None = None):
    """Plays `body` (async) after the page script; returns `[result, fetch calls, modals opened]`."""
    page = PAGE.read_text()
    script = page[page.index("<script>") + len("<script>"):page.index("document.addEventListener('click'")]
    play = ("(async () => { const result = await (async () => { " + body + " })();"
            " process.stdout.write(JSON.stringify([result, calls, modals])); })();")
    done = run_node("\n".join([FAKE_BROWSER, script, PRELUDE, play]),
                    input=json.dumps({"overview": overview or ALIASES, "respond": respond or {}}),
                    capture_output=True, text=True, timeout=30, env={**os.environ, "TZ": "UTC"})
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


def _plugin_build() -> dict:
    return shipyard.workflow(None, "plugin", "build")


def _list(*extra, project_layer=True) -> dict:
    found = _orchard()
    return {**found, "project_layer": project_layer, "workflows": found["workflows"] + list(extra)}


def _open_editor(hash_: str, list_=None, source=None, project="acme/orchard", then="return ED;"):
    respond = {"workflows": [list_ or _list()], "workflow": [source or {"error": "not found"}]}
    return _editor(f"project = {json.dumps(project)}; location.hash = {json.dumps(hash_)};"
                   "await loadEditor(shipyardRoute()); " + then, respond)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ShipyardWaysInTest(unittest.TestCase):
    """C1: three ways into the editor."""

    def test_c1_new_workflow_is_in_the_list_header(self):
        html, _, _ = _editor("project = 'acme/orchard'; location.hash = '#/shipyard/workflows'; DATA = given.respond.data;"
                             "return shipyardPage();", {"data": _list()})
        self.assertIn('href="#/shipyard/new"', html)
        self.assertIn("New workflow", _words(html))

    def test_c1_a_plugin_workflow_has_duplicate_and_no_edit(self):
        html = self._open(_plugin_build())
        self.assertIn('href="#/shipyard/new?from=plugin/build"', html)
        self.assertNotIn("/shipyard/edit/", html)

    def test_c1_a_machine_or_project_workflow_has_both(self):
        for layer in ("machine", "project"):
            found = {**_plugin_build(), "layer": layer, "name": "review-only"}
            html = self._open(found)
            self.assertIn(f'href="#/shipyard/edit/{layer}/review-only"', html)
            self.assertIn('href="#/shipyard/new?from=' + layer + '/review-only"', html)

    def _open(self, found):
        hash_ = f"#/shipyard/workflows/{found['layer']}/{found['name']}"
        return _editor(f"project = 'acme/orchard'; location.hash = {json.dumps(hash_)}; DATA = given.respond.data;"
                       "return shipyardPage();", {"data": found})[0]

    def test_c1_duplicating_a_plugin_workflow_opens_its_yaml_under_the_copy_name(self):
        ed, _, _ = _open_editor("#/shipyard/new?from=plugin/build", source=_plugin_build())
        self.assertEqual(("new", "build-copy", "project"), (ed["mode"], ed["name"], ed["layer"]))
        self.assertTrue(ed["text"].startswith("name: build-copy\n"))
        self.assertEqual(_plugin_build()["text"].split("\n", 1)[1], ed["text"].split("\n", 1)[1])

    def test_c1_the_copy_name_is_taken_in_any_layer(self):
        taken = _row("build-copy", "machine")
        ed, _, _ = _open_editor("#/shipyard/new?from=plugin/build", _list(taken), _plugin_build())
        self.assertEqual("build-copy-2", ed["name"])
        more = _row("build-copy-2", "plugin")
        ed, _, _ = _open_editor("#/shipyard/new?from=plugin/build", _list(taken, more), _plugin_build())
        self.assertEqual("build-copy-3", ed["name"])

    def test_c1_the_editor_of_a_duplicate_offers_machine_and_project(self):
        html, _, _ = _open_editor("#/shipyard/new?from=plugin/build", source=_plugin_build(), then="return shipyardEditor();")
        self.assertIn("Duplicate of build", _words(html))
        self.assertEqual(["Machine", "Project orchard"], re.findall(r'data-sy-layer="\w+" aria-pressed="\w+" >([^<]+)<', html))
        self.assertNotIn("Project", _open_editor("#/shipyard/new", _list(project_layer=False), project="all",
                                                   then="return shipyardEditor();")[0].split("Save in")[1])

    def test_c1_new_workflow_opens_the_valid_skeleton_under_the_name_new_workflow(self):
        ed, _, _ = _open_editor("#/shipyard/new")
        self.assertEqual(("new-workflow", "project"), (ed["name"], ed["layer"]))
        self.assertTrue(ed["text"].startswith("name: new-workflow\n"))
        for layer in ("machine", "project"):
            answer = shipyard.check({"project": None, "layer": layer, "text": ed["text"]})
            self.assertTrue(answer["valid"], answer["error"])
            self.assertEqual("new-workflow", answer["name"])

    def test_c1_edit_shows_the_name_and_layer_without_letting_them_change(self):
        source = {**_plugin_build(), "layer": "machine", "name": "review-only"}
        html, _, _ = _open_editor("#/shipyard/edit/machine/review-only", source=source, then="return shipyardEditor();")
        self.assertIn('id="sy-name" value="review-only" disabled', html)
        self.assertEqual(1, len(re.findall(r"data-sy-layer", html)))
        self.assertIn("disabled>Machine<", html)
        ed, _, _ = _open_editor("#/shipyard/edit/machine/review-only", source=source)
        self.assertEqual((source["digest"], "edit"), (ed["base"], ed["mode"]))

    def test_c1_a_plugin_workflow_has_no_edit_mode(self):
        html, calls, _ = _open_editor("#/shipyard/edit/plugin/build", then="return shipyardEditor();")
        self.assertIn("cannot be edited", html)
        self.assertEqual(["workflows"], [call["route"] for call in calls])

    def test_c1_an_invalid_name_is_said_and_blocks_saving(self):
        flow = _plugin_build()["flow"]
        out, _, _ = _open_editor("#/shipyard/new", then=f"""
          ED.name = 'Build'; ED.check = {{valid:true, error:null, line:null, name:null, flow:{json.dumps(flow)}}};
          paintVerdict(); const bad = [elements['sy-name-hint'].textContent, elements['sy-save'].disabled];
          ED.name = 'build-2'; paintVerdict(); const good = [elements['sy-name-hint'].textContent, elements['sy-save'].disabled];
          ED.name = 'last'; const last = nameProblem(); return [bad, good, last];""")
        self.assertEqual([[HINT, True], ["", False], HINT], out)


def _broken(text: str) -> str:
    return text.replace("      rejected:\n        next: code\n", "      rejected:\n        next: coder\n")


def _copy_text() -> str:
    return _plugin_build()["text"].replace("name: build", "name: build-copy", 1)


def _verdict(text: str, layer="project") -> dict:
    return shipyard.check({"project": None, "layer": layer, "text": text})


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ShipyardLiveCheckTest(unittest.TestCase):
    """C2: the graph and the validity, while typing; the verdict is the server's."""

    def _open(self, then):
        return _open_editor("#/shipyard/new?from=plugin/build", source=_plugin_build(), then=then)

    def test_c2_typing_sends_the_text_after_the_delay_and_only_once(self):
        valid = _verdict(_plugin_build()["text"])
        out, calls, _ = _editor("""
          project = 'acme/orchard'; location.hash = '#/shipyard/new?from=plugin/build';
          await loadEditor(shipyardRoute()); ED.shell = shipyardEditor(); mountEditor();
          calls.length = 0;
          for (const text of ['a', 'ab', 'abc']) { area.value = text; area.listeners.input(); }
          await wait(100); const early = calls.length; await wait(400);
          return [early, ED.dirty];""", {"workflows": [_list()], "workflow": [_plugin_build()], "check": [valid]})
        self.assertEqual([0, True], out)
        self.assertEqual([{"project": "acme/orchard", "layer": "project", "text": "abc"}],
                         [call["body"] for call in calls if call["route"] == "check"])

    def test_c2_a_response_older_than_the_last_sent_is_thrown_away(self):
        valid = _verdict(_plugin_build()["text"])
        out, _, _ = self._open(f"""
          const old = {json.dumps({**valid, 'name': 'old'})}, fresh = {json.dumps({**valid, 'name': 'fresh'})};
          let release; const slow = new Promise(done => release = done);
          globalThis.fetch = (url, init) => JSON.parse(init.body).text === 'first'
            ? slow.then(() => ({{ok:true, json: async () => old}})) : Promise.resolve({{ok:true, json: async () => fresh}});
          ED.text = 'first'; const first = checkNow(); ED.text = 'second'; await checkNow();
          release(); await first; return ED.check.name;""")
        self.assertEqual("fresh", out)

    def test_c2_an_invalid_yaml_says_its_error_and_line_and_keeps_the_last_graph_greyed(self):
        text = _copy_text()
        good, bad = _verdict(text), _verdict(_broken(text))
        self.assertEqual(f"line {bad['line']}: node 'review': unknown target node 'coder'", bad["error"])
        out, _, _ = self._open(f"""
          elements['sy-text'].value = {json.dumps(_broken(text))};
          ED.check = {json.dumps(good)}; ED.lastValid = ED.check.flow; paintVerdict(); const ok = _snapshot();
          ED.check = {json.dumps(bad)}; paintVerdict(); paintGutter();
          function _snapshot() {{ return [elements['sy-validity'].innerHTML, elements['sy-graph'].innerHTML]; }}
          return [ok, _snapshot(), elements['sy-gutter'].innerHTML, elements['sy-save'].disabled, elements['sy-mark'].hidden];""")
        (ok_validity, ok_graph), (bad_validity, bad_graph), gutter, disabled, mark_hidden = out
        self.assertIn(">valid<", ok_validity)
        self.assertIn("invalid", bad_validity)
        self.assertIn("node 'review': unknown target node 'coder'", bad_validity)
        self.assertIn("Last valid graph", bad_graph)
        self.assertIn('class="sy-stale"', bad_graph)
        self.assertNotIn("sy-stale", ok_graph)
        self.assertIn(f'<div class="bad">{bad["line"]}</div>', gutter)
        self.assertEqual((True, False), (disabled, mark_hidden))

    def test_c2_fixed_it_says_valid_again_and_redraws_the_dashed_returns(self):
        good = _verdict(_copy_text())
        out, _, _ = self._open(f"""
          ED.check = {json.dumps(good)}; paintVerdict(); return [elements['sy-validity'].innerHTML, elements['sy-graph'].innerHTML,
          elements['sy-save'].disabled];""")
        validity, graph, disabled = out
        self.assertIn(">valid<", validity)
        self.assertNotIn("invalid", validity)
        self.assertIn("stroke-dasharray:6 4", graph)
        self.assertIn('class="gl bk"', graph)
        self.assertFalse(disabled)

    def test_c2_a_yaml_name_different_from_the_chosen_name_is_said_and_blocks_saving(self):
        good = _verdict(_plugin_build()["text"])
        out, _, _ = self._open(f"""
          ED.check = {json.dumps(good)}; ED.name = 'build-copy'; paintVerdict();
          return [elements['sy-name-hint'].textContent, elements['sy-save'].disabled];""")
        self.assertEqual(["the YAML's name: is build, it must be build-copy", True], out)

    def test_c2_changing_layer_reruns_the_verdict_with_that_layer(self):
        out, calls, _ = self._open("""
          calls.length = 0; const seg = {dataset:{syLayer:'machine'}, disabled:false, setAttribute() {}};
          shipyardClick(seg); await wait(50); return ED.layer;""")
        self.assertEqual("machine", out)
        self.assertEqual(["machine"], [call["body"]["layer"] for call in calls if call["route"] == "check"])


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ShipyardSaveTest(unittest.TestCase):
    """C3: saving, what the page says beforehand, and what it shows of the refusal."""

    def _copy(self, then, *extra, respond=None):
        return _open_editor("#/shipyard/new?from=plugin/build", _list(*extra), _plugin_build(), then=then) if respond is None \
            else _editor("project = 'acme/orchard'; location.hash = '#/shipyard/new?from=plugin/build';"
                         "await loadEditor(shipyardRoute()); " + then, respond)

    def _notes(self, layer, name, *rows, project="acme/orchard"):
        return _editor(f"project = {json.dumps(project)}; ED = {{mode:'new', layer:{json.dumps(layer)}, name:{json.dumps(name)},"
                       f" list:given.respond.list}}; return overrideNote();",
                       {"list": _list(*rows)})[0]

    def test_c3_the_three_overwrite_warnings(self):
        self.assertEqual("overrides the plugin's build in orchard", self._notes("project", "build", _row("x", "machine")))
        self.assertEqual("overrides the machine's review-only in orchard",
                         self._notes("project", "review-only", _row("review-only", "machine")))
        self.assertEqual("overrides the plugin's build in every project that has no build of its own",
                         self._notes("machine", "build"))
        self.assertEqual("", self._notes("machine", "brand-new"))

    def test_c3_the_highest_layer_below_wins(self):
        rows = (_row("review-only", "plugin"), _row("review-only", "machine"))
        self.assertEqual("overrides the machine's review-only in orchard", self._notes("project", "review-only", *rows))

    def test_c3_overwriting_asks_confirmation_before_any_request(self):
        out, calls, modals = self._copy("""
          ED.name = 'quick'; ED.layer = 'project'; await saveWorkflow(); const asked = calls.filter(c => c.route === 'save').length;
          return asked;""")
        self.assertEqual(0, out)
        self.assertEqual(1, len(modals))
        self.assertIn("overrides the plugin's quick in orchard", _words(modals[0]))
        self.assertIn('data-sy="save-override"', modals[0])
        self.assertIn("Nothing is committed", _words(modals[0]))

    def test_c3_a_name_already_taken_in_the_layer_is_said_without_a_request(self):
        out, calls, modals = self._copy("""
          ED.name = 'review-only'; ED.layer = 'machine'; await saveWorkflow();
          return [elements['sy-banner'].innerHTML, calls.filter(c => c.route === 'save').length];""",
                                        _row("review-only", "machine"))
        self.assertIn("a machine workflow named review-only already exists", out[0])
        self.assertEqual(0, out[1])
        self.assertEqual([], modals)

    def test_c3_a_save_sends_the_body_then_goes_to_the_saved_workflow(self):
        out, calls, _ = self._copy("""
          ED.name = 'build-copy'; await saveWorkflow(); return [location.hash, ED];""",
                                   respond={"workflows": [_list()], "workflow": [_plugin_build()], "save": [{"name": "build-copy"}]})
        self.assertEqual(["#/shipyard/workflows/project/build-copy", None], out)
        sent = next(call["body"] for call in calls if call["route"] == "save")
        self.assertEqual({"project": "acme/orchard", "layer": "project", "name": "build-copy", "mode": "new",
                          "base": None, "confirm": False}, {k: v for k, v in sent.items() if k != "text"})
        self.assertTrue(sent["text"].startswith("name: build-copy\n"))

    def test_c3_an_uncommitted_workflow_carries_the_mark_in_the_list_and_sheet(self):
        found = _list()
        found["workflows"][-1]["uncommitted"] = True
        html, _, _ = _editor("project = 'acme/orchard'; location.hash = '#/shipyard/workflows'; DATA = given.respond.data;"
                             "return shipyardPage();", {"data": found})
        rows = re.findall(r'<a class="sy-row.*?</a>', html, re.S)
        marked = [_words(row).split()[0] for row in rows if "uncommitted: commit it to share it" in row]
        self.assertEqual(["build"], marked)
        self.assertIn("fa-code-commit", html)
        open_ = {**_plugin_build(), "layer": "project", "uncommitted": True}
        page, _, _ = _editor("project = 'acme/orchard'; location.hash = '#/shipyard/workflows/project/build';"
                             "DATA = given.respond.data; return shipyardPage();", {"data": open_})
        self.assertIn("uncommitted: commit it to share it", _words(page))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ShipyardRefusalsTest(unittest.TestCase):
    """C4: the server refusals, leaving the editor, the phone."""

    RUNS = [{"id": "run-1", "project": "acme/orchard", "issue": 7, "status": "running"},
            {"id": "run-2", "project": "acme/orchard", "issue": 9, "status": "parked"}]
    MESSAGE = "2 live runs use review-only: they take the new version when they resume"

    def _edit(self, then, save):
        source = {**_plugin_build(), "layer": "machine", "name": "review-only"}
        return _editor("project = 'acme/orchard'; location.hash = '#/shipyard/edit/machine/review-only';"
                       "await loadEditor(shipyardRoute()); " + then,
                       {"workflows": [_list(_row("review-only", "machine"))], "workflow": [source], "save": save})

    def test_c4_live_runs_open_the_confirmation_with_their_links_and_send_confirm(self):
        out, calls, modals = self._edit("""
          ED.text += '# edit\\n'; await saveWorkflow(); const first = location.hash; await saveWorkflow(true, true);
          return [first, location.hash];""", [{"status": 409, "body": {"error": self.MESSAGE, "runs": self.RUNS}}, {"name": "review-only"}])
        self.assertEqual(["#/shipyard/edit/machine/review-only", "#/shipyard/workflows/machine/review-only"], out)
        self.assertIn(self.MESSAGE, _words(modals[0]))
        self.assertEqual(['#/run/run-1', '#/run/run-2'], re.findall(r'href="(#/run/[^"]+)"', modals[0]))
        self.assertIn("run-1 · acme/orchard#7", _words(modals[0]))
        self.assertIn('data-sy="save-live"', modals[0])
        sent = [call["body"] for call in calls if call["route"] == "save"]
        self.assertEqual([False, True], [body["confirm"] for body in sent])
        self.assertEqual(["edit", "edit"], [body["mode"] for body in sent])
        self.assertTrue(all(body["base"] == _plugin_build()["digest"] for body in sent))

    def test_c4_a_file_changed_on_disk_is_said_and_the_editor_keeps_the_text(self):
        message = "review-only changed on disk since you opened it: reload it"
        out, _, modals = self._edit("""
          ED.text += '# mine\\n'; const mine = ED.text; await saveWorkflow();
          return [elements['sy-banner'].innerHTML, ED.text === mine, ED.dirty, location.hash];""",
                                    [{"status": 409, "body": {"error": message, "runs": []}}])
        self.assertIn(message, out[0])
        self.assertEqual([True, "#/shipyard/edit/machine/review-only"], [out[1], out[3]])
        self.assertEqual([], modals)

    def test_c4_leaving_with_changes_asks_to_discard_them(self):
        out, _, modals = self._edit("""
          shipyardEditor(); ED.dirty = true; shipyardClick({dataset:{sy:'cancel'}}); const asked = modals.length;
          const event = {target:{closest: () => ({getAttribute: () => '#/missions'})}, preventDefault() {}, stopPropagation() {}};
          const guarded = leaveGuard(event); shipyardClick({dataset:{sy:'discard', href:'#/missions'}});
          return [asked, guarded, location.hash];""", [{}])
        self.assertEqual([1, True, "#/missions"], out)
        self.assertEqual(2, len(modals))
        for html in modals:
            self.assertIn("Discard your changes?", _words(html))
            self.assertIn("Keep editing", html)

    def test_c4_discarding_then_reopening_reads_the_file_again(self):
        out, _, _ = self._edit("""
          const disk = ED.text; ED.text += '# discarded\\n'; ED.dirty = true;
          shipyardClick({dataset:{sy:'discard', href:'#/missions'}}); forgetEditorAway();
          const gone = ED; location.hash = '#/shipyard/edit/machine/review-only'; await loadEditor(shipyardRoute());
          return [gone, ED.text === disk, !!ED.dirty];""", [{}, {}])
        self.assertEqual([None, True, False], out)

    def test_c4_without_a_change_nothing_is_asked(self):
        out, _, modals = self._edit("""
          shipyardEditor(); const event = {target:{closest: () => ({getAttribute: () => '#/missions'})}, preventDefault() {}, stopPropagation() {}};
          const guarded = leaveGuard(event); shipyardClick({dataset:{sy:'cancel'}}); return [guarded, location.hash];""", [{}])
        self.assertEqual([False, "#/shipyard/workflows/machine/review-only"], out)
        self.assertEqual([], modals)

    def test_c4_a_text_changed_then_put_back_is_no_longer_a_change(self):
        dirty, _, _ = self._edit("""
          shipyardEditor(); const before = ED.text; ED.text += 'x'; const a = isDirty(); ED.text = before; return [a, isDirty()];""", [{}])
        self.assertEqual([True, False], dirty)

    def test_c4_on_a_phone_the_graph_goes_before_the_yaml_in_one_column(self):
        html, _, _ = _open_editor("#/shipyard/new", then="return shipyardEditor();")
        self.assertLess(html.index('class="card sy-gcard"'), html.index("<textarea"))
        page = PAGE.read_text()
        phone = page[page.index("@media (max-width:900px) {\n    .sy-head .sy-act"):]
        phone = phone[:phone.index("\n  }\n")]
        self.assertIn(".sy-ed { grid-template-columns:minmax(0, 1fr); } .sy-ed .sy-gcard { order:-1; }", phone)
