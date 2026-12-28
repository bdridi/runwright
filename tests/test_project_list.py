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
// a gesture on an element these selectors point to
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


def _search(text: str, projects: int = 8) -> tuple[str, str]:
    """What All projects and the list show when the director types this text."""
    return tuple(_play(f"paintSide(); searchProjects('{text}');"
                       "return [elements['all-projects'].innerHTML, elements.projects.innerHTML];", _machine(projects)))


def _needing(project: str, count: int) -> dict:
    """A machine where this project has these decisions waiting."""
    runs = [{"id": f"e{i}", "project": project, "status": "escalated"} for i in range(count)]
    return _machine(live=runs, escalations=[{"run": run["id"], "project": project} for run in runs])


def _phone_style() -> str:
    """The phone rules that make the sidebar a drawer: the last block at 900 px."""
    return PAGE.read_text().split("@media (max-width:900px) {")[-1].split("</style>")[0]


def _after(gesture: str):
    """After this gesture on the open drawer: is it open, is the page inert, where is the focus?"""
    return _drive(f"await click('#drawer-open'); {gesture}; await settle();"
                  "return [drawer(), parts['.shell'].inert, focused];")


CLOSED = [False, False, "drawer-open"]


if __name__ == "__main__":
    unittest.main()
