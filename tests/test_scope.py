"""Tests de la logique pure « quels repos jouer » (runwright/scope.py)."""

import unittest

from runwright import scope

SPECS = {"name": "specs", "path": "/specs", "role": "home"}
API = {"name": "api", "path": "/api"}
WEB = {"name": "web", "path": "/web"}
REPOS = [SPECS, API, WEB]


class TestRepoHome(unittest.TestCase):
    def test_le_repo_home_n_est_pas_un_repo_de_code(self):
        self.assertEqual([API, WEB], scope.code_repos(REPOS))

    def test_un_repo_home_seul_est_aussi_le_repo_de_code(self):
        self.assertEqual([SPECS], scope.code_repos([SPECS]))
        self.assertEqual(["specs"], scope.resolve_in_play([SPECS], None))

    def test_le_repo_home_est_celui_du_plan_sinon_le_premier(self):
        self.assertEqual(SPECS, scope.home_repo(REPOS))
        self.assertEqual(API, scope.home_repo([API, WEB]))


class TestRepoEnJeu(unittest.TestCase):
    def test_le_bloc_de_l_issue_donne_les_repos_dans_l_ordre_de_la_config(self):
        self.assertEqual(["api", "web"], scope.resolve_in_play(REPOS, ["web", "api"]))

    def test_le_rapport_de_l_architect_corrige_le_bloc(self):
        self.assertEqual(["web"], scope.resolve_in_play(REPOS, ["api"], ["web"]))

    def test_un_seul_repo_de_code_est_pris_sans_le_dire(self):
        self.assertEqual(["api"], scope.resolve_in_play([SPECS, API], None))
        self.assertEqual(["app"], scope.resolve_in_play([{"name": "app", "path": "/app"}], []))

    def test_plusieurs_repos_de_code_sans_indication_refuse(self):
        with self.assertRaises(scope.ScopeError) as raised:
            scope.resolve_in_play(REPOS, None)
        self.assertIn("api, web", str(raised.exception))

    def test_un_repo_inconnu_refuse(self):
        with self.assertRaises(scope.ScopeError):
            scope.resolve_in_play(REPOS, ["mobile"])

    def test_l_issue_peut_nommer_le_repo_home(self):
        self.assertEqual(["specs", "api"], scope.resolve_in_play(REPOS, ["api", "specs"]))


class TestRepoEnJeuDuShaping(unittest.TestCase):
    def test_un_shaping_joue_le_seul_repo_home_meme_si_l_issue_en_nomme_d_autres(self):
        self.assertEqual(["specs"], scope.resolve_in_play(REPOS, ["api"], None, family="shaping"))

    def test_un_shaping_sans_repo_home_joue_le_premier_repo(self):
        self.assertEqual(["api"], scope.resolve_in_play([API, WEB], None, family="shaping"))

    def test_un_building_ne_change_pas(self):
        self.assertEqual(["api", "web"], scope.resolve_in_play(REPOS, ["web", "api"], family="building"))


class TestRepoAJouer(unittest.TestCase):
    def test_sans_focus_tous_les_repos_en_jeu(self):
        self.assertEqual([API, WEB], scope.repos_to_play(REPOS, ["api", "web"], []))

    def test_le_focus_restreint_les_repos(self):
        self.assertEqual([WEB], scope.repos_to_play(REPOS, ["api", "web"], ["web"]))

    def test_des_repos_en_jeu_absents_de_la_config_levent_au_lieu_de_ne_rien_jouer(self):
        with self.assertRaisesRegex(ValueError, "none of the repositories in play"):
            scope.repos_to_play([{"name": ".runwright", "path": "/home/.runwright"}], ["api", "web"], [])


class TestFocus(unittest.TestCase):
    def test_un_retour_arriere_apres_l_echec_d_un_repo_pose_le_focus(self):
        context, units = {}, [_unit("api", "ok"), _unit("web", "red")]
        scope.update_focus(context, "proof", "red", True, units)
        self.assertEqual((["web"], "proof"), (context["focus"], context["focus_node"]))

    def test_sans_retour_arriere_pas_de_focus(self):
        context = {}
        scope.update_focus(context, "proof", "red", False, [_unit("web", "red")])
        self.assertEqual({}, context)

    def test_le_succes_du_noeud_fautif_vide_le_focus(self):
        context = {"focus": ["web"], "focus_node": "proof"}
        scope.update_focus(context, "code", "done", False, [])
        self.assertEqual(["web"], context["focus"])
        scope.update_focus(context, "proof", "ok", False, [])
        self.assertEqual([], context["focus"])

    def test_un_focus_deja_pose_garde_son_noeud(self):
        context = {"focus": ["web"], "focus_node": "review"}
        scope.update_focus(context, "proof", "red", True, [_unit("web", "red")])
        self.assertEqual("review", context["focus_node"])


class TestEmplacement(unittest.TestCase):
    def test_chaque_repo_a_son_emplacement(self):
        context = {}
        scope.slot(context, "api")["pr"] = 1
        scope.slot(context, "web")["pr"] = 2
        self.assertEqual({"api": {"pr": 1}, "web": {"pr": 2}}, context["repos"])

    def test_le_dossier_de_travail_est_le_worktree_sinon_le_dossier_du_repo(self):
        context = {"repos": {"api": {"worktree": "/api/wt"}}}
        self.assertEqual("/api/wt", scope.working_dir(context, API))
        self.assertEqual("/web", scope.working_dir(context, WEB))
        self.assertNotIn("web", context["repos"])


def _unit(repo, result):
    return {"repo": {"name": repo}, "result": result}


if __name__ == "__main__":
    unittest.main()
