"""Tests of #109: the GitHub consumption of the monitor (a list per project and per round, milestones, cadence,
limit)."""

import contextlib
import io
import json
import os
import unittest
import shutil
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from runwright import actions, monitor, publish, workspace
from runwright.adapters.fake_code_host import FakeCodeHost
from runwright.adapters.fake_mail import FakeMail
from runwright.adapters.fake_orchestrator import FakeOrchestrator
from runwright.adapters.fake_worktrees import FakeWorktrees
from runwright.adapters.sqlite_store import SqliteStore
from runwright.adapters.github import GitHub, GitHubError
from runwright.engine import ActionResult, Ports
from runwright.launch import launch, start_mission
from runwright.ports.code_host import RateLimited
from runwright.round_cache import RoundCache
from tests.test_building import BuildingCase
from tests.test_github_adapter import ISSUE_NODE, FakeRunner, graphql
from tests.test_engine import EngineCase, node, workflow
from tests.test_launch import ORDERS, PROJECT, make_ports
from tests.test_monitor import CONFIG, MonitorTestCase

NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)


def reads(host, name):
    return [call for call in host.calls if call[0] == name]


class RoundCacheTest(BuildingCase):
    """C1: one list of open issues per project and per round, shared by the probes."""

    def setUp(self):
        super().setUp()
        self.host.add_issue(PROJECT, 1)
        self.run_of(9, "done", "shape-1")  # a run in the database: the project is known

    def other_dir(self) -> str:
        """A project registered on an isolated machine: its folder carries its config."""
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        (root / "other").mkdir()
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": str(root / "home")})
        patcher.start()
        self.addCleanup(patcher.stop)
        return str(root / "other")

    def tick(self, probes):
        return monitor.tick(self.ports, self.config, NOW, {}, pid_alive=lambda pid: True, probes=probes)

    def test_one_list_per_project_for_the_facts_of_a_round(self):
        self.host.add_issue("acme/other", 5)
        self.ready(1)
        config = {**self.config, "projects": {"other": {"project": "acme/other", "path": self.other_dir()}}}
        monitor.tick(self.ports, config, NOW, {}, probes=[monitor.probe_issues])
        self.assertEqual(sorted(reads(self.host, "open_issues")),
                         [("open_issues", PROJECT), ("open_issues", "acme/other")])
        self.assertEqual(reads(self.host, "issues_with_field"), [])

    def test_a_ready_issue_and_its_open_blocker_cost_no_read_in_a_mission(self):
        self.host.add_mission(PROJECT, 9001, ORDERS)
        self.host.add_issue(PROJECT, 2, parent=9001)
        self.host.issues[(PROJECT, 1)].parent = 9001
        self.host.issues[(PROJECT, 1)].blocked_by = [2]
        start_mission(self.ports, self.config, PROJECT, 9001)
        self.ready(1)
        self.host.calls.clear()
        self.tick([monitor.probe_issues])
        self.assertEqual(reads(self.host, "get_issue"), [])
        self.assertEqual(len(self.facts_to_captain()), 1)

    def test_a_closed_blocker_is_read_once_per_round(self):
        self.host.add_issue(PROJECT, 2, state="closed")
        self.host.issues[(PROJECT, 1)].blocked_by = [2]
        self.ready(1)
        self.host.calls.clear()
        self.tick([monitor.probe_issues, monitor.probe_unblocked])
        self.assertEqual(reads(self.host, "get_issue"), [("get_issue", PROJECT, 2)])

    def test_the_writes_pass_to_the_code_host(self):
        RoundCache(self.host).set_field(PROJECT, 1, "Runwright Status", "ready")
        self.assertEqual(reads(self.host, "set_field"), [("set_field", PROJECT, 1, "Runwright Status", "ready")])

    def facts_to_captain(self):
        return self.ports.mail.messages_to(f"captain:{PROJECT}:9001", "fact")


class OpenIssuesAdapterTest(unittest.TestCase):
    def test_open_issues_reads_all_pages(self):
        other = {**ISSUE_NODE, "number": 8}
        first = {"repository": {"issues": {"pageInfo": {"hasNextPage": True, "endCursor": "C1"},
                                           "nodes": [ISSUE_NODE]}}}
        second = {"repository": {"issues": {"pageInfo": {"hasNextPage": False, "endCursor": None},
                                            "nodes": [other]}}}
        runner = FakeRunner(("after=C1", graphql(second)), ("states: OPEN", graphql(first)))
        found = GitHub(runner).open_issues("o/r")
        self.assertEqual([issue.number for issue in found], [7, 8])
        self.assertEqual(len(runner.calls), 2)


class AlreadySentBeforeOwnerTest(BuildingCase):
    """C3: a fact already sent costs no GitHub read (the owner of the issue)."""

    def setUp(self):
        super().setUp()
        self.host.add_mission(PROJECT, 9001, ORDERS)
        self.host.add_issue(PROJECT, 1, parent=9001)
        self.store.save_mission({"id": "mi1", "project": PROJECT, "issue": 9001, "title": "CAP-1", "status": "active",
                                 "captain": f"captain:{PROJECT}:9001"})
        self.run_of(9, "done", "shape-1")  # a run in the database: the project is known

    def test_a_ready_issue_already_reported_does_not_read_its_owner(self):
        self.ready(1)
        self.assertEqual(len(monitor.probe_issues(self.ports, self.config, NOW)), 1)
        self.host.calls.clear()
        monitor.probe_issues(self.ports, self.config, NOW)
        self.assertEqual(reads(self.host, "get_issue"), [])

    def test_an_opportunity_already_reported_does_not_read_its_owner(self):
        self.host.add_issue(PROJECT, 2, type="Opportunity", parent=9001)
        self.host.set_field(PROJECT, 2, "Runwright Status", "proposed")
        monitor.probe_issues(self.ports, self.config, NOW)
        self.host.calls.clear()
        monitor.probe_issues(self.ports, self.config, NOW)
        self.assertEqual(reads(self.host, "get_issue"), [])

    def test_a_dead_run_already_reported_does_not_read_its_owner(self):
        self.store.save_run({"id": "r1", "workflow": "build", "family": "building", "project": PROJECT, "issue": 1,
                             "mode": "autopilot", "node": "ci", "status": "waiting", "context": {}, "pid": 42})
        tick = lambda: monitor.tick(self.ports, self.config, NOW, {}, pid_alive=lambda pid: False, probes=[])
        self.assertIn("sent run.dead to captain:acme/app:9001", tick())
        self.host.calls.clear()
        tick()
        self.assertEqual(reads(self.host, "get_issue"), [])


class SlimMilestoneTest(unittest.TestCase):
    """C2: the milestone and sub-issues queries only reads number, title, state, url and blockers."""

    def test_the_adapter_reads_a_node_without_labels_or_fields(self):
        node = {"number": 7, "title": "FEAT-001", "state": "OPEN", "url": "u", "blockedBy": {"nodes": [{"number": 3}]}}
        data = {"repository": {"milestones": {"nodes": [{"title": "M1", "issues": {"nodes": [node]}}]}}}
        runner = FakeRunner(("milestones(", graphql(data)))
        (issue,) = GitHub(runner).milestone_issues("o/r", "M1")
        self.assertEqual((issue.number, issue.state, issue.blocked_by, issue.labels, issue.fields),
                         (7, "open", [3], [], {}))
        query = " ".join(runner.calls[0][0])
        self.assertIn("milestones(first: 5", query)
        self.assertNotIn("issueFieldValues", query)
        self.assertNotIn("body", query)

    def test_the_sub_issues_query_reads_no_labels_or_fields_either(self):
        node = {"number": 7, "title": "FEAT-001", "state": "OPEN", "url": "u", "blockedBy": {"nodes": [{"number": 3}]}}
        runner = FakeRunner(("subIssues(", graphql({"repository": {"issue": {"subIssues": {"nodes": [node]}}}})))
        (issue,) = GitHub(runner).sub_issues("o/r", 2)
        self.assertEqual((issue.number, issue.blocked_by, issue.labels), (7, [3], []))
        query = " ".join(runner.calls[0][0])
        self.assertNotIn("issueFieldValues", query)
        self.assertNotIn("body", query)


class MissionIntervalTest(BuildingCase):
    MISSION = f"{PROJECT}#9001"

    def setUp(self):
        super().setUp()
        monitor._MISSIONS.clear()
        self.addCleanup(monitor._MISSIONS.clear)
        self.host.add_issue(PROJECT, 49, "A", parent=9001)
        self.store.save_mission({"id": self.MISSION, "project": PROJECT, "issue": 9001, "title": "CAP-1", "status": "active",
                                 "captain": f"captain:{self.MISSION}", "orders": {}, "issues": []})

    def probe(self, seconds):
        return monitor.probe_missions(self.ports, self.config, NOW + timedelta(seconds=seconds))

    def test_the_sub_issues_are_read_again_every_300_seconds(self):
        with mock.patch.object(self.host, "sub_issues", wraps=self.host.sub_issues) as read:
            self.probe(0)
            self.probe(60)
            self.assertEqual(read.call_count, 1)
            self.probe(300)
            self.assertEqual(read.call_count, 2)

    def test_the_interval_is_set_in_monitor(self):
        config = {**self.config, "monitor": {"mission_interval_seconds": 30}}
        with mock.patch.object(self.host, "sub_issues", wraps=self.host.sub_issues) as read:
            monitor.probe_missions(self.ports, config, NOW)
            monitor.probe_missions(self.ports, config, NOW + timedelta(seconds=30))
        self.assertEqual(read.call_count, 2)


class GithubCadenceTest(MonitorTestCase):
    """C4: the boxes and the deaths each round, GitHub every `github_interval_seconds`."""

    def test_a_round_without_github_reports_a_death_and_reads_neither_pr_nor_ci_nor_queue(self):
        self.add_run("dead", pid=42)
        self.add_run("waiting", pid=43, context={"pr": 5})
        self.alive_pids.add(43)
        seen = []
        probe = lambda ports, config, now: seen.append(now) or ["probe ran"]
        with mock.patch.object(self.host, "pull_request") as pull, mock.patch.object(self.host, "ci_status") as ci:
            done = monitor.tick(self.ports, CONFIG, NOW, self.memory, pid_alive=lambda pid: pid in self.alive_pids,
                                probes=[probe, monitor.probe_issues], github=False)
        self.assertIn("sent run.dead to first-mate", done)
        self.assertIn("probe ran", done)
        pull.assert_not_called()
        ci.assert_not_called()
        self.assertEqual(reads(self.host, "issues_with_field") + reads(self.host, "open_issues"), [])

    def test_a_github_round_reads_the_pr_and_the_queue(self):
        self.add_run("waiting", pid=43, context={"pr": 5})
        self.alive_pids.add(43)
        with mock.patch.object(self.host, "pull_request") as pull, mock.patch.object(self.host, "ci_status") as ci:
            monitor.tick(self.ports, CONFIG, NOW, self.memory, pid_alive=lambda pid: True,
                         probes=[monitor.probe_issues])
        pull.assert_called()
        self.assertEqual(len(reads(self.host, "open_issues")), 1)

    def test_the_loop_reads_github_at_rounds_1_and_5_and_wakes_at_each_round(self):
        self.add_run("old", status="done")  # a run in the database: the project is known
        self.store.save_agent("first-mate", "term-fm", "running")
        loops, start = [], datetime(2026, 12, 1, tzinfo=timezone.utc)
        clock = lambda: start + timedelta(seconds=30 * len(loops))

        def sleep(seconds):
            loops.append(seconds)
            if len(loops) == 1:
                self.mail.send("first-mate", "fact", {"fact": "x"}, "monitor")  # mail after round 1

        woken = []
        wake = mock.patch.object(self.orch, "send_to_terminal", side_effect=lambda t, text: woken.append(len(loops)))
        with wake, contextlib.redirect_stdout(io.StringIO()):
            monitor.main(self.ports, CONFIG, sleep=sleep, keep_going=lambda: len(loops) < 5, clock=clock)
        self.assertEqual(len(reads(self.host, "open_issues")), 2)  # rounds 1 and 5
        self.assertEqual(woken, [1])  # woken at round 2, without waiting for GitHub


def exhausted(graphql_reset, core_reset=0, core_remaining=4000):
    resources = {"core": {"limit": 5000, "remaining": core_remaining, "reset": core_reset},
                 "graphql": {"limit": 5000, "remaining": 0, "reset": graphql_reset}}
    return json.dumps({"resources": resources})


class RateLimitAdapterTest(unittest.TestCase):
    """C5: the adapter knows the end of the limit, and no longer launches `gh` while it lasts."""
    LIMIT = GitHubError("gh: API rate limit already exceeded for user ID 1.")

    def setUp(self):
        self.now = 1_000.0
        self.issue = graphql({"repository": {"issue": ISSUE_NODE}})

    def github(self, *responses):
        self.runner = FakeRunner(*responses)
        return GitHub(self.runner, clock=lambda: self.now)

    def test_a_limit_raises_rate_limited_with_the_end_of_the_exhausted_graphql(self):
        github = self.github(("api rate_limit", exhausted(graphql_reset=1_500)), ("graphql", self.LIMIT))
        with self.assertRaises(RateLimited) as caught:
            github.get_issue("o/r", 7)
        self.assertEqual(caught.exception.until, 1_500)
        self.assertIn("GitHub rate limit exceeded until 00:25:00 UTC (gh: API rate limit already exceeded",
                      str(caught.exception))

    def test_before_the_end_no_call_leaves_after_it_gh_is_called_again(self):
        github = self.github(("api rate_limit", exhausted(graphql_reset=1_500)), ("graphql", self.LIMIT))
        with self.assertRaises(RateLimited):
            github.get_issue("o/r", 7)
        calls = len(self.runner.calls)
        self.now = 1_499
        with self.assertRaises(RateLimited) as caught:
            github.get_issue("o/r", 7)
        self.assertEqual((len(self.runner.calls), caught.exception.until), (calls, 1_500))
        self.now = 1_500
        self.runner.responses.insert(0, ("graphql", self.issue))
        self.assertEqual(github.get_issue("o/r", 7).number, 7)
        self.assertEqual(len(self.runner.calls), calls + 1)

    def test_rate_limited_until_is_none_before_the_end_during_then_none(self):
        github = self.github(("api rate_limit", exhausted(graphql_reset=1_500)), ("graphql", self.LIMIT))
        self.assertIsNone(github.rate_limited_until())
        with self.assertRaises(RateLimited):
            github.get_issue("o/r", 7)
        self.assertEqual(github.rate_limited_until(), 1_500)
        self.now = 1_500
        self.assertIsNone(github.rate_limited_until())

    def test_a_graphql_limit_error_is_classified_too(self):
        errors = json.dumps({"errors": [{"type": "RATE_LIMIT", "message": "API rate limit exceeded for user ID 1"}]})
        github = self.github(("api rate_limit", exhausted(graphql_reset=1_700)), ("graphql", errors))
        with self.assertRaises(RateLimited) as caught:
            github.get_issue("o/r", 7)
        self.assertEqual(caught.exception.until, 1_700)

    def test_a_secondary_limit_without_an_exhausted_resource_waits_60_seconds(self):
        healthy = json.dumps({"resources": {"core": {"remaining": 4000, "reset": 9_999}}})
        github = self.github(("api rate_limit", healthy),
                             ("issue comment", GitHubError("You have exceeded a secondary rate limit.")))
        with self.assertRaises(RateLimited) as caught:
            github.comment("o/r", 7, "hi")
        self.assertEqual(caught.exception.until, 1_060)

    def test_a_failing_rate_limit_call_waits_60_seconds_too(self):
        github = self.github(("api rate_limit", GitHubError("boom")), ("graphql", self.LIMIT))
        with self.assertRaises(RateLimited) as caught:
            github.get_issue("o/r", 7)
        self.assertEqual(caught.exception.until, 1_060)

    def test_another_error_stays_a_github_error(self):
        github = self.github(("graphql", GitHubError("HTTP 502")))
        with self.assertRaises(GitHubError) as caught:
            github.get_issue("o/r", 7)
        self.assertNotIsInstance(caught.exception, RateLimited)
        self.assertIsNone(github.rate_limited_until())


class PatientActionTest(unittest.TestCase):
    """C5: an action waits for the end of a close limit and replays once."""

    def setUp(self):
        self.store = SqliteStore(":memory:")
        self.addCleanup(self.store.close)
        self.ctx = SimpleNamespace(state=SimpleNamespace(id="r1", node="merge"), ports=SimpleNamespace(store=self.store))
        clock = mock.patch.object(actions.time, "time", return_value=1_000.0)
        self.sleep = mock.patch.object(actions.time, "sleep")
        clock.start()
        self.addCleanup(clock.stop)
        self.sleeps = self.sleep.start()
        self.addCleanup(self.sleep.stop)

    def patient(self, *outcomes, config=None):
        calls = iter(outcomes)

        def action(ctx):
            outcome = next(calls)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome
        with mock.patch.dict(actions.ACTIONS, {"probe": action}):
            return actions.registry(config or {})["probe"]

    def test_a_close_limit_makes_wait_then_replay_and_is_journaled(self):
        ok = ActionResult("ok")
        action = self.patient(RateLimited(until=1_030.0, detail="x"), ok)
        self.assertIs(action(self.ctx), ok)
        self.sleeps.assert_called_once_with(31.0)
        (event,) = self.store.events(kind="rate_limited")
        self.assertEqual((event["run_id"], event["node"], event["data"]), ("r1", "merge", {"action": "probe", "until": 1_030.0}))

    def test_a_limit_in_2000_seconds_is_raised_without_waiting(self):
        action = self.patient(RateLimited(until=3_000.0, detail="x"), ActionResult("ok"))
        with self.assertRaises(RateLimited):
            action(self.ctx)
        self.sleeps.assert_not_called()
        self.assertEqual(self.store.events(kind="rate_limited"), [])

    def test_the_patience_is_set_in_github(self):
        action = self.patient(RateLimited(until=3_000.0, detail="x"), ActionResult("ok"),
                              config={"github": {"rate_limit_wait_seconds": 2_500}})
        self.assertEqual(action(self.ctx).result, "ok")

    def test_a_second_limit_after_the_wait_is_raised(self):
        action = self.patient(RateLimited(until=1_030.0, detail="x"), RateLimited(until=1_060.0, detail="y"))
        with self.assertRaises(RateLimited) as caught:
            action(self.ctx)
        self.assertEqual(caught.exception.until, 1_060.0)
        self.assertEqual(self.sleeps.call_count, 1)

    def test_another_error_is_not_replayed(self):
        action = self.patient(ValueError("no"), ActionResult("ok"))
        with self.assertRaises(ValueError):
            action(self.ctx)
        self.sleeps.assert_not_called()

    def test_push_keeps_plays_all_in_play(self):
        self.assertTrue(actions.registry({})["push"].plays_all_in_play)


class PublishFailsFastTest(unittest.TestCase):
    """C5: `runwright publish`, a command an agent waits on, never sleeps under a rate limit."""

    def setUp(self):
        self.store = SqliteStore(":memory:")
        self.addCleanup(self.store.close)
        self.config = {"project": PROJECT, "project_dir": "/repo", "repos": [{"name": "app", "path": "/repo"}]}
        self.ports = Ports(FakeCodeHost(), mail := FakeMail(), FakeWorktrees(), FakeOrchestrator(mail), self.store, self.config)

    def test_a_limit_in_a_step_fails_at_once_with_the_end_time(self):
        state = workspace.open_workspace(self.ports, self.config, "Let users sign in")
        limited = RateLimited(until=time.time() + 30, detail="x")  # well within the 900 s of a run

        def push(ctx):
            raise limited
        with mock.patch.dict(actions.ACTIONS, {"push": push}), mock.patch.object(actions.time, "sleep") as sleep:
            with self.assertRaisesRegex(publish.PublishError, r"push failed \(error\): GitHub rate limit exceeded until "
                                                              r"\d\d:\d\d:\d\d UTC.*run `runwright publish "):
                publish.publish(self.ports, self.config, state.id, [])
        sleep.assert_not_called()
        self.assertEqual(self.store.events(kind="rate_limited"), [])
        self.assertEqual(self.store.load_run(state.id)["status"], "failed")


class RateLimitBackOffTest(MonitorTestCase):
    """C6: under a rate limit, the GitHub round does not happen; the boxes and the deaths pass."""

    def setUp(self):
        super().setUp()
        self.add_run("old", status="done")
        self.add_run("dead", pid=42)
        self.add_run("waiting", pid=43, context={"pr": 5})
        self.store.save_agent("first-mate", "term-fm", "running")
        self.mail.send("first-mate", "fact", {"fact": "x"}, "monitor")

    def round(self):
        with mock.patch.object(self.host, "pull_request") as pull:
            done = monitor.tick(self.ports, CONFIG, NOW, self.memory, pid_alive=lambda pid: pid == 43,
                                probes=[monitor.probe_issues])
        return done, pull

    def test_under_a_limit_the_round_reads_nothing_and_says_so_but_wakes_and_reports_deaths(self):
        self.host.limited_until = datetime(2026, 12, 1, 10, 30, 5, tzinfo=timezone.utc).timestamp()
        done, pull = self.round()
        self.assertEqual(done[0], "GitHub is rate limited until 10:30:05 UTC: GitHub checks paused")
        self.assertIn("woke first-mate (1 unread)", done)
        self.assertIn("sent run.dead to first-mate", done)
        pull.assert_not_called()
        self.assertEqual(self.host.calls, [])

    def test_without_a_limit_the_round_is_normal(self):
        done, pull = self.round()
        self.assertFalse(any("rate limited" in line for line in done))
        pull.assert_called()
        self.assertEqual(len(reads(self.host, "open_issues")), 1)


class OwnerAtLaunchTest(unittest.TestCase):
    """C7: the launch notes the owner of the run (it already computed it)."""

    def setUp(self):
        self.ports, self.config = make_ports()
        self.addCleanup(self.ports.store.close)
        self.host = self.ports.code_host
        self.host.add_issue(PROJECT, 42, "Fix it", type="Task")

    def launched(self, issue, caller):
        run_id = launch(self.ports, self.config, "quick", PROJECT, issue=issue, caller=caller)
        return self.ports.store.load_run(run_id)

    def test_a_launched_run_has_the_first_mate_as_owner(self):
        self.assertEqual(self.launched(42, "first-mate")["owner"], "first-mate")

    def test_a_run_of_a_mission_has_its_captain_as_owner(self):
        self.host.add_mission(PROJECT, 9001, ORDERS)
        start_mission(self.ports, self.config, PROJECT, 9001)
        self.host.add_issue(PROJECT, 50, "In mission", parent=9001)
        self.assertEqual(self.launched(50, "captain:acme/app:9001")["owner"], "captain:acme/app:9001")


class UnreadableIssueTest(EngineCase):
    """C7: the issue unreadable at the first `for_each` node escalates `issue.unreadable`; `retry` reads again."""

    def test_an_unreadable_issue_escalates_instead_of_failing_then_retry_replays(self):
        wf = workflow("go", node("go", "action", "x", {"ok": "done"}, for_each="repos"))
        issue = self.host.issues.pop((PROJECT, 7))  # GitHub does not answer: get_issue raises
        run = self.run_of(wf)
        self.assertEqual(run.play(wait=False), "escalated")
        self.assertEqual([e["cause"] for e in self.escalations()], ["issue.unreadable"])
        self.assertEqual(self.calls, [])
        self.host.issues[(PROJECT, 7)] = issue  # GitHub answers again
        self.say("remedy", {"remedy": "retry"})
        self.assertEqual(run.play(wait=False), "done")
        self.assertEqual(len(self.calls), 1)
