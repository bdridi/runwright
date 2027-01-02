"""What a machine sends about Runwright when its GitHub account cannot write to Runwright's repo (`runwright
feedback`): a public text in a fixed format, shown before anything is sent (docs/architecture.md §8.2.1).
"""

from dataclasses import dataclass

from runwright import defects, issue_block, private_details

KINDS = ("defect", "idea", "question")


@dataclass
class Feedback:
    kind: str
    title: str
    seen: str
    expected: str
    reproduce: str = ""
    run: str | None = None


def send_feedback(ports, config: dict, feedback: Feedback) -> str:
    """Show the exact text that would be public on `[defects] home`; send nothing."""
    home = _home(config)
    _check(feedback)
    context = _public_context(ports, feedback.run)
    _refuse_private_details(ports, config, home, feedback, context)
    return _preview(home, _title(feedback), _body(feedback, context))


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


def _preview(home: str, title: str, body: str) -> str:
    return (f"Nothing was sent. This text would be public, as a new issue on {home}:\n\n"
            f"{title}\n\n{body}")
