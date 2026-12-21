"""Tests of the Orca adapter with a fake runner: commands built and JSON outputs read."""

import contextlib
import io
import json
import tempfile
import threading
import unittest
from pathlib import Path

from runwright.adapters.orca import ANONYMOUS, Orca, OrcaError, caller_env, decode_message, encode_message


class FakeRunner:
    """Records the commands; answers with the first answer whose prefix matches."""

    def __init__(self, answers=None):
        self.calls = []
        self.answers = answers or {}

    def __call__(self, args, input=None):
        self.calls.append((list(args), input))
        for prefix, answer in self.answers.items():
            if " ".join(args).startswith(prefix):
                if isinstance(answer, Exception):
                    raise answer
                return answer if isinstance(answer, str) else json.dumps(answer)
        return "{}"

    def last(self):
        return self.calls[-1][0]


class OrcaAdapterTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.boxes = str(Path(self.dir.name) / "boxes.json")

    def orca(self, answers=None):
        self.runner = FakeRunner(answers)
        return Orca(self.runner, boxes_path=self.boxes)

    def test_a_run_box_creates_an_orca_run_without_a_terminal(self):
        orca = self.orca({"orchestration run-create": {"result": {"run": {"id": "run_abc"}}}})
        orca.open_box("run:r1", "Run r1")
        self.assertEqual(self.runner.last(), ["orchestration", "run-create", "--objective", "Run r1", "--json"])
        self.assertEqual(json.loads(Path(self.boxes).read_text())["boxes"], {"run:r1": {"run": "run_abc"}})

    def test_a_named_box_creates_a_terminal_then_a_bound_run(self):
        orca = self.orca({"terminal create": {"result": {"terminal": {"handle": "term_9"}}},
                          "orchestration run-create": {"result": {"id": "run_fm"}}})
        orca.open_box("first-mate", "First mate")
        self.assertEqual(self.runner.calls[0][0], ["terminal", "create", "--title", "First mate",
                                                   "--worktree", f"path:{self.dir.name}", "--json"])
        self.assertEqual(self.runner.last(), ["orchestration", "run-create", "--objective", "First mate",
                                              "--from", "term_9", "--json"])

    def test_a_failed_named_box_closes_its_terminal_and_is_not_kept(self):
        orca = self.orca({"terminal create": {"result": {"terminal": {"handle": "term_9"}}},
                          "orchestration run-create": OrcaError("consumer_fenced")})
        with self.assertRaises(OrcaError):
            orca.open_box("first-mate", "First mate")
        self.assertEqual(self.runner.last(), ["terminal", "close", "--terminal", "term_9", "--json"])
        self.assertFalse(Path(self.boxes).exists() and "first-mate" in Path(self.boxes).read_text())

    def test_a_command_naming_its_caller_does_not_carry_the_identity_of_the_agent_session(self):
        session = {"PATH": "/bin", "ORCA_AGENT_SESSION_ID": "s1", "ORCA_AGENT_SESSION_SPAWN_TOKEN": "t",
                   "ORCA_STRUCTURED_SESSION": "1"}
        self.assertEqual(caller_env(["orchestration", "run-create", "--from", "term_9"], session), {"PATH": "/bin"})
        self.assertEqual(caller_env(["orchestration", "check", "--terminal", "term_9", "--run", "run_fm"], session),
                         {"PATH": "/bin"})
        self.assertEqual(caller_env(["orchestration", "check", "--run", "run_fm"], session), session)
        self.assertEqual(caller_env(["terminal", "read", "--terminal", "term_9"], session), session)

    def test_a_command_naming_its_caller_does_not_carry_the_terminal_of_the_agent_session(self):
        """#85: the orca CLI attests the caller by ORCA_TERMINAL_HANDLE (and ORCA_PANE_KEY, ORCA_AGENT_LAUNCH_TOKEN);
        kept, `run-create --from <captain box>` run from the first-mate terminal is refused (consumer_fenced)."""
        session = {"PATH": "/bin", "ORCA_AGENT_SESSION_ID": "s1", "ORCA_TERMINAL_HANDLE": "term_fm",
                   "ORCA_PANE_KEY": "pane_fm", "ORCA_AGENT_LAUNCH_TOKEN": "l1"}
        self.assertEqual(caller_env(["orchestration", "run-create", "--from", "term_9"], session), {"PATH": "/bin"})

    def test_opening_the_same_box_twice_recreates_nothing(self):
        orca = self.orca({"orchestration run-create": {"id": "run_abc"}})
        orca.open_box("run:r1", "Run r1")
        orca.open_box("run:r1", "Run r1")
        self.assertEqual(len(self.runner.calls), 2)

    def test_a_run_resumed_in_a_new_process_attaches_to_the_new_terminal(self):
        self.orca({"orchestration run-create": {"id": "run_abc"}}).open_box("run:r1", "Run r1")
        self.runner.calls.clear()
        self.orca().open_box("run:r1", "Run r1")
        self.assertEqual(self.runner.last(), ["orchestration", "run-use", "--id", "run_abc", "--json"])

    def test_giving_back_a_box_forgets_it_and_closes_its_terminal_only_once(self):
        orca = self.orca({"terminal create": {"result": {"terminal": {"handle": "term_9"}}},
                          "orchestration run-create": {"id": "run_c"}})
        orca.open_box("captain:acme/app:M1", "captain M1")
        orca.ack("captain:acme/app:M1", "msg_1")
        self.runner.calls.clear()
        orca.close_box("captain:acme/app:M1")
        orca.close_box("captain:acme/app:M1")
        self.assertEqual([call[0] for call in self.runner.calls],
                         [["terminal", "close", "--terminal", "term_9", "--json"]])
        saved = json.loads(Path(self.boxes).read_text())
        for part in ("boxes", "acked", "held", "failures"):
            self.assertNotIn("captain:acme/app:M1", saved[part])

    def test_giving_back_a_box_tolerates_an_already_gone_terminal(self):
        orca = self.orca({"terminal create": {"result": {"terminal": {"handle": "term_9"}}},
                          "orchestration run-create": {"id": "run_c"},
                          "terminal close": OrcaError("terminal_not_found")})
        orca.open_box("captain:acme/app:M1", "captain M1")
        with contextlib.redirect_stderr(io.StringIO()):
            orca.close_box("captain:acme/app:M1")
        self.assertEqual(json.loads(Path(self.boxes).read_text())["boxes"], {})

    def test_the_message_is_encoded_with_a_header_line(self):
        text = encode_message("report", {"result": "done"}, "worker:d1", "run:r1")
        first, second = text.split("\n")
        self.assertEqual(json.loads(first), {"runwright": "message", "kind": "report", "from": "worker:d1", "to": "run:r1"})
        self.assertEqual(json.loads(second), {"result": "done"})

    def test_mail_to_a_run_keeps_the_identity_of_its_caller(self):
        """#262: without it, Orca refuses a run's own mail (no_active_sender_terminal)."""
        session = {"PATH": "/bin", "ORCA_TERMINAL_HANDLE": "term_r", "ORCA_PANE_KEY": "pane_r"}
        self.assertEqual(caller_env(["orchestration", "send", "--to", "run:run_1"], session), session)

    def test_an_anonymous_command_carries_no_identity(self):
        session = {"PATH": "/bin", "ORCA_AGENT_SESSION_ID": "s1", "ORCA_TERMINAL_HANDLE": "term_w",
                   "ORCA_PANE_KEY": "pane_w"}
        self.assertEqual(caller_env([ANONYMOUS, "orchestration", "send", "--to", "run:run_1"], session),
                         {"PATH": "/bin"})

    def test_a_send_orca_keeps_as_a_note_is_sent_again_without_identity(self):
        """#259: a dispatched worker's send is kept as a note; sent again anonymously, it is delivered as mail."""
        orca = self.orca({"orchestration run-create": {"id": "run_abc"},
                          "orchestration send": {"result": {"recorded": {"dispatchId": "d1"}, "recipients": 0}},
                          f"{ANONYMOUS} orchestration send": {"result": {"messageId": "msg_2"}}})
        orca.open_box("run:r1", "Run r1")
        self.assertEqual(orca.send("run:r1", "report", {"unit": "u"}, "worker:w"), "msg_2")
        self.assertEqual(self.runner.last()[:3], [ANONYMOUS, "orchestration", "send"])

    def test_a_send_orca_keeps_as_a_note_is_an_error(self):
        orca = self.orca({"orchestration run-create": {"id": "run_abc"},
                          "orchestration send": {"result": {"recorded": {"dispatchId": "d1", "progressNote": "x"},
                                                            "messages": [], "recipients": 0}},
                          f"{ANONYMOUS} orchestration send": {"result": {"recorded": {"dispatchId": "d1"}}}})
        orca.open_box("run:r1", "Run r1")
        with self.assertRaises(OrcaError):
            orca.send("run:r1", "report", {"unit": "u"}, "worker:w")

    def test_send_writes_in_the_orca_run_of_the_address(self):
        orca = self.orca({"orchestration run-create": {"id": "run_abc"},
                          "orchestration send": {"result": {"message": {"id": "msg_1"}}}})
        orca.open_box("run:r1", "Run r1")
        message_id = orca.send("run:r1", "report", {"result": "done"}, "worker:d1")
        command = self.runner.last()
        self.assertEqual(message_id, "msg_1")
        self.assertEqual(command[:6], ["orchestration", "send", "--to", "run:run_abc", "--type", "status"])
        self.assertIn("report from worker:d1", command)
        self.assertEqual(json.loads(command[command.index("--body") + 1].split("\n")[1]), {"result": "done"})

    def test_a_question_goes_through_the_native_ask(self):
        orca = self.orca({"orchestration run-create": {"id": "run_abc"}, "orchestration ask": {"id": "msg_q"}})
        orca.open_box("run:r1", "Run r1")
        orca.send("run:r1", "question", {"question": "why?"}, "worker:d1")
        self.assertEqual(self.runner.last()[:2], ["orchestration", "ask"])
        self.assertIn("run:run_abc", self.runner.last())

    def test_ask_blocks_and_returns_the_answer(self):
        orca = self.orca({"orchestration run-create": {"id": "run_abc"},
                          "orchestration ask": {"result": {"answer": "use sqlite"}}})
        orca.open_box("run:r1", "Run r1")
        answer = orca.ask("run:r1", {"question": "which db?", "unit": "r1:code:1"}, "worker:d1")
        self.assertEqual(answer, "use sqlite")
        self.assertIn("--wait", self.runner.last())
        self.assertIn("run:run_abc", self.runner.last())

    def test_ask_without_an_answer_before_the_delay_returns_none(self):
        orca = self.orca({"orchestration run-create": {"id": "run_abc"},
                          "orchestration ask": OrcaError("orca orchestration ask failed: timed out")})
        orca.open_box("run:r1", "Run r1")
        self.assertIsNone(orca.ask("run:r1", {"question": "q"}, "worker:d1"))

    def test_a_message_with_an_adze_header_is_still_decoded(self):
        header = {"adze": "message", "kind": "escalation", "from": "run:r1", "to": "first-mate"}
        item = {"id": "m1", "body": json.dumps(header) + "\n" + json.dumps({"cause": "review.ok"})}
        message = decode_message(item, "first-mate")
        self.assertEqual((message.kind, message.sender, message.body), ("escalation", "run:r1", {"cause": "review.ok"}))

    def test_a_runwright_question_has_the_orca_message_id_as_ask_id(self):
        header = {"runwright": "message", "kind": "question", "from": "worker:d1", "to": "run:r1"}
        text = json.dumps(header) + "\n" + json.dumps({"to": "owner", "question": "q", "ask_id": "abc"})
        message = decode_message({"id": "msg_9", "body": text}, "run:r1")
        self.assertEqual(message.body["ask_id"], "msg_9")

    def test_sending_to_an_unknown_address_is_refused(self):
        with self.assertRaisesRegex(OrcaError, "unknown address"):
            self.orca().send("captain:x:m1", "fact", {}, "monitor")

    def test_check_reads_in_peek_and_decodes_the_runwright_messages(self):
        header = {"runwright": "message", "kind": "report", "from": "worker:d1", "to": "run:r1"}
        inbox = {"result": {"messages": [{"id": "m1", "body": json.dumps(header) + '\n{"result": "done"}',
                                           "createdAt": "2026-11-30T10:00:00Z"}]}}
        orca = self.orca({"orchestration run-create": {"id": "run_abc"}, "orchestration check": inbox})
        orca.open_box("run:r1", "Run r1")
        messages = orca.check("run:r1")
        self.assertEqual(self.runner.last(), ["orchestration", "check", "--run", "run_abc", "--peek", "--json"])
        self.assertEqual((messages[0].id, messages[0].sender, messages[0].kind, messages[0].body, messages[0].at),
                         ("m1", "worker:d1", "report", {"result": "done"}, "2026-11-30T10:00:00Z"))

    def test_check_of_a_named_box_names_its_terminal_and_its_wait(self):
        orca = self.orca({"terminal create": {"handle": "term_9"}, "orchestration run-create": {"id": "run_fm"},
                          "orchestration check": {"result": {"messages": []}}})
        orca.open_box("first-mate", "First mate")
        orca.check("first-mate", wait=True, timeout=30)
        self.assertEqual(self.runner.last(), ["orchestration", "check", "--terminal", "term_9", "--run", "run_fm",
                                              "--peek", "--json", "--wait", "--timeout-ms", "30000"])

    def test_an_expired_wait_returns_an_empty_list(self):
        orca = self.orca({"orchestration run-create": {"id": "run_abc"},
                          "orchestration check": OrcaError("orca check failed: timed out")})
        orca.open_box("run:r1", "Run r1")
        self.assertEqual(orca.check("run:r1", wait=True, timeout=1), [])

    def test_an_acknowledged_message_is_no_longer_returned(self):
        inbox = {"result": {"messages": [{"id": "m1", "type": "status", "body": "hello"}]}}
        orca = self.orca({"orchestration run-create": {"id": "run_abc"}, "orchestration check": inbox})
        orca.open_box("run:r1", "Run r1")
        self.assertTrue(orca.has_unread("run:r1"))
        orca.ack("run:r1", "m1")
        self.assertFalse(orca.has_unread("run:r1"))

    def test_the_native_orca_messages_are_translated(self):
        done = decode_message({"id": "m1", "type": "worker_done", "body": "all good",
                               "payload": json.dumps({"dispatchId": "d1", "outcome": "succeeded"})}, "run:r1")
        self.assertEqual((done.kind, done.sender, done.body), ("report", "worker:d1",
                                                               {"result": "done", "summary": "all good"}))
        question = decode_message({"id": "m2", "type": "question", "body": "which db?", "from_handle": "h"}, "run:r1")
        self.assertEqual((question.kind, question.body["ask_id"]), ("question", "m2"))

    def test_create_worktree_reads_the_path_from_the_receipt(self):
        orca = self.orca({"worktree create": {"result": {"worktree": {"path": "/tmp/wt"}}}})
        self.assertEqual(orca.create_worktree("/repo", "feat/x.1"), "/tmp/wt")
        self.assertEqual(self.runner.last(), ["worktree", "create", "--name", "feat-x-1", "--repo", "path:/repo",
                                              "--base-branch", "origin/main", "--branch", "feat/x.1",
                                              "--no-parent", "--json"])

    def test_create_worktree_falls_back_on_worktree_show(self):
        orca = self.orca({"worktree create": {"ok": True}, "worktree show": {"worktree": {"path": "/tmp/wt2"}}})
        self.assertEqual(orca.create_worktree("/repo", "b"), "/tmp/wt2")

    def test_remove_worktree_targets_the_path(self):
        self.orca().remove_worktree("/tmp/wt")
        self.assertEqual(self.runner.last(), ["worktree", "rm", "--worktree", "path:/tmp/wt", "--force", "--json"])

    def test_remove_worktree_already_gone_is_not_an_error(self):
        """#49: Orca answers `selector_not_found` for a worktree already removed; removal is idempotent, like the
        fake."""
        gone = OrcaError('orca worktree rm --worktree failed: {"ok": false, "error": {"code": "selector_not_found"}}')
        self.orca({"worktree rm": gone}).remove_worktree("/tmp/gone")

    def test_start_worker_sends_the_prompt_and_keeps_the_dispatch(self):
        orca = self.orca({"orchestration run-create": {"id": "run_abc"},
                          "orchestration worker-start": {"result": {"dispatchId": "d1", "terminalHandle": "term_w"}}})
        orca.open_box("run:r1", "Run r1")
        worker = orca.start_worker("run:r1", "developer", "do it", "/tmp/wt", "claude", "opus")
        command, stdin = self.runner.calls[-1]
        self.assertEqual(stdin, "do it")
        self.assertEqual(command, ["orchestration", "worker-start", "--spec-file", "-", "--run", "run_abc",
                                   "--worktree", "path:/tmp/wt", "--agent", "claude", "--task-title", "developer",
                                   "--json", "--model", "opus"])
        self.assertEqual((worker.id, worker.run, worker.role, worker.terminal), ("d1", "run:r1", "developer", "term_w"))

    def test_worker_translates_the_orca_state(self):
        orca = self.orca({"orchestration worker-show": {"dispatch": {"status": "completed"}}})
        self.assertEqual(orca.worker("d1").status, "done")
        orca = self.orca({"orchestration worker-show": {"dispatch": {"status": "fenced"}}})
        self.assertEqual(orca.worker("d1").status, "dead")
        orca = self.orca({"orchestration worker-show": {"dispatch": {"status": "running"}}})
        self.assertEqual(orca.worker("d1").status, "running")

    def test_answer_worker_uses_the_native_reply(self):
        self.orca().answer_worker("d1", "msg_q", "use sqlite")
        self.assertEqual(self.runner.last(), ["orchestration", "reply", "--id", "msg_q", "--body", "use sqlite",
                                              "--json"])

    def test_stop_worker_targets_the_dispatch(self):
        self.orca().stop_worker("d1")
        self.assertEqual(self.runner.last(), ["orchestration", "worker-stop", "--dispatch", "d1", "--json"])

    def test_nudge_worker_writes_in_its_terminal(self):
        orca = self.orca({"orchestration worker-show": {"terminalHandle": "term_w", "status": "running"}})
        orca.nudge_worker("d1", "resume")
        self.assertEqual(self.runner.last(), ["terminal", "send", "--terminal", "term_w", "--text", "resume",
                                              "--enter"])

    def test_nudging_a_chat_worker_goes_through_orchestration_send(self):
        orca = self.orca({"orchestration worker-show": {"terminalHandle": "structworker_1", "status": "running"}})
        orca.nudge_worker("d1", "resume")
        self.assertEqual(self.runner.last(), ["orchestration", "send", "--to", "dispatch:d1", "--subject", "nudge",
                                              "--body", "resume", "--json"])

    def test_nudging_a_worker_without_a_terminal_goes_through_orchestration_send(self):
        self.orca().nudge_worker("d1", "resume")
        self.assertEqual(self.runner.last()[:4], ["orchestration", "send", "--to", "dispatch:d1"])

    def test_open_terminal_returns_the_handle(self):
        orca = self.orca({"terminal create": {"result": {"terminal": {"handle": "term_7"}}}})
        self.assertEqual(orca.open_terminal("Monitor", "runwright monitor", "/work"), "term_7")
        self.assertEqual(self.runner.last(), ["terminal", "create", "--title", "Monitor", "--keep-open", "--json",
                                              "--command", "runwright monitor", "--worktree", "path:/work"])

    def test_terminal_alive_looks_for_the_handle_in_the_list(self):
        orca = self.orca({"terminal list": {"result": {"terminals": [{"handle": "term_1"}]}}})
        self.assertTrue(orca.terminal_alive("term_1"))
        self.assertFalse(orca.terminal_alive("term_2"))

    def test_restart_in_terminal_interrupts_gives_the_shell_back_then_relaunches(self):
        pauses = []
        orca = Orca(FakeRunner(), boxes_path=self.boxes, sleep=pauses.append)
        runner = orca._runner
        orca.restart_in_terminal("term_9", "runwright monitor")
        self.assertEqual([call[0] for call in runner.calls], [
            ["terminal", "send", "--terminal", "term_9", "--interrupt", "--text", "\x03"],
            ["terminal", "send", "--terminal", "term_9", "--text", "runwright monitor", "--enter"]])
        self.assertEqual(pauses, [2])

    def test_close_terminal_closes_the_terminal_through_orca(self):
        orca = Orca(FakeRunner(), boxes_path=self.boxes)
        orca.close_terminal("term_9")
        self.assertEqual([call[0] for call in orca._runner.calls], [["terminal", "close", "--terminal", "term_9"]])


class OrcaBox:
    """A runner that plays the box of a Run like Orca: a message stays unread until a check without `--peek` has
    consumed it; `--wait` returns at once if there is unread mail left, else expires (`timed out`)."""

    def __init__(self, messages):
        self.unread = list(messages)
        self.woken_waits = 0  # the `--wait` returned at once, for lack of an empty box on the Orca side
        self.lost_answer = None  # the error of the next consuming check: the batch is marked read, but not returned

    def __call__(self, args, input=None):
        if args[:2] == ["orchestration", "run-create"]:
            return json.dumps({"id": "run_abc"})
        if args[:2] != ["orchestration", "check"]:
            return "{}"
        returned_ones = list(self.unread)
        if "--wait" in args:
            if not returned_ones:
                raise OrcaError("orca check failed: timed out")
            self.woken_waits += 1
        if "--peek" not in args and "--all" not in args:
            self.unread = []
            if self.lost_answer:
                refused_http, self.lost_answer = self.lost_answer, None
                raise refused_http
        return json.dumps({"result": {"messages": returned_ones}})


class TestWaitOnAcknowledgedMessages(unittest.TestCase):
    """Issue #28: a message applied then acknowledged stays unread on the Orca side, and each `--wait` of the engine
    wakes at once on it: the waiting loop spins idle, one Orca CLI per second."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def test_an_acknowledged_message_no_longer_wakes_the_box_wait(self):
        header = {"runwright": "message", "kind": "report", "from": "worker:d1", "to": "run:r1"}
        box = OrcaBox([{"id": "m1", "body": json.dumps(header) + '\n{"result": "done"}'}])
        orca = Orca(box, boxes_path=str(Path(self.dir.name) / "boxes.json"))
        orca.open_box("run:r1", "Run r1")
        for message in orca.check("run:r1"):  # what Run._read_mailbox does
            orca.ack("run:r1", message.id)
        for _ in range(3):  # what Run.play does when has_unread is false and no worker is waiting
            self.assertEqual(orca.check("run:r1", wait=True, timeout=0), [])
        self.assertEqual(box.woken_waits, 0, "each --wait woke at once on a message already acked")

    def test_a_message_arriving_before_the_ack_and_consumed_with_it_is_not_lost(self):
        boxes = str(Path(self.dir.name) / "boxes.json")
        box = OrcaBox([{"id": "m1", "type": "status", "body": "un"}])
        orca = Orca(box, boxes_path=boxes)
        orca.open_box("run:r1", "Run r1")
        orca.check("run:r1")
        box.unread.append({"id": "m2", "type": "status", "body": "two"})
        orca.ack("run:r1", "m1")
        reread = Orca(box, boxes_path=boxes)  # kept on disk: another process finds it again
        self.assertEqual([m.id for m in reread.check("run:r1", wait=True, timeout=0)], ["m2"])
        reread.ack("run:r1", "m2")
        self.assertEqual(reread.check("run:r1"), [])

    def test_a_consumption_whose_answer_is_lost_does_not_lose_the_message(self):
        for failure in ("orca orchestration check timed out", "orca orchestration check failed: socket closed"):
            with self.subTest(failure=failure):
                box = OrcaBox([{"id": "m1", "type": "status", "body": "un"}])
                orca = Orca(box, boxes_path=str(Path(self.dir.name) / f"{len(failure)}.json"))
                orca.open_box("run:r1", "Run r1")
                orca.check("run:r1")
                box.unread.append({"id": "m2", "type": "status", "body": "two"})
                box.lost_answer = OrcaError(failure)
                with contextlib.redirect_stderr(io.StringIO()) as warning:
                    orca.ack("run:r1", "m1")
                self.assertIn(failure, warning.getvalue())
                self.assertEqual(box.unread, [])  # Orca did mark it read
                self.assertEqual([m.id for m in orca.check("run:r1")], ["m2"])

    def test_a_wait_woken_by_acknowledged_mail_only_pauses_longer_and_longer(self):
        box, pauses = OrcaBox([{"id": "m1", "type": "status", "body": "un"}]), []
        boxes = Path(self.dir.name) / "boxes.json"
        orca = Orca(box, boxes_path=str(boxes), sleep=pauses.append)
        orca.open_box("run:r1", "Run r1")
        state = json.loads(boxes.read_text())
        state["acked"] = {"run:r1": ["m1"]}  # a local acknowledgement only, as before the fix
        boxes.write_text(json.dumps(state))
        for _ in range(6):
            orca.check("run:r1", wait=True)
        orca.check("run:r1", wait=True, timeout=5)
        self.assertEqual(pauses, [2, 4, 8, 16, 30, 30, 5])
        box.unread.append({"id": "m2", "type": "status", "body": "two"})
        orca.check("run:r1", wait=True)
        box.unread.pop()
        orca.check("run:r1", wait=True)
        self.assertEqual(pauses[-1], 2)  # new mail puts the pause back to its start


class TestSharedBoxFile(unittest.TestCase):
    """The file of the boxes serves the whole machine: a write must not erase another process's one."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.boxes = str(Path(self.dir.name) / "boxes.json")

    def test_a_change_waits_for_the_one_in_progress_to_end(self):
        first_one, second = Orca(FakeRunner(), boxes_path=self.boxes), Orca(FakeRunner(), boxes_path=self.boxes)
        other = threading.Thread(target=second._remember_worker, args=("d2", "run:r2", "developer", ""))
        with first_one._updating() as state:
            other.start()
            other.join(0.2)
            self.assertTrue(other.is_alive())
            state["held"]["run:r1"] = [{"id": "m1"}]
        other.join(5)
        written = json.loads(Path(self.boxes).read_text())
        self.assertEqual((list(written["held"]), list(written["workers"])), (["run:r1"], ["d2"]))

    def test_opening_a_box_keeps_what_was_written_during_its_commands(self):
        neighbour = Orca(FakeRunner(), boxes_path=self.boxes)

        def runner(args, input=None):
            neighbour._remember_worker("d2", "run:r2", "developer", "")
            return json.dumps({"id": "run_abc"})

        Orca(runner, boxes_path=self.boxes).open_box("run:r1", "Run r1")
        written = json.loads(Path(self.boxes).read_text())
        self.assertEqual((list(written["boxes"]), list(written["workers"])), (["run:r1"], ["d2"]))


class WindowedOrcaBox(OrcaBox):
    """Like Orca: `--peek` only returns the `PEEK_MAX` oldest unread, `inbox` all the messages, the most recent
    first, with their `read` flag; a consuming check can be refused."""

    PEEK_MAX = 100

    def __init__(self, messages, consumption_refused=None):
        super().__init__(messages)
        self.consumption_refused = consumption_refused
        self.read_ones = []  # messages already read on the Orca side: only `inbox` still returns them

    def __call__(self, args, input=None):
        if args[:2] == ["orchestration", "inbox"]:
            rows = [{**m, "read": 1} for m in self.read_ones] + [{**m, "read": 0} for m in self.unread]
            return json.dumps({"result": {"messages": rows[::-1][:int(args[args.index("--limit") + 1])]}})
        if args[:2] == ["orchestration", "check"] and "--peek" not in args and "--all" not in args:
            if self.consumption_refused:
                raise self.consumption_refused
        if args[:2] == ["orchestration", "check"] and "--peek" in args:
            return json.dumps({"result": {"messages": self.unread[:self.PEEK_MAX]}})
        return super().__call__(args, input)


class TestEscalationHiddenBehindAcknowledgedMail(unittest.TestCase):
    """Issue #46: the first-mate box keeps, unread on the Orca side, 100 messages Runwright acknowledged (the
    consumption did not take). `--peek` only returns the 100 oldest unread: an escalation arriving after is
    in the Orca box (`[unhandled]`), but neither `runwright check` nor the monitor wake (`has_unread`) see it."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.boxes = Path(self.dir.name) / "boxes.json"

    def box_full_of_acknowledged(self):
        old_ones = [{"id": f"m{n}", "type": "status", "body": f"done {n}"} for n in range(100)]
        box = WindowedOrcaBox(old_ones, consumption_refused=OrcaError("orca orchestration check failed: fenced"))
        orca = Orca(box, boxes_path=str(self.boxes))
        orca.open_box("run:fm", "First-mate")
        with contextlib.redirect_stderr(io.StringIO()):
            for message in orca.check("run:fm"):  # what `runwright check` does: each message is acknowledged
                orca.ack("run:fm", message.id)
        header = {"runwright": "message", "kind": "escalation", "from": "run:improve-20-02de", "to": "first-mate"}
        escalation = {"item": "bdridi/runwright#20", "node": "merge_gate", "cause": "gate.merge"}
        box.unread.append({"id": "escalade", "type": "status",
                              "body": json.dumps(header) + "\n" + json.dumps(escalation)})
        return orca

    def test_an_escalation_after_a_hundred_acknowledged_messages_is_returned_by_check(self):
        orca = self.box_full_of_acknowledged()
        self.assertEqual([m.id for m in orca.check("run:fm")], ["escalade"],
                         "the escalation is in Orca's mailbox but check does not return it")

    def test_an_escalation_after_a_hundred_acknowledged_messages_wakes_the_agent(self):
        orca = self.box_full_of_acknowledged()
        self.assertTrue(orca.has_unread("run:fm"), "the monitor would never wake the agent for this escalation")

    def test_acknowledged_mail_left_unread_is_counted_with_the_consumption_failure(self):
        orca = self.box_full_of_acknowledged()
        count, failure = orca.unread_acked("run:fm")
        self.assertEqual(count, 100)
        self.assertIn("fenced", failure)

    def test_a_consumption_that_resumes_clears_the_noted_failure(self):
        orca = self.box_full_of_acknowledged()
        orca._runner.consumption_refused = None
        orca.ack("run:fm", "escalade")
        self.assertEqual(orca.unread_acked("run:fm")[1], "")

    def test_a_message_already_read_on_the_orca_side_does_not_come_back(self):
        box = WindowedOrcaBox([{"id": "new", "type": "status", "body": "new"}])
        box.read_ones = [{"id": "old", "type": "status", "body": "handled before the acknowledged list"}]
        orca = Orca(box, boxes_path=str(self.boxes))
        orca.open_box("run:fm", "First-mate")
        self.assertEqual([m.id for m in orca.check("run:fm")], ["new"])


if __name__ == "__main__":
    unittest.main()
