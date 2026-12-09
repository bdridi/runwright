"""Le dashboard : une page locale de tout ce que les runs jouent sur la machine, en lecture seule hors du quai.

    python3 -m runwright.dashboard.server ~/.runwright/runwright.db --port 7800

Il lit la base (schéma de `docs/architecture.md` §7), par une connexion `mode=ro` : aucun journal d'agent,
aucun appel à GitHub ni à Orca. N'écoute que sur 127.0.0.1.

API JSON :
- `/api/overview?since=<version>` : runs vivants (chacun avec `worker`, qui le tient : `at_work.py`, et `progress`,
  jusqu'où il est allé, de 0 à 1 ou `null` : `progress.py`), escalades
  ouvertes (chacune avec `holder`, qui doit décider), agents, workflows, missions, coûts, capacité
  (les couloirs que donne le fournisseur `lanes` de l'appelant, et leur usage ; `null` sans fournisseur), `doctor`
  (le dernier rapport du doctor, tel que `doctor.json` le porte ; `null` sans lui) et `aliases` (`{owner/repo: alias}`,
  du fournisseur `aliases` de l'appelant ; `null` sans fournisseur) et `waiting` (les issues prêtes qui attendent de
  démarrer, `[{project, issue, title, url, workflow}]` d'après `waiting.json`, moins celles qui ont un run vivant ;
  `null` sans lui : la file est inconnue) ;
  `{"version", "unchanged": true}` quand la base n'a pas bougé depuis `since` ;
- `/api/runs?project=&status=&family=&workflow=&q=&page=&per_page=` : une page des runs d'un périmètre, les actifs
  d'abord (`run_list.py`) ; `status=running|needs|parked|done|failed` (`active`, gardé pour les anciens liens : running
  et needs) ;
- `/api/run/<id>` : un run (état, workflow dessiné d'avance, événements, rapports, coûts ; `issue_cost`, ce que son issue
  a coûté tous runs réunis, par rôle : `issue_cost.py` ; pour un shaping, l'aboutissement de ses drafts) ;
- `/api/missions` : les missions, leur objectif, leurs phases (préparation, navigation), leur programme et son
  avancement, leur budget, leur rapport, les décisions prises seul et `never`, ce que leur captain ne fait jamais (le
  fournisseur `charter` de l'appelant ; `null` sans lui) ;
- `/api/costs?project=` : le Box Office (les runs, le pilotage) et le quota de Claude ;
- `/api/shipyard/commands` : les commandes du director (slash et terminal), lues dans leur source par le fournisseur ;
- `/api/shipyard/workflows?project=` et `/api/shipyard/workflow?project=&layer=&name=` : les workflows d'un périmètre
  (`project=` vide : tous les projets) et l'un d'eux avec son YAML et son dessin, que rend le fournisseur `shipyard` de
  l'appelant (`{"workflows": fn(project), "workflow": fn(project, layer, name)}` ; 404 sans lui, 500 s'il échoue). Ces
  routes ne touchent pas à la base.
- `POST /api/shipyard/check` (`{project, layer, text}` : le verdict d'un texte en cours d'écriture) et
  `POST /api/shipyard/save` (`{project, layer, name, text, mode, base, confirm}` : écrit le fichier du workflow, sans
  git ni GitHub) et `POST /api/shipyard/delete` (`{project, layer, name, confirm}` : supprime ce fichier, refusé
  tant qu'un run vivant le joue ; sans `confirm: true` il ne fait que vérifier) : le fournisseur de l'appelant reçoit le corps JSON, seul argument (`{"check": fn(body), "save":
  fn(body), "delete": fn(body)}`). Mêmes garde-fous que le quai (403) ; corps qui n'est pas un objet : 400 ; route inconnue ou sans
  fournisseur : 404 ; `Refused(message, runs)` : 409 `{"error", "runs"}` ; autre panne : 500.

Il ne lit jamais les fichiers de config : l'appelant lui donne les couloirs, les alias et le charter du captain. Hors de
la base, il ne lit que le quota que `runwright statusline` note à côté d'elle (`capacity/claude.json`) et les trois
fichiers que l'appelant lui désigne pour la vue d'ensemble : le quai (`dock.json`), le rapport du doctor
(`doctor.json`) et la file des issues qui attendent (`waiting.json`). Il ne lance jamais le doctor.

Ses seules écritures, `POST /api/dock` (`{"park_gated": bool}`) et `POST /api/sail`, jouent les commandes que
l'appelant lui donne (sans elles : 404), et `POST /api/shipyard/save`, le fichier d'un workflow (ci-dessus). Elles
exigent un `Host` et un `Origin` locaux et un corps JSON (sinon 403) ; celles du quai rendent `{"lines": [...]}`, ou
`{"error"}` (409) sur un refus. La base reste lue en `mode=ro`.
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
from runwright.dashboard import box_office, issue_cost, programme, run_list
from runwright.dashboard.at_work import with_workers
from runwright.dashboard.flow import flow_of
from runwright.dashboard.progress import with_progress

ROOT = Path(__file__).resolve().parent
DEFAULT_PORT = 7800
LOCAL_HOSTS = {"127.0.0.1", "localhost"}
LIVE = ("running", "waiting", "escalated")
EVENTS_LIMIT = 2000   # les événements rendus pour un run


class NotFound(Exception):
    """Ce qui est demandé n'existe pas dans la base."""


SHIPYARD_WRITES = ("check", "save", "delete")  # les routes POST du Shipyard : les seules qui écrivent (ADR 0005)


class Refused(Exception):
    """Une commande du quai ou une écriture du Shipyard refusée ; le message, en anglais, est rendu à la page, avec
    `runs` (les runs vivants en cause, pour le Shipyard) ; la réponse du quai ne rend que `error`."""

    def __init__(self, message: str, runs: list | None = None):
        super().__init__(message)
        self.runs = runs


def serve(db_path, port=DEFAULT_PORT, dock_path=None, commands=None, lanes=None, doctor_path=None, aliases=None,
          charter=None, shipyard=None, waiting_path=None):
    """Sert le dashboard jusqu'à l'interruption."""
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
    """Le serveur prêt à servir (port 0 : un port libre) ; l'appelant lance `serve_forever`."""
    server = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
    server.db_path = str(db_path)
    server.dock_path = dock_path
    server.commands = commands or {}  # {"dock": fn(park_gated) -> lignes, "sail": fn() -> lignes}
    server.lanes = lanes  # fn() -> la config des couloirs (`capacity.view`)
    server.doctor_path = doctor_path
    server.waiting_path = waiting_path
    server.aliases = aliases  # fn() -> {owner/repo: alias}, les alias du registre
    server.charter = charter  # fn(project, orders) -> les lignes que le captain d'une mission ne franchit pas
    server.shipyard = shipyard  # {"workflows": fn(project), "workflow": fn(project, layer, name)}, les workflows lus
    return server


# --- les réponses de l'API ------------------------------------------------------------------------------------------

def overview(connection, since="", capacity=None, dock_path=None, lanes=None, doctor_path=None, aliases=None,
             charter=None, waiting_path=None):
    """Ce que la page d'ensemble affiche ; `unchanged` quand ni la base, ni le quota, ni le quai, ni les couloirs, ni le
    rapport du doctor, ni les alias, ni les charters, ni la file en attente n'ont bougé depuis `since`."""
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
    return {
        "version": version,
        "projects": _projects(connection),
        "agents": _rows(connection, "SELECT name, terminal, status, model, updated_at FROM agents ORDER BY name"),
        "live": with_progress(connection, runs),
        "waiting": None if queue is None else _not_started(queue["waiting"], runs),
        "escalations": _escalations(connection, runs),
        "workflows": _workflows(connection),
        "missions": missions(connection, charters),
        "costs": _cost_totals(connection),
        "quota": gauge,
        "capacity": None if given is None else {**given, "used": _lane_usage(connection)},
        "dock": dock,
        "doctor": doctor,
        "aliases": names,
        "plugin_version": _plugin_version(),
    }


def _not_started(rows, live_runs):
    """L'instantané est plus ancien qu'un run qui vient de partir : la ligne d'une issue au run vivant tombe (ADR 0007)."""
    started = {(run["project"], run["issue"]) for run in live_runs}
    return [row for row in rows if (row.get("project"), row.get("issue")) not in started]


def _given(provider, *asked):
    """Ce que donne un fournisseur de l'appelant ; None sans lui, ou s'il échoue : le reste de la page s'affiche."""
    try:
        return provider(*asked) if provider else None
    except Exception:
        return None


def _charters(connection, provider):
    """Par id de mission, ce que son captain ne fait jamais, d'après le fournisseur `charter`."""
    rows = _rows(connection, "SELECT id, project, orders_json FROM missions")
    return {row["id"]: _given(provider, row["project"], _json(row["orders_json"])) for row in rows}


def _lane_usage(connection):
    """Les couloirs pris : les runs vivants par projet et par famille, le shaping en direct (`interactive`) à part."""
    used = {}
    for row in connection.execute("""SELECT project, family, count(*) AS runs FROM runs
                                     WHERE status IN (?,?,?) AND coalesce(mode, '') != 'interactive'
                                     GROUP BY project, family""", LIVE):
        used.setdefault(row["project"], {})[row["family"]] = row["runs"]
    return used


def costs_report(connection, project="", capacity=None, today=None):
    """La page Costs : le Box Office des runs (du projet, ou de tous) et celui du pilotage, avec le quota.

    Le first-mate sert toute la machine : il compte dans le pilotage quel que soit le projet ; un captain, dans le sien."""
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
    """Un run : son état, ses événements, ses rapports et ses coûts."""
    row = connection.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
    if row is None:
        raise NotFound(run_id)
    events = _events(connection, run_id)
    costs = _rows(connection, f"""SELECT node, role, model, {TOKEN_SUMS}, sum(usd) AS usd, sum(responses) AS responses,
                                         max(at) AS at FROM costs WHERE run_id = ? GROUP BY node, role, model
                                  ORDER BY min(at)""", [run_id])
    run, = with_workers(connection, [dict(row)])
    state = _json(row["state_json"])
    escalation = _open_escalation(events) if row["status"] == "escalated" else None
    return {
        "run": run | {"cost_usd": _sum_usd(costs)},
        "state": state,
        "repos": _repos(state.get("context") or {}),
        "flow": flow_of(row["workflow"], row["project"]),
        "events": events,
        "reports": [_report(event) for event in events if event["kind"] == "worker_report"],
        "escalation": escalation and {**escalation, "holder": run["worker"]["holder"]},
        "costs": costs,
        "issue_cost": issue_cost.of(connection, row["project"], row["issue"]),
        "outcome": _outcome(connection, row, state),
    }


def _outcome(connection, row, state):
    """L'aboutissement d'un shaping : ses drafts, l'issue publiée de chacun et où en est sa construction ; None sinon."""
    if row["family"] != "shaping" or not programme.drafts_of(state):
        return None
    published = set(((state.get("context") or {}).get("published") or {}).values())
    building = [run for run in _building_runs(connection, "project = ?", [row["project"]]) if run["issue"] in published]
    return programme.items([{"id": row["id"], "state": state}], with_workers(connection, building))


def _repos(context):
    """Une ligne par repo du run (branche, PR, jeu en cours) ; un run à l'ancienne forme (`pr` à plat) donne une ligne sans nom."""
    if not isinstance(context.get("repos"), dict):
        return [{"name": None, "branch": context.get("branch"), "pr": context.get("pr"), "pr_url": None,
                 "in_play": False, "focus": False}] if context.get("pr") or context.get("branch") else []
    in_play, focus = context.get("in_play") or [], context.get("focus") or []
    return [{"name": name, "branch": (repo or {}).get("branch"), "pr": (repo or {}).get("pr"), "pr_url": _pr_url(repo or {}),
             "in_play": name in in_play, "focus": name in focus} for name, repo in context["repos"].items()]


def _pr_url(repo):
    """Le lien de la PR : celui gardé par le run (`pr_url`), sinon construit sur l'URL du repo (`url`), sinon rien."""
    if repo.get("pr_url"):
        return repo["pr_url"]
    base, pr = str(repo.get("url") or "").rstrip("/"), repo.get("pr")
    return f"{base}/pull/{pr}" if base and isinstance(pr, int) else None


def missions(connection, charters=None):
    """Les missions : milestone, avancement, budget, rapport du captain, décisions prises seul à revoir, et `never`, ce que
    `charters` dit que leur captain ne fait jamais."""
    rows = _rows(connection, "SELECT * FROM missions ORDER BY started_at DESC")
    return [{**_mission(connection, row), "never": (charters or {}).get(row["id"])} for row in rows]


# --- les runs et leurs événements -----------------------------------------------------------------------------------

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
    """Le rapport d'un worker, tel que son événement le porte (le corps du message ou la donnée seule)."""
    body = event["data"].get("body", event["data"])
    return {"at": event["at"], "node": event["node"], "result": body.get("result"), "summary": body.get("summary"),
            "data": body.get("data")}


def _escalations(connection, live_runs):
    """Chaque run `escalated` avec son dernier événement `escalation` (cause, nœud, tentatives, recommandation,
    destinataire) et qui tient la décision."""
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
    """Un workflow par nom trouvé dans les runs : aucun nom écrit en dur."""
    return _rows(connection, """SELECT workflow AS name, max(family) AS family, count(*) AS runs,
                                       sum(status IN ('running','waiting','escalated')) AS live,
                                       sum(status = 'escalated') AS escalated, max(started_at) AS last_at
                                FROM runs GROUP BY workflow ORDER BY workflow""")


def _plugin_version():
    """La version du plugin qui sert le dashboard (`.claude-plugin/plugin.json`) ; None si on ne la lit pas."""
    try:
        return json.loads((ROOT.parent.parent / ".claude-plugin" / "plugin.json").read_text())["version"]
    except (OSError, ValueError, KeyError):
        return None


def _projects(connection):
    rows = connection.execute("SELECT project FROM runs UNION SELECT project FROM missions ORDER BY 1")
    return [r[0] for r in rows if r[0]]


# --- les missions ---------------------------------------------------------------------------------------------------

def _mission(connection, row):
    """Une mission : sa préparation (les runs de shaping), sa navigation (les runs building) et le programme qui en sort."""
    keys = [row["id"], row["milestone"]]
    orders = _json(row["orders_json"])
    shaping = _preparation(connection, row, keys)
    building = with_workers(connection, _building_runs(connection, "mission IN (?, ?)", keys))
    planned = programme.items(shaping, building, _json(row.get("issues_json")) or [])
    shaping = [{key: value for key, value in run.items() if key != "state"} for run in shaping]
    return {
        **{key: value for key, value in row.items() if key not in ("orders_json", "issues_json")},
        "orders": orders,
        "objective": orders.get("objective") if isinstance(orders, dict) else None,
        "runs": sorted(shaping + building, key=lambda run: run["started_at"] or ""),
        "phases": {"shaping": shaping, "building": building},
        "programme": planned,
        "progress": programme.progress(planned),
        "decided_alone": _decided_alone(connection, keys),
    }


def _preparation(connection, mission, keys):
    """Les runs de shaping de la mission : rattachés à elle, ou (lancés hors d'elle) dont les drafts visent son milestone."""
    rows = connection.execute(f"""SELECT {RUN_COLUMNS}, mission, state_json FROM runs
                                  WHERE family = 'shaping' AND project = ? ORDER BY started_at""", [mission["project"]])
    runs = []
    for row in rows:
        state = _json(row["state_json"])
        drafts = programme.drafts_of(state)
        if row["mission"] in keys or any(draft.get("milestone") == mission["milestone"] for draft in drafts):
            runs.append({**{key: row[key] for key in row.keys() if key not in ("state_json", "mission")},
                         "drafts": len(drafts), "state": state})
    return runs


def _building_runs(connection, where, values):
    return _rows(connection, f"""SELECT {RUN_COLUMNS}, project, owner, state_json FROM runs
                                 WHERE family != 'shaping' AND {where}
                                 ORDER BY started_at, id""", values)


RUN_COLUMNS = "id, workflow, family, issue, node, status, started_at, updated_at"


def _decided_alone(connection, mission_keys):
    rows = connection.execute("""SELECT e.id, e.run_id, e.at, e.node, e.data_json FROM events e JOIN runs r ON r.id = e.run_id
                                 WHERE e.kind = 'decided_alone' AND r.mission IN (?, ?) ORDER BY e.id""", mission_keys)
    return [{"id": r["id"], "run": r["run_id"], "at": r["at"], "node": r["node"], "data": _json(r["data_json"])} for r in rows]


# --- les coûts ------------------------------------------------------------------------------------------------------

TOKEN_SUMS = ("sum(tokens_in) AS tokens_in, sum(tokens_out) AS tokens_out, sum(cache_read) AS cache_read, "
              "sum(cache_write) AS cache_write")
PERIODS = (("today", 0), ("week", 6), ("month", 29))  # le jour même, 7 jours, 30 jours (jours UTC des réponses)
PILOTING = "pilotage"  # first-mate et captains : ce que coûte l'orchestration, hors de tout run


def _cost_totals(connection):
    """Les coûts connus seulement : « N of M priced » dit combien de runs ont un coût ; le pilotage est à part."""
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
    """Ce qui a été dépensé depuis `days` jours (0 : aujourd'hui), dont le pilotage."""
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


# --- la version et les petits outils --------------------------------------------------------------------------------

def _version(connection):
    """Une empreinte de ce qui est lu : elle ne change que si la base a bougé."""
    queries = ("SELECT max(id), count(*) FROM events", "SELECT max(updated_at), count(*) FROM runs",
               "SELECT max(updated_at), count(*) FROM missions", "SELECT max(updated_at), count(*) FROM agents",
               "SELECT max(id), count(*) FROM costs")
    stamps = [tuple(connection.execute(sql).fetchone()) for sql in queries]
    return _stamp(stamps)


def _stamp(value):
    return hashlib.sha1(json.dumps(value).encode()).hexdigest()[:16]


def _dock_of(path):
    """Le fichier du quai tel quel ; absent ou illisible, la machine navigue."""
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
        """Les écritures du Shipyard (`check`, `save`) : le fournisseur de l'appelant reçoit le corps JSON, seul argument."""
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
        except Exception as error:  # la page affiche la panne plutôt qu'une connexion coupée
            return self._reply_json(500, {"error": str(error)})
        self._reply_json(200, answer)

    def _is_a_local_json_post(self):
        """Ni un autre hôte, ni un formulaire d'un autre site : `Host` et `Origin` locaux, corps JSON."""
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
        except Exception as error:  # la page affiche la panne plutôt qu'une connexion coupée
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
        """Les workflows ne viennent pas de la base : le fournisseur de l'appelant les lit (ADR 0005)."""
        read = None if route in SHIPYARD_WRITES else (self.server.shipyard or {}).get(route)
        if read is None:
            return self._reply_json(404, {"error": "not found"})
        arguments = [query.get("project") or None]
        if route == "workflow":
            arguments += [query.get("layer", ""), query.get("name", "")]
        try:
            body = read(*arguments)
        except Exception as error:  # la page affiche la panne ; le reste du dashboard répond
            return self._reply_json(500, {"error": str(error)})
        if body is None:
            return self._reply_json(404, {"error": "not found"})
        self._reply_json(200, body)

    def _reply_file(self, path):
        name = "index.html" if path in ("/", "/index.html") else path.lstrip("/")
        file = (ROOT / name).resolve()
        servable = file.is_file() and (file.name == "index.html" and file.parent == ROOT or file.is_relative_to(ROOT / "vendor"))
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
    """Le quota de Claude est noté à côté de la base (`~/.runwright/capacity/claude.json`, par `runwright statusline`)."""
    return Path(db_path).parent / "capacity" / "claude.json"


def _api(connection, path, query, capacity=None, dock_path=None, lanes=None, doctor_path=None, aliases=None,
         charter=None, waiting_path=None):
    if path == "/api/overview":
        return overview(connection, query.get("since", ""), capacity, dock_path, lanes, doctor_path, aliases, charter,
                        waiting_path)
    if path == "/api/costs":
        return costs_report(connection, query.get("project", ""), capacity)
    if path == "/api/runs":
        return run_list.page(connection, query)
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
