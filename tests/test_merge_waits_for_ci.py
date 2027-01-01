"""#360: `merge` merges a commit only once it is proved, by `wait_ci` or by its own CI."""

import unittest
from types import SimpleNamespace
from unittest import mock

from runwright import actions
from runwright.adapters.fake_code_host import FakeCodeHost
from runwright.engine import ActionContext

PROJECT = "acme/app"


class PublishedRun:
    """A run with one published pull request per repo, and the git of their worktrees: merging `main` makes a new
    commit, pushing it moves the pull request to it and starts its CI."""

    def __init__(self, *names, **config):
        self.host = FakeCodeHost()
        self.config = {"repos": [{"name": name, "path": f"/{name}", "project": f"acme/{name}"} for name in names or ("app",)], **config}
        self.heads, self.behind, self.ci_of_the_push, self.github_follows = {}, set(), {}, True
        self.conflicts = set()
        self.failing_pushes = []  # what the next pushes do instead of publishing: "refused" or "crash"
        slots = {repo["name"]: self._published(repo) for repo in self.config["repos"]}
        context = {"repos": slots, "in_play": list(slots)}
        self.state = SimpleNamespace(id="r1", project=PROJECT, context=context)
        self.slept = []
        self.on_sleep = lambda: None

    def _published(self, repo):
        name, project = repo["name"], repo["project"]
        pr = self.host.open_pull_request(project, "b", "t", "body")
        self.heads[name] = pr.head = "proved"
        self.host.set_ci(project, pr.number, "green")
        return {"project": project, "pr": pr.number, "branch": "b", "worktree": f"/wt/{name}", "pushed": "proved"}

    def play(self, action, repo="app"):
        ports = SimpleNamespace(code_host=self.host)
        entry = next(each for each in self.config["repos"] if each["name"] == repo)
        ctx = ActionContext(self.state, ports, self.config, entry)
        with mock.patch.object(actions, "_run", self._git), mock.patch("time.sleep", self._sleep):
            return action(ctx)

    def wait_ci_then_main_moves(self, ci="pending"):
        """`wait_ci` passes, then another pull request lands on every `main`; `ci` is what the next push gets."""
        for repo in self.config["repos"]:
            self.play(actions.wait_ci, repo["name"])
            self.land_on_main(repo["name"], ci)

    def land_on_main(self, repo="app", ci="pending"):
        self.behind.add(repo)
        self.ci_of_the_push[repo] = ci

    def set_ci(self, status, repo="app"):
        self.host.set_ci(f"acme/{repo}", self._slot(repo)["pr"], status)

    def follow_the_push(self, repo="app"):
        """GitHub records the pushed commit on the pull request, and starts its CI."""
        self.host.pulls[(f"acme/{repo}", self._slot(repo)["pr"])].head = self.heads[repo]
        self.set_ci(self.ci_of_the_push[repo], repo)

    def github_refuses_the_next_merge(self, main_moved, ci="pending"):
        """"Base branch was modified": `main` moved during the call, or GitHub says so for nothing."""
        merge = self.host.merge

        def refuse(project, pr):
            self.host.merge = merge
            if main_moved:
                self.land_on_main(ci=ci)
            raise RuntimeError("GraphQL: Base branch was modified. Review and try the merge again.")

        self.host.merge = refuse

    def merged(self):
        return [call[1].split("/")[1] for call in self.host.calls if call[0] == "merge"]

    def _slot(self, repo):
        return self.state.context["repos"][repo]

    def _sleep(self, seconds):
        self.slept.append(seconds)
        self.on_sleep()

    def _git(self, args, cwd, **_):
        repo = cwd.rsplit("/", 1)[-1]
        if args[1] == "merge-base":
            return (1 if repo in self.behind else 0), ""
        if args[1] == "merge" and repo in self.conflicts:
            return (0 if "--abort" in args else 1), "CONFLICT"
        if args[1] == "merge":
            self.heads[repo] += "+main"
            self.behind.discard(repo)
        if args[1] == "push" and self.failing_pushes:
            if self.failing_pushes.pop(0) == "crash":
                raise KeyboardInterrupt
            return 1, "rejected"
        if args[1] == "push" and self.github_follows:
            self.follow_the_push(repo)
        return 0, f"{self.heads[repo]}\n" if args[1] == "rev-parse" else ""


class TestMergeWaitsForTheCiOfANewCommit(unittest.TestCase):

    def test_wait_ci_records_the_commit_it_proved(self):
        run = PublishedRun()
        run.play(actions.wait_ci)
        self.assertEqual("proved", run.state.context["repos"]["app"]["proved"])

    def test_wait_ci_forgets_the_proved_commit_when_it_no_longer_says_ok(self):
        run = PublishedRun()
        run.play(actions.wait_ci)
        run.set_ci("red")
        run.play(actions.wait_ci)
        self.assertNotIn("proved", run.state.context["repos"]["app"])

    def test_the_green_of_the_previous_commit_read_by_wait_ci_does_not_prove_the_new_one(self):
        run = PublishedRun()
        run.heads["app"] = "fixed"  # pushed, and GitHub still answers for the previous commit
        run.play(actions.wait_ci)
        run.ci_of_the_push["app"] = "red"
        run.follow_the_push()

        self.assertEqual("ci_red", run.play(actions.merge).result)
        self.assertEqual([], run.merged())

    def test_the_proved_commit_is_merged_at_once(self):
        run = PublishedRun()
        run.play(actions.wait_ci)
        run.set_ci("pending")
        self.assertEqual("ok", run.play(actions.merge).result)
        self.assertEqual(["app"], run.merged())

    def test_a_new_commit_is_merged_once_its_ci_is_green(self):
        run = PublishedRun()
        run.wait_ci_then_main_moves()
        self.assertEqual("wait", run.play(actions.merge).result)
        self.assertEqual([], run.merged())

        run.set_ci("green")

        self.assertEqual("ok", run.play(actions.merge).result)
        self.assertEqual(["app"], run.merged())

    def test_a_new_commit_already_green_is_merged_at_once(self):
        run = PublishedRun()
        run.wait_ci_then_main_moves(ci="green")
        self.assertEqual("ok", run.play(actions.merge).result)

    def test_main_moving_again_during_the_wait_starts_another_wait(self):
        run = PublishedRun()
        run.wait_ci_then_main_moves()
        run.play(actions.merge)
        run.set_ci("green")
        run.land_on_main()

        self.assertEqual("wait", run.play(actions.merge).result)
        self.assertEqual([], run.merged())

    def test_a_red_ci_on_the_new_commit_stops_the_merge(self):
        run = PublishedRun()
        run.wait_ci_then_main_moves(ci="red")
        self.assertEqual("ci_red", run.play(actions.merge).result)
        self.assertEqual([], run.merged())

    def test_the_green_of_the_previous_commit_is_not_taken_for_the_new_one(self):
        run = PublishedRun()
        run.wait_ci_then_main_moves()
        run.github_follows = False
        run.on_sleep = run.follow_the_push

        self.assertEqual("wait", run.play(actions.merge).result)
        self.assertEqual([], run.merged())

    def test_a_pushed_commit_github_never_shows_is_not_merged(self):
        run = PublishedRun()
        run.wait_ci_then_main_moves()
        run.github_follows = False

        self.assertEqual("no_checks", run.play(actions.merge).result)
        self.assertEqual(60, sum(run.slept))
        self.assertEqual([], run.merged())

    def test_a_new_commit_without_any_check_is_not_merged_in_a_repo_with_a_ci(self):
        run = PublishedRun()
        run.wait_ci_then_main_moves(ci="none")
        self.assertEqual("no_checks", run.play(actions.merge).result)
        self.assertEqual([], run.merged())

    def test_a_repo_without_ci_merges_without_the_grace_delay(self):
        run = PublishedRun(ci={"required": False})
        run.set_ci("none")
        run.wait_ci_then_main_moves(ci="none")
        run.slept.clear()

        self.assertEqual("ok", run.play(actions.merge).result)
        self.assertEqual([], run.slept)

    def test_a_run_that_recorded_no_proved_commit_merges_as_before(self):
        run = PublishedRun()
        run.land_on_main()
        self.assertEqual("ok", run.play(actions.merge).result)
        self.assertEqual(["app"], run.merged())

    def test_main_moving_during_the_merge_call_waits_for_the_ci_of_the_new_commit(self):
        run = PublishedRun()
        run.play(actions.wait_ci)
        run.github_refuses_the_next_merge(main_moved=True)

        self.assertEqual("wait", run.play(actions.merge).result)
        self.assertEqual([], run.merged())

    def test_a_new_commit_already_green_after_the_refusal_is_merged(self):
        run = PublishedRun()
        run.play(actions.wait_ci)
        run.github_refuses_the_next_merge(main_moved=True, ci="green")

        self.assertEqual("ok", run.play(actions.merge).result)

    def test_a_refusal_with_nothing_to_bring_in_stays_base_modified(self):
        run = PublishedRun()
        run.play(actions.wait_ci)
        run.github_refuses_the_next_merge(main_moved=False)

        self.assertEqual("base_modified", run.play(actions.merge).result)


class TestMergeReplayedPublishesTheCommitItCouldNotPush(unittest.TestCase):

    def setUp(self):
        self.run_ = PublishedRun()
        self.run_.wait_ci_then_main_moves()

    def test_after_a_refused_push(self):
        self.run_.failing_pushes = ["refused"]
        self.assertEqual("red", self.run_.play(actions.merge).result)

        self.assertEqual("wait", self.run_.play(actions.merge).result)
        self.assertEqual([], self.run_.merged())

    def test_after_a_crash_between_the_merge_of_main_and_the_push(self):
        self.run_.failing_pushes = ["crash"]
        with self.assertRaises(KeyboardInterrupt):
            self.run_.play(actions.merge)

        self.assertEqual("wait", self.run_.play(actions.merge).result)
        self.assertEqual([], self.run_.merged())

    def test_a_push_refused_again_stays_red(self):
        self.run_.failing_pushes = ["refused", "refused"]
        self.run_.play(actions.merge)

        self.assertEqual("red", self.run_.play(actions.merge).result)


class TestSeveralRepositoriesAreMergedTogether(unittest.TestCase):

    def setUp(self):
        self.run_ = PublishedRun("specs", "api")
        self.run_.wait_ci_then_main_moves(ci="green")
        self.run_.land_on_main("api", ci="pending")

    def test_no_pull_request_is_merged_while_the_ci_of_another_repo_runs(self):
        outcome = self.run_.play(actions.merge, "specs")

        self.assertEqual(("wait", "api"), (outcome.result, outcome.data["repo"]))
        self.assertEqual([], self.run_.merged())

    def test_they_are_merged_in_a_row_once_every_ci_is_green(self):
        self.run_.play(actions.merge, "specs")
        self.run_.set_ci("green", "api")

        self.assertEqual(["ok", "ok"], [self.run_.play(actions.merge, repo).result for repo in ("specs", "api")])
        self.assertEqual(["specs", "api"], self.run_.merged())

    def test_a_red_repo_wins_over_a_running_one(self):
        self.run_.land_on_main("specs", ci="pending")
        self.run_.ci_of_the_push["api"] = "red"

        outcome = self.run_.play(actions.merge, "specs")

        self.assertEqual(("ci_red", "api"), (outcome.result, outcome.data["repo"]))

    def test_a_conflict_in_another_repo_stops_the_first_merge(self):
        self.run_.conflicts.add("api")

        outcome = self.run_.play(actions.merge, "specs")

        self.assertEqual(("conflict", "api"), (outcome.result, outcome.data["repo"]))
        self.assertEqual([], self.run_.merged())

    def test_a_repo_already_merged_is_left_alone(self):
        self.run_.play(actions.merge, "specs")
        self.run_.set_ci("green", "api")
        self.run_.play(actions.merge, "specs")
        self.run_.land_on_main("specs")

        self.assertEqual("ok", self.run_.play(actions.merge, "api").result)


if __name__ == "__main__":
    unittest.main()
