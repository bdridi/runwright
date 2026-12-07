"""#143 : les cartes de projet de la sidebar. La page se joue dans `node`, comme pour l'anglais (#139)."""

import re
import shutil
import sqlite3
import unittest

from runwright.dashboard import server
from tests.test_dashboard import SCHEMA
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
    painted = _play(f"project = '{chosen}'; paintSide(); return elements['all-projects'].innerHTML + elements.projects.innerHTML;",
                    overview)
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


def _capacity(used: dict, building: int = 3, shaping: int = 2) -> dict:
    """La capacité de la vue d'ensemble : les couloirs d'`antimurphy` et ceux qui sont pris."""
    row = {"mission": None, "building": {"lanes": building, "layer": "project"},
           "shaping": {"lanes": shaping, "layer": "project"}}
    return {"machine": {"building": 10, "shaping": 10}, "projects": {ANTIMURPHY: row}, "used": {ANTIMURPHY: used},
            "findings": []}


def _lanes(card: str) -> list[tuple]:
    """Par couloir de la carte : ce qu'on en lit et ses segments, pris ou non."""
    found = re.findall(r'<span class="pc-lane (?:.*?)<span class="pc-segs"[^>]*>(.*?)</span>', card, re.S)
    labels = re.findall(r'<span class="pc-lane-t">(<span>.*?</span><b>.*?</b>)</span>', card, re.S)
    return [(_words(label), [taken == "on" for taken in re.findall(r'<i class="(\w*)">', segments)])
            for label, segments in zip(labels, found, strict=True)]


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class LabelledLanesTest(unittest.TestCase):
    """C3 : deux couloirs nommés."""

    def test_trois_couloirs_de_building_dont_deux_pris_et_deux_de_shaping_libres(self):
        card = _sidebar(_overview(capacity=_capacity({"building": 2})))[2]
        self.assertEqual([("Building 2/3", [True, True, False]), ("Shaping 0/2", [False, False])], _lanes(card))

    def test_all_projects_n_a_pas_de_couloirs(self):
        self.assertEqual([], _lanes(_sidebar(_overview(capacity=_capacity({})))[0]))

    def test_sans_capacite_la_carte_n_a_pas_de_couloirs(self):
        self.assertEqual([], _lanes(_sidebar(_overview())[2]))


class LaneStyleTest(unittest.TestCase):
    """C3 : les segments d'un couloir se partagent à parts égales toute la largeur de la carte."""

    def test_les_segments_remplissent_la_largeur(self):
        self.assertIn("display:flex; gap:3px; width:100%", _rule(".pc-segs"))
        self.assertIn("flex:1 1 0", _rule(".pc-segs i"))


HARBOR = "acme-labs/harbor-api"


def _served(aliases) -> dict:
    """La vue d'ensemble que le serveur rend d'une base où `flownest` et `harbor-api` ont un run, avec ce fournisseur."""
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.executescript(SCHEMA)
    connection.executemany("INSERT INTO runs(id, workflow, family, project, status) VALUES (?, 'build', 'building', ?, 'running')",
                           [("r1", FLOWNEST), ("r2", HARBOR)])
    overview = server.overview(connection, aliases=aliases)
    connection.close()
    return {**EMPTY_OVERVIEW, **{key: overview[key] for key in ("projects", "live", "escalations", "aliases")}}


def _names(cards: list[str]) -> list[tuple]:
    return [(_title(card), _second_line(card)) for card in cards[1:]]


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class UnknownProjectTest(unittest.TestCase):
    """C4 : un projet que le registre ne connaît pas."""

    def test_son_nom_complet_en_titre_sans_seconde_ligne(self):
        cards = _sidebar(_served(lambda: ALIASES))
        self.assertEqual([("flownest", FLOWNEST), (HARBOR, None)], _names(cards))
        self.assertEqual("1 running", _counters(cards[2]))

    def test_un_fournisseur_d_alias_en_panne_laisse_les_noms_complets(self):
        def broken():
            raise OSError("config.toml is unreadable")

        cards = _sidebar(_served(broken))
        self.assertEqual("All projects", _title(cards[0]))
        self.assertEqual([(FLOWNEST, None), (HARBOR, None)], _names(cards))
