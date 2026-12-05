"""Le push du workflow `release` (#101) : `main` et le tag partent ensemble ou pas du tout.

On rejoue la ligne `git push` de `.github/workflows/release.yml` contre un dépôt nu local dont `main` a avancé
entre-temps (un autre merge) : le push de `main` est refusé, le tag ne doit pas rester seul sur le remote.
"""

import os
import subprocess
import tempfile
import textwrap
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


def _step_script() -> str:
    """Le bloc `run:` de l'étape « Commit, tag and publish », tel que CI l'exécute."""
    step = WORKFLOW.read_text().split("- name: Commit, tag and publish\n", 1)[1]
    return textwrap.dedent(step.split("run: |\n", 1)[1])


class _DepotDeRelease(unittest.TestCase):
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

class TestPushDeLaRelease(_DepotDeRelease):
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


class TestEtapeDePublication(_DepotDeRelease):
    """Le script entier de l'étape, avec un faux `gh` sur le PATH."""

    def setUp(self):
        super().setUp()
        root = self.remote.parent
        self.gh_calls = root / "gh-calls"
        gh = root / "bin" / "gh"
        gh.parent.mkdir()
        gh.write_text(f'#!/bin/sh\necho "$@" >> "{self.gh_calls}"\n')
        gh.chmod(0o755)
        self.env = {**os.environ, "PATH": f"{gh.parent}{os.pathsep}{os.environ['PATH']}", "VERSION": VERSION,
                    "RUNNER_TEMP": str(root), "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        self._what_bin_release_wrote()

    def _what_bin_release_wrote(self):
        for name in (".claude-plugin/plugin.json", "release.md", "changes/README.md"):
            path = self.runner / name
            path.parent.mkdir(exist_ok=True)
            path.write_text(f"{VERSION}\n")

    def _publish(self):
        # `bash -e` : le shell par défaut d'une étape GitHub Actions.
        return subprocess.run(["bash", "-e", "-c", _step_script()], cwd=self.runner, env=self.env,
                              capture_output=True, text=True)

    def _remote_tag(self) -> str:
        return _git(self.remote, "tag", "--list", f"v{VERSION}").strip()

    def test_main_a_avance_la_release_est_laissee_au_run_suivant(self):
        self._main_moved_meanwhile()
        published = self._publish()
        self.assertEqual(published.returncode, 0, published.stderr)
        self.assertEqual(self._remote_tag(), "")
        self.assertFalse(self.gh_calls.exists(), "gh must not be called")
        self.assertIn("::notice::main moved during the release; the next release run will release these fragments",
                      published.stdout)

    def test_un_push_refuse_sans_que_main_ait_avance_fait_echouer_le_run(self):
        hook = self.remote / "hooks" / "pre-receive"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)
        published = self._publish()
        self.assertEqual(published.returncode, 1, published.stdout + published.stderr)
        self.assertEqual(self._remote_tag(), "")
        self.assertFalse(self.gh_calls.exists(), "gh must not be called")

    def test_main_et_tag_pousses_puis_release_github_creee_une_fois(self):
        published = self._publish()
        self.assertEqual(published.returncode, 0, published.stderr)
        self.assertEqual(_git(self.remote, "rev-parse", "main"), _git(self.remote, "rev-parse", f"v{VERSION}"))
        self.assertEqual(_git(self.remote, "log", "-1", "--format=%s", "main").strip(), f"chore: release {VERSION}")
        calls = self.gh_calls.read_text().splitlines()
        self.assertEqual(len(calls), 1, calls)
        self.assertTrue(calls[0].startswith(f"release create v{VERSION} "), calls[0])


if __name__ == "__main__":
    unittest.main()
