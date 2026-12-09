"""La preview d'un écran (#182) : une branche à elle, que l'issue désigne et que personne ne compare au pixel."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RULES = ROOT / "philosophy" / "rules"


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


class ReviewRuleTest(unittest.TestCase):
    def test_le_reviewer_juge_les_criteres_jamais_la_ressemblance(self):
        rule = _text(RULES / "R-preview-not-compared.md")
        self.assertIn("set: ux\nroles: [developer, reviewer]\n", rule)
        self.assertIn("never the likeness to the screenshots", rule)
        self.assertFalse((RULES / "R-preview-compared.md").exists())

    def test_la_regle_ux_nomme_la_regle_qui_existe(self):
        named = re.findall(r"R-[a-z-]+[a-z]", _text(ROOT / "skills" / "ux" / "SKILL.md"))
        self.assertEqual([], [rule for rule in named if not (RULES / f"{rule}.md").exists()])


if __name__ == "__main__":
    unittest.main()
