"""Whether an agent tool trusts a folder: read in the tool's own file, never written (ADR 0011, decision 7).

Everything happens in a temporary home: the real `~/.claude.json` is never read."""

import json
import subprocess
import tempfile
import unicodedata
import unittest
from pathlib import Path

from runwright import tool_trust


class TrustCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.home = self.root / "home"
        self.home.mkdir()
        self.file = self.home / ".claude.json"
        self.repo = self.root / "orchard"
        self.repo.mkdir()

    def trust(self, *folders, accepted=True) -> None:
        self.file.write_text(json.dumps({"projects": {str(folder): {"hasTrustDialogAccepted": accepted}
                                                      for folder in folders}}))

    def status(self, folder=None, cli="claude", environ=None) -> str:
        """The answer; the file is the same after it, to the byte and to the instant."""
        before = self._file_state()
        found = tool_trust.status(cli, str(folder or self.repo), home=self.home, environ=environ or {})
        self.assertEqual(self._file_state(), before)
        return found

    def _file_state(self):
        return (self.file.read_bytes(), self.file.stat().st_mtime_ns) if self.file.is_file() else None


class TrustedTest(TrustCase):
    def test_c5_a_folder_the_tool_has_accepted_is_trusted(self):
        self.trust(self.repo)
        self.assertEqual(self.status(), "trusted")

    def test_a_folder_reached_by_a_link_is_trusted_by_its_real_path(self):
        link = self.root / "link"
        link.symlink_to(self.repo)
        self.trust(self.repo)
        self.assertEqual(self.status(link), "trusted")

    def test_c5_a_worktree_is_trusted_by_its_main_repository(self):
        self._git("init", "-q")
        self._git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "first")
        self._git("worktree", "add", "-q", str(self.root / "elsewhere" / "feat-1"))
        self.trust(self.repo)
        self.assertEqual(self.status(self.root / "elsewhere" / "feat-1"), "trusted")

    def test_a_worktree_with_a_relative_link_is_trusted_by_its_main_repository(self):
        worktree = self.root / "feat-1"
        worktree.mkdir()
        (worktree / ".git").write_text("gitdir: ../orchard/.git/worktrees/feat-1\n")
        self.trust(self.repo)
        self.assertEqual(self.status(worktree), "trusted")

    def test_a_folder_inside_a_repository_is_trusted_by_its_root(self):
        self._git("init", "-q")
        (self.repo / "api").mkdir()
        self.trust(self.repo)
        self.assertEqual(self.status(self.repo / "api"), "trusted")

    def test_an_accented_path_is_found_however_it_is_composed(self):
        folder = self.root / unicodedata.normalize("NFD", "été")
        folder.mkdir()
        self.trust(unicodedata.normalize("NFC", str(folder)))
        self.assertEqual(self.status(folder), "trusted")

    def _git(self, *args) -> None:
        subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True)


class UntrustedTest(TrustCase):
    def test_c5_a_folder_the_tool_has_not_accepted_is_untrusted(self):
        self.trust(self.root / "another")
        self.assertEqual(self.status(), "untrusted")
        self.trust(self.repo, accepted=False)
        self.assertEqual(self.status(), "untrusted")

    def test_the_trust_of_a_parent_folder_does_not_reach_a_repository(self):
        """Seen with Claude Code 2.1.355: it asks its question again."""
        self.trust(self.root)
        self.assertEqual(self.status(), "untrusted")


class UnknownTest(TrustCase):
    def test_a_missing_file_says_nothing(self):
        self.assertEqual(self.status(), "unknown")

    def test_a_file_of_another_shape_says_nothing(self):
        for text in ("{", "[]", "{}", '{"projects": []}', b"\xff\xfe".decode("latin-1")):
            with self.subTest(text=text):
                self.file.write_text(text, encoding="latin-1")
                self.assertEqual(self.status(), "unknown")

    def test_an_entry_of_another_shape_is_not_a_trust(self):
        self.file.write_text(json.dumps({"projects": {str(self.repo): "yes"}}))
        self.assertEqual(self.status(), "untrusted")

    def test_an_unreadable_file_says_nothing(self):
        self.file.mkdir()
        self.assertEqual(self.status(), "unknown")

    def test_a_moved_configuration_says_nothing(self):
        self.trust(self.repo)
        self.assertEqual(self.status(environ={"CLAUDE_CONFIG_DIR": "/elsewhere"}), "unknown")

    def test_another_tool_says_nothing(self):
        self.trust(self.repo)
        self.assertEqual(self.status(cli="codex"), "unknown")


class RequiredTest(unittest.TestCase):
    def test_each_tool_of_the_roles_is_required_on_each_repository_once(self):
        config = {"project_dir": "/work/orchard", "repos": [{"name": "specs", "path": "/work/orchard"},
                                                            {"name": "api", "path": "../api"}, {"name": "lost"}],
                  "roles": {"product": {}, "developer": {"cli": "codex"}, "reviewer": {"cli": "claude"}}}
        self.assertEqual(tool_trust.required(config), [
            ("claude", "specs", "/work/orchard"), ("codex", "specs", "/work/orchard"),
            ("claude", "api", "/work/api"), ("codex", "api", "/work/api")])

    def test_a_project_without_repositories_is_its_own_folder(self):
        self.assertEqual(tool_trust.required({"project_dir": "/work/orchard", "roles": {"product": {}}}),
                         [("claude", "orchard", "/work/orchard")])


if __name__ == "__main__":
    unittest.main()
