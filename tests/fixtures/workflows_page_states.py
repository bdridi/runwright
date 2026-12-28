"""The two fictitious states of the Workflows page (specs/features/workflows-page.md), those of the preview screenshots.

    PYTHONHASHSEED=1 PYTHONPATH=plugins/runwright python3 tests/fixtures/workflows_page_states.py /tmp/busy.db busy-machine    # 3 projects, 24 runs, 7 active
    PYTHONHASHSEED=1 PYTHONPATH=plugins/runwright python3 tests/fixtures/workflows_page_states.py /tmp/quiet.db quiet-machine  # the 17 finished runs, none active
    python3 -m runwright.dashboard.server /tmp/busy.db --port 7891

The run ids depend on PYTHONHASHSEED: PYTHONHASHSEED=1 gives back those of the screenshots (build-212-913a…).
The issue titles (TITLES) are those the page must show for each issue.
"""
import json, sqlite3, sys
from runwright.adapters.sqlite_store import SqliteStore
from runwright.dashboard import demo

FAMILY = {"build": "building", "quick": "building", "strict-quick": "building", "heal": "building",
          "shape": "shaping", "frame": "shaping", "qualify": "shaping"}
ENDED = {"done", "parked", "failed"}

BUSY = [  # id, workflow, project, issue, request, status, node, started (min ago), duration
    ("build-a1", "build", "acme/orchard", 212, None, "running", "code", 18, 0),
    ("build-a2", "build", "acme/orchard", 215, None, "escalated", "proof", 52, 0),
    ("quick-a3", "quick", "acme/orchard", 219, None, "running", "review", 9, 0),
    ("heal-a4", "heal", "bdridi/runwright", 96, None, "running", "diagnose", 6, 0),
    ("shape-a5", "shape", "acme/orchard", None, "Offline mode for the mobile app", "waiting", "advice", 31, 0),
    ("frame-a6", "frame", "bdridi/lephare", None, "Lens history capability", "running", "split", 4, 0),
    ("qualify-a7", "qualify", "bdridi/runwright", 94, None, "running", "draft", 3, 0),
    ("build-b1", "build", "acme/orchard", 205, None, "done", "cleanup", 190, 70),
    ("build-b2", "build", "bdridi/lephare", 58, None, "done", "cleanup", 260, 95),
    ("quick-b3", "quick", "bdridi/runwright", 91, None, "done", "cleanup", 300, 22),
    ("heal-b4", "heal", "acme/orchard", 201, None, "failed", "proof", 340, 41),
    ("strict-quick-b5", "strict-quick", "bdridi/lephare", 61, None, "done", "cleanup", 420, 30),
    ("build-b6", "build", "bdridi/runwright", 88, None, "parked", "plan", 500, 12),
    ("shape-b7", "shape", "bdridi/lephare", None, "Collector drafts", "done", "publish", 610, 35),
    ("frame-b8", "frame", "acme/orchard", None, "Payments capability", "done", "ready", 700, 50),
    ("qualify-b9", "qualify", "acme/orchard", 199, None, "done", "verdict", 760, 8),
    ("build-c1", "build", "acme/orchard", 198, None, "done", "cleanup", 1500, 80),
    ("build-c2", "build", "bdridi/runwright", 86, None, "done", "cleanup", 1600, 66),
    ("quick-c3", "quick", "acme/orchard", 196, None, "done", "cleanup", 1700, 15),
    ("heal-c4", "heal", "bdridi/lephare", 55, None, "done", "cleanup", 2000, 44),
    ("build-c5", "build", "bdridi/lephare", 52, None, "failed", "merge", 2600, 90),
    ("shape-c6", "shape", "bdridi/runwright", None, "Prefixed issue fields", "done", "publish", 2900, 40),
    ("quick-c7", "quick", "acme/orchard", 190, None, "done", "cleanup", 3100, 18),
    ("build-c8", "build", "acme/orchard", 188, None, "done", "cleanup", 3400, 75),
]


TITLES = {("acme/orchard", 212): "Offline sync for notes", ("acme/orchard", 215): "Share a note by link",
          ("acme/orchard", 219): "Tag colours lost after import", ("acme/orchard", 205): "Markdown export",
          ("acme/orchard", 201): "Crash when a note has no title", ("acme/orchard", 199): "Reminders on notes",
          ("acme/orchard", 198): "Pin notes", ("acme/orchard", 196): "Dark mode toggle", ("acme/orchard", 190): "Search by tag",
          ("acme/orchard", 188): "Onboarding checklist", ("bdridi/runwright", 96): "Captains of closed missions stay listed",
          ("bdridi/runwright", 94): "An optimisation loop workflow", ("bdridi/runwright", 91): "Prefixed issue fields",
          ("bdridi/runwright", 88): "Lighter issue block", ("bdridi/runwright", 86): "Merge gate opens on a red PR",
          ("bdridi/lephare", 58): "Lens drafts autosave", ("bdridi/lephare", 61): "Typo in the collector wizard",
          ("bdridi/lephare", 55): "Orphan findings not listed", ("bdridi/lephare", 52): "Lens history diff"}


def seed(path, state):
    SqliteStore(path).close()
    rows = BUSY if state == "busy-machine" else [r for r in BUSY if r[5] in ENDED]
    clock = demo._Clock()
    with sqlite3.connect(path) as c:
        demo._agents(c, clock)
        for rid, wf, proj, issue, req, status, node, started, duration in rows:
            last = started - duration if status in ENDED else 1
            events = [("run_started", None, {}, started), ("node_started", node, {}, last)]
            costs = [("developer", demo.SONNET, 40000, 9000, round(0.15 + started % 7 * 0.21, 2))]
            slug = TITLES.get((proj, issue), req or "").lower()
            slug = "".join(ch if ch.isalnum() else "-" for ch in slug).strip("-")[:40]
            rid = f"{wf}-{issue or 'req'}-{abs(hash(rid)) % 65536:04x}"
            demo._run(c, clock, rid, wf, FAMILY[wf], proj, issue, req, status, node, started, events, costs,
                      title=TITLES.get((proj, issue)))
            repo = proj.split("/")[1]
            ctx = {"repos": {repo: {"branch": f"runwright/{issue or 'shape'}-{slug}", "project": proj}}, "in_play": [repo]}
            state = json.loads(c.execute("SELECT state_json FROM runs WHERE id=?", (rid,)).fetchone()[0]); state["context"] = ctx
            c.execute("UPDATE runs SET state_json=? WHERE id=?", (json.dumps(state), rid))


if __name__ == "__main__":
    seed(sys.argv[1], sys.argv[2])
