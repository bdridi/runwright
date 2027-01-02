"""Tests of the rendering of a journal: the summary of each kind and the cut at 120 characters."""

import unittest

from runwright import journal


def summary(kind: str, data: dict, full: bool = False) -> str:
    event = {"id": 1, "at": "2026-12-03T10:00:00.000Z", "kind": kind, "node": "code", "data": data}
    return journal.render(None, "r", [event], full)[1].split("  ", 4)[4]


class SummariesTest(unittest.TestCase):
    def test_each_kind_has_its_summary(self):
        cases = [
            ("run_started", {"workflow": "quick", "trust": "full", "gates": {"merge": "ask"}},
             'workflow quick, trust full, gates {"merge":"ask"}'),
            ("run_resumed", {"status": "running"}, "running"),
            ("run_finished", {"status": "failed", "error": "boom"}, "failed - boom"),
            ("node_started", {"passage": 2}, "passage 2"),
            ("node_result", {"result": "done"}, "done"),
            ("worker_started", {"role": "developer", "worker": "w1", "repo": "web"}, "developer w1 on web"),
            ("worker_report", {"result": "done", "summary": "Ok.", "repo": "web"}, "done: Ok. [web]"),
            ("question", {"to": "architect", "question": "Which?"}, "to architect: Which?"),
            ("answer", {"by": "owner", "answer": "This."}, "by owner: This."),
            ("remedy", {"remedy": "retry", "instruction": "again"}, "retry - again"),
            ("remedy", {"remedy": "answer", "answer": "yes"}, "answer - yes"),
            ("remedy", {"remedy": "reask", "by": "run"}, "reask by run"),
            ("decided_alone", {"remedy": "retry", "instruction": "again"}, "retry: again"),
            ("escalation", {"cause": "code.blocked", "to": "first-mate", "context": "stuck"},
             "code.blocked to first-mate: stuck"),
            ("escalation_delivered", {"to": "first-mate"}, "to first-mate"),
            ("gate", {"gate": "merge", "policy": "ask"}, "merge = ask"),
            ("gates", {"gates": {"merge": "ask"}}, '{"merge":"ask"}'),
            ("action_result", {"action": "proof", "result": "ok"}, "proof -> ok"),
            ("action_done", {"key": "r:proof:1", "result": "ok", "data": {}}, "r:proof:1 -> ok"),
            ("left_out", {"author": "ana", "url": "u", "reason": "no write permission"}, "ana, no write permission: u"),
            ("fact", {"fact": "worker.progress", "text": "starting Docker"}, "worker.progress: starting Docker"),
            ("fact", {"fact": "run.done", "subject": "quick-42"}, "run.done: quick-42"),
            ("fact", {"key": "k", "fact": "run.stalled", "by": "monitor"}, "run.stalled"),
        ]
        for kind, data, expected in cases:
            with self.subTest(kind=kind, data=data):
                self.assertEqual(summary(kind, data), expected)

    def test_an_unknown_kind_shows_its_data_in_compact_json(self):
        self.assertEqual(summary("something_new", {"a": [1, 2], "b": "é"}), '{"a":[1,2],"b":"é"}')

    def test_data_without_any_field_never_raises(self):
        for kind in [*journal._SUMMARIES, "something_new"]:
            with self.subTest(kind=kind):
                self.assertIsInstance(summary(kind, {}, full=True), str)

    def test_the_summary_is_cut_beyond_120_characters(self):
        self.assertEqual(summary("node_result", {"result": "a" * 120}), "a" * 120)
        self.assertEqual(summary("node_result", {"result": "a" * 121}), "a" * 119 + "…")

    def test_a_multiline_summary_fits_on_one_line_with_spaces(self):
        data = {"result": "done", "summary": "First.\nSecond.\r\nThird."}
        for full in (False, True):
            with self.subTest(full=full):
                self.assertEqual(summary("worker_report", data, full), "done: First. Second. Third.")


class HeaderTest(unittest.TestCase):
    def test_a_run_without_an_issue_is_a_request_on_its_project(self):
        run = {"workflow": "shape", "project": "acme/app", "issue": None, "status": "running", "node": "frame"}
        self.assertEqual(journal.render(run, "shape-1", [], False)[0],
                         "Journal of run shape-1: shape on request in acme/app, running at node frame, 0 event(s)")


if __name__ == "__main__":
    unittest.main()
