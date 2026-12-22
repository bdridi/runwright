"""Reproduction of #237: a `reask` during a consult ends the node with a result the workflow does not route.

In build-168-71af, the reviewer escalates (`review.escalate`, routed to the owner). The first-mate consults the
product, which is still working (its question to the owner was dropped). The first-mate sends `remedy reask`:
`Run._nudge` nudges nobody (the escalation left no unit) and sets the run `running`; the next step combines an empty
list of units into `ok`, a result `review` does not route, and the run escalates `review.ok`, stuck.
"""

import unittest

from tests.test_engine import EngineCase, node, workflow


class TestReaskDuringConsult(EngineCase):

    def _review(self):
        """The `review` node of build.yaml: three results, `escalate` sent to the owner."""
        return workflow(
            "review",
            node("review", "role", "reviewer", {"approved": "done", "rejected": "park", "escalate": "escalate"}),
        )

    def _consulting_the_product(self):
        self.sessions.script("reviewer", [{"result": "escalate", "summary": "the feature and the plan disagree"}])
        self.sessions.script("product", [{"silent": True}])
        run = self.run_of(self._review())
        run.play(wait=False)
        self.say("remedy", {"remedy": "consult", "role": "product", "instruction": "settle the disagreement"})
        run.play(wait=False)
        return run

    def test_a_reask_during_a_consult_leaves_the_node_waiting_for_the_consulted_role(self):
        run = self._consulting_the_product()
        self.say("remedy", {"remedy": "reask", "role": "product"})
        run.play(wait=False)
        self.assertNotIn("ok", [e["data"]["result"] for e in self.store.kinds("node_result")])
        self.assertNotIn("review.ok", [e["cause"] for e in self.escalations()])
        self.assertEqual(self.state_.status, "waiting")

    def test_the_question_of_a_consulted_role_reaches_the_owner(self):
        """Why the first-mate reasked: the product's question was dropped (`ignored question from worker:unknown`),
        since a consult has no unit for its key to designate."""
        self.sessions.script("reviewer", [{"result": "escalate", "summary": "the feature and the plan disagree"}])
        self.sessions.script("product", [{"question": "may a raise be removed?", "to": "owner"}])
        run = self.run_of(self._review())
        run.play(wait=False)
        self.say("remedy", {"remedy": "consult", "role": "product", "instruction": "settle the disagreement"})
        run.play(wait=False)
        self.assertEqual(self.escalations()[-1]["cause"], "question")

    def test_the_answer_to_a_consulted_role_leaves_the_node_waiting_for_it(self):
        self.sessions.script("reviewer", [{"result": "escalate", "summary": "the feature and the plan disagree"}])
        self.sessions.script("product", [{"question": "may a raise be removed?", "to": "owner", "ask_id": "q1"}])
        run = self.run_of(self._review())
        run.play(wait=False)
        self.say("remedy", {"remedy": "consult", "role": "product", "instruction": "settle the disagreement"})
        run.play(wait=False)
        self.say("remedy", {"remedy": "answer", "answer": "no"})
        run.play(wait=False)
        self.assertEqual(self.mail.answers, [("q1", "no")])
        self.assertEqual(self.state_.status, "waiting")
        self.assertNotIn("ok", [e["data"]["result"] for e in self.store.kinds("node_result")])

    def test_a_reask_with_nobody_to_reask_is_refused_and_the_escalation_stays_open(self):
        self.sessions.script("reviewer", [{"result": "escalate", "summary": "the feature and the plan disagree"}])
        run = self.run_of(self._review())
        run.play(wait=False)
        self.say("remedy", {"remedy": "reask", "role": "reviewer"})
        run.play(wait=False)
        self.assertEqual([e["data"]["ignored"] for e in self.store.kinds("remedy") if "ignored" in e["data"]], ["nobody to reask at node review"])
        self.assertEqual([e["cause"] for e in self.escalations()], ["review.escalate", "review.escalate"])
        self.assertNotIn("ok", [e["data"]["result"] for e in self.store.kinds("node_result")])

    def test_an_ignored_question_journals_its_unit_key_and_its_text(self):
        self.sessions.script("reviewer", [{"silent": True}])
        run = self.run_of(self._review())
        run.play(wait=False)
        self.say("question", {"unit": "r1:review:9:stray", "question": "who are you?", "to": "owner"}, "w9")
        run.play(wait=False)
        ignored = [e["data"] for e in self.store.kinds("fact") if e["data"].get("ignored") == "question"]
        self.assertEqual(len(ignored), 1)
        self.assertIn("r1:review:9:stray", ignored[0]["body"])
        self.assertIn("who are you?", ignored[0]["body"])


if __name__ == "__main__":
    unittest.main()
