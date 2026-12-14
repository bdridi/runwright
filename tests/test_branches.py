"""Branch names: one prefix per issue type, taken from the layered `[branches]` table."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from runwright import actions, branches, effective
from runwright.config import load_config
from tests.test_actions import _ctx, _Issue

TITLE = "Captain card: meet the mission's captain"
SLUG = "captain-card-meet-the-mission-s-captain"


class _Layers(unittest.TestCase):
    """A throwaway machine and project, whose config each test writes."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home, self.project = Path(folder.name, "home"), Path(folder.name, "project")
        self.home.mkdir()
        (self.project / ".runwright").mkdir(parents=True)
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def config(self, machine: str = "", project: str = "") -> dict:
        (self.home / "config.toml").write_text(machine)
        (self.project / ".runwright" / "config.toml").write_text(project)
        return {**load_config(str(self.project)), "project_dir": str(self.project)}

    def branch(self, config: dict, issue_type: str | None, number: int = 148) -> str:
        ctx = _ctx(config, issue=number)
        ctx.ports.code_host.issues[number] = _Issue(number, TITLE, type=issue_type)
        actions.worktree(ctx)
        return ctx.state.context["repos"]["app"]["branch"]


class DefaultTableTest(_Layers):
    def test_c1_the_branch_of_a_building_takes_the_prefix_of_its_type(self):
        config = self.config()
        for issue_type, prefix in (("Feature", "feat"), ("Bug", "fix"), ("Task", "chore"), ("Spike", "spike"),
                                   ("Opportunity", "shape"), ("Idea", "shape"), ("Need", "shape")):
            with self.subTest(issue_type):
                self.assertEqual(f"{prefix}/148-{SLUG}", self.branch(config, issue_type))

    def test_c1_without_a_type_or_of_an_unknown_type_the_branch_is_chore(self):
        config = self.config()
        for issue_type in (None, "Epic"):
            with self.subTest(issue_type):
                self.assertEqual(f"chore/148-{SLUG}", self.branch(config, issue_type))


class ShapingTest(_Layers):
    def test_c3_a_shaping_is_prefixed_shape_whatever_the_issue_type(self):
        config = self.config(project='[branches]\nFeature = "feature"\n')
        for issue_type, number in (("Opportunity", 124), ("Feature", 60)):
            with self.subTest(issue_type):
                ctx = _ctx(config, issue=number, family="shaping")
                ctx.ports.code_host.issues[number] = _Issue(number, TITLE, type=issue_type)
                actions.worktree(ctx)
                self.assertEqual(f"shape/{number}-{SLUG}", ctx.state.context["repos"]["app"]["branch"])


class LayeredTableTest(_Layers):
    MACHINE = '[branches]\nTask = "task"\n'
    PROJECT = '[branches]\nBug = "bugfix"\n'

    def test_c2_the_machine_and_the_project_replace_the_plugin_key_by_key(self):
        config = self.config(self.MACHINE, self.PROJECT)
        for issue_type, prefix in (("Task", "task"), ("Bug", "bugfix"), ("Feature", "feat")):
            with self.subTest(issue_type):
                self.assertEqual(f"{prefix}/148-{SLUG}", self.branch(config, issue_type))

    def test_c2_the_effective_config_says_the_layer_of_each_prefix(self):
        self.config(self.MACHINE, self.PROJECT)
        found = {entry.key: (entry.value, entry.layer) for entry in effective.layered(str(self.project), None)}
        self.assertEqual([("task", "machine"), ("bugfix", "project"), ("feat", "plugin")],
                         [found[f"branches.{key}"] for key in ("Task", "Bug", "Feature")])


class ExistingBranchTest(_Layers):
    OLD = "runwright/150-captain-card"

    def resumed(self, repo: str):
        ctx = _ctx(self.config(), issue=150, context={"repos": {"app": {"branch": self.OLD}}})
        ctx.repo = {"name": repo, "path": f"/{repo}"}
        actions.worktree(ctx)
        return ctx

    def test_c4_a_resumed_run_keeps_its_branch(self):
        self.assertEqual(self.OLD, self.resumed("app").state.context["repos"]["app"]["branch"])

    def test_c4_a_repo_that_came_into_play_later_takes_the_run_branch(self):
        ctx = self.resumed("web")
        self.assertEqual([("/web", self.OLD)], ctx.ports.orchestrator.created)


class InvalidPrefixTest(_Layers):
    def test_c5_an_invalid_prefix_is_refused_without_creating_a_branch(self):
        for value in ("my fix", "", "a..b", "fix/", "/fix", ".fix", "fix.", "a//b", "a/.b", "-fix", "a.lock"):
            with self.subTest(value):
                ctx = _ctx(self.config(project=f'[branches]\nBug = "{value}"\n'))
                ctx.ports.code_host.issues[42] = _Issue(42, TITLE, type="Bug")
                with self.assertRaises(branches.InvalidPrefix) as refusal:
                    actions.worktree(ctx)
                self.assertEqual(f'invalid branch prefix "{value}" for branches.Bug (project): '
                                 "use letters, digits, '.', '_', '-' or an inner '/'", str(refusal.exception))
                self.assertEqual([], ctx.ports.orchestrator.created)

    def test_c5_an_inner_slash_and_the_allowed_signs_pass(self):
        config = self.config(project='[branches]\nBug = "team/bug_fix-1.x"\n')
        self.assertEqual(f"team/bug_fix-1.x/148-{SLUG}", self.branch(config, "Bug"))

    def test_c5_the_refusal_names_the_layer_that_gives_the_value(self):
        config = self.config(machine='[branches]\n"*" = "my work"\n')
        self.assertEqual(['invalid branch prefix "my work" for branches.* (machine): '
                          "use letters, digits, '.', '_', '-' or an inner '/'"], branches.errors(config))
