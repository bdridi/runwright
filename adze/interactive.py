"""Le shaping interactif : les règles d'un run dont le propriétaire est la session du director (architecture §14).

Un run interactif cadre en direct avec le director dans sa session Claude. Les tours du rôle `product` ne lancent pas
de worker : leur prompt est déposé dans la boîte `session:<run>`, que `adze attach` lit.
"""

SESSION = "session:"
SESSION_ROLE = "product"  # le seul rôle joué par la session
ALWAYS_ASKED = ("ready",)  # les gates qu'un run interactif ne saute jamais


def address(run_id: str) -> str:
    return f"{SESSION}{run_id}"


def is_interactive(state) -> bool:
    return bool(state.context.get("interactive"))


def in_session(worker_id: str | None) -> bool:
    """Le « worker » d'une unité est-il la session (et non un worker Orca) ?"""
    return bool(worker_id) and worker_id.startswith(SESSION)


def plays_in_session(state, role_name: str) -> bool:
    return is_interactive(state) and role_name == SESSION_ROLE


def forced_policy(state, gate: str) -> str | None:
    """`ask` pour un gate qu'un run interactif ne saute jamais, quel que soit le mode ; sinon rien à imposer."""
    return "ask" if is_interactive(state) and gate in ALWAYS_ASKED else None


def deposit_turn(ports, state, node: str, unit: dict, prompt: str, cwd: str, sender: str) -> str:
    """Dépose le tour dans la boîte de la session et le journalise ; rend l'adresse de la session (le « worker » de l'unité)."""
    to = address(state.id)
    body = {"prompt": prompt, "unit": unit["key"], "node": node, "cwd": cwd, "role": SESSION_ROLE}
    ports.orchestrator.send(to, "turn", body, sender)
    ports.store.append(state.id, "turn_deposited", node, body)
    return to


def answer(orchestrator, worker: str, ask_id: str, text: str, sender: str) -> None:
    """Répond à la question d'un worker ; pour la session, la réponse est aussi déposée dans sa boîte (`adze attach`)."""
    orchestrator.answer_worker(worker, ask_id, text)
    if in_session(worker):
        orchestrator.send(worker, "answer", {"ask_id": ask_id, "answer": text}, sender)
