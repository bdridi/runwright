"""Tests of the run: the protocol of docs/architecture.md §4, with in-memory doubles."""

import tomllib
import time
import unittest
from dataclasses import asdict, dataclass, field

from runwright.adapters.fake_code_host import FakeCodeHost
from runwright.adapters.fake_mail import FakeMail
from runwright.adapters.fake_sessions import FakeSessions
from runwright.adapters.fake_worktrees import FakeWorktrees
from runwright.engine import ActionResult, Ports, Run, RunState
from runwright.ports.sessions import SessionsUnavailable
from runwright.roles import load_roles
from tests import PLUGIN

CONFIG = tomllib.loads((PLUGIN / "config" / "default.toml").read_text())
PROJECT = "acme/app"


@dataclass
class T:
    next: str
    max: int | None = None


@dataclass
class N:
    name: str
    kind: str
    target: object
    prompt: str | None = None
    for_each: str | None = None
    on: dict = field(default_factory=dict)


@dataclass
class W:
    name: str
    family: str
    input: str
    start: str
    nodes: dict


def node(name, kind, target, on=None, **extra):
    transitions = {r: (T(*t) if isinstance(t, tuple) else T(t)) for r, t in (on or {}).items()}
    return N(name, kind, target, on=transitions, **extra)


def workflow(start, *nodes):
    return W("test", "building", "issue", start, {n.name: n for n in nodes})


def quick():
    return workflow(
        "code",
        node("code", "role", "developer", {"done": "proof", "blocked": "escalate"}),
        node("proof", "action", "proof", {"ok": "push", "red": ("code", 2)}),
        node("push", "action", ["push", "open_pull_request"], {"ok": "merge"}),
        node("merge", "action", "merge", {"ok": "done"}),
    )


class MemoryStore:
    """An in-memory double of the eventStore port (just what the run uses)."""

    def __init__(self):
        self.runs, self.events_, self.messages, self.mission = {}, [], set(), None

    def save_run(self, state): self.runs[state["id"]] = state
    def load_run(self, run_id): return self.runs.get(run_id)
    def append(self, run_id, kind, node, data): self.events_.append({"run": run_id, "kind": kind, "node": node, "data": data})
    def seen(self, message_id): return message_id in self.messages
    def record_message(self, message_id, run_id): self.messages.add(message_id)
    def active_mission(self, project): return self.mission
    def action_done(self, key):
        found = [e["data"] for e in self.events_ if e["kind"] == "action_done" and e["data"].get("key") == key]
        return found[-1] if found else None
    def kinds(self, kind): return [e for e in self.events_ if e["kind"] == kind]
    def events(self, run_id=None, kind=None):
        return [e for e in self.events_ if run_id in (None, e["run"]) and kind in (None, e["kind"])]


class Clock:
    def __init__(self): self.now = 1000.0
    def __call__(self): return self.now


class EngineCase(unittest.TestCase):
    def setUp(self):
        self.host, self.mail, self.store, self.clock = FakeCodeHost(), FakeMail(), MemoryStore(), Clock()
        self.sessions = FakeSessions(self.mail)
        self.host.add_issue(PROJECT, 7, "Add search")
        self.calls, self.outcomes = [], {}
        self.config = dict(CONFIG)
        self.actions = {name: self._action(name) for name in ("proof", "push", "open_pull_request", "merge", "x")}

    def two_repos(self):
        self.config["repos"] = [{"name": "api", "path": "/r/api"}, {"name": "web", "path": "/r/web"}]
        self.host.issues[(PROJECT, 7)].body = '```toml # runwright\nrepos = ["api", "web"]\n```'

    def _action(self, name):
        def run(ctx):
            self.calls.append((name, ctx.repo["name"]))
            queue = self.outcomes.get(name)
            return ActionResult(queue.pop(0) if queue else "ok", {})
        return run

    def state(self, **kw):
        return RunState(id="r1", workflow="test", family="building", project=PROJECT, issue=7, **kw)

    def run_of(self, wf, state=None, mode=None, gates=None):
        """`mode` says the policy of every gate of the workflow (assisted: ask, else skip); `gates` overrides it."""
        ports = Ports(self.host, self.mail, FakeWorktrees(), self.sessions, self.store, self.config)
        self.state_ = state or self.state()
        policy = "ask" if mode == "assisted" else "skip"
        self.state_.gates = {n.target: policy for n in wf.nodes.values() if n.kind == "gate"} | (gates or {})
        return Run(wf, self.state_, ports, self.actions, load_roles(self.config), clock=self.clock)

    def say(self, kind, body, sender="first-mate"):
        self.mail.send("run:r1", kind, body, sender)

    def escalations(self):
        return [m.body for m in self.mail.sent if m.kind == "escalation"]


class TestPaths(EngineCase):
    def test_happy_path_quick(self):
        self.sessions.script("developer", [{"result": "done", "summary": "coded"}])
        status = self.run_of(quick()).play()
        self.assertEqual(status, "done")
        self.assertEqual([c[0] for c in self.calls], ["proof", "push", "open_pull_request", "merge"])
        self.assertEqual(self.state_.context["reports"]["code"]["summary"], "coded")
        self.assertEqual(self.store.runs["r1"]["status"], "done")
        self.assertEqual(len(self.store.kinds("run_finished")), 1)

    def test_the_history_dates_a_node_on_the_wall_clock_not_on_the_silence_clock(self):
        self.sessions.script("developer", [{"result": "done"}])
        before = time.time()
        self.run_of(quick()).play()
        self.assertGreaterEqual(self.state_.history[0]["at"], before)

    def test_proof_red_then_green(self):
        self.outcomes["proof"] = ["red", "ok"]
        self.sessions.script("developer", [{"result": "done"}, {"result": "done"}])
        self.assertEqual(self.run_of(quick()).play(), "done")
        self.assertEqual(len(self.sessions.started), 2)
        self.assertEqual([c[0] for c in self.calls].count("proof"), 2)

    def test_max_cap_escalates_loop(self):
        self.outcomes["proof"] = ["red"] * 5
        self.sessions.script("developer", [{"result": "done"}] * 5)
        self.assertEqual(self.run_of(quick()).play(wait=False), "escalated")
        self.assertEqual(self.escalations()[0]["cause"], "proof.loop")
        self.assertEqual(len(self.sessions.started), 3)  # the first pass + 2 allowed returns
        self.assertEqual(self.mail.messages_to("first-mate", "escalation")[0].sender, "run:r1")

    def test_unknown_result_escalates(self):
        self.outcomes["merge"] = ["weird"]
        self.sessions.script("developer", [{"result": "done"}])
        self.assertEqual(self.run_of(quick()).play(wait=False), "escalated")
        self.assertEqual(self.escalations()[0]["cause"], "merge.weird")

    def test_a_result_outside_the_role_contract_is_a_bad_report(self):
        self.sessions.script("developer", [{"result": "approved"}])
        self.assertEqual(self.run_of(quick()).play(wait=False), "escalated")
        self.assertEqual(self.escalations()[0]["cause"], "code.bad_report")

    def test_escalate_end_of_the_workflow(self):
        self.sessions.script("developer", [{"result": "blocked"}])
        self.assertEqual(self.run_of(quick()).play(wait=False), "escalated")
        self.assertEqual(self.escalations()[0]["cause"], "code.blocked")

    def test_prompt_and_launch_of_the_worker(self):
        self.sessions.script("developer", [{"result": "done"}])
        self.run_of(quick()).play()
        started = self.sessions.started[0]
        self.assertEqual((started["role"], started["run"], started["cli"]), ("developer", "run:r1", "claude"))
        self.assertIn("/runwright:developer", started["prompt"])

    def test_escalation_goes_to_the_mission_captain(self):
        self.host.issues[(PROJECT, 7)].parent = 10
        self.store.mission = {"issue": 10, "captain": f"captain:{PROJECT}:10"}
        self.sessions.script("developer", [{"result": "blocked"}])
        self.run_of(quick()).play(wait=False)
        self.assertEqual(len(self.mail.messages_to(f"captain:{PROJECT}:10", "escalation")), 1)


class ClosedBox(FakeMail):
    """A mail that cannot be written to for the owner: every send there fails."""

    def send(self, to, kind, body, sender):
        if to == "first-mate":
            raise RuntimeError("disk full")
        return super().send(to, kind, body, sender)


class TestUndeliveredEscalation(EngineCase):
    def test_a_failing_send_leaves_the_run_escalated_and_journals_the_failure(self):
        self.mail = ClosedBox()
        self.sessions = FakeSessions(self.mail)
        wf = workflow("plan", node("plan", "gate", "plan", {"approve": "done"}))
        status = self.run_of(wf, mode="assisted").play(wait=False)
        self.assertEqual(status, "escalated")
        event = self.store.kinds("escalation")[0]["data"]
        self.assertTrue(event["undelivered"])
        self.assertIn("disk full", event["error"])
        self.assertEqual(event["cause"], "gate.plan")


class TestGates(EngineCase):
    def gated(self):
        return workflow("plan", node("plan", "gate", "plan", {"approve": "merge", "revise": "plan"}),
                        node("merge", "action", "merge", {"ok": "done"}))

    def test_gate_ask_escalates_then_remedy_approve(self):
        run = self.run_of(self.gated(), mode="assisted")
        self.assertEqual(run.play(wait=False), "escalated")
        self.assertEqual(self.escalations()[0]["cause"], "gate.plan")
        self.say("remedy", {"remedy": "approve"})
        self.assertEqual(run.play(wait=False), "done")

    def test_gate_skip_in_autopilot(self):
        self.assertEqual(self.run_of(self.gated(), mode="autopilot").play(), "done")
        self.assertEqual(self.escalations(), [])

    def test_the_run_follows_the_frozen_policy_of_each_gate(self):
        self.assertEqual(self.run_of(self.gated(), gates={"plan": "park"}).play(), "parked")
        self.assertEqual(self.run_of(self.gated(), gates={"plan": "ask"}).play(wait=False), "escalated")

    def test_a_run_from_before_trust_follows_the_rule_of_its_old_mode(self):
        self.assertEqual(self.run_of(self.gated(), gates={"*": "skip"}).play(), "done")

    def test_a_gate_without_a_resolved_policy_waits(self):
        run = self.run_of(self.gated())
        self.state_.gates = {}
        self.assertEqual(run.play(wait=False), "escalated")

    def test_the_instruction_of_a_revise_goes_to_the_node_taking_over(self):
        wf = workflow("plan", node("plan", "role", "architect", {"done": "gate"}),
                      node("gate", "gate", "plan", {"approve": "done", "revise": "plan"}))
        self.sessions.script("architect", [{"result": "done"}, {"result": "done"}])
        run = self.run_of(wf, mode="assisted")
        run.play(wait=False)
        self.say("remedy", {"remedy": "revise", "instruction": "split the migration"})
        run.play(wait=False)
        self.assertIn("split the migration", self.sessions.started[-1]["prompt"])

    def test_a_revise_at_the_merge_gate_replays_code_with_the_instruction_up_to_the_pr(self):
        wf = workflow("code", node("code", "role", "developer", {"done": "proof"}),
                      node("proof", "action", "proof", {"ok": "push"}),
                      node("push", "action", ["push", "open_pull_request"], {"ok": "gate"}),
                      node("gate", "gate", "merge", {"approve": "done", "revise": "code"}))
        self.sessions.script("developer", [{"result": "done"}, {"result": "done"}])
        run = self.run_of(wf, mode="assisted")
        run.play(wait=False)
        instruction = "The director requested changes on pull request acme/app#5 (review 31):\nRename x"
        self.say("remedy", {"remedy": "revise", "instruction": instruction}, sender="monitor")
        self.assertEqual(run.play(wait=False), "escalated")
        self.assertIn(instruction, self.sessions.started[-1]["prompt"])
        self.assertEqual([c[0] for c in self.calls], ["proof", "push", "open_pull_request"] * 2)

    def test_a_role_can_tighten_a_gate_never_loosen_it(self):
        wf = workflow("diagnose", node("diagnose", "role", "architect", {"done": "gate"}),
                      node("gate", "gate", "merge", {"approve": "done"}))
        self.sessions.script("architect", [{"result": "done", "data": {"gates": {"merge": "ask", "plan": "skip"}}}])
        self.assertEqual(self.run_of(wf).play(wait=False), "escalated")
        self.assertEqual(self.state_.gates, {"merge": "ask"})
        self.sessions.script("architect", [{"result": "done", "data": {"gates": {"merge": "skip"}}}])
        run = self.run_of(wf, gates={"merge": "ask"})
        self.assertEqual(run.play(wait=False), "escalated")

    def test_remedy_revise_replays_the_gate(self):
        run = self.run_of(self.gated(), mode="assisted")
        run.play(wait=False)
        self.say("remedy", {"remedy": "revise"})
        run.play(wait=False)
        self.assertEqual(len(self.escalations()), 2)


class TestQuestions(EngineCase):
    def test_question_between_roles_relayed(self):
        self.sessions.script("developer", [{"question": "which lib?", "to": "architect", "ask_id": "a1"},
                                       {"result": "done"}])
        self.sessions.script("architect", [{"result": "done", "summary": "use sqlite"}])
        self.assertEqual(self.run_of(quick()).play(), "done")
        self.assertEqual(self.mail.answers, [("a1", "use sqlite")])
        self.assertIn("which lib?", self.sessions.started[1]["prompt"])

    def test_cap_of_question_rounds(self):
        self.config["max_exchange_rounds"] = 1
        ask = {"question": "again?", "to": "architect"}
        self.sessions.script("developer", [ask, ask])
        self.sessions.script("architect", [{"result": "done", "summary": "yes"}] * 2)
        self.assertEqual(self.run_of(quick()).play(wait=False), "escalated")
        self.assertEqual(self.escalations()[0]["cause"], "code.loop")

    def test_question_to_the_owner_escalates_then_remedy_answer(self):
        self.sessions.script("developer", [{"question": "monolith or split?", "to": "owner", "ask_id": "q9"},
                                       {"result": "done"}])
        run = self.run_of(quick())
        self.assertEqual(run.play(wait=False), "escalated")
        self.assertEqual(self.escalations()[0]["cause"], "question")
        self.assertIn("monolith", self.escalations()[0]["context"])
        self.say("remedy", {"remedy": "answer", "answer": "monolith"})
        self.assertEqual(run.play(), "done")
        self.assertEqual(self.mail.answers[0], ("q9", "monolith"))


class TestEscalatedQuestion(EngineCase):
    """@product-decides-by-trust-C3: the question the owner receives says which role asks it."""

    def test_c3_the_question_of_the_role_of_a_node_says_who_asks(self):
        self.sessions.script("developer", [{"question": "monolith or split?", "to": "owner", "ask_id": "q9"}])
        self.run_of(quick()).play(wait=False)
        self.assertEqual(self.escalations()[0]["context"], "developer asks owner: monolith or split?")

    def test_c3_the_question_of_a_relay_names_the_relayed_role(self):
        self.sessions.script("developer", [{"question": "C3?", "to": "product", "ask_id": "q1"}])
        self.sessions.script("product", [{"question": "0 € or hidden?", "to": "owner", "ask_id": "q2"}])
        self.run_of(quick()).play(wait=False)
        self.assertEqual(self.escalations()[0]["context"], "product asks owner: 0 € or hidden?")

    def test_c3_the_question_of_a_consulted_role_is_journaled_and_says_who_asks(self):
        self.sessions.script("developer", [{"result": "blocked"}])
        self.sessions.script("product", [{"question": "0 € or hidden?", "to": "owner", "ask_id": "q2"}])
        run = self.run_of(quick())
        run.play(wait=False)
        self.say("remedy", {"remedy": "consult", "role": "product", "instruction": "an empty account?"})
        run.play(wait=False)
        self.assertEqual(self.escalations()[-1]["context"], "product asks owner: 0 € or hidden?")
        self.assertEqual([e["data"]["ask_id"] for e in self.store.kinds("question")], ["q2"])


class TestRoleAnswers(EngineCase):
    """A role's answer, relayed or consulted: journaled with its data, which may tighten the gates."""

    HOLD = {"gates": {"merge": "ask"}, "note": "erases accounts"}
    ASK = {"question": "0 € or hidden?", "to": "product", "ask_id": "q1"}

    def gated(self):
        return workflow("code", node("code", "role", "developer", {"done": "merge_gate", "blocked": "escalate"}),
                        node("merge_gate", "gate", "merge", {"approve": "done", "revise": "park"}))

    def _relayed(self, data: dict, merge: str = "skip"):
        self.sessions.script("developer", [self.ASK, {"result": "done"}])
        self.sessions.script("product", [{"result": "done", "summary": "0 €", "data": data}])
        run = self.run_of(self.gated(), gates={"merge": merge})
        return run.play(wait=False)

    def test_c2_the_answer_of_a_relay_is_journaled_with_its_data_and_holds_the_merge(self):
        """@product-decides-by-trust-C2"""
        self.assertEqual(self._relayed(self.HOLD), "escalated")
        [answer] = self.store.kinds("answer")
        self.assertEqual((answer["data"]["note"], answer["data"]["answer"], answer["data"]["by"]),
                         ("erases accounts", "0 €", "product"))
        self.assertEqual(self.escalations()[0]["cause"], "gate.merge")

    def test_c2_the_answer_of_a_consulted_role_is_journaled_with_its_data_and_holds_the_merge(self):
        """@product-decides-by-trust-C2"""
        self.sessions.script("developer", [{"result": "blocked"}, {"result": "done"}])
        self.sessions.script("product", [{"result": "done", "summary": "0 €", "data": self.HOLD}])
        run = self.run_of(self.gated())
        run.play(wait=False)
        self.say("remedy", {"remedy": "consult", "role": "product", "instruction": "an empty account?"})
        self.assertEqual(run.play(wait=False), "escalated")
        [answer] = self.store.kinds("answer")
        self.assertEqual((answer["data"]["note"], answer["data"]["by"]), ("erases accounts", "product"))
        self.assertEqual(self.escalations()[-1]["cause"], "gate.merge")

    def test_c2_the_reason_of_a_held_gate_is_in_its_escalation(self):
        """@product-decides-by-trust-C2"""
        state = self.state(context={"gate_reasons": {"merge": ". Cannot be undone: erase the accounts"}})
        self.sessions.script("developer", [{"result": "done"}])
        self.run_of(self.gated(), state, gates={"merge": "ask"}).play(wait=False)
        self.assertEqual(self.escalations()[0]["context"],
                         "decision needed at gate merge: approve or revise. Cannot be undone: erase the accounts")

    def test_c1_under_full_product_answers_and_nothing_leaves_the_run(self):
        """@product-decides-by-trust-C1"""
        self.assertEqual(self._relayed({}), "done")
        self.assertEqual((self.mail.answers, self.escalations()), ([("q1", "0 €")], []))

    def test_c1_under_review_only_the_merge_waits_for_the_director(self):
        """@product-decides-by-trust-C1"""
        self.assertEqual(self._relayed({}, merge="ask"), "escalated")
        self.assertEqual(self.mail.answers, [("q1", "0 €")])
        self.assertEqual([e["cause"] for e in self.escalations()], ["gate.merge"])


class TestPendingQuestion(EngineCase):
    """#56: the developer asks again then reports `blocked` before the product's answer, which is thrown away."""

    def _developer_asks_again_then_blocks(self):
        ask = {"question": "C3 cannot pass?", "to": "product", "ask_id": "q1"}
        self.sessions.script("developer", [ask])
        self.sessions.script("product", [{"silent": True}, {"silent": True}])
        run = self.run_of(quick())
        run.play(wait=False)
        unit = self.mail.messages_to("run:r1", "question")[0].body["unit"]
        self.mail.send("run:r1", "question", {**ask, "question": "asking again", "unit": unit}, "w1")
        self.mail.send("run:r1", "report", {"result": "blocked", "summary": "two asks unanswered", "unit": unit}, "w1")
        status = run.play(wait=False)
        return run, unit, status

    def test_asking_again_does_not_launch_a_second_product_worker(self):
        self._developer_asks_again_then_blocks()
        self.assertEqual([s["role"] for s in self.sessions.started].count("product"), 1)

    def test_a_blocked_during_a_pending_question_does_not_escalate(self):
        _, _, status = self._developer_asks_again_then_blocks()
        self.assertNotIn("code.blocked", [e["cause"] for e in self.escalations()])
        self.assertNotEqual(status, "escalated")

    def test_the_late_answer_of_the_product_reaches_the_developer(self):
        run, unit, _ = self._developer_asks_again_then_blocks()
        product = next(s["worker"] for s in self.sessions.started if s["role"] == "product")
        self.mail.send("run:r1", "report", {"result": "done", "summary": "restate C3", "unit": unit + ":relay"}, product)
        run.play(wait=False)
        self.assertIn("restate C3", [answer for _, answer in self.mail.answers])


class TestSecondQuestion(EngineCase):
    def _during_a_relay(self, question: str, to: str):
        self.sessions.script("developer", [{"question": "C3?", "to": "product", "ask_id": "q1"}])
        self.sessions.script("product", [{"silent": True}])
        run = self.run_of(quick())
        run.play(wait=False)
        unit = self.mail.messages_to("run:r1", "question")[0].body["unit"]
        self.mail.send("run:r1", "question", {"question": question, "to": to, "ask_id": "q2", "unit": unit}, "w1")
        run.play(wait=False)
        self.assertEqual(len(self.sessions.started), 2)

    def test_the_same_question_asked_again_stays_unanswered(self):
        self._during_a_relay("C3?", "product")
        self.assertEqual(self.mail.answers, [])

    def test_another_question_stays_unanswered_too(self):
        self._during_a_relay("other tech?", "architect")
        self.assertEqual(self.mail.answers, [])
        self.assertEqual([e["data"]["ask_id"] for e in self.store.kinds("question")], ["q1", "q2"])


class TestSilentRelay(EngineCase):
    def test_a_mute_relay_is_reasked_then_escalates_with_the_held_blocked(self):
        now = [0.0]
        self.sessions.script("developer", [{"question": "C3?", "to": "product", "ask_id": "q1"}])
        self.sessions.script("product", [{"silent": True}])
        run = self.run_of(quick())
        run.clock = lambda: now[0]
        run.play(wait=False)
        unit = self.mail.messages_to("run:r1", "question")[0].body["unit"]
        self.mail.send("run:r1", "report", {"result": "blocked", "summary": "no answer", "unit": unit}, "w1")
        run.play(wait=False)
        self.assertGreater(run._next_deadline(), 0)
        for _ in range(3):
            now[0] += 3600
            status = run.play(wait=False)
        self.assertEqual(status, "escalated")
        escalation = self.escalations()[0]
        self.assertEqual(escalation["cause"], "worker.dead")
        self.assertIn(self.sessions.started[1]["worker"], escalation["context"])
        self.assertIn("no answer", escalation["context"])


class TestAnswerWithoutRelay(EngineCase):
    """#58: the answer of a relay arrives while the unit expects none (or expects another)."""

    def _answers(self, to: str, sender: str):
        self.sessions.script("developer", [{"question": "C3?", "to": to, "ask_id": "q1"}])
        self.sessions.script("product", [{"silent": True}])
        run = self.run_of(quick())
        run.play(wait=False)
        unit = self.mail.messages_to("run:r1", "question")[0].body["unit"]
        self.mail.send("run:r1", "report", {"result": "done", "summary": "stale", "unit": unit + ":relay"}, sender)
        return run.play(wait=False)

    def _late_answers(self):
        return [e["data"]["answer"] for e in self.store.events("r1", "answer") if e["data"].get("late")]

    def _asks_again(self, to: str, sender: str):
        """A relay worker nobody waits for asks a question in turn."""
        self.sessions.script("developer", [{"question": "C3?", "to": to, "ask_id": "q1"}])
        self.sessions.script("product", [{"silent": True}])
        run = self.run_of(quick())
        run.play(wait=False)
        unit = self.mail.messages_to("run:r1", "question")[0].body["unit"]
        body = {"to": "owner", "question": "stale?", "ask_id": "q2", "unit": unit + ":relay"}
        self.mail.send("run:r1", "question", body, sender)
        return run.play(wait=False)

    def _ignored(self):
        return [e["data"]["ignored"] for e in self.store.events("r1", "fact") if "ignored" in e["data"]]

    def test_without_a_pending_relay_the_question_of_a_relay_is_ignored(self):
        status = self._asks_again("owner", "w9")
        self.assertNotIn(status, ("failed", "done"))
        self.assertEqual(self._ignored(), ["question"])
        self.assertEqual([e["data"]["question"] for e in self.store.events("r1", "question")], ["C3?"])

    def test_the_question_of_another_worker_than_the_expected_relay_is_ignored(self):
        self._asks_again("product", "old")
        self.assertEqual(self._ignored(), ["question"])
        self.assertEqual([e["data"]["question"] for e in self.store.events("r1", "question")], ["C3?"])

    def test_without_a_pending_relay_the_run_goes_on_and_journals_the_late_answer(self):
        status = self._answers("owner", "w9")
        self.assertNotIn(status, ("failed", "done"))
        self.assertEqual(self._late_answers(), ["stale"])
        self.assertEqual(self.mail.answers, [])

    def test_the_answer_of_another_worker_is_not_the_one_of_the_expected_relay(self):
        self._answers("product", "old")
        self.assertEqual(self._late_answers(), ["stale"])
        self.assertEqual(self.mail.answers, [])

    def test_an_unknown_sender_is_taken_for_the_expected_relay(self):
        self._answers("product", "worker:unknown")
        self.assertEqual([answer for _, answer in self.mail.answers], ["stale"])


class TestLateAnswer(EngineCase):
    def test_an_answer_arriving_after_its_node_is_kept_in_the_journal_and_leaves_the_escalation_as_it_is(self):
        self.sessions.script("developer", [{"question": "C3?", "to": "product", "ask_id": "q1"}])
        self.sessions.script("product", [{"silent": True}])
        wf = workflow("code", node("code", "role", "developer", {"done": "escalate"}))
        run = self.run_of(wf)
        run.play(wait=False)
        unit = self.mail.messages_to("run:r1", "question")[0].body["unit"]
        self.mail.send("run:r1", "report", {"result": "done", "unit": unit}, "w1")  # the node finishes and escalates
        self.assertEqual(run.play(wait=False), "escalated")
        self.mail.send("run:r1", "report", {"result": "done", "summary": "restate C3", "unit": unit + ":relay"}, "w2")
        run.play(wait=False)
        [late] = self.store.kinds("answer")
        self.assertEqual((late["data"]["answer"], late["data"]["by"], late["data"]["late"]), ("restate C3", "w2", True))
        self.assertEqual(run.state.waiting["escalation"], {"cause": "code.done", "ask_id": None})


class TestUndeliverableAnswerRemedy(EngineCase):
    def test_an_answer_without_a_reply_does_not_kill_the_run_and_is_not_replayed(self):
        """#14: a remedy without an answer must come back to the owner, acknowledged, instead of killing the run."""
        self.sessions.script("developer", [{"question": "monolith or split?", "to": "owner", "ask_id": "q9"},
                                       {"result": "done"}])
        run = self.run_of(quick())
        self.assertEqual(run.play(wait=False), "escalated")
        self.say("remedy", {"remedy": "answer", "instruction": "monolith"})
        self.assertEqual(run.play(wait=False), "escalated")
        self.assertFalse(self.mail.has_unread("run:r1"))  # acknowledged: a resume does not replay it
        self.assertEqual(len(self.escalations()), 2)  # sent back to the owner


class TestResume(EngineCase):
    def test_resume_without_replaying_an_action_already_done(self):
        state = self.state(node="merge", passes={"merge": 1})
        self.store.append("r1", "action_done", "merge", {"key": "r1:merge:1", "result": "ok", "data": {}})
        self.assertEqual(self.run_of(quick(), state).play(), "done")
        self.assertEqual(self.calls, [])

    def test_resume_after_a_restart_during_a_worker(self):
        self.sessions.script("developer", [{"silent": True}])
        self.assertEqual(self.run_of(quick()).play(wait=False), "waiting")
        reloaded = RunState(**self.store.load_run("r1"))
        self.say("report", {"result": "done", "unit": "r1:code:1"}, sender="w1")
        self.assertEqual(self.run_of(quick(), reloaded).play(), "done")
        self.assertEqual(len(self.sessions.started), 1)

    def _resumed(self):
        """Another process takes the run up: a new `Run` on its saved state, the same mail."""
        return self.run_of(quick(), RunState(**self.store.load_run("r1")))

    def test_a_run_resumed_during_a_relay_answers_the_asker(self):
        self.sessions.script("developer", [{"question": "which lib?", "to": "architect", "ask_id": "a1"},
                                       {"result": "done"}])
        self.sessions.script("architect", [{"silent": True}])
        self.assertEqual(self.run_of(quick()).play(wait=False), "waiting")
        resumed = self._resumed()
        self.assertEqual(resumed.play(wait=False), "waiting")
        self.assertEqual((self.mail.answers, len(self.sessions.started)), ([], 2))  # still pending, not asked twice
        relay = resumed.state.waiting["units"][0]["relay"]
        self.say("report", {"result": "done", "summary": "use sqlite", "unit": "r1:code:1:relay"}, relay["worker"])
        self.assertEqual(resumed.play(), "done")
        self.assertEqual(self.mail.answers, [("a1", "use sqlite")])

    def test_a_question_unread_when_the_run_stops_is_relayed_by_the_resumed_run(self):
        self.sessions.script("developer", [{"silent": True}])
        self.sessions.script("architect", [{"result": "done", "summary": "use sqlite"}])
        self.run_of(quick()).play(wait=False)
        self.say("question", {"question": "which lib?", "to": "architect", "ask_id": "a1", "unit": "r1:code:1"}, "w1")
        self._resumed().play(wait=False)
        self.assertEqual([s["role"] for s in self.sessions.started], ["developer", "architect"])
        self.assertEqual(self.mail.answers, [("a1", "use sqlite")])

    def test_an_already_seen_message_is_ignored(self):
        self.sessions.script("developer", [{"silent": True}])
        run = self.run_of(quick())
        run.play(wait=False)
        self.say("report", {"result": "done", "unit": "r1:code:1"}, sender="w1")
        self.store.record_message(self.mail.sent[-1].id, "r1")
        self.assertEqual(run.play(wait=False), "waiting")
        self.assertFalse(self.mail.has_unread("run:r1"))  # acknowledged all the same

    def test_a_message_is_acknowledged_after_being_applied(self):
        self.sessions.script("developer", [{"result": "done"}])
        self.run_of(quick()).play()
        self.assertFalse(self.mail.has_unread("run:r1"))
        self.assertEqual(len(self.store.messages), 1)


class TestComposition(EngineCase):
    def test_parallel_combines_the_results(self):
        wf = workflow("both", node("both", "parallel", ["plan", "check"], {"ok": "done", "rejected": "escalate"}),
                      node("plan", "role", "architect"), node("check", "role", "reviewer"))
        self.sessions.script("architect", [{"result": "agreed"}])
        self.sessions.script("reviewer", [{"result": "approved"}])
        self.assertEqual(self.run_of(wf).play(), "done")
        self.assertEqual(len(self.sessions.started), 2)

    def test_parallel_returns_the_first_failure_in_order(self):
        wf = workflow("both", node("both", "parallel", ["plan", "check"], {"ok": "done", "rejected": "park"}),
                      node("plan", "role", "architect"), node("check", "role", "reviewer"))
        self.sessions.script("architect", [{"result": "agreed"}])
        self.sessions.script("reviewer", [{"result": "rejected"}])
        self.assertEqual(self.run_of(wf).play(), "parked")

    def test_for_each_repos_one_turn_per_repo(self):
        self.two_repos()
        wf = workflow("go", node("go", "action", "x", {"ok": "done"}, for_each="repos"))
        self.assertEqual(self.run_of(wf).play(), "done")
        self.assertEqual(self.calls, [("x", "api"), ("x", "web")])

    def test_for_each_repos_with_a_role(self):
        self.two_repos()
        wf = workflow("go", node("go", "role", "developer", {"done": "done"}, for_each="repos"))
        self.sessions.script("developer", [{"result": "done"}, {"result": "done"}])
        self.assertEqual(self.run_of(wf).play(), "done")
        self.assertEqual([s["cwd"] for s in self.sessions.started], ["/r/api", "/r/web"])

    def test_remedy_retry_with_repo_only_replays_that_repo(self):
        self.two_repos()
        self.outcomes["x"] = ["ok", "wrong"]
        wf = workflow("go", node("go", "action", "x", {"ok": "done"}, for_each="repos"))
        run = self.run_of(wf)
        self.assertEqual(run.play(wait=False), "escalated")
        self.say("remedy", {"remedy": "retry", "repo": "web"})
        self.assertEqual(run.play(wait=False), "done")
        self.assertEqual(self.calls, [("x", "api"), ("x", "web"), ("x", "web")])
        self.assertEqual(self.state_.context["focus"], [])  # the successful node returns every repo

    def test_repos_in_play_missing_from_the_config_escalate_instead_of_returning_ok(self):
        # the defect of #44: a run resumed outside its project folder skipped its for_each nodes
        wf = workflow("go", node("go", "action", "x", {"ok": "done"}, for_each="repos"))
        run = self.run_of(wf, self.state(context={"in_play": ["api", "web"]}))
        self.assertEqual(run.play(wait=False), "escalated")
        self.assertEqual(self.calls, [])
        self.assertEqual(self.escalations()[0]["cause"], "repos.unknown")

    def test_a_run_launched_under_the_folder_name_still_plays(self):
        # #36: after the version upgrade, the only repo carries the GitHub name; the run keeps its key
        self.config["repos"] = [{"name": "app", "path": "/clones/my-project"}]
        wf = workflow("go", node("go", "action", "x", {"ok": "done"}, for_each="repos"))
        state = self.state(context={"in_play": ["my-project"]})
        self.assertEqual(self.run_of(wf, state).play(), "done")
        self.assertEqual(self.calls, [("x", "my-project")])

    def test_a_single_default_repo(self):
        wf = workflow("go", node("go", "action", "x", {"ok": "done"}, for_each="repos"))
        self.run_of(wf).play()
        self.assertEqual(len(self.calls), 1)


class TestUnitKey(EngineCase):
    """A worker's report is found by the unit key of its prompt, not by its identity."""

    def test_the_prompt_carries_the_unit_key(self):
        self.sessions.script("developer", [{"result": "done"}])
        self.run_of(quick()).play()
        self.assertIn("--unit r1:code:1 ", self.sessions.started[0]["prompt"])

    def test_two_parallel_branches_matched_by_unit_despite_unknown_senders(self):
        wf = workflow("both", node("both", "parallel", ["plan", "check"], {"ok": "done", "rejected": "park"}),
                      node("plan", "role", "architect"), node("check", "role", "reviewer"))
        self.sessions.script("architect", [{"silent": True}])
        self.sessions.script("reviewer", [{"silent": True}])
        run = self.run_of(wf)
        self.assertEqual(run.play(wait=False), "waiting")
        self.say("report", {"result": "rejected", "unit": "r1:check:1"}, sender="worker:unknown")
        self.say("report", {"result": "agreed", "unit": "r1:plan:1"}, sender="worker:unknown")
        self.assertEqual(run.play(wait=False), "parked")
        self.assertEqual(self.state_.context["reports"]["plan"]["result"], "agreed")

    def test_for_each_each_repo_has_its_key(self):
        self.two_repos()
        wf = workflow("go", node("go", "role", "developer", {"done": "done"}, for_each="repos"))
        self.sessions.script("developer", [{"result": "done"}, {"result": "done"}])
        self.run_of(wf).play()
        self.assertIn("--unit r1:go:1:api ", self.sessions.started[0]["prompt"])
        self.assertIn("--unit r1:go:1:web ", self.sessions.started[1]["prompt"])

    def test_the_journal_says_on_which_repo_each_worker_works(self):
        self.two_repos()
        wf = workflow("go", node("go", "role", "developer", {"done": "done"}, for_each="repos"))
        self.sessions.script("developer", [{"result": "done"}, {"result": "done"}])
        self.run_of(wf).play()
        self.assertEqual([e["data"]["repo"] for e in self.store.kinds("worker_started")], ["api", "web"])
        self.assertEqual([e["data"]["repo"] for e in self.store.kinds("worker_report")], ["api", "web"])

    def test_a_report_of_a_previous_pass_is_ignored(self):
        self.sessions.script("developer", [{"silent": True}])
        run = self.run_of(quick())
        run.play(wait=False)
        self.say("report", {"result": "done", "unit": "r1:code:0"}, sender="w1")
        self.assertEqual(run.play(wait=False), "waiting")
        self.assertEqual(self.store.kinds("fact")[-1]["data"]["ignored"], "report")

    def test_without_a_key_the_sender_is_not_a_fallback(self):
        self.sessions.script("developer", [{"silent": True}])
        run = self.run_of(quick())
        run.play(wait=False)
        self.say("report", {"result": "done"}, sender="w1")
        self.assertEqual(run.play(wait=False), "waiting")
        self.assertEqual(self.store.kinds("fact")[-1]["data"]["ignored"], "report")
        self.say("report", {"result": "done", "unit": "r1:code:1"}, sender="w1")
        self.assertEqual(run.play(), "done")


class TestRemedies(EngineCase):
    def escalated_run(self):
        self.outcomes["proof"] = ["red", "red", "red"]
        self.sessions.script("developer", [{"result": "done"}] * 4)
        run = self.run_of(quick())
        run.play(wait=False)
        return run

    def test_remedy_send_back(self):
        run = self.escalated_run()
        self.say("remedy", {"remedy": "send_back", "node": "code", "instruction": "fix the flaky test"})
        self.outcomes["proof"] = ["ok"]
        self.assertEqual(run.play(), "done")
        self.assertIn("fix the flaky test", self.sessions.started[-1]["prompt"])

    def test_remedy_park(self):
        run = self.escalated_run()
        self.say("remedy", {"remedy": "park"})
        self.assertEqual(run.play(), "parked")

    def test_remedy_retry_replays_the_action_with_a_new_pass(self):
        run = self.escalated_run()
        self.outcomes["proof"] = ["ok"]
        self.say("remedy", {"remedy": "retry"})
        self.assertEqual(run.play(), "done")

    def test_a_remedy_retry_to_another_node_is_not_silently_replayed(self):
        """#23: a `retry` naming another node is refused (journaled, the escalation goes again), not played on the
        current node with its instruction lost."""
        run = self.escalated_run()
        self.outcomes["proof"] = ["ok"]
        self.say("remedy", {"remedy": "retry", "node": "code", "instruction": "rebase"})
        self.assertEqual(run.play(wait=False), "escalated")
        self.assertIn("send_back", self.store.kinds("remedy")[-1]["data"]["ignored"])

    def test_remedy_override_marks_the_context(self):
        run = self.escalated_run()
        self.outcomes["proof"] = ["ok"]
        self.say("remedy", {"remedy": "override"})
        run.play()
        self.assertTrue(self.state_.context["overrides"]["proof"])

    def test_remedy_rerun_ci(self):
        self.state_ = None
        state = self.state(node="merge", passes={"merge": 1}, context={"repos": {PROJECT: {"pr": 3}}})
        self.outcomes["merge"] = ["red", "ok"]
        run = self.run_of(quick(), state)
        self.assertEqual(run.play(wait=False), "escalated")
        self.host.open_pull_request(PROJECT, "b", "t", "b")
        self.say("remedy", {"remedy": "rerun_ci"})
        self.assertEqual(run.play(), "done")
        self.assertIn(("rerun_ci", PROJECT, 3), self.host.calls)

    def test_remedy_consult_makes_another_role_answer(self):
        self.sessions.script("developer", [{"result": "blocked"}, {"result": "done"}])
        self.sessions.script("architect", [{"result": "done", "summary": "use a queue"}])
        run = self.run_of(quick())
        run.play(wait=False)
        self.say("remedy", {"remedy": "consult", "role": "architect", "instruction": "how to cut it?"})
        self.assertEqual(run.play(), "done")
        self.assertIn("use a queue", self.sessions.started[-1]["prompt"])

    def test_decided_alone_is_journaled_and_put_on_the_issue(self):
        run = self.run_of(self.gate_only(), mode="assisted")
        run.play(wait=False)
        self.say("remedy", {"remedy": "approve", "decided_alone": True})
        self.assertEqual(run.play(), "done")
        self.assertEqual(len(self.store.kinds("decided_alone")), 1)
        self.assertIn("decided-alone", self.host.issues[(PROJECT, 7)].labels)

    def test_an_unknown_remedy_is_ignored(self):
        run = self.run_of(self.gate_only(), mode="assisted")
        run.play(wait=False)
        self.say("remedy", {"remedy": "dance"})
        self.assertEqual(run.play(wait=False), "escalated")

    def gate_only(self):
        return workflow("g", node("g", "gate", "ready", {"approve": "done", "revise": "park"}))


class TestSilence(EngineCase):
    def test_silent_worker_reask_resume_then_worker_dead(self):
        self.sessions.script("developer", [{"silent": True}])
        run = self.run_of(quick())
        self.assertEqual(run.play(wait=False), "waiting")
        self.clock.now += 20 * 60 - 1
        run.play(wait=False)
        self.assertEqual(self.sessions.nudges, [])  # not past the delay yet
        for expected in (1, 2):
            self.clock.now += 20 * 60 + 1
            self.assertEqual(run.play(wait=False), "waiting")
            self.assertEqual(len(self.sessions.nudges), expected)
        self.clock.now += 20 * 60 + 1
        self.assertEqual(run.play(wait=False), "escalated")
        self.assertEqual(self.escalations()[0]["cause"], "worker.dead")

    def test_a_progress_note_postpones_the_reask(self):
        self.sessions.script("developer", [{"silent": True}])
        run = self.run_of(quick())
        run.play(wait=False)
        self.clock.now += 20 * 60 - 1
        self.say("fact", {"fact": "worker.progress", "text": "starting Docker", "unit": "r1:code:1"}, sender="w1")
        run.play(wait=False)
        self.clock.now += 20 * 60 - 1
        self.assertEqual(run.play(wait=False), "waiting")
        self.assertEqual(self.sessions.nudges, [])
        self.assertEqual(self.store.kinds("fact")[-1]["data"]["text"], "starting Docker")

    def test_a_wait_bounded_by_the_silence_delay(self):
        self.sessions.script("developer", [{"silent": True}, {"result": "done"}])
        self.mail.on_timeout = lambda: setattr(self.clock, "now", self.clock.now + 20 * 60 + 5)
        run = self.run_of(quick())
        run.play(wait=False)
        self.sessions.script("developer", [])
        self.clock.now += 20 * 60 + 1
        run.play(wait=False)
        self.assertEqual(len(self.sessions.nudges), 1)

    def test_remedy_reask_after_worker_dead(self):
        self.sessions.script("developer", [{"silent": True}])
        run = self.run_of(quick())
        run.play(wait=False)
        for _ in range(3):
            self.clock.now += 20 * 60 + 1
            run.play(wait=False)
        self.say("remedy", {"remedy": "reask"})
        self.assertEqual(run.play(wait=False), "waiting")
        self.assertEqual(len(self.sessions.nudges), 3)


if __name__ == "__main__":
    unittest.main()


class SessionsThatAsk(FakeSessions):
    """A worker stops on a question at its start, as long as the folder is not trusted."""

    QUESTION = "claude asks « Trust this repository? » in /r/app: let it trust the repository once"
    asking = True

    def start_worker(self, *worker):
        if self.asking:
            raise SessionsUnavailable(self.QUESTION)
        return super().start_worker(*worker)


class TestBlockedWorker(EngineCase):
    def setUp(self):
        super().setUp()
        self.sessions = SessionsThatAsk(self.mail)

    def test_c5_a_worker_that_waits_on_a_question_at_its_start_escalates_and_names_it(self):
        run = self.run_of(quick())
        self.assertEqual(run.play(wait=False), "escalated")
        [escalation] = self.escalations()
        self.assertEqual((escalation["cause"], escalation["node"]), ("worker.blocked", "code"))
        self.assertIn(SessionsThatAsk.QUESTION, escalation["context"])
        self.assertEqual(self.store.kinds("run_finished"), [])

    def test_c5_retry_starts_the_worker_again_with_the_instruction_it_never_received(self):
        run = self.run_of(quick(), self.state(context={"instructions": {"code": "Keep the old API."}}))
        run.play(wait=False)
        self.sessions.asking = False
        self.sessions.script("developer", [{"result": "done", "summary": "coded"}])
        self.say("remedy", {"remedy": "retry"})
        self.assertEqual(run.play(), "done")
        [started] = self.sessions.started
        self.assertIn("Keep the old API.", started["prompt"])
        self.assertEqual(self.state_.context["instructions"], {})

    def test_the_other_branch_of_a_parallel_goes_on_while_the_run_is_escalated(self):
        start = self.sessions.start_worker
        self.sessions.start_worker = lambda run, role, *rest: (
            FakeSessions.start_worker(self.sessions, run, role, *rest) if role == "architect" else start(run, role, *rest))
        wf = workflow("both", node("both", "parallel", ["plan", "code"], {"ok": "done"}),
                      node("plan", "role", "architect"), node("code", "role", "developer"))
        self.assertEqual(self.run_of(wf).play(wait=False), "escalated")
        self.assertEqual([worker["role"] for worker in self.sessions.started], ["architect"])
        self.assertEqual(self.escalations()[0]["cause"], "worker.blocked")


class TestRunDone(EngineCase):
    def _done(self):
        return [m for m in self.mail.sent if m.kind == "fact" and m.body["fact"] == "run.done"]

    def test_a_finishing_run_sends_run_done_with_what_it_published(self):
        self.sessions.script("developer", [{"result": "done"}])
        state = self.state()
        state.context["published"] = {"a": 11, "b": 12}
        self.run_of(quick(), state).play()
        (done,) = self._done()
        self.assertEqual(done.to, "first-mate")
        self.assertEqual(done.body["detail"], {"run": "r1", "workflow": "test", "family": "building",
                                               "status": "done", "project": PROJECT, "issue": 7,
                                               "published": {"a": 11, "b": 12}})

    def test_a_parked_run_also_sends_run_done(self):
        wf = workflow("plan", node("plan", "gate", "plan", {"approve": "done"}))
        self.run_of(wf, gates={"plan": "park"}).play()
        self.assertEqual(self._done()[0].body["detail"]["status"], "parked")

    def test_a_failing_send_does_not_change_the_outcome_of_the_run(self):
        self.mail = ClosedBox()
        self.sessions = FakeSessions(self.mail)
        self.sessions.script("developer", [{"result": "done"}])
        self.assertEqual(self.run_of(quick()).play(), "done")
        event = self.store.kinds("run_done_undelivered")[0]["data"]
        self.assertTrue(event["undelivered"])
        self.assertIn("disk full", event["error"])


class TestReportData(EngineCase):
    """The journal keeps the `data` of a report: the rules the reviewer says are broken (ADR 0002, decision 6)."""

    def review_events(self, *reports):
        self.sessions.script("reviewer", list(reports))
        wf = workflow("check", node("check", "role", "reviewer", {"approved": "done", "rejected": ("check", 1)}))
        self.assertEqual(self.run_of(wf).play(), "done")
        return [event["data"] for event in self.store.kinds("worker_report")]

    def test_c3_the_report_of_a_rejection_keeps_the_broken_rules_of_that_turn(self):
        rejected, approved = self.review_events(
            {"result": "rejected", "data": {"rules_broken": ["R-red-test"]}}, {"result": "approved"})
        self.assertEqual(["R-red-test"], rejected["rules_broken"])
        self.assertEqual("rejected", rejected["result"])
        self.assertNotIn("rules_broken", approved)

    def test_a_report_without_data_has_no_broken_rule(self):
        [approved] = self.review_events({"result": "approved"})
        self.assertNotIn("rules_broken", approved)


class TestCommentedReport(EngineCase):
    """#40: `comment_report` comments the report of the node that just finished, not an older one."""

    def test_after_a_send_back_to_propose_report_proposal_comments_the_new_proposal(self):
        from runwright import actions
        self.actions["comment_report"] = actions.comment_report
        wf = workflow(
            "propose",
            node("propose", "role", "architect", {"done": "report_proposal", "blocked": "escalate"}),
            node("report_proposal", "action", "comment_report", {"ok": "validate"}),
            node("validate", "role", "reviewer", {"approved": "done", "rejected": ("propose", 1)}),
        )
        self.sessions.script("architect", [{"result": "done", "summary": "proposal 1"},
                                       {"result": "done", "summary": "proposal 2"}])
        self.sessions.script("reviewer", [{"result": "rejected", "summary": "old verdict"},
                                      {"result": "approved", "summary": "ok"}])
        self.assertEqual(self.run_of(wf).play(), "done")
        posted = [body for _, number, body in self.host.comments if number == 7]
        self.assertEqual(posted, ["**done** — proposal 1", "**done** — proposal 2"])
