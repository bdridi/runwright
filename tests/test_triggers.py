"""Tests de la table des déclencheurs : la cellule la plus précise l'emporte, à travers les couches."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from runwright import capacity, triggers
from runwright.config import director_statuses, load_config
from runwright.ports.code_host import Issue

READY = {"Runwright Status": "ready"}


class TriggersCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name) / "home"
        self.project_dir = Path(folder.name) / "app"
        self.project_dir.mkdir()
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def machine(self, text: str) -> None:
        _write(self.home, text)

    def project(self, text: str) -> None:
        _write(self.project_dir / ".runwright", text)

    def route(self, type=None, size=None, status="ready", body=""):
        fields = {"Runwright Status": status, **({"Runwright Size": size} if size else {})}
        issue = Issue(number=1, title="x", type=type, fields=fields, body=body)
        config = {**load_config(str(self.project_dir)), "project_dir": str(self.project_dir)}
        return triggers.route_for(issue, config, capacity.layers_of(config, None))

    def workflow(self, **issue) -> str:
        return self.route(**issue).workflow


def _write(folder: Path, text: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "config.toml").write_text(text)


class MostSpecificCellTest(TriggersCase):
    def test_c1_une_cellule_du_projet_decide_d_une_task_large_et_la_size_decide_des_autres(self):
        self.project('[triggers]\n"ready.Task.large" = "frame"\n')
        self.assertEqual("frame", self.workflow(type="Task", size="large"))
        self.assertEqual("strict-quick", self.workflow(type="Task", size="small"))
        self.assertEqual("strict-quick", self.workflow(type="Task", size="tiny"))
        self.assertEqual("heal", self.workflow(type="Bug", size="large"))

    def test_c1_la_cellule_de_la_machine_decide_quand_le_projet_n_en_dit_rien(self):
        self.machine('[triggers]\n"ready.*.small" = "quick"\n')
        self.assertEqual("quick", self.workflow(type="Task", size="small"))
        self.assertEqual("build", self.workflow(type="Task", size="medium"))

    def test_c1_le_projet_l_emporte_sur_la_machine_pour_une_meme_cellule(self):
        self.machine('[triggers]\n"ready.*.small" = "quick"\n')
        self.project('[triggers]\n"ready.*.small" = "build"\n')
        self.assertEqual("build", self.workflow(size="small"))

    def test_c1_une_cellule_vide_ne_demarre_rien_et_le_dit(self):
        self.project('[triggers]\n"ready.*.small" = ""\n')
        route = self.route(type="Task", size="small")
        self.assertEqual(("", "triggers ready.*.small, project"), (route.workflow, route.reason))

    def test_c1_une_cellule_vide_arrete_la_recherche(self):
        self.project('[triggers]\n"ready.Task" = ""\n')
        self.assertEqual("", self.workflow(type="Task", size="large"))
        self.assertEqual("build", self.workflow(type="Feature", size="large"))

    def test_c1_le_ready_etoile_du_projet_ne_bat_pas_le_ready_bug_du_plugin(self):
        self.project('[triggers]\n"ready.*" = "quick"\n')
        self.assertEqual("heal", self.workflow(type="Bug"))
        self.assertEqual("quick", self.workflow(type="Task"))

    def test_c1_le_bloc_de_l_issue_bat_la_table(self):
        route = self.route(type="Bug", size="small", body='```toml # runwright\nworkflow = "quick"\n```')
        self.assertEqual(("quick", "issue block workflow"), (route.workflow, route.reason))

    def test_c1_le_bloc_ne_remplace_que_le_workflow_qu_une_cellule_nomme(self):
        block = '```toml # runwright\nworkflow = "build"\n```'
        route = self.route(type="Task", status="proposed", body=block)
        self.assertEqual(("", "no trigger for proposed.Task.*"), (route.workflow, route.reason))
        self.project('[triggers]\n"ready.Task" = ""\n')
        route = self.route(type="Task", body=block)
        self.assertEqual(("", "triggers ready.Task, project"), (route.workflow, route.reason))
        self.assertEqual("build", self.workflow(type="Bug", body=block))

    def test_c1_un_bloc_illisible_n_est_lu_que_si_le_statut_declenche(self):
        broken = "```toml # runwright\nworkflow =\n```"
        self.assertEqual("", self.workflow(type="Task", status="proposed", body=broken))
        with self.assertRaisesRegex(ValueError, "unreadable"):
            self.route(type="Task", body=broken)

    def test_c1_un_statut_sans_cellule_ne_demarre_rien_et_le_dit(self):
        route = self.route(type="Task", size="small", status="running")
        self.assertEqual(("", "no trigger for running.Task.small"), (route.workflow, route.reason))
        self.assertEqual("no trigger for proposed.Task.*", self.route(type="Task", status="proposed").reason)

    def test_c1_une_opportunity_proposed_part_en_qualify(self):
        self.assertEqual("qualify", self.workflow(type="Opportunity", status="proposed"))
        self.project('[triggers]\n"proposed.Opportunity" = ""\n')
        self.assertEqual("", self.workflow(type="Opportunity", status="proposed"))

    def test_c1_la_size_du_bloc_n_est_pas_lue(self):
        self.assertEqual("build", self.workflow(body='```toml # runwright\nsize = "small"\n```'))


class LastTest(TriggersCase):
    def test_c1_un_rework_se_route_vers_last_et_le_bloc_ne_le_remplace_pas(self):
        self.assertEqual(triggers.Route("last", "triggers rework.*, plugin"), self.route(status="rework", type="Task"))
        block = '```toml # runwright\nworkflow = "heal"\n```'
        self.assertEqual(triggers.Route("last", "triggers rework.*, plugin"),
                         self.route(status="rework", type="Task", body=block))

    def test_c1_une_cellule_du_projet_nommant_un_workflow_ou_vide_remplace_last(self):
        self.project('[triggers]\n"rework.Task" = "build"\n"rework.Bug" = ""\n')
        self.assertEqual("build", self.workflow(status="rework", type="Task"))
        self.assertEqual("", self.workflow(status="rework", type="Bug"))
        self.assertEqual("last", self.workflow(status="rework", type="Feature"))


class ReasonTest(TriggersCase):
    def test_la_raison_nomme_la_cellule_et_la_couche_la_plus_forte(self):
        self.project('[triggers]\n"ready.Task.large" = "frame"\n')
        self.assertEqual("triggers ready.Task.large, project", self.route(type="Task", size="large").reason)
        self.assertEqual("triggers ready.Bug, plugin", self.route(type="Bug").reason)
        self.machine('[triggers]\n"ready.Bug" = "quick"\n')
        self.assertEqual("triggers ready.Bug, machine", self.route(type="Bug").reason)

    def test_le_repli_se_dit_quand_la_cellule_fourre_tout_a_decide_sans_size_connue(self):
        for kwargs, fallback in (({}, "no type nor Size"), ({"type": "Task"}, "no Size"), ({"size": "XL"}, "unknown Size 'XL'")):
            with self.subTest(kwargs=kwargs):
                route = self.route(**kwargs)
                self.assertEqual(("build", "triggers ready.*, plugin", fallback), (route.workflow, route.reason, route.fallback))

    def test_ce_qu_une_cellule_precise_a_decide_n_est_jamais_un_repli(self):
        for kwargs in ({"type": "Bug"}, {"size": "small"}, {"type": "Task", "size": "large"}):
            with self.subTest(kwargs=kwargs):
                self.assertIsNone(self.route(**kwargs).fallback)


class ErrorsTest(TriggersCase):
    def errors(self) -> list[str]:
        config = {**load_config(str(self.project_dir)), "project_dir": str(self.project_dir)}
        return triggers.errors(config, capacity.layers_of(config, None))

    def test_c4_la_table_du_plugin_est_saine(self):
        self.assertEqual([], self.errors())

    def test_c1_une_cellule_last_n_est_pas_un_workflow_inconnu(self):
        self.project('[triggers]\n"rework.*" = "last"\n"ready.Task" = "last"\n')
        self.assertEqual([], self.errors())

    def test_c1_une_cellule_peut_nommer_un_workflow_de_la_machine(self):
        """Un `review-only.yaml` de la machine : la cellule le route et n'est pas une erreur."""
        (self.home / "workflows").mkdir(parents=True)
        (self.home / "workflows" / "review-only.yaml").write_text("name: review-only\n")
        self.project('[triggers]\n"ready.Task.small" = "review-only"\n')
        self.assertEqual([], self.errors())
        self.assertEqual("review-only", self.workflow(type="Task", size="small"))

    def test_c4_un_workflow_inconnu_nomme_la_cellule_et_la_couche(self):
        self.project('[triggers]\n"ready.Task.large" = "biuld"\n')
        self.assertEqual(["unknown workflow 'biuld' in [triggers] \"ready.Task.large\" (project)"], self.errors())

    def test_c4_une_taille_inconnue_les_liste(self):
        self.machine('[triggers]\n"ready.Task.huge" = "build"\n')
        self.assertEqual(["unknown size 'huge' in [triggers] \"ready.Task.huge\" (machine): tiny, small, medium, large"],
                         self.errors())

    def test_c4_une_cellule_mal_formee_est_dite(self):
        self.project('[triggers]\n"ready" = "build"\n"*.Task" = "build"\n"ready..small" = "build"\n"ready.*.*" = "build"\n')
        self.assertEqual(['malformed cell "ready" in [triggers] (project): "<status>.<Type>" or "<status>.<Type>.<size>"',
                          'malformed cell "*.Task" in [triggers] (project): "<status>.<Type>" or "<status>.<Type>.<size>"',
                          'malformed cell "ready..small" in [triggers] (project): "<status>.<Type>" or "<status>.<Type>.<size>"',
                          "unknown size '*' in [triggers] \"ready.*.*\" (project): tiny, small, medium, large"], self.errors())

    def test_c5_une_cellule_qui_nomme_improve_dit_qu_il_est_retire(self):
        self.project('[triggers]\n"ready.Task" = "improve"\n')
        self.assertEqual(["unknown workflow 'improve' in [triggers] \"ready.Task\" (project); improve was removed, use build"],
                         self.errors())

    def test_c5_le_reste_de_launch_by_type_ecrit_improve_en_build(self):
        self.project('[launch.by_type]\nTask = "improve"\n[launch.by_size]\nsmall = "quick"\n')
        self.assertEqual(["[launch.by_type] and [launch.by_size] are replaced by [triggers] (project): write "
                          '"ready.Task" = "build", "ready.*.small" = "quick" in [triggers] and remove them'], self.errors())

    def test_c4_une_cellule_vide_et_un_type_maison_sont_permis(self):
        self.project('[triggers]\n"ready.*.small" = ""\n"ready.Epic" = "frame"\n')
        self.assertEqual([], self.errors())

    def test_c4_un_reste_de_launch_by_type_dit_les_cellules_a_ecrire(self):
        self.machine('[launch.by_size]\nsmall = "quick"\n[launch.by_type]\nBug = "heal"\n')
        self.assertEqual(["[launch.by_type] and [launch.by_size] are replaced by [triggers] (machine): write "
                          '"ready.Bug" = "heal", "ready.*.small" = "quick" in [triggers] and remove them'], self.errors())

    def test_c1_une_cellule_sur_un_statut_interne_est_refusee(self):
        for status in ("qualified", "running", "to-approve", "approved", "blocked"):
            with self.subTest(status=status):
                self.project(f'[triggers]\n"{status}.Opportunity" = "shape"\n')
                self.assertEqual([f'[triggers] "{status}.Opportunity" (project): \'{status}\' is an internal status, set by '
                                  "the runs; only director statuses trigger (proposed, ready, rework)"], self.errors())

    def test_c1_un_statut_interne_renomme_reste_interne(self):
        self.project('[queue]\nin_progress = "en-cours"\n[triggers]\n"en-cours.*" = "build"\n')
        self.assertEqual(['[triggers] "en-cours.*" (project): \'en-cours\' is an internal status, set by the runs; '
                          "only director statuses trigger (proposed, ready, rework)"], self.errors())

    def test_c1_un_ready_renomme_porte_sa_cellule_et_celle_du_plugin_reste_sans_effet(self):
        self.project('[queue]\nready = "go"\n[triggers]\n"go.*" = "build"\n')
        self.assertEqual([], self.errors())

    def test_c1_un_proposed_renomme_ne_fait_pas_refuser_la_cellule_du_plugin(self):
        self.project('[queue]\nproposed = "draft"\n')
        self.assertEqual([], self.errors())

    def test_c1_une_couche_partagee_peut_nommer_un_statut_que_le_projet_ne_liste_pas(self):
        self.machine('[triggers]\n"to-spike.*" = "build"\n')
        self.assertEqual([], self.errors())
        self.project('[triggers]\n"to-spike.*" = "build"\n')
        self.assertEqual(1, len(self.errors()))
        self.assertIn("(project): 'to-spike' is not a director status", self.errors()[0])

    def test_c1_une_cellule_sur_un_statut_inconnu_n_est_pas_un_statut_du_director(self):
        self.project('[triggers]\n"to-spike.*" = "build"\n')
        self.assertEqual(['[triggers] "to-spike.*" (project): \'to-spike\' is not a director status; only director '
                          "statuses trigger (proposed, ready, rework): add it to [queue] director"], self.errors())

    def test_c1_un_statut_ajoute_dans_queue_director_porte_une_cellule(self):
        self.project('[queue]\ndirector = ["to-spike"]\n[triggers]\n"to-spike.*" = "build"\n')
        self.assertEqual([], self.errors())

    def test_c1_queue_director_qui_n_est_pas_une_liste_de_statuts_est_dit(self):
        message = '[queue] director (project): a list of statuses, e.g. ["to-spike"]'
        for text in ('director = "to-spike"', 'director = [1]', 'director = [""]', 'director = ["a.b"]', 'director = ["*"]'):
            with self.subTest(text=text):
                self.project(f"[queue]\n{text}\n")
                self.assertEqual([message], self.errors())

    def test_c1_queue_director_ne_peut_pas_nommer_un_statut_interne(self):
        self.machine('[queue]\ndirector = ["blocked"]\n')
        self.assertEqual(["[queue] director (machine): 'blocked' is an internal status, set by the runs; "
                          "it cannot be a director status"], self.errors())

    def test_c1_une_mission_n_ajoute_pas_de_statut_du_director(self):
        config = {**load_config(str(self.project_dir)), "project_dir": str(self.project_dir)}
        mission = {"orders": {"config": {"queue": {"director": ["to-spike"]}, "triggers": {"to-spike.*": "build"}}}}
        found = triggers.errors(config, capacity.layers_of(config, mission))
        self.assertEqual(["[queue] director (mission): only the plugin, the machine and the project add director statuses",
                          '[triggers] "to-spike.*" (mission): \'to-spike\' is not a director status; only director '
                          "statuses trigger (proposed, ready, rework): add it to [queue] director"], found)

    def test_c4_check_leve_tous_les_messages_a_la_suite(self):
        self.machine('[triggers]\n"ready.Task.huge" = "build"\n')
        self.project('[triggers]\n"ready.Task" = "biuld"\n')
        config = {**load_config(str(self.project_dir)), "project_dir": str(self.project_dir)}
        with self.assertRaises(triggers.TriggerError) as raised:
            triggers.check(config, capacity.layers_of(config, None))
        self.assertEqual("; ".join(self.errors()), str(raised.exception))
        self.assertEqual(2, len(self.errors()))


class DirectorStatusesTest(TriggersCase):
    def statuses(self, mission=None) -> list[str]:
        config = {**load_config(str(self.project_dir)), "project_dir": str(self.project_dir)}
        return director_statuses(config, capacity.layers_of(config, mission))

    def test_c1_sans_rien_ecrit_proposed_ready_et_rework(self):
        self.assertEqual(["proposed", "ready", "rework"], self.statuses())

    def test_c1_chaque_couche_ajoute_dans_l_ordre_des_couches_sans_doublon(self):
        self.machine('[queue]\ndirector = ["to-spike", "ready"]\n')
        self.project('[queue]\ndirector = ["to-design", "to-spike"]\n')
        self.assertEqual(["proposed", "ready", "rework", "to-spike", "to-design"], self.statuses())

    def test_c1_proposed_et_ready_restent_quand_le_projet_ecrit_sa_liste_ou_la_vide(self):
        self.machine('[queue]\ndirector = ["to-spike"]\n')
        self.project('[queue]\ndirector = []\n')
        self.assertEqual(["proposed", "ready", "rework", "to-spike"], self.statuses())

    def test_c1_un_ready_renomme_est_suivi(self):
        self.project('[queue]\nready = "go"\ndirector = ["to-spike"]\n')
        self.assertEqual(["proposed", "go", "rework", "to-spike"], self.statuses())

    def test_c1_la_couche_de_la_mission_est_ignoree(self):
        mission = {"orders": {"config": {"queue": {"director": ["to-spike"]}}}}
        self.assertEqual(["proposed", "ready", "rework"], self.statuses(mission))

    def test_c1_les_valeurs_invalides_sont_sautees(self):
        self.project('[queue]\ndirector = ["to-spike", 1]\n')
        self.assertEqual(["proposed", "ready", "rework", "to-spike"], self.statuses())
        self.project('[queue]\ndirector = "to-spike"\n')
        self.assertEqual(["proposed", "ready", "rework"], self.statuses())


if __name__ == "__main__":
    unittest.main()
