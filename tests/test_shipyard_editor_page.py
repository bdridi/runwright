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


    def test_c1_new_workflow_opens_the_valid_skeleton_under_the_name_new_workflow(self):
        ed, _, _ = _open_editor("#/shipyard/new")
        self.assertEqual(("new-workflow", "project"), (ed["name"], ed["layer"]))
        self.assertTrue(ed["text"].startswith("name: new-workflow\n"))
        for layer in ("machine", "project"):
            answer = shipyard.check({"project": None, "layer": layer, "text": ed["text"]})
            self.assertTrue(answer["valid"], answer["error"])
            self.assertEqual("new-workflow", answer["name"])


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


    def test_c2_a_yaml_name_different_from_the_chosen_name_is_said_and_blocks_saving(self):
        good = _verdict(_plugin_build()["text"])
        out, _, _ = self._open(f"""
          ED.check = {json.dumps(good)}; ED.name = 'build-copy'; paintVerdict();
          return [elements['sy-name-hint'].textContent, elements['sy-save'].disabled];""")
        self.assertEqual(["the YAML's name: is build, it must be build-copy", True], out)
