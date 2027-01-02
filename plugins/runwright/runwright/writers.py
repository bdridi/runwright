"""Only the words of those who can write to the repository reach a worker: which reviews or comments are passed on, and
the journal of those left out."""

from dataclasses import dataclass


@dataclass
class LeftOut:
    text: object  # a review or an issue comment: its body is never written anywhere
    reason: str
    unreadable: bool = False  # the code host gave no answer, so it may give one later


def split(code_host, project: str, texts: list) -> tuple[list, list[LeftOut]]:
    """The texts (each with an `author` and a `url`) to pass on, and those left out. Each author is asked about once."""
    refusals = {author: _refusal(code_host, project, author) for author in {text.author for text in texts}}
    passed = [text for text in texts if refusals[text.author] is None]
    left_out = [LeftOut(text, *refusals[text.author]) for text in texts if refusals[text.author] is not None]
    return passed, left_out


def journal(store, run_id: str, node: str | None, left_out: list[LeftOut]) -> None:
    """Write in the run's journal who was left out and why, once per text and reason."""
    noted = [event["data"] for event in store.events(run_id, "left_out")]
    for one in left_out:
        data = {"author": one.text.author, "url": one.text.url, "reason": one.reason}
        if data not in noted:
            store.append(run_id, "left_out", node, data)


def _refusal(code_host, project: str, author: str) -> tuple[str, bool] | None:
    """Why the author is not heard, and whether the answer was unreadable; None when they can write."""
    if not author:
        return "unknown author", False
    try:
        allowed = code_host.can_write(project, author)
    except Exception as error:  # never let through by default, whatever the failure
        return f"permission unreadable: {error}", True
    return None if allowed else ("no write permission", False)
