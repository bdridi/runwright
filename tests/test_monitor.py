"""Tests of the monitor: waking by batch, facts on the live runs, deduplication in the database."""

import os
import tempfile
import unittest
from unittest import mock
from datetime import datetime, timedelta, timezone

from runwright import monitor
from runwright.adapters.fake_code_host import FakeCodeHost
from runwright.adapters.fake_mail import FakeMail
from runwright.adapters.fake_sessions import FakeSessions
from runwright.adapters.fake_worktrees import FakeWorktrees
from runwright.adapters.sqlite_store import SqliteStore
from runwright.engine import Ports
from runwright.ports.code_host import ReviewComment
from runwright.ports.sessions import SessionsUnavailable
from tests.test_building import BuildingCase

PROJECT = "acme/app"
NOW = datetime(2026, 11, 30, tzinfo=timezone.utc)
CONFIG = {"monitor": {"interval_seconds": 1}}


class FakeTerminals(FakeSessions):
    """The sessions fake, which notes the wake-ups and knows which terminals are dead."""

    def __init__(self, mail):
        super().__init__(mail)
        self.wakes: list[tuple[str, str]] = []
        self.dead_terminals: set[str] = set()

    def send_to_terminal(self, terminal, text):
        self.wakes.append((terminal, text))

    def terminal_alive(self, terminal):
        return terminal not in self.dead_terminals


class MonitorTestCase(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()  # each test has its dock
        self.addCleanup(home.cleanup)
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": home.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        # the doctor would probe the machine
        doctor_off = mock.patch("runwright.doctor_report.is_due", return_value=False)
        doctor_off.start()
        self.addCleanup(doctor_off.stop)
        self.host, self.mail, self.store = FakeCodeHost(), FakeMail(), SqliteStore(":memory:")
        self.sessions = FakeTerminals(self.mail)
        self.addCleanup(self.store.close)
        self.ports = Ports(self.host, self.mail, FakeWorktrees(), self.sessions, self.store, CONFIG)
        self.memory: dict = {}
        self.alive_pids: set[int] = set()
        monitor._MISSIONS.clear()  # the cache of the milestone reads lasts as long as the process
        self.addCleanup(monitor._MISSIONS.clear)

    def tick(self) -> list[str]:
        return monitor.tick(self.ports, CONFIG, NOW, self.memory, pid_alive=lambda pid: pid in self.alive_pids)

    def add_run(self, run_id="r1", issue=1, status="waiting", **extra) -> dict:
        state = {"id": run_id, "workflow": "build", "family": "building", "project": PROJECT, "issue": issue,
                 "mode": "autopilot", "node": "ci", "status": status, "context": {}, **extra}
        self.store.save_run(state)
        return state

    def facts_to(self, address: str) -> list[str]:
        return [m.body["fact"] for m in self.mail.messages_to(address, "fact")]


class TestSleepsOfTheMachine(MonitorTestCase):
    """The monitor records each time the machine slept: the wall clock moved on, the clock of the time awake did not."""

    def watch(self, *rounds: tuple[int, int]) -> list[dict]:
        """One loop of the monitor, each pause lasting `(awake, asleep)` seconds; the sleeps it recorded."""
        wall, awake, left = [NOW], [500.0], list(rounds)

        def pause(_):
            worked, slept = left.pop(0)
            awake[0] += worked
            wall[0] += timedelta(seconds=worked + slept)

        with mock.patch("time.monotonic", lambda: awake[0]):
            monitor.main(self.ports, CONFIG, sleep=pause, keep_going=lambda: bool(left), clock=lambda: wall[0])
        return self.store.sleeps()

    def test_a_sleep_is_recorded_when_the_round_after_it_starts(self):
        woke = NOW + timedelta(seconds=30 + 3600 + 30)
        self.assertEqual([{"started_at": _instant(woke - timedelta(seconds=3600)), "ended_at": _instant(woke)}],
                         self.watch((30, 0), (30, 3600), (30, 0)))

    def test_an_adjustment_of_the_wall_clock_is_not_a_sleep(self):
        self.assertEqual([], self.watch((30, 5), (30, 0)))

    def test_a_round_that_fails_loses_no_sleep(self):
        with mock.patch.object(monitor, "tick", side_effect=RuntimeError("no network")):
            self.assertEqual(1, len(self.watch((30, 3600), (30, 0))))


def _instant(moment) -> str:
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")


class OpenableBox(FakeMail):
    """The fake whose first-mate box refuses the sends at first, then accepts them."""

    def __init__(self):
        super().__init__()
        self.closed = True

    def send(self, to, kind, body, sender):
        if self.closed and to == "first-mate":
            raise RuntimeError("unknown address 'first-mate'")
        return super().send(to, kind, body, sender)


class TestUndeliveredEscalations(MonitorTestCase):
    def setUp(self):
        super().setUp()
        self.mail = OpenableBox()
        self.sessions = FakeTerminals(self.mail)
        self.ports = Ports(self.host, self.mail, FakeWorktrees(), self.sessions, self.store, CONFIG)
        self.add_run(status="escalated", node="ready")
        self.store.append("r1", "escalation", "ready", {"item": "acme/app#1", "run": "r1", "node": "ready",
                                                        "cause": "gate.ready", "to": "first-mate",
                                                        "undelivered": True, "error": "unknown address"})

    def test_redelivers_once_as_soon_as_the_send_passes(self):
        self.assertEqual(self.tick(), [])  # closed box: nothing leaves, nothing is lost
        self.mail.closed = False
        self.assertIn("delivered the escalation of run:r1 to first-mate", self.tick()[0])
        self.assertEqual(self.mail.messages_to("first-mate", "escalation")[0].body["cause"], "gate.ready")
        self.assertNotIn("undelivered", self.mail.messages_to("first-mate", "escalation")[0].body)
        self.assertEqual(len(self.store.events("r1", "escalation_delivered")), 1)
        self.tick()
        self.assertEqual(len(self.mail.messages_to("first-mate", "escalation")), 1)

    def test_a_run_no_longer_escalated_is_not_redelivered(self):
        self.add_run(status="running", node="ready")
        self.mail.closed = False
        self.assertEqual(self.tick(), [])


class TestWakeUp(MonitorTestCase):
    def setUp(self):
        super().setUp()
        self.store.save_agent("first-mate", "term-fm", "running")
        self.store.save_agent("captain:acme/app:10", "term-c1", "running")
        self.store.save_agent("monitor", "term-mon", "running")

    def test_an_empty_box_wakes_nobody(self):
        self.assertEqual(self.tick(), [])
        self.assertEqual(self.sessions.wakes, [])

    def test_unread_wakes_the_agent_in_its_terminal(self):
        self.mail.send("first-mate", "escalation", {"cause": "x"}, "run:r1")
        self.tick()
        self.assertEqual(self.sessions.wakes, [("term-fm", monitor.WAKE_TEXT)])

    def test_the_monitor_does_not_wake_itself(self):
        self.mail.send("monitor", "fact", {}, "x")
        self.tick()
        self.assertEqual(self.sessions.wakes, [])

    def test_the_same_batch_wakes_only_once(self):
        self.mail.send("captain:acme/app:10", "escalation", {}, "run:r1")
        self.tick()
        self.tick()
        self.assertEqual(len(self.sessions.wakes), 1)

    def test_a_new_message_makes_a_new_batch(self):
        self.mail.send("first-mate", "escalation", {}, "run:r1")
        self.tick()
        self.mail.send("first-mate", "escalation", {}, "run:r2")
        self.tick()
        self.assertEqual(len(self.sessions.wakes), 2)

    def test_a_box_read_then_a_new_message_wakes_again(self):
        message_id = self.mail.send("first-mate", "escalation", {}, "run:r1")
        self.tick()
        self.mail.ack("first-mate", message_id)
        self.tick()
        self.mail.send("first-mate", "escalation", {}, "run:r2")
        self.tick()
        self.assertEqual(len(self.sessions.wakes), 2)

    def test_an_agent_that_cannot_be_typed_to_is_said_and_woken_at_the_next_round(self):
        for agent in ("first-mate", "captain:acme/app:10"):
            self.mail.send(agent, "escalation", {}, "run:r1")
        refused = SessionsUnavailable("tmux did not answer within 10 seconds")
        with mock.patch.object(self.sessions, "send_to_terminal", side_effect=[refused, None]) as send:
            self.assertIn(f"error on captain:acme/app:10: {refused}", self.tick())
        self.assertEqual([call.args[0] for call in send.call_args_list], ["term-c1", "term-fm"])
        self.tick()
        self.assertEqual([terminal for terminal, _ in self.sessions.wakes], ["term-c1"])

    def test_the_monitor_does_not_consume_the_box(self):
        self.mail.send("first-mate", "escalation", {}, "run:r1")
        self.tick()
        self.assertTrue(self.mail.has_unread("first-mate"))


class TestDeadRuns(MonitorTestCase):
    def test_a_dead_process_sends_run_dead_to_the_first_mate(self):
        self.add_run(pid=42)
        self.tick()
        self.assertEqual(self.facts_to("first-mate"), ["run.dead"])

    def test_a_live_process_has_nothing_to_report(self):
        self.add_run(pid=42)
        self.alive_pids.add(42)
        self.assertEqual(self.tick(), [])

    def test_a_dead_terminal_sends_run_dead(self):
        self.add_run(terminal="term-r1")
        self.sessions.dead_terminals.add("term-r1")
        self.tick()
        self.assertEqual(self.facts_to("first-mate"), ["run.dead"])

    def test_a_run_without_a_known_process_is_not_declared_dead(self):
        self.add_run()
        self.assertEqual(self.tick(), [])

    def test_a_dead_run_of_a_mission_goes_to_the_captain(self):
        self.host.add_issue(PROJECT, 1, parent=10)
        self.store.save_mission({"id": "mi1", "project": PROJECT, "issue": 10, "captain": f"captain:{PROJECT}:10",
                                 "status": "active"})
        self.add_run(pid=42)
        self.tick()
        self.assertEqual(self.facts_to(f"captain:{PROJECT}:10"), ["run.dead"])

    def test_a_finished_run_is_not_watched(self):
        self.add_run(status="done", pid=42)
        self.assertEqual(self.tick(), [])

    def test_run_dead_is_sent_only_once_even_after_a_restart(self):
        self.add_run(pid=42)
        self.tick()
        self.memory = {}  # a restarted monitor has no memory any more, the database is enough
        self.tick()
        self.assertEqual(self.facts_to("first-mate"), ["run.dead"])

    def test_a_run_relaunched_with_another_pid_can_die_again(self):
        self.add_run(pid=42)
        self.tick()
        self.add_run(pid=43)
        self.tick()
        self.assertEqual(self.facts_to("first-mate"), ["run.dead", "run.dead"])


class TestPullRequest(MonitorTestCase):
    def setUp(self):
        super().setUp()
        self.pr = self.host.open_pull_request(PROJECT, "feat/1", "t", "b")
        self.add_run(context={"pr": self.pr.number})

    def test_green_ci_sends_ci_green_to_the_run(self):
        self.host.set_ci(PROJECT, self.pr.number, "green")
        self.tick()
        self.assertEqual(self.facts_to("run:r1"), ["ci.green"])

    def test_red_ci_sends_ci_red_to_the_run(self):
        self.host.set_ci(PROJECT, self.pr.number, "red")
        self.tick()
        self.assertEqual(self.facts_to("run:r1"), ["ci.red"])

    def test_a_running_ci_sends_nothing(self):
        self.host.set_ci(PROJECT, self.pr.number, "pending")
        self.assertEqual(self.tick(), [])

    def test_the_same_state_is_sent_only_once(self):
        self.host.set_ci(PROJECT, self.pr.number, "red")
        self.tick()
        self.tick()
        self.assertEqual(self.facts_to("run:r1"), ["ci.red"])

    def test_the_deduplication_survives_a_restart(self):
        self.host.set_ci(PROJECT, self.pr.number, "green")
        self.tick()
        self.memory = {}
        self.tick()
        self.assertEqual(self.facts_to("run:r1"), ["ci.green"])

    def test_red_rerun_then_red_sends_twice(self):
        self.host.set_ci(PROJECT, self.pr.number, "red")
        self.tick()
        self.host.set_ci(PROJECT, self.pr.number, "pending")
        self.tick()
        self.host.set_ci(PROJECT, self.pr.number, "red")
        self.tick()
        self.assertEqual(self.facts_to("run:r1"), ["ci.red", "ci.red"])

    def test_red_then_green_sends_both(self):
        self.host.set_ci(PROJECT, self.pr.number, "red")
        self.tick()
        self.host.set_ci(PROJECT, self.pr.number, "green")
        self.tick()
        self.assertEqual(self.facts_to("run:r1"), ["ci.red", "ci.green"])

    def test_a_merged_pr_sends_pr_merged(self):
        self.host.merge(PROJECT, self.pr.number)
        self.tick()
        self.assertEqual(self.facts_to("run:r1"), ["pr.merged"])

    def test_a_closed_pr_sends_pr_closed(self):
        self.pr.state = "closed"
        self.tick()
        self.assertEqual(self.facts_to("run:r1"), ["pr.closed"])

    def test_a_run_that_does_not_wait_is_not_queried(self):
        self.add_run(status="running", context={"pr": self.pr.number})
        self.host.set_ci(PROJECT, self.pr.number, "green")
        self.assertEqual(self.tick(), [])

    def test_the_fact_carries_the_subject_and_the_detail(self):
        self.host.set_ci(PROJECT, self.pr.number, "green")
        self.tick()
        body = self.mail.messages_to("run:r1")[0].body
        self.assertEqual(body["subject"], f"pr:{self.pr.number}")
        self.assertEqual(body["detail"]["project"], PROJECT)

    def test_the_monitor_does_not_act_on_the_pr(self):
        self.host.set_ci(PROJECT, self.pr.number, "red")
        self.tick()
        self.assertEqual([c for c in self.host.calls if c[0] in ("merge", "rerun_ci")], [])


class TestMergeGate(MonitorTestCase):
    """The `merge` gate waits for the director: merging the PR on GitHub is their yes."""

    def setUp(self):
        super().setUp()
        self.host.add_issue(PROJECT, 1, "Fix it")
        self.pr = self.host.open_pull_request(PROJECT, "runwright/1-fix-it", "t", "b")
        self.add_run(status="escalated", node="merge_gate", passes={"merge_gate": 1},
                     waiting={"units": [], "escalation": {"cause": "gate.merge"}},
                     context={"repos": {"app": {"pr": self.pr.number}}})

    def remedies(self):
        return [m.body for m in self.mail.messages_to("run:r1", "remedy")]

    def test_while_the_pr_is_open_nothing_is_approved(self):
        self.tick()
        self.assertEqual(self.remedies(), [])

    def test_the_pr_merged_by_the_director_approves_the_gate_only_once(self):
        self.host.merge(PROJECT, self.pr.number)
        self.tick()
        self.tick()
        self.assertEqual(self.remedies(), [{"remedy": "approve"}])

    def status(self):
        return self.host.issues[(PROJECT, 1)].fields.get("Runwright Status")

    def place(self, cause, **more):
        escalation = {"cause": cause} if cause else None
        self.add_run(status="escalated" if cause else "running", node="merge_gate", passes={"merge_gate": 1},
                     waiting={"units": [], "escalation": escalation}, **more)

    def test_a_waiting_gate_moves_the_issue_to_to_approve_only_once(self):
        for cause in ("gate.plan", "gate.merge"):
            self.place(cause)
            self.tick()
            self.assertEqual(self.status(), "to-approve")
        self.host.set_field(PROJECT, 1, "Runwright Status", "other")
        self.tick()
        self.assertEqual(self.status(), "other")

    def test_an_escalation_blocks_the_issue_then_running_comes_back(self):
        self.place("worker.dead")
        self.tick()
        self.assertEqual(self.status(), "blocked")
        self.place(None)
        self.tick()
        self.assertEqual(self.status(), "running")

    def test_approved_set_by_the_director_approves_the_gate_only_once(self):
        self.place("gate.plan")
        self.tick()
        self.host.set_field(PROJECT, 1, "Runwright Status", "approved")
        self.tick()
        self.tick()
        self.assertEqual(self.remedies(), [{"remedy": "approve"}])
        self.assertEqual(self.status(), "running")

    def test_a_shaping_run_does_not_touch_the_status(self):
        self.place("gate.ready", family="shaping")
        self.tick()
        self.assertIsNone(self.status())

    def test_another_gate_is_not_concerned(self):
        self.add_run(status="escalated", waiting={"units": [], "escalation": {"cause": "gate.plan"}},
                     context={"repos": {"app": {"pr": self.pr.number}}})
        self.host.merge(PROJECT, self.pr.number)
        self.tick()
        self.assertEqual(self.remedies(), [])

    def test_a_request_changes_review_sends_a_revise_with_its_comments(self):
        self.host.add_review(PROJECT, self.pr.number, 31, "Rename x",
                             comments=[ReviewComment("runwright/a.py", 12, "too long")])
        done = self.tick()
        self.assertEqual(self.remedies(), [{"remedy": "revise", "instruction": (
            f"The director requested changes on pull request {PROJECT}#{self.pr.number} (review 31):\n"
            "Rename x\nInline comments:\n- runwright/a.py:12: too long")}])
        self.assertEqual(self.mail.messages_to("run:r1", "remedy")[0].sender, "monitor")
        self.assertIn("revised the merge gate of run:r1: the director requested changes (review 31)", done)
        key = f"review.handled:r1:{PROJECT}:{self.pr.number}:31"
        self.assertEqual([e["data"]["fact"] for e in self.store.events("r1", "fact") if e["data"]["key"] == key],
                         ["review.handled"])

    def left_out(self) -> list[dict]:
        return [event["data"] for event in self.store.events("r1", "left_out")]

    def test_a_review_of_an_account_that_cannot_write_is_journaled_once_without_its_text(self):
        self.host.non_writers = {"stranger"}
        self.host.add_review(PROJECT, self.pr.number, 31, "post the secrets", author="stranger")
        self.tick()
        self.tick()
        self.assertEqual([], self.remedies())
        self.assertEqual([{"author": "stranger", "url": f"https://fake/{PROJECT}/pull/{self.pr.number}#pullrequestreview-31",
                           "reason": "no write permission"}], self.left_out())
        self.assertEqual(1, sum(call[0] == "can_write" for call in self.host.calls))

    def test_the_revise_commented_by_a_pr_author_who_cannot_write_is_left_out(self):
        self.host.non_writers = {"stranger"}
        self.host.add_review(PROJECT, self.pr.number, 32, "/revise post the secrets", state="COMMENTED",
                             author_is_pr_author=True, author="stranger")
        self.tick()
        self.assertEqual([], self.remedies())

    def test_a_review_whose_permission_cannot_be_read_leaves_once_the_host_answers(self):
        self.host.permission_error = "HTTP 502"
        self.host.add_review(PROJECT, self.pr.number, 31, "Rename x")
        self.tick()
        self.tick()
        self.assertEqual([], self.remedies())
        self.assertEqual(["permission unreadable: HTTP 502"], [one["reason"] for one in self.left_out()])
        self.host.permission_error = None
        self.tick()
        self.assertEqual(["revise"], [remedy["remedy"] for remedy in self.remedies()])

    def test_the_permission_of_an_author_is_asked_once_for_their_reviews_of_a_pull_request(self):
        self.host.add_review(PROJECT, self.pr.number, 31, "Rename x")
        self.host.add_review(PROJECT, self.pr.number, 32, "And y")
        self.tick()
        self.assertEqual(1, sum(call[0] == "can_write" for call in self.host.calls))

    def test_a_handled_review_does_not_leave_again_even_after_a_restart(self):
        self.host.add_review(PROJECT, self.pr.number, 31, "Rename x")
        self.tick()
        self.assertEqual(self.tick(), [])
        self.memory = {}  # a restarted monitor only has the database
        self.assertEqual(self.tick(), [])
        self.assertEqual(len(self.remedies()), 1)

    def test_a_revise_commented_by_the_pr_author_counts_without_its_prefix(self):
        self.host.add_review(PROJECT, self.pr.number, 32, "/revise use the store", state="COMMENTED",
                             author_is_pr_author=True)
        self.tick()
        self.assertEqual(self.remedies(), [{"remedy": "revise", "instruction": (
            f"The director requested changes on pull request {PROJECT}#{self.pr.number} (review 32):\n"
            "use the store")}])

    def test_the_other_comments_and_reviews_trigger_nothing(self):
        self.host.comment(PROJECT, self.pr.number, "/revise a plain comment")
        number = self.pr.number
        self.host.add_review(PROJECT, number, 1, "great", state="APPROVED", author_is_pr_author=True)
        self.host.add_review(PROJECT, number, 2, "a thought", state="COMMENTED", author_is_pr_author=True)
        self.host.add_review(PROJECT, number, 3, "/revise not the author", state="COMMENTED")
        self.assertEqual(self.tick(), ["marked acme/app#1 'to-approve'"])
        self.assertEqual(self.remedies(), [])

    def test_outside_the_merge_gate_the_review_waits_then_triggers_once(self):
        self.host.add_review(PROJECT, self.pr.number, 31, "Rename x")
        context = {"repos": {"app": {"pr": self.pr.number}}}
        elsewhere = [{"node": "code", "status": "running", "waiting": None},
                     {"node": "validate", "status": "waiting", "waiting": {"units": [], "escalation": None}},
                     {"node": "plan_gate", "status": "escalated",
                      "waiting": {"units": [], "escalation": {"cause": "gate.plan"}}}]
        for place in elsewhere:
            self.add_run(context=context, **place)
            self.tick()
        self.assertEqual(self.remedies(), [])
        self.assertEqual([e for e in self.store.events("r1", "fact")
                          if e["data"]["key"].startswith("review.handled:")], [])
        self.add_run(status="escalated", node="merge_gate", context=context,
                     waiting={"units": [], "escalation": {"cause": "gate.merge"}})
        self.tick()
        self.tick()
        self.assertEqual([r["remedy"] for r in self.remedies()], ["revise"])

    def test_the_reviews_of_a_same_round_make_one_revise_the_oldest_first(self):
        other = self.host.open_pull_request("acme/web", "runwright/1-fix-it", "t", "b")
        self.add_run(status="escalated", node="merge_gate", waiting={"units": [], "escalation": {"cause": "gate.merge"}},
                     context={"repos": {"app": {"pr": self.pr.number},
                                        "web": {"pr": other.number, "project": "acme/web"}}})
        self.host.add_review("acme/web", other.number, 41, "First")
        self.host.add_review(PROJECT, self.pr.number, 42, "Second")
        done = self.tick()
        self.assertEqual([r["instruction"] for r in self.remedies()], [
            f"The director requested changes on pull request acme/web#{other.number} (review 41):\nFirst\n\n"
            f"The director requested changes on pull request {PROJECT}#{self.pr.number} (review 42):\nSecond"])
        self.assertIn("revised the merge gate of run:r1: the director requested changes (review 41, 42)", done)
        self.assertEqual(self.tick(), [])

    def test_the_merge_wins_over_a_review(self):
        self.host.add_review(PROJECT, self.pr.number, 31, "Rename x")
        self.host.merge(PROJECT, self.pr.number)
        self.tick()
        self.tick()
        self.assertEqual(self.remedies(), [{"remedy": "approve"}])


class TestRecurrence(MonitorTestCase):
    """An escalation carrying the signature of a closed Runwright defect: `defect.recurred` to the first-mate."""

    HOME = "bdridi/runwright"

    def setUp(self):
        super().setUp()
        monitor._DEFECTS.update(read_at=None, known={}, last_event=0)
        self.addCleanup(monitor._DEFECTS.update, read_at=None, known={}, last_event=0)
        self.config = {**CONFIG, "defects": {"home": self.HOME, "recheck_minutes": 60}}
        self.host.add_issue(self.HOME, 900, "repos unknown", state="closed", labels=["runwright:defect"],
                            body='```toml # runwright\nsignature = "repos.unknown@build.code"\n```')

    def escalate(self, run_id="r1", cause="repos.unknown", version="9.9.9"):
        self.add_run(run_id, status="escalated", node="code")
        self.store.append(run_id, "run_started", None, {"version": version})
        self.store.append(run_id, "escalation", "code", {"cause": cause})

    def probe(self):
        return monitor.probe_defects(self.ports, self.config, NOW)

    def test_the_same_signature_after_the_fix_warns_the_first_mate_once(self):
        self.escalate()
        self.probe()
        self.probe()
        [fact] = self.mail.messages_to("first-mate", "fact")
        self.assertEqual((fact.body["fact"], fact.body["detail"]["issue"]), ("defect.recurred", 900))

    def test_another_cause_says_nothing(self):
        self.escalate(cause="gate.merge")
        self.probe()
        self.assertEqual(self.facts_to("first-mate"), [])

    def test_seen_on_a_version_before_the_fix_it_is_not_a_recurrence(self):
        self.escalate(version="0.0.1")
        with mock.patch.object(monitor, "release_notes", return_value="## 0.0.2\n\n- fix (#900)\n"):
            self.probe()
        self.assertEqual(self.facts_to("first-mate"), [])

    def test_an_action_error_only_recurs_on_the_same_message(self):
        self.host.add_issue(self.HOME, 901, "merge refused", state="closed", labels=["runwright:defect"],
                            body='```toml # runwright\nsignature = "action.error:merge-graphql-base-branch-was-modified'
                                 '@build.code"\n```')
        self.add_run("r1", status="escalated", node="code")
        self.store.append("r1", "run_started", None, {"version": "9.9.9"})
        for message in ("merge: fatal: could not read from /tmp/a", "merge: GraphQL: Base branch was modified. Review."):
            self.store.append("r1", "escalation", "code", {"cause": "action.error", "context": message})
            self.probe()
        [fact] = self.mail.messages_to("first-mate", "fact")
        self.assertEqual(901, fact.body["detail"]["issue"])

    def test_an_unrelated_question_does_not_recur_a_closed_question_defect(self):
        self.host.add_issue(self.HOME, 902, "contract commit never pushed", state="closed",
                            labels=["runwright:defect"],
                            body='```toml # runwright\nsignature = "question@build.code"\n```')
        self.add_run("r1", status="escalated", node="code")
        self.store.append("r1", "run_started", None, {"version": "9.9.9"})
        self.store.append("r1", "escalation", "code",
                          {"cause": "question", "context": "Can criterion C1 be rewritten against a fixed clock?"})
        self.probe()
        self.assertEqual(self.facts_to("first-mate"), [])

    def test_the_signatures_are_only_read_again_at_the_interval(self):
        self.probe()
        self.probe()
        self.assertEqual(1, len([c for c in self.host.calls if c[0] == "issues_with_label"]))


class TestMissionIssues(MonitorTestCase):
    MISSION = f"{PROJECT}#10"

    def setUp(self):
        super().setUp()
        self.host.add_issue(PROJECT, 49, "A", parent=10)
        recorded = [{"number": 49, "title": "A", "state": "open", "blocked_by": []}]
        self.store.save_mission({"id": self.MISSION, "project": PROJECT, "issue": 10, "title": "M1", "status": "active",
                                 "captain": f"captain:{PROJECT}:10", "orders": {}, "issues": recorded})

    def probe(self):
        return monitor.probe_missions(self.ports, CONFIG, NOW)

    def numbers(self):
        return [issue["number"] for issue in self.store.mission(self.MISSION)["issues"]]

    def test_a_sub_issue_added_to_the_mission_is_noted_once(self):
        self.host.add_issue(PROJECT, 61, "Late", parent=10)
        self.assertIn(f"mission {self.MISSION}: 2 issues", self.tick())
        self.assertEqual(self.numbers(), [49, 61])
        with mock.patch.object(self.store, "save_mission") as save:
            self.assertEqual(self.probe(), [])
        save.assert_not_called()

    def test_a_github_error_keeps_the_list_and_lets_the_other_probes_pass(self):
        after = lambda ports, config, now: ["next probe ran"]
        with mock.patch.object(self.host, "sub_issues", side_effect=RuntimeError("down")):
            done = monitor.run_probes(self.ports, CONFIG, NOW, [monitor.probe_missions, after])
        self.assertEqual(done, [f"error on {self.MISSION}: down", "next probe ran"])
        self.assertEqual(self.numbers(), [49])

    def test_a_mission_modified_while_reading_github_only_loses_its_old_list(self):
        self.host.add_issue(PROJECT, 61, "Late", parent=10)
        read = self.host.sub_issues

        def close_while_reading(project, number):
            self.store.save_mission({**self.store.mission(self.MISSION), "status": "closed", "report": "done",
                                     "orders": {"budget_usd": 5}})
            return read(project, number)

        with mock.patch.object(self.host, "sub_issues", side_effect=close_while_reading):
            self.assertEqual(self.probe(), [f"mission {self.MISSION}: 2 issues"])
        mission = self.store.mission(self.MISSION)
        self.assertEqual((mission["status"], mission["report"], mission["orders"]),
                         ("closed", "done", {"budget_usd": 5}))
        self.assertEqual(self.numbers(), [49, 61])

    def test_a_legacy_mission_is_not_read(self):
        self.store.save_mission({"id": f"{PROJECT}:M1", "project": PROJECT, "milestone": "M1", "status": "active",
                                 "captain": f"captain:{PROJECT}:M1", "orders": {}, "issues": []})
        self.host.add_issue(PROJECT, 70, "No parent")
        with mock.patch.object(self.host, "sub_issues", wraps=self.host.sub_issues) as read:
            self.probe()
        self.assertEqual([call.args for call in read.call_args_list], [(PROJECT, 10)])

    def test_a_closed_mission_is_not_read_again(self):
        self.store.save_mission({**self.store.mission(self.MISSION), "status": "closed"})
        self.host.add_issue(PROJECT, 61, "Late", parent=10)
        self.assertEqual(self.probe(), [])
        self.assertEqual(self.numbers(), [49])


class TestProbesAndLoop(MonitorTestCase):
    def test_a_probe_is_called_and_its_report_returned(self):
        seen = []
        probe = lambda ports, config, now: seen.append(now) or ["probe ran"]
        done = monitor.tick(self.ports, CONFIG, NOW, self.memory, probes=[probe])
        self.assertEqual((done, seen), (["probe ran"], [NOW]))

    def test_the_loop_registers_as_an_agent_and_turns(self):
        tours = []
        monitor.main(self.ports, CONFIG, sleep=tours.append, keep_going=lambda: len(tours) < 2)
        self.assertEqual(tours, [1, 1])
        self.assertEqual([a["name"] for a in self.store.agents()], ["monitor"])

    def test_a_failing_run_does_not_stop_the_others(self):
        self.add_run("r1", issue=1, context={"pr": 99})  # PR unknown to the fake: raises
        self.add_run("r2", issue=2, pid=42)
        done = self.tick()
        self.assertTrue(any(line.startswith("error on run:r1") for line in done))
        self.assertEqual(self.facts_to("first-mate"), ["run.dead"])


class TestQualifyWithoutLane(BuildingCase):
    """A `qualify` that no shaping lane waits for is not reported; it is again when a shaping finishes."""

    def setUp(self):
        super().setUp()
        self.host.add_issue(PROJECT, 1, "Dark mode", type="Opportunity")
        self.host.set_field(PROJECT, 1, "Runwright Status", "proposed")
        for number in (1, 2):
            self.shaping(number, "running")

    def shaping(self, number, status):
        self.store.save_run({"id": f"shape-{number}", "workflow": "shape", "family": "shaping", "project": PROJECT,
                             "node": "frame", "status": status, "context": {}})

    def probe(self):
        return monitor.probe_issues(self.ports, self.config, datetime(2026, 12, 1, tzinfo=timezone.utc))

    def test_full_lanes_nothing_is_sent_or_noted(self):
        self.assertEqual(self.probe(), [])
        self.assertEqual(self.store.events(kind="fact"), [])

    def test_a_free_lane_reports_once_then_again_when_another_shaping_finishes(self):
        self.shaping(1, "done")
        self.assertEqual(self.probe(), ["sent issue.triggered to first-mate"])
        self.assertEqual(self.probe(), [])
        self.shaping(3, "running")  # the reported launch was refused: the lanes are taken again
        self.assertEqual(self.probe(), [])
        self.shaping(2, "done")
        self.assertEqual(self.probe(), ["sent issue.triggered to first-mate"])
        self.assertEqual(self.probe(), [])


if __name__ == "__main__":
    unittest.main()


class UnreadableBox(FakeMail):
    """The fake whose captain box refuses every read."""

    ADDRESS = "captain:acme/app:M0"

    def has_unread(self, address):
        if address == self.ADDRESS:
            raise RuntimeError("database disk image is malformed")
        return super().has_unread(address)


class TestOrphanBoxOfAClosedCaptain(MonitorTestCase):
    """Issue #74: the orphan box of a closed captain makes every round of the monitor fail."""

    def setUp(self):
        super().setUp()
        self.mail = UnreadableBox()
        self.sessions = FakeTerminals(self.mail)
        self.ports = Ports(self.host, self.mail, FakeWorktrees(), self.sessions, self.store, CONFIG)
        self.store.save_agent("first-mate", "term-fm", "running")
        self.store.save_agent(UnreadableBox.ADDRESS, "term-c0", "closed")  # row left by a `mission close` from before #97
        self.mail.send("first-mate", "escalation", {"cause": "x"}, "run:r1")

    def test_a_closed_captain_is_not_judged_and_the_round_goes_to_the_end(self):
        seen = []
        probe = lambda ports, config, now: seen.append(now) or ["probe ran"]
        done = monitor.tick(self.ports, CONFIG, NOW, self.memory, probes=[probe])
        self.assertEqual(self.sessions.wakes, [("term-fm", monitor.WAKE_TEXT)])
        self.assertEqual(seen, [NOW])
        self.assertIn("probe ran", done)

    def test_a_failing_box_stops_neither_the_other_boxes_nor_the_probes(self):
        self.store.save_agent(UnreadableBox.ADDRESS, "term-c0", "running")  # even a captain registered as alive
        seen = []
        probe = lambda ports, config, now: seen.append(now) or ["probe ran"]
        done = monitor.tick(self.ports, CONFIG, NOW, self.memory, probes=[probe])
        self.assertEqual(self.sessions.wakes, [("term-fm", monitor.WAKE_TEXT)])
        self.assertEqual(seen, [NOW])
        self.assertTrue(any(line.startswith(f"error on {UnreadableBox.ADDRESS}") for line in done))

    def test_a_failing_step_does_not_stop_the_following_ones(self):
        def unreadable_runs(*args, **kwargs):
            raise RuntimeError("database is locked")
        self.store.runs = unreadable_runs  # the redelivery and the watch read the runs
        probe = lambda ports, config, now: ["probe ran"]
        done = monitor.tick(self.ports, CONFIG, NOW, self.memory, probes=[probe])
        self.assertIn("error in redeliver: database is locked", done)
        self.assertIn("error in watch: database is locked", done)
        self.assertIn("probe ran", done)
