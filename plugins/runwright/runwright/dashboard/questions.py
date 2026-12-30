"""The questions of a run, counted per step and per one asked, for the bubbles of its journey.

Nothing is recorded for that: they are read from the run's events, all of them (a page only receives the first ones).
The connection is the server's (read-only, named rows).
"""

import json
import sqlite3

from runwright.dashboard.at_work import holder_of

LIVE = ("running", "waiting", "escalated")


def questions_of(connection: sqlite3.Connection, run: dict) -> list[dict]:
    """One row per step and per one asked, in the order first asked: `{"node", "to", "count", "waits"}`. `to` is a role,
    or who held a question to the owner (`director`, `first-mate`, `captain`); `waits` says that one of those questions
    still waits for its answer in the step being played."""
    events = _events(connection, run["id"])
    answers = {event["data"].get("ask_id"): event for event in events if event["kind"] == "answer"}
    starts = {event["node"]: event["id"] for event in events if event["kind"] == "node_started"}
    rows = {}
    for ask_id, (first, last) in _asked(events).items():
        node, to = first["node"], first["data"].get("to")
        if to == "owner":
            to = _holder(run, events, first, answers.get(ask_id))
        row = rows.setdefault((node, to), {"node": node, "to": to, "count": 0, "waits": False})
        row["count"] += 1
        if ask_id not in answers and _in_the_current_pass(run, node, last, starts):
            row["waits"] = True
    return list(rows.values())


def _asked(events: list[dict]) -> dict:
    """Each question once, whatever the times it was sent: {its `ask_id`: (its first event, its last)}."""
    sent = {}
    for event in events:
        if event["kind"] == "question":
            ask_id = event["data"].get("ask_id")
            first, _ = sent.get(ask_id, (event, event))
            sent[ask_id] = first, event
    return sent


def _holder(run: dict, events: list[dict], question: dict, answer: dict | None) -> str:
    """Who held a question to the owner (ADR 0004): the director when their answer came back, else the one the question
    was sent to."""
    if answer and answer["data"].get("by") == "owner" and _carried_the_director_s_words(events, answer):
        return "director"
    escalation = next((event["data"] for event in events if event["id"] > question["id"]
                       and event["kind"] == "escalation" and event["data"].get("cause") == "question"), None)
    return holder_of(run, escalation)


def _carried_the_director_s_words(events: list[dict], answer: dict) -> bool:
    """Whether the remedy that brought `answer` is not marked as decided alone."""
    remedies = [event for event in events if event["kind"] == "remedy" and event["id"] < answer["id"]]
    return bool(remedies) and not remedies[-1]["data"].get("decided_alone")


def _in_the_current_pass(run: dict, node: str, question: dict, starts: dict) -> bool:
    return run["status"] in LIVE and run["node"] == node and question["id"] > starts.get(node, 0)


def _events(connection: sqlite3.Connection, run_id: str) -> list[dict]:
    rows = connection.execute("""SELECT id, kind, node, data_json FROM events WHERE run_id = ? AND kind IN
                                 ('question', 'answer', 'remedy', 'escalation', 'node_started') ORDER BY id""", (run_id,))
    return [{"id": row["id"], "kind": row["kind"], "node": row["node"], "data": json.loads(row["data_json"] or "{}")}
            for row in rows]
