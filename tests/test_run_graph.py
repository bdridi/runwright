"""#67: the graph of a run. The scene is JavaScript in the page: we extract it and play it with `node` (present on
the CI); without it, these tests are skipped."""

import json
import re
import shutil
import unittest
from pathlib import Path

from runwright.dashboard.flow import flow_of
from tests.node_script import run_node

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "runwright" / "dashboard" / "index.html"
SINGLE_REPO_GOLDEN = ROOT / "tests" / "fixtures" / "graph_single_repo.html"


def _scene_script() -> str:
    page = PAGE.read_text()
    escape = next(line for line in page.splitlines() if line.startswith("const esc "))
    scene = page[page.index("const NOMINAL_OK"):page.index("const graphLegend")]
    read = "const d = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
    return "\n".join([escape, scene, read, "process.stdout.write(stage(d));"])


def _draw(detail: dict) -> str:
    done = run_node(_scene_script(), input=json.dumps(detail), capture_output=True, text=True,
                    timeout=30)
    if done.returncode:
        raise AssertionError(done.stderr)
    return done.stdout


def _boxes(html: str) -> dict:
    """The drawn boxes, by `node` or `node@repo`: state, position and mention."""
    found = {}
    pattern = (r'<div class="gn (\w+)"(?: data-lane="([^"]*)")? style="[^"]*left:([\d.]+)px;top:([\d.]+)px;.*?'
               r'<b>([^<]*)</b><small>([^<]*)</small>')
    for state, lane, x, y, name, sub in re.findall(pattern, html, re.S):
        found[f"{name}@{lane}" if lane else name] = {"state": state, "x": float(x), "y": float(y), "sub": sub}
    return found


def _arrows(html: str) -> dict:
    """The arrows of a scene with lanes: `start>end` -> number of passes (0: not taken)."""
    return {key.replace("&gt;", ">"): int(n) for key, n in re.findall(r'<path data-edge="([^"]*)" data-n="(\d+)"', html)}


class Journal:
    """The journal of a run, in the shape the engine writes."""

    def __init__(self):
        self.events, self.passes, self.node = [], {}, None

    def enter(self, node):
        self.node = node
        self.passes[node] = self.passes.get(node, 0) + 1
        return self._add("node_started", passage=self.passes[node])

    def role(self, repo, role, result=None):
        self._add("worker_started", worker="w", role=role, repo=repo)
        return self._add("worker_report", result=result, summary="", repo=repo) if result else self

    def action(self, repo, result="ok", name=None):
        name = name or self.node
        key = ":".join(["r", self.node, str(self.passes[self.node])] + ([repo] if repo else []))
        self._add("action_result", action=name, result=result, repo=repo)
        return self if result == "wait" else self._add("action_done", key=key, result=result, data={})

    def result(self, result):
        return self._add("node_result", result=result)

    def _add(self, kind, **data):
        self.events.append({"id": len(self.events) + 1, "kind": kind, "node": self.node, "data": data})
        return self


def _detail(journal, in_play, status="running", units=None, workflow="build"):
    waiting = {"units": units, "escalation": None} if units is not None else None
    return {"flow": flow_of(workflow, None), "events": journal.events,
            "repos": [{"name": name, "in_play": True} for name in in_play],
            "run": {"node": journal.node, "status": status},
            "state": {"context": {"in_play": in_play}, "waiting": waiting}}


def _unit(node, repo, worker=None, result=None):
    return {"node": node, "repo": {"name": repo}, "worker": worker, "result": result}


def _planned(journal):
    journal.enter("home_worktree").action(None).result("ok")
    journal.enter("plan").role(None, "architect", "done").result("done")
    return journal.enter("plan_gate").result("approve")


def _single_repo_run():
    journal = _planned(Journal())
    journal.enter("worktree").action("shop").result("ok")
    journal.enter("code").role("shop", "developer", "done").result("done")
    journal.enter("proof").action("shop", "red").result("red")
    journal.enter("code").role("shop", "developer")
    return _detail(journal, ["shop"], units=[_unit("code", "shop", worker="w")])


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class SingleRepoGraphTest(unittest.TestCase):
    def test_a_single_repo_run_is_drawn_as_before(self):
        self.assertEqual(_draw(_single_repo_run()), SINGLE_REPO_GOLDEN.read_text())

REPOS = ["api", "web", "mobile"]
BEFORE_MERGE = ["worktree", "code", "sync_base", "proof", "publish", "review", "wait_ci"]


def _forked_run():
    journal = _planned(Journal())
    journal.enter("worktree")
    for repo in REPOS:
        journal.action(repo)
    journal.result("ok").enter("code").role("api", "developer")
    return _detail(journal, REPOS, units=[_unit("code", "api", worker="w")] + [_unit("code", r) for r in REPOS[1:]])


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ForkedGraphTest(unittest.TestCase):
    def setUp(self):
        self.html = _draw(_forked_run())
        self.boxes, self.arrows = _boxes(self.html), _arrows(self.html)

    def test_each_repo_in_play_has_its_named_lane_in_config_order(self):
        self.assertEqual(re.findall(r'<span class="glane"[^>]*>([^<]*)</span>', self.html), REPOS * 2)
        for node in BEFORE_MERGE + ["merge", "cleanup"]:
            tops = [self.boxes[f"{node}@{repo}"]["y"] for repo in REPOS]
            self.assertEqual(tops, sorted(set(tops)), node)
            self.assertEqual(len({self.boxes[f"{node}@{repo}"]["x"] for repo in REPOS}), 1, node)
            self.assertNotIn(node, self.boxes)

    def test_the_lanes_leave_the_plan_gate_join_at_the_merge_gate_then_leave_again(self):
        for repo in REPOS:
            for arrow in [f"plan_gate>worktree@{repo}", f"wait_ci@{repo}>choices", f"merge_gate>merge@{repo}",
                          f"cleanup@{repo}>home_cleanup"]:
                self.assertIn(arrow, self.arrows)
            for a, b in zip(BEFORE_MERGE, BEFORE_MERGE[1:]):
                self.assertIn(f"{a}@{repo}>{b}@{repo}", self.arrows)
        self.assertIn("choices>merge_gate", self.arrows)
        self.assertLess(self.boxes["plan_gate"]["x"], self.boxes["worktree@api"]["x"])
        self.assertLess(self.boxes["wait_ci@api"]["x"], self.boxes["choices"]["x"])
        self.assertLess(self.boxes["choices"]["x"], self.boxes["merge_gate"]["x"])

    def test_a_lane_box_no_longer_carries_the_list_of_repos(self):
        self.assertNotIn('class="gr"', self.html)

    def test_a_workflow_starting_on_the_repos_opens_its_lanes_from_the_start(self):
        journal = Journal().enter("worktree")
        boxes = _boxes(_draw(_detail(journal, REPOS, units=[_unit("worktree", r) for r in REPOS], workflow="spike")))
        self.assertEqual({boxes[f"worktree@{repo}"]["x"] for repo in REPOS}, {0.0})

def _web_goes_red():
    """api and web pass the code, mobile too; the proof passes on api and goes red on web: the run replays web alone."""
    journal = _forked_run_until_code_done()
    journal.enter("proof").action("api").action("web", "red").result("red")
    return journal.enter("code").role("web", "developer")


def _forked_run_until_code_done():
    journal = _planned(Journal())
    journal.enter("worktree")
    for repo in REPOS:
        journal.action(repo)
    journal.result("ok").enter("code")
    for repo in REPOS:
        journal.role(repo, "developer", "done")
    journal.result("done").enter("sync_base")
    for repo in REPOS:
        journal.action(repo)
    return journal.result("ok")


def _scene(journal, node=None, repo=None, status="running"):
    units = [_unit(node, repo, worker="w")] if node else None
    return _draw(_detail(journal, REPOS, status=status, units=units))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class LaneStateGraphTest(unittest.TestCase):
    def test_after_a_red_on_web_each_lane_says_where_its_repo_is(self):
        html = _scene(_web_goes_red(), "code", "web")
        boxes, arrows = _boxes(html), _arrows(html)
        self.assertEqual((boxes["code@web"]["state"], boxes["code@web"]["sub"]), ("now", "developer · ×2"))
        self.assertEqual(boxes["proof@web"]["state"], "stuck")
        self.assertEqual(arrows["proof@web>code@web"], 1)
        self.assertEqual((boxes["code@api"]["state"], boxes["code@api"]["sub"]), ("done", "developer"))
        self.assertEqual((boxes["proof@api"]["state"], boxes["publish@api"]["state"]), ("done", "idle"))
        self.assertEqual((boxes["code@mobile"]["state"], boxes["proof@mobile"]["state"]), ("done", "idle"))
        self.assertEqual((arrows["sync_base@api>proof@api"], arrows["sync_base@mobile>proof@mobile"]), (1, 0))
        self.assertNotIn("proof@api>code@api", arrows)

    def test_the_pass_count_ignores_the_polls_and_the_two_actions_of_a_unit(self):
        journal = _forked_run_until_code_done()
        journal.enter("publish").action("api", name="push").action("api", name="open_pull_request").result("ok")
        journal.enter("wait_ci").action("api", "wait").action("api", "wait").action("api", "wait")
        boxes = _boxes(_scene(journal, "wait_ci", "api", status="waiting"))
        self.assertEqual((boxes["publish@api"]["sub"], boxes["wait_ci@api"]["sub"]), ("script", "script"))
        self.assertEqual((boxes["wait_ci@api"]["state"], boxes["wait_ci@web"]["state"]), ("now", "idle"))

    def test_a_question_relayed_to_another_role_does_not_count_a_pass(self):
        journal = _planned(Journal()).enter("code").role("api", "developer").role("api", "architect")
        self.assertEqual(_boxes(_scene(journal, "code", "api"))["code@api"]["sub"], "developer")

    def test_a_revise_at_the_merge_gate_goes_back_into_each_lane(self):
        journal = _forked_run_until_code_done().enter("merge_gate").result("revise").enter("code")
        arrows = _arrows(_scene(journal, "code", "api"))
        for repo in REPOS:
            self.assertEqual(arrows[f"merge_gate>code@{repo}"], 1)

    def test_an_escalation_leaves_the_lane_of_the_repo_that_raised_it(self):
        journal = _forked_run_until_code_done().enter("proof").action("api").action("web", "red")
        journal._add("escalation", cause="proof.loop")
        arrows = _arrows(_scene(journal, status="escalated"))
        self.assertEqual(arrows["proof@web>escalate"], 1)
        self.assertNotIn("proof@api>escalate", arrows)

    def test_a_crashing_action_raises_the_escalation_from_the_repo_that_was_running(self):
        journal = _forked_run_until_code_done().enter("proof").action("api")
        journal._add("escalation", cause="action.error")
        detail = _detail(journal, REPOS, status="escalated",
                         units=[_unit("proof", "api", result="ok"), _unit("proof", "web"), _unit("proof", "mobile")])
        detail["state"]["waiting"]["escalation"] = {"cause": "action.error"}
        html = _draw(detail)
        self.assertEqual(_boxes(html)["proof@web"]["state"], "stuck")
        self.assertEqual(_arrows(html)["proof@web>escalate"], 1)
        self.assertNotIn("proof@api>escalate", _arrows(html))

    def test_an_action_crashed_then_replayed_keeps_its_escalation_on_its_repo(self):
        journal = _web_goes_red().result("done").enter("proof")
        journal._add("escalation", cause="action.error")
        journal.enter("proof").action("web").result("ok").enter("publish")
        arrows = _arrows(_scene(journal, "publish", "api"))
        self.assertEqual(arrows["proof@web>escalate"], 1)
        self.assertNotIn("proof@api>escalate", arrows)

    def test_a_second_crashing_action_raises_the_escalation_from_its_repo(self):
        journal = _forked_run_until_code_done().enter("publish")
        journal.action("api", name="push").action("api", name="open_pull_request").action("web", name="push")
        journal._add("escalation", cause="action.error")
        journal.enter("publish")
        arrows = _arrows(_scene(journal))
        self.assertEqual(arrows["publish@web>escalate"], 1)
        self.assertNotIn("publish@api>escalate", arrows)

    def test_an_off_nominal_node_only_has_a_box_for_the_repo_that_played_it(self):
        journal = _forked_run_until_code_done().enter("wait_ci").action("api").action("web", "conflict")
        journal.result("conflict").enter("resolve").role("web", "developer")
        boxes = _boxes(_scene(journal, "resolve", "web"))
        self.assertEqual(boxes["resolve@web"]["state"], "now")
        self.assertNotIn("resolve@api", boxes)

    def test_a_lane_arrow_is_not_taken_if_the_repo_did_not_play_its_start(self):
        journal = _web_goes_red().result("done").enter("proof").action("web").result("ok").enter("publish")
        for repo in REPOS:
            journal.action(repo, name="push").action(repo, name="open_pull_request")
        arrows = _arrows(_scene(journal.result("ok").enter("review"), "review", "api"))
        self.assertEqual((arrows["proof@web>publish@web"], arrows["proof@mobile>publish@mobile"]), (1, 0))

    def test_in_a_heal_a_reproduced_diagnose_leaves_the_lane_done(self):
        journal = Journal().enter("worktree")
        for repo in REPOS:
            journal.action(repo)
        journal.result("ok").enter("diagnose").role("api", "diagnoser", "reproduced").result("reproduced")
        journal.enter("report_diagnosis")
        boxes = _boxes(_draw(_detail(journal, REPOS, workflow="heal")))
        self.assertEqual(boxes["diagnose@api"]["state"], "done")
        self.assertEqual((boxes["diagnose@web"]["state"], boxes["diagnose@mobile"]["state"]), ("idle", "idle"))


if __name__ == "__main__":
    unittest.main()
