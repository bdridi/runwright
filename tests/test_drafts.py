"""Le format des issues publiées par le shaping (`runwright/drafts.py`, ADR 0005)."""

import json
import unittest
from types import SimpleNamespace

from runwright import actions, drafts
from runwright.adapters.fake_code_host import FakeCodeHost

DRAFTS = [{"key": "b", "title": "Export", "body": "Do it", "spec": "features/export.md", "repos": ["api", "web"],
           "type": "Feature", "size": "medium", "milestone": "v1", "blocked_by": ["a", 5]},
          {"key": "a", "title": "Préparer"}]
CONFIG = {"fields": {"status": "Legacy status", "size": "Legacy size"},
          "queue": {"proposed": "à valider", "publish_as": "ready"}}


def _published_bodies(pile: list[dict], config: dict) -> dict:
    """Les corps que `publish_issues` écrit, par titre, à travers le code host factice."""
    host = FakeCodeHost()
    ctx = SimpleNamespace(state=SimpleNamespace(project="acme/app", issue=None, context={"drafts": pile}),
                          ports=SimpleNamespace(code_host=host), config=config, repo={"name": "app"})
    actions.publish_issues(ctx)
    return {issue.title: issue.body for issue in host.issues.values()}


def _description(pile: list[dict]) -> str:
    """La description d'une pull request de specs : de la prose autour du bloc des drafts, en fins de ligne CRLF."""
    block = json.dumps({"drafts": pile}, ensure_ascii=False, indent=2)
    return f"Specs of the export.\n\n```json # runwright-drafts\n{block}\n```\n\nMerge me.\n".replace("\n", "\r\n")


class OrderTest(unittest.TestCase):
    def test_un_draft_passe_apres_ceux_dont_il_depend(self):
        pile = [{"key": "c", "blocked_by": ["b", 5]}, {"key": "b", "blocked_by": ["a"]}, {"key": "a"}]
        self.assertEqual(["a", "b", "c"], [draft["key"] for draft in drafts.in_dependency_order(pile)])

    def test_une_dependance_circulaire_est_refusee(self):
        pile = [{"key": "a", "blocked_by": ["b"]}, {"key": "b", "blocked_by": ["a"]}]
        with self.assertRaisesRegex(ValueError, "circular dependency between drafts: a, b"):
            drafts.in_dependency_order(pile)


class ReadTest(unittest.TestCase):
    def test_un_json_de_drafts_ou_une_liste_se_lisent(self):
        self.assertEqual(DRAFTS, drafts.read(json.dumps({"drafts": DRAFTS})))
        self.assertEqual(DRAFTS, drafts.read(json.dumps(DRAFTS)))

    def test_le_bloc_d_une_description_se_lit_comme_le_json(self):
        pile = [{**DRAFTS[1], "body": "Run it:\n```sh\nmake\n```"}]
        self.assertEqual(pile, drafts.read(_description(pile)))

    def test_un_texte_sans_drafts_est_refuse(self):
        for text in ("Specs only.", "42", '{"other": []}'):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, "no runwright-drafts block"):
                drafts.read(text)

    def test_un_bloc_illisible_est_dit(self):
        with self.assertRaisesRegex(ValueError, "unreadable runwright-drafts block"):
            drafts.read("```json # runwright-drafts\n[{\n```\n")


class IssuesTest(unittest.TestCase):
    def test_le_corps_est_celui_que_publish_issues_ecrit(self):
        given = {issue["title"]: issue["body"] for issue in drafts.issues(DRAFTS, CONFIG, "acme/app")}
        self.assertEqual(_published_bodies(DRAFTS, CONFIG), given)

    def test_les_issues_sortent_dans_l_ordre_avec_les_champs_de_la_config_en_proposed(self):
        first, second = drafts.issues(DRAFTS, CONFIG, "acme/app")
        self.assertEqual({"key": "a", "title": "Préparer", "body": "", "type": None, "milestone": None, "blocked_by": [],
                          "status": {"field": "Legacy status", "value": "à valider"}, "size": None}, first)
        self.assertEqual(("b", "Feature", "v1", ["a", 5], {"field": "Legacy size", "value": "medium"}),
                         tuple(second[name] for name in ("key", "type", "milestone", "blocked_by", "size")))

    def test_sans_config_de_projet_ce_sont_des_issues_ordinaires(self):
        plain = drafts.issues(DRAFTS, None, "acme/app")[1]
        self.assertEqual([None] * 4, [plain[name] for name in ("type", "milestone", "status", "size")])
        self.assertEqual(("Export", ["a", 5]), (plain["title"], plain["blocked_by"]))
        self.assertIn("Spec: https://github.com/acme/app/blob/main/features/export.md", plain["body"])
        self.assertIn("```toml # runwright", plain["body"])


if __name__ == "__main__":
    unittest.main()
