"""Tests de l'adapter GitHub : un runner factice enregistre les commandes et rend des réponses préparées."""

import json
import unittest

from runwright.adapters.github import KNOWN_FIELDS, GitHub, GitHubError
from runwright.ports.code_host import IssueComment, ReviewComment

ISSUE_NODE = {
    "number": 7, "title": "FEAT-001", "body": "corps", "state": "OPEN", "url": "https://github.com/o/r/issues/7",
    "labels": {"nodes": [{"name": "bug"}]}, "milestone": {"title": "M1"}, "issueType": {"name": "Feature"},
    "blockedBy": {"nodes": [{"number": 3}]},
    "issueFieldValues": {"nodes": [{"name": "medium", "field": {"name": "Runwright Size"}}, {}]},
}


def _review(id, state, body, submitted_at="2026-12-01T10:00:00Z", login="boss"):
    return {"id": id, "state": state, "body": body, "submitted_at": submitted_at, "user": {"login": login}}


def _comment(review_id, path, line, original_line, body):
    return {"pull_request_review_id": review_id, "path": path, "line": line, "original_line": original_line,
            "body": body}


def graphql(data):
    return json.dumps({"data": data})


class FakeRunner:
    """Rend la première réponse dont le motif apparaît dans la commande ; enregistre tout."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, args, input=None):
        self.calls.append((args, input))
        text = " ".join(args)
        for pattern, answer in self.responses:
            if pattern in text:
                if isinstance(answer, Exception):
                    raise answer
                return answer
        return ""

    def commands(self):
        return [" ".join(args) for args, _ in self.calls]


class SequenceRunner(FakeRunner):
    """Rend les réponses dans l'ordre des appels."""

    def __init__(self, *answers):
        super().__init__()
        self.answers = list(answers)

    def __call__(self, args, input=None):
        self.calls.append((args, input))
        return self.answers.pop(0)


class GitHubTest(unittest.TestCase):
    def test_get_issue_lit_type_champs_labels_et_blocages(self):
        runner = FakeRunner(("graphql", graphql({"repository": {"issue": ISSUE_NODE}})))
        issue = GitHub(runner).get_issue("o/r", 7)
        self.assertEqual((issue.title, issue.state, issue.type, issue.milestone), ("FEAT-001", "open", "Feature", "M1"))
        self.assertEqual(issue.labels, ["bug"])
        self.assertEqual(issue.fields, {"Runwright Size": "medium"})
        self.assertEqual(issue.blocked_by, [3])
        args = runner.calls[0][0]
        self.assertIn("owner=o", args)
        self.assertIn("name=r", args)
        self.assertIn("number=7", args)

    def test_issue_field_options_lit_les_champs_du_proprietaire_sans_issue(self):
        nodes = [{"id": "F1", "name": "Runwright Status"}, {}, {"id": "F2", "name": "Runwright Size"}]
        runner = FakeRunner(("graphql", graphql({"repositoryOwner": {"id": "O", "issueFields": {"nodes": nodes}}})))
        self.assertEqual(GitHub(runner).issue_field_options("o/r"),
                         {"Runwright Status": [], "Runwright Size": []})
        args = runner.calls[0][0]
        self.assertIn("owner=o", args)
        self.assertNotIn("name=r", args)
        self.assertNotIn("issue(", " ".join(args))

    def test_secret_names_liste_les_secrets_actions_du_repo(self):
        runner = FakeRunner(("secret list", json.dumps([{"name": "A"}, {"name": "B"}])))
        self.assertEqual(GitHub(runner).secret_names("o/r"), ["A", "B"])
        self.assertEqual(runner.commands(), ["secret list -R o/r --json name"])

    def test_get_issue_absente_leve_une_erreur_en_anglais(self):
        runner = FakeRunner(("graphql", graphql({"repository": {"issue": None}})))
        with self.assertRaisesRegex(GitHubError, "not found"):
            GitHub(runner).get_issue("o/r", 9)

    def test_une_erreur_graphql_est_levee(self):
        runner = FakeRunner(("graphql", json.dumps({"errors": [{"message": "boom"}]})))
        with self.assertRaisesRegex(GitHubError, "boom"):
            GitHub(runner).get_issue("o/r", 1)

    def test_create_issue_construit_la_commande_et_pose_les_blocages(self):
        runner = FakeRunner(
            ("issue create", "https://github.com/o/r/issues/7\n"),
            ("blocker: issue", graphql({"repository": {"issue": {"id": "I7"}, "blocker": {"id": "I3"}}})),
            ("addBlockedBy", graphql({"addBlockedBy": {}})),
            ("issueType", graphql({"repository": {"issue": ISSUE_NODE}})))
        issue = GitHub(runner).create_issue("o/r", "FEAT-001", "corps", "Feature", "M1", [3])
        self.assertEqual(issue.number, 7)
        create, create_input = runner.calls[0]
        self.assertEqual(create, ["issue", "create", "--repo", "o/r", "--title", "FEAT-001", "--body-file", "-",
                                  "--type", "Feature", "--milestone", "M1"])
        self.assertEqual(create_input, "corps")
        link = [args for args, _ in runner.calls if "addBlockedBy" in " ".join(args)][0]
        self.assertIn("issue=I7", link)
        self.assertIn("blocker=I3", link)

    def test_create_issue_sans_type_ni_milestone_les_omet(self):
        runner = FakeRunner(("issue create", "https://github.com/o/r/issues/7"),
                            ("issueType", graphql({"repository": {"issue": ISSUE_NODE}})))
        GitHub(runner).create_issue("o/r", "t", "b")
        self.assertNotIn("--type", runner.calls[0][0])
        self.assertNotIn("--milestone", runner.calls[0][0])

    def test_create_issue_refuse_de_se_bloquer_soi_meme(self):
        runner = FakeRunner(("issue create", "https://github.com/o/r/issues/7"))
        with self.assertRaisesRegex(GitHubError, "itself"):
            GitHub(runner).create_issue("o/r", "t", "b", blocked_by=[7])

    def test_find_issue_by_title_cherche_ouvertes_et_fermees_avec_titre_exact(self):
        runner = FakeRunner(
            ("issue list", json.dumps([{"number": 9, "title": "FEAT-001 bis"}, {"number": 7, "title": "FEAT-001"}])),
            ("issueType", graphql({"repository": {"issue": ISSUE_NODE}})))
        issue = GitHub(runner).find_issue_by_title("o/r", "FEAT-001")
        self.assertEqual(issue.number, 7)
        self.assertIn("--state all", runner.commands()[0])

    def test_find_issue_by_title_sans_correspondance_rend_none(self):
        runner = FakeRunner(("issue list", json.dumps([{"number": 9, "title": "autre"}])))
        self.assertIsNone(GitHub(runner).find_issue_by_title("o/r", "FEAT-001"))

    def test_issues_with_label_lit_ouvertes_et_fermees_avec_leur_corps(self):
        listed = [{"number": 3, "title": "Defect", "body": "b", "state": "CLOSED", "labels": [{"name": "x"}], "url": "u"}]
        runner = FakeRunner(("issue list", json.dumps(listed)))
        [issue] = GitHub(runner).issues_with_label("o/r", "runwright:defect")
        self.assertEqual((issue.number, issue.state, issue.body, issue.labels), (3, "closed", "b", ["x"]))
        self.assertIn("--label runwright:defect --state all", runner.commands()[0])

    def test_reopen_issue(self):
        runner = FakeRunner()
        GitHub(runner).reopen_issue("o/r", 3)
        self.assertEqual(runner.commands(), ["issue reopen 3 --repo o/r"])

    def test_close_issue(self):
        runner = FakeRunner(("issue close", ""))
        GitHub(runner).close_issue("o/r", 3)
        self.assertEqual(runner.commands(), ["issue close 3 --repo o/r"])

    def test_comment_envoie_le_corps_sur_l_entree_standard(self):
        runner = FakeRunner()
        GitHub(runner).comment("o/r", 7, "salut")
        self.assertEqual(runner.calls[0], (["issue", "comment", "7", "--repo", "o/r", "--body-file", "-"], "salut"))

    def test_set_field_pose_le_champ_d_issue(self):
        fields = {"repository": {"issue": {"id": "I7"}}, "repositoryOwner": {"issueFields": {"nodes": [
            {}, {"id": "F1", "name": "Runwright Size", "options": [{"id": "O1", "name": "small"}, {"id": "O2", "name": "medium"}]}]}}}
        runner = FakeRunner(("issueFields", graphql(fields)), ("setIssueFieldValue", graphql({})))
        GitHub(runner).set_field("o/r", 7, "Runwright Size", "medium")
        mutation = runner.calls[1][0]
        self.assertIn("issue=I7", mutation)
        self.assertIn("field=F1", mutation)
        self.assertIn("option=O2", mutation)

    def test_set_field_inconnu_de_runwright_se_replie_sur_un_label(self):
        fields = {"repository": {"issue": {"id": "I7"}}, "repositoryOwner": {"issueFields": {"nodes": []}}}
        runner = FakeRunner(("issueFields", graphql(fields)))
        GitHub(runner).set_field("o/r", 7, "Priority", "high")
        self.assertEqual(runner.commands()[1], "label create Priority:high --repo o/r --force")
        self.assertEqual(runner.commands()[2], "issue edit 7 --repo o/r --add-label Priority:high")

    def test_un_champ_de_runwright_absent_est_cree_au_premier_usage_puis_pose(self):
        missing = {"repository": {"issue": {"id": "I7"}}, "repositoryOwner": {"id": "U1", "issueFields": {"nodes": []}}}
        created = {"repository": {"issue": {"id": "I7"}}, "repositoryOwner": {"id": "U1", "issueFields": {"nodes": [
            {"id": "F9", "name": "Runwright Trust", "options": [{"id": "O1", "name": "full"}, {"id": "O2", "name": "review"}]}]}}}
        runner = SequenceRunner(graphql(missing), graphql(missing), graphql({}), graphql(created), graphql({}))
        GitHub(runner).set_field("o/r", 7, "Runwright Trust", "review")
        create = " ".join(runner.calls[2][0])
        self.assertIn("createIssueField", create)
        self.assertIn('name: "supervised"', create)
        self.assertIn("owner=U1", create)
        self.assertIn("option=O2", " ".join(runner.calls[4][0]))

    def test_c4_le_champ_de_statut_cree_par_l_adapter_offre_rework(self):
        missing = {"repository": {"issue": {"id": "I7"}}, "repositoryOwner": {"id": "U1", "issueFields": {"nodes": []}}}
        created = {"repository": {"issue": {"id": "I7"}}, "repositoryOwner": {"id": "U1", "issueFields": {"nodes": [
            {"id": "F9", "name": "Runwright Status", "options": [{"id": "O1", "name": "rework"}]}]}}}
        runner = SequenceRunner(graphql(missing), graphql(missing), graphql({}), graphql(created), graphql({}))
        GitHub(runner).set_field("o/r", 7, "Runwright Status", "rework")
        self.assertIn('name: "rework"', " ".join(runner.calls[2][0]))

    def test_les_champs_de_runwright_offrent_qualified_et_la_taille_l(self):
        self.assertEqual(KNOWN_FIELDS["Runwright Status"], ["proposed", "qualified", "ready", "rework", "running", "to-approve", "approved", "blocked"])
        self.assertEqual(KNOWN_FIELDS["Runwright Size"], ["tiny", "small", "medium", "large"])

    def test_set_field_avec_option_inconnue_est_refuse(self):
        fields = {"repository": {"issue": {"id": "I7"}}, "repositoryOwner": {"issueFields": {"nodes": [
            {"id": "F1", "name": "Runwright Size", "options": [{"id": "O1", "name": "small"}]}]}}}
        runner = FakeRunner(("issueFields", graphql(fields)))
        with self.assertRaisesRegex(GitHubError, "no option 'XL'"):
            GitHub(runner).set_field("o/r", 7, "Runwright Size", "XL")

    def test_add_label_cree_puis_pose(self):
        runner = FakeRunner()
        GitHub(runner).add_label("o/r", 7, "ready")
        self.assertEqual(runner.commands(), ["label create ready --repo o/r --force",
                                             "issue edit 7 --repo o/r --add-label ready"])

    def test_remove_label_le_retire_de_l_issue(self):
        runner = FakeRunner()
        GitHub(runner).remove_label("o/r", 7, "verdict:reshape")
        self.assertEqual(runner.commands(), ["issue edit 7 --repo o/r --remove-label verdict:reshape"])

    def test_get_milestone_trouve_par_titre_ou_rend_none(self):
        listed = json.dumps([{"title": "M1", "description": "d", "state": "closed"}, {"title": "M2"}])
        runner = FakeRunner(("milestones", listed))
        milestone = GitHub(runner).get_milestone("o/r", "M1")
        self.assertEqual((milestone.title, milestone.description, milestone.state), ("M1", "d", "closed"))
        self.assertIsNone(GitHub(runner).get_milestone("o/r", "M9"))

    def test_milestone_issues_lit_les_issues_du_milestone(self):
        data = {"repository": {"milestones": {"nodes": [
            {"title": "M10", "issues": {"nodes": []}}, {"title": "M1", "issues": {"nodes": [ISSUE_NODE]}}]}}}
        runner = FakeRunner(("milestones(", graphql(data)))
        issues = GitHub(runner).milestone_issues("o/r", "M1")
        self.assertEqual([issue.number for issue in issues], [7])
        self.assertEqual(GitHub(FakeRunner(("milestones(", graphql(data)))).milestone_issues("o/r", "M2"), [])

    def test_issues_with_field_rend_les_issues_ouvertes_de_la_valeur_sur_toutes_les_pages(self):
        other = {**ISSUE_NODE, "number": 8, "issueFieldValues": {"nodes": [
            {"name": "ready", "field": {"name": "Status"}}]}}
        labelled = {**ISSUE_NODE, "number": 9, "labels": {"nodes": [{"name": "Status:ready"}]}}
        first = {"repository": {"issues": {"pageInfo": {"hasNextPage": True, "endCursor": "C1"},
                                           "nodes": [ISSUE_NODE, other]}}}
        second = {"repository": {"issues": {"pageInfo": {"hasNextPage": False, "endCursor": None},
                                            "nodes": [labelled]}}}
        runner = FakeRunner(("after=C1", graphql(second)), ("states: OPEN", graphql(first)))
        found = GitHub(runner).issues_with_field("o/r", "Status", "ready")
        self.assertEqual([issue.number for issue in found], [8, 9])
        self.assertEqual(len(runner.calls), 2)

    def test_find_pull_request_filtre_par_branche(self):
        listed = json.dumps([{"number": 4, "headRefName": "runwright/7", "state": "MERGED", "url": "u"}])
        runner = FakeRunner(("pr list", listed))
        pr = GitHub(runner).find_pull_request("o/r", "runwright/7")
        self.assertEqual((pr.number, pr.branch, pr.state), (4, "runwright/7", "merged"))
        self.assertIn("--head runwright/7", runner.commands()[0])
        self.assertIsNone(GitHub(FakeRunner(("pr list", "[]"))).find_pull_request("o/r", "x"))

    def test_open_pull_request_cree_puis_relit(self):
        listed = json.dumps([{"number": 4, "headRefName": "runwright/7", "state": "OPEN", "url": "u"}])
        runner = FakeRunner(("pr list", listed))
        pr = GitHub(runner).open_pull_request("o/r", "runwright/7", "titre", "corps")
        self.assertEqual(pr.number, 4)
        self.assertEqual(runner.calls[0], (["pr", "create", "--repo", "o/r", "--head", "runwright/7", "--title", "titre",
                                            "--body-file", "-"], "corps"))

    def _ci(self, checks):
        runner = FakeRunner(("statusCheckRollup", json.dumps({"statusCheckRollup": checks})))
        return GitHub(runner).ci_status("o/r", 4)

    def test_ci_status_none_sans_check(self):
        self.assertEqual(self._ci([]), "none")

    def test_ci_status_green(self):
        self.assertEqual(self._ci([{"status": "COMPLETED", "conclusion": "SUCCESS"},
                                   {"__typename": "StatusContext", "state": "SUCCESS"}]), "green")

    def test_ci_status_red_prime_sur_pending(self):
        self.assertEqual(self._ci([{"status": "IN_PROGRESS"}, {"status": "COMPLETED", "conclusion": "FAILURE"}]), "red")

    def test_ci_status_pending(self):
        self.assertEqual(self._ci([{"status": "COMPLETED", "conclusion": "SUCCESS"}, {"status": "QUEUED"}]), "pending")

    def test_failed_checks_lit_les_checks_rouges_et_la_fin_de_leur_journal(self):
        rollup = [{"name": "unit", "status": "COMPLETED", "conclusion": "SUCCESS", "detailsUrl": "https://gh/o/r/actions/runs/9/job/1"},
                  {"name": "lint", "status": "COMPLETED", "conclusion": "FAILURE", "detailsUrl": "https://gh/o/r/actions/runs/9/job/2"}]
        runner = FakeRunner(("statusCheckRollup", json.dumps({"statusCheckRollup": rollup})),
                            ("run view", "x" * 5000 + "E501 too long"))
        [check] = GitHub(runner).failed_checks("o/r", 4)
        self.assertEqual(("lint", "https://gh/o/r/actions/runs/9/job/2"), (check["name"], check["link"]))
        self.assertTrue(check["log"].endswith("E501 too long"))
        self.assertEqual(4000, len(check["log"]))
        self.assertIn("run view --job 2 --repo o/r --log-failed", runner.commands()[1])

    def test_failed_checks_sans_journal_lisible_garde_le_check(self):
        rollup = [{"name": "ext", "state": "FAILURE", "__typename": "StatusContext", "targetUrl": "https://ext/1"}]
        runner = FakeRunner(("statusCheckRollup", json.dumps({"statusCheckRollup": rollup})))
        self.assertEqual([{"name": "ext", "link": "https://ext/1", "log": ""}], GitHub(runner).failed_checks("o/r", 4))

    def test_mergeable_est_lu_en_minuscules(self):
        runner = FakeRunner(("mergeable", json.dumps({"mergeable": "CONFLICTING"})))
        self.assertEqual("conflicting", GitHub(runner).mergeable("o/r", 4))

    def test_rerun_ci_relance_les_runs_en_echec_de_la_branche(self):
        runner = FakeRunner(
            ("pr view", json.dumps({"number": 4, "headRefName": "runwright/7", "state": "OPEN", "url": ""})),
            ("run list", json.dumps([{"databaseId": 11, "conclusion": "failure"},
                                     {"databaseId": 12, "conclusion": "success"}])))
        GitHub(runner).rerun_ci("o/r", 4)
        self.assertEqual(runner.commands()[-1], "run rerun 11 --repo o/r --failed")
        self.assertEqual(len([c for c in runner.commands() if c.startswith("run rerun")]), 1)

    def test_merge_en_squash_avec_suppression_de_branche(self):
        runner = FakeRunner()
        GitHub(runner).merge("o/r", 4)
        self.assertEqual(runner.calls[0][0], ["pr", "merge", "4", "--repo", "o/r", "--squash", "--delete-branch"])

    def test_pull_request_lit_une_pr(self):
        runner = FakeRunner(("pr view", json.dumps({"number": 4, "headRefName": "b", "state": "CLOSED", "url": "u"})))
        pr = GitHub(runner).pull_request("o/r", 4)
        self.assertEqual((pr.number, pr.branch, pr.state, pr.url), (4, "b", "closed", "u"))

    def test_change_requests_lit_les_reviews_et_leurs_commentaires_sur_toutes_les_pages(self):
        reviews = (json.dumps([_review(2, "CHANGES_REQUESTED", "Rename x", "2026-12-02T10:00:00Z")])
                   + json.dumps([_review(1, "CHANGES_REQUESTED", "Older", "2026-12-01T10:00:00Z")]))
        comments = (json.dumps([_comment(2, "a.py", 12, None, "too long"), _comment(9, "z.py", 1, 1, "other review")])
                    + json.dumps([_comment(2, "b.py", None, 7, "outdated"), _comment(2, "c.py", None, None, "file")]))
        runner = FakeRunner(("pulls/5/reviews", reviews), ("pulls/5/comments", comments),
                            ("pr view", json.dumps({"author": {"login": "boss"}})))
        found = GitHub(runner).change_requests("o/r", 5)
        self.assertEqual([(r.id, r.body, r.submitted_at) for r in found],
                         [(1, "Older", "2026-12-01T10:00:00Z"), (2, "Rename x", "2026-12-02T10:00:00Z")])
        self.assertEqual(found[0].comments, [])
        self.assertEqual(found[1].comments, [ReviewComment("a.py", 12, "too long"), ReviewComment("b.py", 7, "outdated"),
                                             ReviewComment("c.py", None, "file")])
        self.assertEqual(runner.commands(), ["api --paginate repos/o/r/pulls/5/reviews",
                                             "pr view 5 --repo o/r --json author",
                                             "api --paginate repos/o/r/pulls/5/comments"])

    def test_issue_comments_lit_toutes_les_pages_sans_filtre_de_date(self):
        pages = (json.dumps([{"body": "first", "created_at": "2026-12-01T10:00:00Z", "user": {"login": "boss"}}])
                 + json.dumps([{"body": "second", "created_at": "2026-12-02T10:00:00Z", "user": None}]))
        runner = FakeRunner(("issues/7/comments", pages))
        found = GitHub(runner).issue_comments("o/r", 7)
        self.assertEqual([IssueComment("first", "2026-12-01T10:00:00Z", "boss"), IssueComment("second", "2026-12-02T10:00:00Z", "")], found)
        self.assertEqual(["api --paginate repos/o/r/issues/7/comments"], runner.commands())

    def test_change_requests_sans_review_qui_compte_ne_lit_pas_les_commentaires(self):
        runner = FakeRunner(("pulls/5/reviews", "[]"), ("pr view", json.dumps({"author": {"login": "boss"}})))
        self.assertEqual(GitHub(runner).change_requests("o/r", 5), [])
        self.assertNotIn("api --paginate repos/o/r/pulls/5/comments", runner.commands())

    def test_change_requests_compte_le_revise_commente_par_l_auteur_de_la_pr_sans_son_prefixe(self):
        reviews = [_review(1, "COMMENTED", "/revise use the store")]
        runner = FakeRunner(("pulls/5/reviews", json.dumps(reviews)), ("pulls/5/comments", "[]"),
                            ("pr view", json.dumps({"author": {"login": "boss"}})))
        self.assertEqual([r.body for r in GitHub(runner).change_requests("o/r", 5)], ["use the store"])
        self.assertIn("pr view 5 --repo o/r --json author", runner.commands())

    def test_change_requests_ignore_les_autres_reviews(self):
        reviews = [_review(1, "APPROVED", "/revise ok"), _review(2, "COMMENTED", "a thought"),
                   _review(3, "COMMENTED", "/revise no", login="someone"), _review(4, "DISMISSED", "old")]
        runner = FakeRunner(("pulls/5/reviews", json.dumps(reviews)),
                            ("pr view", json.dumps({"author": {"login": "boss"}})))
        self.assertEqual(GitHub(runner).change_requests("o/r", 5), [])

    def test_l_erreur_du_runner_remonte(self):
        runner = FakeRunner(("pr merge", GitHubError("merge refused")))
        with self.assertRaisesRegex(GitHubError, "merge refused"):
            GitHub(runner).merge("o/r", 4)


if __name__ == "__main__":
    unittest.main()
