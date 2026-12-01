"""Les unités d'un nœud (une par worker : par repo pour `for_each`, par branche pour `parallel`) et leur combinaison."""

from runwright.messages import SUCCESS


def new_unit(run_id: str, node: str, passage: int, repo: dict | None) -> dict:
    """Une unité, sous sa clé opaque et déterministe `<run>:<nœud>:<passage>[:<dépôt>]`."""
    key = ":".join([run_id, node, str(passage)] + ([repo["name"]] if repo else []))
    return {"key": key, "node": node, "repo": repo, "result": None, "worker": None, "relay": None, "rounds": 0,
            "nudges": 0, "active_at": 0}


def combine(node, units: list[dict]) -> str | None:
    """Le résultat du nœud, ou None s'il reste des unités à attendre (une branche `parallel` les attend toutes)."""
    done = [u["result"] for u in units if u["result"] is not None]
    failed = [r for r in done if r not in SUCCESS]
    if len(done) < len(units) and not (node.kind != "parallel" and failed):
        return None
    if failed:
        return failed[0]
    return done[0] if node.kind != "parallel" and len(set(done)) == 1 else "ok"  # `for_each` garde le résultat commun
