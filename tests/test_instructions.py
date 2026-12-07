"""Les fichiers d'instructions effectifs d'un projet et leur empreinte (ADR 0002, décisions 4 et 5)."""

import os
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path
from unittest import mock

from runwright import instructions
from runwright.adapters.sqlite_store import SqliteStore
from runwright.config import load_config


SEEDS = ("amor-fati", "dichotomy-of-control", "evening-review", "memento-mori", "not-true-not-said",
         "obstacle-is-the-way", "premeditatio-malorum", "tidy-first", "view-from-above")
SEED_NAMES = [f"plugin:philosophy/meditations/{seed}.md" for seed in SEEDS]
VALUES_NAME = "plugin:philosophy/values.md"
# sans aucun set listé : les règles `tdd` (le diagnoser) et `clean-code` (le reviewer), triées par id
ALWAYS_READ = ("R-independent-tests", "R-intent-names", "R-kill-mutants", "R-minimal-code", "R-no-clever-code",
               "R-red-test", "R-refactor-green", "R-smallest-change", "R-story-functions")
RULE_NAMES = [f"plugin:philosophy/rules/{rule}.md" for rule in ALWAYS_READ]


def write(root: Path, relative: str, content: str) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    return path


def digest(content: str) -> str:
    return sha256(content.encode()).hexdigest()


class EmpreinteTestCase(unittest.TestCase):
    def setUp(self):
        self.home, self.project = self.folder(), self.folder()
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)
        write(self.home, "roles/developer.md", "machine developer")
        write(self.project, ".runwright/roles/reviewer.md", "project reviewer")
        write(self.project, "AGENTS.md", "home rules")
        self.config = {**load_config(None), "project_dir": str(self.project),
                       "repos": [{"name": "runwright", "path": str(self.project)}]}
        self.store = SqliteStore(":memory:")
        self.addCleanup(self.store.close)

    def folder(self) -> Path:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Path(folder.name)

    def fingerprint(self, **kwargs) -> dict:
        return instructions.fingerprint(self.store, self.config, **kwargs)

    def hashes(self, **kwargs) -> dict:
        return {file["path"]: file["hash"] for file in self.fingerprint(**kwargs)["files"]}


class FichiersEffectifsTest(EmpreinteTestCase):
    def test_chaque_fichier_est_nomme_par_sa_couche_avec_le_hash_de_son_contenu(self):
        hashes = self.hashes()
        self.assertEqual(digest("machine developer"), hashes["machine:roles/developer.md"])
        self.assertEqual(digest("project reviewer"), hashes["project:roles/reviewer.md"])
        self.assertEqual(digest("home rules"), hashes["project:AGENTS.md"])
        for skill in ("developer", "ddd"):
            shipped = Path(__file__).resolve().parent.parent / "skills" / skill / "SKILL.md"
            self.assertEqual(sha256(shipped.read_bytes()).hexdigest(), hashes[f"plugin:skills/{skill}/SKILL.md"])

    def test_l_ordre_est_plugin_machine_projet_puis_les_agents_md(self):
        write(self.home, "roles/reviewer.md", "machine reviewer")
        write(self.home, "philosophy/values.md", "machine values")
        write(self.project, ".runwright/philosophy/values.md", "project values")
        roles = ("product", "architect", "developer", "diagnoser", "reviewer")
        plugin = [f"plugin:skills/{skill}/{file}" for skill in roles for file in ("SKILL.md", "method.md")]
        plugin += [f"plugin:skills/{rule}/SKILL.md" for rule in ("ddd", "ux")]
        names = [file["path"] for file in self.fingerprint()["files"]]
        self.assertEqual(plugin + [VALUES_NAME] + RULE_NAMES + SEED_NAMES
                         + ["machine:roles/developer.md", "machine:roles/reviewer.md", "machine:philosophy/values.md",
                            "project:roles/reviewer.md", "project:philosophy/values.md", "project:AGENTS.md"], names)

    def test_la_methode_livree_d_un_role_porte_le_hash_de_son_contenu(self):
        shipped = Path(__file__).resolve().parent.parent / "skills" / "developer" / "method.md"
        self.assertEqual(sha256(shipped.read_bytes()).hexdigest(), self.hashes()["plugin:skills/developer/method.md"])

    def test_un_override_prend_la_place_de_la_methode_du_plugin_dans_l_empreinte(self):
        write(self.project, ".runwright/roles/developer.override.md", "project method")
        write(self.home, "roles/developer.extend.md", "machine extend")
        names = self.hashes().keys()
        self.assertIn("project:roles/developer.override.md", names)
        self.assertIn("machine:roles/developer.extend.md", names)
        self.assertNotIn("plugin:skills/developer/method.md", names)

    def test_un_override_masque_par_une_couche_plus_forte_n_est_pas_dans_l_empreinte(self):
        write(self.home, "roles/developer.override.md", "machine method")
        write(self.project, ".runwright/roles/developer.override.md", "project method")
        self.assertNotIn("machine:roles/developer.override.md", self.hashes())

    def test_aucun_nom_ne_porte_de_chemin_absolu(self):
        for name in self.hashes():
            self.assertRegex(name, r"^(plugin|machine|project):[^/]")

    def test_un_autre_repo_nomme_son_agents_md_par_son_nom_apres_le_home(self):
        api = self.folder()
        write(api, "AGENTS.md", "api rules")
        self.config["repos"] = [{"name": "api", "path": str(api)},
                                {"name": "runwright", "path": str(self.project), "role": "home"}]
        names = [file["path"] for file in self.fingerprint()["files"]]
        self.assertEqual(["project:AGENTS.md", "project:repos/api/AGENTS.md"], names[-2:])

    def test_un_chemin_de_repo_relatif_part_du_dossier_du_projet(self):
        write(self.project, "api/AGENTS.md", "api rules")
        self.config["repos"].append({"name": "api", "path": "api"})
        self.assertEqual(digest("api rules"), self.hashes()["project:repos/api/AGENTS.md"])

    def test_un_role_sans_skill_dans_le_plugin_n_ajoute_aucun_fichier_du_plugin(self):
        before = set(self.hashes())
        self.config["roles"] = {**self.config["roles"], "qa": {"results": ["done"]}}
        self.assertEqual(before, set(self.hashes()))

    def test_sans_dossier_de_projet_il_ne_reste_que_le_plugin_et_la_machine(self):
        del self.config["project_dir"]
        self.assertEqual({"plugin", "machine"}, {name.split(":")[0] for name in self.hashes()})

    def test_le_hash_de_l_ensemble_porte_sur_les_paires_triees(self):
        found = self.fingerprint()
        pairs = sorted((file["path"], file["hash"]) for file in found["files"])
        self.assertEqual(digest("\n".join(f"{path}\t{hash}" for path, hash in pairs)), found["hash"])


class PhilosophieDansLEmpreinteTest(EmpreinteTestCase):
    def test_une_regle_de_la_machine_et_une_meditation_du_projet_portent_leur_couche_et_leur_hash(self):
        write(self.home, "philosophy/rules/R-red-test.md", "machine rule")
        write(self.project, ".runwright/philosophy/meditations/mine.md", "project meditation")
        hashes = self.hashes()
        self.assertEqual(digest("machine rule"), hashes["machine:philosophy/rules/R-red-test.md"])
        self.assertEqual(digest("project meditation"), hashes["project:philosophy/meditations/mine.md"])

    def test_une_regle_masquee_n_y_est_pas_et_le_fichier_off_qui_la_retire_y_est(self):
        write(self.home, "philosophy/rules/R-red-test.md", "machine rule")
        write(self.project, ".runwright/philosophy/rules/R-red-test.md", "---\noff: true\n---\n")
        names = self.hashes().keys()
        self.assertNotIn("machine:philosophy/rules/R-red-test.md", names)
        self.assertIn("project:philosophy/rules/R-red-test.md", names)

    def test_une_regle_d_un_seul_role_y_est_aussi(self):
        write(self.home, "philosophy/rules/R-review.md", "---\nroles: [reviewer]\n---\nBatch.\n")
        self.assertIn("machine:philosophy/rules/R-review.md", self.hashes())

    def test_un_fichier_mal_forme_ou_sans_id_n_y_est_pas(self):
        write(self.home, "philosophy/values.md", "---\nnever closed\n")
        write(self.home, "philosophy/rules/red-test.md", "no id")
        self.assertEqual([], [name for name in self.hashes() if name.startswith("machine:philosophy/")])

    def test_les_valeurs_les_regles_toujours_lues_et_les_meditations_du_plugin_y_sont(self):
        names = self.hashes()
        self.assertEqual([VALUES_NAME, *RULE_NAMES, *SEED_NAMES],
                         [name for name in names if name.startswith("plugin:philosophy/")])


class MemeFichiersMemeEmpreinteTest(EmpreinteTestCase):
    def test_sans_rien_editer_deux_empreintes_sont_egales(self):
        self.assertEqual(self.fingerprint(), self.fingerprint())

    def test_une_edition_change_l_ensemble_et_ce_seul_fichier(self):
        before, old = self.fingerprint()["hash"], self.hashes()
        write(self.home, "roles/developer.md", "machine developer, edited")
        after, new = self.fingerprint()["hash"], self.hashes()
        self.assertNotEqual(before, after)
        self.assertEqual(old.keys(), new.keys())
        self.assertEqual(["machine:roles/developer.md"], [path for path in old if old[path] != new[path]])


class TextesGardesTest(EmpreinteTestCase):
    def kept(self, content: str) -> int:
        query = "SELECT count(*) FROM instruction_texts WHERE hash = ?"
        return self.store._db.execute(query, (digest(content),)).fetchone()[0]

    def test_l_ancien_et_le_nouveau_contenu_d_un_fichier_se_relisent(self):
        old = self.hashes()["machine:roles/developer.md"]
        write(self.home, "roles/developer.md", "machine developer, edited")
        new = self.hashes()["machine:roles/developer.md"]
        self.assertEqual("machine developer", self.store.instruction_text(old))
        self.assertEqual("machine developer, edited", self.store.instruction_text(new))

    def test_dix_empreintes_sans_changement_gardent_une_seule_copie(self):
        for _ in range(10):
            self.fingerprint()
        self.assertEqual(1, self.kept("machine developer"))

    def test_un_hash_inconnu_ne_rend_aucun_texte(self):
        self.assertIsNone(self.store.instruction_text(digest("never read")))


class MiseAJourDuPluginTest(EmpreinteTestCase):
    def test_les_memes_skills_installes_sous_une_autre_version_donnent_la_meme_empreinte(self):
        installs = self.folder()
        for version in ("0.29.0", "0.30.0"):
            write(installs, f"{version}/skills/developer/SKILL.md", "developer skill")
            write(installs, f"{version}/skills/ddd/SKILL.md", "ddd guide")
        self.assertEqual(self.fingerprint(plugin_dir=installs / "0.29.0"),
                         self.fingerprint(plugin_dir=installs / "0.30.0"))
