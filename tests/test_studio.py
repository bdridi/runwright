"""The studio, the page that will replace the dashboard, served beside it on `/studio`.

The page is JavaScript: its script is played in `node` in front of a fake document (as `test_dashboard_english`), on
what the server answers for the busy machine of `tests/fixtures/studio_states.py`; without `node`, those tests are
skipped."""

import json
import os
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from runwright.dashboard import server
from tests.fixtures import studio_states
from tests.node_script import run_node
from tests.test_dashboard_english import FAKE_BROWSER, _labels, _words

PAGE = Path(server.__file__).resolve().parent / "studio.html"


class _BusyMachine(unittest.TestCase):
    """The server of a busy machine, with what its caller provides."""

    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        db_path = Path(cls.folder.name) / "runwright.db"
        studio_states.seed(db_path, "busy-machine")
        cls.server = server.make_server(db_path, 0, **studio_states.providers(db_path))
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.overview = cls.get_json("/api/overview")

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.folder.cleanup()

    @classmethod
    def get(cls, path):
        return urllib.request.urlopen(f"http://127.0.0.1:{cls.server.server_address[1]}{path}", timeout=10)

    @classmethod
    def get_json(cls, path):
        return json.loads(cls.get(path).read())

    def play(self, body, data=None, hash_="#/factory"):
        """What `body` (the body of a function) returns, played after the page script on the busy machine."""
        page = PAGE.read_text()
        script = page[page.index("<script>") + len("<script>"):page.index("document.addEventListener('click'")]
        given = ("const given = JSON.parse(require('fs').readFileSync(0, 'utf8')); OV = given.overview; "
                 f"DATA = given.data; ACTIVE = given.active; location.hash = {json.dumps(hash_)};")
        play = f"process.stdout.write(JSON.stringify((() => {{ {body} }})()));"
        active = self.get_json("/api/runs?status=active&per_page=100")["runs"]
        done = run_node("\n".join([FAKE_BROWSER, script, given, play]),
                        input=json.dumps({"overview": self.overview, "data": data, "active": active}),
                        capture_output=True, text=True, timeout=30, env={**os.environ, "TZ": "UTC"})
        if done.returncode:
            raise AssertionError(done.stderr)
        return json.loads(done.stdout)


class StudioIsServedTest(_BusyMachine):
    def test_the_studio_is_served_beside_the_dashboard(self):
        self.assertIn("Runwright · Studio", self.get("/studio").read().decode())
        self.assertNotIn("Studio", self.get("/").read().decode())

    def test_the_page_file_is_not_served_by_its_name(self):
        with self.assertRaises(urllib.error.HTTPError) as refused:
            self.get("/studio.html")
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

    def test_the_products_of_the_selector_are_named_by_their_alias(self):
        options = _labels(self.play("return scopeOptions();"), "option")
        self.assertEqual(["All products", "antimurphy", "atelier", "ballet", "flownest", "harbor", "lumo", "runwright",
                          "tether"], options)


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
        self.assertIn('href="https://github.com/bdridi/lumo-app/issues/44"', page)
        self.assertIn('href="https://github.com/bdridi/runwright/pull/141"', page)
        self.assertIn('href="#/factory/run/strict-quick-136-fc2f"', page)

    def test_a_product_shows_its_lanes_and_who_set_them(self):
        harbor = self.play("SCOPE = 'acme-labs/harbor-api'; return fleetPage();")
        words = _words(harbor)
        self.assertIn("1/1 · set by the project", words)
        self.assertIn("#9 Paginate the invoices endpoint", words)
        self.assertIn("developer at work", words)
        self.assertNotIn("tether", words)

    def test_a_ready_issue_whose_lanes_are_taken_says_so(self):
        words = _words(self.play("SCOPE = 'acme-labs/harbor-api'; return fleetPage();"))
        self.assertIn("#10 Export invoices as CSV build · its lanes are taken", words)

    def test_an_unread_queue_is_not_an_empty_queue(self):
        words = _words(self.play("OV.waiting = null; return fleetPage();"))
        self.assertIn("queue not read yet", words)
        self.assertNotIn("nothing waits", words)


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
        self.assertEqual([["flownest-specs", "ok"], ["flownest-api", "ok"], ["flownest-web", "on"]], got["review"])
        self.assertEqual(["flownest-web", ["no"], "ok"], got["proof"][2])
        self.assertEqual(["to", "to", "to"], got["wait_ci"])
        self.assertEqual("flownest-web", got["now"])

    def test_the_run_page_names_the_repo_worked_on_and_links_every_pull_request(self):
        page = self.play("return runPage('build-73-3ae2');", data=self.get_json("/api/run/build-73-3ae2"))
        words = _words(page)
        self.assertIn("reviewer at work on flownest-web", words)
        for group in ("The work", "The code", "Who", "The rules"):
            self.assertIn(group, words)
        for pull in ("flownest-specs/pull/212", "flownest-api/pull/88", "flownest-web/pull/140"):
            self.assertIn(f'href="https://github.com/FlowNestFR/{pull}"', page)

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
        words = _words(self.play("return missionPage('bdridi/lumo-app#40');"))
        for expected in ("Quiet hours Under way 1 of 4 items done", "$5.05 of $25.00", "launch two issues at the same time",
                         "#45 Snooze a reminder blocked after #44", "Kept the existing time picker"):
            self.assertIn(expected, words)

    def test_the_portfolio_has_a_row_per_product(self):
        page = self.play("return portfolioPage();", hash_="#/portfolio")
        self.assertIn("8 products registered on this machine", _words(page))
        self.assertIn("1 to decide", _words(page))
        self.assertIn("1 warning", _words(page))

    def test_the_platform_shows_the_agents_the_quota_and_the_health(self):
        words = _words(self.play("return platformPage();", hash_="#/platform"))
        for expected in ("first-mate running", "5 hours 34%", "proof command · ballet", "Shipyard"):
            self.assertIn(expected, words)


if __name__ == "__main__":
    unittest.main()
