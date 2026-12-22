"""SQLite adapter of the mail port: `~/.runwright/mail.db` (schema: docs/architecture.md §7.2, ADR 0010).

One short connection per call: the dashboard writes from several threads, and each process of the machine (runs,
monitor, agents, workers) reads and writes the same file. A read never creates the file: without it, the mail is empty.
"""

import json
import math
import sqlite3
import time
import uuid
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path

from runwright.messages import Message

POLL_SECONDS = 1  # SQLite tells no other process that a row was written: whoever waits reads again
LOCK_TIMEOUT = 30  # seconds a call waits for the lock another process holds

_SCHEMA = """
BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS messages(
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT NOT NULL UNIQUE,
    recipient TEXT NOT NULL,
    sender TEXT NOT NULL, kind TEXT NOT NULL, body_json TEXT NOT NULL,
    at TEXT NOT NULL,
    acked_at TEXT);
CREATE INDEX IF NOT EXISTS messages_unread ON messages(recipient, seq) WHERE acked_at IS NULL;
CREATE TABLE IF NOT EXISTS questions(
    ask_id TEXT PRIMARY KEY,
    run TEXT NOT NULL,
    unit TEXT NOT NULL,
    addressee TEXT NOT NULL,
    question TEXT NOT NULL, asked_at TEXT NOT NULL,
    answer TEXT, answered_at TEXT,
    delivered_at TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS questions_open ON questions(run, unit, addressee, question)
    WHERE delivered_at IS NULL;
PRAGMA user_version = 1;
COMMIT;
"""

_UNREAD_QUESTION = "kind = 'question' AND acked_at IS NULL AND json_extract(body_json, '$.ask_id') = ?"


class SqliteMail:
    def __init__(self, path, clock=time.monotonic, sleep=time.sleep, ask_timeout: float = 0):
        self._path = Path(path)
        self._clock, self._sleep = clock, sleep
        self._ask_timeout = ask_timeout  # seconds one `ask` waits before it returns None; 0: no limit

    def send(self, to, kind, body, sender):
        with self._writing() as db:
            return _insert_message(db, to, kind, body, sender)

    def check(self, address, wait=False, timeout=0):
        if not wait:
            return self._unread(address)
        return self._poll(lambda: self._unread(address) or None, timeout) or []

    def has_unread(self, address):
        return bool(self._unread(address))

    def ack(self, address, message_id):
        self._change("UPDATE messages SET acked_at = ? WHERE id = ? AND recipient = ? AND acked_at IS NULL",
                     _now(), message_id, address)

    def ask(self, run, body, sender):
        ask_id = self._file_question(run, body, sender)
        answer = self._poll(lambda: self._answer_of(ask_id), self._ask_timeout)
        if answer is not None:
            self._change("UPDATE questions SET delivered_at = ? WHERE ask_id = ?", _now(), ask_id)
        return answer

    def answer(self, ask_id, answer):
        self._change("UPDATE questions SET answer = ?, answered_at = ? WHERE ask_id = ? AND answer IS NULL",
                     answer, _now(), ask_id)
        # sent again meanwhile, it would be taken for a new question
        self._change(f"UPDATE messages SET acked_at = ? WHERE {_UNREAD_QUESTION}", _now(), ask_id)

    def close_box(self, address):
        self._change("DELETE FROM messages WHERE recipient = ?", address)

    # ---------- the details ----------

    def _file_question(self, run: str, body: dict, sender: str) -> str:
        """File the question, or join the same one still open; return its ask_id. The run gets it in a message, and gets
        it again when it read the last one without answering: it may have dropped the question since."""
        key = (run, body.get("unit") or "", body["to"], body["question"])
        with self._writing() as db:
            db.execute("INSERT OR IGNORE INTO questions(ask_id, run, unit, addressee, question, asked_at) "
                       "VALUES (?, ?, ?, ?, ?, ?)", (body["ask_id"], *key, _now()))
            ask_id, answer = db.execute("SELECT ask_id, answer FROM questions WHERE run = ? AND unit = ? "
                                        "AND addressee = ? AND question = ? AND delivered_at IS NULL", key).fetchone()
            unread = db.execute(f"SELECT 1 FROM messages WHERE {_UNREAD_QUESTION}", (ask_id,)).fetchone()
            if answer is None and not unread:
                _insert_message(db, run, "question", {**body, "ask_id": ask_id}, sender)
        return ask_id

    def _answer_of(self, ask_id: str) -> str | None:
        with self._reading() as db:
            return db.execute("SELECT answer FROM questions WHERE ask_id = ?", (ask_id,)).fetchone()["answer"]

    def _poll(self, read, timeout: float):
        """Read again until something comes; None once `timeout` seconds have passed (0: no deadline)."""
        deadline = self._clock() + timeout if timeout > 0 else math.inf
        while (found := read()) is None and (left := deadline - self._clock()) > 0:
            self._sleep(min(POLL_SECONDS, left))
        return found

    def _change(self, statement: str, *values) -> None:
        """Change what is already written; without a mail file there is nothing to change."""
        if self._path.is_file():
            with self._writing() as db:
                db.execute(statement, values)

    def _unread(self, address: str) -> list[Message]:
        with self._reading() as db:
            if db is None:
                return []
            rows = db.execute("SELECT * FROM messages WHERE recipient = ? AND acked_at IS NULL ORDER BY seq",
                              (address,)).fetchall()
        return [_message(row) for row in rows]

    @contextmanager
    def _reading(self):
        """A connection to read, or None when no mail was ever written."""
        if not self._path.is_file():
            yield None
            return
        with closing(self._connect()) as db:
            yield db if _has_schema(db) else None

    @contextmanager
    def _writing(self):
        """A connection in a transaction, committed at the end; the first one creates the folder, file and schema."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db:
            if not _has_schema(db):
                _switch_to_wal(db)  # before the schema: a creation cut in between is finished by the next writer
                db.executescript(_SCHEMA)
            with db:
                yield db

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self._path, timeout=LOCK_TIMEOUT)
        db.row_factory = sqlite3.Row
        return db


def _has_schema(db: sqlite3.Connection) -> bool:
    return db.execute("PRAGMA user_version").fetchone()[0] > 0


def _switch_to_wal(db: sqlite3.Connection) -> None:
    """Switch the file to WAL, which it keeps. SQLite refuses at once, whatever the connection's timeout, while another
    process is switching it too: try again until it passes."""
    deadline = time.monotonic() + LOCK_TIMEOUT
    while True:
        try:
            db.execute("PRAGMA journal_mode=WAL")
            return
        except sqlite3.OperationalError as error:
            if error.sqlite_errorcode & 0xFF != sqlite3.SQLITE_BUSY or time.monotonic() > deadline:
                raise
        time.sleep(0.01)


def _insert_message(db: sqlite3.Connection, to: str, kind: str, body: dict, sender: str) -> str:
    message_id = uuid.uuid4().hex
    db.execute("INSERT INTO messages(id, recipient, sender, kind, body_json, at) VALUES (?, ?, ?, ?, ?, ?)",
               (message_id, to, sender, kind, json.dumps(body), _now()))
    return message_id


def _message(row: sqlite3.Row) -> Message:
    return Message(row["id"], row["sender"], row["recipient"], row["kind"], json.loads(row["body_json"]), row["at"])


def _now() -> str:
    return datetime.now(UTC).isoformat()
