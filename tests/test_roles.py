"""Tests of the role table and the prompt of a turn."""

import os
import tempfile
import tomllib
import unittest
from dataclasses import dataclass
from pathlib import Path
from unittest import mock

from runwright.config import plugin_root
from runwright.engine import RunState
from runwright.instructions import RoleFile, role_files
from runwright.roles import Role, load_roles, prompt

CONFIG = tomllib.loads((Path(__file__).resolve().parent.parent / "config" / "default.toml").read_text())


@dataclass
class FakeNode:
    name: str
    prompt: str | None = None


class TestLoadRoles(unittest.TestCase):
    def test_loads_the_five_built_in_roles(self):
        roles = load_roles(CONFIG)
        self.assertEqual(set(roles), {"product", "architect", "developer", "diagnoser", "reviewer"})
        self.assertEqual(roles["diagnoser"].results, ["reproduced", "not_reproduced", "not_a_bug", "blocked"])
        self.assertEqual(roles["developer"].results, ["done", "blocked"])
        self.assertEqual(roles["developer"].model, "sonnet")

    def test_default_values(self):
        role = load_roles({"roles": {"qa": {"results": ["done"]}}})["qa"]
        self.assertEqual((role.skill, role.cli), ("qa", "claude"))


class TestRoleInstructions(unittest.TestCase):
    """`.runwright/roles/<role>.md`: the machine, then the project; the prompt cites them if they exist."""

    def setUp(self):
        self.home, self.project = tempfile.mkdtemp(), tempfile.mkdtemp()
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": self.home})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.role = Role("diagnoser", "diagnoser", results=["reproduced"])
        self.state = RunState(id="r7", workflow="heal", family="building", project="acme/app", issue=12,
                              context={"repo_path": self.project})

    def write(self, root, text, name="diagnoser.md"):
        path = Path(root) / ("roles" if root == self.home else ".runwright/roles") / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def test_a_run_with_a_slot_tells_the_worker_to_export_its_variables(self):
        self.state.context.update(slot=0, port_base=20000, ports_per_run=20)
        text = prompt(self.role, self.state, FakeNode("diagnose"), "")
        self.assertIn("export RUNWRIGHT_RUN_SLOT=0 RUNWRIGHT_PORT_BASE=20000 RUNWRIGHT_PORTS_PER_RUN=20", text)

    def test_a_run_without_a_slot_does_not_speak_of_ports(self):
        self.assertNotIn("RUNWRIGHT_PORT", prompt(self.role, self.state, FakeNode("diagnose"), ""))

    def test_a_shaping_is_told_where_its_specs_go_right_after_its_instruction(self):
        self.state.context["specs"] = "docs/specs"
        text = prompt(self.role, self.state, FakeNode("frame"), "Frame it.")
        self.assertIn("Instruction: Frame it.\n\nSpecs: root `docs/specs` ([specs] dir)", text)

    def test_a_run_without_a_specs_root_is_told_nothing_about_specs(self):
        self.assertNotIn("Specs:", prompt(self.role, self.state, FakeNode("diagnose"), "Look."))

    def test_without_a_layer_file_the_prompt_only_names_the_plugin_method(self):
        text = prompt(Role("developer", "developer", results=["done"]), self.state, FakeNode("code"), "")
        self.assertIn(f"Read your method before you start: {plugin_root() / 'skills/developer/method.md'}\n", text)
        self.assertNotIn("Precedence: your core (the skill)", text)

    def test_a_role_without_a_method_or_file_has_nothing_to_read(self):
        text = prompt(Role("qa", "qa", results=["done"]), self.state, FakeNode("check"), "")
        self.assertNotIn("before you start", text)

    def test_the_machine_then_the_project_in_this_order(self):
        machine, project = self.write(self.home, "a"), self.write(self.project, "b")
        text = prompt(self.role, self.state, FakeNode("diagnose"), "")
        self.assertLess(text.index(str(machine)), text.index(str(project)))
        self.assertIn("Precedence: your core (the skill) and the charters, gates and trust the run enforces always win; "
                      "then the project, then the machine, then the plugin.", text)
        self.assertEqual([RoleFile("extend", "machine", machine), RoleFile("extend", "project", project)],
                         role_files("diagnoser", "diagnoser", self.project)[2:])

    def test_the_prompt_names_the_override_instead_of_the_plugin_method_then_the_extends(self):
        override = self.write(self.project, "mine", "developer.override.md")
        extend = self.write(self.home, "also", "developer.extend.md")
        text = prompt(Role("developer", "developer", results=["done"]), self.state, FakeNode("code"), "")
        expected = [f"- method (project override): {override}", f"- extend (machine): {extend}", "Precedence:"]
        places = [text.index(each) for each in ["Load the skill", *expected]]
        self.assertEqual(sorted(places), places)
        self.assertNotIn(str(plugin_root() / "skills/developer/method.md"), text)


class TestPrompt(unittest.TestCase):
    def setUp(self):
        self.role = Role("developer", "developer", "claude", "sonnet", ["done", "blocked"], "code in its worktree")
        self.state = RunState(id="r7", workflow="build", family="building", project="acme/app", issue=12)

    def test_says_the_skill_the_item_and_the_node(self):
        text = prompt(self.role, self.state, FakeNode("code"), "Implement the plan.")
        for expected in ("/runwright:developer", "acme/app#12", "node: code", "Implement the plan."):
            self.assertIn(expected, text)

    def test_says_how_to_report_and_the_allowed_results(self):
        text = prompt(self.role, self.state, FakeNode("code"), "")
        self.assertIn("runwright report --run r7 --result", text)
        self.assertIn("runwright ask --run r7 --to", text)
        self.assertIn("done, blocked", text)

    def test_the_command_carries_the_unit_key(self):
        text = prompt(self.role, self.state, FakeNode("code"), "", "r7:code:2:api")
        self.assertIn("runwright report --run r7 --unit r7:code:2:api --result", text)
        self.assertIn("runwright ask --run r7 --unit r7:code:2:api --to", text)

    def test_says_to_run_a_cut_question_again_as_it_is(self):
        text = " ".join(prompt(self.role, self.state, FakeNode("code"), "").split())
        self.assertIn("the command waits and prints the answer; give it a 10-minute timeout", text)
        self.assertIn("run it again as it is: it waits for the same question", text)

    def test_includes_the_useful_reports(self):
        self.state.context["reports"] = {"plan": {"result": "done", "summary": "three tasks"}}
        self.assertIn("plan: done - three tasks", prompt(self.role, self.state, FakeNode("code"), ""))

    def test_a_request_without_an_issue(self):
        state = RunState(id="r8", workflow="shape", family="shaping", project="acme/app", request="add search")
        self.assertIn("request for acme/app: add search", prompt(self.role, state, FakeNode("n"), ""))

    def test_c2_a_shaping_on_an_issue_shows_the_issue_then_its_request(self):
        state = RunState(id="r9", workflow="shape", family="shaping", project="acme/app", issue=120,
                         request="## #120 Search")
        text = prompt(self.role, state, FakeNode("n"), "")
        self.assertIn("issue acme/app#120\n\nRequest:\n## #120 Search", text)

    def test_c2_a_building_prompt_is_unchanged(self):
        self.assertIn("Item: issue acme/app#12\n\nWorkflow:", prompt(self.role, self.state, FakeNode("code"), ""))

    def told(self, level: str, **gates) -> str:
        self.state.trust, self.state.gates = level, gates
        return prompt(self.role, self.state, FakeNode("code"), "")

    def test_c1_under_full_and_review_the_prompt_says_the_roles_settle(self):
        """@product-decides-by-trust-C1, @architect-decides-by-trust-C1"""
        for level in ("full", "review"):
            self.assertIn(f"Trust level of this run: {level}. Product and the architect settle their questions, "
                          "without the director.", self.told(level))

    def test_c3_under_any_other_level_the_prompt_says_the_director_decides_product_questions(self):
        """@product-decides-by-trust-C3"""
        for level in ("supervised", "hands-off"):
            self.assertIn(f"Trust level of this run: {level}. The director decides its product questions, on "
                          "product's recommendation.", self.told(level))

    def test_c3_once_the_director_approves_the_plan_the_architect_settles_alone(self):
        """@architect-decides-by-trust-C3"""
        for policy in ("ask", "park"):
            self.assertIn("The director decides the plan at its gate; after it the architect settles its technical "
                          "questions alone, except what cannot be undone, which the director decides.",
                          self.told("supervised", plan=policy))

    def test_c3_without_a_wait_on_the_plan_the_exception_covers_the_plan_too(self):
        """@architect-decides-by-trust-C3"""
        for gates in ({"plan": "skip"}, {"merge": "ask"}):
            self.assertIn("The architect settles its technical questions alone, except what cannot be undone, the "
                          "plan included, which the director decides.", self.told("hands-off", **gates))

    def test_c1_every_building_role_reads_the_closed_list(self):
        """@architect-decides-by-trust-C1"""
        for level in ("full", "supervised"):
            text = self.told(level)
            for kind in ("`stored-data`", "`sent-outside`", "`client-contract`"):
                self.assertIn(kind, text)
            self.assertIn("when nothing can be named, the choice can be undone", text)

    def test_a_shaping_prompt_says_nothing_of_who_settles_product_questions(self):
        self.state.family = "shaping"
        text = prompt(self.role, self.state, FakeNode("frame"), "")
        self.assertNotIn("Trust level", text)
        self.assertNotIn("cannot be undone", text)


if __name__ == "__main__":
    unittest.main()
