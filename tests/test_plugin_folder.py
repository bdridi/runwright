"""What the plugin's folder holds: only what runs (specs/features/plugin-ships-only-what-runs.md, ADR 0012)."""

import os
import unittest
from pathlib import Path, PurePosixPath

from tests import PLUGIN

# the closed list of what a user receives: a new kind of file is added here on purpose
SHIPPED = (".claude-plugin/plugin.json", "LICENSE", "release.md", "bin/runwright", "bin/runwright-launcher",
           "config/*.toml", "runwright/**/*.py", "runwright/dashboard/index.html",
           "runwright/dashboard/vendor/*/*.woff2", "runwright/dashboard/vendor/*/OFL.txt",
           "skills/*/SKILL.md", "skills/*/method.md", "workflows/*.yaml")
# left by running Runwright or by the Finder, never committed
IGNORED = {"__pycache__", ".DS_Store"}
MAX_BYTES = 4 * 1024 * 1024


def _files(folder: Path) -> list[Path]:
    """Every file and every link under the folder; a link is not followed."""
    found = []
    for parent, folders, names in os.walk(folder):
        folders[:] = [name for name in folders if name not in IGNORED]
        links = [name for name in folders if Path(parent, name).is_symlink()]
        found += [Path(parent, name) for name in [*names, *links] if name not in IGNORED]
    return sorted(found)


def _strays(folder: Path) -> list[str]:
    """What the folder holds and must not ship."""
    return [path.relative_to(folder).as_posix() for path in _files(folder)
            if not _is_shipped(PurePosixPath(path.relative_to(folder).as_posix()))]


def _is_shipped(relative: PurePosixPath) -> bool:
    return any(relative.full_match(pattern) for pattern in SHIPPED)


class ShippedFolderTest(unittest.TestCase):
    def test_the_folder_holds_only_what_runs(self):
        """@plugin-ships-only-what-runs-C1"""
        self.assertEqual([], _strays(PLUGIN))

    def test_the_folder_takes_less_than_4_mb(self):
        """@plugin-ships-only-what-runs-C1"""
        self.assertLess(sum(path.stat().st_size for path in _files(PLUGIN)), MAX_BYTES)


if __name__ == "__main__":
    unittest.main()
