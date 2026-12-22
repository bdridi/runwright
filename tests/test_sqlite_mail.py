"""The mail held by Runwright: one SQLite file, a mailbox per address (ADR 0010)."""

import contextlib
import json
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from runwright.adapters import sqlite_mail
from runwright.adapters.sqlite_mail import SqliteMail


REPO = Path(__file__).resolve().parent.parent


class FakeTime:
    """A clock that only moves when someone sleeps; `at(n, do)` plays `do` during the n-th sleep."""

    def __init__(self):
        self.now, self.slept, self._events = 1000.0, [], {}

    def at(self, nth, do):
        self._events[nth] = do

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds
        self.slept.append(seconds)
        if len(self.slept) in self._events:
            self._events[len(self.slept)]()


class MailCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "home" / "mail.db"
        self.mail = SqliteMail(self.path)

    def bodies(self, address="first-mate", mail=None):
        return [message.body for message in (mail or self.mail).check(address)]


class SendAndCheckTest(MailCase):
    def test_a_message_sent_to_an_address_is_read_from_another_process(self):
        message_id = self.mail.send("first-mate", "fact", {"fact": "note", "detail": {"text": "é"}}, "director")

        [message] = SqliteMail(self.path).check("first-mate")

        self.assertEqual((message.id, message.sender, message.to, message.kind),
                         (message_id, "director", "first-mate", "fact"))
        self.assertEqual(message.body, {"fact": "note", "detail": {"text": "é"}})
        self.assertTrue(message.at)

    def test_messages_come_back_in_the_order_they_were_sent(self):
        for number in range(3):
            self.mail.send("first-mate", "fact", {"n": number}, "director")

        self.assertEqual(self.bodies(), [{"n": 0}, {"n": 1}, {"n": 2}])

    def test_reading_does_not_consume(self):
        self.mail.send("first-mate", "fact", {}, "director")

        self.assertEqual(self.bodies(), self.bodies())
        self.assertTrue(self.mail.has_unread("first-mate"))

    def test_an_address_only_reads_its_own_mail(self):
        self.mail.send("first-mate", "fact", {}, "director")

        self.assertEqual(self.bodies("run:r1"), [])
        self.assertFalse(self.mail.has_unread("run:r1"))

    def test_every_message_has_its_own_id(self):
        ids = {self.mail.send("first-mate", "fact", {}, "director") for _ in range(20)}

        self.assertEqual(len(ids), 20)

    def test_reading_without_a_mail_file_creates_nothing(self):
        self.assertEqual(self.mail.check("first-mate"), [])
        self.assertFalse(self.mail.has_unread("first-mate"))
        self.assertFalse(self.path.parent.exists())

    def test_a_file_another_process_is_still_creating_is_an_empty_mail(self):
        self.path.parent.mkdir()
        self.path.touch()

        self.assertEqual(self.mail.check("first-mate"), [])
        self.assertFalse(self.mail.has_unread("first-mate"))


class FirstWriteTest(MailCase):
    """The first messages of a machine may be written by several processes at the same instant."""

    ROUNDS, WRITERS = 40, 4
    # every writer meets the others at each round, on a file that does not exist yet
    WRITER = ("import sys, time; from runwright.adapters.sqlite_mail import SqliteMail\n"
              "folder, start, rounds, name = sys.argv[1], float(sys.argv[2]), int(sys.argv[3]), sys.argv[4]\n"
              "for number in range(rounds):\n"
              "    time.sleep(max(0, start + number * 0.05 - time.time()))\n"
              "    SqliteMail(f'{folder}/{number}/mail.db').send('first-mate', 'fact', {}, name)\n")

    def test_processes_that_create_the_mail_together_lose_no_message(self):
        folder = self.path.parent
        start = time.time() + 1
        writers = [subprocess.Popen([sys.executable, "-c", self.WRITER, str(folder), str(start), str(self.ROUNDS),
                                     f"w{number}"], cwd=REPO, stderr=subprocess.PIPE, text=True)
                   for number in range(self.WRITERS)]
        errors = [writer.communicate()[1] for writer in writers]

        self.assertEqual(errors, [""] * self.WRITERS)
        for number in range(self.ROUNDS):
            senders = [message.sender for message in SqliteMail(folder / str(number) / "mail.db").check("first-mate")]
            self.assertEqual(sorted(senders), [f"w{n}" for n in range(self.WRITERS)])

    def test_a_creation_cut_before_the_schema_is_finished_by_the_next_writer(self):
        self.path.parent.mkdir()
        for cut_after in ("", "PRAGMA journal_mode=WAL"):
            with self.subTest(cut_after=cut_after):
                self.path.unlink(missing_ok=True)
                with contextlib.closing(sqlite3.connect(self.path)) as db:
                    db.execute(cut_after)
                self.path.touch()

                self.mail.send("first-mate", "fact", {"n": 1}, "director")

                self.assertEqual(self.bodies(), [{"n": 1}])
                with contextlib.closing(sqlite3.connect(self.path)) as db:
                    self.assertEqual(db.execute("PRAGMA journal_mode").fetchone()[0], "wal")

    def test_a_file_that_stays_locked_is_an_error_after_the_timeout(self):
        self.path.parent.mkdir()
        with contextlib.closing(sqlite3.connect(self.path, isolation_level=None)) as other:
            other.execute("BEGIN EXCLUSIVE")
            with mock.patch.object(sqlite_mail, "LOCK_TIMEOUT", 0.2):
                with self.assertRaisesRegex(sqlite3.OperationalError, "locked"):
                    self.mail.send("first-mate", "fact", {}, "director")


class AckTest(MailCase):
    def test_acknowledged_messages_never_come_back_and_hide_nothing(self):
        for number in range(150):
            self.mail.ack("first-mate", self.mail.send("first-mate", "fact", {"n": number}, "director"))
        self.assertFalse(self.mail.has_unread("first-mate"))

        self.mail.send("first-mate", "fact", {"n": "new"}, "director")

        self.assertEqual(self.bodies(), [{"n": "new"}])
        self.assertTrue(self.mail.has_unread("first-mate"))

    def test_acknowledging_twice_is_harmless(self):
        message_id = self.mail.send("first-mate", "fact", {}, "director")

        self.mail.ack("first-mate", message_id)
        self.mail.ack("first-mate", message_id)

        self.assertEqual(self.bodies(), [])

    def test_an_address_does_not_acknowledge_the_mail_of_another(self):
        message_id = self.mail.send("first-mate", "fact", {}, "director")

        self.mail.ack("run:r1", message_id)

        self.assertTrue(self.mail.has_unread("first-mate"))


class CloseBoxTest(MailCase):
    def test_a_closed_box_loses_its_mail_and_another_keeps_its_own(self):
        self.mail.send("captain:acme:7", "fact", {"n": 1}, "director")
        self.mail.send("first-mate", "fact", {"n": 2}, "director")

        self.mail.close_box("captain:acme:7")

        self.assertEqual(self.bodies("captain:acme:7"), [])
        self.assertEqual(self.bodies(), [{"n": 2}])

    def test_without_a_mail_file_there_is_nothing_to_close_nor_acknowledge(self):
        self.mail.close_box("captain:acme:7")
        self.mail.ack("captain:acme:7", "unknown")

        self.assertFalse(self.path.parent.exists())


class WaitTest(MailCase):
    def setUp(self):
        super().setUp()
        self.time = FakeTime()
        self.reader = SqliteMail(self.path, clock=self.time.clock, sleep=self.time.sleep)

    def test_a_wait_on_an_empty_box_ends_at_its_deadline(self):
        self.assertEqual(self.reader.check("run:r1", wait=True, timeout=3), [])

        self.assertEqual(self.time.slept, [1, 1, 1])

    def test_the_last_sleep_does_not_pass_the_deadline(self):
        self.reader.check("run:r1", wait=True, timeout=1.5)

        self.assertEqual(self.time.slept, [1, 0.5])

    def test_a_message_written_during_the_wait_wakes_the_reader(self):
        self.time.at(2, lambda: self.mail.send("run:r1", "report", {"result": "done"}, "w1"))

        [message] = self.reader.check("run:r1", wait=True, timeout=60)

        self.assertEqual(message.body, {"result": "done"})
        self.assertEqual(len(self.time.slept), 2)

    def test_without_a_timeout_the_wait_has_no_deadline(self):
        self.time.at(200, lambda: self.mail.send("run:r1", "report", {}, "w1"))

        self.assertEqual(len(self.reader.check("run:r1", wait=True)), 1)

    def test_unread_mail_is_returned_without_waiting(self):
        self.mail.send("run:r1", "report", {}, "w1")

        self.assertEqual(len(self.reader.check("run:r1", wait=True, timeout=60)), 1)
        self.assertEqual(self.time.slept, [])

    def test_a_message_sent_by_another_process_wakes_the_reader(self):
        script = ("import sys, time; from runwright.adapters.sqlite_mail import SqliteMail; time.sleep(0.3); "
                  "SqliteMail(sys.argv[1]).send('run:r1', 'report', {'result': 'done'}, 'w1')")
        sender = subprocess.Popen([sys.executable, "-c", script, str(self.path)], cwd=REPO)
        self.addCleanup(sender.wait)

        with mock.patch.object(sqlite_mail, "POLL_SECONDS", 0.05):
            [message] = self.mail.check("run:r1", wait=True, timeout=5)

        self.assertEqual(message.body, {"result": "done"})


def question(ask_id="a1", unit="r1:build:1", to="architect", text="Which port?"):
    return {"ask_id": ask_id, "unit": unit, "to": to, "question": text}


class AskTest(MailCase):
    def setUp(self):
        super().setUp()
        self.time = FakeTime()

    def asker(self, ask_timeout=0):
        return SqliteMail(self.path, clock=self.time.clock, sleep=self.time.sleep, ask_timeout=ask_timeout)

    def ask_and_give_up(self, body):
        self.assertIsNone(self.asker(ask_timeout=2).ask("run:r1", body, "w1"))

    def test_the_question_reaches_the_run_and_its_answer_reaches_the_asker(self):
        received = []
        self.time.at(1, lambda: received.extend(self.mail.check("run:r1")))
        self.time.at(2, lambda: self.mail.answer("a1", "The second one."))

        answer = self.asker().ask("run:r1", question(), "w1")

        self.assertEqual(answer, "The second one.")
        [message] = received
        self.assertEqual((message.kind, message.sender, message.body), ("question", "w1", question()))

    def test_an_answer_that_comes_forty_minutes_later_is_returned(self):
        self.time.at(40, lambda: self.mail.answer("a1", "At last."))

        with mock.patch.object(sqlite_mail, "POLL_SECONDS", 60):
            answer = self.asker().ask("run:r1", question(), "w1")

        self.assertEqual(answer, "At last.")
        self.assertEqual(sum(self.time.slept), 40 * 60)

    def test_one_call_gives_up_but_the_question_stays_open(self):
        self.ask_and_give_up(question())
        self.assertEqual(self.time.slept, [1, 1])

        self.ask_and_give_up(question(ask_id="a2"))
        self.assertEqual(self.bodies("run:r1"), [question()], "the same question joins the first one, still unread")

        self.mail.answer("a1", "The second one.")
        self.assertEqual(self.asker().ask("run:r1", question(ask_id="a3"), "w1"), "The second one.")

    def ack_all(self):
        for message in self.mail.check("run:r1"):
            self.mail.ack("run:r1", message.id)

    def test_asked_again_after_the_run_read_it_without_answering_the_question_is_sent_again(self):
        self.ask_and_give_up(question())
        self.ack_all()

        self.ask_and_give_up(question(ask_id="a2"))
        self.assertEqual(self.bodies("run:r1"), [question()], "sent again under its first ask_id")

        self.ask_and_give_up(question(ask_id="a3"))
        self.assertEqual(self.bodies("run:r1"), [question()], "still unread: not sent a third time")

    def test_asked_again_once_answered_the_question_is_not_sent_again(self):
        self.ask_and_give_up(question())
        self.ack_all()
        self.mail.answer("a1", "The second one.")

        self.assertEqual(self.asker().ask("run:r1", question(ask_id="a2"), "w1"), "The second one.")
        self.assertEqual(self.bodies("run:r1"), [])

    def test_an_answered_question_leaves_the_run_mailbox_and_only_it(self):
        self.ask_and_give_up(question())
        self.ask_and_give_up(question(ask_id="a2", text="Which name?"))

        self.mail.answer("a1", "The second one.")

        self.assertEqual([body["ask_id"] for body in self.bodies("run:r1")], ["a2"])

    def test_processes_that_ask_again_together_send_the_question_once(self):
        script = ("import json, sys, time; from runwright.adapters.sqlite_mail import SqliteMail\n"
                  "time.sleep(max(0, float(sys.argv[2]) - time.time()))\n"
                  "SqliteMail(sys.argv[1], ask_timeout=0.01).ask('run:r1', json.loads(sys.argv[3]), 'w1')\n")
        self.ask_and_give_up(question())
        self.ack_all()
        start = str(time.time() + 0.7)
        askers = [subprocess.Popen([sys.executable, "-c", script, str(self.path), start,
                                    json.dumps(question(ask_id=f"b{number}"))], cwd=REPO) for number in range(4)]

        self.assertEqual([asker.wait() for asker in askers], [0] * 4)
        self.assertEqual(self.bodies("run:r1"), [question()])

    def test_an_answer_given_while_the_second_call_waits_is_returned(self):
        self.ask_and_give_up(question())
        self.time.at(4, lambda: self.mail.answer("a1", "The second one."))

        self.assertEqual(self.asker().ask("run:r1", question(ask_id="a2"), "w1"), "The second one.")

    def test_once_answered_the_same_words_are_a_new_question(self):
        self.time.at(1, lambda: self.mail.answer("a1", "First."))
        self.assertEqual(self.asker().ask("run:r1", question(), "w1"), "First.")

        self.ask_and_give_up(question(ask_id="a2"))
        self.assertEqual([body["ask_id"] for body in self.bodies("run:r1")], ["a2"])

        self.mail.answer("a2", "Second.")
        self.assertEqual(self.asker().ask("run:r1", question(ask_id="a3"), "w1"), "Second.")

    def test_the_first_answer_stays(self):
        self.ask_and_give_up(question())

        self.mail.answer("a1", "First.")
        self.mail.answer("a1", "Second.")

        self.assertEqual(self.asker().ask("run:r1", question(), "w1"), "First.")

    def test_an_empty_answer_is_an_answer(self):
        self.ask_and_give_up(question())

        self.mail.answer("a1", "")

        self.assertEqual(self.asker().ask("run:r1", question(), "w1"), "")

    def test_another_unit_run_or_addressee_files_its_own_question(self):
        self.ask_and_give_up(question())
        self.ask_and_give_up(question(ask_id="a2", unit="r1:review:1"))
        self.ask_and_give_up(question(ask_id="a3", to="owner"))
        self.assertIsNone(self.asker(ask_timeout=1).ask("run:r2", question(ask_id="a4"), "w1"))

        self.assertEqual([body["ask_id"] for body in self.bodies("run:r1")], ["a1", "a2", "a3"])
        self.assertEqual([body["ask_id"] for body in self.bodies("run:r2")], ["a4"])

    def test_a_question_without_a_unit_is_joined_too(self):
        body = {"ask_id": "a1", "to": "owner", "question": "Which port?"}
        self.ask_and_give_up(body)
        self.ask_and_give_up({**body, "ask_id": "a2"})

        self.assertEqual(self.bodies("run:r1"), [body])

    def test_answering_an_unknown_question_changes_nothing(self):
        self.mail.answer("unknown", "Hello?")

        self.assertFalse(self.path.exists())


if __name__ == "__main__":
    unittest.main()
