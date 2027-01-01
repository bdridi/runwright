"""SQLite adapter of the eventStore port (schema: docs/architecture.md §7).

`SqliteStore(":memory:")` serves as a fake. On a file, WAL mode lets several processes (runs, monitor, dashboard)
read and write the same database.
"""

import json
import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

LIVE_STATUSES = ("running", "waiting", "escalated")
COST_COLUMNS = ("run_id", "agent", "unit", "node", "role", "model", "day", "tokens_in", "tokens_out", "cache_read",
                "cache_write", "usd", "responses", "at")

# Ordered migrations: the index + 1 is the schema version.
_MIGRATIONS = [
    """
    CREATE TABLE runs(
        id TEXT PRIMARY KEY, workflow TEXT, family TEXT, project TEXT, issue INTEGER, request TEXT,
        mission TEXT, owner TEXT, mode TEXT, node TEXT, status TEXT, state_json TEXT,
        pid INTEGER, terminal TEXT, started_at TEXT, updated_at TEXT);
    CREATE TABLE events(
        id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, at TEXT, kind TEXT, node TEXT, data_json TEXT);
    CREATE TABLE messages(id TEXT PRIMARY KEY, run_id TEXT, at TEXT);
    CREATE TABLE missions(
        id TEXT PRIMARY KEY, project TEXT, milestone TEXT, captain TEXT, status TEXT, orders_json TEXT,
        budget_usd REAL, spent_usd REAL, report TEXT, started_at TEXT, updated_at TEXT);
    CREATE TABLE costs(
        id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, node TEXT, role TEXT, model TEXT,
        tokens_in INTEGER, tokens_out INTEGER, usd REAL, at TEXT);
    CREATE TABLE agents(name TEXT PRIMARY KEY, terminal TEXT, status TEXT, model TEXT, updated_at TEXT);
    """,
    # 2: the costs read in Claude Code's logs (one line per source, model, day), and those logs.
    """
    DROP TABLE costs;
    CREATE TABLE costs(
        id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT, run_id TEXT, agent TEXT, unit TEXT, node TEXT, role TEXT,
        model TEXT, day TEXT, tokens_in INTEGER, tokens_out INTEGER, cache_read INTEGER, cache_write INTEGER,
        usd REAL, responses INTEGER, at TEXT);
    CREATE INDEX costs_run ON costs(run_id);
    CREATE INDEX costs_source ON costs(source);
    CREATE TABLE cost_sessions(path TEXT PRIMARY KEY, owner TEXT, mtime REAL);
    """,
    # 3: the issues of a mission's milestone, as GitHub gave them at the last read.
    "ALTER TABLE missions ADD COLUMN issues_json TEXT",
    # 4: the title of a run's issue, read at its launch, which the dashboard displays.
    "ALTER TABLE runs ADD COLUMN title TEXT",
    # 5: the text of each version of an instruction file, filed once under its hash (ADR 0002).
    "CREATE TABLE instruction_texts(hash TEXT PRIMARY KEY, content TEXT)",
    # 6: a mission is a Mission issue (ADR 0008): its number and its title, which names it.
    "ALTER TABLE missions ADD COLUMN issue INTEGER; ALTER TABLE missions ADD COLUMN title TEXT",
    # 7: each time the machine slept, as the monitor saw it: no duration counts that time.
    "CREATE TABLE sleeps(id INTEGER PRIMARY KEY AUTOINCREMENT, started_at TEXT, ended_at TEXT)",
]


def default_path() -> str:
    """The database file: `RUNWRIGHT_DB`, else `~/.runwright/runwright.db` (the folder is created)."""
    path = _location()
    path.parent.mkdir(parents=True, exist_ok=True)
    return str(path)


def existing_path() -> str:
    """The database file if it exists, else an in-memory database: for who reads without creating anything on the
    machine."""
    path = _location()
    return str(path) if path.is_file() else ":memory:"


def _location() -> Path:
    from_env = os.environ.get("RUNWRIGHT_DB")
    return Path(from_env) if from_env else Path.home() / ".runwright" / "runwright.db"


class SqliteStore:
    def __init__(self, path: str):
        self._db = sqlite3.connect(path, timeout=30, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        if path != ":memory:":
            self._db.execute("PRAGMA journal_mode=WAL")
        self._migrate()

    def close(self) -> None:
        self._db.close()

    # ---------- runs ----------

    def save_run(self, state: dict) -> None:
        """Write a run's state: columns readable by the dashboard and the full `state_json`."""
        now = _now()
        self._db.execute(
            """
            INSERT INTO runs(id, workflow, family, project, issue, request, mission, owner, mode,
                             node, status, state_json, started_at, updated_at, title)
            VALUES (:id, :workflow, :family, :project, :issue, :request, :mission, :owner, :mode,
                    :node, :status, :state_json, :now, :now, :title)
            ON CONFLICT(id) DO UPDATE SET
                workflow=:workflow, family=:family, project=:project, issue=:issue, request=:request,
                mission=:mission, owner=:owner, mode=:mode, node=:node, status=:status,
                state_json=:state_json, updated_at=:now, title=:title
            """,
            {**_run_columns(state), "state_json": json.dumps(state), "now": now},
        )

    def load_run(self, run_id: str) -> dict | None:
        row = self._db.execute("SELECT state_json FROM runs WHERE id = ?", (run_id,)).fetchone()
        return _state(row["state_json"]) if row else None

    def runs(self, project: str | None = None, live_only: bool = False) -> list[dict]:
        conditions, params = [], []
        if project is not None:
            conditions.append("project = ?")
            params.append(project)
        if live_only:
            conditions.append(f"status IN ({_placeholders(LIVE_STATUSES)})")
            params.extend(LIVE_STATUSES)
        where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        rows = self._db.execute(
            f"SELECT state_json, pid, terminal FROM runs {where} ORDER BY started_at, id", params)
        return [_with_process(row) for row in rows]

    def first_run_at(self) -> str | None:
        """The start instant of the very first run (ISO), None if the database has none."""
        return self._db.execute("SELECT min(started_at) FROM runs").fetchone()[0]

    def live_run_for_issue(self, project: str, issue: int) -> dict | None:
        row = self._db.execute(
            f"""
            SELECT state_json FROM runs
            WHERE project = ? AND issue = ? AND status IN ({_placeholders(LIVE_STATUSES)})
            ORDER BY started_at DESC LIMIT 1
            """,
            (project, issue, *LIVE_STATUSES),
        ).fetchone()
        return _state(row["state_json"]) if row else None

    def set_run_process(self, run_id: str, pid: int | None, terminal: str | None) -> None:
        self._db.execute(
            "UPDATE runs SET pid = ?, terminal = ?, updated_at = ? WHERE id = ?",
            (pid, terminal, _now(), run_id),
        )

    # ---------- journal ----------

    def append(self, run_id: str, kind: str, node: str | None, data: dict) -> None:
        self._db.execute(
            "INSERT INTO events(run_id, at, kind, node, data_json) VALUES (?, ?, ?, ?, ?)",
            (run_id, _now(), kind, node, json.dumps(data)),
        )

    def events(self, run_id: str | None = None, kind: str | None = None, since_id: int = 0) -> list[dict]:
        conditions, params = ["id > ?"], [since_id]
        if run_id is not None:
            conditions.append("run_id = ?")
            params.append(run_id)
        if kind is not None:
            conditions.append("kind = ?")
            params.append(kind)
        rows = self._db.execute(
            f"SELECT * FROM events WHERE {' AND '.join(conditions)} ORDER BY id", params
        )
        return [_event(row) for row in rows]

    def action_done(self, key: str) -> dict | None:
        """The noted result of the last `action_done` of this key, else None."""
        rows = self._db.execute(
            "SELECT data_json FROM events WHERE kind = 'action_done' ORDER BY id DESC"
        )
        for row in rows:
            data = json.loads(row["data_json"])
            if data.get("key") == key:
                return data
        return None

    # ---------- message deduplication ----------

    def seen(self, message_id: str) -> bool:
        row = self._db.execute("SELECT 1 FROM messages WHERE id = ?", (message_id,)).fetchone()
        return row is not None

    def record_message(self, message_id: str, run_id: str | None) -> None:
        self._db.execute(
            "INSERT OR IGNORE INTO messages(id, run_id, at) VALUES (?, ?, ?)", (message_id, run_id, _now())
        )

    # ---------- missions ----------

    def save_mission(self, mission: dict) -> None:
        now = _now()
        self._db.execute(
            """
            INSERT INTO missions(id, project, milestone, issue, title, captain, status, orders_json,
                                 budget_usd, spent_usd, report, issues_json, started_at, updated_at)
            VALUES (:id, :project, :milestone, :issue, :title, :captain, :status, :orders_json,
                    :budget_usd, :spent_usd, :report, :issues_json, :now, :now)
            ON CONFLICT(id) DO UPDATE SET
                project=:project, milestone=:milestone, issue=:issue, title=:title, captain=:captain, status=:status,
                orders_json=:orders_json, budget_usd=:budget_usd, spent_usd=:spent_usd,
                report=:report, issues_json=:issues_json, updated_at=:now
            """,
            {
                "id": mission["id"],
                "project": mission.get("project"),
                "milestone": mission.get("milestone"),
                "issue": mission.get("issue"),
                "title": mission.get("title"),
                "captain": mission.get("captain"),
                "status": mission.get("status"),
                "orders_json": json.dumps(mission.get("orders", [])),
                "budget_usd": mission.get("budget_usd"),
                "spent_usd": mission.get("spent_usd", 0.0),
                "report": mission.get("report"),
                "issues_json": json.dumps(mission.get("issues", [])),
                "now": now,
            },
        )

    def mission(self, mission_id: str) -> dict | None:
        row = self._db.execute("SELECT * FROM missions WHERE id = ?", (mission_id,)).fetchone()
        return _mission(row) if row else None

    def active_mission(self, project: str) -> dict | None:
        """The most recent mission of the project whose status is `active`."""
        row = self._db.execute(
            "SELECT * FROM missions WHERE project = ? AND status = 'active' ORDER BY started_at DESC, rowid DESC LIMIT 1",
            (project,),
        ).fetchone()
        return _mission(row) if row else None

    def missions(self) -> list[dict]:
        rows = self._db.execute("SELECT * FROM missions ORDER BY started_at, rowid")
        return [_mission(row) for row in rows]

    # ---------- agents ----------

    def save_agent(self, name: str, terminal: str, status: str, model: str = "") -> None:
        self._db.execute(
            """
            INSERT INTO agents(name, terminal, status, model, updated_at) VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(name) DO UPDATE SET
                terminal=excluded.terminal, status=excluded.status, model=excluded.model,
                updated_at=excluded.updated_at
            """,
            (name, terminal, status, model, _now()),
        )

    def delete_agent(self, name: str) -> None:
        self._db.execute("DELETE FROM agents WHERE name = ?", (name,))

    def agents(self) -> list[dict]:
        rows = self._db.execute("SELECT * FROM agents ORDER BY name")
        return [dict(row) for row in rows]

    # ---------- costs ----------

    def replace_costs(self, source: str, rows: list[dict]) -> None:
        """Replace, in one block, the cost lines of a source (a session log)."""
        with self._db:
            self._db.execute("BEGIN")
            self._db.execute("DELETE FROM costs WHERE source = ?", (source,))
            self._db.executemany(
                f"INSERT INTO costs(source, {', '.join(COST_COLUMNS)}) "
                f"VALUES (:source, {', '.join(':' + column for column in COST_COLUMNS)})",
                [{column: row.get(column) for column in COST_COLUMNS} | {"source": source} for row in rows],
            )

    def costs(self, run_id: str | None = None) -> list[dict]:
        where, params = ("WHERE run_id = ?", (run_id,)) if run_id is not None else ("", ())
        rows = self._db.execute(f"SELECT * FROM costs {where} ORDER BY id", params)
        return [dict(row) for row in rows]

    def unpriced_costs(self) -> list[dict]:
        """The lines without a dollar: the price of their model was not known when their log was read."""
        return [dict(row) for row in self._db.execute("SELECT * FROM costs WHERE usd IS NULL ORDER BY id")]

    def mission_spent(self, mission_id: str, captain: str) -> float:
        """What a mission cost: its runs and its captain (known costs only)."""
        return self._db.execute(
            "SELECT coalesce(sum(usd), 0) FROM costs WHERE run_id IN (SELECT id FROM runs WHERE mission = ?) OR agent = ?",
            (mission_id, captain),
        ).fetchone()[0]

    def cost_session(self, path: str) -> dict | None:
        """An already seen log: its owner (`run:<id>`, an agent address, `shaping`, or empty) and its instant."""
        row = self._db.execute("SELECT * FROM cost_sessions WHERE path = ?", (path,)).fetchone()
        return dict(row) if row else None

    def save_cost_session(self, path: str, owner: str, mtime: float) -> None:
        self._db.execute(
            "INSERT INTO cost_sessions(path, owner, mtime) VALUES (?, ?, ?) "
            "ON CONFLICT(path) DO UPDATE SET owner = excluded.owner, mtime = excluded.mtime",
            (path, owner, mtime),
        )

    # ---------- instruction texts ----------

    def keep_instruction_text(self, digest: str, content: str) -> None:
        self._db.execute("INSERT OR IGNORE INTO instruction_texts(hash, content) VALUES (?, ?)", (digest, content))

    def instruction_text(self, digest: str) -> str | None:
        row = self._db.execute("SELECT content FROM instruction_texts WHERE hash = ?", (digest,)).fetchone()
        return row["content"] if row else None

    # ---------- sleeps of the machine ----------

    def record_sleep(self, started_at: datetime, ended_at: datetime) -> None:
        self._db.execute("INSERT INTO sleeps(started_at, ended_at) VALUES (?, ?)",
                         (_instant(started_at), _instant(ended_at)))

    def sleeps(self) -> list[dict]:
        rows = self._db.execute("SELECT started_at, ended_at FROM sleeps ORDER BY started_at")
        return [dict(row) for row in rows]

    # ---------- migrations ----------

    def _migrate(self) -> None:
        """Apply the missing migrations, each in a transaction."""
        self._db.execute("CREATE TABLE IF NOT EXISTS schema_version(version INTEGER)")
        current = self._schema_version()
        for version, script in enumerate(_MIGRATIONS, start=1):
            if version > current:
                self._apply_migration(version, script)

    def _schema_version(self) -> int:
        row = self._db.execute("SELECT MAX(version) AS version FROM schema_version").fetchone()
        return row["version"] or 0

    def _apply_migration(self, version: int, script: str) -> None:
        self._db.execute("BEGIN IMMEDIATE")
        try:
            # Another connection may have migrated in the meantime.
            if version > self._schema_version():
                for statement in script.split(";"):
                    if statement.strip():
                        self._db.execute(statement)
                self._db.execute("INSERT INTO schema_version(version) VALUES (?)", (version,))
            self._db.execute("COMMIT")
        except Exception:
            self._db.execute("ROLLBACK")
            raise


def _now() -> str:
    return _instant(datetime.now(UTC))


def _instant(moment: datetime) -> str:
    """A UTC instant, as the database writes it."""
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _placeholders(values: tuple) -> str:
    return ", ".join("?" for _ in values)


def _run_columns(state: dict) -> dict:
    columns = ("id", "workflow", "family", "project", "issue", "request", "mission", "owner", "node", "status")
    return {**{name: state.get(name) for name in columns}, "mode": state.get("trust"),  # the `mode` column: the trust
            "title": (state.get("context") or {}).get("title")}


def _event(row: sqlite3.Row) -> dict:
    event = dict(row)
    event["data"] = json.loads(event.pop("data_json") or "{}")
    return event


def _mission(row: sqlite3.Row) -> dict:
    mission = dict(row)
    mission["orders"] = json.loads(mission.pop("orders_json") or "[]")
    mission["issues"] = json.loads(mission.pop("issues_json") or "[]")
    return mission


def _with_process(row) -> dict:
    """A run's state, with the pid and terminal of its process (columns outside `state_json`) for the monitor."""
    process = {key: row[key] for key in ("pid", "terminal") if row[key] is not None}
    return {**_state(row["state_json"]), **process}


LEGACY_MODES = {"autopilot": "full", "assisted": "supervised"}


def _state(state_json: str) -> dict:
    """A run's state; that of a run from before 0.8.0 (`mode`) is read again with its trust level (`trust`)."""
    state = json.loads(state_json)
    if "mode" in state:
        mode = state.pop("mode")
        state.setdefault("trust", LEGACY_MODES.get(mode, mode))
        state.setdefault("gates", {"*": "ask" if mode == "assisted" else "skip"})  # the rule of the old mode
    return state
