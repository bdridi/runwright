"""The units of a node (one per worker: per repo for `for_each`, per branch for `parallel`) and their combination."""

from runwright.messages import SUCCESS


def new_unit(run_id: str, node: str, passage: int, repo: dict | None) -> dict:
    """A unit, under its opaque and deterministic key `<run>:<node>:<pass>[:<repo>]`."""
    key = ":".join([run_id, node, str(passage)] + ([repo["name"]] if repo else []))
    return {"key": key, "node": node, "repo": repo, "result": None, "worker": None, "relay": None, "rounds": 0,
            "nudges": 0, "active_at": 0}


def combine(node, units: list[dict]) -> str | None:
    """The node's result, or None if units are still awaited (a `parallel` branch awaits them all)."""
    done = [u["result"] for u in units if u["result"] is not None]
    failed = [r for r in done if r not in SUCCESS]
    if len(done) < len(units) and not (node.kind != "parallel" and failed):
        return None
    if failed:
        return failed[0]
    return done[0] if node.kind != "parallel" and len(set(done)) == 1 else "ok"  # `for_each` keeps the common result
