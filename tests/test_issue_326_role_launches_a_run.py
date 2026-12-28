"""Reproduction of #326: a role can launch a run, nothing in the product's charter nor in the CLI stops it.

Launching belongs to the director, the first-mate and the captains (docs/architecture.md §8). A worker's session is known
by `RUNWRIGHT_WORKER`; the product loaded live in the director's session carries no identity, so there its Perimeter is
what stops it."""

import re
import unittest

from tests import PLUGIN
from tests.test_cli import CliCase
from tests.test_launch import PROJECT

WORKER = {"RUNWRIGHT_WORKER": "tmux:0000aaaa"}


class WorkerLaunchesNothingTest(CliCase):
    def run_ids(self) -> list[str]:
        return [run["id"] for run in self.ports.store.runs(PROJECT)]

    def test_launch_is_refused_to_the_session_of_a_worker(self):
        code, out, err = self.call("launch", "quick", "--project", PROJECT, "--issue", "42", env=WORKER)
        self.assertEqual([], self.run_ids(), f"a worker launched a run: {out}")
        self.assertEqual(1, code)
        self.assertTrue(err.startswith("refused:"), err)

    def test_naming_a_caller_does_not_let_a_worker_launch(self):
        code, _, err = self.call("launch", "quick", "--project", PROJECT, "--issue", "42", "--caller", "first-mate",
                                 env=WORKER)
        self.assertEqual([], self.run_ids())
        self.assertEqual(1, code)
        self.assertTrue(err.startswith("refused:"), err)

    def test_next_is_refused_to_the_session_of_a_worker(self):
        self.ports.code_host.add_issue(PROJECT, 43, "Broken", type="Bug", fields={"Runwright Status": "ready"})
        code, out, err = self.call("next", "--project", PROJECT, "--issue", "43", env=WORKER)
        self.assertEqual([], self.run_ids(), f"a worker launched a run: {out}")
        self.assertEqual(1, code)
        self.assertTrue(err.startswith("refused:"), err)

    def test_resume_is_refused_to_the_session_of_a_worker(self):
        run_id = self.launched()
        state = self.ports.store.load_run(run_id)
        self.ports.store.save_run({**state, "status": "parked"})
        code, out, err = self.call("resume", run_id, env=WORKER)
        self.assertEqual("parked", self.ports.store.load_run(run_id)["status"], f"a worker resumed a run: {out}")
        self.assertEqual(1, code)
        self.assertTrue(err.startswith("refused:"), err)


class ProductPerimeterTest(unittest.TestCase):
    def assert_perimeter_rule_about(self, subject: str, message: str) -> None:
        core = (PLUGIN / "skills" / "product" / "SKILL.md").read_text(encoding="utf-8")
        perimeter = re.search(r"^## Perimeter\n(.*?)(?=^## )", core, re.DOTALL | re.MULTILINE).group(1)
        rules = [block for block in perimeter.split("\n\n") if "never" in block.lower()]
        self.assertTrue(any(subject in rule for rule in rules), message)

    def test_the_product_s_perimeter_forbids_launching_a_run(self):
        self.assert_perimeter_rule_about(
            "runwright launch", "the product's Perimeter never says that it does not launch a run (`runwright launch`)")

    def test_the_product_s_perimeter_forbids_setting_a_status_on_its_own(self):
        self.assert_perimeter_rule_about(
            "Runwright status", "the product's Perimeter never says that it does not set a status on its own")


class LaunchSkillTest(unittest.TestCase):
    def test_the_launch_skill_is_not_played_by_a_session_playing_a_role(self):
        skill = (PLUGIN / "skills" / "launch" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("A session playing a role never plays it", skill)


if __name__ == "__main__":
    unittest.main()
