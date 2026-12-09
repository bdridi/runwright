"""The effective instruction files of a project and their fingerprint (ADR 0002, decisions 4 and 5)."""

import os
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path
from unittest import mock

from runwright import instructions
from runwright.adapters.sqlite_store import SqliteStore
from runwright.config import load_config


SEEDS = ("amor-fati", "dichotomy-of-control", "evening-review", "memento-mori", "not-true-not-said",
         "obstacle-is-the-way", "premeditatio-malorum", "tidy-first", "view-from-above")
SEED_NAMES = [f"plugin:philosophy/meditations/{seed}.md" for seed in SEEDS]
VALUES_NAME = "plugin:philosophy/values.md"
# without any listed set: the `tdd` rules (the diagnoser) and `clean-code` (the reviewer), sorted by id
ALWAYS_READ = ("R-independent-tests", "R-intent-names", "R-kill-mutants", "R-minimal-code", "R-no-clever-code",
               "R-red-test", "R-refactor-green", "R-smallest-change", "R-story-functions")
RULE_NAMES = [f"plugin:philosophy/rules/{rule}.md" for rule in ALWAYS_READ]


def write(root: Path, relative: str, content: str) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    return path


def digest(content: str) -> str:
    return sha256(content.encode()).hexdigest()


class FingerprintTestCase(unittest.TestCase):
    def setUp(self):
        self.home, self.project = self.folder(), self.folder()
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)
        write(self.home, "roles/developer.md", "machine developer")
        write(self.project, ".runwright/roles/reviewer.md", "project reviewer")
        write(self.project, "AGENTS.md", "home rules")
        self.config = {**load_config(None), "project_dir": str(self.project),
                       "repos": [{"name": "runwright", "path": str(self.project)}]}
        self.store = SqliteStore(":memory:")
        self.addCleanup(self.store.close)

    def folder(self) -> Path:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Path(folder.name)

    def fingerprint(self, **kwargs) -> dict:
        return instructions.fingerprint(self.store, self.config, **kwargs)

    def hashes(self, **kwargs) -> dict:
        return {file["path"]: file["hash"] for file in self.fingerprint(**kwargs)["files"]}


class EffectiveFilesTest(FingerprintTestCase):
    def test_each_file_is_named_by_its_layer_with_the_hash_of_its_content(self):
        hashes = self.hashes()
        self.assertEqual(digest("machine developer"), hashes["machine:roles/developer.md"])
        self.assertEqual(digest("project reviewer"), hashes["project:roles/reviewer.md"])
        self.assertEqual(digest("home rules"), hashes["project:AGENTS.md"])
        for skill in ("developer", "ddd"):
            shipped = Path(__file__).resolve().parent.parent / "skills" / skill / "SKILL.md"
            self.assertEqual(sha256(shipped.read_bytes()).hexdigest(), hashes[f"plugin:skills/{skill}/SKILL.md"])

    def test_the_order_is_plugin_machine_project_then_the_agents_md(self):
        write(self.home, "roles/reviewer.md", "machine reviewer")
        write(self.home, "philosophy/values.md", "machine values")
        write(self.project, ".runwright/philosophy/values.md", "project values")
        roles = ("product", "architect", "developer", "diagnoser", "reviewer")
        plugin = [f"plugin:skills/{skill}/{file}" for skill in roles for file in ("SKILL.md", "method.md")]
        plugin += [f"plugin:skills/{rule}/SKILL.md" for rule in ("ddd", "ux")]
        names = [file["path"] for file in self.fingerprint()["files"]]
        self.assertEqual(plugin + [VALUES_NAME] + RULE_NAMES + SEED_NAMES
                         + ["machine:roles/developer.md", "machine:roles/reviewer.md", "machine:philosophy/values.md",
                            "project:roles/reviewer.md", "project:philosophy/values.md", "project:AGENTS.md"], names)

    def test_the_shipped_method_of_a_role_carries_the_hash_of_its_content(self):
        shipped = Path(__file__).resolve().parent.parent / "skills" / "developer" / "method.md"
        self.assertEqual(sha256(shipped.read_bytes()).hexdigest(), self.hashes()["plugin:skills/developer/method.md"])

    def test_an_override_takes_the_place_of_the_plugin_method_in_the_fingerprint(self):
        write(self.project, ".runwright/roles/developer.override.md", "project method")
        write(self.home, "roles/developer.extend.md", "machine extend")
        names = self.hashes().keys()
        self.assertIn("project:roles/developer.override.md", names)
        self.assertIn("machine:roles/developer.extend.md", names)
        self.assertNotIn("plugin:skills/developer/method.md", names)

    def test_an_override_masked_by_a_stronger_layer_is_not_in_the_fingerprint(self):
        write(self.home, "roles/developer.override.md", "machine method")
        write(self.project, ".runwright/roles/developer.override.md", "project method")
        self.assertNotIn("machine:roles/developer.override.md", self.hashes())

    def test_no_name_carries_an_absolute_path(self):
        for name in self.hashes():
            self.assertRegex(name, r"^(plugin|machine|project):[^/]")

    def test_another_repo_names_its_agents_md_by_its_name_after_home(self):
        api = self.folder()
        write(api, "AGENTS.md", "api rules")
        self.config["repos"] = [{"name": "api", "path": str(api)},
                                {"name": "runwright", "path": str(self.project), "role": "home"}]
        names = [file["path"] for file in self.fingerprint()["files"]]
        self.assertEqual(["project:AGENTS.md", "project:repos/api/AGENTS.md"], names[-2:])

    def test_a_relative_repo_path_starts_from_the_project_folder(self):
        write(self.project, "api/AGENTS.md", "api rules")
        self.config["repos"].append({"name": "api", "path": "api"})
        self.assertEqual(digest("api rules"), self.hashes()["project:repos/api/AGENTS.md"])

    def test_a_role_without_a_skill_in_the_plugin_adds_no_plugin_file(self):
        before = set(self.hashes())
        self.config["roles"] = {**self.config["roles"], "qa": {"results": ["done"]}}
        self.assertEqual(before, set(self.hashes()))

    def test_without_a_project_folder_only_the_plugin_and_the_machine_remain(self):
        del self.config["project_dir"]
        self.assertEqual({"plugin", "machine"}, {name.split(":")[0] for name in self.hashes()})

    def test_the_hash_of_the_set_covers_the_sorted_pairs(self):
        found = self.fingerprint()
        pairs = sorted((file["path"], file["hash"]) for file in found["files"])
        self.assertEqual(digest("\n".join(f"{path}\t{hash}" for path, hash in pairs)), found["hash"])


class PhilosophyInTheFingerprintTest(FingerprintTestCase):
    def test_a_machine_rule_and_a_project_meditation_carry_their_layer_and_hash(self):
        write(self.home, "philosophy/rules/R-red-test.md", "machine rule")
        write(self.project, ".runwright/philosophy/meditations/mine.md", "project meditation")
        hashes = self.hashes()
        self.assertEqual(digest("machine rule"), hashes["machine:philosophy/rules/R-red-test.md"])
        self.assertEqual(digest("project meditation"), hashes["project:philosophy/meditations/mine.md"])

    def test_a_masked_rule_is_not_in_it_and_the_off_file_removing_it_is(self):
        write(self.home, "philosophy/rules/R-red-test.md", "machine rule")
        write(self.project, ".runwright/philosophy/rules/R-red-test.md", "---\noff: true\n---\n")
        names = self.hashes().keys()
        self.assertNotIn("machine:philosophy/rules/R-red-test.md", names)
        self.assertIn("project:philosophy/rules/R-red-test.md", names)

    def test_a_rule_of_a_single_role_is_in_it_too(self):
        write(self.home, "philosophy/rules/R-review.md", "---\nroles: [reviewer]\n---\nBatch.\n")
        self.assertIn("machine:philosophy/rules/R-review.md", self.hashes())

    def test_a_malformed_file_or_one_without_id_is_not_in_it(self):
        write(self.home, "philosophy/values.md", "---\nnever closed\n")
        write(self.home, "philosophy/rules/red-test.md", "no id")
        self.assertEqual([], [name for name in self.hashes() if name.startswith("machine:philosophy/")])

    def test_the_values_the_always_read_rules_and_the_plugin_meditations_are_in_it(self):
        names = self.hashes()
        self.assertEqual([VALUES_NAME, *RULE_NAMES, *SEED_NAMES],
                         [name for name in names if name.startswith("plugin:philosophy/")])


class SameFilesSameFingerprintTest(FingerprintTestCase):
    def test_without_editing_anything_two_fingerprints_are_equal(self):
        self.assertEqual(self.fingerprint(), self.fingerprint())

    def test_an_edit_changes_the_set_and_only_that_file(self):
        before, old = self.fingerprint()["hash"], self.hashes()
        write(self.home, "roles/developer.md", "machine developer, edited")
        after, new = self.fingerprint()["hash"], self.hashes()
        self.assertNotEqual(before, after)
        self.assertEqual(old.keys(), new.keys())
        self.assertEqual(["machine:roles/developer.md"], [path for path in old if old[path] != new[path]])


class KeptTextsTest(FingerprintTestCase):
    def kept(self, content: str) -> int:
        query = "SELECT count(*) FROM instruction_texts WHERE hash = ?"
        return self.store._db.execute(query, (digest(content),)).fetchone()[0]

    def test_the_old_and_new_content_of_a_file_can_be_read_back(self):
        old = self.hashes()["machine:roles/developer.md"]
        write(self.home, "roles/developer.md", "machine developer, edited")
        new = self.hashes()["machine:roles/developer.md"]
        self.assertEqual("machine developer", self.store.instruction_text(old))
        self.assertEqual("machine developer, edited", self.store.instruction_text(new))

    def test_ten_fingerprints_without_change_keep_a_single_copy(self):
        for _ in range(10):
            self.fingerprint()
        self.assertEqual(1, self.kept("machine developer"))

    def test_an_unknown_hash_returns_no_text(self):
        self.assertIsNone(self.store.instruction_text(digest("never read")))


class PluginUpdateTest(FingerprintTestCase):
    def test_the_same_skills_installed_under_another_version_give_the_same_fingerprint(self):
        installs = self.folder()
        for version in ("0.29.0", "0.30.0"):
            write(installs, f"{version}/skills/developer/SKILL.md", "developer skill")
            write(installs, f"{version}/skills/ddd/SKILL.md", "ddd guide")
        self.assertEqual(self.fingerprint(plugin_dir=installs / "0.29.0"),
                         self.fingerprint(plugin_dir=installs / "0.30.0"))
