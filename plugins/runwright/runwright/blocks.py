"""The building blocks of a workflow, for the Shipyard: the actions (the plugin's, the project's), the roles of the
effective config, the `gate` and `parallel` nodes and the ends. The project's roles and actions come from the config;
only what the plugin says about its own blocks is written here."""

from runwright import actions

# (what it does, its results, where it plays): "per repo" when the workflow puts `for_each: repos` on the node, "once"
# otherwise.
BUILTIN = {
    "worktree": ("Opens the run's branch and worktree: per repo, or the home repo's alone.", ["ok"], "per repo or once"),
    "proof": ("Runs the repo's proof command in its worktree.", ["ok", "red"], "per repo"),
    "sync_base": ("Merges origin's default branch into the branch when it is behind, without pushing.",
                  ["ok", "conflict"], "per repo"),
    "push": ("Pushes the run's branch to origin.", ["ok", "red"], "per repo"),
    "open_pull_request": ("Opens the branch's pull request, or finds the open one.", ["ok"], "per repo"),
    "wait_ci": ("Waits for the pull request's CI.", ["ok", "red", "conflict", "unknown_mergeable", "no_checks"], "per repo"),
    "merge": ("Merges the pull request; brings it up to date when its base moved.",
              ["ok", "conflict", "base_modified", "red", "wait", "ci_red", "no_checks"], "per repo"),
    "publish_issues": ("Publishes the drafts of a shaping as issues.", ["ok"], "once"),
    "comment_report": ("Posts the last report on the issue.", ["ok"], "once"),
    "list_choices": ("Lists the run's choices in one comment on the issue.", ["ok"], "once"),
    "mark_verdict": ("Labels the issue with the qualify verdict.", ["ok"], "once"),
    "mark_outcome": ("Labels the issue with the spike outcome.", ["ok"], "once"),
    "comment_source": ("Posts the « Spiked in » line on the Spike's source issue.", ["ok"], "per repo"),
    "close_issue": ("Closes the run's issue.", ["ok"], "once"),
    "mark_qualified": ("Sets the issue's status to qualified; red when the field option is missing.", ["ok", "red"], "once"),
    "cleanup": ("Removes the run's worktrees; red when a worktree holds unpushed commits.", ["ok", "red"],
                "per repo or once"),
}
PROJECT_ACTION = ("A project action: runs its command in the worktree.", ["ok", "red"], "per repo or once")
KINDS = [["gate", "Waits on a decision, by the run's trust: skip, ask the director, or park.", ["approve", "revise"]],
         ["parallel", "Plays its branches (role or action nodes) at once, then follows its own on:: ok when every branch "
          "succeeds, otherwise the first failing branch's result.", ["ok", "(first failing branch's result)"]]]
ENDS = [["done", "The run ends well."],
        ["escalate", "The run stops and asks: the first-mate, the captain or the director."],
        ["park", "The run stops, to be resumed later."]]


def view(config: dict, layers: list[tuple[str, dict]]) -> dict:
    """`config`: the effective config; `layers`: its layers (plugin, machine, project), to say where a role comes
    from."""
    project = dict(layers).get("project", {})  # *All projects*: no project layer, so only the plugin's blocks
    return {"actions": [_action(name, *BUILTIN[name]) for name in actions.ACTIONS],
            "project_actions": [_project_action(name, project["actions"][name]["command"])
                                for name in sorted(actions.project_actions(project))],
            "roles": [_role(name, role, _layer_of(layers, name)) for name, role in config["roles"].items()],
            "kinds": KINDS, "ends": ENDS}


def _action(name: str, what: str, results: list, plays: str, **more) -> dict:
    return {"name": name, "what": what, "results": results, "plays": plays, "layer": "plugin", **more}


def _project_action(name: str, command: str) -> dict:
    return _action(name, *PROJECT_ACTION, command=command) | {"layer": "project"}


def _role(name: str, role: dict, layer: str) -> dict:
    return {"name": name, "skill": role.get("skill", name), "model": role.get("model", ""),
            "results": list(role.get("results", [])), "layer": layer}


def _layer_of(layers: list, role: str) -> str:
    """The last layer that writes something about the role: "project" when the project overrides it."""
    setting = [name for name, layer in layers if (layer.get("roles") or {}).get(role)]
    return setting[-1] if setting else "plugin"
