"""#166: deleting a workflow from the Shipyard. The page runs in `node` with a fake server; without `node`, these tests
are skipped. The refusal is the one of the real provider (`test_shipyard`), passed as is to the page."""

import json
import shutil
import unittest

from tests.test_dashboard_english import _words
from tests.test_shipyard_editor_page import _editor, _plugin_build


def _open(found, then, respond=None, project="acme/orchard"):
    hash_ = f"#/shipyard/workflows/{found['layer']}/{found['name']}"
    return _editor(f"project = {json.dumps(project)}; location.hash = {json.dumps(hash_)}; DATA = given.respond.data;"
                   + then, {"data": found, **(respond or {})})


def _found(layer, name, **more):
    return {**_plugin_build(), "layer": layer, "name": name, "overrides": [], "uncommitted": False, **more}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ShipyardDeletePageTest(unittest.TestCase):
    def test_c1_a_plugin_workflow_has_no_delete_and_machine_and_project_ones_do(self):
        for layer, expected in (("plugin", False), ("machine", True), ("project", True)):
            html, _, _ = _open(_found(layer, "review-only"), "return shipyardPage();")
            self.assertEqual(expected, 'data-sy="delete"' in html, layer)

    def test_c1_delete_asks_confirmation_then_deletes_and_returns_to_the_list(self):
        result, calls, _ = _open(_found("machine", "review-only"),
                                 "await askDelete(DATA); const modal = modals[0]; await deleteWorkflow(DATA);"
                                 "return [modal, location.hash];", {"delete": [{"deleted": False}, {"deleted": True}]})
        modal, hash_ = result
        self.assertIn("Delete review-only from the machine?", _words(modal))
        self.assertIn("~/.runwright/workflows/review-only.yaml is removed.", _words(modal))
        self.assertEqual("#/shipyard/workflows", hash_)
        self.assertEqual([False, True], [call["body"]["confirm"] for call in calls if call["route"] == "delete"])

    def test_c2_what_the_deletion_uncovers(self):
        every = "The plugin's review-only applies again in every project that has no review-only of its own."
        for layer, line in (("machine", every), ("project", "The plugin's review-only applies again in orchard.")):
            modal, _, _ = _open(_found(layer, "review-only", overrides=["plugin"]),
                                "await askDelete(DATA); return modals[0];")
            self.assertIn(line, _words(modal), layer)
        bare, _, _ = _open(_found("machine", "review-only"), "await askDelete(DATA); return modals[0];")
        self.assertNotIn("applies again", _words(bare))

    def test_c2_a_committed_project_workflow_says_the_deletion_is_not(self):
        said = "The deletion is not committed: commit it to share it."
        for uncommitted in (False, True):
            modal, _, _ = _open(_found("project", "build", uncommitted=uncommitted),
                                "await askDelete(DATA); return modals[0];")
            self.assertEqual(not uncommitted, said in _words(modal))
        machine, _, _ = _open(_found("machine", "build"), "await askDelete(DATA); return modals[0];")
        self.assertNotIn("not committed", _words(machine))

    def test_c3_a_live_run_refuses_with_its_link_and_nothing_is_confirmed(self):
        run = {"id": "r1", "project": "acme/orchard", "issue": 7, "status": "escalated"}
        refused = {"status": 409, "body": {"error": "1 live run uses review-only: finish or abandon it first",
                                           "runs": [run]}}
        modal, calls, _ = _open(_found("machine", "review-only"), "await askDelete(DATA); return modals[0];",
                                {"delete": [refused]})
        self.assertIn("1 live run uses review-only: finish or abandon it first", _words(modal))
        self.assertIn('href="#/run/r1"', modal)
        self.assertNotIn('data-sy="delete-confirmed"', modal)
        self.assertEqual(1, len(calls))


if __name__ == "__main__":
    unittest.main()
