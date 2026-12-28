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


    def test_c2_a_committed_project_workflow_says_the_deletion_is_not(self):
        said = "The deletion is not committed: commit it to share it."
        for uncommitted in (False, True):
            modal, _, _ = _open(_found("project", "build", uncommitted=uncommitted),
                                "await askDelete(DATA); return modals[0];")
            self.assertEqual(not uncommitted, said in _words(modal))
        machine, _, _ = _open(_found("machine", "build"), "await askDelete(DATA); return modals[0];")
        self.assertNotIn("not committed", _words(machine))


if __name__ == "__main__":
    unittest.main()
