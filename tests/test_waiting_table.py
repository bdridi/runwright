"""#194 : sous les runs vivants, la table « Ready, waiting to start ». La page se joue dans `node` (#139)."""

import re
import shutil
import unittest

from tests.test_dashboard_english import EMPTY_OVERVIEW, _labels, _play, _words

MURPHY, TETHER = "acme/anti-murphy", "acme/tether"


def _row(project: str, issue: int, title: str, workflow: str) -> dict:
    return {"project": project, "issue": issue, "title": title, "workflow": workflow,
            "url": f"https://github.com/{project}/issues/{issue}"}


WAITING = [_row(MURPHY, 12, "Retry the upload", "build"), _row(MURPHY, 9, "Fix the <b> tag", "heal"),
           _row(TETHER, 3, "Dark mode", "strict-quick")]


def _page(waiting: list | None, choose: str = "all") -> str:
    """Le HTML de la vue d'ensemble de ce projet (ou de tous), avec cette file."""
    return _play(f"project = '{choose}'; return overviewPage();", {**EMPTY_OVERVIEW, "waiting": waiting})


def _section(html: str, title: str = "Ready, waiting to start") -> str:
    return re.search(rf"<section><h3>{title}</h3>(.*?)</section>", html, re.S).group(1)


def _lines(html: str) -> list[list[str]]:
    """Les cellules lues de chaque ligne de la table."""
    return [_labels(row, "td") for row in re.findall(r"<tr>\s*(<td.*?)</tr>", _section(html), re.S)]


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class OverviewTableTest(unittest.TestCase):
    """C1 : la vue d'ensemble."""

    def test_la_table_suit_les_runs_vivants(self):
        titles = _labels(_page(WAITING), "h3")
        self.assertEqual(titles[titles.index("Live runs") + 1], "Ready, waiting to start")

    def test_ses_colonnes(self):
        self.assertEqual(_labels(_section(_page(WAITING)), "th"), ["Project", "Issue", "Title", "Workflow"])

    def test_une_ligne_par_issue_dans_l_ordre_recu(self):
        self.assertEqual(_lines(_page(WAITING)), [
            [MURPHY, "#12", "Retry the upload", "build"], [MURPHY, "#9", "Fix the &lt;b&gt; tag", "heal"],
            [TETHER, "#3", "Dark mode", "strict-quick"]])


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ProjectTableTest(unittest.TestCase):
    """C2 : la page d'un projet."""

    def test_seules_les_issues_du_projet(self):
        self.assertEqual([line[1] for line in _lines(_page(WAITING, MURPHY))], ["#12", "#9"])


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class NothingOrUnknownTest(unittest.TestCase):
    """C3 : rien n'attend, ou on ne sait pas."""

    def read(self, html: str) -> str:
        return _words(_section(html))

    def test_une_file_vide_se_dit_en_une_ligne_sans_table(self):
        html = _page([])
        self.assertEqual(self.read(html), "Nothing is waiting to start")
        self.assertNotIn("<table", _section(html))

    def test_un_projet_sans_issue_en_attente(self):
        self.assertEqual(self.read(_page(WAITING, "acme/shop")), "Nothing is waiting to start")

    def test_sans_instantane_la_file_n_est_pas_dite_vide(self):
        for choose in ("all", MURPHY):
            self.assertEqual(self.read(_page(None, choose)), "Queue not read yet")


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class IssueLinkTest(unittest.TestCase):
    """C4 : le numéro ouvre l'issue sur GitHub."""

    def test_chaque_numero_est_un_lien_vers_l_url_de_l_issue_dans_un_nouvel_onglet(self):
        links = re.findall(r'<a class="iss" href="([^"]+)" target="_blank" rel="noopener"', _section(_page(WAITING)))
        self.assertEqual(links, [row["url"] for row in WAITING])

    def test_une_ligne_sans_url_garde_un_lien_vers_l_issue(self):
        html = _page([{**WAITING[0], "url": ""}])
        self.assertIn(f'href="https://github.com/{MURPHY}/issues/12"', _section(html))
