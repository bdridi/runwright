"""The mail held by Runwright: one SQLite file, a mailbox per address (ADR 0010)."""

import subprocess
import sys
import tempfile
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
        self.time.at(5000, lambda: self.mail.send("run:r1", "report", {}, "w1"))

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


if __name__ == "__main__":
    unittest.main()
