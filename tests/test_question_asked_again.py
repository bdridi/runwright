"""The same question asked again (ADR 0010, decision 4, amended 2026-12-22): the real mail with the real run.

A worker runs the same `runwright ask` again as long as it has no answer. A run that dropped the question (parked then
resumed, `reask` or `resume` instead of an answer) must get it again; a run that still holds it does nothing new.
"""

import tempfile
from pathlib import Path

from runwright.adapters.fake_sessions import FakeSessions
from runwright.adapters.sqlite_mail import SqliteMail
from runwright.engine import RunState
from tests.test_engine import EngineCase, node, quick, workflow

CODE = "r1:code:1"


class AskAgainCase(EngineCase):
    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.mail = SqliteMail(Path(folder.name) / "mail.db", ask_timeout=0.01)
        self.sessions = FakeSessions(self.mail)
        self.asked = 0

    def ask(self, to="owner", unit=CODE, question="which lib?"):
        """One `runwright ask` of a worker: a new ask_id each time (a1, a2...), the same words."""
        self.asked += 1
        return self.mail.ask("run:r1", {"ask_id": f"a{self.asked}", "to": to, "question": question, "unit": unit},
                             "worker:unknown")

    def escalations(self):
        return [m.body for m in self.mail.check("first-mate") if m.kind == "escalation"]

    def remedy(self, run, **body):
        self.say("remedy", body)
        return run.play(wait=False)

    def started_run(self, wf=None):
        run = self.run_of(wf or quick())
        run.play(wait=False)
        return run

    def roles_started(self):
        return [worker["role"] for worker in self.sessions.started]

    def answered(self):
        return [event["data"]["ask_id"] for event in self.store.kinds("answer")]


class DroppedQuestionTest(AskAgainCase):
    def parked_then_resumed(self, run):
        self.assertEqual(self.remedy(run, remedy="park"), "parked")
        state = RunState(**self.store.load_run("r1"))
        state.status = "running"
        resumed = self.run_of(quick(), state)
        resumed.play(wait=False)
        return resumed

    def test_a_question_to_the_owner_asked_again_after_a_park_and_a_resume_is_answered(self):
        run = self.started_run()
        self.ask()
        self.assertEqual(run.play(wait=False), "escalated")
        run = self.parked_then_resumed(run)

        self.assertIsNone(self.ask())
        self.assertEqual(run.play(wait=False), "escalated")
        self.remedy(run, remedy="answer", answer="sqlite")

        self.assertEqual(self.ask(), "sqlite")
        self.assertEqual(self.answered(), ["a1"])

    def test_a_question_to_a_role_asked_again_after_a_park_and_a_resume_is_answered(self):
        self.sessions.script("architect", [{"silent": True}, {"result": "done", "summary": "sqlite"}])
        run = self.started_run()
        self.ask(to="architect")
        run.play(wait=False)
        run = self.parked_then_resumed(run)

        self.assertIsNone(self.ask(to="architect"))
        run.play(wait=False)

        self.assertEqual(self.ask(to="architect"), "sqlite")
        self.assertEqual(self.answered(), ["a1"])

    def test_a_question_asked_again_after_a_reask_reaches_the_owner_and_its_answer_the_worker(self):
        for remedy in ("reask", "resume"):
            with self.subTest(remedy=remedy):
                self.setUp()
                run = self.started_run()
                self.ask()
                run.play(wait=False)
                self.assertEqual(self.remedy(run, remedy=remedy), "waiting")

                self.ask()
                self.assertEqual(run.play(wait=False), "escalated")
                self.remedy(run, remedy="answer", answer="sqlite")

                self.assertEqual(self.ask(), "sqlite")
                self.assertEqual(self.answered(), ["a1"])


class HeldQuestionTest(AskAgainCase):
    def test_a_question_to_the_owner_asked_again_does_not_escalate_twice(self):
        run = self.started_run()
        for _ in range(3):
            self.clock.now += 540
            self.ask()
            self.assertEqual(run.play(wait=False), "escalated")

        self.assertEqual([body["cause"] for body in self.escalations()], ["question"])
        self.assertEqual(run.state.waiting["units"][0]["active_at"], self.clock.now)  # the asker is not silent

    def test_a_question_to_a_role_asked_again_starts_no_second_worker(self):
        self.sessions.script("architect", [{"silent": True}])
        run = self.started_run()
        for _ in range(3):
            self.ask(to="architect")
            self.assertEqual(run.play(wait=False), "waiting")

        self.assertEqual(self.roles_started(), ["developer", "architect"])

    def test_the_question_of_a_relay_worker_to_the_owner_does_not_escalate_twice(self):
        self.sessions.script("architect", [{"silent": True}])
        run = self.started_run()
        self.ask(to="architect")
        run.play(wait=False)
        for _ in range(3):
            self.ask(unit=CODE + ":relay", question="which budget?")
            self.assertEqual(run.play(wait=False), "escalated")

        self.assertEqual(len(self.escalations()), 1)

    def test_the_question_of_a_consulted_role_does_not_escalate_twice(self):
        run = self.started_run()
        self.ask()
        run.play(wait=False)
        self.remedy(run, remedy="consult", role="product", instruction="settle it")
        for _ in range(3):
            self.ask(unit=CODE + ":consult", question="which budget?")
            self.assertEqual(run.play(wait=False), "escalated")

        self.assertEqual(["developer asks owner: which lib?", "product asks owner: which budget?"],
                         [body["context"] for body in self.escalations()])

    def test_a_question_over_the_cap_of_rounds_does_not_escalate_twice(self):
        self.config["max_exchange_rounds"] = 0
        run = self.started_run()
        for _ in range(3):
            self.ask(to="architect")
            self.assertEqual(run.play(wait=False), "escalated")

        self.assertEqual([body["cause"] for body in self.escalations()], ["code.loop"])

    def test_a_question_asked_again_while_the_run_was_down_is_not_taken_up_once_answered(self):
        """The run comes back to a mailbox that holds the answer, then the question sent again."""
        self.sessions.script("architect", [{"silent": True}])
        run = self.started_run()
        self.ask(to="architect")
        run.play(wait=False)
        relay = run.state.waiting["units"][0]["relay"]["worker"]
        self.say("report", {"result": "done", "summary": "sqlite", "unit": CODE + ":relay"}, relay)
        self.ask(to="architect")

        run.play(wait=False)

        self.assertEqual(self.roles_started(), ["developer", "architect"])
        self.assertEqual(self.ask(to="architect"), "sqlite")


class SecondQuestionTest(AskAgainCase):
    """A worker asks a second question while its first one is relayed: it waits, and is relayed after the first."""

    FIRST, SECOND = {"to": "architect", "question": "which lib?"}, {"to": "product", "question": "which name?"}

    def asking_both(self):
        self.sessions.script("architect", [{"silent": True}])
        self.sessions.script("product", [{"silent": True}])
        run = self.started_run()
        self.ask(**self.FIRST)
        run.play(wait=False)
        for _ in range(3):
            self.assertIsNone(self.ask(**self.SECOND))
            self.assertEqual(run.play(wait=False), "waiting")
        return run

    def end_relay(self, run, summary):
        relay = run.state.waiting["units"][0]["relay"]["worker"]
        self.say("report", {"result": "done", "summary": summary, "unit": CODE + ":relay"}, relay)
        run.play(wait=False)

    def test_the_second_question_is_relayed_once_the_first_is_answered_and_each_gets_its_answer(self):
        run = self.asking_both()
        self.assertEqual(self.roles_started(), ["developer", "architect"])
        self.end_relay(run, "sqlite")

        self.assertIsNone(self.ask(**self.SECOND))
        run.play(wait=False)
        self.assertEqual(self.roles_started(), ["developer", "architect", "product"])
        self.assertIn("which name?", self.sessions.started[-1]["prompt"])
        self.end_relay(run, "Orchard")

        self.assertEqual(self.ask(**self.FIRST), "sqlite")
        self.assertEqual(self.ask(**self.SECOND), "Orchard")
        self.assertEqual(self.answered(), ["a1", "a2"])

    def test_a_question_that_waits_for_the_relay_counts_as_a_round_only_when_it_is_relayed(self):
        self.config["max_exchange_rounds"] = 2
        run = self.asking_both()
        self.end_relay(run, "sqlite")
        self.ask(**self.SECOND)
        self.assertEqual(run.play(wait=False), "waiting")
        self.assertEqual(run.state.waiting["units"][0]["rounds"], 2)
        self.end_relay(run, "Orchard")

        self.ask(to="architect", question="one more?")
        self.assertEqual(run.play(wait=False), "escalated")
        self.assertEqual([body["cause"] for body in self.escalations()], ["code.loop"])


class DuringAConsultTest(AskAgainCase):
    """The owner answers a question with a `consult`: the run deals with it, its asker asks it again meanwhile."""

    CONSULT = CODE + ":consult"

    def consulting(self, asker=CODE, question="which lib?"):
        run = self.started_run()
        if asker != CODE:  # the asker is the relay of the developer's question
            self.ask(to="architect", question="which design?")
            run.play(wait=False)
        self.ask(unit=asker, question=question)
        self.assertEqual(run.play(wait=False), "escalated")
        self.assertEqual(self.remedy(run, remedy="consult", role="product", instruction="settle it"), "waiting")
        return run

    def test_the_question_asked_again_escalates_nothing_while_the_consulted_role_works(self):
        for asker in (CODE, CODE + ":relay"):
            with self.subTest(asker=asker):
                self.setUp()
                run = self.consulting(asker)

                self.ask(unit=asker)

                self.assertEqual(run.play(wait=False), "waiting")
                self.assertEqual(len(self.escalations()), 1)
                self.assertEqual(self.roles_started()[-1], "product")

    def test_the_question_asked_again_does_not_take_the_place_of_the_consulted_role_s_question(self):
        for asker in (CODE, CODE + ":relay"):
            with self.subTest(asker=asker):
                self.setUp()
                run = self.consulting(asker)
                self.ask(unit=self.CONSULT, question="which budget?")
                self.assertEqual(run.play(wait=False), "escalated")

                self.ask(unit=asker)
                run.play(wait=False)
                self.remedy(run, remedy="answer", answer="100 euros")

                self.assertEqual(self.ask(unit=self.CONSULT, question="which budget?"), "100 euros")
                self.assertIsNone(self.ask(unit=asker))

    def test_a_question_to_a_role_starts_no_worker_during_a_consult(self):
        run = self.consulting()

        self.ask(to="architect", question="which design?")

        self.assertEqual(run.play(wait=False), "waiting")
        self.assertEqual(self.roles_started(), ["developer", "product"])

    def test_a_dead_consulted_worker_is_noticed_while_the_asker_keeps_asking(self):
        run = self.consulting()
        for _ in range(10):  # two nudges then the alert, 20 minutes apart; the asker asks every 9 minutes
            self.clock.now += 540
            self.ask()
            run.play(wait=False)

        self.assertEqual([body["cause"] for body in self.escalations()], ["question", "worker.dead"])


class TwoAskersTest(AskAgainCase):
    def test_the_first_of_two_questions_to_the_owner_is_recovered_when_it_is_asked_again(self):
        """Two branches ask the owner: the second escalation replaces the first, and `answer` goes to the second."""
        wf = workflow("both", node("both", "parallel", ["plan", "check"], {"ok": "done"}),
                      node("plan", "role", "architect"), node("check", "role", "reviewer"))
        run = self.started_run(wf)
        plan, check = [unit["key"] for unit in run.state.waiting["units"]]
        self.ask(unit=plan, question="plan?")
        self.ask(unit=check, question="check?")
        run.play(wait=False)
        self.remedy(run, remedy="answer", answer="for check")
        self.assertEqual(self.ask(unit=check, question="check?"), "for check")

        self.assertIsNone(self.ask(unit=plan, question="plan?"))
        self.assertEqual(run.play(wait=False), "escalated")
        self.remedy(run, remedy="answer", answer="for plan")

        self.assertEqual(self.ask(unit=plan, question="plan?"), "for plan")
