"""Reproduction of #70: a shaping session implements code instead of framing.

Director's decision (2026-12-05): the shaping / building boundary is a written rule, where a shaping agent
reads it (the repo's AGENTS.md, the `shape` skill, the product and architect roles). No hook. The test checks that each
of these texts carries the rule: while shaping, never edit code, tests or config nor create a
branch; saying what should be done is a decision to frame, not an order to build."""

import re
import unittest
from pathlib import Path

from tests import PLUGIN

ROOT = Path(__file__).resolve().parent.parent
TEXTS = {
    "AGENTS.md": ROOT / "AGENTS.md",
    "skill shape": PLUGIN / "skills" / "shape" / "SKILL.md",
    "product role": PLUGIN / "skills" / "product" / "SKILL.md",
    "architect role": PLUGIN / "skills" / "architect" / "SKILL.md",
}


def _paragraphs_about_shaping(text: str) -> list[str]:
    """The paragraphs (or list items) that talk about shaping, in lowercase."""
    blocks = re.split(r"\n\s*\n|\n(?=\s*(?:[-*]|\d+\.)\s)", text)
    return [block.lower() for block in blocks if "shaping" in block.lower()]


def _carries_the_boundary(block: str) -> bool:
    """The block forbids, while shaping, code, tests, config and branches, and says that a
    "we should" is to be framed, not built."""
    forbidden = "never" in block and all(word in block for word in ("code", "test", "config", "branch"))
    to_frame = "frame" in block and "build" in block and ("not an order" in block or "never an order" in block)
    return forbidden and to_frame


class TestShapingBuildingBoundary(unittest.TestCase):
    def test_each_text_read_while_shaping_carries_the_shaping_building_boundary(self):
        missing = [name for name, file_path in TEXTS.items()
                     if not any(_carries_the_boundary(block)
                                for block in _paragraphs_about_shaping(file_path.read_text(encoding="utf-8")))]
        self.assertEqual([], missing,
                         "the shaping/building boundary rule is missing from: " + ", ".join(missing))


if __name__ == "__main__":
    unittest.main()
