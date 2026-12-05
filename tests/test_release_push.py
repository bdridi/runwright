"""Le push du workflow `release` (#101) : `main` et le tag partent ensemble ou pas du tout.

On rejoue la ligne `git push` de `.github/workflows/release.yml` contre un dépôt nu local dont `main` a avancé
entre-temps (un autre merge) : le push de `main` est refusé, le tag ne doit pas rester seul sur le remote.
"""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

WORKFLOW = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "release.yml"
VERSION = "9.9.9"


def _git(cwd: Path, *args: str) -> str:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    return subprocess.run(["git", *args], cwd=cwd, env=env, check=True, capture_output=True, text=True).stdout


def _push_line() -> str:
    """La commande de push telle que le workflow l'écrit."""
    lines = [line.strip() for line in WORKFLOW.read_text().splitlines() if line.strip().startswith("git push")]
    assert len(lines) == 1, lines
    return lines[0]


class TestPushDeLaRelease(unittest.TestCase):
    def setUp(self):
        root = Path(tempfile.mkdtemp())
        self.remote, self.runner, self.other = root / "remote.git", root / "runner", root / "other"
        _git(root, "init", "--bare", "-b", "main", str(self.remote))
        _git(root, "clone", str(self.remote), str(self.other))
        _git(self.other, "commit", "--allow-empty", "-m", "base")
        _git(self.other, "push", "origin", "HEAD:main")
        _git(root, "clone", str(self.remote), str(self.runner))

    def _main_moved_meanwhile(self):
        _git(self.other, "commit", "--allow-empty", "-m", "another merge")
        _git(self.other, "push", "origin", "HEAD:main")

    def _release_commit_and_tag(self):
        _git(self.runner, "commit", "--allow-empty", "-m", f"chore: release {VERSION}")
        _git(self.runner, "tag", f"v{VERSION}")

    def test_un_push_refuse_sur_main_ne_laisse_aucun_tag_orphelin(self):
        self._release_commit_and_tag()
        self._main_moved_meanwhile()
        pushed = subprocess.run(["bash", "-c", _push_line()], cwd=self.runner, capture_output=True, text=True,
                                env={**os.environ, "VERSION": VERSION, "GIT_CONFIG_GLOBAL": os.devnull})
        self.assertNotEqual(pushed.returncode, 0, "main a avancé : le push doit être refusé")
        self.assertEqual(_git(self.remote, "tag", "--list", f"v{VERSION}").strip(), "",
                         f"tag v{VERSION} left on the remote after main was refused: {_push_line()}")


if __name__ == "__main__":
    unittest.main()
