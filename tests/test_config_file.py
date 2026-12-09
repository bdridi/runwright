"""Tests du fichier de config commenté (#196) : tous les réglages des défauts, actifs seulement s'ils sont donnés, pour
un projet et pour la machine. Jamais le vrai `~/.runwright` : `RUNWRIGHT_HOME` est un dossier temporaire."""

import contextlib
import io
import os
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

from runwright import cli, config_file, effective, machine
from runwright.config import plugin_root
from tests.test_launch import make_ports

DEFAULTS = (plugin_root() / "config" / "default.toml").read_text(encoding="utf-8")

FLOWNEST = """\
# La config de FlowNest.
project = "FlowNestFR/flownest-specs"

[[repos]]
name = "specs"
path = "/work/flownest-specs"
role = "home"

[[repos]]
name = "api"
path = "/work/flownest-api"

[proof]
command = "make test"

[roles.reviewer]
model = "opus"
"""


class _TemporaryFolders(unittest.TestCase):
    """Une machine et un projet dans des dossiers temporaires."""

    def setUp(self):
        self.home = self._folder()
        self.project = self._folder()
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def _folder(self) -> Path:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Path(folder.name)

    def write_project_config(self, text: str) -> Path:
        path = self.project / ".runwright" / "config.toml"
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path


class ScenarioTest(_TemporaryFolders):
    def test_c1_un_projet_neuf_garde_son_actif_et_recoit_chaque_reglage_de_projet_commente(self):
        active = 'project = "acme/app"\n\n[proof]\ncommand = "make test"\n\n[philosophy]\nsets = ["tdd"]\n'
        path = self.write_project_config(active)
        with contextlib.redirect_stdout(io.StringIO()):
            code = cli.main(["config", "--complete", "--project-dir", str(self.project)])
        text = path.read_text(encoding="utf-8")
        self.assertEqual(0, code)
        self.assertEqual(tomllib.loads(active), tomllib.loads(text))
        self.assertIn("# lanes = 2                      # runs vivants de la famille par projet\n", text)
        self.assertIn("# [roles.developer]\n", text)
        self.assertNotIn("machine_lanes = 10", text)
        self.assertNotIn("[dashboard]", text)

    def test_c2_setup_ecrit_le_fichier_de_la_machine_quand_il_manque(self):
        report = self.setup_machine()
        path = self.home / "config.toml"
        text = path.read_text(encoding="utf-8")
        self.assertIn(f"{path}: created, every setting commented", report)
        self.assertTrue(text.startswith(config_file.MACHINE_PREAMBLE), text)
        self.assertEqual({}, tomllib.loads(text))
        self.assertIn("# machine_lanes = 10", text)
        self.assertIn("# [dashboard]\n", text)

    def test_c2_setup_laisse_intact_un_fichier_qui_existe(self):
        path = self.home / "config.toml"
        path.write_bytes(b'[projects.app]\r\nproject = "acme/app"')
        os.utime(path, ns=(0, 0))
        report = self.setup_machine()
        self.assertEqual((b'[projects.app]\r\nproject = "acme/app"', 0), (path.read_bytes(), path.stat().st_mtime_ns))
        self.assertIn(f"{path}: already there (left untouched; `runwright config --complete --machine` adds what it "
                      "lacks)", report)

    def setup_machine(self) -> list[str]:
        ports, config = make_ports()
        self.addCleanup(ports.store.close)
        return machine.setup(ports, config, launcher=self.project / "bin" / "runwright", path_env="")

    def test_c3_la_config_effective_ne_change_pas(self):
        path = self.write_project_config(FLOWNEST)
        before = effective.layered(str(self.project), None)
        config_file.complete(path, "project")
        self.assertEqual(before, effective.layered(str(self.project), None))

    def test_c4_le_fichier_de_flownest_est_complete_une_seule_fois(self):
        path = self.write_project_config(FLOWNEST)
        config_file.complete(path, "project")
        completed = path.read_text(encoding="utf-8")
        self.assertEqual(f"{path}: already complete", config_file.complete(path, "project"))
        self.assertEqual(completed, path.read_text(encoding="utf-8"))
        self.assertEqual(tomllib.loads(FLOWNEST), tomllib.loads(completed))


class CompletedTest(_TemporaryFolders):
    def test_c3_les_valeurs_lues_ne_changent_pas(self):
        for text in ("", FLOWNEST):
            result, added = config_file.completed(text, "project")
            self.assertGreater(added, 0)
            self.assertEqual(tomllib.loads(text), tomllib.loads(result))

    def test_c3_rien_ne_s_insere_dans_une_valeur_sur_plusieurs_lignes(self):
        text = 'note = """\n[ci]\n# fin"""\n\n[charters.captain]\nnever = [\n"a",\n]'
        result, _ = config_file.completed(text, "project")
        self.assertEqual(tomllib.loads(text), tomllib.loads(result))

    def test_c3_une_table_active_recoit_ses_reglages_a_leur_place(self):
        result, _ = config_file.completed('[trust]\ndefault = "full"\n\n[proof]\ncommand = "make test"\n', "project")
        self.assertTrue(result.startswith("# max_exchange_rounds = 3"), result)
        self.assertIn('[trust]\ndefault = "full"\n\n[proof]\n', result)
        self.assertIn("\n# [trust.full] ", result)
        self.assertNotIn("# [trust] ", result)


class ExistingFileTest(unittest.TestCase):
    def setUp(self):
        self.completed = config_file.completed

    def test_c4_chaque_ligne_d_origine_reste_dans_l_ordre(self):
        result, _ = self.completed(FLOWNEST, "project")
        remaining = iter(result.splitlines())
        self.assertTrue(all(line in remaining for line in FLOWNEST.splitlines()), result)

    def test_c4_chaque_reglage_de_projet_est_present_commente(self):
        result, _ = self.completed(FLOWNEST, "project")
        project, _ = self.completed("", "project")
        for line in project.splitlines():
            if line and not line.startswith(("# [", '# model = "sonnet"', '# command = ""')):
                self.assertIn(f"{line}\n", result)
        reviewer = result.split("\n[roles.reviewer]\n")[1].split("\n\n")[0]
        for key in ("skill", "cli", "results", "writes"):
            self.assertIn(f"\n# {key} = ", f"\n{reviewer}")
        self.assertNotIn("# [roles.reviewer]", result)
        self.assertIn("\n# [roles.product]\n", result)

    def test_c4_relancer_n_ajoute_rien(self):
        for level in ("project", "machine"):
            for text in ("", FLOWNEST, '# [runs]\nproject = "acme/app"\n', 'note = """\n[ci]\n# fin"""\n'):
                once, _ = self.completed(text, level)
                self.assertEqual((once, 0), self.completed(once, level), f"{level}: {text!r}")

    def test_une_cle_commentee_sous_une_autre_valeur_ou_un_autre_commentaire_ne_manque_pas(self):
        complete, _ = self.completed("", "machine")
        for before, after in (("# lanes = 2                      # runs vivants de la famille par projet", "# lanes = 7 # mine"),
                              ('# "ready.Bug"            = "heal"', '#"ready.Bug" = "build"'),
                              ('# default = "review"  ', '# default = "full"  ')):
            self.assertIn(before, complete)
            text = complete.replace(before, after, 1)
            self.assertEqual((text, 0), self.completed(text, "machine"), after)

    def test_la_meme_cle_commentee_dans_une_autre_table_ou_en_retrait_ne_compte_pas(self):
        for text in ('# [dashboard]\n# default = "full"\n', '[trust]\n#   default = "full"\n'):
            result, _ = self.completed(text, "project")
            self.assertIn('# default = "review"', result, text)

    def test_c4_un_ancien_capacity_a_plat_compte_comme_donne(self):
        result, _ = self.completed("[capacity]\nlanes = 3\n", "project")
        self.assertNotIn("# [capacity.building]", result)
        self.assertIn("# [capacity.shaping]", result)


class CompleteCommandTest(_TemporaryFolders):
    def call(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["config", *argv, "--project-dir", str(self.project)], wiring=self.fail)
        return code, out.getvalue(), err.getvalue()

    def test_c1_dit_ce_qu_elle_a_ajoute_puis_que_le_fichier_est_complet(self):
        path = self.write_project_config('project = "acme/app"\n').resolve()
        code, out, _ = self.call("--complete")
        self.assertEqual(0, code)
        self.assertRegex(out, rf"{path.name}: \d+ settings added, commented\n$")
        self.assertRegex(self.call("--complete")[1], r"config\.toml: already complete\n$")

    def test_c4_complete_le_fichier_de_la_machine_meme_absent(self):
        code, out, _ = self.call("--complete", "--machine")
        self.assertEqual(0, code)
        self.assertIn(f"{self.home / 'config.toml'}: ", out)
        self.assertIn("# machine_lanes = 10", (self.home / "config.toml").read_text(encoding="utf-8"))

    def test_refuse_un_projet_sans_config(self):
        code, _, err = self.call("--complete")
        self.assertEqual((1, f"error: no .runwright/config.toml in {self.project}: run /runwright:init-project first\n"),
                         (code, err))

    def test_refuse_une_config_illisible_sans_la_toucher(self):
        path = self.write_project_config("project =\n")
        code, _, err = self.call("--complete")
        self.assertEqual(1, code)
        self.assertIn("error: unreadable ", err)
        self.assertEqual("project =\n", path.read_text(encoding="utf-8"))

    def test_refuse_issue_avec_complete_et_machine_avec_effective(self):
        self.assertEqual("error: --issue goes with --effective\n", self.call("--complete", "--issue", "5")[2])
        self.assertEqual("error: --machine goes with --complete\n", self.call("--effective", "--machine")[2])


class DefaultsDriftTest(unittest.TestCase):
    """Le gabarit vient des défauts eux-mêmes : décommenté en entier, il les redonne."""

    def test_le_rendu_de_la_machine_decommente_redonne_tous_les_defauts(self):
        text, _ = config_file.completed("", "machine")
        self.assertEqual(tomllib.loads(DEFAULTS), tomllib.loads(_uncommented(text.removeprefix(config_file.MACHINE_PREAMBLE))))

    def test_chaque_reglage_de_la_machine_seule_existe_dans_les_defauts(self):
        for dotted in config_file.MACHINE_ONLY:
            table = tomllib.loads(DEFAULTS)
            for key in dotted.split("."):
                self.assertIn(key, table, dotted)
                table = table[key]


def _uncommented(text: str) -> str:
    return "\n".join(line.removeprefix("# ") for line in text.splitlines())


if __name__ == "__main__":
    unittest.main()
