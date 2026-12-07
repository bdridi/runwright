"""Tests de la table des rôles et du prompt d'un tour."""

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
    def test_charge_les_cinq_roles_integres(self):
        roles = load_roles(CONFIG)
        self.assertEqual(set(roles), {"product", "architect", "developer", "diagnoser", "reviewer"})
        self.assertEqual(roles["diagnoser"].results, ["reproduced", "not_reproduced", "not_a_bug", "blocked"])
        self.assertEqual(roles["developer"].results, ["done", "blocked"])
        self.assertEqual(roles["developer"].model, "sonnet")

    def test_valeurs_par_defaut(self):
        role = load_roles({"roles": {"qa": {"results": ["done"]}}})["qa"]
        self.assertEqual((role.skill, role.cli), ("qa", "claude"))


class TestInstructionsDuRole(unittest.TestCase):
    """`.runwright/roles/<rôle>.md` : la machine, puis le projet ; le prompt les cite s'ils existent."""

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

    def test_un_run_avec_slot_dit_au_worker_d_exporter_ses_variables(self):
        self.state.context.update(slot=0, port_base=20000, ports_per_run=20)
        text = prompt(self.role, self.state, FakeNode("diagnose"), "")
        self.assertIn("export RUNWRIGHT_RUN_SLOT=0 RUNWRIGHT_PORT_BASE=20000 RUNWRIGHT_PORTS_PER_RUN=20", text)

    def test_un_run_sans_slot_ne_parle_pas_de_ports(self):
        self.assertNotIn("RUNWRIGHT_PORT", prompt(self.role, self.state, FakeNode("diagnose"), ""))

    def test_sans_fichier_de_couche_le_prompt_ne_nomme_que_la_methode_du_plugin(self):
        text = prompt(Role("developer", "developer", results=["done"]), self.state, FakeNode("code"), "")
        self.assertIn(f"Read your method before you start: {plugin_root() / 'skills/developer/method.md'}\n", text)
        self.assertNotIn("Precedence: your core (the skill)", text)  # la philosophie a sa propre préséance

    def test_un_role_sans_methode_ni_fichier_n_a_rien_a_lire(self):
        text = prompt(Role("qa", "qa", results=["done"]), self.state, FakeNode("check"), "")
        self.assertNotIn("before you start", text)

    def test_la_machine_puis_le_projet_dans_cet_ordre(self):
        machine, project = self.write(self.home, "a"), self.write(self.project, "b")
        text = prompt(self.role, self.state, FakeNode("diagnose"), "")
        self.assertLess(text.index(str(machine)), text.index(str(project)))
        self.assertIn("Precedence: your core (the skill) and the charters, gates and trust the run enforces always win; "
                      "then the project, then the machine, then the plugin.", text)
        self.assertEqual([RoleFile("extend", "machine", machine), RoleFile("extend", "project", project)],
                         role_files("diagnoser", "diagnoser", self.project)[2:])

    def test_le_prompt_nomme_l_override_a_la_place_de_la_methode_du_plugin_puis_les_extends(self):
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

    def test_dit_le_skill_l_element_et_le_noeud(self):
        text = prompt(self.role, self.state, FakeNode("code"), "Implement the plan.")
        for expected in ("/runwright:developer", "acme/app#12", "node: code", "Implement the plan."):
            self.assertIn(expected, text)

    def test_dit_comment_rendre_et_les_resultats_permis(self):
        text = prompt(self.role, self.state, FakeNode("code"), "")
        self.assertIn("runwright report --run r7 --result", text)
        self.assertIn("runwright ask --run r7 --to", text)
        self.assertIn("done, blocked", text)

    def test_la_commande_porte_la_cle_d_unite(self):
        text = prompt(self.role, self.state, FakeNode("code"), "", "r7:code:2:api")
        self.assertIn("runwright report --run r7 --unit r7:code:2:api --result", text)
        self.assertIn("runwright ask --run r7 --unit r7:code:2:api --to", text)

    def test_inclut_les_rapports_utiles(self):
        self.state.context["reports"] = {"plan": {"result": "done", "summary": "three tasks"}}
        self.assertIn("plan: done - three tasks", prompt(self.role, self.state, FakeNode("code"), ""))

    def test_une_demande_sans_issue(self):
        state = RunState(id="r8", workflow="shape", family="shaping", project="acme/app", request="add search")
        self.assertIn("request for acme/app: add search", prompt(self.role, state, FakeNode("n"), ""))


if __name__ == "__main__":
    unittest.main()
