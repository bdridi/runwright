"""Nothing a machine installs and nothing a new director reads names Orca, which Runwright left (ADR 0009).

History keeps the name: `release.md`, `docs/adr/`, `docs/vision-2026-11-30.md`, `specs/`, `changes/`, and the tests that
recount an incident.
"""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PRODUCT = ("bin", "plugins", ".claude-plugin", ".runwright", "tools",
           "README.md", "AGENTS.md", "docs/getting-started.md", "docs/operating.md", "docs/architecture.md",
           "docs/vision.md")
NOT_OURS = ("vendor", "__pycache__")  # third-party files (minified code holds any four letters), compiled files
HISTORY = "release.md"


class NoOrcaTest(unittest.TestCase):
    def test_c1_c3_nothing_in_the_product_names_orca(self):
        naming = [str(path.relative_to(ROOT)) for name in PRODUCT for path in _files(ROOT / name) if _names_orca(path)]
        self.assertEqual([], naming)

    def test_every_part_of_the_product_is_read(self):
        self.assertEqual([], [name for name in PRODUCT if not _files(ROOT / name)])


def _files(place: Path) -> list[Path]:
    """The files of a folder, or the file itself; a linked folder is read where it really is."""
    found = [place] if place.is_file() else sorted(place.rglob("*"))
    return [path for path in found if path.is_file() and path.name != HISTORY
            and not set(NOT_OURS) & set(path.relative_to(ROOT).parts)]


def _names_orca(path: Path) -> bool:
    return "orca" in f"{path.relative_to(ROOT)}\n{path.read_text(encoding='utf-8', errors='replace')}".lower()


if __name__ == "__main__":
    unittest.main()
