"""Tests of the choices of a run: the answers to product questions the spec did not give."""

import unittest

from runwright import choices

UNIT = "r1:code:1:relay"
EMPTY_ACCOUNT = {"question": "Does an empty account show 0 € or is it hidden?", "choice": "it shows 0 €",
                 "reason": "a person sees every account", "refused": "hide it", "spec": "specs/features/accounts.md",
                 "by": "product"}
ERASE = {**EMPTY_ACCOUNT, "question": "Are closed accounts erased?", "choice": "they are erased",
         "irreversible": "stored-data", "effect": "the history of closed accounts"}


def run(level: str = "full", owner: str = "first-mate") -> dict:
    return {"id": "r1", "family": "building", "trust": level, "owner": owner}


def event(kind: str, **data) -> dict:
    return {"kind": kind, "node": "code", "data": data}


def answered_by_the_owner(question: str, answer: str, ask_id: str = "q1", unit: str = UNIT,
                          remedy: dict | None = None, to: str | None = "first-mate") -> list[dict]:
    """The journal of a question put to the owner, escalated, then answered by a remedy."""
    return [event("question", question=question, ask_id=ask_id, to="owner", unit=unit),
            event("escalation", cause="question", to=to),
            event("remedy", remedy="answer", answer=answer, **(remedy or {})),
            event("answer", ask_id=ask_id, answer=answer, by="owner")]


class CheckedCase(unittest.TestCase):
    def checked(self, *listed: dict, level: str = "full", events: list | None = None, unit: str = UNIT,
                owner: str = "first-mate", **data) -> dict:
        return choices.checked({"choices": list(listed), **data}, run(level, owner), events or [], unit)


class RefusedChoiceTest(CheckedCase):
    def refusal(self, data: dict, level: str = "full", events: list | None = None) -> str:
        with self.assertRaises(choices.ChoiceError) as raised:
            choices.checked(data, run(level), events or [], UNIT)
        return str(raised.exception)

    def test_choices_that_are_not_a_list_of_tables(self):
        for wrong in ("0 €", {"question": "?"}, ["0 €"]):
            self.assertIn("`choices` must be a list of tables", self.refusal({"choices": wrong}))

    def test_a_missing_or_empty_field_is_named(self):
        for name in ("question", "choice", "reason", "refused", "spec", "by"):
            missing = {key: value for key, value in EMPTY_ACCOUNT.items() if key != name}
            for wrong in (missing, {**EMPTY_ACCOUNT, name: "  "}, {**EMPTY_ACCOUNT, name: 0}):
                self.assertIn(f"`{name}` must be a non-empty string", self.refusal({"choices": [wrong]}))

    def test_an_unknown_author_names_the_accepted_ones(self):
        refusal = self.refusal({"choices": [{**EMPTY_ACCOUNT, "by": "captain"}]})
        self.assertIn("`by` is 'captain'; accepted: product, architect, director", refusal)

    def test_an_unknown_way_of_not_being_undone_names_the_accepted_ones(self):
        refusal = self.refusal({"choices": [{**EMPTY_ACCOUNT, "irreversible": "yes"}]})
        self.assertIn("`irreversible` is 'yes'; accepted: stored-data, sent-outside, client-contract", refusal)

    def test_a_way_of_not_being_undone_that_is_not_a_text_is_refused_the_same_way(self):
        for wrong in (["stored-data"], {"stored-data": True}, 1):
            refusal = self.refusal({"choices": [{**EMPTY_ACCOUNT, "irreversible": wrong}]})
            self.assertIn(f"`irreversible` is {wrong!r}; accepted: stored-data, sent-outside, client-contract",
                          refusal)

    def test_c2_an_irreversible_choice_names_what_it_loses_sends_or_breaks(self):
        """@architect-decides-by-trust-C2"""
        missing = {key: value for key, value in ERASE.items() if key != "effect"}
        for wrong in (missing, {**ERASE, "effect": "  "}, {**ERASE, "effect": 0}):
            self.assertIn("`effect` must be a non-empty string", self.refusal({"choices": [wrong]}))

    def test_c3_product_signs_no_choice_when_the_director_decides(self):
        """@product-decides-by-trust-C3"""
        for level in ("supervised", "hands-off"):
            refusal = self.refusal({"choices": [EMPTY_ACCOUNT]}, level=level)
            self.assertIn(f"`by` is 'product', but in the trust level {level} the director decides", refusal)

    def test_c4_a_choice_of_the_director_needs_an_answered_question_and_lists_those_there_are(self):
        """@product-decides-by-trust-C4"""
        events = answered_by_the_owner("developer asks owner: which currency?", "euros")
        refusal = self.refusal({"choices": [{**EMPTY_ACCOUNT, "by": "director"}]}, events=events)
        self.assertIn("`question` matches no question you put to the owner", refusal)
        self.assertIn("developer asks owner: which currency?", refusal)

    def test_c4_the_question_of_another_unit_does_not_make_a_choice_of_the_director(self):
        """@product-decides-by-trust-C4"""
        events = answered_by_the_owner(EMPTY_ACCOUNT["question"], "hidden", unit="r1:plan:1")
        self.assertIn("none was answered",
                      self.refusal({"choices": [{**EMPTY_ACCOUNT, "by": "director"}]}, events=events))


class AuthorTest(CheckedCase):
    DIRECTORS = {**EMPTY_ACCOUNT, "by": "director", "choice": "show zero, as product said"}

    def signed(self, events: list, **kwargs) -> tuple:
        [choice] = self.checked(self.DIRECTORS, events=events, **kwargs)["choices"]
        return choice["choice"], choice["by"]

    def test_c3_the_words_of_the_director_replace_the_reported_ones(self):
        """@product-decides-by-trust-C3"""
        events = answered_by_the_owner("Does an empty account   show 0 €\nor is it hidden? I recommend 0 €.",
                                       "Show a dash.")
        self.assertEqual(("Show a dash.", "director"), self.signed(events, level="supervised"))

    def test_c4_two_relays_of_the_same_unit_each_get_their_own_answer(self):
        """@product-decides-by-trust-C4"""
        events = (answered_by_the_owner(EMPTY_ACCOUNT["question"], "a dash", "q1")
                  + answered_by_the_owner(ERASE["question"], "keep them", "q2"))
        listed = self.checked({**EMPTY_ACCOUNT, "by": "director"}, {**ERASE, "by": "director"}, events=events)
        self.assertEqual(["a dash", "keep them"], [choice["choice"] for choice in listed["choices"]])

    def test_c4_the_last_answer_to_a_question_asked_twice_is_the_one(self):
        """@product-decides-by-trust-C4"""
        events = (answered_by_the_owner(EMPTY_ACCOUNT["question"], "a dash", "q1")
                  + answered_by_the_owner(EMPTY_ACCOUNT["question"], "a zero", "q2"))
        self.assertEqual(("a zero", "director"), self.signed(events))

    def test_c3_an_answer_the_first_mate_gave_alone_is_the_first_mate_s(self):
        """@product-decides-by-trust-C3"""
        events = answered_by_the_owner(EMPTY_ACCOUNT["question"], "a dash", remedy={"decided_alone": True})
        self.assertEqual(("a dash", "first-mate"), self.signed(events))

    def test_c3_an_answer_a_captain_gave_alone_is_the_captain_s(self):
        """@product-decides-by-trust-C3"""
        events = answered_by_the_owner(EMPTY_ACCOUNT["question"], "a dash", remedy={"decided_alone": True},
                                       to="captain:acme/app:9")
        self.assertEqual(("a dash", "captain"), self.signed(events))

    def test_c3_without_a_known_addressee_the_owner_of_the_run_decided(self):
        """@product-decides-by-trust-C3"""
        events = answered_by_the_owner(EMPTY_ACCOUNT["question"], "a dash", remedy={"decided_alone": True}, to=None)
        self.assertEqual(("a dash", "captain"), self.signed(events, owner="captain:acme/app:9"))

    def test_a_choice_of_product_is_kept_as_reported(self):
        self.assertEqual([EMPTY_ACCOUNT], self.checked(EMPTY_ACCOUNT)["choices"])


class ArchitectChoiceTest(CheckedCase):
    AMENDED = {**EMPTY_ACCOUNT, "question": "Is the accounts ADR amended?", "choice": "a table per owner",
               "spec": "docs/adr/0004-accounts.md", "by": "architect"}

    def test_c1_the_architect_signs_its_choice_under_every_trust_level(self):
        """@architect-decides-by-trust-C1"""
        for level in ("full", "review", "supervised", "hands-off"):
            with self.subTest(level):
                checked = self.checked(self.AMENDED, level=level)
                self.assertEqual([self.AMENDED], checked["choices"])
                self.assertNotIn("gates", checked)

    def test_c1_the_line_of_an_amended_adr_names_the_architect(self):
        """@architect-decides-by-trust-C1"""
        body = choices.comment_body("", "r1", [self.AMENDED])
        self.assertIn("Spec: docs/adr/0004-accounts.md. Decided by the architect.", body)


class SignatureTest(CheckedCase):
    """@architect-decides-by-trust-C1: a choice is signed by the role that reports it, known by its worker."""

    STARTED = [event("worker_started", worker="w1", role="architect", repo=None)]

    def reported(self, choice: dict, worker: str) -> dict:
        return choices.checked({"choices": [choice]}, run(), self.STARTED, UNIT, worker)

    def test_c1_a_role_signs_its_own_choice(self):
        """@architect-decides-by-trust-C1"""
        choice = {**EMPTY_ACCOUNT, "by": "architect"}
        self.assertEqual([choice], self.reported(choice, "w1")["choices"])

    def test_c1_a_known_role_that_signs_for_another_is_refused(self):
        """@architect-decides-by-trust-C1"""
        with self.assertRaises(choices.ChoiceError) as raised:
            self.reported(EMPTY_ACCOUNT, "w1")
        self.assertIn("`by` is 'product', but you report as architect", str(raised.exception))

    def test_c1_an_unknown_worker_is_accepted(self):
        """@architect-decides-by-trust-C1"""
        self.assertEqual([EMPTY_ACCOUNT], self.reported(EMPTY_ACCOUNT, "worker:unknown")["choices"])


FOUND = {"irreversible": "stored-data", "effect": "the owner's note of every account", "by": "reviewer"}


class FoundHoldTest(unittest.TestCase):
    """@one-list-for-every-role-C1, C3: a loss a role found, without having chosen anything."""

    def checked(self, data: dict, events: list | None = None, worker: str | None = None) -> dict:
        return choices.checked(data, run(), events or [], UNIT, worker)

    def refusal(self, data: dict, events: list | None = None, worker: str | None = None) -> str:
        with self.assertRaises(choices.ChoiceError) as raised:
            self.checked(data, events, worker)
        return str(raised.exception)

    def test_c1_a_found_loss_holds_the_merge(self):
        """@one-list-for-every-role-C1"""
        for role in ("reviewer", "diagnoser"):
            with self.subTest(role):
                found = {**FOUND, "by": role}
                self.assertEqual({"holds": [found], "gates": {"merge": "ask"}}, self.checked({"holds": [found]}))

    def test_c3_no_found_loss_holds_nothing(self):
        """@one-list-for-every-role-C3"""
        self.assertEqual({"holds": []}, self.checked({"holds": []}))

    def test_c1_holds_that_are_not_a_list_of_tables(self):
        """@one-list-for-every-role-C1"""
        for wrong in ("the notes", FOUND, ["the notes"]):
            self.assertIn("`holds` must be a list of tables", self.refusal({"holds": wrong}))

    def test_c3_a_hold_names_what_of_the_closed_list_is_lost_sent_or_broken(self):
        """@one-list-for-every-role-C3"""
        for name in ("irreversible", "effect", "by"):
            missing = {key: value for key, value in FOUND.items() if key != name}
            self.assertIn(f"a hold's `{name}`", self.refusal({"holds": [missing]}))
        self.assertIn("accepted: stored-data, sent-outside, client-contract",
                      self.refusal({"holds": [{**FOUND, "irreversible": "security"}]}))
        self.assertIn("accepted: reviewer, diagnoser", self.refusal({"holds": [{**FOUND, "by": "architect"}]}))

    def test_c1_a_role_signs_its_own_hold(self):
        """@one-list-for-every-role-C1"""
        started = [event("worker_started", worker="w1", role="diagnoser", repo=None)]
        self.assertIn("`by` is 'reviewer', but you report as diagnoser",
                      self.refusal({"holds": [FOUND]}, started, "w1"))


def reported(node: str, *listed: dict, repo: str | None = None) -> dict:
    return {"kind": "worker_report", "node": node, "data": {"repo": repo, "choices": list(listed)}}


class CurrentChoicesTest(unittest.TestCase):
    """@architect-decides-by-trust-C2, C4: only the choices that still stand are listed."""

    KEPT = {**EMPTY_ACCOUNT, "question": ERASE["question"], "choice": "they are kept"}

    def test_c2_a_new_report_of_a_node_replaces_the_choices_of_its_previous_one(self):
        """@architect-decides-by-trust-C2"""
        events = [reported("plan", ERASE), reported("plan", EMPTY_ACCOUNT)]
        self.assertEqual([EMPTY_ACCOUNT], choices.listed(events))
        self.assertEqual([], choices.listed([reported("plan", ERASE), reported("plan")]))

    def test_c2_the_reports_of_two_repos_of_a_node_both_stand(self):
        """@architect-decides-by-trust-C2"""
        events = [reported("code", ERASE, repo="api"), reported("code", EMPTY_ACCOUNT, repo="web")]
        self.assertEqual([ERASE, EMPTY_ACCOUNT], choices.listed(events))

    def test_c4_the_last_choice_on_a_question_is_the_one_listed(self):
        """@architect-decides-by-trust-C4"""
        events = [event("answer", choices=[ERASE]), event("answer", choices=[self.KEPT])]
        self.assertEqual([self.KEPT], choices.listed(events))

    def test_c2_an_irreversible_choice_that_no_longer_stands_was_dropped(self):
        """@architect-decides-by-trust-C2"""
        for later in (reported("plan"), reported("plan", self.KEPT)):
            self.assertEqual([ERASE], choices.dropped([reported("plan", ERASE), later]))

    def test_c2_nothing_was_dropped_while_the_question_keeps_an_irreversible_choice(self):
        """@architect-decides-by-trust-C2"""
        reworded = {**ERASE, "choice": "they are erased after a year"}
        self.assertEqual([], choices.dropped([reported("plan", ERASE), reported("plan", reworded)]))

    def test_c2_a_choice_that_held_nothing_is_never_said_dropped(self):
        """@architect-decides-by-trust-C2"""
        directors = {**ERASE, "by": "director"}
        self.assertEqual([], choices.dropped([reported("plan", directors, EMPTY_ACCOUNT), reported("plan")]))


def found(node: str, *holds: dict, repo: str | None = None) -> dict:
    return {"kind": "worker_report", "node": node, "data": {"repo": repo, "holds": list(holds)}}


class CurrentHoldsTest(unittest.TestCase):
    """@one-list-for-every-role-C1, C3: the holds that stand, and those dropped since."""

    OTHER = {**FOUND, "effect": "the closed accounts"}

    def test_c1_the_holds_of_the_last_report_of_each_node_and_repo_stand(self):
        """@one-list-for-every-role-C1"""
        events = [found("review", FOUND, repo="api"), found("review", self.OTHER, repo="web")]
        self.assertEqual([FOUND, self.OTHER], choices.holds(events))
        self.assertEqual([self.OTHER], choices.holds([found("review", FOUND), found("review", self.OTHER)]))

    def test_c3_a_hold_a_new_report_no_longer_makes_was_dropped(self):
        """@one-list-for-every-role-C3"""
        self.assertEqual([FOUND], choices.dropped_holds([found("diagnose", FOUND), found("diagnose")]))
        self.assertEqual([], choices.dropped_holds([found("diagnose", FOUND), found("diagnose", FOUND)]))

    def test_c1_the_gate_reason_names_the_loss_and_who_found_it(self):
        """@one-list-for-every-role-C1"""
        self.assertEqual(". Found by the reviewer: the owner's note of every account (stored user data)",
                         choices.gate_reason([], [], None, holds=[FOUND]))

    def test_c1_a_loss_found_beside_a_choice_that_holds_nothing_links_the_choices(self):
        """@one-list-for-every-role-C1"""
        self.assertEqual(". Found by the reviewer: the owner's note of every account (stored user data). Choices: u",
                         choices.gate_reason([EMPTY_ACCOUNT], [], "u", holds=[FOUND]))

    def test_c3_a_dropped_hold_still_says_why_the_merge_waits(self):
        """@one-list-for-every-role-C3"""
        self.assertEqual(". Held for a loss since dropped: the owner's note of every account (found by the reviewer)",
                         choices.gate_reason([], [], None, dropped_holds=[FOUND]))


class HoldTest(CheckedCase):
    def test_c2_a_choice_that_cannot_be_undone_holds_the_merge(self):
        """@product-decides-by-trust-C2"""
        for level in ("full", "review"):
            self.assertEqual({"merge": "ask"}, self.checked(ERASE, level=level)["gates"])

    def test_c2_the_choice_of_a_first_mate_that_cannot_be_undone_holds_the_merge_too(self):
        """@product-decides-by-trust-C2"""
        events = answered_by_the_owner(ERASE["question"], "erase them", remedy={"decided_alone": True})
        self.assertEqual({"merge": "ask"}, self.checked({**ERASE, "by": "director"}, events=events)["gates"])

    def test_c2_a_choice_that_can_be_undone_holds_nothing(self):
        """@product-decides-by-trust-C2"""
        self.assertNotIn("gates", self.checked(EMPTY_ACCOUNT))

    def test_c2_the_director_s_own_choice_adds_no_hold(self):
        """@product-decides-by-trust-C2"""
        events = answered_by_the_owner(ERASE["question"], "erase them")
        self.assertNotIn("gates", self.checked({**ERASE, "by": "director"}, events=events))

    def test_c2_a_stricter_gate_of_the_report_stays(self):
        """@product-decides-by-trust-C2"""
        checked = self.checked(ERASE, gates={"merge": "ask", "ready": "park"})
        self.assertEqual({"merge": "ask", "ready": "park"}, checked["gates"])
        self.assertEqual({"merge": "ask"}, self.checked(ERASE, gates={"merge": "skip"})["gates"])

    def test_the_rest_of_the_data_is_kept_and_the_reported_one_is_untouched(self):
        data = {"choices": [ERASE], "repos": ["app"]}
        self.assertEqual(["app"], choices.checked(data, run(), [], UNIT)["repos"])
        self.assertEqual({"choices": [ERASE], "repos": ["app"]}, data)


if __name__ == "__main__":
    unittest.main()
