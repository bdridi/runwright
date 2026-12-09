"""Le dessin d'avance d'un workflow : ses nœuds et ses transitions, lus dans le YAML, pour que la page les trace avant
même qu'ils soient joués. Lecture seule : rend None quand le workflow n'est plus trouvé ou ne se charge plus."""

from runwright import actions, config as configs, workflow as workflows


def flow_of(name: str, project: str | None) -> dict | None:
    """`{"start", "nodes": [{name, kind, target, for_each, on: [{result, next, max}]}]}` du workflow `name`."""
    folder = configs.registered_dir(project, configs.load_config(None))
    config = configs.load_config(folder)
    found = workflows.discover(folder)
    if name not in found:
        return None
    try:
        loaded = workflows.load(found[name], roles=set(config.get("roles", {})), actions=set(actions.registry(config)))
    except workflows.WorkflowError:
        return None
    return shape(loaded)


def shape(loaded: workflows.Workflow) -> dict:
    """`{"start", "nodes": [...]}` d'un workflow chargé : ce que la page de run et le Shipyard dessinent."""
    return {"start": loaded.start, "nodes": [_node(node) for node in loaded.nodes.values()]}


def _node(node) -> dict:
    return {"name": node.name, "kind": node.kind, "target": node.target, "for_each": node.for_each,
            "on": [{"result": result, "next": move.next, "max": move.max} for result, move in node.on.items()]}
