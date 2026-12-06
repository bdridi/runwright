"""Tests de la logique pure « quels repos jouer » (runwright/scope.py)."""

import unittest
from types import SimpleNamespace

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


class TestCleDUnRunEnCours(unittest.TestCase):
    """#36 : un run lancé quand le repo unique portait le nom de son dossier garde cette clé."""

    REPO = {"name": "app", "path": "/clones/mon-projet"}

    def test_un_run_range_sous_le_nom_du_dossier_se_joue_encore(self):
        context = {"in_play": ["mon-projet"], "repos": {"mon-projet": {"worktree": "/wt"}}}
        repos = scope.repos_for_run([self.REPO], context)
        playing = scope.repos_to_play(repos, context["in_play"], [])
        self.assertEqual(["mon-projet"], [repo["name"] for repo in playing])
        self.assertEqual("/wt", scope.working_dir(context, playing[0]))

    def test_un_emplacement_seul_suffit_a_garder_la_cle(self):
        repos = scope.repos_for_run([self.REPO], {"repos": {"mon-projet": {}}})
        self.assertEqual("mon-projet", repos[0]["name"])

    def test_un_nouveau_run_prend_le_nom_de_la_config(self):
        self.assertEqual([self.REPO], scope.repos_for_run([self.REPO], {}))
        self.assertEqual([self.REPO], scope.repos_for_run([self.REPO], {"in_play": ["app"]}))

    def test_une_autre_cle_que_le_dossier_ne_renomme_rien(self):
        self.assertEqual([self.REPO], scope.repos_for_run([self.REPO], {"in_play": ["autre"]}))

    def test_plusieurs_repos_ne_sont_jamais_renommes(self):
        self.assertEqual(REPOS, scope.repos_for_run(REPOS, {"in_play": ["api"]}))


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

    def test_le_noeud_fautif_qui_echoue_sur_un_autre_repo_deplace_le_focus(self):
        context = {"focus": ["api"], "focus_node": "wait_ci"}
        scope.update_focus(context, "wait_ci", "red", True, [_unit("api", "ok"), _unit("web", "red")])
        self.assertEqual(["web"], context["focus"])

    def test_une_action_qui_joue_tous_les_repos_ignore_le_focus(self):
        def partout(ctx): ...
        partout.plays_all_in_play = True
        node = SimpleNamespace(kind="action", target=["partout"])
        self.assertEqual([], scope.focus_of({"focus": ["api"]}, node, {"partout": partout}))
        self.assertEqual(["api"], scope.focus_of({"focus": ["api"]}, None, {}))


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


class TestElargirLesReposEnJeu(unittest.TestCase):
    """Le rapport d'un rôle consulté (`data.repos`) ne fait qu'élargir les repos en jeu."""

    CONTEXT = {"in_play": ["api", "web"], "repos": {"specs": {"worktree": "/specs-wt"}}}

    def test_il_ajoute_le_home_sans_jamais_retirer_un_repo_en_jeu(self):
        self.assertEqual(["api", "web", "specs"], scope.widened_in_play(self.CONTEXT, ["specs"]))
        self.assertIsNone(scope.widened_in_play(self.CONTEXT, ["api"]))
        self.assertIsNone(scope.widened_in_play(self.CONTEXT, None))

    def test_rien_avant_le_premier_noeud_for_each(self):
        self.assertIsNone(scope.widened_in_play({"repos": self.CONTEXT["repos"]}, ["specs"]))

    def test_un_repo_sans_worktree_dans_le_run_est_ignore(self):
        """heal ou quick à plusieurs repos : le home n'a ni worktree ni branche, la preuve et le push échoueraient."""
        context = {"in_play": ["api", "web"], "repos": {"api": {"worktree": "/api-wt"}, "specs": {}}}
        self.assertIsNone(scope.widened_in_play(context, ["specs", "unknown"]))
        self.assertEqual({"api", "specs"}, set(context["repos"]), "no slot is created by looking")


if __name__ == "__main__":
    unittest.main()
