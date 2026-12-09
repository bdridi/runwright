import unittest
from dataclasses import dataclass, field
from types import SimpleNamespace
from unittest import mock

from runwright import actions, issue_block


@dataclass
class _Issue:
    number: int
    title: str
    body: str = ""
    blocked_by: list = field(default_factory=list)
    fields: dict = field(default_factory=dict)
    type: str | None = None


class _Host:
    """Double minimal du code_host."""

    def __init__(self):
        self.issues, self.fields, self.comments, self.prs = {}, [], [], {}
        self.ci, self.merged, self.next = "green", [], 1
        self.closed, self.merge_state = [], "mergeable"

    def get_issue(self, project, number):
        return self.issues.setdefault(number, _Issue(number, "Ajouter la Page d'accueil é"))

    def find_issue_by_title(self, project, title):
        return next((i for i in self.issues.values() if i.title == title), None)

    def create_issue(self, project, title, body, type=None, milestone=None, blocked_by=None):
        issue = _Issue(self.next + 100, title, body, list(blocked_by or []))
        self.next += 1
        self.issues[issue.number] = issue
        return issue

    def close_issue(self, project, number):
        self.closed.append(number)

    def set_field(self, project, number, name, value):
        self.fields.append((number, name, value))

    def comment(self, project, number, body):
        self.comments.append((number, body))

    def find_pull_request(self, project, branch):
        return self.prs.get(branch)

    def open_pull_request(self, project, branch, title, body):
        pr = SimpleNamespace(number=7, branch=branch, state="open", title=title, body=body, url="https://fake/pr/7")
        self.prs[branch] = pr
        return pr

    def ci_status(self, project, pr):
        return self.ci

    def failed_checks(self, project, pr):
        return getattr(self, "failed", [])

    def mergeable(self, project, pr):
        return self.merge_state

    def pull_request(self, project, pr):
        return SimpleNamespace(number=pr, state="merged" if pr in self.merged else "open")

    def merge(self, project, pr):
        self.merged.append(pr)


class _Orch:
    def __init__(self):
        self.created, self.removed = [], []

    def create_worktree(self, repo_path, branch):
        self.created.append((repo_path, branch))
        return f"{repo_path}-wt"

    def remove_worktree(self, path):
        self.removed.append(path)


def _ctx(config=None, issue=42, context=None, family="building", request=None):
    state = SimpleNamespace(id="r1", project="acme/app", issue=issue, request=request, family=family,
                            context=context or {})
    ports = SimpleNamespace(code_host=_Host(), orchestrator=_Orch(), store=None, config=config or {})
    return SimpleNamespace(state=state, ports=ports, config=config or {}, repo={"name": "app", "path": "/repo"})


class TestMarkQualified(unittest.TestCase):
    def test_pose_qualified_et_se_rejoue_sans_changer_d_avis(self):
        ctx = _ctx()
        self.assertEqual(["ok", "ok"], [actions.mark_qualified(ctx).result for _ in range(2)])
        self.assertEqual({(42, "Runwright Status", "qualified")}, set(ctx.ports.code_host.fields))

    def test_un_champ_qui_refuse_la_valeur_rend_red_avec_le_message(self):
        ctx = _ctx()
        ctx.ports.code_host.set_field = mock.Mock(side_effect=RuntimeError("has no option 'qualified'"))
        outcome = actions.mark_qualified(ctx)
        self.assertEqual(("red", {"reason": "has no option 'qualified'"}), (outcome.result, outcome.data))


class TestShapedOpportunity(unittest.TestCase):
    DRAFTS = [{"key": "a", "title": "One"}, {"key": "b", "title": "Two"}]

    def publish(self, kind="Opportunity", issue=42, times=1):
        ctx = _ctx(family="shaping", issue=issue, context={"drafts": self.DRAFTS})
        host = ctx.ports.code_host
        if issue is not None:
            host.get_issue("acme/app", issue).type = kind
        for _ in range(times):
            actions.publish_issues(ctx)
        return host

    def test_l_opportunity_mise_en_forme_est_commentee_et_fermee_une_seule_fois(self):
        host = self.publish(times=2)
        self.assertEqual([(42, "Shaped into #101, #102")], host.comments)
        self.assertEqual([42], host.closed)

    def test_c2_la_capability_decoupee_est_commentee_framed_into_et_fermee_une_seule_fois(self):
        host = self.publish(kind="Capability", times=2)
        self.assertEqual([(42, "Framed into #101, #102")], host.comments)
        self.assertEqual([42], host.closed)

    def test_une_autre_issue_ou_aucune_issue_reste_intacte(self):
        for host in (self.publish(kind="Feature"), self.publish(issue=None)):
            self.assertEqual(([], []), (host.comments, host.closed))


class TestActions(unittest.TestCase):
    def test_worktree_nomme_la_branche_avec_le_numero_et_un_slug_ascii(self):
        ctx = _ctx()
        r = actions.worktree(ctx)
        self.assertEqual(r.result, "ok")
        mine = ctx.state.context["repos"]["app"]
        self.assertEqual(mine["branch"], "runwright/42-ajouter-la-page-d-accueil")
        self.assertEqual(mine["worktree"], "/repo-wt")

    def test_worktree_rejoue_ne_recree_rien(self):
        ctx = _ctx()
        actions.worktree(ctx)
        actions.worktree(ctx)
        self.assertEqual(len(ctx.ports.orchestrator.created), 1)

    def test_proof_sans_commande_est_red_avec_la_raison(self):
        r = actions.proof(_ctx({"proof": {"command": ""}}))
        self.assertEqual(r.result, "red")
        self.assertIn("no proof command", r.data["reason"])

    def test_proof_lance_la_commande_dans_le_worktree(self):
        ctx = _ctx({"proof": {"command": "make test"}}, context={"repos": {"app": {"worktree": "/wt"}}})
        with mock.patch.object(actions, "_run", return_value=(0, "all good")) as run:
            r = actions.proof(ctx)
        self.assertEqual(r.result, "ok")
        self.assertEqual(run.call_args.args[:2], ("make test", "/wt"))

    def test_proof_prend_la_commande_du_repo_avant_celle_du_projet(self):
        ctx = _ctx({"proof": {"command": "make test"}}, context={"repos": {"app": {"worktree": "/wt"}}})
        ctx.repo["proof"] = "./gradlew test"
        with mock.patch.object(actions, "_run", return_value=(0, "")) as run:
            actions.proof(ctx)
        self.assertEqual(run.call_args.args[0], "./gradlew test")

    def test_proof_en_echec_garde_la_fin_de_la_sortie(self):
        ctx = _ctx({"proof": {"command": "make test"}}, context={"repos": {"app": {"worktree": "/wt"}}})
        with mock.patch.object(actions, "_run", return_value=(1, "x" * 10000 + "FIN")):
            r = actions.proof(ctx)
        self.assertEqual(r.result, "red")
        self.assertTrue(r.data["output"].endswith("FIN"))
        self.assertLessEqual(len(r.data["output"]), actions.OUTPUT_TAIL)

    def test_push_pousse_la_branche_depuis_le_worktree(self):
        ctx = _ctx(context={"repos": {"app": {"worktree": "/wt", "branch": "runwright/1-x"}}})
        with mock.patch.object(actions, "_run", return_value=(0, "")) as run:
            r = actions.push(ctx)
        self.assertEqual(r.result, "ok")
        self.assertEqual([mock.call(["git", "push", "-u", "origin", "HEAD:refs/heads/runwright/1-x"], "/wt"),
                          mock.call(["git", "rev-parse", "HEAD"], "/wt")], run.call_args_list)  # puis le commit noté

    def test_push_refuse_est_red(self):
        ctx = _ctx(context={"repos": {"app": {"worktree": "/wt", "branch": "b"}}})
        with mock.patch.object(actions, "_run", return_value=(1, "rejected")):
            self.assertEqual(actions.push(ctx).result, "red")

    def test_open_pull_request_ouvre_avec_closes_puis_reutilise(self):
        ctx = _ctx(context={"repos": {"app": {"branch": "runwright/42-x"}}})
        first = actions.open_pull_request(ctx)
        again = actions.open_pull_request(ctx)
        self.assertEqual(ctx.state.context["repos"]["app"]["pr"], 7)
        self.assertEqual(ctx.state.context["repos"]["app"]["pr_url"], "https://fake/pr/7")
        self.assertIn("Closes #42", ctx.ports.code_host.prs["runwright/42-x"].body)
        self.assertTrue(again.data["reused"])
        self.assertNotIn("reused", first.data)

    def test_worktree_d_un_shaping_sans_issue_nomme_la_branche_avec_l_id_court_et_la_demande(self):
        ctx = _ctx(issue=None, family="shaping", request="Une liste de souhaits")
        ctx.state.id = "shape-req-ab12"
        actions.worktree(ctx)
        self.assertEqual("runwright/shape-ab12-une-liste-de-souhaits", ctx.state.context["repos"]["app"]["branch"])

    def test_open_pull_request_d_un_shaping_ne_ferme_rien(self):
        ctx = _ctx(issue=None, family="shaping", request="Wishlist", context={"repos": {"app": {"branch": "b"}}})
        actions.open_pull_request(ctx)
        pr = ctx.ports.code_host.prs["b"]
        self.assertEqual("Wishlist", pr.title)
        self.assertNotIn("Closes", pr.body)

    def test_push_joue_tous_les_repos_en_jeu(self):
        for action in (actions.push, actions.wait_ci):
            with self.subTest(action=action.__name__):
                self.assertTrue(getattr(action, "plays_all_in_play", False))

    def test_wait_ci_traduit_les_statuts(self):
        ctx = _ctx(context={"repos": {"app": {"pr": 7}}})
        for statut, attendu in (("green", "ok"), ("none", "no_checks"), ("red", "red"), ("pending", "wait")):
            ctx.ports.code_host.ci = statut
            with mock.patch("time.sleep"):
                self.assertEqual(actions.wait_ci(ctx).result, attendu)

    def test_wait_ci_rouge_rapporte_les_checks_echoues_au_developer(self):
        ctx = _ctx(context={"repos": {"app": {"pr": 7}}})
        ctx.ports.code_host.ci = "red"
        ctx.ports.code_host.failed = [{"name": "lint", "link": "https://ci/1", "log": "E501 line too long"}]
        self.assertEqual("red", actions.wait_ci(ctx).result)
        rapport = ctx.state.context["reports"]["wait_ci"]
        self.assertEqual("red", rapport["result"])
        for attendu in ("CI is red on PR #7", "lint https://ci/1", "E501 line too long"):
            self.assertIn(attendu, rapport["summary"])

    def test_wait_ci_sans_check_passe_seulement_pour_un_repo_declare_sans_ci(self):
        for config, repo, attendu in (({}, {}, "no_checks"), ({"ci": {"required": False}}, {}, "ok"),
                                      ({}, {"ci_required": False}, "ok"),
                                      ({"ci": {"required": False}}, {"ci_required": True}, "no_checks")):
            ctx = _ctx(config, context={"repos": {"app": {"pr": 7}}})
            ctx.repo.update(repo)
            ctx.ports.code_host.ci = "none"
            with mock.patch("time.sleep"):
                self.assertEqual(attendu, actions.wait_ci(ctx).result)

    def test_wait_ci_rend_conflict_sur_une_pr_en_conflit_sans_attendre(self):
        ctx = _ctx(context={"repos": {"app": {"pr": 7}}})
        ctx.ports.code_host.ci, ctx.ports.code_host.merge_state = "none", "conflicting"
        with mock.patch("time.sleep") as pause:
            self.assertEqual("conflict", actions.wait_ci(ctx).result)
        pause.assert_not_called()

    def test_wait_ci_n_attend_une_mergeabilite_inconnue_que_si_la_ci_tourne(self):
        ctx = _ctx(context={"repos": {"app": {"pr": 7}}})
        ctx.ports.code_host.merge_state = "unknown"
        for statut, attendu in (("green", "unknown_mergeable"), ("pending", "wait"), ("red", "red")):
            ctx.ports.code_host.ci = statut
            with mock.patch("time.sleep"):
                self.assertEqual(attendu, actions.wait_ci(ctx).result)

    def test_wait_ci_conclut_sans_ci_au_bout_du_delai_de_grace_configure(self):
        ctx = _ctx({"ci": {"grace_seconds": 25, "required": False}}, context={"repos": {"app": {"pr": 7}}})
        ctx.ports.code_host.ci = "none"
        with mock.patch("time.sleep") as pause:
            self.assertEqual("ok", actions.wait_ci(ctx).result)
        self.assertEqual([10, 10, 5], [c.args[0] for c in pause.call_args_list])

    def test_wait_ci_n_ouvre_pas_le_merge_tant_que_les_checks_d_une_pr_neuve_ne_sont_pas_enregistres(self):
        """#7 : GitHub enregistre les checks d'une PR neuve quelques secondes après son ouverture. Lus trop tôt, ils
        sont vides (`none`) : wait_ci ne doit pas prendre ce vide pour « pas de CI » et laisser merger."""
        ctx = _ctx(context={"repos": {"app": {"branch": "runwright/7-x"}}})
        host = ctx.ports.code_host
        lectures = iter(["none", "pending"])  # vide à l'ouverture, puis les checks apparaissent
        host.ci_status = lambda project, pr: next(lectures, "pending")
        actions.open_pull_request(ctx)
        with mock.patch("time.sleep"):
            resultat = actions.wait_ci(ctx)
        self.assertNotEqual("ok", resultat.result, "a repo whose checks register late is merged as if it had no CI")
        self.assertEqual("wait", resultat.result)

    def test_merge_ne_remerge_pas_une_pr_deja_mergee(self):
        ctx = _ctx(context={"repos": {"app": {"pr": 7}}})
        actions.merge(ctx)
        actions.merge(ctx)
        self.assertEqual(ctx.ports.code_host.merged, [7])

    def test_merge_en_retard_merge_la_base_puis_pousse_avant_de_merger(self):
        ctx = _ctx(context={"repos": {"app": {"pr": 7, "branch": "runwright/1-x", "worktree": "/wt"}}})
        appels = []

        def faux(args, cwd, **_):
            appels.append(args)
            if args[:2] == ["git", "symbolic-ref"]:
                return 0, "origin/trunk\n"
            return (1 if args[:2] == ["git", "merge-base"] else 0), ""

        with mock.patch.object(actions, "_run", faux):
            r = actions.merge(ctx)
        self.assertEqual("ok", r.result)
        self.assertEqual(["git", "merge", "--no-edit", "origin/trunk"], appels[3])
        self.assertEqual(["git", "push", "-u", "origin", "HEAD:refs/heads/runwright/1-x"], appels[4])
        self.assertEqual([7], ctx.ports.code_host.merged)

    def test_merge_a_jour_ne_merge_pas_la_base(self):
        ctx = _ctx(context={"repos": {"app": {"pr": 7, "branch": "b", "worktree": "/wt"}}})
        with mock.patch.object(actions, "_run", return_value=(0, "")) as run:
            actions.merge(ctx)
        self.assertNotIn("merge", [c.args[0][1] for c in run.call_args_list])
        self.assertEqual([7], ctx.ports.code_host.merged)

    def test_merge_en_conflit_abandonne_le_merge_et_rend_conflict(self):
        ctx = _ctx(context={"repos": {"app": {"pr": 7, "branch": "b", "worktree": "/wt"}}})
        appels = []

        def faux(args, cwd, **_):
            appels.append(args)
            return (1, "CONFLICT") if args[:2] in (["git", "merge-base"], ["git", "merge"]) and "--abort" not in args else (0, "")

        with mock.patch.object(actions, "_run", faux):
            r = actions.merge(ctx)
        self.assertEqual("conflict", r.result)
        self.assertIn(["git", "merge", "--abort"], appels)
        self.assertEqual([], ctx.ports.code_host.merged)

    def test_un_repo_sans_pr_dit_comment_s_en_sortir(self):
        """#110 : un home entré en jeu après `publish` n'a pas de PR ; l'escalade dit quoi faire."""
        ctx = _ctx(context={"repos": {"app": {"worktree": "/wt", "branch": "b"}}})
        for action in (actions.wait_ci, actions.merge):
            with self.subTest(action=action.__name__), self.assertRaises(ValueError) as refus:
                action(ctx)
            self.assertEqual("app has no pull request: it joined the run after publish (a consulted role committed in "
                             "it); send the run back to proof", str(refus.exception))

    def test_merge_refuse_car_la_base_a_bouge_met_la_branche_a_jour_et_rend_base_modified(self):
        """#79 : le push de la base déplace la tête de la branche, wait_ci attend donc la CI sur celle-ci."""
        r, appels, ctx = self._merge_refuse_base_modifiee(code_du_merge_git=0)
        self.assertEqual(("base_modified", {"pr": 7}), (r.result, r.data))
        self.assertIn(["git", "merge", "--no-edit", "origin/main"], appels)
        self.assertEqual([["git", "push", "-u", "origin", "HEAD:refs/heads/b"], ["git", "rev-parse", "HEAD"]], appels[-2:])
        self.assertEqual([], ctx.ports.code_host.merged)

    def test_merge_refuse_car_la_base_a_bouge_et_en_conflit_rend_conflict(self):
        r, appels, _ = self._merge_refuse_base_modifiee(code_du_merge_git=1)
        self.assertEqual("conflict", r.result)
        self.assertIn(["git", "merge", "--abort"], appels)

    def _merge_refuse_base_modifiee(self, code_du_merge_git):
        """La branche est à jour avant le merge ; GitHub le refuse, et elle est alors en retard."""
        ctx = _ctx(context={"repos": {"app": {"pr": 7, "branch": "b", "worktree": "/wt"}}})
        refus = RuntimeError("GraphQL: Base branch was modified. Review and try the merge again. (mergePullRequest)")
        ctx.ports.code_host.merge = mock.Mock(side_effect=refus)
        appels = []

        def faux(args, cwd, shell=False, timeout=0):
            appels.append(args)
            if args[1] == "merge-base":
                return (1 if ctx.ports.code_host.merge.called else 0), ""
            if args[1] == "symbolic-ref":
                return 0, "origin/main\n"
            return (code_du_merge_git if args[1:3] == ["merge", "--no-edit"] else 0), ""

        with mock.patch.object(actions, "_run", faux):
            return actions.merge(ctx), appels, ctx

    def test_merge_attend_que_github_ait_calcule_la_mergeabilite_avant_de_merger(self):
        """#52 : juste après le feu vert de la CI (ou le push d'une mise à jour de la branche), GitHub recalcule la
        mergeabilité et la rend `unknown` ; `gh pr merge` échoue alors (« Pull Request is not mergeable ») alors que
        la PR est propre. merge doit relire la mergeabilité jusqu'à ce qu'elle soit connue, puis merger."""
        ctx = _ctx(context={"repos": {"app": {"pr": 7}}})
        host = ctx.ports.code_host
        lectures = iter(["unknown", "unknown", "mergeable"])  # GitHub calcule encore, puis conclut
        host.mergeable = lambda project, pr: host.merge_state
        host.merge_state = next(lectures)

        def merge_github(project, pr):
            if host.merge_state != "mergeable":
                raise RuntimeError("GraphQL: Pull Request is not mergeable (mergePullRequest)")
            host.merged.append(pr)

        def pause(_seconds):
            host.merge_state = next(lectures, "mergeable")

        host.merge = merge_github
        with mock.patch("time.sleep", side_effect=pause):
            r = actions.merge(ctx)
        self.assertEqual("ok", r.result)
        self.assertEqual([7], host.merged)

    def test_merge_rend_conflict_quand_github_conclut_au_conflit_au_moment_du_merge(self):
        """#52 : une PR que GitHub déclare `conflicting` au moment du merge suit la route `conflict` du workflow,
        pas une exception (escalade `action.error`)."""
        ctx = _ctx(context={"repos": {"app": {"pr": 7}}})
        host = ctx.ports.code_host
        host.merge_state = "conflicting"

        def merge_github(project, pr):
            raise RuntimeError("GraphQL: Pull Request is not mergeable (mergePullRequest)")

        host.merge = merge_github
        with mock.patch("time.sleep"):
            r = actions.merge(ctx)
        self.assertEqual("conflict", r.result)

    def test_publish_issues_met_le_lien_de_la_spec_dans_le_corps(self):
        draft = {"key": "a", "title": "A", "body": "Do it", "size": "small", "spec": "features/wishlist.md"}
        ctx = _ctx(context={"drafts": [draft]})
        r = actions.publish_issues(ctx)
        body = ctx.ports.code_host.issues[r.data["published"]["a"]].body
        self.assertIn("Spec: https://github.com/acme/app/blob/main/features/wishlist.md", body)
        self.assertEqual({}, issue_block.read(body))
        self.assertEqual(ctx.state.context["published"], r.data["published"])

    def test_publish_issues_resout_les_dependances_et_pose_la_taille(self):
        drafts = [
            {"key": "b", "title": "B", "blocked_by": ["a", 5], "size": "medium"},
            {"key": "a", "title": "A", "type": "Task", "size": "small"},
        ]
        ctx = _ctx(context={"drafts": drafts})
        r = actions.publish_issues(ctx)
        published = ctx.state.context["published"]
        self.assertEqual(r.result, "ok")
        self.assertLess(published["a"], published["b"])
        self.assertEqual(ctx.ports.code_host.issues[published["b"]].blocked_by, [published["a"], 5])
        self.assertIn((published["a"], "Runwright Size", "small"), ctx.ports.code_host.fields)

    def _etat_publie(self, config=None, context=None):
        ctx = _ctx(config=config, context={"drafts": [{"key": "a", "title": "A"}], **(context or {})})
        actions.publish_issues(ctx)
        return [value for _, name, value in ctx.ports.code_host.fields if name == "Runwright Status"]

    def test_publish_issues_pose_proposed_par_defaut(self):
        self.assertEqual(["proposed"], self._etat_publie())

    def test_publish_issues_pose_la_valeur_de_publish_as_de_la_config(self):
        self.assertEqual(["ready"], self._etat_publie(config={"queue": {"publish_as": "ready"}}))

    def test_publish_issues_prefere_publish_as_du_contexte_a_la_config(self):
        config = {"fields": {"status": "Ballet status"}, "queue": {"publish_as": "proposed"}}
        ctx = _ctx(config=config, context={"drafts": [{"key": "a", "title": "A"}], "publish_as": "ready"})
        actions.publish_issues(ctx)
        self.assertEqual([("Ballet status", "ready")], [(n, v) for _, n, v in ctx.ports.code_host.fields])

    def test_publish_issues_ecrit_le_bloc_des_repos_sans_la_taille(self):
        draft = {"key": "a", "title": "A", "body": "Do it", "size": "small", "repos": ["api", "web"]}
        ctx = _ctx(context={"drafts": [draft]})
        actions.publish_issues(ctx)
        body = ctx.ports.code_host.issues[ctx.state.context["published"]["a"]].body
        self.assertEqual({"repos": ["api", "web"]}, issue_block.read(body))
        self.assertTrue(body.startswith("Do it"))

    def test_open_pull_request_ouvre_dans_le_repo_github_du_repo(self):
        ctx = _ctx(context={"repos": {"api": {"branch": "b"}}})
        ctx.repo = {"name": "api", "path": "/api", "project": "acme/api"}
        actions.open_pull_request(ctx)
        self.assertIn("Closes acme/app#42", ctx.ports.code_host.prs["b"].body)

    def test_publish_issues_rejoue_ne_cree_pas_de_doublon(self):
        ctx = _ctx(context={"drafts": [{"key": "a", "title": "A", "size": "small"}]})
        actions.publish_issues(ctx)
        ctx.state.context.pop("published")
        actions.publish_issues(ctx)
        self.assertEqual(len([i for i in ctx.ports.code_host.issues.values() if i.title == "A"]), 1)

    def test_publish_issues_refuse_un_cycle(self):
        drafts = [{"key": "a", "title": "A", "blocked_by": ["b"]}, {"key": "b", "title": "B", "blocked_by": ["a"]}]
        with self.assertRaises(ValueError):
            actions.publish_issues(_ctx(context={"drafts": drafts}))

    def test_comment_report_commente_le_dernier_rapport(self):
        reports = {"plan": {"result": "done", "summary": "ancien"}, "build": {"result": "done", "summary": "fini"}}
        ctx = _ctx(context={"reports": reports})
        actions.comment_report(ctx)
        self.assertEqual(len(ctx.ports.code_host.comments), 1)
        self.assertIn("fini", ctx.ports.code_host.comments[0][1])

    def test_comment_report_sans_rapport_ne_fait_rien(self):
        ctx = _ctx()
        self.assertEqual(actions.comment_report(ctx).result, "ok")
        self.assertEqual(ctx.ports.code_host.comments, [])

    def test_cleanup_retire_le_worktree_une_seule_fois(self):
        ctx = _ctx(context={"repos": {"app": {"worktree": "/wt"}}})
        actions.cleanup(ctx)
        actions.cleanup(ctx)
        self.assertEqual(ctx.ports.orchestrator.removed, ["/wt"])

    def test_les_actions_du_projet_sont_ajoutees_au_registre(self):
        config = {"actions": {"lint": {"command": "make lint"}, "vide": {}}}
        reg = actions.registry(config)
        self.assertIn("lint", reg)
        self.assertNotIn("vide", reg)
        self.assertIn("worktree", reg)

    def test_une_action_de_projet_traduit_le_code_de_sortie(self):
        lint = actions.project_actions({"actions": {"lint": {"command": "make lint"}}})["lint"]
        ctx = _ctx(context={"repos": {"app": {"worktree": "/wt"}}})
        with mock.patch.object(actions, "_run", return_value=(0, "")):
            self.assertEqual(lint(ctx).result, "ok")
        with mock.patch.object(actions, "_run", return_value=(2, "oops")):
            self.assertEqual(lint(ctx).result, "red")


if __name__ == "__main__":
    unittest.main()


def _git(cwd, *args):
    """Lance git dans `cwd` (un vrai git local, jamais un remote réel) et rend sa sortie."""
    import subprocess
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class TestMergeBranchePublieeEnConflit(unittest.TestCase):
    """#24 : la PR d'un run en conflit avec main ne s'en remet jamais, le merge rebase et perd la résolution."""

    def setUp(self):
        import tempfile
        self.dossier = tempfile.TemporaryDirectory()
        self.addCleanup(self.dossier.cleanup)
        racine = self.dossier.name
        self.origin, self.main, self.wt = f"{racine}/origin.git", f"{racine}/main", f"{racine}/wt"
        _git(racine, "init", "-q", "--bare", "-b", "main", self.origin)
        for chemin in (self.main, self.wt):
            _git(racine, "clone", "-q", self.origin, chemin)
            _git(chemin, "config", "user.email", "t@t")
            _git(chemin, "config", "user.name", "t")
            _git(chemin, "config", "commit.gpgsign", "false")
        self._commit(self.main, "f.txt", "base\n", "base")
        _git(self.main, "push", "-q", "-u", "origin", "main")
        _git(self.wt, "fetch", "-q", "origin")
        _git(self.wt, "checkout", "-q", "-b", "runwright/12-x", "origin/main")

    def _commit(self, cwd, fichier, contenu, message):
        with open(f"{cwd}/{fichier}", "w") as f:
            f.write(contenu)
        _git(cwd, "add", fichier)
        _git(cwd, "commit", "-q", "-m", message)

    def test_merge_garde_la_resolution_d_un_merge_de_main_quand_main_avance_encore(self):
        # La branche du run change f.txt et est publiée (PR ouverte).
        self._commit(self.wt, "f.txt", "branche\n", "feat: branche")
        _git(self.wt, "push", "-q", "-u", "origin", "runwright/12-x")
        # Main change la même ligne : la PR est en conflit.
        self._commit(self.main, "f.txt", "main\n", "feat: main")
        _git(self.main, "push", "-q")
        # Le developer, renvoyé à code, merge main dans la branche et résout ; publish pousse en fast-forward.
        _git(self.wt, "fetch", "-q", "origin")
        import subprocess
        subprocess.run(["git", "merge", "-q", "--no-edit", "origin/main"], cwd=self.wt, capture_output=True)  # conflit
        with open(f"{self.wt}/f.txt", "w") as f:
            f.write("main\nbranche\n")
        _git(self.wt, "add", "f.txt")
        _git(self.wt, "commit", "-q", "--no-edit")
        _git(self.wt, "push", "-q", "origin", "runwright/12-x")
        publiee = _git(self.wt, "rev-parse", "HEAD")
        # Une autre PR (ou le commit de release) atterrit sur main avant l'action merge.
        self._commit(self.main, "autre.txt", "autre\n", "chore: release")
        _git(self.main, "push", "-q")

        ctx = _ctx(context={"repos": {"app": {"pr": 7, "branch": "runwright/12-x", "worktree": self.wt}}})
        r = actions.merge(ctx)

        self.assertEqual("ok", r.result, r.data.get("output", ""))
        self.assertEqual([7], ctx.ports.code_host.merged)
        distante = _git(self.wt, "rev-parse", "origin/runwright/12-x")
        _git(self.wt, "merge-base", "--is-ancestor", publiee, distante)  # la branche publiée n'est pas réécrite
        _git(self.wt, "merge-base", "--is-ancestor", "origin/main", distante)  # et elle est à jour de main
        self.assertEqual("main\nbranche\n", _git(self.wt, "show", f"{distante}:f.txt") + "\n")


class TestCleanupGardeLesCommitsNonPousses(unittest.TestCase):
    """#110 : `cleanup` ne retire jamais un worktree dont des commits ne sont sur aucun remote."""

    def setUp(self):
        import tempfile
        self.dossier = tempfile.TemporaryDirectory()
        self.addCleanup(self.dossier.cleanup)
        racine = self.dossier.name
        self.origin, self.wt = f"{racine}/origin.git", f"{racine}/wt"
        _git(racine, "init", "-q", "--bare", "-b", "main", self.origin)
        _git(racine, "clone", "-q", self.origin, self.wt)
        for cle, valeur in (("user.email", "t@t"), ("user.name", "t"), ("commit.gpgsign", "false")):
            _git(self.wt, "config", cle, valeur)
        self._commit("base")
        _git(self.wt, "push", "-q", "-u", "origin", "main")
        _git(self.wt, "checkout", "-q", "-b", "runwright/12-x", "origin/main")
        self.ctx = _ctx(context={"repos": {"app": {"branch": "runwright/12-x", "worktree": self.wt}}})

    def _commit(self, contenu):
        with open(f"{self.wt}/f.txt", "w") as f:
            f.write(contenu)
        _git(self.wt, "add", "f.txt")
        _git(self.wt, "commit", "-q", "-m", contenu)
        return _git(self.wt, "rev-parse", "HEAD")

    def _refuse(self, sha):
        r = actions.cleanup(self.ctx)
        self.assertEqual("red", r.result)
        self.assertEqual((self.wt, sha), (r.data["worktree"], r.data["unpushed"].strip()))
        self.assertEqual(f"worktree {self.wt} holds commits on no remote ({sha}): push or drop them, then retry",
                         r.data["reason"])
        self.assertEqual([], self.ctx.ports.orchestrator.removed)
        self.assertEqual(self.wt, self.ctx.state.context["repos"]["app"]["worktree"], "a retry must check again")

    def _retire(self):
        self.assertEqual("ok", actions.cleanup(self.ctx).result)
        self.assertEqual([self.wt], self.ctx.ports.orchestrator.removed)

    def test_un_commit_en_avance_sur_son_remote_est_refuse(self):
        self._refuse(self._commit("contrat"))

    def test_un_worktree_sans_commit_a_lui_est_retire(self):
        self._retire()

    def test_une_branche_poussee_puis_supprimee_du_remote_est_retiree(self):
        """Après un squash merge, la branche distante disparaît : ses commits ne sont plus sur aucun remote."""
        self._commit("feat")
        self.assertEqual("ok", actions.push(self.ctx).result)
        _git(self.origin, "branch", "-q", "-D", "runwright/12-x")
        _git(self.wt, "fetch", "-q", "--prune", "origin")
        self._retire()

    def test_un_commit_fait_apres_le_push_est_refuse(self):
        self._commit("feat")
        actions.push(self.ctx)
        self._refuse(self._commit("contrat"))

    def test_un_push_refuse_ne_note_rien(self):
        self._commit("feat")
        _git(self.wt, "remote", "set-url", "origin", f"{self.dossier.name}/absent.git")
        self.assertEqual("red", actions.push(self.ctx).result)
        self.assertNotIn("pushed", self.ctx.state.context["repos"]["app"])

    def test_une_erreur_de_git_est_refusee(self):
        import shutil
        shutil.rmtree(f"{self.wt}/.git")
        r = actions.cleanup(self.ctx)
        self.assertEqual("red", r.result)
        self.assertIn("cannot check", r.data["reason"])
        self.assertEqual([], self.ctx.ports.orchestrator.removed)

    def test_un_dossier_deja_parti_est_retire(self):
        import shutil
        shutil.rmtree(self.wt)
        self._retire()


class TestPushDuneBrancheSuffixee(unittest.TestCase):
    """#29 : la relance d'une issue dont la branche existe déjà ; Orca suffixe la branche du worktree (`-3`),
    le slot garde le nom demandé, et `push` pousse la vieille branche locale de ce nom au lieu du HEAD validé."""

    def setUp(self):
        import tempfile
        self.dossier = tempfile.TemporaryDirectory()
        self.addCleanup(self.dossier.cleanup)
        racine = self.dossier.name
        self.origin, self.wt = f"{racine}/origin.git", f"{racine}/wt"
        _git(racine, "init", "-q", "--bare", "-b", "main", self.origin)
        _git(racine, "clone", "-q", self.origin, self.wt)
        for cle, valeur in (("user.email", "t@t"), ("user.name", "t"), ("commit.gpgsign", "false")):
            _git(self.wt, "config", cle, valeur)
        self._commit("f.txt", "base\n", "base")
        _git(self.wt, "push", "-q", "-u", "origin", "main")
        # Un premier run a publié la branche (sa PR est ouverte) : la branche locale de ce nom existe.
        _git(self.wt, "checkout", "-q", "-b", "runwright/16-x")
        self._commit("f.txt", "ancien\n", "feat: premier passage")
        _git(self.wt, "push", "-q", "-u", "origin", "runwright/16-x")
        self.ancienne = _git(self.wt, "rev-parse", "HEAD")
        # La relance : le nom est pris, Orca crée le worktree sur `runwright/16-x-3` ; le developer y travaille.
        _git(self.wt, "checkout", "-q", "-b", "runwright/16-x-3")
        self._commit("f.txt", "valide\n", "fix: notes de review")
        self.validee = _git(self.wt, "rev-parse", "HEAD")

    def _commit(self, fichier, contenu, message):
        with open(f"{self.wt}/{fichier}", "w") as f:
            f.write(contenu)
        _git(self.wt, "add", fichier)
        _git(self.wt, "commit", "-q", "-m", message)

    def test_push_publie_le_head_du_worktree_sur_la_branche_du_slot(self):
        ctx = _ctx(context={"repos": {"app": {"branch": "runwright/16-x", "worktree": self.wt}}})

        r = actions.push(ctx)

        self.assertEqual("ok", r.result, r.data.get("output", ""))
        distante = _git(self.origin, "rev-parse", "refs/heads/runwright/16-x")
        self.assertNotEqual(self.ancienne, distante, "push a republié la vieille branche locale du même nom")
        self.assertEqual(self.validee, distante)
