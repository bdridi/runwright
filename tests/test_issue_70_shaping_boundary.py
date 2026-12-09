"""Reproduction of #70: a shaping session implements code instead of framing.

Director's decision (2026-12-05): the shaping / building boundary is a written rule, where a shaping agent
reads it (the repo's AGENTS.md, the `shape` skill, the product and architect roles). No hook. The test checks that each
of these texts carries the rule: while shaping, never edit code, tests or config nor create a
branch; saying what should be done is a decision to frame, not an order to build."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEXTES = {
    "AGENTS.md": ROOT / "AGENTS.md",
    "skill shape": ROOT / "skills" / "shape" / "SKILL.md",
    "rôle product": ROOT / "skills" / "product" / "SKILL.md",
    "rôle architect": ROOT / "skills" / "architect" / "SKILL.md",
}


def _paragraphs_about_shaping(texte: str) -> list[str]:
    """The paragraphs (or list items) that talk about shaping, in lowercase."""
    blocs = re.split(r"\n\s*\n|\n(?=\s*(?:[-*]|\d+\.)\s)", texte)
    return [bloc.lower() for bloc in blocs if "shaping" in bloc.lower()]


def _carries_the_boundary(bloc: str) -> bool:
    """The block forbids, while shaping, code, tests, config and branches, and says that a
    "we should" is to be framed, not built."""
    interdit = "never" in bloc and all(mot in bloc for mot in ("code", "test", "config", "branch"))
    a_cadrer = "frame" in bloc and "build" in bloc and ("not an order" in bloc or "never an order" in bloc)
    return interdit and a_cadrer


class TestShapingBuildingBoundary(unittest.TestCase):
    def test_each_text_read_while_shaping_carries_the_shaping_building_boundary(self):
        manquants = [nom for nom, chemin in TEXTES.items()
                     if not any(_carries_the_boundary(bloc)
                                for bloc in _paragraphs_about_shaping(chemin.read_text(encoding="utf-8")))]
        self.assertEqual([], manquants,
                         "the shaping/building boundary rule is missing from: " + ", ".join(manquants))


if __name__ == "__main__":
    unittest.main()
