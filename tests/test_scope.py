"""Tests of the pure "which repos to play" logic (runwright/scope.py)."""

import unittest
from types import SimpleNamespace

from runwright import scope

SPECS = {"name": "specs", "path": "/specs", "role": "home"}
API = {"name": "api", "path": "/api"}
WEB = {"name": "web", "path": "/web"}
REPOS = [SPECS, API, WEB]


class TestHomeRepo(unittest.TestCase):
    def test_the_home_repo_is_not_a_code_repo(self):
        self.assertEqual([API, WEB], scope.code_repos(REPOS))

    def test_a_lone_home_repo_is_also_the_code_repo(self):
        self.assertEqual([SPECS], scope.code_repos([SPECS]))
        self.assertEqual(["specs"], scope.resolve_in_play([SPECS], None))

    def test_the_home_repo_is_the_one_of_the_plan_else_the_first(self):
        self.assertEqual(SPECS, scope.home_repo(REPOS))
        self.assertEqual(API, scope.home_repo([API, WEB]))


class TestReposInPlay(unittest.TestCase):
    def test_the_issue_block_gives_the_repos_in_config_order(self):
        self.assertEqual(["api", "web"], scope.resolve_in_play(REPOS, ["web", "api"]))

    def test_the_architect_report_corrects_the_block(self):
        self.assertEqual(["web"], scope.resolve_in_play(REPOS, ["api"], ["web"]))

    def test_a_single_code_repo_is_taken_without_saying_it(self):
        self.assertEqual(["api"], scope.resolve_in_play([SPECS, API], None))
        self.assertEqual(["app"], scope.resolve_in_play([{"name": "app", "path": "/app"}], []))

    def test_several_code_repos_without_a_hint_refuse(self):
        with self.assertRaises(scope.ScopeError) as raised:
            scope.resolve_in_play(REPOS, None)
        self.assertIn("api, web", str(raised.exception))

    def test_an_unknown_repo_refuses(self):
        with self.assertRaises(scope.ScopeError):
            scope.resolve_in_play(REPOS, ["mobile"])

    def test_the_issue_can_name_the_home_repo(self):
        self.assertEqual(["specs", "api"], scope.resolve_in_play(REPOS, ["api", "specs"]))


class TestShapingReposInPlay(unittest.TestCase):
    def test_a_shaping_plays_the_home_repo_alone_even_if_the_issue_names_others(self):
        self.assertEqual(["specs"], scope.resolve_in_play(REPOS, ["api"], None, family="shaping"))

    def test_a_shaping_without_a_home_repo_plays_the_first_repo(self):
        self.assertEqual(["api"], scope.resolve_in_play([API, WEB], None, family="shaping"))

    def test_a_building_does_not_change(self):
        self.assertEqual(["api", "web"], scope.resolve_in_play(REPOS, ["web", "api"], family="building"))


class TestReposToPlay(unittest.TestCase):
    def test_without_a_focus_all_repos_in_play(self):
        self.assertEqual([API, WEB], scope.repos_to_play(REPOS, ["api", "web"], []))

    def test_the_focus_restricts_the_repos(self):
        self.assertEqual([WEB], scope.repos_to_play(REPOS, ["api", "web"], ["web"]))

    def test_repos_in_play_missing_from_the_config_raise_instead_of_playing_nothing(self):
        with self.assertRaisesRegex(ValueError, "none of the repositories in play"):
            scope.repos_to_play([{"name": ".runwright", "path": "/home/.runwright"}], ["api", "web"], [])


class TestKeyOfARunInProgress(unittest.TestCase):
    """#36: a run launched when the only repo carried its folder name keeps that key."""

    REPO = {"name": "app", "path": "/clones/my-project"}

    def test_a_run_filed_under_the_folder_name_still_plays(self):
        context = {"in_play": ["my-project"], "repos": {"my-project": {"worktree": "/wt"}}}
        repos = scope.repos_for_run([self.REPO], context)
        playing = scope.repos_to_play(repos, context["in_play"], [])
        self.assertEqual(["my-project"], [repo["name"] for repo in playing])
        self.assertEqual("/wt", scope.working_dir(context, playing[0]))

    def test_a_location_alone_is_enough_to_keep_the_key(self):
        repos = scope.repos_for_run([self.REPO], {"repos": {"my-project": {}}})
        self.assertEqual("my-project", repos[0]["name"])

    def test_a_new_run_takes_the_config_name(self):
        self.assertEqual([self.REPO], scope.repos_for_run([self.REPO], {}))
        self.assertEqual([self.REPO], scope.repos_for_run([self.REPO], {"in_play": ["app"]}))

    def test_another_key_than_the_folder_renames_nothing(self):
        self.assertEqual([self.REPO], scope.repos_for_run([self.REPO], {"in_play": ["other"]}))

    def test_several_repos_are_never_renamed(self):
        self.assertEqual(REPOS, scope.repos_for_run(REPOS, {"in_play": ["api"]}))


class TestFocus(unittest.TestCase):
    def test_a_return_after_a_repo_failure_sets_the_focus(self):
        context, units = {}, [_unit("api", "ok"), _unit("web", "red")]
        scope.update_focus(context, "proof", "red", True, units)
        self.assertEqual((["web"], "proof"), (context["focus"], context["focus_node"]))

    def test_without_a_return_no_focus(self):
        context = {}
        scope.update_focus(context, "proof", "red", False, [_unit("web", "red")])
        self.assertNotIn("focus", context)

    def test_the_success_of_the_faulty_node_empties_the_focus(self):
        context = {"focus": ["web"], "focus_node": "proof"}
        scope.update_focus(context, "code", "done", False, [])
        self.assertEqual(["web"], context["focus"])
        scope.update_focus(context, "proof", "ok", False, [])
        self.assertEqual([], context["focus"])

    def test_an_already_set_focus_keeps_its_node(self):
        context = {"focus": ["web"], "focus_node": "review"}
        scope.update_focus(context, "proof", "red", True, [_unit("web", "red")])
        self.assertEqual("review", context["focus_node"])

    def test_the_faulty_node_failing_on_another_repo_moves_the_focus(self):
        context = {"focus": ["api"], "focus_node": "wait_ci"}
        scope.update_focus(context, "wait_ci", "red", True, [_unit("api", "ok"), _unit("web", "red")])
        self.assertEqual(["web"], context["focus"])

    def test_an_action_playing_all_repos_ignores_the_focus(self):
        def everywhere(ctx): ...
        everywhere.plays_all_in_play = True
        node = SimpleNamespace(kind="action", target=["everywhere"])
        self.assertEqual([], scope.focus_of({"focus": ["api"]}, node, {"everywhere": everywhere}))
        self.assertEqual(["api"], scope.focus_of({"focus": ["api"]}, None, {}))


class TestLocation(unittest.TestCase):
    def test_each_repo_has_its_location(self):
        context = {}
        scope.slot(context, "api")["pr"] = 1
        scope.slot(context, "web")["pr"] = 2
        self.assertEqual({"api": {"pr": 1}, "web": {"pr": 2}}, context["repos"])

    def test_the_working_folder_is_the_worktree_else_the_repo_folder(self):
        context = {"repos": {"api": {"worktree": "/api/wt"}}}
        self.assertEqual("/api/wt", scope.working_dir(context, API))
        self.assertEqual("/web", scope.working_dir(context, WEB))
        self.assertNotIn("web", context["repos"])


def _unit(repo, result):
    return {"repo": {"name": repo}, "result": result}


class TestWideningReposInPlay(unittest.TestCase):
    """The report of a consulted role (`data.repos`) only widens the repos in play."""

    CONTEXT = {"in_play": ["api", "web"], "repos": {"specs": {"worktree": "/specs-wt"}}}

    def test_it_adds_home_without_ever_removing_a_repo_in_play(self):
        self.assertEqual(["api", "web", "specs"], scope.widened_in_play(self.CONTEXT, ["specs"]))
        self.assertIsNone(scope.widened_in_play(self.CONTEXT, ["api"]))
        self.assertIsNone(scope.widened_in_play(self.CONTEXT, None))

    def test_nothing_before_the_first_for_each_node(self):
        self.assertIsNone(scope.widened_in_play({"repos": self.CONTEXT["repos"]}, ["specs"]))

    def test_a_repo_without_a_worktree_in_the_run_is_ignored(self):
        """A repo with no worktree in the run (a slot without one) stays out of play: the proof and the push would
        fail. The building workflows open the home's worktree up front (`home_worktree`), so the home has one."""
        context = {"in_play": ["api", "web"], "repos": {"api": {"worktree": "/api-wt"}, "specs": {}}}
        self.assertIsNone(scope.widened_in_play(context, ["specs", "unknown"]))
        self.assertEqual({"api", "specs"}, set(context["repos"]), "no slot is created by looking")


if __name__ == "__main__":
    unittest.main()
