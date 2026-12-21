"""Reproduction of #250: a box bound to a pre-update Orca terminal is never rebound.

After an Orca update, `~/.runwright/orca-boxes.json` kept the first-mate box on its old terminal handle, which Orca
now lists `orphaned: true` (or no longer lists at all), and its Run had no coordinator any more. `runwright setup`
reopens the box (`open_box`, idempotent), but `_claim_run` only re-claims `run:` addresses: a named box is left as it
is, so every `runwright check` still passes `--terminal <old handle>` and Orca refuses it (`stable_pane_required`).

The test plays the adapter with a fake `orca` runner (never the real Orca).
"""

import json
import tempfile
import unittest
from pathlib import Path

from runwright.adapters.orca import Orca
from tests.test_orca_adapter import FakeRunner

STALE, FRESH, RUN = "term_old", "term_new", "run_fm"


def _terminal(handle: str, title: str, orphaned: bool = False) -> dict:
    return {"handle": handle, "title": title, "orphaned": orphaned, "connected": not orphaned,
            "verdict": "orphaned" if orphaned else "live"}


class TestABoxOnAStaleTerminalIsRebound(unittest.TestCase):

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.boxes = Path(folder.name) / "orca-boxes.json"

    def test_reopening_a_box_whose_terminal_orca_lost_rebinds_its_run_to_a_live_terminal(self):
        listings = {"orphaned": [_terminal(STALE, "first-mate", orphaned=True), _terminal("term_x", "monitor")],
                    "gone": [_terminal("term_x", "monitor")]}
        for case, terminals in listings.items():
            with self.subTest(case):
                self.boxes.write_text(json.dumps({"boxes": {"first-mate": {"terminal": STALE, "run": RUN}}}))
                runner = FakeRunner({"terminal list": {"result": {"terminals": terminals}},
                                     "terminal create": {"result": {"terminal": {"handle": FRESH}}}})
                Orca(runner, boxes_path=str(self.boxes)).open_box("first-mate", "first-mate")

                box = json.loads(self.boxes.read_text())["boxes"]["first-mate"]
                self.assertNotEqual(box["terminal"], STALE, "the box still names the terminal Orca lost")
                self.assertEqual(box["run"], RUN, "the box's Run (and its mail) must be kept, not replaced")
                claims = [args for args, _ in runner.calls if args[:2] == ["orchestration", "run-use"]]
                self.assertIn(["--id", RUN], [args[2:4] for args in claims], "the Run was never re-claimed")
                claimed_from = [args[args.index("--from") + 1] for args in claims if "--from" in args]
                self.assertEqual(claimed_from, [box["terminal"]], "the Run is not bound to the box's new terminal")

    def test_reopening_a_box_whose_terminal_is_live_leaves_it_untouched(self):
        self.boxes.write_text(json.dumps({"boxes": {"first-mate": {"terminal": STALE, "run": RUN}}}))
        runner = FakeRunner({"terminal list": {"result": {"terminals": [_terminal(STALE, "first-mate")]}}})
        Orca(runner, boxes_path=str(self.boxes)).open_box("first-mate", "first-mate")

        box = json.loads(self.boxes.read_text())["boxes"]["first-mate"]
        self.assertEqual(box, {"terminal": STALE, "run": RUN})
        self.assertEqual([a for a, _ in runner.calls if a[0] in ("terminal",) and a[1] == "create"], [])
        self.assertEqual([a for a, _ in runner.calls if a[:2] == ["orchestration", "run-use"]], [])


if __name__ == "__main__":
    unittest.main()
