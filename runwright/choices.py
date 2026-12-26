"""The choices of a run: what product and the architect decided in it that the spec did not give, each with its reason
and its author (docs/architecture.md §1).

    checked(data, run, events, unit, worker) -> dict
    listed(events) -> list[dict]
    comment_body(previous, run_id, choices) -> str
    gate_reason(choices, url) -> str

Pure logic, no port. What the report of a building run declares is checked here, once, before it is sent: the author
and the words of a choice of the director come from the journal of the run, never from the report alone. The choices
of a run are listed in one comment of the issue, which holds those of every run of the issue.
"""

from runwright import trust

FIELDS = ("question", "choice", "reason", "refused", "spec", "by")
AUTHORS = ("product", "architect", "director")  # who a report may name; the journal tells when an agent answered in their place
IRREVERSIBLE = {"stored-data": "stored user data", "sent-outside": "something sent outside",
                "client-contract": "a program we cannot update"}  # the closed list of what cannot be undone
DECIDERS = {"product": "product", "architect": "the architect", "director": "the director", "first-mate": "the first-mate", "captain": "the captain"}
MARK = "<!-- runwright:choices -->"  # the first line of the comment: how it is found again
TITLE = "### Choices"


class ChoiceError(ValueError):
    """A choice that cannot be sent; the message is in English."""


def checked(data: dict, run: dict, events: list[dict], unit: str | None, worker: str | None = None) -> dict:
    """The report's data with each choice signed by its true author, and the merge held when one of them cannot be
    undone and is not the director's."""
    reporter = _role_of(worker, events)
    choices = [_signed(_well_formed(choice), run, events, unit, reporter) for choice in _tables(data["choices"])]
    signed = {**data, "choices": choices}
    if any(choice.get("irreversible") and choice["by"] != "director" for choice in choices):
        signed["gates"] = _holding_the_merge(data.get("gates"))
    return signed


# ---------- the shape of a choice ----------

def _tables(listed) -> list[dict]:
    if not isinstance(listed, list) or not all(isinstance(choice, dict) for choice in listed):
        raise ChoiceError("`choices` must be a list of tables")
    return listed


def _well_formed(choice: dict) -> dict:
    for name in FIELDS:
        _filled(choice, name)
    _known("by", choice["by"], AUTHORS)
    if "irreversible" in choice:
        _known("irreversible", choice["irreversible"], IRREVERSIBLE)
        _filled(choice, "effect")  # what is lost, sent or broken
    return choice


def _filled(choice: dict, name: str) -> None:
    value = choice.get(name)
    if not isinstance(value, str) or not value.strip():
        raise ChoiceError(f"a choice's `{name}` must be a non-empty string")


def _known(name: str, value, accepted: tuple) -> None:
    if not isinstance(value, str) or value not in accepted:  # a list or a table cannot even be looked up
        raise ChoiceError(f"a choice's `{name}` is {value!r}; accepted: {', '.join(accepted)}")


# ---------- its true author ----------

def _role_of(worker: str | None, events: list[dict]) -> str | None:
    """The role the run started this worker for; None for a worker the journal does not know."""
    return next((event["data"]["role"] for event in events
                 if event["kind"] == "worker_started" and event["data"]["worker"] == worker), None)


def _signed(choice: dict, run: dict, events: list[dict], unit: str | None, reporter: str | None) -> dict:
    if choice["by"] == "director":
        return _answered_to_the_director(choice, run, events, unit)
    if reporter and choice["by"] != reporter:
        raise ChoiceError(f"a choice's `by` is {choice['by']!r}, but you report as {reporter}: a role signs its own "
                          f"choices only")
    if choice["by"] == "product" and not trust.roles_decide(run["trust"]):
        raise ChoiceError(f"a choice's `by` is 'product', but in the trust level {run['trust']} the director decides: "
                          f"ask `--to owner`, then report the choice `by: director`")
    return choice


def _answered_to_the_director(choice: dict, run: dict, events: list[dict], unit: str | None) -> dict:
    """The choice with the words that answered its question, signed by who said them."""
    answered = _answered_questions(events, unit)
    matching = [entry for entry in answered if _flat(choice["question"]) in _flat(entry[0])]
    if not matching:
        listed = "; ".join(repr(question) for question, _, _ in answered) or "none was answered"
        raise ChoiceError(f"a choice's `question` matches no question you put to the owner: copy it from one of these: "
                          f"{listed}")
    _, answer, position = matching[-1]
    return {**choice, "choice": answer, "by": _who_answered(events[:position], run)}


def _answered_questions(events: list[dict], unit: str | None) -> list[tuple]:
    """The questions of the unit that the owner answered, in the order of the answers: (question, answer, place of
    the answer in the journal)."""
    asked = {event["data"]["ask_id"]: event["data"].get("question", "")
             for event in events if event["kind"] == "question" and event["data"].get("unit") == unit}
    return [(asked[event["data"]["ask_id"]], event["data"]["answer"], position)
            for position, event in enumerate(events)
            if event["kind"] == "answer" and event["data"].get("by") == "owner" and event["data"]["ask_id"] in asked]


def _who_answered(before: list[dict], run: dict) -> str:
    """The director, unless the remedy that carried the answer was decided alone: then the agent the question had
    reached."""
    remedy = _last(before, "remedy")
    if not remedy.get("decided_alone"):
        return "director"
    reached = _last(before, "escalation", "escalation_delivered").get("to") or run.get("owner") or ""
    return "captain" if reached.startswith("captain:") else "first-mate"


def _last(events: list[dict], *kinds: str) -> dict:
    """The data of the last event of one of these kinds, else nothing."""
    return next((event["data"] for event in reversed(events) if event["kind"] in kinds), {})


def _flat(text: str) -> str:
    return " ".join(text.split())


# ---------- the list ----------

def listed(events: list[dict]) -> list[dict]:
    """The choices the journal of a run holds, in order; an identical one once (a replay may journal it twice)."""
    found = []
    for event in events:
        if event["kind"] in ("worker_report", "answer"):
            found += [choice for choice in event["data"].get("choices", []) if choice not in found]
    return found


def is_comment(body: str) -> bool:
    return body.splitlines()[:1] == [MARK]


def comment_body(previous: str, run_id: str, choices: list[dict]) -> str:
    """The comment with the lines of this run in place of those it had, else at the end; the others are kept."""
    end = f"<!-- run:{run_id} -->"
    lines = previous.splitlines() or [MARK, TITLE, ""]
    place = next((index for index, line in enumerate(lines) if line.endswith(end)), len(lines))
    others = [line for line in lines if not line.endswith(end)]
    others[place:place] = [f"{_bullet(choice)} {end}" for choice in choices]
    return "\n".join(others)


def _bullet(choice: dict) -> str:
    question, chosen, reason, refused, spec = (_one_line(choice[name])
                                               for name in ("question", "choice", "reason", "refused", "spec"))
    bullet = (f"- **{question}** → {chosen}. Reason: {reason}. Refused: {refused}. Spec: {spec}. "
              f"Decided by {DECIDERS[choice['by']]}.")
    if "irreversible" in choice:
        bullet += f" Cannot be undone: {_effect(choice)} ({IRREVERSIBLE[choice['irreversible']]})."
    return bullet


def _effect(choice: dict) -> str:
    """What is lost, sent or broken; a choice journaled by 0.84 does not say it, its `choice` stands for it."""
    return _one_line(choice.get("effect") or choice["choice"])


def _one_line(text: str) -> str:
    """On one line, without the marks of a hidden comment: a text could break the mark that ends its line."""
    return _flat(text).replace("<!--", "&lt;!--").replace("-->", "--&gt;")


def gate_reason(choices: list[dict], url: str) -> str:
    """Why the director reads the choices before the merge, as it follows the text of the gate."""
    final = [f"{_one_line(choice['question'])} → {_one_line(choice['choice'])} "
             f"({IRREVERSIBLE[choice['irreversible']]}: {_effect(choice)})"
             for choice in choices if "irreversible" in choice and choice["by"] != "director"]
    if final:
        return f". Cannot be undone: {'; '.join(final)}. Choices: {url}"
    return f". {len(choices)} choice{'s' if len(choices) > 1 else ''} made in this run: {url}"


# ---------- the hold ----------

def _holding_the_merge(gates) -> dict:
    """The gates of the report with the merge asking, a stricter one staying; the engine ignores the unknown ones."""
    known = {gate: policy for gate, policy in gates.items() if policy in trust.POLICIES} \
        if isinstance(gates, dict) else {}
    return trust.tighten(known, {"merge": "ask"})
