"""The dashboard: a local page of everything the runs play on the machine, read-only apart from the dock.

    python3 -m runwright.dashboard.server ~/.runwright/runwright.db --port 7800

It reads the database (schema of `docs/architecture.md` §7), through a `mode=ro` connection: no agent log, no call to
GitHub nor tmux. Only listens on 127.0.0.1.

Each run of `live`, of a page of runs and of a run's detail carries `asleep_seconds`, the time the machine slept during
it (`asleep.py`), which its duration leaves out.

JSON API:
- `/api/overview?since=<version>`: live runs (each with `worker`, who holds it: `at_work.py`, and `progress`, how far
  it has gone, from 0 to 1 or `null`: `progress.py`), open
  escalations (each with `holder`, who must decide), agents, workflows, missions, costs, capacity
  (the lanes the caller's `lanes` provider gives, and their usage; `null` without a provider), `doctor`
  (the last doctor report, as `doctor.json` holds it; `null` without it) and `aliases` (`{owner/repo: alias}`,
  from the caller's `aliases` provider; `null` without a provider) and `waiting` (the ready issues waiting to
  start, `[{project, issue, title, url, workflow, family, trust, blockers, lanes_taken}]` according to
  `waiting.json`, minus those that have a live run; `blockers`: the open issues that block it, `{issue, title,
  not_ready}` each, `not_ready` when only the director can move that one; `lanes_taken`: the lanes of its family are
  all taken for its project; `null` without `waiting.json`: the queue is unknown);
  `{"version", "unchanged": true}` when the database has not moved since `since`;
- `/api/runs?project=&status=&family=&workflow=&q=&choices=&page=&per_page=`: one page of the runs of a scope, the active ones
  first (`run_list.py`); `status=running|needs|parked|done|failed` (`active`, kept for the old links: running
  and needs);
- `/api/run/<id>`: a run (state, workflow drawn ahead, events, reports, costs; `issue_cost`, what its issue cost over
  all runs, per role: `issue_cost.py`; for a shaping, the outcome of its drafts; `sleeps`, the machine's recorded
  sleeps, `{started_at, ended_at}`, for the time of its steps);
- `/api/missions`: the missions, their objective, their phases (preparation, sailing), their programme and its
  progress, their budget, their report, the decisions taken alone and `never`, what their captain never does (the
  caller's `charter` provider; `null` without it);
- `/api/costs?project=`: the Box Office (the runs, the steering) and Claude's quota;
- `/api/week?project=`: the figures of the last 7 days (`week.py`): `finished`, `unattended`, `unattended_share` (0 to 1,
  `null` without a finished run), `build_seconds` (the median, `null` without a done building run) and `usd`;
- `/api/shipyard/commands`: the director's commands (slash and terminal), read in their source by the provider;
- `/api/shipyard/workflows?project=` and `/api/shipyard/workflow?project=&layer=&name=`: the workflows of a scope
  (empty `project=`: all projects) and one of them with its YAML and its drawing, which the caller's `shipyard`
  provider returns (`{"workflows": fn(project), "workflow": fn(project, layer, name)}`; 404 without it, 500 if it
  fails). These routes do not touch the database.
- `POST /api/shipyard/check` (`{project, layer, text}`: the verdict of a text being written) and
  `POST /api/shipyard/save` (`{project, layer, name, text, mode, base, confirm}`: writes the workflow file, without
  git nor GitHub) and `POST /api/shipyard/delete` (`{project, layer, name, confirm}`: deletes this file, refused
  while a live run plays it; without `confirm: true` it only checks): the caller's provider receives the JSON body, its
  only argument (`{"check": fn(body), "save": fn(body), "delete": fn(body)}`). Same guards as the dock (403); a body
  that is not an object: 400; unknown route or without a provider: 404; `Refused(message, runs)`: 409
  `{"error", "runs"}`; other failure: 500.

It never reads the config files: the caller gives it the lanes, the aliases and the captain's charter. Outside the
database, it only reads the quota `runwright statusline` notes beside it (`capacity/claude.json`) and the three files
the caller points it to for the overview: the dock (`dock.json`), the doctor report (`doctor.json`) and the queue of
waiting issues (`waiting.json`). It never runs the doctor.

Its only writes, `POST /api/dock` (`{"park_gated": bool}`) and `POST /api/sail`, play the commands the caller gives it
(without them: 404), and `POST /api/shipyard/save`, the file of a workflow (above). They require a local `Host` and
`Origin` and a JSON body (else 403); those of the dock return `{"lines": [...]}`, or `{"error"}` (409) on a refusal.
The database stays read in `mode=ro`.
"""

import hashlib
import json
import mimetypes
import sqlite3
import sys
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import parse_qs, unquote, urlparse

from runwright import doctor_report, quota, waiting_snapshot
from runwright.dashboard import asleep, box_office, issue_cost, programme, questions, run_list, week
from runwright.dashboard.at_work import with_workers
from runwright.dashboard.flow import flow_of
from runwright.dashboard.progress import with_progress

ROOT = Path(__file__).resolve().parent
# the pages served, by path
PAGES = {"/": "index.html", "/index.html": "index.html"}
DEFAULT_PORT = 7800
LOCAL_HOSTS = {"127.0.0.1", "localhost"}
LIVE = ("running", "waiting", "escalated")
EVENTS_LIMIT = 2000   # the events returned for a run


class NotFound(Exception):
    """What is asked for does not exist in the database."""


SHIPYARD_WRITES = ("check", "save", "delete")  # the Shipyard's POST routes: the only ones that write (ADR 0005)


class Refused(Exception):
    """A refused dock command or Shipyard write; the message, in English, is returned to the page, with `runs` (the
    live runs at stake, for the Shipyard); the dock's response only returns `error`."""

    def __init__(self, message: str, runs: list | None = None):
        super().__init__(message)
        self.runs = runs


def serve(db_path, port=DEFAULT_PORT, dock_path=None, commands=None, lanes=None, doctor_path=None, aliases=None,
          charter=None, shipyard=None, waiting_path=None):
    """Serve the dashboard until interrupted."""
    server = make_server(db_path, port, dock_path, commands, lanes, doctor_path, aliases, charter, shipyard,
                         waiting_path)
    print(f"The dashboard is on http://127.0.0.1:{server.server_address[1]}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def make_server(db_path, port=DEFAULT_PORT, dock_path=None, commands=None, lanes=None, doctor_path=None, aliases=None,
                charter=None, shipyard=None, waiting_path=None):
    """The server ready to serve (port 0: a free port); the caller runs `serve_forever`."""
    server = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
    server.db_path = str(db_path)
    server.dock_path = dock_path
    server.commands = commands or {}  # {"dock": fn(park_gated) -> lines, "sail": fn() -> lines}
    server.lanes = lanes  # fn() -> the lanes config (`capacity.view`)
    server.doctor_path = doctor_path
    server.waiting_path = waiting_path
    server.aliases = aliases  # fn() -> {owner/repo: alias}, the registry aliases
    server.charter = charter  # fn(project, orders) -> the lines a mission's captain does not cross
    server.shipyard = shipyard  # {"workflows": fn(project), "workflow": fn(project, layer, name)}, the workflows read
    return server


# --- the API responses ----------------------------------------------------------------------------------------------

def overview(connection, since="", capacity=None, dock_path=None, lanes=None, doctor_path=None, aliases=None,
             charter=None, waiting_path=None):
    """What the overview page displays; `unchanged` when neither the database, the quota, the dock, the lanes, the
    doctor report, the aliases, the charters nor the waiting queue have moved since `since`."""
    gauge = quota.read(capacity) if capacity else None
    dock = _dock_of(dock_path)
    given = _given(lanes)
    doctor = doctor_report.read(doctor_path) if doctor_path else None
    names = _given(aliases)
    charters = _charters(connection, charter)
    queue = waiting_snapshot.read(waiting_path) if waiting_path else None
    version = (_version(connection) + (gauge or {}).get("captured_at", "") + _stamp(dock) + _stamp(given)
               + (doctor or {}).get("captured_at", "") + _stamp(names) + _stamp(charters)
               + (queue or {}).get("captured_at", ""))
    if version == since:
        return {"version": version, "unchanged": True}
    runs = with_workers(connection, _runs(connection, "status IN ('running','waiting','escalated')"))
    used = _lane_usage(connection)
    return {
        "version": version,
        "projects": _projects(connection),
        "agents": _rows(connection, "SELECT name, terminal, status, model, updated_at FROM agents ORDER BY name"),
        "live": asleep.with_asleep(connection, with_progress(connection, runs), LIVE),
        "waiting": None if queue is None else _with_lanes_taken(_not_started(queue["waiting"], runs), given, used),
        "escalations": _escalations(connection, runs),
        "workflows": _workflows(connection),
        "missions": missions(connection, charters),
        "costs": _cost_totals(connection),
        "quota": gauge,
        "capacity": None if given is None else {**given, "used": used},
        "dock": dock,
        "doctor": doctor,
        "aliases": names,
        "plugin_version": _plugin_version(),
    }


def _not_started(rows, live_runs):
    """The snapshot is older than a run that has just left: the row of an issue with a live run drops (ADR 0007)."""
    started = {(run["project"], run["issue"]) for run in live_runs}
    return [row for row in rows if (row.get("project"), row.get("issue")) not in started]


def _with_lanes_taken(rows, capacity, used):
    """Each row with `lanes_taken`: the lanes of its family are all taken for its project. False when they are not
    known: no lanes provider, or a project it does not list."""
    return [{**row, "lanes_taken": _lanes_taken(row, capacity, used)} for row in rows]


def _lanes_taken(row, capacity, used):
    project, family = row.get("project"), row.get("family") or "building"
    given = (capacity or {}).get("projects", {}).get(project, {}).get(family, {}).get("lanes")
    return given is not None and used.get(project, {}).get(family, 0) >= given


def _given(provider, *asked):
    """What a provider of the caller gives; None without it, or if it fails: the rest of the page displays."""
    try:
        return provider(*asked) if provider else None
    except Exception:
        return None


def _charters(connection, provider):
    """Per mission id, what its captain never does, according to the `charter` provider."""
    rows = _rows(connection, "SELECT id, project, orders_json FROM missions")
    return {row["id"]: _given(provider, row["project"], _json(row["orders_json"])) for row in rows}


def _lane_usage(connection):
    """The lanes taken: the live runs per project and per family, live shaping (`interactive`) apart."""
    used = {}
    for row in connection.execute("""SELECT project, family, count(*) AS runs FROM runs
                                     WHERE status IN (?,?,?) AND coalesce(mode, '') != 'interactive'
                                     GROUP BY project, family""", LIVE):
        used.setdefault(row["project"], {})[row["family"]] = row["runs"]
    return used


def costs_report(connection, project="", capacity=None, today=None):
    """The Costs page: the Box Office of the runs (of the project, or all) and that of steering, with the quota.

    The first-mate serves the whole machine: it counts in steering whatever the project; a captain, in its own."""
    today = today or datetime.now(timezone.utc).date().isoformat()
    where, values = ("WHERE project = ?", [project]) if project else ("", [])
    runs = _rows(connection, f"SELECT id, workflow, status, mode, project, issue, request FROM runs {where}", values)
    rows = _rows(connection, f"""SELECT c.* FROM costs c JOIN runs r ON r.id = c.run_id
                                  {where.replace('project', 'r.project')}""", values)
    piloting = _rows(connection, """SELECT * FROM costs WHERE agent IS NOT NULL
                                    AND (? = '' OR agent NOT LIKE 'captain:%' OR agent LIKE 'captain:' || ? || ':%')""",
                     [project, project])
    report = box_office.runs_report(runs, rows, today)
    return {"runs": report, "piloting": box_office.piloting_report(piloting, report["totals"]["usd"], today),
            "quota": quota.read(capacity) if capacity else None}


def run_detail(connection, run_id):
    """A run: its state, its events, its reports and its costs."""
    row = connection.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
    if row is None:
        raise NotFound(run_id)
    events = _events(connection, run_id)
    costs = _rows(connection, f"""SELECT node, role, model, {TOKEN_SUMS}, sum(usd) AS usd, sum(responses) AS responses,
                                         max(at) AS at FROM costs WHERE run_id = ? GROUP BY node, role, model
                                  ORDER BY min(at)""", [run_id])
    run, = asleep.with_asleep(connection, with_workers(connection, [dict(row)]), LIVE)
    state = _json(row["state_json"])
    escalation = _open_escalation(events) if row["status"] == "escalated" else None
    return {
        "run": run | {"cost_usd": _sum_usd(costs), "choices": run_list.choices_of(state)},
        "state": state,
        "repos": _repos(state.get("context") or {}),
        "flow": flow_of(row["workflow"], row["project"]),
        "events": events,
        "reports": [_report(event) for event in events if event["kind"] == "worker_report"],
        "escalation": escalation and {**escalation, "holder": run["worker"]["holder"]},
        "costs": costs,
        "questions": questions.questions_of(connection, dict(row)),
        "issue_cost": issue_cost.of(connection, row["project"], row["issue"]),
        "sleeps": asleep.sleeps(connection),
        "outcome": _outcome(connection, row, state),
    }


def _outcome(connection, row, state):
    """The outcome of a shaping: its drafts, the published issue of each and where its building stands; else None."""
    if row["family"] != "shaping" or not programme.drafts_of(state):
        return None
    published = set(((state.get("context") or {}).get("published") or {}).values())
    building = [run for run in _building_runs(connection, "project = ?", [row["project"]]) if run["issue"] in published]
    return programme.items([{"id": row["id"], "state": state}], with_workers(connection, building))


def _repos(context):
    """One row per repo of the run (branch, PR, play in progress); a run in the old shape (flat `pr`) gives a nameless
    row."""
    if not isinstance(context.get("repos"), dict):
        return [{"name": None, "branch": context.get("branch"), "pr": context.get("pr"), "pr_url": None,
                 "in_play": False, "focus": False}] if context.get("pr") or context.get("branch") else []
    in_play, focus = context.get("in_play") or [], context.get("focus") or []
    return [{"name": name, "branch": (repo or {}).get("branch"), "pr": (repo or {}).get("pr"), "pr_url": _pr_url(repo or {}),
             "in_play": name in in_play, "focus": name in focus} for name, repo in context["repos"].items()]


def _pr_url(repo):
    """The PR link: the one the run kept (`pr_url`), else built on the repo's URL (`url`), else nothing."""
    if repo.get("pr_url"):
        return repo["pr_url"]
    base, pr = str(repo.get("url") or "").rstrip("/"), repo.get("pr")
    return f"{base}/pull/{pr}" if base and isinstance(pr, int) else None


def missions(connection, charters=None):
    """The missions: name, progress, budget, captain's report, decisions taken alone to review, and `never`, what
    `charters` says their captain never does."""
    rows = _rows(connection, "SELECT * FROM missions ORDER BY started_at DESC")
    return [{**_mission(connection, row), "never": (charters or {}).get(row["id"])} for row in rows]


# --- the runs and their events --------------------------------------------------------------------------------------

def _runs(connection, where, values=(), limit=1000):
    sql = f"""SELECT id, workflow, family, project, issue, request, mission, owner, mode, node, status, started_at, updated_at,
                     state_json,
                     (SELECT sum(usd) FROM costs WHERE run_id = runs.id) AS cost_usd,
                     (SELECT count(*) FROM costs WHERE run_id = runs.id AND usd IS NOT NULL) AS priced
              FROM runs WHERE {where} ORDER BY started_at DESC, id DESC LIMIT {int(limit)}"""
    return _rows(connection, sql, values)


def _events(connection, run_id):
    rows = connection.execute("SELECT id, at, kind, node, data_json FROM events WHERE run_id = ? ORDER BY id LIMIT ?",
                              (run_id, EVENTS_LIMIT))
    return [{"id": r["id"], "at": r["at"], "kind": r["kind"], "node": r["node"], "data": _json(r["data_json"])} for r in rows]


def _report(event):
    """A worker's report, as its event holds it (the message body or the data alone)."""
    body = event["data"].get("body", event["data"])
    return {"at": event["at"], "node": event["node"], "result": body.get("result"), "summary": body.get("summary"),
            "data": body.get("data")}


def _escalations(connection, live_runs):
    """Each `escalated` run with its last `escalation` event (cause, node, attempts, recommendation, recipient) and who
    holds the decision."""
    found = []
    for run in live_runs:
        if run["status"] != "escalated":
            continue
        escalation = _open_escalation(_events(connection, run["id"]))
        found.append({"run": run["id"], "workflow": run["workflow"], "project": run["project"], "issue": run["issue"],
                      "node": run["node"], **(escalation or {}), "holder": run["worker"]["holder"]})
    return found


def _open_escalation(events):
    last = next((e for e in reversed(events) if e["kind"] == "escalation"), None)
    if last is None:
        return None
    body = last["data"].get("body", last["data"])
    return {"at": last["at"], "cause": body.get("cause"), "context": body.get("context"),
            "tried": body.get("tried"), "recommendation": body.get("recommendation"), "node": body.get("node") or last["node"],
            "to": last["data"].get("to")}


def _workflows(connection):
    """One workflow per name found in the runs: no name hard-coded."""
    return _rows(connection, """SELECT workflow AS name, max(family) AS family, count(*) AS runs,
                                       sum(status IN ('running','waiting','escalated')) AS live,
                                       sum(status = 'escalated') AS escalated, max(started_at) AS last_at
                                FROM runs GROUP BY workflow ORDER BY workflow""")


def _plugin_version():
    """The version of the plugin serving the dashboard (`.claude-plugin/plugin.json`); None if it cannot be read."""
    try:
        return json.loads((ROOT.parent.parent / ".claude-plugin" / "plugin.json").read_text())["version"]
    except (OSError, ValueError, KeyError):
        return None


def _projects(connection):
    rows = connection.execute("SELECT project FROM runs UNION SELECT project FROM missions ORDER BY 1")
    return [r[0] for r in rows if r[0]]


# --- the missions ---------------------------------------------------------------------------------------------------

def _mission(connection, row):
    """A mission: its preparation (the shaping runs), its sailing (the building runs) and the programme that comes
    out."""
    keys = [row["id"]] + ([row["milestone"]] if row.get("milestone") else [])  # a legacy mission was named by its milestone
    orders = _json(row["orders_json"])
    shaping = _preparation(connection, row, keys)
    building = with_workers(connection, _building_runs(connection, f"mission IN ({', '.join('?' for _ in keys)})", keys))
    planned = programme.items(shaping, building, _json(row.get("issues_json")) or [])
    shaping = [{key: value for key, value in run.items() if key != "state"} for run in shaping]
    return {
        **{key: value for key, value in row.items() if key not in ("orders_json", "issues_json")},
        "orders": orders,
        "name": row.get("title") or row.get("milestone") or row["id"],  # as launch.mission_name
        "objective": orders.get("objective") if isinstance(orders, dict) else None,
        "runs": sorted(shaping + building, key=lambda run: run["started_at"] or ""),
        "phases": {"shaping": shaping, "building": building},
        "programme": planned,
        "progress": programme.progress(planned),
        "decided_alone": _decided_alone(connection, keys),
    }


def _preparation(connection, mission, keys):
    """The mission's shaping runs: the ones attached to it (a draft's milestone is a release, never a mission)."""
    rows = connection.execute(f"""SELECT {RUN_COLUMNS}, mission, state_json FROM runs
                                  WHERE family = 'shaping' AND project = ? ORDER BY started_at""", [mission["project"]])
    runs = []
    for row in rows:
        state = _json(row["state_json"])
        if row["mission"] in keys:
            runs.append({**{key: row[key] for key in row.keys() if key not in ("state_json", "mission")},
                         "drafts": len(programme.drafts_of(state)), "state": state})
    return runs


def _building_runs(connection, where, values):
    return _rows(connection, f"""SELECT {RUN_COLUMNS}, project, owner, state_json FROM runs
                                 WHERE family != 'shaping' AND {where}
                                 ORDER BY started_at, id""", values)


RUN_COLUMNS = "id, workflow, family, issue, node, status, started_at, updated_at"


def _decided_alone(connection, mission_keys):
    marks = ", ".join("?" for _ in mission_keys)
    rows = connection.execute(f"""SELECT e.id, e.run_id, e.at, e.node, e.data_json FROM events e JOIN runs r ON r.id = e.run_id
                                  WHERE e.kind = 'decided_alone' AND r.mission IN ({marks}) ORDER BY e.id""", mission_keys)
    return [{"id": r["id"], "run": r["run_id"], "at": r["at"], "node": r["node"], "data": _json(r["data_json"])} for r in rows]


# --- the costs ------------------------------------------------------------------------------------------------------

TOKEN_SUMS = ("sum(tokens_in) AS tokens_in, sum(tokens_out) AS tokens_out, sum(cache_read) AS cache_read, "
              "sum(cache_write) AS cache_write")
PERIODS = (("today", 0), ("week", 6), ("month", 29))  # the same day, 7 days, 30 days (UTC days of the answers)
PILOTING = "pilotage"  # first-mate and captains: what orchestration costs, outside any run


def _cost_totals(connection):
    """Known costs only: "N of M priced" says how many runs have a cost; steering is apart."""
    totals = connection.execute(f"SELECT coalesce(sum(usd), 0) AS usd, {TOKEN_SUMS} FROM costs").fetchone()
    return {
        **{key: totals[key] or 0 for key in totals.keys()},
        "runs": connection.execute("SELECT count(*) FROM runs").fetchone()[0],
        "priced": connection.execute("SELECT count(DISTINCT run_id) FROM costs WHERE usd IS NOT NULL").fetchone()[0],
        "periods": {name: _period(connection, days) for name, days in PERIODS},
        "by_role": _grouped(connection, "c.role"), "by_model": _grouped(connection, "c.model"),
        "by_workflow": _grouped(connection, f"coalesce(r.workflow, CASE WHEN c.agent IS NOT NULL THEN '{PILOTING}' END)"),
        "by_project": _grouped(connection, "r.project"),
    }


def _period(connection, days):
    """What was spent over the last `days` days (0: today), steering included."""
    row = connection.execute("""SELECT coalesce(sum(usd), 0) AS usd,
                                       coalesce(sum(CASE WHEN agent IS NOT NULL THEN usd END), 0) AS piloting
                                FROM costs WHERE day >= date('now', ?)""", (f"-{days} days",)).fetchone()
    return {"usd": row["usd"], "piloting": row["piloting"]}


def _grouped(connection, expression):
    return _rows(connection, f"""SELECT coalesce({expression}, '—') AS name, sum(c.usd) AS usd, sum(c.tokens_in) AS tokens_in,
                                        sum(c.tokens_out) AS tokens_out, sum(c.responses) AS turns
                                 FROM costs c LEFT JOIN runs r ON r.id = c.run_id GROUP BY 1 ORDER BY usd DESC""")


def _sum_usd(costs):
    known = [c["usd"] for c in costs if c["usd"] is not None]
    return sum(known) if known else None


# --- the version and the small tools --------------------------------------------------------------------------------

def _version(connection):
    """A fingerprint of what is read: it only changes if the database has moved."""
    queries = ("SELECT max(id), count(*) FROM events", "SELECT max(updated_at), count(*) FROM runs",
               "SELECT max(updated_at), count(*) FROM missions", "SELECT max(updated_at), count(*) FROM agents",
               "SELECT max(id), count(*) FROM costs",
               "SELECT max(id), count(*) FROM sleeps")
    stamps = [tuple(connection.execute(sql).fetchone()) for sql in queries]
    return _stamp(stamps)


def _stamp(value):
    return hashlib.sha1(json.dumps(value).encode()).hexdigest()[:16]


def _dock_of(path):
    """The dock file as it is; absent or unreadable, the machine sails."""
    try:
        return json.loads(Path(path).read_text()) if path else {"state": "sailing"}
    except (OSError, ValueError):
        return {"state": "sailing"}


def _rows(connection, sql, values=()):
    return [dict(row) for row in connection.execute(sql, list(values))]


def _json(text):
    try:
        value = json.loads(text) if text else {}
    except json.JSONDecodeError:
        return {"raw": text}
    return value


def _read_only(db_path):
    connection = sqlite3.connect(f"file:{Path(db_path).as_posix()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


# --- HTTP -----------------------------------------------------------------------------------------------------------

class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if not _is_local(self.headers.get("Host", "")):
            return self._reply(403, "text/plain", b"forbidden")
        url = urlparse(self.path)
        if url.path.startswith("/api/"):
            return self._reply_api(url)
        return self._reply_file(url.path)

    def do_POST(self):
        if not self._is_a_local_json_post():
            return self._reply(403, "text/plain", b"forbidden")
        name = urlparse(self.path).path.removeprefix("/api/")
        if name.startswith("shipyard/"):
            return self._post_shipyard(name.removeprefix("shipyard/"))
        command = self.server.commands.get(name)
        if command is None:
            return self._reply_json(404, {"error": "not found"})
        self._run_command(name, command)

    def _post_shipyard(self, route):
        """The Shipyard writes (`check`, `save`): the caller's provider receives the JSON body, its only argument."""
        provider = (self.server.shipyard or {}).get(route) if route in SHIPYARD_WRITES else None
        if provider is None:
            return self._reply_json(404, {"error": "not found"})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        except ValueError:
            body = None
        if not isinstance(body, dict):
            return self._reply_json(400, {"error": "the body is not a JSON object"})
        try:
            answer = provider(body)
        except Refused as error:
            return self._reply_json(409, {"error": str(error), "runs": error.runs or []})
        except Exception as error:  # the page shows the failure rather than a cut connection
            return self._reply_json(500, {"error": str(error)})
        self._reply_json(200, answer)

    def _is_a_local_json_post(self):
        """Neither another host, nor a form of another site: local `Host` and `Origin`, JSON body."""
        origin = urlparse(self.headers.get("Origin") or "").hostname
        kind = (self.headers.get("Content-Type") or "").split(";")[0].strip()
        return _is_local(self.headers.get("Host", "")) and origin in LOCAL_HOSTS and kind == "application/json"

    def _run_command(self, name, command):
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            arguments = [body.get("park_gated") is True] if name == "dock" else []
        except (ValueError, AttributeError):
            return self._reply_json(400, {"error": "the body is not a JSON object"})
        try:
            lines = command(*arguments)
        except Refused as error:
            return self._reply_json(409, {"error": str(error)})
        except Exception as error:  # the page shows the failure rather than a cut connection
            return self._reply_json(500, {"error": str(error)})
        self._reply_json(200, {"lines": lines})

    def _reply_api(self, url):
        query = {key: values[0] for key, values in parse_qs(url.query).items()}
        if url.path.startswith("/api/shipyard/"):
            return self._reply_shipyard(url.path.removeprefix("/api/shipyard/"), query)
        try:
            with closing(_read_only(self.server.db_path)) as connection:
                body = _api(connection, url.path, query, _capacity_of(self.server.db_path), self.server.dock_path,
                            self.server.lanes, self.server.doctor_path, self.server.aliases, self.server.charter,
                            self.server.waiting_path)
        except NotFound:
            return self._reply_json(404, {"error": "not found"})
        except (sqlite3.Error, OSError) as error:
            return self._reply_json(503, {"error": str(error)})
        self._reply_json(200, body)

    def _reply_shipyard(self, route, query):
        """The workflows do not come from the database: the caller's provider reads them (ADR 0005)."""
        read = None if route in SHIPYARD_WRITES else (self.server.shipyard or {}).get(route)
        if read is None:
            return self._reply_json(404, {"error": "not found"})
        arguments = [query.get("project") or None]
        if route == "workflow":
            arguments += [query.get("layer", ""), query.get("name", "")]
        try:
            body = read(*arguments)
        except Exception as error:  # the page shows the failure; the rest of the dashboard answers
            return self._reply_json(500, {"error": str(error)})
        if body is None:
            return self._reply_json(404, {"error": "not found"})
        self._reply_json(200, body)

    def _reply_file(self, path):
        name = PAGES.get(path, path.lstrip("/"))
        file = (ROOT / name).resolve()
        servable = file.is_file() and (path in PAGES or file.is_relative_to(ROOT / "vendor"))
        if not servable:
            return self._reply(404, "text/plain", b"not found")
        content_type = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
        self._reply(200, content_type, file.read_bytes())

    def _reply_json(self, status, body):
        self._reply(status, "application/json", json.dumps(body, ensure_ascii=False).encode())

    def _reply(self, status, content_type, body):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


def _capacity_of(db_path):
    """Claude's quota is noted beside the database (`~/.runwright/capacity/claude.json`, by `runwright statusline`)."""
    return Path(db_path).parent / "capacity" / "claude.json"


def _api(connection, path, query, capacity=None, dock_path=None, lanes=None, doctor_path=None, aliases=None,
         charter=None, waiting_path=None):
    if path == "/api/overview":
        return overview(connection, query.get("since", ""), capacity, dock_path, lanes, doctor_path, aliases, charter,
                        waiting_path)
    if path == "/api/costs":
        return costs_report(connection, query.get("project", ""), capacity)
    if path == "/api/week":
        return week.figures(connection, query.get("project", ""))
    if path == "/api/runs":
        page = run_list.page(connection, query)
        return {**page, "runs": with_progress(connection, page["runs"])}
    if path.startswith("/api/run/"):
        return run_detail(connection, unquote(path[len("/api/run/"):]))
    if path == "/api/missions":
        return {"missions": missions(connection, _charters(connection, charter))}
    raise NotFound(path)


def _is_local(host_header):
    host = host_header.rsplit(":", 1)[0] if ":" in host_header else host_header
    return host in LOCAL_HOSTS


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args:
        sys.exit("usage: python3 -m runwright.dashboard.server <db> [--port N]")
    serve(args[0], int(args[args.index("--port") + 1]) if "--port" in args else DEFAULT_PORT)
