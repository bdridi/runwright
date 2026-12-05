"""Reproduction de #70 : une session de shaping implémente du code au lieu de cadrer.

Décision du director (2026-12-05) : la frontière shaping / building est une règle écrite, là où un agent de shaping
la lit (AGENTS.md du repo, le skill `shape`, les rôles product et architect). Pas de hook. Le test vérifie que chacun
de ces textes porte la règle : pendant le shaping, ne jamais modifier le code, les tests, la config ni créer de
branche ; dire ce qui devrait être fait est une décision à cadrer, pas un ordre de construire."""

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


def _paragraphes_sur_le_shaping(texte: str) -> list[str]:
    """Les paragraphes (ou items de liste) qui parlent du shaping, en minuscules."""
    blocs = re.split(r"\n\s*\n|\n(?=\s*(?:[-*]|\d+\.)\s)", texte)
    return [bloc.lower() for bloc in blocs if "shaping" in bloc.lower()]


def _porte_la_frontiere(bloc: str) -> bool:
    """Le bloc interdit, pendant le shaping, le code, les tests, la config et les branches, et dit qu'un
    « il faudrait » est à cadrer, pas à construire."""
    interdit = "never" in bloc and all(mot in bloc for mot in ("code", "test", "config", "branch"))
    a_cadrer = "frame" in bloc and "build" in bloc and ("not an order" in bloc or "never an order" in bloc)
    return interdit and a_cadrer


class TestFrontiereShapingBuilding(unittest.TestCase):
    def test_chaque_texte_lu_en_shaping_porte_la_frontiere_shaping_building(self):
        manquants = [nom for nom, chemin in TEXTES.items()
                     if not any(_porte_la_frontiere(bloc)
                                for bloc in _paragraphes_sur_le_shaping(chemin.read_text(encoding="utf-8")))]
        self.assertEqual([], manquants,
                         "the shaping/building boundary rule is missing from: " + ", ".join(manquants))


if __name__ == "__main__":
    unittest.main()
