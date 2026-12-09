"""#144: the project list scrolls on its own, can be searched, and becomes a drawer on a phone. The page runs in
`node`, as for English (#139)."""

import json
import re
import shutil
import unittest

from tests.node_script import run_node
from tests.test_dashboard_english import EMPTY_OVERVIEW, PAGE, _play, _words
from tests.test_project_cards import _rule, _title

# The busy machine of the preview: eight projects, three of the same owner.
EIGHT = {"bdridi/runwright": "runwright", "acme/bakery": "bakery", "bdridi/tether": "tether",
         "acme/orchard-specs": "orchard", "acme-labs/harbor-api": "harbor", "acme-labs/atelier-shop": "atelier",
         "lumo-app/lumo": "lumo", "nova-co/orbit": "orbit"}


def _machine(projects: int = 8, **values) -> dict:
    """The overview of a machine with its first `projects` projects."""
    aliases = dict(list(EIGHT.items())[:projects])
    return {**EMPTY_OVERVIEW, "projects": list(aliases), "aliases": aliases, **values}


def _titles(html: str) -> list[str]:
    return [_title(card) for card in re.findall(r"<button\b[^>]*data-project.*?</button>", html, re.S)]


def _sidebar_markup() -> str:
    return re.search(r'<aside class="side">.*?</aside>', PAGE.read_text(), re.S).group()


# A browser that plays the whole script: it keeps the listeners, the classes, the focus and what is made inert.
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
    """What `body` returns after the gestures it makes on the loaded page."""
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
    """C1: "All projects" stays above the scrolling list."""

    def test_all_projects_is_painted_outside_the_list(self):
        above, listed = _play("paintSide(); return [elements['all-projects'].innerHTML, elements.projects.innerHTML];",
                              _machine())
        self.assertEqual(["All projects"], _titles(above))
        self.assertEqual(list(EIGHT.values()), _titles(listed))


class OwnScrollStyleTest(unittest.TestCase):
    """C1: the list scrolls alone, the machine state stays at the foot of the sidebar."""

    def test_the_sidebar_stacks_all_projects_the_list_then_its_foot(self):
        markup = _sidebar_markup()
        places = [markup.index(mark) for mark in ('id="all-projects"', 'id="projects"', 'class="side-foot"')]
        self.assertEqual(sorted(places), places)

    def test_the_list_takes_the_remaining_room_and_scrolls(self):
        for declaration in ("flex:1 1 0", "overflow-y:auto", "align-content:start"):
            self.assertIn(declaration, _rule(".plist"))

    def test_the_rest_of_the_sidebar_does_not_compress(self):
        self.assertIn(".side > * { flex:none; }", PAGE.read_text())

    def test_a_card_keeps_its_height_in_the_scrolling_list(self):
        self.assertIn("grid-auto-rows:max-content", _rule(".plist"))


def _search(text: str, projects: int = 8) -> tuple[str, str]:
    """What All projects and the list show when the director types this text."""
    return tuple(_play(f"paintSide(); searchProjects('{text}');"
                       "return [elements['all-projects'].innerHTML, elements.projects.innerHTML];", _machine(projects)))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class SearchBoxTest(unittest.TestCase):
    """C2: the project search."""

    def test_the_box_appears_from_six_projects(self):
        shown = [_play("paintSide(); return !elements.psearchbox.hidden;", _machine(count)) for count in (3, 5, 6, 8)]
        self.assertEqual([False, False, True, True], shown)
        self.assertRegex(_sidebar_markup(), r'<label class="psearch" id="psearchbox" hidden>')
        self.assertIn(".psearch[hidden] { display:none; }", PAGE.read_text())

    def test_a_part_of_the_alias_keeps_only_that_project(self):
        above, listed = _search("harb")
        self.assertEqual(["harbor"], _titles(listed))
        self.assertIn("acme-labs/harbor-api", listed)
        self.assertEqual(["All projects"], _titles(above))

    def test_the_owner_keeps_all_their_projects(self):
        self.assertEqual(["runwright", "tether"], _titles(_search("bdridi")[1]))

    def test_case_and_surrounding_blanks_do_not_count(self):
        self.assertEqual(["orchard"], _titles(_search("  ORCHard ")[1]))

    def test_a_project_without_an_alias_is_searched_by_its_full_name(self):
        listed = _play("paintSide(); searchProjects('harbor'); return elements.projects.innerHTML;",
                       _machine(aliases={}))
        self.assertEqual(["acme-labs/harbor-api"], _titles(listed))

    def test_nothing_matches_the_list_says_so_and_offers_to_clear(self):
        above, listed = _search("zzz")
        self.assertEqual("No project matches Clear search", _words(listed))
        self.assertIn("data-clear-search", listed)
        self.assertEqual(["All projects"], _titles(above))

    def test_clearing_the_search_empties_the_box_and_gives_back_all_projects(self):
        text, listed = _play("paintSide(); document.getElementById('psearch').value = 'zzz'; searchProjects('zzz'); clearSearch();"
                             "return [elements.psearch.value, elements.projects.innerHTML];", _machine())
        self.assertEqual("", text)
        self.assertEqual(list(EIGHT.values()), _titles(listed))

    def test_without_a_box_a_past_search_hides_no_project(self):
        listed = _play("paintSide(); searchProjects('harb'); OV.projects = OV.projects.slice(0, 3); paintSide();"
                       "return elements.projects.innerHTML;", _machine())
        self.assertEqual(["runwright", "bakery", "tether"], _titles(listed))


def _needing(project: str, count: int) -> dict:
    """A machine where this project has these decisions waiting."""
    runs = [{"id": f"e{i}", "project": project, "status": "escalated"} for i in range(count)]
    return _machine(live=runs, escalations=[{"run": run["id"], "project": project} for run in runs])


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class PhoneDrawerOpensTest(unittest.TestCase):
    """C3: on a phone, the top button opens the drawer."""

    def test_the_button_says_the_scope_and_its_counters(self):
        button = _drive("return elements['drawer-open'].innerHTML;", _needing("bdridi/tether", 2))
        self.assertEqual("All projects 2 need a decision", _words(button))
        self.assertIn('<i class="fa-solid fa-layer-group">', button)

    def test_a_chosen_project_gives_the_button_its_avatar_and_alias(self):
        button = _drive("await click('[data-project]', {project:'acme/orchard-specs'});"
                        "return elements['drawer-open'].innerHTML;")
        self.assertEqual("O orchard", _words(button))

    def test_a_tap_opens_the_drawer_and_puts_the_page_behind_out_of_reach(self):
        seen = _drive("const before = drawer(); await click('#drawer-open');"
                      "return [before, drawer(), elements['drawer-open'].attributes['aria-expanded'],"
                      " parts['.shell'].inert, parts['.tabbar'].inert];")
        self.assertEqual([False, True, "true", True, True], seen)

    def test_the_brand_stays_at_the_top_of_the_page(self):
        self.assertEqual([".side .brand"], _drive("return elements['phone-brand'].children;"))

    def test_the_page_starts_with_the_brand_and_the_button(self):
        self.assertRegex(PAGE.read_text(), r'<div class="shell">\s*<div class="phone-brand" id="phone-brand"></div>\s*'
                                           r'<div class="phone-scope"><button type="button" id="drawer-open"')


def _phone_style() -> str:
    """The phone rules that make the sidebar a drawer: the last block at 900 px."""
    return PAGE.read_text().split("@media (max-width:900px) {")[-1].split("</style>")[0]


class DrawerStyleTest(unittest.TestCase):
    """C3: a panel of about 86 % of the width on a darkened background, absent from the page while closed."""

    def test_the_panel_floats_at_86_percent_and_stays_hidden_when_closed(self):
        closed = re.search(r"^    \.side \{([^}]*)\}", _phone_style(), re.M).group(1)
        for declaration in ("position:fixed", "width:min(86vw, 340px)", "visibility:hidden"):
            self.assertIn(declaration, closed)
        self.assertIn("body.drawer .side { transform:none; visibility:visible;", _phone_style())

    def test_the_background_darkens(self):
        self.assertIn("background:rgba(0,0,0,.5)", _phone_style())
        self.assertIn("body.drawer .backdrop { opacity:1; pointer-events:auto; }", _phone_style())

    def test_the_drawer_shows_the_search_the_lanes_and_the_machine_state(self):
        self.assertNotRegex(_phone_style(), r"\.(psearch|pc-l|gauges|side-foot|plist)\b[^{}]*\{[^}]*display:none")
        self.assertIn(".side-foot .health span { display:inline; }", _phone_style())

    def test_on_a_large_screen_neither_button_nor_background(self):
        self.assertIn(".phone-brand, .phone-scope, .side-close, .backdrop { display:none; }", PAGE.read_text())


def _after(gesture: str):
    """After this gesture on the open drawer: is it open, is the page inert, where is the focus?"""
    return _drive(f"await click('#drawer-open'); {gesture}; await settle();"
                  "return [drawer(), parts['.shell'].inert, focused];")


CLOSED = [False, False, "drawer-open"]


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class DrawerClosesTest(unittest.TestCase):
    """C4: the drawer closes and the focus returns to the top button."""

    def test_on_opening_the_focus_goes_to_the_close_button(self):
        self.assertEqual([True, True, "drawer-close"], _after("0"))
        self.assertRegex(_sidebar_markup(), r'<button type="button" class="side-close" id="drawer-close" aria-label="Close projects">')

    def test_a_tap_on_the_background(self):
        self.assertEqual(CLOSED, _after("await click('#backdrop')"))

    def test_the_close_button(self):
        self.assertEqual(CLOSED, _after("await click('#drawer-close')"))

    def test_the_escape_key(self):
        self.assertEqual(CLOSED, _after("await press('Escape')"))

    def test_another_key_leaves_it_open(self):
        self.assertEqual([True, True, "drawer-close"], _after("await press('a')"))

    def test_a_route_change(self):
        self.assertEqual(CLOSED, _after("location.hash = '#/wf'; fire('hashchange', {})"))

    def test_choosing_a_project_the_button_then_names(self):
        seen = _drive("await click('#drawer-open'); await click('[data-project]', {project:'acme/orchard-specs'});"
                      "return [drawer(), focused, elements['drawer-open'].innerHTML];")
        self.assertEqual([False, "drawer-open", "O orchard"], [*seen[:2], _words(seen[2])])

    def test_a_screen_grown_wide_again_does_not_keep_the_page_inert(self):
        gesture = "fire('(max-width:900px)', {matches:false})"
        self.assertEqual([False, False, "drawer-close"], _after(gesture))

    def test_closed_a_route_change_does_not_take_the_focus(self):
        self.assertIsNone(_drive("fire('hashchange', {}); await press('Escape'); return focused;"))


if __name__ == "__main__":
    unittest.main()
