"""Le core et la méthode d'un rôle, puis les fichiers que les couches y ajoutent (ADR 0002, bdridi/runwright#127)."""

import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from runwright.instructions import RoleFile, describe, role_files
from runwright.philosophy import section

ROOT = Path(__file__).resolve().parent.parent
RUN_ROLES = ("product", "architect", "developer", "diagnoser", "reviewer")
SKILLS = (*RUN_ROLES, "first-mate", "captain")
METHOD_LINE = "Your method, the way you work, is in the file your prompt names; read it before you start."


def shipped(skill: str, name: str) -> Path:
    return ROOT / "skills" / skill / name


def headings(path: Path) -> set[str]:
    """Les titres de niveau 2 à 6 d'un fichier, hors blocs de code."""
    found, fenced = set(), False
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip().startswith(("```", "~~~")):
            fenced = not fenced
        elif not fenced and (title := re.match(r"#{2,6} (.+)", line)):
            found.add(title[1].strip().casefold())
    return found


class CoucheTestCase(unittest.TestCase):
    """Une machine et un projet sans aucun fichier de rôle."""

    def setUp(self):
        self.home, self.project = self.folder(), self.folder()
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def folder(self) -> Path:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Path(folder.name)

    def files(self, role: str) -> list[RoleFile]:
        return role_files(role, role, str(self.project))

    def machine_file(self, name: str) -> Path:
        return self.write(self.home / "roles" / name)

    def project_file(self, name: str) -> Path:
        return self.write(self.project / ".runwright" / "roles" / name)

    def write(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"# {path.name}\n")
        return path


class CoreEtMethodeLivresTest(CoucheTestCase):
    def test_sans_fichier_de_couche_chaque_role_lit_son_core_puis_la_methode_du_plugin(self):
        for skill in SKILLS:
            with self.subTest(skill=skill):
                self.assertEqual([RoleFile("core", "plugin", shipped(skill, "SKILL.md")),
                                  RoleFile("method", "plugin", shipped(skill, "method.md"))], self.files(skill))

    def test_le_core_et_la_methode_ne_partagent_aucun_titre(self):
        for skill in SKILLS:
            with self.subTest(skill=skill):
                self.assertEqual(set(), headings(shipped(skill, "SKILL.md")) & headings(shipped(skill, "method.md")))

    def test_le_core_d_un_role_de_run_dit_ou_est_sa_methode(self):
        for role in RUN_ROLES:
            with self.subTest(role=role):
                self.assertIn(METHOD_LINE, shipped(role, "SKILL.md").read_text(encoding="utf-8"))

    def test_la_description_nomme_le_skill_du_core_puis_ce_qu_il_faut_lire(self):
        self.assertEqual(f"Core: the skill /runwright:developer ({shipped('developer', 'SKILL.md')})\n"
                         f"Read your method before you start: {shipped('developer', 'method.md')}\n"
                         f"{section('developer', str(self.project))}",
                         describe("developer", "developer", str(self.project)))


class CouchesTest(CoucheTestCase):
    def test_un_override_remplace_la_methode_et_un_extend_s_y_ajoute(self):
        override = self.project_file("developer.override.md")
        extend = self.machine_file("developer.extend.md")
        self.assertEqual([RoleFile("core", "plugin", shipped("developer", "SKILL.md")),
                          RoleFile("method", "project", override), RoleFile("extend", "machine", extend)],
                         self.files("developer"))

    def test_seul_l_override_de_la_couche_la_plus_forte_est_lu(self):
        self.machine_file("developer.override.md")
        override = self.project_file("developer.override.md")
        self.assertEqual([RoleFile("core", "plugin", shipped("developer", "SKILL.md")),
                          RoleFile("method", "project", override)], self.files("developer"))

    def test_l_ancien_fichier_de_role_est_un_extend(self):
        extend = self.machine_file("developer.md")
        self.assertEqual([RoleFile("core", "plugin", shipped("developer", "SKILL.md")),
                          RoleFile("method", "plugin", shipped("developer", "method.md")),
                          RoleFile("extend", "machine", extend)], self.files("developer"))

    def test_les_extends_vont_de_la_machine_au_projet_l_ancien_nom_d_abord(self):
        names = ("developer.md", "developer.extend.md")
        machine = [self.machine_file(name) for name in names]
        project = [self.project_file(name) for name in names]
        self.assertEqual([RoleFile("extend", "machine", path) for path in machine]
                         + [RoleFile("extend", "project", path) for path in project], self.files("developer")[2:])


if __name__ == "__main__":
    unittest.main()
