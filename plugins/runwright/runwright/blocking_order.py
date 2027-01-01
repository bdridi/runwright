"""The order of the issues waiting to start, following what blocks them.

First the issues that can start, each followed at once by what it blocks, down the chain; then the chains held by an
issue that is not among them; last the issues that block each other in a circle. The order received decides between
two issues, and none is ever left out.
"""


def in_blocking_order(rows: list[dict]) -> list[dict]:
    """`rows` of one project, `{issue, blockers: [{issue}]}`, in the order of the queue."""
    blockers = _blockers_among(rows)
    blocked = _blocked_by_each(rows, blockers)
    placed: dict[int, dict] = {}

    def place(row) -> None:
        """The row then what it blocks, once every blocker it has here is placed."""
        if row["issue"] not in placed and blockers[row["issue"]] <= placed.keys():
            placed[row["issue"]] = row
            for follower in blocked[row["issue"]]:
                place(follower)

    for root in _startable_first(row for row in rows if not blockers[row["issue"]]):
        place(root)
    circle = [row for row in rows if _blocks_itself(row["issue"], blocked)]
    placed.update((row["issue"], row) for row in circle)
    for row in circle:
        for follower in blocked[row["issue"]]:
            place(follower)
    return list(placed.values())


def _blockers_among(rows: list[dict]) -> dict[int, set[int]]:
    """Per issue, those of its blockers that are themselves among the rows."""
    listed = {row["issue"] for row in rows}
    return {row["issue"]: {blocker["issue"] for blocker in row["blockers"]} & listed for row in rows}


def _blocked_by_each(rows: list[dict], blockers: dict[int, set[int]]) -> dict[int, list[dict]]:
    return {row["issue"]: [other for other in rows if row["issue"] in blockers[other["issue"]]] for row in rows}


def _startable_first(roots) -> list[dict]:
    """A root with a blocker is held from outside the rows."""
    return sorted(roots, key=lambda row: bool(row["blockers"]))


def _blocks_itself(number: int, blocked: dict[int, list[dict]]) -> bool:
    seen, to_visit = set(), [number]
    while to_visit:
        for follower in blocked[to_visit.pop()]:
            if follower["issue"] == number:
                return True
            if follower["issue"] not in seen:
                seen.add(follower["issue"])
                to_visit.append(follower["issue"])
    return False
