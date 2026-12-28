"""`runwright trust`: a repository is trusted once, by the agent tool itself (ADR 0011, decision 7).

Each tool of the project's roles opens alone at the root of each repository it does not trust yet, in a session the
director attends to answer its question. Runwright only reads the answer.
"""

import time
from collections.abc import Iterator

from runwright import tool_trust
from runwright.config import project_name

WAIT_SECONDS = 600
POLL_SECONDS = 2


def give(ports, config: dict, sleep=time.sleep, clock=time.monotonic) -> Iterator[str]:
    """Have each tool ask its question where it must; yield what happens as it happens, for the director to follow."""
    group = project_name(config["project"], config)
    for cli, repo, folder in tool_trust.required(config):
        before = ports.sessions.trusts(cli, folder)
        if before == tool_trust.TRUSTED:
            yield f"{cli} already trusts {folder}"
            continue
        session = ports.sessions.open_terminal(f"trust {cli} {repo}", cli, folder, group, cli=cli)
        try:
            yield _where_to_answer(cli, folder, group, before)
            ended = _wait_for_the_answer(ports.sessions, session, cli, folder, sleep, clock)
        finally:
            ports.sessions.close_terminal(session)
        yield _outcome(cli, folder, ports.sessions.trusts(cli, folder), ended)


def _where_to_answer(cli: str, folder: str, group: str, status: str) -> str:
    leave = ", then leave the tool" if status == tool_trust.UNKNOWN else ""  # nothing else tells the answer was given
    return f"{cli} opens in {folder}: answer its question in your own terminal, `runwright attach {group}`{leave}"


def _wait_for_the_answer(sessions, session: str, cli: str, folder: str, sleep, clock) -> bool:
    """Wait until the tool trusts the folder or its session ends; False when neither came in time."""
    deadline = clock() + WAIT_SECONDS
    while clock() < deadline:
        if sessions.trusts(cli, folder) == tool_trust.TRUSTED or not sessions.terminal_alive(session):
            return True
        sleep(POLL_SECONDS)
    return False


def _outcome(cli: str, folder: str, status: str, ended: bool) -> str:
    if status == tool_trust.TRUSTED:
        return f"{cli} now trusts {folder}"
    known = "trust unknown" if status == tool_trust.UNKNOWN else "still untrusted"
    if not ended:
        return f"{cli} in {folder}: {known} after {WAIT_SECONDS // 60} minutes: the session was closed, run it again"
    if status == tool_trust.UNKNOWN:
        return f"{cli} in {folder}: closed, trust unknown"
    return f"{cli} in {folder}: still untrusted, its session ended: run it again"
