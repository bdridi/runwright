import unittest
from pathlib import Path

DEVELOPER = Path(__file__).resolve().parent.parent / "skills" / "developer"


def section(file: str, heading: str) -> str:
    text = (DEVELOPER / file).read_text(encoding="utf-8")
    return text.partition(f"## {heading}\n")[2].split("\n## ")[0]


class DeveloperTestRhythmTest(unittest.TestCase):
    """bdridi/runwright#303: a targeted test per task, the whole suite once before the report."""

    def assert_says(self, text: str, *rules: str):
        for rule in rules:
            with self.subTest(rule=rule):
                self.assertIn(rule, text)

    def test_each_task_runs_a_targeted_test_never_the_whole_suite(self):
        self.assert_says(section("method.md", "Each task"),
                         "**targeted test**", "the test of the task and its neighbours",
                         "the command the repo's `AGENTS.md` gives", "Never the whole suite between two tasks.")

    def test_the_whole_suite_runs_once_after_the_last_task(self):
        self.assert_says(section("method.md", "Before the report"),
                         "After the last task, run the **whole suite** once", "`proof` in `[[repos]]`",
                         "`[proof] command`", "`.runwright/config.toml`", "Nothing more", "end-to-end tests",
                         "fix it now", "until it is green", "code you did not touch: say so in your report")

    def test_a_rejected_review_keeps_the_same_rhythm(self):
        self.assert_says(section("method.md", "After a rejected review"),
                         "a targeted test per point", "the whole suite once before you hand back")

    def test_the_core_leaves_the_decision_to_the_proof(self):
        finish = section("SKILL.md", "Finish")
        self.assert_says(finish, "The proof runs after you and decides, whatever your own runs showed",
                         "`fix(<ID>): <what>`", "red on code you did not touch")


if __name__ == "__main__":
    unittest.main()
