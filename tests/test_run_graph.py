"""#67 : le graphe d'un run. La scène est du JavaScript dans la page : on l'extrait et on la joue avec `node` (présent
sur la CI) ; sans lui, ces tests sont sautés."""

import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from runwright.dashboard.flow import flow_of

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
    done = subprocess.run(["node", "-e", _scene_script()], input=json.dumps(detail), capture_output=True, text=True,
                          timeout=30)
    if done.returncode:
        raise AssertionError(done.stderr)
    return done.stdout


class Journal:
    """Le journal d'un run, dans la forme que le moteur écrit."""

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
    def test_un_run_a_un_seul_repo_est_dessine_comme_avant(self):
        self.assertEqual(_draw(_single_repo_run()), SINGLE_REPO_GOLDEN.read_text())


if __name__ == "__main__":
    unittest.main()
