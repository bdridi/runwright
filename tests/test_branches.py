"""Les noms de branche : un préfixe par type d'issue, pris dans la table `[branches]` en couches."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from runwright import actions, branches, effective
from runwright.config import load_config
from tests.test_actions import _ctx, _Issue

TITLE = "Captain card: meet the mission's captain"
SLUG = "captain-card-meet-the-mission-s-captain"


class _Layers(unittest.TestCase):
    """Une machine et un projet jetables, dont chaque test écrit la config."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home, self.project = Path(folder.name, "home"), Path(folder.name, "project")
        self.home.mkdir()
        (self.project / ".runwright").mkdir(parents=True)
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def config(self, machine: str = "", project: str = "") -> dict:
        (self.home / "config.toml").write_text(machine)
        (self.project / ".runwright" / "config.toml").write_text(project)
        return {**load_config(str(self.project)), "project_dir": str(self.project)}

    def branch(self, config: dict, issue_type: str | None, number: int = 148) -> str:
        ctx = _ctx(config, issue=number)
        ctx.ports.code_host.issues[number] = _Issue(number, TITLE, type=issue_type)
        actions.worktree(ctx)
        return ctx.state.context["repos"]["app"]["branch"]


class DefaultTableTest(_Layers):
    def test_c1_la_branche_d_un_building_prend_le_prefixe_de_son_type(self):
        config = self.config()
        for issue_type, prefix in (("Feature", "feat"), ("Bug", "fix"), ("Task", "chore"), ("Spike", "spike")):
            with self.subTest(issue_type):
                self.assertEqual(f"{prefix}/148-{SLUG}", self.branch(config, issue_type))

    def test_c1_sans_type_ou_d_un_type_inconnu_la_branche_est_chore(self):
        config = self.config()
        for issue_type in (None, "Epic"):
            with self.subTest(issue_type):
                self.assertEqual(f"chore/148-{SLUG}", self.branch(config, issue_type))


class ShapingTest(_Layers):
    def test_c3_un_shaping_est_prefixe_shape_quel_que_soit_le_type_de_l_issue(self):
        config = self.config(project='[branches]\nFeature = "feature"\n')
        for issue_type, number in (("Opportunity", 124), ("Feature", 60)):
            with self.subTest(issue_type):
                ctx = _ctx(config, issue=number, family="shaping")
                ctx.ports.code_host.issues[number] = _Issue(number, TITLE, type=issue_type)
                actions.worktree(ctx)
                self.assertEqual(f"shape/{number}-{SLUG}", ctx.state.context["repos"]["app"]["branch"])


class LayeredTableTest(_Layers):
    MACHINE = '[branches]\nTask = "task"\n'
    PROJECT = '[branches]\nBug = "bugfix"\n'

    def test_c2_la_machine_et_le_projet_remplacent_le_plugin_cle_par_cle(self):
        config = self.config(self.MACHINE, self.PROJECT)
        for issue_type, prefix in (("Task", "task"), ("Bug", "bugfix"), ("Feature", "feat")):
            with self.subTest(issue_type):
                self.assertEqual(f"{prefix}/148-{SLUG}", self.branch(config, issue_type))

    def test_c2_la_config_effective_dit_la_couche_de_chaque_prefixe(self):
        self.config(self.MACHINE, self.PROJECT)
        found = {entry.key: (entry.value, entry.layer) for entry in effective.layered(str(self.project), None)}
        self.assertEqual([("task", "machine"), ("bugfix", "project"), ("feat", "plugin")],
                         [found[f"branches.{key}"] for key in ("Task", "Bug", "Feature")])


class ExistingBranchTest(_Layers):
    OLD = "runwright/150-captain-card"

    def resumed(self, repo: str):
        ctx = _ctx(self.config(), issue=150, context={"repos": {"app": {"branch": self.OLD}}})
        ctx.repo = {"name": repo, "path": f"/{repo}"}
        actions.worktree(ctx)
        return ctx

    def test_c4_un_run_repris_garde_sa_branche(self):
        self.assertEqual(self.OLD, self.resumed("app").state.context["repos"]["app"]["branch"])

    def test_c4_un_repo_entre_en_jeu_apres_prend_la_branche_du_run(self):
        ctx = self.resumed("web")
        self.assertEqual([("/web", self.OLD)], ctx.ports.orchestrator.created)


class InvalidPrefixTest(_Layers):
    def test_c5_un_prefixe_invalide_est_refuse_sans_creer_de_branche(self):
        for value in ("my fix", "", "a..b", "fix/", "/fix", ".fix", "fix.", "a//b", "a/.b", "-fix", "a.lock"):
            with self.subTest(value):
                ctx = _ctx(self.config(project=f'[branches]\nBug = "{value}"\n'))
                ctx.ports.code_host.issues[42] = _Issue(42, TITLE, type="Bug")
                with self.assertRaises(branches.InvalidPrefix) as refusal:
                    actions.worktree(ctx)
                self.assertEqual(f'invalid branch prefix "{value}" for branches.Bug (project): '
                                 "use letters, digits, '.', '_', '-' or an inner '/'", str(refusal.exception))
                self.assertEqual([], ctx.ports.orchestrator.created)

    def test_c5_une_barre_interieure_et_les_signes_permis_passent(self):
        config = self.config(project='[branches]\nBug = "team/bug_fix-1.x"\n')
        self.assertEqual(f"team/bug_fix-1.x/148-{SLUG}", self.branch(config, "Bug"))

    def test_c5_le_refus_nomme_la_couche_qui_donne_la_valeur(self):
        config = self.config(machine='[branches]\n"*" = "my work"\n')
        self.assertEqual(['invalid branch prefix "my work" for branches.* (machine): '
                          "use letters, digits, '.', '_', '-' or an inner '/'"], branches.errors(config))
