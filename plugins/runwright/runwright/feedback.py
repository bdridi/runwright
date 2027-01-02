"""What a machine sends about Runwright when its GitHub account cannot write to Runwright's repo (`runwright
feedback`): a public text in a fixed format, shown before anything is sent (docs/architecture.md §8.2.1).
"""

import hashlib
from dataclasses import dataclass

from runwright import defects, issue_block, private_details

KINDS = ("defect", "idea", "question")
CODE_LENGTH = 12


@dataclass
class Feedback:
    kind: str
    title: str
    seen: str
    expected: str
    reproduce: str = ""
    run: str | None = None
    confirm: str | None = None  # the code of the preview: what it showed, and nothing else, is sent


def send_feedback(ports, config: dict, feedback: Feedback) -> str:
    """Show the exact text that would be public on `[defects] home`; send it only when `confirm` is its code."""
    home = _home(config)
    _check(feedback)
    context = _public_context(ports, feedback.run)
    _refuse_private_details(ports, config, home, feedback, context)
    known = _open_issue_with(ports, home, context.get("signature"))
    title, body = _title(feedback), _body(feedback, context)
    code = _code(known, title, body)
    if feedback.confirm is None:
        return _preview(home, known, title, body, code)
    if feedback.confirm != code:
        raise defects.DefectRefused("this code is not the one of the text, nothing was sent. The text has changed, or "
                                    f"its target:\n\n{_preview(home, known, title, body, code)}")
    # with a signature, the first sending is already `known`: the code has changed and nothing more is sent
    if not context.get("signature") and (filed := _open_issue_saying(ports, home, title, body)):
        return f"Already filed, as #{filed.number}: {filed.url}"
    return _send(ports, home, known, title, body)


def _home(config: dict) -> str:
    home = (config.get("defects") or {}).get("home")
    if not home:
        raise defects.DefectRefused("a feedback needs [defects] home in the config: the repo of Runwright's defects")
    return home


def _check(feedback: Feedback) -> None:
    if not feedback.title.strip() or "\n" in feedback.title.strip():
        raise defects.DefectRefused("a feedback needs a title of one sentence, on one line")
    if not feedback.seen.strip() or not feedback.expected.strip():
        raise defects.DefectRefused("a feedback needs what was Seen and what was Expected")


def _public_context(ports, run_id: str | None) -> dict:
    """What of the run may be public: never its id, project, issue, escalation's context nor journal."""
    context = defects.run_context(ports, run_id)
    return {key: context[key] for key in ("version", "workflow", "node", "cause", "signature") if context.get(key)}


def _refuse_private_details(ports, config: dict, home: str, feedback: Feedback, context: dict) -> None:
    """The texts of the feedback and of its run are checked, not the fixed words of the format."""
    run_project = ports.store.load_run(feedback.run)["project"] if feedback.run else None
    names = private_details.project_names(config, home, run_project)
    texts = {"Title": feedback.title, "Seen": feedback.seen, "Expected": feedback.expected,
             "To reproduce": feedback.reproduce}
    of_the_run = {"Context (workflow)": context.get("workflow", ""), "Context (node)": context.get("node", ""),
                  "Context (cause)": context.get("cause", ""), "Signature": context.get("signature", "")}
    signature = context.get("signature", "")
    found = private_details.find(texts, names, signature)
    found_in_the_run = private_details.find(of_the_run, names, signature)
    if found or found_in_the_run:
        advice = "\nThe context and the signature come from the run: run again without --run." if found_in_the_run else ""
        raise defects.DefectRefused("private details in the text, nothing was sent:\n"
                                    + "\n".join(found + found_in_the_run) + advice)


def _title(feedback: Feedback) -> str:
    return f"[feedback] {feedback.title.strip()}"


def _body(feedback: Feedback, context: dict) -> str:
    sections = [("Kind", feedback.kind), ("Seen", feedback.seen), ("Expected", feedback.expected),
                ("To reproduce", feedback.reproduce), ("Context", _context_lines(context))]
    body = "".join(f"## {heading}\n\n{text.strip()}\n\n" for heading, text in sections if text.strip())
    signature = context.get("signature")
    return issue_block.write(body, {"signature": signature}) if signature else body.rstrip() + "\n"


def _context_lines(context: dict) -> str:
    labels = (("Runwright", "version"), ("Workflow", "workflow"), ("Node", "node"), ("Escalation cause", "cause"))
    return "\n".join(f"- {label}: {context[key]}" for label, key in labels if context.get(key))


def _open_issue_with(ports, home: str, signature: str | None):
    """The open issue that already holds the signature, whatever its labels: the lowest number; else None."""
    if not signature:
        return None
    return _lowest(issue for issue in _open_issues(ports, home)
                   if defects.block_of(issue).get("signature") == signature)


def _open_issue_saying(ports, home: str, title: str, body: str):
    """The open issue that already has this title and body: the lowest number; else None."""
    return _lowest(issue for issue in _open_issues(ports, home)
                   if (_as_written(issue.title), _as_written(issue.body)) == (_as_written(title), _as_written(body)))


def _open_issues(ports, home: str) -> list:
    try:
        return ports.code_host.open_issues(home)
    except Exception as error:  # the domain does not know the adapter's errors
        raise defects.DefectRefused(f"cannot read the issues of {home}, nothing was sent, try again later: "
                                    f"{error}") from error


def _lowest(issues):
    return min(issues, key=lambda issue: issue.number, default=None)


def _as_written(text: str) -> str:
    """The host may give a text back with other line endings or outer blanks."""
    return text.replace("\r\n", "\n").strip()


def _code(known, title: str, body: str) -> str:
    """The fingerprint of what the preview shows: the target, the title and the body."""
    shown = "\n".join((f"#{known.number}" if known else "new issue", title, body))
    return hashlib.sha256(shown.encode()).hexdigest()[:CODE_LENGTH]


def _preview(home: str, known, title: str, body: str, code: str) -> str:
    where = f"as a comment on #{known.number} of {home} ({known.url})" if known else f"as a new issue on {home}"
    return (f"Nothing was sent. This text would be public, {where}; `--confirm {code}` sends it:\n\n"
            f"{title}\n\n{body}")


def _send(ports, home: str, known, title: str, body: str) -> str:
    try:
        if known:
            link = ports.code_host.comment(home, known.number, f"{title}\n\n{body}")
            return f"Sent, as a comment on #{known.number}: {link}"
        issue = ports.code_host.create_issue(home, title, body)
    except Exception as error:  # the domain does not know the adapter's errors; the host may have written before it
        raise defects.DefectRefused(f"the sending failed, but it may have been sent: look at the issues of {home} "
                                    f"before trying again ({error})") from error
    return f"Sent, as #{issue.number}: {issue.url}"
