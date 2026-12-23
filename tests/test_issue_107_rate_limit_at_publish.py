"""Reproduction of #107: a GitHub rate limit crashes the run at `publish`, and its `run.done` is lost.

`build-73-3ae2` (0.25.0): at node `publish`, `push` passes, then `open_pull_request` raises "API rate limit already
exceeded". The engine catches the action error and escalates `action.error`; but the escalation looks for its
owner (`routing.owner_of`), which reads the issue parent on GitHub, outside any guard: the same limit
raises again, the exception leaves `Run.play`, and `cli._play` marks the run `failed`. `finish.announce` trips on the
same read: `run_done_undelivered`, and nothing ever redelivers a `run.done` (the monitor only redelivers the
escalations of runs still `escalated`). The captain learns nothing.
"""

import unittest
from dataclasses import asdict

from runwright import cli, escalations, finish, journal, monitor
from runwright.adapters.fake_code_host import FakeCodeHost
from runwright.adapters.fake_mail import FakeMail
from runwright.adapters.fake_sessions import FakeSessions
from runwright.adapters.fake_worktrees import FakeWorktrees
from runwright.adapters.sqlite_store import SqliteStore
from runwright.engine import ActionResult, Ports, Run, RunState
from runwright.roles import load_roles
from tests import no_real_window  # noqa: F401 (no test of this module reaches a real application)
from tests.test_engine import CONFIG, PROJECT, EngineCase, node, workflow

RATE_LIMIT = "gh: API rate limit already exceeded for user ID 12127617."
CAPTAIN = f"captain:{PROJECT}:10"


class LimitedGitHub(FakeCodeHost):
    """A GitHub whose rate limit is reached: every issue read raises, until it is lifted."""

    def __init__(self):
        super().__init__()
        self.limited = False

    def get_issue(self, project, number):
        if self.limited:
            raise RuntimeError(RATE_LIMIT)
        return super().get_issue(project, number)


def publish():
    """The `publish` node of a build: push, then open the PR."""
    return workflow("publish", node("publish", "action", ["push", "open_pull_request"], {"ok": "done"}))


class TestARateLimitAtPublish(EngineCase):
    """The action tripping on the rate limit must escalate, not crash the run."""

    def setUp(self):
        super().setUp()
        self.host = LimitedGitHub()
        self.host.add_issue(PROJECT, 7, "Add search")
        self.host.issues[(PROJECT, 7)].parent = 10
        self.store.mission = {"id": "mi1", "issue": 10, "captain": CAPTAIN}
        self.actions["open_pull_request"] = self._limited_pr

    def _limited_pr(self, ctx):
        self.host.limited = True  # the limit falls between `push` and `open_pull_request`, as in build-73-3ae2
        raise RuntimeError(RATE_LIMIT)

    def test_the_action_hitting_the_limit_escalates_instead_of_crashing_the_run(self):
        run = self.run_of(publish())
        try:
            run.play(wait=False)
        except Exception as error:
            self.fail(f"the run crashed while escalating the action's error: {error!r}")
        self.assertEqual(self.state_.status, "escalated")
        escalation = self.store.kinds("escalation")[-1]["data"]
        self.assertEqual(escalation["cause"], "action.error")
        self.assertTrue(escalation.get("undelivered"),
                        "an escalation whose owner cannot be resolved must be kept for the monitor to redeliver")


class RunOnSqlite(unittest.TestCase):
    """A run of issue 7 (a sub-issue of mission 10) on a real database, so that the monitor can take it up."""

    def setUp(self):
        self.host, self.mail, self.store = LimitedGitHub(), FakeMail(), SqliteStore(":memory:")
        self.sessions = FakeSessions(self.mail)
        self.addCleanup(self.store.close)
        self.host.add_issue(PROJECT, 7, "Add search")
        self.host.issues[(PROJECT, 7)].parent = 10
        self.store.save_mission({"id": "mi1", "project": PROJECT, "issue": 10, "captain": CAPTAIN, "status": "active"})
        self.ports = Ports(self.host, self.mail, FakeWorktrees(), self.sessions, self.store, CONFIG)

    def read_state(self, **fields) -> RunState:
        state = RunState(id="r1", workflow="test", family="building", project=PROJECT, issue=7, **fields)
        self.store.save_run(asdict(state))
        return state

    def round(self):
        monitor.tick(self.ports, CONFIG, 0, {}, pid_alive=lambda pid: False, probes=[])

    def escalations_to_captain(self) -> list[dict]:
        return [m.body for m in self.mail.messages_to(CAPTAIN, "escalation")]


class TestTheOwnerlessEscalationIsRedelivered(RunOnSqlite):
    """An escalation whose owner was unreadable leaves when GitHub is back, to the address then resolved."""

    def _run_escalated_during_the_limit(self) -> RunState:
        def limited_pr(ctx):
            self.host.limited = True
            raise RuntimeError(RATE_LIMIT)

        state = self.read_state(node="publish")
        actions = {"push": lambda ctx: ActionResult("ok", {}), "open_pull_request": limited_pr}
        Run(publish(), state, self.ports, actions, load_roles(CONFIG)).play(wait=False)
        self.store.save_run(asdict(state))
        return state

    def test_the_monitor_delivers_it_once_to_the_captain_when_github_is_back(self):
        self._run_escalated_during_the_limit()
        self.round()  # still limited: nothing leaves, nothing is lost
        self.assertEqual(self.escalations_to_captain(), [])
        self.host.limited = False
        self.round()
        self.round()
        (body,) = self.escalations_to_captain()
        self.assertEqual(body["cause"], "action.error")
        self.assertNotIn("to", body)
        (shipped,) = self.store.events("r1", "escalation_delivered")
        self.assertEqual(shipped["data"], {"to": CAPTAIN})

    def test_a_resume_during_the_limit_without_a_journaled_escalation_does_not_crash(self):
        state = self.read_state(node="publish", status="escalated",
                          waiting={"units": [], "escalation": {"cause": "action.error"}})
        self.host.limited = True
        escalations.requeue(self.ports, state)
        self.assertTrue(self.store.events("r1", "escalation")[-1]["data"]["undelivered"])
        self.host.limited = False
        self.round()
        self.assertEqual([body["cause"] for body in self.escalations_to_captain()], ["action.error"])

    def test_the_journal_and_the_status_say_the_owner_is_unknown(self):
        self._run_escalated_during_the_limit()
        (event,) = self.store.events("r1", "escalation")
        self.assertIn("action.error to unknown:", journal.render(None, "r1", [event], False)[1])
        self.assertIn("to: ?", cli._escalations_section(self.ports, PROJECT))


class TestWhatIsRedeliveredOrNot(RunOnSqlite):
    """The redelivery of a `run.done`: only the last end of a finished run, once."""

    def end_run(self, status="done") -> RunState:
        """A run that finishes as the engine does: `run_finished` in the journal, then the announcement."""
        state = self.read_state(node="publish", status=status)
        self.store.append(state.id, "run_finished", state.node, {"status": status})
        finish.announce(self.ports, state, "run:r1")
        return state

    def run_done_to_captain(self) -> list[str]:
        return [m.body["detail"]["status"] for m in self.mail.messages_to(CAPTAIN, "fact")
                if m.body.get("fact") == "run.done"]

    def test_the_announcement_says_if_it_left_and_keeps_what_is_needed_to_resend_it(self):
        self.assertTrue(finish.announce(self.ports, self.read_state(status="done"), "run:r1"))
        self.host.limited = True
        self.assertFalse(finish.announce(self.ports, self.read_state(status="done"), "run:r1"))
        (lost,) = self.store.events("r1", "run_done_undelivered")
        self.assertIsNone(lost["data"]["to"])
        self.assertEqual(lost["data"]["body"]["detail"]["status"], "done")

    def test_a_known_owner_is_kept_when_only_the_send_fails(self):
        send, self.mail.send = self.mail.send, self._closed_box
        self.end_run("parked")
        self.assertEqual(self.store.events("r1", "run_done_undelivered")[0]["data"]["to"], CAPTAIN)
        self.mail.send = send
        self.host.limited = True  # the address is known: GitHub is no longer needed
        self.round()
        self.assertEqual(self.run_done_to_captain(), ["parked"])

    def _closed_box(self, to, kind, body, sender):
        raise RuntimeError("unknown address: open its box first")

    def test_an_end_replaced_by_an_announced_end_is_not_redelivered(self):
        self.host.limited = True
        self.end_run("failed")
        self.host.limited = False
        self.end_run("done")  # the resumed run finishes and its announcement passes
        self.round()
        self.assertEqual(self.run_done_to_captain(), ["done"])

    def test_a_resumed_run_still_alive_is_not_announced_finished(self):
        self.host.limited = True
        self.end_run("parked")
        self.read_state(node="publish", status="running")
        self.host.limited = False
        self.round()
        self.assertEqual(self.run_done_to_captain(), [])

    def test_an_event_from_before_the_fix_without_a_kept_message_is_ignored(self):
        self.read_state(status="failed")
        self.store.append("r1", "run_done_undelivered", "publish", {"undelivered": True, "error": RATE_LIMIT})
        self.assertEqual(monitor.redeliver_run_done(self.ports), [])
        self.assertEqual(self.run_done_to_captain(), [])


class TestTheLostRunDoneIsRedelivered(unittest.TestCase):
    """A `run.done` that could not leave must end up reaching the captain, once GitHub is back."""

    def setUp(self):
        self.host, self.mail, self.store = LimitedGitHub(), FakeMail(), SqliteStore(":memory:")
        self.sessions = FakeSessions(self.mail)
        self.addCleanup(self.store.close)
        self.host.add_issue(PROJECT, 7, "Add search")
        self.host.issues[(PROJECT, 7)].parent = 10
        self.store.save_mission({"id": "mi1", "project": PROJECT, "issue": 10, "captain": CAPTAIN, "status": "active"})
        self.ports = Ports(self.host, self.mail, FakeWorktrees(), self.sessions, self.store, CONFIG)

    def _run_finishing_during_the_limit(self) -> str:
        """A run that finishes `done` when the limit has just fallen: its `run.done` cannot leave."""
        def pr_opened_then_limit(ctx):
            self.host.limited = True
            return ActionResult("ok", {})

        state = RunState(id="r1", workflow="test", family="building", project=PROJECT, issue=7, node="publish")
        self.store.save_run(asdict(state))
        actions = {"push": lambda ctx: ActionResult("ok", {}), "open_pull_request": pr_opened_then_limit}
        self.assertEqual(Run(publish(), state, self.ports, actions, load_roles(CONFIG)).play(wait=False), "done")
        return state.id

    def test_the_undelivered_run_done_reaches_the_captain_when_github_is_back(self):
        run_id = self._run_finishing_during_the_limit()
        self.assertEqual(len(self.store.events(run_id, "run_done_undelivered")), 1)
        self.host.limited = False  # the limit is lifted
        monitor.tick(self.ports, CONFIG, 0, {}, pid_alive=lambda pid: False, probes=[])
        monitor.tick(self.ports, CONFIG, 0, {}, pid_alive=lambda pid: False, probes=[])
        delivered = [m.body for m in self.mail.messages_to(CAPTAIN, "fact") if m.body.get("fact") == "run.done"]
        self.assertEqual(len(delivered), 1, "a run.done that could not be sent is never redelivered (exactly once): "
                                            "the captain never learns that the run ended")
        self.assertEqual(delivered[0]["detail"]["status"], "done")

if __name__ == "__main__":
    unittest.main()
