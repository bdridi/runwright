"""The drawing of a workflow ahead of time: its nodes and transitions, read in the YAML, so that the page draws them
even before they are played. Read-only: returns None when the workflow is no longer found or no longer loads."""

from runwright import actions, config as configs, workflow as workflows


def flow_of(name: str, project: str | None) -> dict | None:
    """`{"start", "nodes": [{name, kind, target, for_each, on: [{result, next, max}]}]}` of workflow `name`."""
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
    """`{"start", "nodes": [...]}` of a loaded workflow: what the run page and the Shipyard draw."""
    return {"start": loaded.start, "nodes": [_node(node) for node in loaded.nodes.values()]}


def _node(node) -> dict:
    return {"name": node.name, "kind": node.kind, "target": node.target, "for_each": node.for_each,
            "on": [{"result": result, "next": move.next, "max": move.max} for result, move in node.on.items()]}
