"""Tests of reading the Claude Code logs: sessions, first prompt, responses, instants."""

import json
import os
import tempfile
import unittest
from pathlib import Path

from runwright import transcripts


def user(text, at="2026-12-01T10:00:00Z"):
    return {"type": "user", "timestamp": at, "message": {"role": "user", "content": text}}


def tool_result(text, at):
    return {"type": "user", "timestamp": at,
            "message": {"role": "user", "content": [{"type": "tool_result", "content": text}]}}


def answer(message_id, at, model="claude-sonnet-5-5", output=10, speed="standard"):
    usage = {"input_tokens": 1, "output_tokens": output, "cache_read_input_tokens": 100, "speed": speed}
    return {"type": "assistant", "timestamp": at, "message": {"id": message_id, "model": model, "usage": usage}}


def write_journal(path: Path, records) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(record) + "\n" for record in records))
    return path


class TranscriptsTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def test_the_folder_of_a_path_replaces_everything_but_letters_and_digits(self):
        self.assertEqual(transcripts.folder_name("/home/me/.runwright"), "-home-me--runwright")
        self.assertEqual(transcripts.folder_name("/w/orchard-specs"), "-w-orchard-specs")

    def test_the_recent_logs_of_one_folder_only(self):
        old = write_journal(self.root / "-a" / "old.jsonl", [user("x")])
        new = write_journal(self.root / "-a" / "new.jsonl", [user("y")])
        write_journal(self.root / "-a" / "new" / "subagents" / "s.jsonl", [user("z")])
        os.utime(old, (1_000, 1_000))
        self.assertEqual(transcripts.journals(self.root, since=2_000), [new])

    def test_the_first_prompt_is_the_first_user_message(self):
        path = write_journal(self.root / "-a" / "s.jsonl", [
            {"type": "summary"}, user([{"type": "text", "text": "Load the skill"}]), user("later")])
        self.assertEqual(transcripts.first_prompt(path), "Load the skill")

    def test_a_log_without_a_message_has_no_first_prompt_yet(self):
        self.assertIsNone(transcripts.first_prompt(write_journal(self.root / "-a" / "s.jsonl", [{"type": "summary"}])))

    def test_a_response_written_on_several_lines_counts_once_the_last(self):
        path = write_journal(self.root / "-a" / "s.jsonl", [
            answer("m1", "2026-12-01T10:00:01Z", output=5), answer("m1", "2026-12-01T10:00:02Z", output=50),
            answer("m2", "2026-12-01T10:00:03Z"), answer("syn", "2026-12-01T10:00:04Z", model="<synthetic>")])
        found = transcripts.responses(path)
        self.assertEqual([(r["id"], r["usage"]["output_tokens"]) for r in found], [("m1", 50), ("m2", 10)])
        self.assertEqual(found[0]["speed"], "standard")

    def test_the_subagents_of_a_session_are_counted_with_it(self):
        path = write_journal(self.root / "-a" / "s.jsonl", [answer("m1", "2026-12-01T10:00:01Z")])
        write_journal(self.root / "-a" / "s" / "subagents" / "agent-1.jsonl", [answer("m9", "2026-12-01T10:00:05Z")])
        self.assertEqual([r["id"] for r in transcripts.responses(path)], ["m1", "m9"])

    def test_the_marks_of_a_pattern_in_the_tool_results(self):
        path = write_journal(self.root / "-a" / "s.jsonl", [
            tool_result("Workspace shape-1 on branch runwright/x", "2026-12-01T10:00:00Z"),
            answer("m1", "2026-12-01T10:10:00Z"),
            tool_result("Run shape-1 done. Published 1 issue(s):", "2026-12-01T10:30:00Z")])
        self.assertEqual(transcripts.marks(path, r"Run (\S+) done\."), [("2026-12-01T10:30:00Z", "shape-1")])
        self.assertEqual(transcripts.marks(path, r"Run (\S+) failed"), [])


if __name__ == "__main__":
    unittest.main()
