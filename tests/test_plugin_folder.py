"""What the plugin's folder holds: only what runs (specs/features/plugin-ships-only-what-runs.md, ADR 0012)."""

import os
import shutil
import subprocess
import sys
import tempfile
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
# what of the plugin must not come back at the root of the repository
MOVED = ("runwright", "skills", "config", "workflows", "bin/runwright", ".claude-plugin/plugin.json", "release.md")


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
    return [path.relative_to(folder).as_posix() for path in _files(folder) if not _may_ship(path, folder)]


def _may_ship(path: Path, folder: Path) -> bool:
    relative = PurePosixPath(path.relative_to(folder).as_posix())
    a_test = relative.name.startswith("test_") or "tests" in relative.parts
    return not path.is_symlink() and not a_test and any(relative.full_match(pattern) for pattern in SHIPPED)


def _back_at_the_root(root: Path) -> list[str]:
    """The files of the plugin found at the root: a clone's ignored leftovers are not some."""
    found = []
    for place in (root / name for name in MOVED):
        found += [place] if place.is_symlink() or place.is_file() else _files(place)
    return sorted(path.relative_to(root).as_posix() for path in found)


class ShippedFolderTest(unittest.TestCase):
    def test_the_folder_holds_only_what_runs(self):
        """@plugin-ships-only-what-runs-C1"""
        self.assertEqual([], _strays(PLUGIN))

    def test_the_folder_takes_less_than_4_mb(self):
        """@plugin-ships-only-what-runs-C1"""
        self.assertLess(sum(path.stat().st_size for path in _files(PLUGIN)), MAX_BYTES)


class GuardTest(unittest.TestCase):
    """The guard on temporary trees: what a pull request could bring is named (@plugin-ships-only-what-runs-C4)."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tree = Path(folder.name)

    def plant(self, *names: str) -> None:
        for name in names:
            path = self.tree / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("x")

    def test_a_spec_a_test_or_a_screenshot_is_named(self):
        planted = ["runwright/test_engine.py", "runwright/tests/helpers.py", "skills/developer/spec.md",
                   "specs/features/a.md", "runwright/dashboard/screenshot.png"]
        self.plant("runwright/engine.py", *planted)
        self.assertEqual(sorted(planted), sorted(_strays(self.tree)))

    def test_a_link_is_named_even_where_a_file_would_ship(self):
        self.plant("LICENSE")
        (self.tree / "config").mkdir()
        os.symlink("../LICENSE", self.tree / "config" / "other.toml")
        os.symlink("..", self.tree / "workflows")
        self.assertEqual(["config/other.toml", "workflows"], _strays(self.tree))

    def test_a_plugin_folder_back_at_the_root_is_named(self):
        back = ["runwright/engine.py", "skills/developer/SKILL.md", "config/default.toml", "workflows/build.yaml",
                "bin/runwright", ".claude-plugin/plugin.json", "release.md"]
        self.plant("bin/release", ".claude-plugin/marketplace.json", "plugins/runwright/release.md", *back)
        self.assertEqual(sorted(back), _back_at_the_root(self.tree))

    def test_a_link_at_the_root_towards_the_moved_folders_is_named(self):
        os.symlink("plugins/runwright/skills", self.tree / "skills")
        self.assertEqual(["skills"], _back_at_the_root(self.tree))

    def test_what_python_left_in_a_clone_that_ran_before_the_move_is_not(self):
        self.plant("runwright/__pycache__/engine.cpython-315.pyc", "config/.DS_Store")
        self.assertEqual([], _back_at_the_root(self.tree))

    def test_the_repository_has_no_plugin_folder_at_its_root(self):
        self.assertEqual([], _back_at_the_root(PLUGIN.parent.parent))


class InstalledAloneTest(unittest.TestCase):
    """The folder copied alone, run with no way back to the repository: nothing it needs is outside it."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name).resolve()
        self.copy, self.home, self.project = root / "plugin", root / "home", root / "project"
        shutil.copytree(PLUGIN, self.copy, ignore=shutil.ignore_patterns(*IGNORED))
        self.home.mkdir()
        self.project.mkdir()

    def run_alone(self, *arguments, cwd: Path) -> str:
        """The output of this Python run on `arguments`, which must succeed; no variable leads it elsewhere."""
        env = {name: value for name, value in os.environ.items()
               if name != "PYTHONPATH" and not name.startswith("RUNWRIGHT_")}
        env |= {"HOME": str(self.home), "RUNWRIGHT_HOME": str(self.home / ".runwright")}
        done = subprocess.run([sys.executable, *arguments], cwd=cwd, env=env, capture_output=True, text=True,
                              timeout=60)
        self.assertEqual(0, done.returncode, done.stderr)
        return done.stdout

    def runwright(self, *arguments: str) -> str:
        return self.run_alone(str(self.copy / "bin" / "runwright"), *arguments, cwd=self.project)

    def test_every_module_of_the_copy_imports(self):
        """@plugin-ships-only-what-runs-C2"""
        modules = [".".join(path.relative_to(self.copy).with_suffix("").parts).removesuffix(".__init__")
                   for path in sorted((self.copy / "runwright").rglob("*.py")) if path.stem != "__main__"]
        script = ("import importlib, sys\n"
                  "for name in sys.argv[1:]: print(importlib.import_module(name).__file__)")
        imported = self.run_alone("-c", script, *modules, cwd=self.copy).splitlines()
        self.assertEqual([], [file for file in imported if not Path(file).is_relative_to(self.copy)])

    def test_the_read_only_commands_run_from_the_copy(self):
        """@plugin-ships-only-what-runs-C2"""
        for command in (["--help"], ["workflows"], ["status"], ["config", "--effective"]):
            with self.subTest(command=command):
                self.runwright(*command)
        instructions = self.runwright("instructions", "--role", "architect")
        for file in ("SKILL.md", "method.md"):
            self.assertIn(str(self.copy / "skills" / "architect" / file), instructions)

    def test_the_upgrade_finds_its_version_and_its_notes_in_the_copy(self):
        """@plugin-ships-only-what-runs-C3: each of the three hides a missing file behind an empty answer."""
        script = ("from runwright import config\n"
                  "from runwright.dashboard import server\n"
                  "print(bool(config.plugin_version()), bool(server._plugin_version()), bool(config.release_notes()))")
        self.assertEqual("True True True\n", self.run_alone("-c", script, cwd=self.copy))


if __name__ == "__main__":
    unittest.main()
