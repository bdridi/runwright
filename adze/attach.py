"""`adze attach <run>` : la session d'un run interactif lit sa boîte et sait quoi faire ensuite (architecture §14)."""

from adze import interactive

DEFAULT_WAIT_SECONDS = 300


def attach(ports, run_id: str, wait: bool = False, timeout: int = DEFAULT_WAIT_SECONDS) -> list[str]:
    """Affiche et acquitte le non-lu de la boîte de la session ; sans non-lu, rappelle ce que le run attend d'elle."""
    state = _interactive_state(ports, run_id)
    box = interactive.address(run_id)
    ports.orchestrator.open_box(box, f"session {run_id}")
    messages = ports.orchestrator.check(box)
    if not messages and wait and state["status"] not in ("done", "parked", "failed"):
        messages = ports.orchestrator.check(box, wait=True, timeout=timeout)
        state = _interactive_state(ports, run_id)
    if not messages:
        return _still_waiting(ports, state)
    lines = []
    for message in messages:
        lines += _describe(message, state)
        ports.orchestrator.ack(box, message.id)
    return lines


def _interactive_state(ports, run_id: str) -> dict:
    saved = ports.store.load_run(run_id)
    if saved is None:
        raise ValueError(f"unknown run {run_id!r}")
    if not saved["context"].get("interactive"):
        raise ValueError(f"run {run_id} is not interactive: launch it with `adze launch <workflow> --interactive`")
    return saved


# ---------- ce que le run attend de la session ----------

def _still_waiting(ports, state: dict) -> list[str]:
    run_id, status = state["id"], state["status"]
    if status in ("done", "parked", "failed"):
        return _finished(state)
    pending = _pending_turn(ports, state)
    if pending:
        return ["Still waiting for you (already shown once):"] + _turn_lines(pending, run_id)
    if status == "escalated":
        events = ports.store.events(run_id, "escalation")
        if events:
            return ["Still waiting for you (already shown once):"] + _escalation_lines(events[-1]["data"], state)
    return [f"Nothing for you right now: run {run_id} is {status} at node {state['node']}.",
            f"Wait for the next message with: adze attach {run_id} --wait"]


def _pending_turn(ports, state: dict) -> dict | None:
    units = (state.get("waiting") or {}).get("units", [])
    keys = [u["key"] for u in units if interactive.in_session(u["worker"]) and u["result"] is None]
    turns = [e["data"] for e in ports.store.events(state["id"], "turn_deposited") if e["data"].get("unit") in keys]
    return turns[-1] if turns else None


# ---------- une ligne de conduite par sorte de message ----------

def _describe(message, state: dict) -> list[str]:
    body, run_id = message.body, state["id"]
    if message.kind == "turn":
        return _turn_lines(body, run_id)
    if message.kind == "escalation":
        return _escalation_lines(body, state)
    if message.kind == "answer":
        return [f"Answer to your question {body.get('ask_id')}:", f"  {body.get('answer')}",
                "Next: continue your turn with it."]
    if message.kind == "fact" and body.get("fact") == "run.done":
        return _finished(state, body.get("detail") or {})
    return [f"[{message.kind}] from {message.sender}: {body}"]


def _turn_lines(turn: dict, run_id: str) -> list[str]:
    return [f"Your turn as the {turn.get('role', 'product')} (node {turn.get('node')}, unit {turn.get('unit')}).",
            f"Work in: {turn.get('cwd')}", "", turn.get("prompt", ""), "",
            "Next: load the skill, converse with the director, write the specs, then end the turn with the",
            "`adze report` command above. To consult the architect while you talk, use `adze ask --run "
            f"{run_id} --unit {turn.get('unit')} --to architect \"<question>\"`.",
            f"Then wait for the next step: adze attach {run_id} --wait"]


def _escalation_lines(body: dict, state: dict) -> list[str]:
    run_id, cause = state["id"], body.get("cause", "")
    if cause.startswith("gate."):
        return _gate_lines(run_id, cause.removeprefix("gate."), state)
    lines = [f"The run needs you (cause {cause}, node {body.get('node')}): {body.get('context')}"]
    if cause == "question":
        return lines + [f"Next: answer with `adze remedy {run_id} answer --answer \"<answer>\"`, "
                        f"then adze attach {run_id} --wait"]
    return lines + [f"Next: tell the director, then send a remedy (`adze remedy {run_id} <remedy>`: retry, "
                    "send_back --node, park...)."]


def _gate_lines(run_id: str, gate: str, state: dict) -> list[str]:
    context = state["context"]
    lines = [f"Gate {gate}: the director decides. Show them what follows, then pass on their decision.", ""]
    for node, report in (context.get("reports") or {}).items():
        lines.append(f"Report of node {node}: {report.get('result')} - {report.get('summary', '')}")
    lines += [f"Draft {d.get('key')}: {d.get('title')} ({d.get('type')}, size {d.get('size', '?')}, "
              f"blocked by {d.get('blocked_by') or 'none'}), spec {d.get('spec', '-')}"
              for d in context.get("drafts") or []]
    lines += [f"Pull request of the specs: {slot['pr_url']}" for slot in (context.get("repos") or {}).values()
              if slot.get("pr_url")]
    return lines + ["", f"Next: `adze remedy {run_id} approve`, or `adze remedy {run_id} revise --instruction "
                    f"\"<what to change>\"` (the product plays again, with you); then adze attach {run_id} --wait"]


def _finished(state: dict, detail: dict | None = None) -> list[str]:
    published = (detail or {}).get("published") or state["context"].get("published") or {}
    lines = [f"Run {state['id']} is {(detail or {}).get('status') or state['status']}."]
    lines += [f"Published: {key} -> issue #{number}" for key, number in published.items()]
    return lines + (["The first-mate starts the building of these issues (`adze next`)."] if published else [])
