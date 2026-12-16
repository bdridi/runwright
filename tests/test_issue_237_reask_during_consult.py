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
        self.orch.script("reviewer", [{"result": "escalate", "summary": "the feature and the plan disagree"}])
        self.orch.script("product", [{"silent": True}])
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
        self.orch.script("reviewer", [{"result": "escalate", "summary": "the feature and the plan disagree"}])
        self.orch.script("product", [{"question": "may a raise be removed?", "to": "owner"}])
        run = self.run_of(self._review())
        run.play(wait=False)
        self.say("remedy", {"remedy": "consult", "role": "product", "instruction": "settle the disagreement"})
        run.play(wait=False)
        self.assertEqual(self.escalations()[-1]["cause"], "question")


if __name__ == "__main__":
    unittest.main()
