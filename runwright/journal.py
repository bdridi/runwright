"""Le rendu d'un journal en texte : un en-tête, puis une ligne lisible par événement (docs/architecture.md §8)."""

import json


def render(run: dict | None, journal_id: str, events: list[dict]) -> list[str]:
    """L'en-tête du journal, puis ses événements dans l'ordre donné."""
    return [_header(run, journal_id, len(events))] + [_line(event) for event in events]


def _header(run: dict | None, journal_id: str, count: int) -> str:
    item = f"{run['project']}#{run['issue']}" if run.get("issue") is not None else f"request in {run['project']}"
    return (f"Journal of run {journal_id}: {run['workflow']} on {item}, {run['status']} at node {run['node']}, "
            f"{count} event(s)")


def _line(event: dict) -> str:
    return f"{event['id']}  {event['at']}  {event['kind']}  {event['node'] or '-'}  {_summary(event)}"


def _summary(event: dict) -> str:
    data = event.get("data") or {}
    summarize = _SUMMARIES.get(event["kind"], _compact)
    return summarize(data)


def _compact(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _text(data: dict, key: str) -> str:
    """La valeur d'un champ, vide s'il manque : la donnée d'un événement n'est pas un contrat typé."""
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


_SUMMARIES = {"run_started": _run_started, "node_started": _node_started, "worker_started": _worker_started,
              "worker_report": _worker_report}
