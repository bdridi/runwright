"""#144 : la liste des projets défile seule, se cherche, et devient un tiroir sur un téléphone. La page se joue dans
`node`, comme pour l'anglais (#139)."""

import json
import re
import shutil
import subprocess
import unittest

from tests.node_script import run_node
from tests.test_dashboard_english import EMPTY_OVERVIEW, PAGE, _play, _words
from tests.test_project_cards import _rule, _title

# La machine occupée de l'aperçu : huit projets, dont trois du même propriétaire.
EIGHT = {"bdridi/runwright": "runwright", "bdridi/anti-murphy": "antimurphy", "bdridi/tether": "tether",
         "FlowNestFR/flownest-specs": "flownest", "acme-labs/harbor-api": "harbor", "acme-labs/atelier-shop": "atelier",
         "lumo-app/lumo": "lumo", "nova-co/orbit": "orbit"}


def _machine(projects: int = 8, **values) -> dict:
    """La vue d'ensemble d'une machine de ses `projects` premiers projets."""
    aliases = dict(list(EIGHT.items())[:projects])
    return {**EMPTY_OVERVIEW, "projects": list(aliases), "aliases": aliases, **values}


def _titles(html: str) -> list[str]:
    return [_title(card) for card in re.findall(r"<button\b[^>]*data-project.*?</button>", html, re.S)]


def _sidebar_markup() -> str:
    return re.search(r'<aside class="side">.*?</aside>', PAGE.read_text(), re.S).group()


# Un navigateur qui joue tout le script : il retient les écouteurs, les classes, le focus et ce qui est rendu inerte.
LIVE_BROWSER = """
const given = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const elements = {}, parts = {}, listeners = {}, queries = {};
let focused = null;
const classes = () => { const set = new Set(); return {toggle:(c, on) => on ? set.add(c) : set.delete(c), contains:c => set.has(c)}; };
const element = name => ({name, innerHTML:'', textContent:'', title:'', value:'', dataset:{}, attributes:{}, children:[], inert:false,
  clientWidth:900, scrollTop:0, setAttribute(key, value) { this.attributes[key] = String(value); }, focus() { focused = this.name; },
  cloneNode() { return {name:this.name}; }, replaceChildren(...nodes) { this.children = nodes.map(n => n.name); },
  querySelector:() => null, querySelectorAll:() => []});
const listen = (type, heard) => (listeners[type] ||= []).push(heard);
const fire = (type, event) => (listeners[type] || []).forEach(heard => heard(event));
const document = {documentElement:{dataset:{}}, activeElement:null, body:{classList:classes()}, addEventListener:listen,
  getElementById:id => elements[id] ||= element(id), querySelector:s => parts[s] ||= element(s), querySelectorAll:() => [],
  createElement:() => ({content:element('template')})};
const addEventListener = listen, requestAnimationFrame = () => 0, setInterval = () => 0;
const matchMedia = query => queries[query] ||= {matches:false, addEventListener:(type, heard) => listen(query, heard)};
const location = {hash:'', search:''};
const localStorage = {getItem:() => '', setItem() {}};
const fetch = async url => ({json:async () => url.startsWith('/api/overview') ? {...given, version:'v1'} : null});
const settle = () => new Promise(done => setImmediate(done));
const drawer = () => document.body.classList.contains('drawer');
// un geste sur un élément que ces sélecteurs désignent
const target = (selectors, dataset = {}, value = '') => ({value, closest:asked => asked.split(', ').some(one => selectors.includes(one)) ? {dataset, value} : null});
const click = async (selector, dataset) => { fire('click', {target:target([selector], dataset)}); await settle(); };
const press = async key => { fire('keydown', {key}); await settle(); };
"""


def _drive(body: str, overview: dict | None = None):
    """Ce que rend `body` après les gestes qu'il fait sur la page chargée."""
    page = PAGE.read_text()
    script = page[page.index("<script>") + len("<script>"):page.index("</script>", page.index("<script>"))]
    play = f"(async () => {{ await settle(); const seen = await (async () => {{ {body} }})(); process.stdout.write(JSON.stringify(seen)); }})();"
    done = run_node("\n".join([LIVE_BROWSER, script, play]), input=json.dumps(overview or _machine()),
                          capture_output=True, text=True, timeout=30)
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class AllProjectsAboveTheListTest(unittest.TestCase):
    """C1 : « All projects » reste au-dessus de la liste qui défile."""

    def test_all_projects_est_peint_hors_de_la_liste(self):
        above, listed = _play("paintSide(); return [elements['all-projects'].innerHTML, elements.projects.innerHTML];",
                              _machine())
        self.assertEqual(["All projects"], _titles(above))
        self.assertEqual(list(EIGHT.values()), _titles(listed))


class OwnScrollStyleTest(unittest.TestCase):
    """C1 : la liste défile seule, l'état de la machine reste au pied de la sidebar."""

    def test_la_sidebar_empile_all_projects_la_liste_puis_son_pied(self):
        markup = _sidebar_markup()
        places = [markup.index(mark) for mark in ('id="all-projects"', 'id="projects"', 'class="side-foot"')]
        self.assertEqual(sorted(places), places)

    def test_la_liste_prend_la_place_restante_et_defile(self):
        for declaration in ("flex:1 1 0", "overflow-y:auto", "align-content:start"):
            self.assertIn(declaration, _rule(".plist"))

    def test_le_reste_de_la_sidebar_ne_se_comprime_pas(self):
        self.assertIn(".side > * { flex:none; }", PAGE.read_text())

    def test_une_carte_garde_sa_hauteur_dans_la_liste_qui_defile(self):
        self.assertIn("grid-auto-rows:max-content", _rule(".plist"))


def _search(text: str, projects: int = 8) -> tuple[str, str]:
    """Ce que montrent All projects et la liste quand le director tape ce texte."""
    return tuple(_play(f"paintSide(); searchProjects('{text}');"
                       "return [elements['all-projects'].innerHTML, elements.projects.innerHTML];", _machine(projects)))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class SearchBoxTest(unittest.TestCase):
    """C2 : la recherche des projets."""

    def test_la_boite_apparait_a_partir_de_six_projets(self):
        shown = [_play("paintSide(); return !elements.psearchbox.hidden;", _machine(count)) for count in (3, 5, 6, 8)]
        self.assertEqual([False, False, True, True], shown)
        self.assertRegex(_sidebar_markup(), r'<label class="psearch" id="psearchbox" hidden>')
        self.assertIn(".psearch[hidden] { display:none; }", PAGE.read_text())

    def test_une_partie_de_l_alias_ne_garde_que_ce_projet(self):
        above, listed = _search("harb")
        self.assertEqual(["harbor"], _titles(listed))
        self.assertIn("acme-labs/harbor-api", listed)
        self.assertEqual(["All projects"], _titles(above))

    def test_le_proprietaire_garde_tous_ses_projets(self):
        self.assertEqual(["runwright", "antimurphy", "tether"], _titles(_search("bdridi")[1]))

    def test_la_casse_et_les_blancs_autour_ne_comptent_pas(self):
        self.assertEqual(["flownest"], _titles(_search("  FLOWnest ")[1]))

    def test_un_projet_sans_alias_se_cherche_par_son_nom_complet(self):
        listed = _play("paintSide(); searchProjects('harbor'); return elements.projects.innerHTML;",
                       _machine(aliases={}))
        self.assertEqual(["acme-labs/harbor-api"], _titles(listed))

    def test_rien_ne_correspond_la_liste_le_dit_et_propose_d_effacer(self):
        above, listed = _search("zzz")
        self.assertEqual("No project matches Clear search", _words(listed))
        self.assertIn("data-clear-search", listed)
        self.assertEqual(["All projects"], _titles(above))

    def test_effacer_la_recherche_vide_la_boite_et_rend_tous_les_projets(self):
        text, listed = _play("paintSide(); document.getElementById('psearch').value = 'zzz'; searchProjects('zzz'); clearSearch();"
                             "return [elements.psearch.value, elements.projects.innerHTML];", _machine())
        self.assertEqual("", text)
        self.assertEqual(list(EIGHT.values()), _titles(listed))

    def test_sans_boite_une_recherche_passee_ne_cache_aucun_projet(self):
        listed = _play("paintSide(); searchProjects('harb'); OV.projects = OV.projects.slice(0, 3); paintSide();"
                       "return elements.projects.innerHTML;", _machine())
        self.assertEqual(["runwright", "antimurphy", "tether"], _titles(listed))


def _needing(project: str, count: int) -> dict:
    """Une machine dont ce projet a ces décisions en attente."""
    runs = [{"id": f"e{i}", "project": project, "status": "escalated"} for i in range(count)]
    return _machine(live=runs, escalations=[{"run": run["id"], "project": project} for run in runs])


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class PhoneDrawerOpensTest(unittest.TestCase):
    """C3 : sur un téléphone, le bouton du haut ouvre le tiroir."""

    def test_le_bouton_dit_le_perimetre_et_ses_compteurs(self):
        button = _drive("return elements['drawer-open'].innerHTML;", _needing("bdridi/tether", 2))
        self.assertEqual("All projects 2 need a decision", _words(button))
        self.assertIn('<i class="fa-solid fa-layer-group">', button)

    def test_un_projet_choisi_le_bouton_porte_son_avatar_et_son_alias(self):
        button = _drive("await click('[data-project]', {project:'FlowNestFR/flownest-specs'});"
                        "return elements['drawer-open'].innerHTML;")
        self.assertEqual("F flownest", _words(button))

    def test_un_tap_ouvre_le_tiroir_et_met_la_page_derriere_hors_de_portee(self):
        seen = _drive("const before = drawer(); await click('#drawer-open');"
                      "return [before, drawer(), elements['drawer-open'].attributes['aria-expanded'],"
                      " parts['.shell'].inert, parts['.tabbar'].inert];")
        self.assertEqual([False, True, "true", True, True], seen)

    def test_la_marque_reste_en_tete_de_la_page(self):
        self.assertEqual([".side .brand"], _drive("return elements['phone-brand'].children;"))

    def test_la_page_commence_par_la_marque_et_le_bouton(self):
        self.assertRegex(PAGE.read_text(), r'<div class="shell">\s*<div class="phone-brand" id="phone-brand"></div>\s*'
                                           r'<div class="phone-scope"><button type="button" id="drawer-open"')


def _phone_style() -> str:
    """Les règles du téléphone qui font de la sidebar un tiroir : le dernier bloc à 900 px."""
    return PAGE.read_text().split("@media (max-width:900px) {")[-1].split("</style>")[0]


class DrawerStyleTest(unittest.TestCase):
    """C3 : un panneau d'environ 86 % de la largeur sur un fond assombri, absent de la page tant qu'il est fermé."""

    def test_le_panneau_flotte_a_86_pour_cent_et_reste_cache_ferme(self):
        closed = re.search(r"^    \.side \{([^}]*)\}", _phone_style(), re.M).group(1)
        for declaration in ("position:fixed", "width:min(86vw, 340px)", "visibility:hidden"):
            self.assertIn(declaration, closed)
        self.assertIn("body.drawer .side { transform:none; visibility:visible;", _phone_style())

    def test_le_fond_s_assombrit(self):
        self.assertIn("background:rgba(0,0,0,.5)", _phone_style())
        self.assertIn("body.drawer .backdrop { opacity:1; pointer-events:auto; }", _phone_style())

    def test_le_tiroir_montre_la_recherche_les_couloirs_et_l_etat_de_la_machine(self):
        self.assertNotRegex(_phone_style(), r"\.(psearch|pc-l|gauges|side-foot|plist)\b[^{}]*\{[^}]*display:none")
        self.assertIn(".side-foot .health span { display:inline; }", _phone_style())

    def test_sur_un_grand_ecran_ni_bouton_ni_fond(self):
        self.assertIn(".phone-brand, .phone-scope, .side-close, .backdrop { display:none; }", PAGE.read_text())


def _after(gesture: str):
    """Après ce geste sur le tiroir ouvert : est-il ouvert, la page est-elle inerte, où est le focus ?"""
    return _drive(f"await click('#drawer-open'); {gesture}; await settle();"
                  "return [drawer(), parts['.shell'].inert, focused];")


CLOSED = [False, False, "drawer-open"]


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class DrawerClosesTest(unittest.TestCase):
    """C4 : le tiroir se ferme et le focus revient au bouton du haut."""

    def test_a_l_ouverture_le_focus_va_au_bouton_de_fermeture(self):
        self.assertEqual([True, True, "drawer-close"], _after("0"))
        self.assertRegex(_sidebar_markup(), r'<button type="button" class="side-close" id="drawer-close" aria-label="Close projects">')

    def test_un_tap_sur_le_fond(self):
        self.assertEqual(CLOSED, _after("await click('#backdrop')"))

    def test_le_bouton_de_fermeture(self):
        self.assertEqual(CLOSED, _after("await click('#drawer-close')"))

    def test_la_touche_echap(self):
        self.assertEqual(CLOSED, _after("await press('Escape')"))

    def test_une_autre_touche_le_laisse_ouvert(self):
        self.assertEqual([True, True, "drawer-close"], _after("await press('a')"))

    def test_un_changement_de_route(self):
        self.assertEqual(CLOSED, _after("location.hash = '#/wf'; fire('hashchange', {})"))

    def test_le_choix_d_un_projet_que_le_bouton_nomme_alors(self):
        seen = _drive("await click('#drawer-open'); await click('[data-project]', {project:'FlowNestFR/flownest-specs'});"
                      "return [drawer(), focused, elements['drawer-open'].innerHTML];")
        self.assertEqual([False, "drawer-open", "F flownest"], [*seen[:2], _words(seen[2])])

    def test_un_ecran_redevenu_large_ne_garde_pas_la_page_inerte(self):
        gesture = "fire('(max-width:900px)', {matches:false})"
        self.assertEqual([False, False, "drawer-close"], _after(gesture))

    def test_ferme_un_changement_de_route_ne_prend_pas_le_focus(self):
        self.assertIsNone(_drive("fire('hashchange', {}); await press('Escape'); return focused;"))


if __name__ == "__main__":
    unittest.main()
