"""A role reads the rules and skills its config names, wherever they live (`specs/features/named-rules-and-skills.md`,
bdridi/runwright#281)."""

import os
import tempfile
import unittest
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from unittest import mock

from runwright import instructions, named
from runwright.adapters.sqlite_store import SqliteStore
from runwright.config import load_config, plugin_root
from runwright.engine import RunState
from runwright.roles import load_roles, prompt


@dataclass
class FakeNode:
    name: str
    prompt: str | None = None


def write(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    return path


class NamedCase(unittest.TestCase):
    """A machine, a project and a harness of the director, each in a folder of the test; the home folder too, since the
    default `[skills] paths` point into it."""

    def setUp(self):
        self.home, self.machine, self.project, self.harness = (self.folder() for _ in range(4))
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": str(self.machine), "HOME": str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)
        write(self.project / ".runwright" / "config.toml", 'project = "acme/app"\n')

    def folder(self) -> Path:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Path(folder.name).resolve()

    def machine_config(self, text: str) -> None:
        write(self.machine / "config.toml", text)

    def project_config(self, text: str) -> None:
        write(self.project / ".runwright" / "config.toml", 'project = "acme/app"\n' + text)

    def rule(self, relative: str, text: str) -> Path:
        return write(self.harness / "rules" / relative, text)

    def skill(self, name: str, root: Path | None = None) -> Path:
        return write((root or self.harness / "skills") / name / "SKILL.md", f"# {name}\n")

    def of(self, role: str, project: bool = True) -> named.Named:
        return named.of(role, str(self.project) if project else None)

    def prompt_of(self, role: str) -> str:
        state = RunState(id="r1", workflow="build", family="building", project="acme/app", issue=7,
                         context={"repo_path": str(self.project)})
        return prompt(load_roles(load_config(str(self.project)))[role], state, FakeNode("develop"), "")

    def the_developer_of_c1(self) -> None:
        self.rule("tdd/R-red-test.md", "Write the failing test before the code.\n")
        self.rule("tdd/more/R-independent-tests.md", "Make each test pass alone.\n")
        self.skill("tdd", self.home / ".claude" / "skills")
        self.machine_config(f'[roles.developer]\nrules = ["{self.harness}/rules/tdd"]\nskills = ["tdd"]\n')


class OnlyTheRoleThatNamesThemTest(NamedCase):
    def test_c1_the_prompt_asks_to_load_the_skill_then_gives_each_rule_under_its_id(self):
        self.the_developer_of_c1()
        write(self.machine / "roles" / "developer.extend.md", "extend")
        text = self.prompt_of("developer")
        places = [text.index(part) for part in (
            "play the role developer.", "developer.extend.md", named.LOAD_LINE,
            f"- tdd ({self.home}/.claude/skills/tdd/SKILL.md)", named.RULES_LINE,
            "### Rule R-red-test\nWrite the failing test before the code.",
            "### Rule R-independent-tests\nMake each test pass alone.", "When you are done, report once")]
        self.assertEqual(sorted(places), places)

    def test_c1_a_role_that_names_nothing_has_neither(self):
        self.the_developer_of_c1()
        text = self.prompt_of("reviewer")
        self.assertNotIn(named.LOAD_LINE, text)
        self.assertNotIn("Make each test pass alone.", text)
        self.assertEqual(named.Named(), self.of("reviewer"))

    def test_c1_an_empty_list_in_the_project_removes_the_rules_and_keeps_the_skill(self):
        self.the_developer_of_c1()
        self.project_config("[roles.developer]\nrules = []\n")
        found = self.of("developer")
        self.assertEqual([], [rule.id for rule in found.rules])
        self.assertEqual(["tdd"], [skill.name for skill in found.skills])
        self.assertEqual(2, len(self.of("developer", project=False).rules))

    def test_a_lone_string_is_read_as_a_list_of_one(self):
        path = self.rule("R-red-test.md", "Red first.")
        self.machine_config(f'[roles.developer]\nrules = "{path}"\n')
        self.assertEqual(["R-red-test"], [rule.id for rule in self.of("developer").rules])

    def test_a_relative_path_counts_from_the_project_folder(self):
        write(self.project / "rules" / "R-ours.md", "Ours.")
        self.skill("house", self.project / "skills")
        self.project_config('[roles.developer]\nrules = ["rules"]\nskills = ["./skills/house"]\n')
        found = self.of("developer")
        self.assertEqual((["R-ours"], ["house"], ()),
                         ([rule.id for rule in found.rules], [skill.name for skill in found.skills], found.problems))

    def test_a_rule_keeps_its_header_and_any_file_name_is_an_id(self):
        path = self.rule("naming.md", "---\nset: x\n---\nName by intent.\n")
        self.machine_config(f'[roles.reviewer]\nrules = ["{path}"]\n')
        self.assertIn("### Rule naming\n---\nset: x\n---\nName by intent.", named.section(self.of("reviewer")))


class EverySkillHasItsPathTest(NamedCase):
    def test_c2_the_role_s_own_skill_and_each_named_skill_carry_the_path_of_their_file(self):
        self.skill("tdd", self.home / ".claude" / "skills")
        self.skill("clean-code")
        for cli in ("claude", "codex"):
            with self.subTest(cli=cli):
                self.machine_config(f'[roles.developer]\ncli = "{cli}"\n'
                                    f'skills = ["tdd", "{self.harness}/skills/clean-code"]\n')
                text = self.prompt_of("developer")
                core = plugin_root() / "skills" / "developer" / "SKILL.md"
                self.assertIn(f"Load the skill /runwright:developer ({core}) and play the role developer.", text)
                self.assertIn(f"- tdd ({self.home}/.claude/skills/tdd/SKILL.md)", text)
                self.assertIn(f"- clean-code ({self.harness}/skills/clean-code/SKILL.md)", text)
                self.assertTrue(core.is_file())

    def test_c2_the_first_folder_of_the_paths_that_has_the_skill_wins(self):
        for root in (".claude", ".agents"):
            self.skill("tdd", self.home / root / "skills")
        self.machine_config('[roles.developer]\nskills = ["tdd"]\n')
        self.assertEqual([self.home / ".claude" / "skills" / "tdd" / "SKILL.md"],
                         [skill.path for skill in self.of("developer").skills])

    def test_the_paths_of_the_config_replace_the_default_ones(self):
        self.skill("tdd")
        self.machine_config(f'[skills]\npaths = ["{self.harness}/skills"]\n[roles.developer]\nskills = ["tdd"]\n')
        self.assertEqual([self.harness / "skills" / "tdd" / "SKILL.md"],
                         [skill.path for skill in self.of("developer").skills])


class NeverSilentTest(NamedCase):
    def findings(self, role: str = "developer") -> list[str]:
        return [finding for finding, _ in self.of(role).problems]

    def test_c3_a_missing_rule_folder_and_an_unknown_skill_are_named_with_their_role(self):
        self.machine_config(f'[roles.developer]\nrules = ["{self.harness}/rules/tddd"]\nskills = ["tdx"]\n')
        self.assertEqual(["developer: skill 'tdx' not found", f"developer: rule '{self.harness}/rules/tddd' not found"],
                         self.findings())
        self.assertEqual("", named.section(self.of("developer")))

    def test_c3_what_was_found_is_still_read(self):
        path = self.rule("R-red-test.md", "Red first.")
        self.machine_config(f'[roles.developer]\nrules = ["{self.harness}/nowhere", "{path}"]\n')
        self.assertEqual(["R-red-test"], [rule.id for rule in self.of("developer").rules])

    def test_c3_a_folder_without_a_rule_is_a_problem(self):
        (self.harness / "rules" / "empty").mkdir(parents=True)
        self.machine_config(f'[roles.developer]\nrules = ["{self.harness}/rules/empty"]\n')
        self.assertEqual([f"developer: rule folder '{self.harness}/rules/empty' holds no rule"], self.findings())

    def test_c3_of_two_files_with_one_id_the_first_named_is_read(self):
        first, second = self.rule("a/R-red-test.md", "First."), self.rule("b/R-red-test.md", "Second.")
        self.machine_config(f'[roles.developer]\nrules = ["{first}", "{second}"]\n')
        found = self.of("developer")
        self.assertEqual(["First."], [rule.text for rule in found.rules])
        self.assertEqual([f"developer: rule 'R-red-test' is named twice ({first} is read, not {second})"],
                         self.findings())

    def test_the_same_file_reached_twice_is_no_duplicate(self):
        path = self.rule("tdd/R-red-test.md", "Red first.")
        self.machine_config(f'[roles.developer]\nrules = ["{self.harness}/rules/tdd", "{path}"]\n')
        self.assertEqual([], self.findings())

    def test_of_two_skills_with_one_name_the_first_named_is_read(self):
        self.skill("tdd", self.home / ".claude" / "skills")
        self.skill("tdd")
        self.machine_config(f'[roles.developer]\nskills = ["tdd", "{self.harness}/skills/tdd"]\n')
        self.assertEqual([self.home / ".claude" / "skills" / "tdd" / "SKILL.md"],
                         [skill.path for skill in self.of("developer").skills])
        self.assertEqual(1, len(self.findings()))

    def test_a_relative_path_of_the_machine_waits_for_a_project(self):
        self.machine_config('[roles.developer]\nrules = ["rules"]\n')
        self.assertEqual((), self.of("developer", project=False).problems)
        self.assertEqual(["developer: rule 'rules' not found"], self.findings())

    def test_the_problems_of_a_config_cover_its_roles_and_its_agents(self):
        self.machine_config('[roles.developer]\nskills = ["tdx"]\n[agents.captain]\nskills = ["cap"]\n')
        config = {**load_config(str(self.project)), "project_dir": str(self.project)}
        self.assertEqual(["developer: skill 'tdx' not found", "captain: skill 'cap' not found"],
                         [finding for finding, _ in named.problems(config)])
        self.assertEqual(["developer: skill 'tdx' not found"],
                         [finding for finding, _ in named.problems(config, agents=False)])


class AgentsTest(NamedCase):
    def test_the_first_mate_reads_what_the_machine_names_for_it(self):
        path = self.rule("R-say-it.md", "Say what you decided alone.")
        self.skill("watch")
        self.machine_config(f'[agents.first-mate]\nrules = ["{path}"]\nskills = ["{self.harness}/skills/watch"]\n')
        printed = instructions.describe("first-mate", "first-mate", None)
        self.assertIn(f"- watch ({self.harness}/skills/watch/SKILL.md)", printed)
        self.assertIn("### Rule R-say-it\nSay what you decided alone.", printed)

    def test_a_project_never_names_anything_for_the_first_mate(self):
        path = self.rule("R-say-it.md", "Say it.")
        self.project_config(f'[agents.first-mate]\nrules = ["{path}"]\n')
        self.assertEqual(named.Named(), self.of("first-mate"))
        self.assertNotIn("R-say-it", instructions.describe("first-mate", "first-mate", str(self.project)))

    def test_a_relative_path_is_a_problem_for_the_first_mate(self):
        self.machine_config('[agents.first-mate]\nrules = ["rules/R-say-it.md"]\n')
        self.assertEqual(["first-mate: rule 'rules/R-say-it.md' not found"],
                         [finding for finding, _ in self.of("first-mate").problems])

    def test_a_captain_reads_the_machine_s_then_its_project_s(self):
        machine, project = self.rule("R-machine.md", "Machine."), self.rule("R-project.md", "Project.")
        self.machine_config(f'[agents.captain]\nrules = ["{machine}"]\n')
        self.assertEqual(["R-machine"], [rule.id for rule in self.of("captain").rules])
        self.project_config(f'[agents.captain]\nrules = ["{project}"]\n')
        self.assertEqual(["R-project"], [rule.id for rule in self.of("captain").rules])


class FingerprintTest(NamedCase):
    def setUp(self):
        super().setUp()
        self.store = SqliteStore(":memory:")
        self.addCleanup(self.store.close)

    def hashes(self) -> dict:
        config = {**load_config(str(self.project)), "project_dir": str(self.project)}
        return {file["path"]: file["hash"] for file in instructions.fingerprint(self.store, config)["files"]}

    def test_c4_each_named_file_is_listed_under_its_role_with_its_hash_never_its_place(self):
        self.the_developer_of_c1()
        hashes = self.hashes()
        self.assertEqual(sha256(b"Write the failing test before the code.\n").hexdigest(),
                         hashes["named:developer/rules/R-red-test.md"])
        self.assertIn("named:developer/rules/R-independent-tests.md", hashes)
        self.assertEqual(sha256(b"# tdd\n").hexdigest(), hashes["named:developer/skills/tdd/SKILL.md"])
        self.assertEqual([], [name for name in hashes if str(self.harness) in name or str(self.home) in name])

    def test_c4_editing_one_rule_changes_that_hash_alone(self):
        self.the_developer_of_c1()
        before = self.hashes()
        self.rule("tdd/R-red-test.md", "Red first, always.\n")
        after = self.hashes()
        self.assertEqual(["named:developer/rules/R-red-test.md"],
                         [name for name in after if after[name] != before[name]])

    def test_a_file_two_roles_name_is_listed_once_per_role(self):
        path = self.rule("R-red-test.md", "Red first.")
        self.machine_config(f'[roles.developer]\nrules = ["{path}"]\n[roles.reviewer]\nrules = ["{path}"]\n')
        hashes = self.hashes()
        self.assertEqual(hashes["named:developer/rules/R-red-test.md"], hashes["named:reviewer/rules/R-red-test.md"])

    def test_what_an_agent_reads_is_not_in_the_fingerprint_of_a_run(self):
        path = self.rule("R-say-it.md", "Say it.")
        self.machine_config(f'[agents.first-mate]\nrules = ["{path}"]\n[agents.captain]\nrules = ["{path}"]\n')
        self.assertEqual([], [name for name in self.hashes() if name.startswith("named:")])


if __name__ == "__main__":
    unittest.main()
