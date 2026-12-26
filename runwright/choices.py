"""The choices of a run: what product and the architect decided in it that the spec did not give, each with its reason
and its author (docs/architecture.md §1). And its holds: a loss a reviewer or a diagnoser found, choosing nothing.

    checked(data, run, events, unit, worker) -> dict
    listed(events) -> list[dict]
    dropped(events) -> list[dict]
    journaled(events) -> list[dict]
    holds(events) -> list[dict]
    dropped_holds(events) -> list[dict]
    journaled_holds(events) -> list[dict]
    comment_body(previous, run_id, choices) -> str
    gate_reason(choices, dropped, url, holds, dropped_holds) -> str | None

Pure logic, no port. What the report of a building run declares is checked here, once, before it is sent: the author
and the words of a choice of the director come from the journal of the run, never from the report alone; a hold names
what is lost, sent or broken, signed by the role that found it. The choices
of a run are listed in one comment of the issue, which holds those of every run of the issue.
"""

from runwright import trust

FIELDS = ("question", "choice", "reason", "refused", "spec", "by")
# Who a report may name; the journal tells when an agent answered in their place.
AUTHORS = ("product", "architect", "director")
FINDERS = ("reviewer", "diagnoser")  # the roles that may find a loss
IRREVERSIBLE = {"stored-data": "stored user data", "sent-outside": "something sent outside",
                "client-contract": "a program we cannot update"}  # the closed list of what cannot be undone
CANNOT_BE_UNDONE = """A choice cannot be undone, judged by its effect, when it is one of these three, a closed list:
- `stored-data`: a value a user stored is lost or altered, and reverting the pull request does not bring it back;
- `sent-outside`: the merge itself sends something outside (a mail, a payment, a publication), the project's usual
  release aside;
- `client-contract`: a program we cannot update ourselves stops working (a mobile app already installed, a partner's
  agent).
The choice names what is lost, sent or broken (`effect`); when nothing can be named, the choice can be undone."""
DECIDERS = {"product": "product", "architect": "the architect", "director": "the director",
            "first-mate": "the first-mate", "captain": "the captain"}
MARK = "<!-- runwright:choices -->"  # the first line of the comment: how it is found again
TITLE = "### Choices"


class ChoiceError(ValueError):
    """A choice that cannot be sent; the message is in English."""


def checked(data: dict, run: dict, events: list[dict], unit: str | None, worker: str | None = None) -> dict:
    """The report's data with each choice signed by its true author and each hold checked, and the merge held when a
    role found a loss, or a choice cannot be undone and is not the director's."""
    reporter = _role_of(worker, events)
    signed = dict(data)
    if "choices" in data:
        signed["choices"] = [_signed(_well_formed(choice), run, events, unit, reporter)
                             for choice in _tables("choices", data["choices"])]
    if "holds" in data:
        signed["holds"] = [_found(hold, reporter) for hold in _tables("holds", data["holds"])]
    if signed.get("holds") or any(map(_holds, signed.get("choices", []))):
        signed["gates"] = _holding_the_merge(data.get("gates"))
    return signed


# ---------- the shape of a choice ----------

def _tables(name: str, listed) -> list[dict]:
    if not isinstance(listed, list) or not all(isinstance(entry, dict) for entry in listed):
        raise ChoiceError(f"`{name}` must be a list of tables")
    return listed


def _well_formed(choice: dict) -> dict:
    for name in FIELDS:
        _filled("choice", choice, name)
    _known("choice", "by", choice["by"], AUTHORS)
    if "irreversible" in choice:
        _known("choice", "irreversible", choice["irreversible"], IRREVERSIBLE)
        _filled("choice", choice, "effect")  # what is lost, sent or broken
    return choice


def _filled(kind: str, entry: dict, name: str) -> None:
    value = entry.get(name)
    if not isinstance(value, str) or not value.strip():
        raise ChoiceError(f"a {kind}'s `{name}` must be a non-empty string")


def _known(kind: str, name: str, value, accepted: tuple) -> None:
    if not isinstance(value, str) or value not in accepted:  # a list or a table cannot even be looked up
        raise ChoiceError(f"a {kind}'s `{name}` is {value!r}; accepted: {', '.join(accepted)}")


# ---------- its true author ----------

def _role_of(worker: str | None, events: list[dict]) -> str | None:
    """The role the run started this worker for; None for a worker the journal does not know."""
    return next((event["data"]["role"] for event in events
                 if event["kind"] == "worker_started" and event["data"]["worker"] == worker), None)


def _signed(choice: dict, run: dict, events: list[dict], unit: str | None, reporter: str | None) -> dict:
    if choice["by"] == "director":
        return _answered_to_the_director(choice, run, events, unit)
    _own_signature("choice", choice["by"], reporter)
    if choice["by"] == "product" and not trust.roles_decide(run["trust"]):
        raise ChoiceError(f"a choice's `by` is 'product', but in the trust level {run['trust']} the director decides: "
                          f"ask `--to owner`, then report the choice `by: director`")
    return choice


def _found(hold: dict, reporter: str | None) -> dict:
    _known("hold", "irreversible", hold.get("irreversible"), IRREVERSIBLE)
    _filled("hold", hold, "effect")
    _known("hold", "by", hold.get("by"), FINDERS)
    _own_signature("hold", hold["by"], reporter)
    return hold


def _own_signature(kind: str, author: str, reporter: str | None) -> None:
    if reporter and author != reporter:
        raise ChoiceError(f"a {kind}'s `by` is {author!r}, but you report as {reporter}: a role signs its own "
                          f"{kind}s only")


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
    """The choices of a run that stand, one per question, in the order the questions came up: a node's new report
    replaces the choices of its previous one, per repo; the last choice on a question wins."""
    return _one_per_question(_choices_of(_standing(events)))


def dropped(events: list[dict]) -> list[dict]:
    """The choices that held the merge and whose question holds it no more."""
    still_held = {_flat(choice["question"]) for choice in listed(events) if "irreversible" in choice}
    return [choice for choice in _one_per_question(filter(_holds, journaled(events)))
            if _flat(choice["question"]) not in still_held]


def journaled(events: list[dict]) -> list[dict]:
    """Every choice the journal of a run holds, those replaced since included."""
    return _choices_of(event for event in events if event["kind"] in ("worker_report", "answer"))


def holds(events: list[dict]) -> list[dict]:
    """The losses found that stand: those of the last report of each node in each repo."""
    return _holds_of(_standing(events))


def dropped_holds(events: list[dict]) -> list[dict]:
    """The losses that held the merge and that no report names any more."""
    standing = {_flat(hold["effect"]) for hold in holds(events)}
    return list({_flat(hold["effect"]): hold for hold in journaled_holds(events)
                 if _flat(hold["effect"]) not in standing}.values())


def journaled_holds(events: list[dict]) -> list[dict]:
    """Every hold the journal of a run holds, those replaced since included."""
    return _holds_of(event for event in events if event["kind"] in ("worker_report", "answer"))


def _standing(events: list[dict]) -> list[dict]:
    """Every answer, and the last report of each node in each repo."""
    last_reports = {_reporting(event): event for event in events if event["kind"] == "worker_report"}
    return [event for event in events
            if event["kind"] == "answer"
            or (event["kind"] == "worker_report" and last_reports[_reporting(event)] is event)]


def _reporting(report: dict) -> tuple:
    return report["node"], report["data"].get("repo")


def _choices_of(events) -> list[dict]:
    return [choice for event in events for choice in event["data"].get("choices", [])]


def _holds_of(events) -> list[dict]:
    return [hold for event in events for hold in event["data"].get("holds", [])]


def _one_per_question(choices) -> list[dict]:
    return list({_flat(choice["question"]): choice for choice in choices}.values())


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


def gate_reason(choices: list[dict], dropped: list[dict], url: str | None, holds: list[dict] = (),
                dropped_holds: list[dict] = ()) -> str | None:
    """Why the director reads before the merge, as it follows the text of the gate; None when no choice nor hold
    stands and none that held the merge was dropped. `url` is None when the issue has no comment of the choices."""
    reasons = _held_for(choices, dropped, holds, dropped_holds)
    if not reasons:
        return f". {len(choices)} choice{'s' if len(choices) > 1 else ''} made in this run: {url}" if choices else None
    if url:
        reasons.append(f"Choices: {url}")
    return "".join(f". {reason}" for reason in reasons)


def _held_for(choices: list[dict], dropped: list[dict], holds: list[dict], dropped_holds: list[dict]) -> list[str]:
    """What holds the merge, or held it."""
    reasons = []
    if held := [f"{_said(choice)} ({IRREVERSIBLE[choice['irreversible']]}: {_effect(choice)})"
                for choice in choices if _holds(choice)]:
        reasons.append(f"Cannot be undone: {'; '.join(held)}")
    reasons += [f"Found by the {hold['by']}: {_one_line(hold['effect'])} ({IRREVERSIBLE[hold['irreversible']]})"
                for hold in holds]
    if dropped:
        reasons.append(f"Held for a choice since dropped: {'; '.join(map(_said, dropped))}")
    if dropped_holds:
        lost = [f"{_one_line(hold['effect'])} (found by the {hold['by']})" for hold in dropped_holds]
        reasons.append(f"Held for a loss since dropped: {'; '.join(lost)}")
    return reasons


def _said(choice: dict) -> str:
    return f"{_one_line(choice['question'])} → {_one_line(choice['choice'])}"


# ---------- the hold ----------

def _holds(choice: dict) -> bool:
    """A choice that cannot be undone and that the director did not make holds the merge."""
    return "irreversible" in choice and choice["by"] != "director"


def _holding_the_merge(gates) -> dict:
    """The gates of the report with the merge asking, a stricter one staying; the engine ignores the unknown ones."""
    known = {gate: policy for gate, policy in gates.items() if policy in trust.POLICIES} \
        if isinstance(gates, dict) else {}
    return trust.tighten(known, {"merge": "ask"})
