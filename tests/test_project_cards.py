"""#143 : les cartes de projet de la sidebar. La page se joue dans `node`, comme pour l'anglais (#139)."""

import re
import shutil
import unittest

from tests.test_dashboard_english import EMPTY_OVERVIEW, PAGE, _play, _words

FLOWNEST, ANTIMURPHY = "FlowNestFR/flownest-specs", "bdridi/anti-murphy"
ALIASES = {FLOWNEST: "flownest", ANTIMURPHY: "antimurphy"}


def _runs(project: str, running: int = 0, needing: int = 0) -> list[dict]:
    """Les runs vivants d'un projet : ceux qui tournent, puis ceux qui attendent une décision."""
    statuses = ["running"] * running + ["escalated"] * needing
    return [{"id": f"{project}-{i}", "project": project, "status": status} for i, status in enumerate(statuses)]


def _overview(*live, **values) -> dict:
    """La vue d'ensemble de ces runs vivants, avec les alias du registre."""
    runs = [run for group in live for run in group]
    escalations = [{"run": run["id"], "project": run["project"]} for run in runs if run["status"] == "escalated"]
    return {**EMPTY_OVERVIEW, "projects": [FLOWNEST, ANTIMURPHY], "aliases": ALIASES, "live": runs,
            "escalations": escalations, **values}


def _sidebar(overview: dict, chosen: str = "all") -> list[str]:
    """Les cartes de la sidebar, dans l'ordre, ce projet choisi."""
    painted = _play(f"project = '{chosen}'; paintSide(); return elements.projects.innerHTML;", overview)
    return re.findall(r"<button\b.*?</button>", painted, re.S)


def _title(card: str) -> str:
    return re.search(r"<b>(.*?)</b>", card).group(1)


def _second_line(card: str) -> str | None:
    found = re.search(r"<small>(.*?)</small>", card)
    return found and found.group(1)


def _counters(card: str) -> str | None:
    """La ligne de compteurs d'une carte, telle qu'on la lit ; None quand elle n'en a pas."""
    found = re.findall(r'<span class="(?:w \w+|sep)"[^>]*>(.*?)</span>', card, re.S)
    return " ".join(map(_words, found)) or None


def _rule(selector: str) -> str:
    """La première règle CSS de ce sélecteur."""
    return re.search(rf"^\s*{re.escape(selector)} \{{([^}}]*)\}}", PAGE.read_text(), re.M).group(1)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class CardTest(unittest.TestCase):
    """C1 : la carte."""

    def test_l_alias_en_titre_et_le_nom_complet_dessous(self):
        card = _sidebar(_overview())[1]
        self.assertEqual(("flownest", FLOWNEST), (_title(card), _second_line(card)))
        self.assertRegex(card, r'<span class="av"[^>]*>F</span>')
        self.assertIn(f'data-project="{FLOWNEST}"', card)

    def test_all_projects_reste_en_tete_avec_les_totaux_de_la_machine(self):
        first = _sidebar(_overview(_runs(FLOWNEST, running=1), _runs(ANTIMURPHY, running=2, needing=1)))[0]
        self.assertEqual(("All projects", "2 projects"), (_title(first), _second_line(first)))
        self.assertEqual("3 running · 1 needs a decision", _counters(first))

    def test_la_carte_choisie_est_la_seule_marquee(self):
        cards = _sidebar(_overview(), chosen=FLOWNEST)
        self.assertEqual(["false", "true", "false"], [re.search(r'aria-pressed="(\w+)"', card).group(1) for card in cards])
        self.assertEqual([False, True, False], [card.startswith('<button class="pc on"') for card in cards])


class CardStyleTest(unittest.TestCase):
    """C1 : des cartes séparées et bordées, dans une sidebar d'environ 300 px."""

    def test_la_sidebar_fait_300_px(self):
        self.assertIn("body { display:grid; grid-template-columns:300px minmax(0, 1fr);", PAGE.read_text())

    def test_chaque_carte_est_bordee_et_separee_la_choisie_mise_en_avant(self):
        self.assertIn("border:1px solid var(--line)", _rule(".pc"))
        self.assertIn("gap:8px", _rule(".plist"))
        self.assertIn("border-color:var(--accent); background:var(--accent-bg)", _rule(".pc.on"))


def _flownest(running: int = 0, needing: int = 0) -> str:
    """La carte de `flownest`, avec ces runs vivants."""
    return _sidebar(_overview(_runs(FLOWNEST, running, needing)))[1]


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class CountersInWordsTest(unittest.TestCase):
    """C2 : les compteurs en toutes lettres."""

    def test_un_run_qui_tourne_et_rien_pour_les_decisions(self):
        self.assertEqual("1 running", _counters(_flownest(running=1)))

    def test_une_decision_attendue_en_orange(self):
        card = _flownest(needing=1)
        self.assertEqual("1 needs a decision", _counters(card))
        self.assertIn('<span class="w q">', card)
        self.assertIn(".pc-w .w.q { color:var(--q); }", PAGE.read_text())

    def test_les_deux_au_pluriel(self):
        self.assertEqual("2 running · 3 need a decision", _counters(_flownest(running=2, needing=3)))

    def test_un_run_en_attente_compte_parmi_ceux_qui_tournent(self):
        waiting = [{"id": "w", "project": FLOWNEST, "status": "waiting"}]
        self.assertEqual("1 running", _counters(_sidebar(_overview(waiting))[1]))

    def test_rien_de_vivant_aucun_compteur(self):
        cards = _sidebar(_overview(_runs(ANTIMURPHY, running=1)))
        self.assertIsNone(_counters(cards[1]))
        self.assertNotIn("pc-w", cards[1])
