"""The page of the dashboard (the studio: Portfolio, the four areas, the Platform).

The page is JavaScript: its script is played in `node` in front of a fake document (as `test_dashboard_english`), on
what the server answers for the busy machine of `tests/fixtures/studio_states.py`; without `node`, those tests are
skipped."""

import json
import os
import re
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from runwright.dashboard import server
from tests.fixtures import studio_states
from tests.node_script import run_node
from tests.test_dashboard_english import FAKE_BROWSER, _labels, _words

PAGE = Path(server.__file__).resolve().parent / "index.html"


class _BusyMachine(unittest.TestCase):
    """The server of a busy machine (or of another state of the fixtures), with what its caller provides."""

    STATE = "busy-machine"

    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.home = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": cls.folder.name})  # the machine's workflows: none
        cls.home.start()
        db_path = Path(cls.folder.name) / "runwright.db"
        studio_states.seed(db_path, cls.STATE)
        cls.server = server.make_server(db_path, 0, **studio_states.providers(db_path))
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.overview = cls.get_json("/api/overview")

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.home.stop()
        cls.folder.cleanup()

    @classmethod
    def get(cls, path):
        return urllib.request.urlopen(f"http://127.0.0.1:{cls.server.server_address[1]}{path}", timeout=10)

    @classmethod
    def get_json(cls, path):
        return json.loads(cls.get(path).read())

    @classmethod
    def post(cls, path, body):
        port = cls.server.server_address[1]
        request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", json.dumps(body).encode(),
                                         {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{port}"})
        return json.loads(urllib.request.urlopen(request, timeout=10).read())

    def play(self, body, data=None, hash_="#/factory"):
        """What `body` (the body of a function) returns, played after the page script on the busy machine."""
        page = PAGE.read_text()
        script = page[page.index("<script>") + len("<script>"):page.index("document.addEventListener('click'")]
        given = ("const given = JSON.parse(require('fs').readFileSync(0, 'utf8')); OV = given.overview; "
                 f"DATA = given.data; ACTIVE = given.active; location.hash = {json.dumps(hash_)};")
        play = f"(async () => process.stdout.write(JSON.stringify(await (() => {{ {body} }})())))();"
        active = self.get_json("/api/runs?status=active&per_page=100")["runs"]
        done = run_node("\n".join([FAKE_BROWSER, script, given, play]),
                        input=json.dumps({"overview": self.overview, "data": data, "active": active}),
                        capture_output=True, text=True, timeout=30, env={**os.environ, "TZ": "UTC"})
        if done.returncode:
            raise AssertionError(done.stderr)
        return json.loads(done.stdout)


class TopBarTest(unittest.TestCase):
    def setUp(self):
        page = PAGE.read_text()
        self.head = page[:page.index("</head>")]
        self.bar = page[page.index('<header class="top">'):page.index("</header>")]
        self.name = self.bar[:self.bar.index('<div class="picker"')]

    def test_the_bar_starts_with_the_logo_and_the_studio_s_name_which_opens_the_portfolio(self):
        """@studio-title-and-playing-colour-C1"""
        self.assertIn('<a class="brand" href="#/portfolio" aria-label="Runwright studio: go to the Portfolio"><svg class="logo"',
                      self.name)
        self.assertIn('<span>Runwright <span class="studio">studio</span></span></a>', self.name)
        self.assertIn(".brand .studio { font-weight:400; }", self.head)

    def test_the_studio_s_name_stays_on_one_line(self):
        """@studio-title-and-playing-colour-C1"""
        self.assertIn(".brand { display:inline-flex; white-space:nowrap;", self.head)

    def test_the_browser_tab_reads_the_studio_s_name(self):
        """@studio-title-and-playing-colour-C1"""
        self.assertIn("<title>Runwright studio</title>", self.head)

    def test_the_rest_of_the_bar_keeps_its_order_and_the_narrow_widths_keep_the_logo_alone(self):
        """@studio-title-and-playing-colour-C2"""
        self.assertEqual(["picker", "areas-head", "dockchip", "platform-link", "theme"],
                         re.findall(r'id="(picker|areas-head|dockchip|platform-link|theme)"', self.bar))
        self.assertIn(".brand > span { display:none; }", self.head)
    def test_the_picker_gives_way_so_that_the_longer_name_pushes_nothing_off_the_bar(self):
        """@studio-title-and-playing-colour-C2"""
        self.assertIn(".picker { flex:0 1 auto; width:204px; }", self.head)
        self.assertIn("@media (min-width:900px) and (max-width:1279px) { .top { gap:8px; padding:6px 16px; } }", self.head)
        self.assertIn("@media (min-width:900px) and (max-width:1039px) { .brand > span { display:none; } .picker { width:176px; } }",
                      self.head)


class PlayingColourTest(unittest.TestCase):
    LIGHT, DARK = ":root {", ':root[data-theme="dark"] {'

    def theme(self, selector):
        """The colours a theme sets; the dark one keeps those of the light one it does not set again."""
        page = PAGE.read_text()
        colours = {}
        for block in dict.fromkeys((self.LIGHT, selector)):
            start = page.index("\n" + block) + len(block)
            colours.update(re.findall(r"--([\w-]+):([^;]+);", page[start:page.index("}", start)]))
        return colours

    def test_running_takes_the_brand_colour_in_both_themes(self):
        """@studio-title-and-playing-colour-C3"""
        expected = {self.LIGHT: ("#a3154f", "#f9e0ea", "#850f40"), self.DARK: ("#f472a8", "rgba(244,114,168,.16)", "#f9a8c9")}
        for selector, (brand, background, text) in expected.items():
            colours = self.theme(selector)
            self.assertEqual("var(--brand)", colours["run"])
            self.assertEqual((brand, background, text), (colours["brand"], colours["run-bg"], colours["run-fg"]))

    def test_every_mark_of_what_is_running_draws_from_the_playing_colour(self):
        """@studio-title-and-playing-colour-C3"""
        page = PAGE.read_text()
        for rule in (".chip.run { background:var(--run-bg); color:var(--run-fg); }",
                     ".segs .on { background:var(--run); }", ".mk.on { stroke:var(--run); }",
                     ".journey .nd.on { border-color:var(--run); border-width:2px; }",
                     ".journey .wire.live line { stroke:var(--run); stroke-width:3; stroke-dasharray:7 7; }"):
            self.assertIn(rule, page)
        self.assertIn("running:['Running', 'run']", page)
        self.assertIn("sailing:['Sailing', 'run']", page)

    def test_running_and_failed_differ_by_their_colour(self):
        """@studio-title-and-playing-colour-C4"""
        for selector in (self.LIGHT, self.DARK):
            colours = self.theme(selector)
            self.assertNotEqual(colours["brand"], colours["bad"])


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class RunningAndFailedMarksTest(_BusyMachine):
    def test_running_and_failed_differ_by_their_word_and_their_shape(self):
        """@studio-title-and-playing-colour-C4"""
        chips = self.play("return [statusChip('running'), statusChip('failed')];")
        self.assertEqual(["Running", "Failed"], [_words(chip) for chip in chips])
        shapes = self.play("return ['on', 'no'].map(state => MARK[state][1]);")
        self.assertNotEqual(*shapes)


class StudioIsServedTest(_BusyMachine):
    def test_the_page_is_served_at_the_root(self):
        for path in ("/", "/index.html"):
            self.assertEqual(PAGE.read_text(), self.get(path).read().decode())

    def test_another_file_of_the_folder_is_not_served(self):
        with self.assertRaises(urllib.error.HTTPError) as refused:
            self.get("/server.py")
        self.assertEqual(404, refused.exception.code)
        refused.exception.close()


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class MenuTest(_BusyMachine):
    def test_the_menu_is_the_portfolio_then_the_four_areas(self):
        nav = self.play("return areasNav(route(), true);")
        self.assertEqual(["Portfolio", "Radar soon", "Compass soon", "Factory 1", "Pulse soon"], _labels(nav, "a"))

    def test_an_area_to_come_says_so_and_points_to_the_factory(self):
        page = _words(self.play("return pageHtml(route());", hash_="#/radar"))
        self.assertIn("Radar soon", page)
        self.assertIn("Nothing is built here yet", page)

    def test_the_picker_names_each_product_by_its_alias_with_its_repository_and_what_it_does(self):
        options = _labels(self.play("return scopeOptions();"), "button")
        self.assertEqual("All products 8 products 2 to decide 6 running", options[0])
        self.assertEqual(["billing", "calsync", "harbor", "nudge", "pantry", "scores", "shop", "toolkit"],
                         [option.split()[1] for option in options[1:]])
        self.assertIn("nu nudge acme-labs/nudge-app 1 to decide", options)
        self.assertIn("sc scores acme-labs/scores idle", options)

    def test_the_picker_finds_a_product_by_a_part_of_its_name_or_of_its_repository(self):
        self.assertEqual(["nu nudge acme-labs/nudge-app 1 to decide"], _labels(self.play("return scopeOptions('NUD');"), "button"))
        self.assertEqual(["ha harbor acme-labs/harbor-api 1 running"], _labels(self.play("return scopeOptions('harb');"), "button"))
        self.assertIn("No product has this name.", _words(self.play("return scopeOptions('zzz');")))

    def test_a_list_of_choices_names_the_choice_and_counts_the_runs_of_each_option(self):
        options = [{"value": "", "label": "Every workflow"}, {"value": "build", "label": "build", "under": "building", "count": 8},
                   {"value": "heal", "label": "heal", "under": "building", "count": 1}]
        closed = self.play(f"return dropdown('workflow', 'Workflow', {json.dumps(options)}, 'build');")
        self.assertEqual(["Workflow build", "Every workflow", "build building 8 runs", "heal building 1 run"], _labels(closed, "button"))
        self.assertIn(' hidden>', closed)
        self.assertEqual(1, closed.count('aria-selected="true"'))
        opened = self.play(f"OPEN_DROP = 'workflow'; return dropdown('workflow', 'Workflow', {json.dumps(options)}, '');")
        self.assertNotIn(' hidden>', opened)
        self.assertIn('aria-expanded="true"', opened)

    def test_the_picker_button_names_the_chosen_product(self):
        self.assertIn("Product: All products", _words(self.play("return scopeButton();")))
        self.assertIn("Product: nudge", _words(self.play("SCOPE = 'acme-labs/nudge-app'; return scopeButton();")))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class FleetTest(_BusyMachine):
    def fleet(self, before=""):
        return self.play(before + "return fleetPage();")

    def test_the_decision_of_the_director_comes_first_with_its_links(self):
        runs = {"build-44-b7f3": [], "strict-quick-136-fc2f": self.get_json("/api/run/strict-quick-136-fc2f")["repos"]}
        page = self.fleet(f"Object.assign(LINKS, {json.dumps(runs)});")
        words = _words(page)
        self.assertLess(words.index("with you"), words.index("with the first-mate"))
        self.assertIn("plan gate · #44 Daily reminder respects quiet hours", words)
        self.assertIn('href="https://github.com/acme-labs/nudge-app/issues/44"', page)
        self.assertIn('href="https://github.com/acme-labs/toolkit/pull/141"', page)
        self.assertIn('href="#/factory/run/strict-quick-136-fc2f"', page)

    def test_a_product_shows_its_lanes_and_who_set_them(self):
        harbor = self.play("SCOPE = 'acme-labs/harbor-api'; return fleetPage();")
        words = _words(harbor)
        self.assertIn("1/1 · set by the project", words)
        self.assertIn("#9 Paginate the invoices endpoint", words)
        self.assertIn("developer at work", words)
        self.assertNotIn("pantry", words)


BAKERY_WAITS = """OV.waiting = [
  {project:'acme/bakery', issue:44, title:'The loyalty card loses its stamps after a refund', workflow:'heal',
   lanes_taken:true},
  {project:'acme/bakery', issue:45, title:'A pre-order placed on a closed day is confirmed without a pick-up date',
   workflow:'heal', lanes_taken:true}]; OV.aliases = {'acme/bakery':'bakery'}; """


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class WaitingTableTest(_BusyMachine):
    """The table of the ready issues waiting to start, under the lanes of the Fleet."""

    def page(self, before=BAKERY_WAITS):
        return self.play(before + "return fleetPage();")

    def table(self, before=BAKERY_WAITS):
        return re.search(r'<section class="panel waits">.*?</section>', self.page(before), re.S).group(0)

    def rows(self, before=BAKERY_WAITS):
        """The words of each cell of each row."""
        body = self.table(before).partition("<tbody>")[2]
        return [_labels(row, "td") for row in re.findall(r"<tr>(.*?)</tr>", body, re.S)]

    def test_under_the_lanes_its_title_and_the_number_of_issues(self):
        """@fleet-waiting-table-C1"""
        page = self.page()
        self.assertLess(page.index('class="panel fleet"'), page.index('class="panel waits"'))
        self.assertIn("Ready, waiting to start 2 what can start first, each blocked issue after its blocker", _words(self.table()))
        self.assertEqual(_labels(self.table(), "th"),
                         ["Issue", "Title", "Product", "Workflow", "Trust", "Why it waits"])

    def test_one_row_per_issue_in_the_order_of_the_snapshot(self):
        """@fleet-waiting-table-C1"""
        self.assertEqual([[row[0], row[1], row[2], row[3], row[5]] for row in self.rows()], [
            ["#44", "The loyalty card loses its stamps after a refund", "bakery", "heal", "its lanes are taken"],
            ["#45", "A pre-order placed on a closed day is confirmed without a pick-up date", "bakery", "heal",
             "its lanes are taken"]])

    def test_the_number_of_an_issue_opens_it_on_github(self):
        """@fleet-waiting-table-C1"""
        self.assertIn('<a class="ext" href="https://github.com/acme/bakery/issues/44" target="_blank"', self.table())

    def test_the_number_of_an_issue_and_its_arrow_stay_on_one_line(self):
        """@fleet-waiting-table-C1"""
        self.assertIn(".waits .issue { white-space:nowrap; }", PAGE.read_text())

    def test_the_lanes_grid_has_no_column_for_the_waiting_issues(self):
        """@fleet-waiting-table-C1"""
        page = self.page()
        lanes = page[page.index('class="panel fleet"'):page.index('class="panel waits"')]
        self.assertIn("<span>Product</span><span>Building lanes</span><span>Shaping lanes</span></div>", lanes)
        self.assertNotIn("Ready, waiting to start", lanes)
        self.assertNotIn("220px", PAGE.read_text())

    def trust_cells(self, *trusts):
        rows = ", ".join(f"{{project:'acme/bakery', issue:{44 + index}{trust}}}" for index, trust in enumerate(trusts))
        return [row[4] for row in self.rows(f"OV.waiting = [{rows}]; ")]

    def test_the_level_of_the_issue_or_of_its_parked_run_reads_alone(self):
        """@fleet-waiting-table-C2"""
        self.assertEqual(self.trust_cells(", trust:{level:'full', source:'issue'}",
                                          ", trust:{level:'supervised', source:'run'}"), ["full", "supervised"])

    def test_the_level_of_the_project_says_it_is_the_default(self):
        """@fleet-waiting-table-C2"""
        self.assertEqual(self.trust_cells(", trust:{level:'review', source:'default'}"),
                         ["review · the project&#39;s default"])

    def test_the_level_of_the_mission_orders_says_it_is_the_mission_s(self):
        """@fleet-waiting-table-C2"""
        self.assertEqual(self.trust_cells(", trust:{level:'supervised', source:'mission'}"),
                         ["supervised · the mission&#39;s"])

    def test_a_level_that_is_not_known_is_a_dash(self):
        """@fleet-waiting-table-C2"""
        self.assertEqual(self.trust_cells(", trust:null", ""), ["—", "—"])

    def test_nothing_waits_is_said_with_a_count_of_zero_and_no_table(self):
        """@fleet-waiting-table-C3"""
        table = self.table("OV.waiting = []; ")
        self.assertEqual(_words(table), "Ready, waiting to start 0 Nothing is waiting to start.")
        self.assertNotIn("<table>", table)

    def test_an_unread_queue_is_not_an_empty_queue(self):
        """@fleet-waiting-table-C3"""
        table = self.table("OV.waiting = null; ")
        self.assertEqual(_words(table), "Ready, waiting to start Queue not read yet.")
        self.assertNotIn("<table>", table)

    def test_with_a_free_lane_the_issue_starts_at_the_next_round(self):
        """@fleet-waiting-table-C3"""
        free = "OV.waiting = [{project:'acme/bakery', issue:44, lanes_taken:false}]; "
        self.assertEqual([row[5] for row in self.rows(free)], ["starts at the next round"])

    BLOCKED = ("OV.waiting = [{project:'acme/bakery', issue:346, lanes_taken:true, blockers:["
               "{issue:345, title:'Pay a pre-order online'}, {issue:350, title:'Send a <receipt>'}]}]; ")

    def test_a_blocked_issue_names_each_blocker_and_nothing_else(self):
        """@fleet-blocked-issues-C1"""
        self.assertEqual([row[5] for row in self.rows(self.BLOCKED)],
                         ["blocked by #345 Pay a pre-order online blocked by #350 Send a &lt;receipt&gt;"])

    def test_a_blocker_is_a_chip_that_opens_it_on_github(self):
        """@fleet-blocked-issues-C1"""
        self.assertIn('<a class="chip blocker" href="https://github.com/acme/bakery/issues/345" target="_blank"',
                      self.table(self.BLOCKED))

    def test_a_blocker_that_waits_for_the_director_says_so_in_the_needs_you_colour(self):
        """@fleet-blocked-issues-C2"""
        waits = ("OV.waiting = [{project:'acme/bakery', issue:346, blockers:["
                 "{issue:344, title:'Take orders', not_ready:true}, {issue:345, title:'Pay', not_ready:false}]}]; ")
        self.assertEqual([row[5] for row in self.rows(waits)],
                         ["blocked by #344 Take orders · not ready blocked by #345 Pay"])
        self.assertEqual(re.findall(r'<a class="(chip blocker[^"]*)"', self.table(waits)),
                         ["chip blocker ask", "chip blocker"])

    def test_with_a_product_selected_only_its_issues_and_no_product_column(self):
        """@fleet-waiting-table-C4"""
        scoped = BAKERY_WAITS + "OV.waiting.push({project:'acme/tether', issue:7}); SCOPE = 'acme/bakery'; "
        self.assertIn("Ready, waiting to start 2 ", _words(self.table(scoped)))
        self.assertEqual(_labels(self.table(scoped), "th"), ["Issue", "Title", "Workflow", "Trust", "Why it waits"])
        self.assertEqual([(row[0], len(row)) for row in self.rows(scoped)], [("#44", 5), ("#45", 5)])

    def phone_styles(self):
        styles = PAGE.read_text().partition("<style>")[2].partition("</style>")[0]
        return "".join(re.findall(r"@media \(max-width:700px\) \{\n(.*?)\n\}", styles, re.S))

    def test_on_a_phone_each_issue_is_a_card(self):
        """@fleet-waiting-table-C4: number and reason, then the title, then product, workflow and trust."""
        phone = self.phone_styles()
        self.assertIn(".waits thead { display:none; }", phone)
        for cell, area in [("issue", "1 / 1"), ("why", "1 / 2 / auto / 4"), ("title", "2 / 1 / auto / 4"),
                           ("product", "3 / 1"), ("workflow", "3 / 1"), ("trust", "3 / 3")]:
            self.assertRegex(phone, rf"\.waits \.{cell} \{{ grid-area:{area};")
        self.assertIn(".waits .product + .workflow { grid-area:3 / 2; }", phone)
        cells = re.findall(r'<td class="(\w+)"', self.table())
        self.assertEqual(cells[:6], ["issue", "title", "product", "workflow", "trust", "why"])

    def test_on_a_phone_the_number_is_a_target_of_44_pixels(self):
        """@fleet-waiting-table-C4"""
        self.assertRegex(self.phone_styles(), r"\.waits \.ext \{ [^}]*min-height:44px;")

    def test_the_line_under_factory_still_counts_them(self):
        """@fleet-waiting-table-C1"""
        self.assertIn("2 ready to start", _words(self.page()).partition("Needs a decision")[0])

    def headline(self, *blocked):
        """The line under "Factory" for one waiting issue per value, blocked or not."""
        rows = ", ".join(f"{{project:'acme/bakery', issue:{44 + index}, blockers:{'[{issue:9}]' if is_blocked else '[]'}}}"
                         for index, is_blocked in enumerate(blocked))
        return _words(self.page(f"OV.waiting = [{rows}]; ")).partition("Needs a decision")[0]

    def test_the_line_under_factory_counts_the_blocked_ones_apart(self):
        """@fleet-blocked-issues-C4"""
        self.assertIn("1 ready to start, 2 blocked", self.headline(False, True, True))
        self.assertIn("0 ready to start, 2 blocked", self.headline(True, True))
        self.assertNotIn("blocked", self.headline(False))

    def test_the_count_beside_the_title_holds_the_blocked_ones(self):
        """@fleet-blocked-issues-C4"""
        rows = "OV.waiting = [{project:'acme/bakery', issue:44}, {project:'acme/bakery', issue:45, blockers:[{issue:44}]}]; "
        self.assertIn("Ready, waiting to start 2 ", _words(self.table(rows)))

    def test_on_a_phone_a_blocker_is_a_target_of_44_pixels_and_its_reason_takes_a_line_of_its_own(self):
        """@fleet-blocked-issues-C4"""
        self.assertRegex(self.phone_styles(), r"\.waits \.blocker \{ [^}]*min-height:44px;")
        self.assertIn(".waits .why.blocked { grid-area:4 / 1 / auto / 4; text-align:left; }", self.phone_styles())
        self.assertIn('<td class="why blocked">', self.table(self.BLOCKED))

    def test_an_issue_of_a_product_the_lanes_do_not_show_is_still_listed(self):
        """@fleet-waiting-table-C1"""
        nothing_runs = BAKERY_WAITS + "OV.live = []; OV.capacity = null; "
        self.assertIn("Nothing is running.", self.page(nothing_runs))
        self.assertEqual([row[0] for row in self.rows(nothing_runs)], ["#44", "#45"])


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class RunJourneyTest(_BusyMachine):
    STEPS = "const j = journeyOf(DATA), step = name => j.steps.find(s => s.name === name);"

    def journey(self, run, body):
        return self.play(self.STEPS + body, data=self.get_json(f"/api/run/{run}"))

    def test_a_replayed_step_keeps_one_mark_per_pass(self):
        got = self.journey("build-9-d210", "return {code:[step('code').state, step('code').marks], "
                           "proof:[step('proof').state, step('proof').marks], review:step('review').state, "
                           "wait_ci:step('wait_ci').state};")
        self.assertEqual({"code": ["on", ["ok", "ok", "on"]], "proof": ["ok", ["no", "ok"]], "review": "no",
                          "wait_ci": "to"}, got)

    def test_the_detours_say_what_sent_the_run_back(self):
        got = self.journey("build-9-d210", "return detoursOf(DATA, j).map(x => [x.node, x.result, x.repos, x.next]);")
        self.assertEqual([["proof", "red", ["harbor-api"], "code"], ["review", "rejected", ["harbor-api"], "code"]], got)

    def test_on_several_repos_each_repo_has_its_own_state(self):
        got = self.journey("build-73-3ae2", "return {review:step('review').perRepo.map(r => [r.repo, r.state]), "
                           "proof:step('proof').perRepo.map(r => [r.repo, r.before, r.state]), "
                           "wait_ci:step('wait_ci').perRepo.map(r => r.state), now:nowOf(j).repo};")
        self.assertEqual([["billing-specs", "ok"], ["billing-api", "ok"], ["billing-web", "on"]], got["review"])
        self.assertEqual(["billing-web", ["no"], "ok"], got["proof"][2])
        self.assertEqual(["to", "to", "to"], got["wait_ci"])
        self.assertEqual("billing-web", got["now"])

    def test_the_run_page_names_the_repo_worked_on_and_links_every_pull_request(self):
        page = self.play("return runPage('build-73-3ae2');", data=self.get_json("/api/run/build-73-3ae2"))
        words = _words(page)
        self.assertIn("reviewer at work on billing-web", words)
        for group in ("The work", "The code", "Who", "The rules"):
            self.assertIn(group, words)
        for pull in ("billing-specs/pull/212", "billing-api/pull/88", "billing-web/pull/140"):
            self.assertIn(f'href="https://github.com/northwind/{pull}"', page)

    def test_a_run_waiting_at_a_gate_shows_the_decision_and_the_paused_step(self):
        data = self.get_json("/api/run/build-44-b7f3")
        self.assertEqual("q", self.play(self.STEPS + "return step('plan_gate').state;", data=data))
        self.assertIn("Needs a decision", _words(self.play("return runPage('build-44-b7f3');", data=data)))

    def test_a_finished_run_without_a_journal_shows_its_steps_played(self):
        got = self.journey("build-100-0", "return [...new Set(j.steps.map(s => s.state))];")
        self.assertEqual(["ok"], got)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class OtherPagesTest(_BusyMachine):
    def test_the_runs_page_lists_the_runs_with_their_status(self):
        data = self.get_json("/api/runs?per_page=10")
        words = _words(self.play("return runsPage();", data=data, hash_="#/factory/runs"))
        self.assertIn("all products · 16 runs", words)
        self.assertIn("Needs a decision 2", words)
        self.assertIn("#44 Daily reminder respects quiet hours", words)

    def test_a_mission_shows_its_programme_its_budget_and_what_its_captain_never_does(self):
        words = _words(self.play("return missionPage('acme-labs/nudge-app#40');"))
        for expected in ("Quiet hours Under way 1 of 4 items done", "$5.05 of $25.00", "launch two issues at the same time",
                         "#45 Snooze a reminder blocked after #44", "Kept the existing time picker"):
            self.assertIn(expected, words)

    def test_a_live_run_comes_with_the_state_of_each_step_of_its_path(self):
        run = next(run for run in self.overview["live"] if run["id"] == "build-9-d210")
        states = {step["node"]: step["state"] for step in run["steps"]}
        self.assertEqual(["home_worktree", "plan", "plan_gate", "worktree", "code"], [step["node"] for step in run["steps"]][:5])
        self.assertEqual(("ok", "on", "ok", "no", "to"),
                         (states["plan"], states["code"], states["proof"], states["review"], states["merge"]))
        self.assertNotIn("resolve", states)   # off the path and never played
        waits = next(run for run in self.overview["live"] if run["id"] == "build-44-b7f3")
        self.assertEqual("q", {step["node"]: step["state"] for step in waits["steps"]}["plan_gate"])

    def test_every_run_of_the_list_comes_with_its_steps_the_finished_ones_too(self):
        runs = {run["id"]: run for run in self.get_json("/api/runs?per_page=100")["runs"]}
        state = lambda run, node: {step["node"]: step["state"] for step in runs[run]["steps"]}[node]
        self.assertEqual("on", state("build-9-d210", "code"))
        self.assertEqual("q", state("build-88-9bd1", "plan"))      # parked at its plan
        self.assertEqual("no", state("heal-136-c3d4", "proof"))    # failed at its proof
        self.assertEqual([], runs["build-100-0"]["steps"])        # done without a journal: no step it played is known
        row = self.play("return runRow(DATA.runs.find(run => run.id === 'build-88-9bd1'));", data=self.get_json("/api/runs?per_page=100"))
        self.assertIn('<i class="q" title="plan: waits on a decision">', row)

    def test_a_step_the_run_went_past_without_playing_is_not_drawn(self):
        from runwright.dashboard import progress
        flow = {"start": "a", "nodes": [{"name": name, "on": [{"result": "ok", "next": following}]}
                                        for name, following in (("a", "b"), ("b", "c"), ("c", "d"), ("d", None))]}
        steps = lambda run, last: [(step["node"], step["state"]) for step in progress._steps(flow, run, last) or []]
        self.assertEqual([("b", "ok"), ("d", "ok")], steps({"status": "done", "node": "d"}, {"b": "ok", "d": "ok"}))
        self.assertEqual([("b", "ok"), ("c", "on"), ("d", "to")], steps({"status": "running", "node": "c"}, {"b": "ok"}))
        self.assertEqual([], steps({"status": "running", "node": "a", "mode": "interactive"}, {}))

    def test_the_fleet_and_the_runs_show_one_small_bar_per_step_in_its_colour(self):
        bars = self.play("return stepBars(OV.live.find(run => run.id === 'build-9-d210'));")
        self.assertEqual(15, bars.count("<i "))
        for expected in ('<i class="ok" title="plan: played, ok">', '<i class="on" title="code: playing now">',
                         '<i class="no" title="review: played, not ok">', '<i class="to" title="merge: to come">'):
            self.assertIn(expected, bars)
        self.assertIn('class="segs"', self.play("return fleetPage();"))
        self.assertEqual("", self.play("return stepBars({steps:null});"))

    def test_the_dock_is_the_machine_s_so_the_factory_does_not_hold_it(self):
        self.assertNotIn("the machine takes new runs", _words(self.play("return fleetPage();")))

    def test_an_agent_that_is_idle_is_well_and_one_that_is_dead_is_not(self):
        chips = self.play("OV.agents = [{name:'first-mate', status:'idle'}, {name:'monitor', status:'dead'}]; return platformPage();")
        self.assertIn('<span class="chip ok">idle</span>', chips)
        self.assertIn('<span class="chip ask">dead</span>', chips)

    def test_the_dock_opens_the_platform_and_the_top_bar_says_its_state_everywhere(self):
        words = _words(self.play("return platformPage();"))
        self.assertLess(words.index("Sailing the machine takes new runs · for every area and every product"), words.index("Shipyard"))
        self.assertEqual("The machine: Sailing · 8 runs", _words(self.play("return dockChip();")))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class PortfolioTest(_BusyMachine):
    def portfolio(self):
        return self.play("return portfolioPage();", hash_="#/portfolio")

    def test_the_products_that_need_a_decision_come_first(self):
        names = [name for name in _labels(self.portfolio(), "a") if name in studio_states.PRODUCTS.values()]
        self.assertEqual(["nudge", "toolkit"], names[:2])
        self.assertEqual("scores", names[-1])  # the idle one closes the list

    def test_the_figures_sum_the_portfolio(self):
        words = _words(self.portfolio())
        self.assertIn("8 products registered on this machine", words)
        self.assertIn("2 to decide 6 running 2 ready to start 1 health warnings", words)

    def test_a_blocked_issue_is_not_ready_to_start(self):
        """@fleet-blocked-issues-C4"""
        before = ("OV.waiting = [{project:'acme-labs/harbor-api', issue:1, blockers:[]},"
                  " {project:'acme-labs/harbor-api', issue:2, blockers:[{issue:1}]}]; ")
        page = self.play(before + "return portfolioPage();", hash_="#/portfolio")
        self.assertIn("1 ready to start", _words(page))
        self.assertNotIn("2 ready", _words(page))

    def test_a_card_shows_what_the_product_is_doing_and_its_mission(self):
        page = self.portfolio()
        words = _words(page)
        self.assertIn("#44 Daily reminder respects quiet hours build · plan_gate · plan gate · with you", words)
        self.assertIn("Mission Quiet hours 1 of 4", words)
        self.assertIn('href="#/factory/run/build-44-b7f3"', page)

    def test_a_product_with_a_failing_check_links_to_the_clinic(self):
        self.assertIn('<a href="#/platform/clinic"><span class="chip ask">1 warning</span></a>', self.portfolio())


WEEK = {"project": "", "finished": 42, "unattended": 34, "unattended_share": 34 / 42, "build_seconds": 23 * 60,
        "usd": 96.4}
NOTHING_FINISHED = {"project": "", "finished": 0, "unattended": 0, "unattended_share": None, "build_seconds": None,
                    "usd": 0}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class WeekPanelTest(_BusyMachine):
    """The four figures of the last 7 days, on the Fleet."""

    def page(self, week=WEEK, before=""):
        return self.play(before + "return fleetPage();", data=week)

    def panel(self, week=WEEK, before=""):
        return re.search(r'<section class="panel week">.*?</section>', self.page(week, before), re.S).group(0)

    def figures(self, week):
        return _labels(self.panel(week), "b")

    def test_four_figures_for_the_whole_factory(self):
        """@fleet-week-figures-C1"""
        self.assertEqual(_words(self.panel()), "The last 7 days · all products 42 runs finished "
                         "81 % arrived without you · 34 of 42 23 min median time of a build $96.40 spent · open the Costs ↗")
        self.assertIn("81\u00a0%", self.panel())

    def test_the_panel_stands_between_the_factory_title_and_the_rest_of_the_fleet(self):
        """@fleet-week-figures-C1"""
        page = self.page()
        self.assertLess(page.index("<h1>Factory</h1>"), page.index('class="panel week"'))
        self.assertLess(page.index('class="panel week"'), page.index("Needs a decision</h2>"))

    def test_with_a_product_selected_the_panel_has_its_name_and_figures(self):
        """@fleet-week-figures-C2"""
        bakery = {"project": "acme/bakery", "finished": 31, "unattended": 26, "unattended_share": 26 / 31,
                  "build_seconds": 19 * 60, "usd": 61.75}
        selected = "OV.aliases = {'acme/bakery':'bakery'}; SCOPE = 'acme/bakery'; "
        self.assertEqual(_words(self.panel(bakery, selected)), "The last 7 days · bakery 31 runs finished "
                         "84 % arrived without you · 26 of 31 19 min median time of a build $61.75 spent · open the Costs ↗")

    def test_with_nothing_finished_there_is_no_share_nor_median(self):
        """@fleet-week-figures-C3"""
        self.assertEqual(self.figures(NOTHING_FINISHED), ["0", "—", "—", "$0.00"])
        words = _words(self.panel(NOTHING_FINISHED))
        self.assertIn("0 runs finished", words)
        self.assertIn("arrived without you · 0 of 0", words)

    def test_without_a_build_there_is_no_median(self):
        """@fleet-week-figures-C3"""
        self.assertEqual(self.figures({**WEEK, "build_seconds": None}), ["42", "81 %", "—", "$96.40"])

    def test_one_run_is_said_in_the_singular(self):
        """@fleet-week-figures-C1"""
        one = {**WEEK, "finished": 1, "unattended": 1, "unattended_share": 1}
        self.assertIn("1 run finished", _words(self.panel(one)))

    def test_the_amount_opens_the_costs_of_the_platform(self):
        """@fleet-week-figures-C4"""
        link = re.search(r'<a [^>]*>.*?</a>', self.panel()).group(0)
        self.assertIn('href="#/platform/costs"', link)
        self.assertEqual(_words(link), "$96.40 spent · open the Costs ↗")

    def test_on_a_phone_the_four_figures_stand_two_by_two_under_the_title(self):
        """@fleet-week-figures-C4"""
        styles = PAGE.read_text().partition("<style>")[2].partition("</style>")[0]
        phone = "".join(re.findall(r"@media \(max-width:700px\) \{\n(.*?)\n\}", styles, re.S))
        for rule in (".week .kpis { grid-template-columns:1fr 1fr; }", ".week .kpi:nth-child(3) { border-left:0; }",
                     ".week .kpi:nth-child(n+3) { border-top:1px solid var(--soft); }", ".week .kpi b { font-size:21px; }"):
            self.assertIn(rule, phone)
        self.assertRegex(self.panel(), r'^<section class="panel week"><div class="kh">.*?</div><div class="kpis">')

    def test_without_figures_there_is_no_panel(self):
        self.assertNotIn('class="panel week"', self.page(None))

    def test_the_fleet_reads_the_figures_of_the_selected_product(self):
        """@fleet-week-figures-C2"""
        asked = self.play("SCOPE = 'acme/bakery'; const asked = []; "
                          "getJson = url => { asked.push(url); return Promise.resolve({}); }; "
                          "return loadPage().then(() => asked);")
        self.assertEqual(asked, ["/api/week?project=acme%2Fbakery"])

    def test_figures_which_cannot_be_read_leave_the_fleet_without_them(self):
        read = self.play("getJson = () => Promise.reject(new Error('503')); "
                         "return loadPage().then(() => DATA);", data=WEEK)
        self.assertIsNone(read)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class PlatformTest(_BusyMachine):
    def test_the_platform_opens_on_the_agents_the_quota_and_three_doors(self):
        page = self.play("return pageHtml(route());", hash_="#/platform")
        words = _words(page)
        for expected in ("first-mate running", "5-hour window 34%", "Clinic 1 problem", "Shipyard 6 workflows played", "Costs"):
            self.assertIn(expected, words)
        for door in ("#/platform/shipyard", "#/platform/costs", "#/platform/clinic"):
            self.assertIn(f'href="{door}"', page)

    def test_the_costs_card_counts_the_steering_once(self):
        """@fleet-week-figures-C4"""
        spent = "{usd:96.4, piloting:6.4}"
        page = self.play(f"OV.costs.periods = {{today:{spent}, week:{spent}, month:{spent}}}; return pageHtml(route());",
                         hash_="#/platform")
        card = _words(re.search(r'<a class="card" href="#/platform/costs">.*?</a>', page, re.S).group(0))
        self.assertEqual(card, "Costs $96.40 today · $96.40 this week · $96.40 this month")

    def test_the_clinic_shows_the_machine_first_then_the_product_with_a_problem_and_its_fix(self):
        words = _words(self.play("return pageHtml(route());", hash_="#/platform/clinic"))
        self.assertIn("1 problem to fix scores: proof command", words)
        self.assertLess(words.index("Machine"), words.index("scores acme-labs/scores 1 check to look at"))
        self.assertLess(words.index("1 check to look at"), words.index("calsync"))
        self.assertIn("Fix · Set proof in .runwright/config.toml", words)

    def test_the_costs_show_the_runs_then_the_steering(self):
        costs = self.get_json("/api/costs?project=")
        runs = _words(self.play("return pageHtml(route());", data=costs, hash_="#/platform/costs"))
        for expected in ("$27.17 spent by the runs · 16 of 16 runs priced", "By workflow", "build 8 4", "Most expensive",
                         "build-9-d210 #9 Running $4.10"):
            self.assertIn(expected, runs)
        steering = _words(self.play("return pageHtml(route());", data=costs, hash_="#/platform/costs/steering"))
        self.assertIn("By agent", steering)
        self.assertNotIn("By workflow", steering)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ShipyardTest(_BusyMachine):
    def shipyard(self, route, hash_):
        return self.play("return pageHtml(route());", data=self.get_json(f"/api/shipyard/{route}"), hash_=hash_)

    def test_the_workflows_are_listed_by_layer(self):
        page = self.shipyard("workflows?project=", "#/platform/shipyard")
        words = _words(page)
        self.assertIn("Plugin 7", words)
        self.assertIn("No machine workflow.", words)
        self.assertIn('href="#/platform/shipyard/workflows/plugin/build"', page)
        self.assertIn('href="#/platform/shipyard/new"', page)

    def test_a_workflow_shows_its_steps_and_where_each_result_leads(self):
        page = self.shipyard("workflow?project=&layer=plugin&name=build", "#/platform/shipyard/workflows/plugin/build")
        words = _words(page)
        self.assertIn("proof script proof per repo ok → publish red → code (back, at most 2×)", words)
        self.assertIn("resolve off the path", words)
        self.assertIn("workflows/build.yaml", words)

    def test_a_plugin_workflow_is_duplicated_never_edited_nor_deleted(self):
        page = self.shipyard("workflow?project=&layer=plugin&name=build", "#/platform/shipyard/workflows/plugin/build")
        self.assertEqual(["Duplicate"], [label for label in _labels(page, "a") + _labels(page, "button")
                                         if label in ("Duplicate", "Edit", "Delete")])

    def test_the_building_blocks_and_the_commands_are_read_from_the_server(self):
        blocks = _words(self.shipyard("blocks?project=", "#/platform/shipyard/blocks"))
        for expected in ("Actions", "Roles", "developer", "Gates, parallel and ends"):
            self.assertIn(expected, blocks)
        commands = self.shipyard("commands?project=", "#/platform/shipyard/commands")
        self.assertIn("/runwright:launch", _words(commands))
        self.assertIn('data-act="copy"', commands)

    def test_a_usage_line_loses_its_terminal_colours(self):
        self.assertEqual("usage: runwright dock", self.play(r"return plain('\x1b[1;34musage: \x1b[0mrunwright dock');"))

    def test_the_editor_says_the_verdict_of_the_text_and_its_faulty_line(self):
        invalid = {"valid": False, "error": "node 'work' has no on:", "line": 7}
        words = _words(self.play(f"return verdictHtml({json.dumps(invalid)}, 'machine');"))
        self.assertEqual("invalid line 7 · node &#39;work&#39; has no on:", words)
        self.assertIn("valid checked as you type", _words(self.play("return verdictHtml({valid:true}, 'machine');")))

    def test_a_duplicate_takes_a_free_name_and_saves_in_the_machine(self):
        source = self.get_json("/api/shipyard/workflow?project=&layer=plugin&name=build")
        listed = self.get_json("/api/shipyard/workflows?project=")
        got = self.play("const ed = editorFor({view:'new'}, DATA.source, DATA.listed); "
                        "return [ed.mode, ed.layer, ed.name, ed.text.split(String.fromCharCode(10))[0]];",
                        data={"source": source, "listed": listed})
        self.assertEqual(["new", "machine", "build-copy", "name: build-copy"], got)

    def test_the_server_checks_and_saves_a_workflow_for_the_page(self):
        source = self.get_json("/api/shipyard/workflow?project=&layer=plugin&name=quick")
        text = source["text"].replace("name: quick", "name: quick-copy", 1)
        self.assertTrue(self.post("/api/shipyard/check", {"project": None, "layer": "machine", "text": text})["valid"])
        self.post("/api/shipyard/save", {"project": None, "layer": "machine", "name": "quick-copy", "text": text,
                                         "mode": "new", "base": None, "confirm": False})
        saved = Path(self.folder.name) / "workflows" / "quick-copy.yaml"
        self.addCleanup(saved.unlink, missing_ok=True)
        self.assertEqual(text, saved.read_text())


if __name__ == "__main__":
    unittest.main()
