"""File a defect issue (`runwright file-issue`): a Bug or a Task an agent observed, deduplicated by its signature,
written from a fixed template, put in the queue according to `[queue] file_as` (docs/architecture.md §8.2).

A defect's signature is `<cause>@<workflow>.<node>` (e.g. `repos.unknown@build.code`): the escalation cause a run
journals, or the one the agent picks for a silent defect. A closed issue that holds the same signature is a
recurrence: it is reopened, unless the fix shipped in a version newer than the one that saw the defect (then updating
the machine is enough).
"""

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

from runwright import issue_block, trust as trusting
from runwright.config import FIELD_DEFAULTS, field_names, plugin_version, project_config, queue_settings

LABEL = "runwright:defect"
SOURCE_LABEL = "filed-by:{}"  # who filed: first-mate or captain
TYPES = ("Bug", "Task")
JOURNAL_EVENTS = 12  # the last events of the run, attached to the issue
SLUG_WORDS = 6  # the start of the message, in the signature of an `action.error` or a `question`
MESSAGE_CAUSES = ("action.error", "question")
MAY_WRITE = ("write", "maintain", "admin")  # the permissions of an account that files on Runwright's repo
ASKED_BY = re.compile(r"^\S+ asks \S+: ")  # how the run opens a question: not part of what was asked


class DefectRefused(Exception):
    """A refused filing; the message is the reason, in English."""


@dataclass
class Defect:
    project: str
    type: str
    title: str
    observation: str
    recommendation: str
    run: str | None = None
    signature: str | None = None
    trust: str | None = None
    repos: list = field(default_factory=list)
    caller: str = "first-mate"


def file_issue(ports, config: dict, defect: Defect, release_text: str = "", now: datetime | None = None) -> str:
    """File the defect or attach it to the issue that already holds its signature; return a line saying what was
    done."""
    _check(defect)
    context = run_context(ports, defect.run)
    signature = defect.signature or context.get("signature")
    known = same_signature(ports, defect.project, signature) if signature else None
    if known is not None:
        return _seen_again(ports, defect, known, context, release_text)
    return _create(ports, project_config(defect.project, config), defect, signature, context, now)


def check_may_write(ports, home: str) -> None:
    """An account that cannot write to Runwright's repo files nothing there: it sends a feedback (§8.2.1)."""
    try:
        permission = ports.code_host.permission(home)
    except Exception as error:  # the domain does not know the adapter's errors
        raise DefectRefused(f"nothing was filed: cannot read what your GitHub account may do on {home}, try again "
                            f"later ({error})") from error
    if permission not in MAY_WRITE:
        raise DefectRefused(f"nothing was filed: your GitHub account cannot write to {home}; send it with "
                            f"`runwright feedback` (the skill /runwright:feedback)")


def run_context(ports, run_id: str | None) -> dict:
    """What a run says about the defect: workflow, node, version, its last escalation and signature, its last events."""
    if not run_id:
        return {"version": plugin_version()}
    state = ports.store.load_run(run_id)
    if state is None:
        raise DefectRefused(f"unknown run {run_id!r}")
    events = ports.store.events(run_id)
    started = next((e["data"] for e in events if e["kind"] == "run_started"), {})
    escalation = next((e for e in reversed(events) if e["kind"] == "escalation"), None)
    context = {"run": run_id, "workflow": state["workflow"], "node": state["node"], "project": state["project"],
               "issue": state.get("issue"), "version": started.get("version") or plugin_version(),
               "journal": [_event_line(e) for e in events[-JOURNAL_EVENTS:]]}
    if escalation:
        cause, node = escalation["data"].get("cause"), escalation["node"]
        detail = escalation["data"].get("context", "")
        context.update(cause=cause, cause_context=detail,
                       signature=signature_of(cause, state["workflow"], node, detail))
    return context


def signature_of(cause: str, workflow: str, node: str, detail: str = "") -> str:
    """`action.error` and `question` cover many cases: their signature also holds the start of the message (`detail`)."""
    if cause == "question":
        detail = ASKED_BY.sub("", detail)
    if cause in MESSAGE_CAUSES and (slug := _message_slug(detail)):
        cause = f"{cause}:{slug}"
    return f"{cause}@{workflow}.{node}"


def same_signature(ports, project: str, signature: str):
    """The defect issue that holds the signature: an open one first, else the most recent of the closed ones."""
    found = [issue for issue in ports.code_host.issues_with_label(project, LABEL)
             if block_of(issue).get("signature") == signature]
    found.sort(key=lambda issue: (issue.state == "open", issue.number), reverse=True)
    return found[0] if found else None


def fixed_in(release_text: str, number: int) -> str | None:
    """The first version whose notes cite `#<number>`: the one that holds the fix; else None."""
    versions = [version for version, body in _sections(release_text) if re.search(rf"#{number}\b", body)]
    return min(versions, key=version_key) if versions else None


def version_key(version: str) -> tuple:
    return tuple(int(part) for part in re.findall(r"\d+", version or "0"))


def _message_slug(message: str) -> str:
    """The first words of the message, without paths nor digits: they change from one run to another."""
    text = " ".join(word for word in message.lower().split() if "/" not in word)
    return "-".join(re.findall(r"[^\W\d_]+", text)[:SLUG_WORDS])


# ---------- an already known signature ----------

def _seen_again(ports, defect: Defect, known, context: dict, release_text: str) -> str:
    seen_on, fixed = context.get("version") or "", fixed_in(release_text, known.number)
    note = _seen_again_text(defect, context)
    if known.state == "open":
        ports.code_host.comment(defect.project, known.number, note)
        return f"Seen again: commented #{known.number} (same signature, still open)."
    if fixed and seen_on and version_key(seen_on) < version_key(fixed):
        ports.code_host.comment(defect.project, known.number,
                                note + f"\n\nSeen on {seen_on}; the fix shipped in {fixed}: upgrade the machine.")
        return f"Already fixed: #{known.number} shipped in {fixed}, the defect was seen on {seen_on}. Upgrade."
    ports.code_host.reopen_issue(defect.project, known.number)
    ports.code_host.comment(defect.project, known.number, "**Recurred.** " + note)
    return f"Recurred: reopened #{known.number}" + (f" (fixed in {fixed}, seen on {seen_on})." if fixed else ".")


def _seen_again_text(defect: Defect, context: dict) -> str:
    where = f" in run {context['run']} ({context['workflow']}, node {context['node']})" if context.get("run") else ""
    return f"Seen again by {defect.caller}{where}, Runwright {context.get('version') or '?'}.\n\n{defect.observation}"


# ---------- a new issue ----------

def _create(ports, config: dict, defect: Defect, signature: str | None, context: dict, now) -> str:
    level = checked_trust(config, defect.trust)
    block = {key: value for key, value in (("signature", signature), ("run", context.get("run")),
                                           ("repos", list(defect.repos))) if value}
    body = issue_block.write(_body(defect, context), block) if block else _body(defect, context)
    issue = ports.code_host.create_issue(defect.project, defect.title, body, type=defect.type)
    ports.code_host.add_label(defect.project, issue.number, LABEL)
    ports.code_host.add_label(defect.project, issue.number, SOURCE_LABEL.format(defect.caller.split(":")[0]))
    wanted = _queue_state(ports, config, defect, now)
    state, note = enqueue(ports, config, defect.project, issue.number, wanted, level)
    ports.store.append(journal_of(defect.project), "issue_filed", None,
                       {"issue": issue.number, "type": defect.type, "state": state, "by": defect.caller,
                        "signature": signature, "day": day(now)})
    return f"Filed #{issue.number} ({defect.type}, {state}){note}: {issue.url or defect.title}"


def _body(defect: Defect, context: dict) -> str:
    lines = [f"## Observation\n\n{defect.observation.strip()}", f"## Recommendation\n\n{defect.recommendation.strip()}",
             "## Context\n", f"- Filed by: {defect.caller}", f"- Runwright: {context.get('version') or '?'}"]
    if context.get("run"):
        item = f" on {context['project']}#{context['issue']}" if context.get("issue") is not None else ""
        lines.append(f"- Run: `{context['run']}` ({context['workflow']}, node `{context['node']}`){item}")
    if context.get("cause"):
        lines.append(f"- Escalation: `{context['cause']}` - {context.get('cause_context', '')}")
    if context.get("journal"):
        journal = "\n".join(context["journal"])
        lines.append(f"\n<details><summary>Journal (last events)</summary>\n\n```\n{journal}\n```\n</details>")
    return "\n".join(lines) + "\n"


def _queue_state(ports, config: dict, defect: Defect, now) -> str:
    """`[queue] file_as` of the type; beyond `[defects] daily_ready` `ready` issues filed the same day, `proposed`."""
    wanted = ((queue_settings(config).get("file_as") or {}).get(defect.type) or "proposed")
    if wanted != "ready":
        return wanted
    limit = (config.get("defects") or {}).get("daily_ready", 3)
    today = [e for e in ports.store.events(journal_of(defect.project), "issue_filed")
             if e["data"].get("day") == day(now) and e["data"].get("state") == "ready"]
    return "ready" if len(today) < limit else "proposed"


def enqueue(ports, config: dict, project: str, number: int, state: str, level: str | None) -> tuple[str, str]:
    """Trust first, status second: a `ready` issue can be launched at once. Without the requested trust, it stays
    `proposed`. Return the state set and what could not be."""
    refused = set_trust(ports, config, project, number, level)
    if refused and state == "ready":
        state = "proposed"
    return state, refused + set_state(ports, config, project, number, state)


def set_state(ports, config: dict, project: str, number: int, state: str) -> str:
    queue = queue_settings(config)
    try:
        ports.code_host.set_field(project, number, queue["field"], queue.get(state) or state)
    except Exception as error:  # the field is missing or refuses: the issue exists, the queue will say so
        return f" (cannot set {queue['field']!r}: {error})"
    return ""


def set_trust(ports, config: dict, project: str, number: int, level: str | None) -> str:
    if not level:
        return ""
    name = field_names(config)["trust"]
    try:
        if missing_custom_fields(ports, project, [name]):  # a fallback label would be read by nobody
            return f" (cannot set {name!r}: no such field)"
        ports.code_host.set_field(project, number, name, level)
    except Exception as error:  # the field is missing or refuses: the issue already exists
        return f" (cannot set {name!r}: {error})"
    return ""


def missing_custom_fields(ports, project: str, names) -> list[str]:
    """The renamed fields that do not exist: the adapter only creates those with the default names."""
    custom = [name for name in names if name not in FIELD_DEFAULTS.values()]
    if not custom:
        return []
    found = ports.code_host.issue_field_options(project)
    return [name for name in custom if name not in found]


def checked_trust(config: dict, level: str | None) -> str | None:
    """An agent never files an issue looser than the project's default level."""
    if not level:
        return None
    try:
        return trusting.not_looser_than_default(config, level)
    except ValueError as error:
        raise DefectRefused(str(error)) from error


# ---------- details ----------

def _check(defect: Defect) -> None:
    if defect.type not in TYPES:
        raise DefectRefused(f"unknown type {defect.type!r}; expected one of {', '.join(TYPES)}")
    if not defect.title.strip() or not defect.observation.strip():
        raise DefectRefused("a defect needs a title and an observation")


def block_of(issue) -> dict:
    try:
        return issue_block.read(issue.body)
    except ValueError:
        return {}


def _event_line(event: dict) -> str:
    data = event.get("data") or {}
    detail = data.get("result") or data.get("cause") or data.get("status") or data.get("action") or ""
    return f"{event.get('at', '')[:19]} {event['kind']} {event.get('node') or ''} {detail}".rstrip()


def _sections(text: str) -> list[tuple[str, str]]:
    parts = re.split(r"^## (\d+\.\d+\.\d+)\s*$", text or "", flags=re.MULTILINE)
    return list(zip(parts[1::2], parts[2::2]))


def journal_of(project: str) -> str:
    return f"defects:{project}"


def day(now: datetime | None) -> str:
    return (now or datetime.now(timezone.utc)).date().isoformat()
