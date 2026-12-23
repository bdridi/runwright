import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from runwright import config as cfg
from runwright import trust


def _write(tmp_folder: Path, content: str) -> None:
    tmp_folder.mkdir(parents=True, exist_ok=True)
    (tmp_folder / "config.toml").write_text(content)


class TestConfig(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.home = self.tmp / "home"
        self.project = self.tmp / "my-project"
        self.project.mkdir()
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_repo_defaults_are_loaded(self):
        c = cfg.load_config(None)
        self.assertEqual(c["bridge"], {"terminal": ""})
        self.assertEqual(c["max_exchange_rounds"], 3)
        self.assertEqual(c["roles"]["developer"]["model"], "sonnet")

    def test_c2_workers_run_unattended_unless_a_layer_says_otherwise(self):
        self.assertEqual("bypassPermissions", cfg.load_config(None)["workers"]["permission_mode"])
        _write(self.home, '[workers]\npermission_mode = "acceptEdits"\n')
        self.assertEqual("acceptEdits", cfg.load_config(str(self.project))["workers"]["permission_mode"])
        _write(self.project / ".runwright", '[workers]\npermission_mode = "plan"\n')
        self.assertEqual("plan", cfg.load_config(str(self.project))["workers"]["permission_mode"])

    def test_in_review_the_merge_waits_for_the_director_and_the_rest_passes(self):
        c = cfg.load_config(None)
        self.assertEqual("ask", trust.policy(c, "review", "build", "merge"))
        self.assertEqual("skip", trust.policy(c, "review", "build", "plan"))

    def test_runwright_home_follows_the_environment_variable(self):
        self.assertEqual(cfg.runwright_home(), self.home)

    def test_the_machine_overrides_the_defaults_deeply(self):
        _write(self.home, '[roles.developer]\nmodel = "opus"\n')
        c = cfg.load_config(None)
        self.assertEqual(c["roles"]["developer"]["model"], "opus")
        self.assertEqual(c["roles"]["developer"]["cli"], "claude")

    def test_the_project_overrides_the_machine(self):
        _write(self.home, "[capacity]\nlanes = 3\n")
        _write(self.project / ".runwright", 'project = "acme/app"\n[capacity]\nlanes = 5\n')
        c = cfg.load_config(str(self.project))
        self.assertEqual(c["capacity"]["building"], {"lanes": 5, "machine_lanes": 10})
        self.assertEqual(c["project"], "acme/app")

    def test_the_old_flat_capacity_becomes_the_building_lanes(self):
        _write(self.home, "[capacity]\nlanes = 3\nmachine_lanes = 7\n")
        c = cfg.load_config(str(self.project))
        self.assertEqual({"building": {"lanes": 3, "machine_lanes": 7},
                          "shaping": {"lanes": 2, "machine_lanes": 10}}, c["capacity"])

    def test_within_a_same_layer_the_per_family_form_wins_over_the_flat_form(self):
        _write(self.home, "[capacity]\nlanes = 3\n[capacity.building]\nlanes = 6\n")
        self.assertEqual(6, cfg.load_config(None)["capacity"]["building"]["lanes"])

    def test_the_project_overrides_a_flat_value_of_the_machine(self):
        _write(self.home, "[capacity]\nlanes = 3\n")
        _write(self.project / ".runwright", "[capacity.building]\nlanes = 5\n")
        self.assertEqual(5, cfg.load_config(str(self.project))["capacity"]["building"]["lanes"])

    def test_a_project_without_repos_has_a_repo_named_like_its_folder(self):
        c = cfg.load_config(str(self.project))
        self.assertEqual(c["repos"], [{"name": "my-project", "path": str(self.project)}])

    def test_a_project_without_repos_names_its_repo_like_its_github_repo(self):
        """#36: the clone keeps an old folder name; the repo's key is that of the GitHub repo of `project`."""
        _write(self.project / ".runwright", 'project = "acme/app"\n')
        c = cfg.load_config(str(self.project))
        self.assertEqual(c["repos"], [{"name": "app", "path": str(self.project)}])

    def test_the_project_repos_are_kept(self):
        _write(self.project / ".runwright", '[[repos]]\nname = "api"\npath = "/x/api"\n')
        self.assertEqual(cfg.load_config(str(self.project))["repos"], [{"name": "api", "path": "/x/api"}])

    def test_the_registry_returns_a_project_folder_by_its_repo_or_its_alias(self):
        _write(self.home, f'[projects.app]\nproject = "acme/app"\npath = "{self.project}"\n')
        machine = cfg.load_config(None)
        self.assertEqual(cfg.registered_dir("acme/app", machine), str(self.project))
        self.assertEqual(cfg.registered_dir("app", machine), str(self.project))
        self.assertIsNone(cfg.registered_dir("acme/other", machine))
        self.assertIsNone(cfg.registered_dir(None, machine))

    def test_the_name_of_a_project_is_its_alias_in_the_registry_else_its_github_repo(self):
        registry = {"projects": {"orchard": {"project": "acme/app"}}}
        self.assertEqual("orchard", cfg.project_name("acme/app", registry))
        self.assertEqual("other", cfg.project_name("acme/other", registry))
        self.assertEqual("app", cfg.project_name("acme/app", {}))

    def test_the_config_of_a_registered_project_is_read_in_its_folder(self):
        _write(self.home, f'[projects.app]\nproject = "acme/app"\npath = "{self.project}"\n')
        _write(self.project / ".runwright", '[fields]\nstatus = "Legacy status"\n')
        machine = cfg.load_config(None)
        project = cfg.project_config("acme/app", machine)
        self.assertEqual(project["fields"]["status"], "Legacy status")
        self.assertEqual(project["project_dir"], str(self.project))
        self.assertIs(cfg.project_config("acme/other", machine), machine)

    def test_merge_does_not_change_its_inputs(self):
        base = {"a": {"b": 1}}
        outcome = cfg.merge(base, {"a": {"c": 2}, "d": 3})
        self.assertEqual(outcome, {"a": {"b": 1, "c": 2}, "d": 3})
        self.assertEqual(base, {"a": {"b": 1}})

    def test_merge_replaces_the_lists(self):
        self.assertEqual(cfg.merge({"x": [1, 2]}, {"x": [3]}), {"x": [3]})


class TestFile(unittest.TestCase):
    def test_the_queue_knows_the_qualified_value(self):
        self.assertEqual(cfg.queue_settings({})["qualified"], "qualified")


if __name__ == "__main__":
    unittest.main()
