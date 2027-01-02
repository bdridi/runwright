"""The rendering of a journal as text: a header, then one readable line per event (docs/architecture.md §8)."""

import json

SUMMARY_WIDTH = 120


def render(run: dict | None, journal_id: str, events: list[dict], full: bool) -> list[str]:
    """The journal's header, then its events in the given order; `full` adds their whole data."""
    lines = [_header(run, journal_id, len(events))]
    if not events:
        lines.append("  none")
    for event in events:
        lines.append(_line(event, full))
        if full:
            lines.extend(_data_block(event.get("data") or {}))
    return lines


def select(events: list[dict], node: str | None, last: int | None) -> list[dict]:
    """The events of the asked node, then the `last` most recent of them (at least 1); None does not filter."""
    kept = [event for event in events if node is None or event["node"] == node]
    return kept if last is None else kept[-last:]


def _header(run: dict | None, journal_id: str, count: int) -> str:
    if run is None:
        return f"Journal {journal_id}: {count} event(s)"
    item = f"{run['project']}#{run['issue']}" if run.get("issue") is not None else f"request in {run['project']}"
    return (f"Journal of run {journal_id}: {run['workflow']} on {item}, {run['status']} at node {run['node']}, "
            f"{count} event(s)")


def _line(event: dict, full: bool) -> str:
    summary = " ".join(_summary(event).splitlines())
    if not full:
        summary = _cut(summary)
    return f"{event['id']}  {event['at']}  {event['kind']}  {event['node'] or '-'}  {summary}"


def _cut(summary: str) -> str:
    return summary if len(summary) <= SUMMARY_WIDTH else summary[:SUMMARY_WIDTH - 1] + "…"


def _data_block(data: dict) -> list[str]:
    """One field per line; a string as it is (its following lines indented), the rest as JSON."""
    block = []
    for key, value in data.items():
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        first, *others = text.splitlines() or [""]
        block.append(f"    {key}: {first}")
        block.extend(f"      {other}" for other in others)
    return block


def _summary(event: dict) -> str:
    data = event.get("data") or {}
    summarize = _SUMMARIES.get(event["kind"], _compact)
    return summarize(data)


def _compact(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _text(data: dict, key: str) -> str:
    """The value of a field, empty if it is missing: an event's data is not a typed contract."""
    value = data.get(key)
    return "" if value is None else str(value)


def _suffix(data: dict, key: str, form: str) -> str:
    return form.format(data[key]) if data.get(key) else ""


def _run_started(data: dict) -> str:
    return f"workflow {_text(data, 'workflow')}, trust {_text(data, 'trust')}, gates {_compact(data.get('gates') or {})}"


def _node_started(data: dict) -> str:
    return f"passage {_text(data, 'passage')}"


def _worker_started(data: dict) -> str:
    return f"{_text(data, 'role')} {_text(data, 'worker')}" + _suffix(data, "repo", " on {}")


def _worker_report(data: dict) -> str:
    return f"{_text(data, 'result')}: {_text(data, 'summary')}" + _suffix(data, "repo", " [{}]")


def _escalation(data: dict) -> str:
    return (f"{_text(data, 'cause')} to {_text(data, 'to') or 'unknown'}: {_text(data, 'context')}"
            + _suffix(data, "error", " (undelivered: {})"))


def _remedy(data: dict) -> str:
    if data.get("ignored"):
        said = f"ignored: {data['ignored']}"
    else:
        detail = data.get("instruction") or data.get("answer")
        said = _text(data, "remedy") + (f" - {detail}" if detail else "")
    return said + _suffix(data, "by", " by {}")


def _fact(data: dict) -> str:
    if data.get("ignored"):
        return f"ignored {data['ignored']} from {_text(data, 'sender')}"
    said = data.get("text") or data.get("subject")
    return _text(data, "fact") + (f": {said}" if said else "")


def _run_status(data: dict) -> str:
    return _text(data, "status") + _suffix(data, "error", " - {}")


def _node_result(data: dict) -> str:
    return _text(data, "result")


def _question(data: dict) -> str:
    return f"to {_text(data, 'to')}: {_text(data, 'question')}"


def _answer(data: dict) -> str:
    return f"by {_text(data, 'by')}: {_text(data, 'answer')}"


def _decided_alone(data: dict) -> str:
    return f"{_text(data, 'remedy')}: {_text(data, 'instruction')}"


def _left_out(data: dict) -> str:
    return f"{_text(data, 'author') or 'unknown'}, {_text(data, 'reason')}: {_text(data, 'url')}"


def _escalation_delivered(data: dict) -> str:
    return f"to {_text(data, 'to')}"


def _gate(data: dict) -> str:
    return f"{_text(data, 'gate')} = {_text(data, 'policy')}"


def _gates(data: dict) -> str:
    return _compact(data.get("gates") or {})


def _action_result(data: dict) -> str:
    return f"{_text(data, 'action')} -> {_text(data, 'result')}"


def _action_done(data: dict) -> str:
    return f"{_text(data, 'key')} -> {_text(data, 'result')}"


_SUMMARIES = {
    "run_started": _run_started, "run_resumed": _run_status, "run_finished": _run_status,
    "node_started": _node_started, "node_result": _node_result,
    "worker_started": _worker_started, "worker_report": _worker_report,
    "question": _question, "answer": _answer, "remedy": _remedy, "decided_alone": _decided_alone,
    "escalation": _escalation, "escalation_delivered": _escalation_delivered,
    "gate": _gate, "gates": _gates, "action_result": _action_result, "action_done": _action_done, "fact": _fact,
    "left_out": _left_out,
}
