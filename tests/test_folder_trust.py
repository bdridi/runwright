"""`runwright trust`: each agent tool asks its own question once, in a session the director attends (ADR 0011)."""

import unittest

from runwright import folder_trust
from tests.test_launch import PROJECT, make_ports

API, WEB = "/r/api", "/r/web"


class FolderTrustTest(unittest.TestCase):
    def setUp(self):
        self.ports, self.config = make_ports()
        self.addCleanup(self.ports.store.close)
        self.config.update(project=PROJECT, project_dir="/work/app",
                           projects={"orchard": {"project": PROJECT, "path": "/work/app"}},
                           repos=[{"name": "api", "path": API}], roles={"developer": {"cli": "claude"}})
        self.sessions = self.ports.sessions
        self.sessions.untrusted = {API}
        self.opened, self.now, self.answers = [], 0.0, {}
        open_terminal = self.sessions.open_terminal
        self.sessions.open_terminal = lambda *args, **tool: self.opened.append((*args, tool)) or open_terminal(*args, **tool)

    def sleep(self, seconds: float) -> None:
        """The time passes; the director does what `answers` says at that second."""
        self.now += seconds
        self.answers.pop(self.now, lambda: None)()

    def give(self) -> list[str]:
        return list(folder_trust.give(self.ports, self.config, self.sleep, lambda: self.now))

    def test_c5_a_trusted_repository_opens_nothing(self):
        self.sessions.untrusted = set()
        self.assertEqual(self.give(), [f"claude already trusts {API}"])
        self.assertEqual(self.opened, [])

    def test_c5_the_tool_opens_alone_at_the_root_and_is_closed_once_it_trusts_it(self):
        self.answers = {6: self.sessions.untrusted.clear}
        self.assertEqual(self.give(), [f"claude opens in {API}: answer its question in your own terminal, "
                                       "`runwright attach orchard`", f"claude now trusts {API}"])
        self.assertEqual(self.opened, [("trust claude api", "claude", API, "orchard", {"cli": "claude"})])
        self.assertEqual((self.sessions.closed, self.now), (["terminal:trust claude api"], 6))

    def test_c5_the_director_is_told_where_to_answer_before_the_wait(self):
        lines = folder_trust.give(self.ports, self.config, self.sleep, lambda: self.now)
        self.assertIn("runwright attach orchard", next(lines))
        self.assertEqual(self.now, 0)
        lines.close()  # the director interrupts the command: its session does not stay behind
        self.assertEqual(self.sessions.closed, ["terminal:trust claude api"])

    def test_c5_each_tool_opens_in_each_repository_in_order(self):
        self.config.update(repos=[{"name": "api", "path": API}, {"name": "web", "path": WEB}],
                           roles={"developer": {"cli": "claude"}, "reviewer": {"cli": "codex"}})
        self.sessions.trusts = lambda cli, folder: "trusted" if self.now % 4 else "untrusted"
        self.sessions.close_terminal = lambda terminal: self.sleep(2)
        self.give()
        self.assertEqual([title for title, *_ in self.opened],
                         ["trust claude api", "trust codex api", "trust claude web", "trust codex web"])

    def test_c5_a_tool_whose_trust_cannot_be_read_waits_until_the_director_leaves_it(self):
        self.sessions.trusts = lambda cli, folder: "unknown"
        self.sessions.terminal_alive = lambda terminal: self.now < 20
        said, result = self.give()
        self.assertIn("then leave the tool", said)
        self.assertEqual(result, f"claude in {API}: closed, trust unknown")
        self.assertEqual((self.sessions.closed, self.now), (["terminal:trust claude api"], 20))

    def test_a_tool_left_without_trusting_does_not_wait_for_the_timeout(self):
        self.sessions.terminal_alive = lambda terminal: self.now < 4
        self.assertEqual(self.give()[-1], f"claude in {API}: still untrusted, its session ended: run it again")
        self.assertEqual(self.now, 4)

    def test_c5_after_ten_minutes_the_session_is_closed(self):
        self.assertEqual(self.give()[-1], f"claude in {API}: still untrusted after 10 minutes: the session was closed, "
                                          "run it again")
        self.assertEqual((self.sessions.closed, self.now), (["terminal:trust claude api"], 600))

    def test_after_ten_minutes_an_unreadable_trust_is_not_called_untrusted(self):
        self.sessions.trusts = lambda cli, folder: "unknown"
        self.assertEqual(self.give()[-1], f"claude in {API}: trust unknown after 10 minutes: the session was closed, "
                                          "run it again")


if __name__ == "__main__":
    unittest.main()
