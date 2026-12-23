"""Reproduction of #285: a home branch that already holds commits is left out of `publish`, and the CI goes red.

In strict-quick-228-18fd (FlowNestFR/flownest-specs#228, `repos = ["api", "web"]`), the home branch already held the
contract commit of an earlier abandoned run. Nobody reported the home, so the first `publish` pushed api and web only:
their `contract-sync` check, which reads the home branch of the same name, else `main`, went red on correct code.
Once a consulted architect put the home in play, the second `publish` pushed it, but nothing reran the checks that had
failed without it: `wait_ci` read the old red again and escalated `wait_ci.loop`.
"""

import time
import unittest

from runwright.adapters.fake_code_host import FakeCodeHost
from runwright.ports.code_host import RateLimited
from tests.test_e2e import API, PROJECT, SPECS, WEB, BenchWithoutCi, done

APPROVED = {"result": "approved", "summary": "ok"}


class ContractSyncHost(FakeCodeHost):
    """The CI of api and web compares their contract with the home branch of the same name. As on GitHub, a check keeps
    its verdict until it runs again."""

    def __init__(self):
        super().__init__()
        self.home_is_pushed = False

    def open_pull_request(self, project, branch, title, body):
        pull = super().open_pull_request(project, branch, title, body)
        self._check_contract(project, pull.number)
        return pull

    def rerun_ci(self, project, pr):
        super().rerun_ci(project, pr)
        self._check_contract(project, pr)

    def _check_contract(self, project, pr):
        if project != SPECS["project"]:
            self.set_ci(project, pr, "green" if self.home_is_pushed else "red")


class ContractBench(BenchWithoutCi):
    """A home repo whose branch holds `home_commits` commits over its default branch, and two code repos."""

    def __init__(self, home_commits):
        super().__init__(repos=[SPECS, API, WEB])
        self.home_commits = home_commits
        self.host = self.ports.code_host = ContractSyncHost()
        self.host.add_issue(PROJECT, 7, "Share the contract", body='```toml # runwright\nrepos = ["api", "web"]\n```')

    def fake_run(self, args, cwd, shell=False, timeout=0, env=None):
        code, output = super().fake_run(args, cwd, shell, timeout, env)
        in_home = str(cwd).startswith(SPECS["path"] + "/")
        if not shell and args[:2] == ["git", "push"] and in_home:
            self.host.home_is_pushed = True
        if not shell and args[:3] == ["git", "rev-list", "--count"]:
            return 0, f"{self.home_commits if in_home else 1}\n"
        return code, output

    def play_strict_quick(self):
        return self.play(self.run("strict-quick", self.state("strict-quick", "r1", issue=7)))

    def pull_projects(self):
        return [project for project, _ in self.host.pulls]

    def causes(self):
        return [event["data"]["cause"] for event in self.store.events("r1", "escalation")]


class TestHomeBranchThatAlreadyHoldsCommits(unittest.TestCase):
    def test_the_first_publish_pushes_the_home_before_the_code_repos(self):
        bench = ContractBench(home_commits=1)
        bench.sessions.script("developer", [done("coded")] * 6)
        bench.sessions.script("reviewer", [APPROVED] * 6)

        bench.play_strict_quick()

        self.assertEqual(["acme/specs", "acme/api", "acme/web"], bench.pull_projects(),
                         "the home worktree is one commit ahead of its default branch, but the home is not in play")
        self.assertNotIn(("wait_ci", "red"), bench.results("r1"))


class TestHomeThatEntersPlayAfterARedCi(unittest.TestCase):
    def test_the_checks_that_failed_without_the_home_are_rerun_before_wait_ci_reads_them(self):
        bench = ContractBench(home_commits=0)
        self._architect_commits_in_the_home_when_consulted(bench)
        bench.sessions.script("developer", [
            done("api coded"), done("web coded"),
            {"question": "contract-sync is red: the home contract lacks the field", "to": "architect", "ask_id": "q1"},
            done("nothing to change in api")])
        bench.sessions.script("reviewer", [APPROVED] * 6)

        status = bench.play_strict_quick()

        self.assertIn("acme/specs", bench.pull_projects(), "the second publish must open the home's pull request")
        self.assertEqual(("done", []), (status, bench.causes()),
                         "the home is published, but wait_ci read the red of before its push again")

    def test_an_open_pull_request_replayed_after_a_rate_limit_still_reruns_the_red_checks(self):
        bench = ContractBench(home_commits=0)
        self._architect_commits_in_the_home_when_consulted(bench)
        self._rate_limit_the_first_rerun(bench.host)
        bench.sessions.script("developer", [
            done("api coded"), done("web coded"),
            {"question": "contract-sync is red", "to": "architect", "ask_id": "q1"},
            done("nothing to change in api")])
        bench.sessions.script("reviewer", [APPROVED] * 6)

        status = bench.play_strict_quick()

        self.assertEqual(("done", []), (status, bench.causes()))

    def _rate_limit_the_first_rerun(self, host):
        rerun, limits = host.rerun_ci, [RateLimited(until=time.time() + 30, detail="rerun")]

        def rerun_ci(project, pr):
            if limits:
                raise limits.pop()
            rerun(project, pr)

        host.rerun_ci = rerun_ci

    def _architect_commits_in_the_home_when_consulted(self, bench):
        bench.sessions.script("architect", [done("committed in the home", repos=["specs", "api", "web"])])
        start = bench.sessions.start_worker

        def start_worker(run, role, *args):
            if role == "architect":
                bench.home_commits = 1
            return start(run, role, *args)

        bench.sessions.start_worker = start_worker


class TestHomeAheadInAHeal(unittest.TestCase):
    """The home comes first in the config and `diagnose` stops at its first repo: it must stay one of the issue's."""

    def test_the_diagnosis_and_the_remedy_stay_in_the_repos_the_issue_names(self):
        bench = self._heal_bench("reproduced")
        bench.sessions.script("developer", [done("remedied")] * 2)
        bench.sessions.script("reviewer", [APPROVED] * 3)

        status = self._play_heal(bench)

        self.assertEqual("done", status)
        self.assertEqual(["api"], self._repos_of(bench, "diagnose"))
        self.assertEqual(["api", "web"], self._repos_of(bench, "remedy"))
        self.assertEqual(["specs", "api", "web"], self._repos_of(bench, "validate"))
        self.assertEqual(["acme/specs", "acme/api", "acme/web"], bench.pull_projects())

    def test_nothing_is_published_when_the_bug_is_not_reproduced(self):
        bench = self._heal_bench("not_reproduced")

        status = self._play_heal(bench)

        self.assertEqual("done", status)
        self.assertEqual(["api"], self._repos_of(bench, "diagnose"))
        self.assertEqual([], bench.pull_projects())

    def _heal_bench(self, diagnosis):
        bench = ContractBench(home_commits=1)
        bench.sessions.script("diagnoser", [{"result": diagnosis, "summary": "diagnosis"}])
        return bench

    def _play_heal(self, bench):
        return bench.play(bench.run("heal", bench.state("heal", "r1", issue=7)))

    def _repos_of(self, bench, node):
        return [event["data"]["repo"] for event in bench.store.events("r1", "worker_started") if event["node"] == node]


class TestHomeAheadAndBehindItsDefaultBranch(unittest.TestCase):
    def test_the_home_is_brought_up_to_date_before_its_proof(self):
        bench = ContractBench(home_commits=1)
        bench.behind = _InTheHome()
        bench.sessions.script("developer", [done("coded")] * 2)
        bench.sessions.script("reviewer", [APPROVED] * 3)

        bench.play_strict_quick()

        in_home = [args for args, cwd in bench.processes if str(cwd).startswith(SPECS["path"] + "/")]
        merge = next((i for i, args in enumerate(in_home) if args[:2] == ["git", "merge"]), None)
        self.assertIsNotNone(merge, "the home is behind its default branch and was never merged with it")
        self.assertLess(merge, in_home.index("make test"), "the home's proof must run on the merged result")


class _InTheHome:
    """The bench's `behind` folders: any worktree of the home."""

    def __contains__(self, folder):
        return str(folder).startswith(SPECS["path"] + "/")


if __name__ == "__main__":
    unittest.main()
