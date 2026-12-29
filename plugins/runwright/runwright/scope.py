"""Which repos a run plays: the set in play, the focus, the home repo, the state slot of each repo.

No port: the engine and the actions share it. Pure logic, except that two folders are compared once their links are
resolved on disk. A repo is an entry of `config["repos"]`
(`name`, `path`, and optionally `role = "home"`, `proof`, `project`, `url`). A repo's state lives in
`context["repos"][<name>]`: `branch`, `worktree`, `pr`, `pr_url`.
"""

import os
from pathlib import Path

from runwright.messages import SUCCESS


class ScopeError(ValueError):
    """The repos of an issue are unknown or ambiguous; the message is in English."""


def code_repos(repos: list[dict]) -> list[dict]:
    """The repos where we code: all but the home repo (unless the issue names it); a lone home (a monorepo) codes."""
    return [repo for repo in repos if repo.get("role") != "home"] or list(repos)


def home_repo(repos: list[dict]) -> dict:
    """The working folder of the shaping and the plan: the home repo, else the first."""
    return next((repo for repo in repos if repo.get("role") == "home"), repos[0])


def repos_for_run(repos: list[dict], context: dict) -> list[dict]:
    """The config's repos under the names the run knows. A run launched when the only repo bore the name of its folder
    (before #36) keeps that key until it ends: its slots and its repos in play are filed under it."""
    if len(repos) != 1:
        return repos
    folder = Path(repos[0]["path"]).resolve().name
    known = {*(context.get("repos") or {}), *(context.get("in_play") or [])}
    return [{**repos[0], "name": folder}] if known == {folder} else repos


def resolve_in_play(repos: list[dict], named: list[str] | None, reported: list[str] | None = None,
                    family: str | None = None) -> list[str]:
    """The run's repos, in the config's order.

    Shaping: the home repo only (else the first), the issue changes nothing. Building: the architect's report,
    else the issue's block, else the only code repo.
    """
    if family == "shaping":
        return [home_repo(repos)["name"]]
    wanted = reported or named
    if wanted:
        return _known_names(repos, wanted)
    code = code_repos(repos)
    if len(code) == 1:
        return [code[0]["name"]]
    names = ", ".join(repo["name"] for repo in code)
    raise ScopeError(f"the issue does not say which repositories it touches ({names}): "
                     f"add `repos = [...]` to its ```toml # runwright block")


def widened_in_play(context: dict, reported: list[str] | None) -> list[str] | None:
    """The repos in play, widened to the reported repos that already have a worktree in this run (the home's from
    `home_worktree`); never narrowed. None if nothing is added, or before the first `for_each` node (no repos in play
    yet)."""
    in_play, slots = context.get("in_play"), context.get("repos") or {}
    if not in_play:
        return None
    added = [name for name in reported or [] if name not in in_play and slots.get(name, {}).get("worktree")]
    return [*in_play, *added] if added else None


def repos_to_play(repos: list[dict], in_play: list[str], focus: list[str]) -> list[dict]:
    """The repos a `for_each` node plays: the focus if there is one, else all those in play, in the config's order.
    Repos in play none of which is in the config: ValueError (the run escalates `repos.unknown`), never an empty
    list, which would make the node return `ok` without playing anything."""
    names = [name for name in focus if name in in_play] or in_play
    playing = [repo for repo in repos if repo["name"] in names]
    if names and not playing:
        raise ValueError(f"none of the repositories in play ({', '.join(names)}) is in the project's config "
                         f"(configured: {', '.join(repo['name'] for repo in repos)}): is the run played from its "
                         f"project's folder?")
    return playing


def focus_of(context: dict, node, actions: dict) -> list[str]:
    """The repos a focus narrows this node to: the focused ones and those that have not passed the node. Empty (all
    repos in play) without a focus, and for an action marked `plays_all_in_play` (`wait_ci`)."""
    names = []
    if node and node.kind == "action":
        names = [node.target] if isinstance(node.target, str) else node.target
    if any(getattr(actions.get(name), "plays_all_in_play", False) for name in names):
        return []
    if not (focus := context.get("focus")):
        return []
    return [*focus, *context.get("not_passed", {}).get(node.name if node else None, [])]


def slot(context: dict, name: str) -> dict:
    """The state slot of a repo (created on demand)."""
    return context.setdefault("repos", {}).setdefault(name, {})


def other_user(runs: list[dict], run_id: str, worktree: str) -> str | None:
    """The run, other than `run_id`, that can still work in this worktree (two runs of one issue share its branch)."""
    for run in runs:
        if run["id"] != run_id and run["status"] != "done" and not run["context"].get("abandoned"):
            used = [mine["worktree"] for mine in (run["context"].get("repos") or {}).values() if mine.get("worktree")]
            if os.path.realpath(worktree) in map(os.path.realpath, used):
                return run["id"]
    return None


def working_dir(context: dict, repo: dict) -> str:
    """Where a role or a command works: the repo's worktree if it exists, else its folder."""
    return (context.get("repos") or {}).get(repo["name"], {}).get("worktree") or repo["path"]


def failed_repo(units: list[dict]) -> str | None:
    """The first repo whose unit did not succeed."""
    return next((u["repo"]["name"] for u in units if u["repo"] and u["result"] not in (None, *SUCCESS)), None)


def focus_on(context: dict, node: str, repo: str) -> None:
    """Replay only this repo, until `node` succeeds again (a focus already set keeps its node)."""
    if not context.get("focus"):
        context.update(focus=[repo], focus_node=node)


def refocus(context: dict, node: str, repo: str, units: list[dict]) -> None:
    """The repo named by a remedy replaces the focus already set; `units` are those `node` leaves unfinished."""
    _record_not_passed(context, node, units)
    context.update(focus=[repo], focus_node=node)


def update_focus(context: dict, node: str, result: str, goes_back: bool, units: list[dict]) -> None:
    """A step back after a repo's failure only replays that repo and those the node has not passed; the success of
    the faulty node gives all repos back."""
    _record_not_passed(context, node, units)
    if result in SUCCESS:
        return release_focus(context, node)
    failed = failed_repo(units)
    if goes_back and failed:
        if context.get("focus_node") == node:  # the faulty node fails on another repo: the focus follows it
            context["focus"] = [failed]
        focus_on(context, node, failed)


def release_focus(context: dict, node: str) -> None:
    """The node that had failed succeeds again: all repos replay."""
    if context.get("focus_node") == node:
        context["focus"] = []
        context.pop("focus_node")


def _record_not_passed(context: dict, node: str, units: list[dict]) -> None:
    """Note, per `for_each` node, the repos that have not passed it (failed or not reached): a focus must not let the
    run go on without them. Units without a repo (another kind of node, or none open) record nothing."""
    if any(unit["repo"] for unit in units):
        context.setdefault("not_passed", {})[node] = [
            unit["repo"]["name"] for unit in units if unit["result"] not in SUCCESS]


def _known_names(repos: list[dict], names: list[str]) -> list[str]:
    configured = [repo["name"] for repo in repos]
    unknown = [name for name in names if name not in configured]
    if unknown:
        raise ScopeError(f"unknown repositories {unknown}; configured: {configured}")
    return [name for name in configured if name in names]
