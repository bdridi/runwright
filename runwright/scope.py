"""Quels repos un run joue : l'ensemble en jeu, le focus, le repo home, l'emplacement d'état de chaque repo.

Logique pure (aucun port) : le moteur et les actions la partagent. Un repo est une entrée de `config["repos"]`
(`name`, `path`, et optionnellement `role = "home"`, `proof`, `project`, `url`). L'état d'un repo vit dans
`context["repos"][<nom>]` : `branch`, `worktree`, `pr`, `pr_url`.
"""

from pathlib import Path

from runwright.messages import SUCCESS


class ScopeError(ValueError):
    """Les repos d'une issue sont inconnus ou ambigus ; le message est en anglais."""


def code_repos(repos: list[dict]) -> list[dict]:
    """Les repos où l'on code : tous sauf le repo home (sauf si l'issue le nomme) ; un home seul (un monorepo) code."""
    return [repo for repo in repos if repo.get("role") != "home"] or list(repos)


def home_repo(repos: list[dict]) -> dict:
    """Le dossier de travail du shaping et du plan : le repo home, sinon le premier."""
    return next((repo for repo in repos if repo.get("role") == "home"), repos[0])


def repos_for_run(repos: list[dict], context: dict) -> list[dict]:
    """Les repos de la config sous les noms que le run connaît. Un run lancé quand l'unique repo portait le nom de son
    dossier (avant #36) garde cette clé jusqu'à sa fin : ses emplacements et ses repos en jeu sont rangés dessous."""
    if len(repos) != 1:
        return repos
    folder = Path(repos[0]["path"]).resolve().name
    known = {*(context.get("repos") or {}), *(context.get("in_play") or [])}
    return [{**repos[0], "name": folder}] if known == {folder} else repos


def resolve_in_play(repos: list[dict], named: list[str] | None, reported: list[str] | None = None,
                    family: str | None = None) -> list[str]:
    """Les repos du run, dans l'ordre de la config.

    Shaping : le seul repo home (sinon le premier), l'issue n'y change rien. Building : le rapport de l'architect,
    sinon le bloc de l'issue, sinon l'unique repo de code.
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
    """Les repos en jeu, élargis aux repos rapportés qui ont déjà un worktree dans ce run (le home de `home_worktree`) ;
    jamais rétrécis. None si rien ne s'ajoute, ou avant le premier nœud `for_each` (pas encore de repos en jeu)."""
    in_play, slots = context.get("in_play"), context.get("repos") or {}
    if not in_play:
        return None
    added = [name for name in reported or [] if name not in in_play and slots.get(name, {}).get("worktree")]
    return [*in_play, *added] if added else None


def repos_to_play(repos: list[dict], in_play: list[str], focus: list[str]) -> list[dict]:
    """Les repos qu'un nœud `for_each` joue : le focus s'il y en a un, sinon tous ceux en jeu, dans l'ordre de la config.
    Des repos en jeu dont aucun n'est dans la config : ValueError (le run escalade `repos.unknown`), jamais une liste
    vide, qui ferait rendre `ok` au nœud sans rien jouer."""
    names = [name for name in focus if name in in_play] or in_play
    playing = [repo for repo in repos if repo["name"] in names]
    if names and not playing:
        raise ValueError(f"none of the repositories in play ({', '.join(names)}) is in the project's config "
                         f"(configured: {', '.join(repo['name'] for repo in repos)}): is the run played from its "
                         f"project's folder?")
    return playing


def focus_of(context: dict, node, actions: dict) -> list[str]:
    """Le focus qui s'applique à ce nœud : aucun pour une action marquée `plays_all_in_play` (`wait_ci`)."""
    names = []
    if node and node.kind == "action":
        names = [node.target] if isinstance(node.target, str) else node.target
    if any(getattr(actions.get(name), "plays_all_in_play", False) for name in names):
        return []
    return context.get("focus") or []


def slot(context: dict, name: str) -> dict:
    """L'emplacement d'état d'un repo (créé à la demande)."""
    return context.setdefault("repos", {}).setdefault(name, {})


def working_dir(context: dict, repo: dict) -> str:
    """Là où un rôle ou une commande travaille : le worktree du repo s'il existe, sinon son dossier."""
    return (context.get("repos") or {}).get(repo["name"], {}).get("worktree") or repo["path"]


def failed_repo(units: list[dict]) -> str | None:
    """Le premier repo dont l'unité n'a pas réussi."""
    return next((u["repo"]["name"] for u in units if u["repo"] and u["result"] not in (None, *SUCCESS)), None)


def focus_on(context: dict, node: str, repo: str) -> None:
    """Ne rejouer que ce repo, jusqu'à ce que `node` repasse en succès (un focus déjà posé garde son nœud)."""
    if not context.get("focus"):
        context.update(focus=[repo], focus_node=node)


def refocus(context: dict, node: str, repo: str) -> None:
    """Le repo nommé par un remède remplace le focus déjà posé."""
    context.update(focus=[repo], focus_node=node)


def update_focus(context: dict, node: str, result: str, goes_back: bool, units: list[dict]) -> None:
    """Un retour en arrière après l'échec d'un repo ne rejoue que ce repo ; le succès du nœud fautif rend tous les repos."""
    if result in SUCCESS:
        return release_focus(context, node)
    failed = failed_repo(units)
    if goes_back and failed:
        if context.get("focus_node") == node:  # le nœud fautif échoue sur un autre repo : le focus le suit
            context["focus"] = [failed]
        focus_on(context, node, failed)


def release_focus(context: dict, node: str) -> None:
    """Le nœud qui avait échoué repasse en succès : tous les repos rejouent."""
    if context.get("focus_node") == node:
        context["focus"] = []
        context.pop("focus_node")


def _known_names(repos: list[dict], names: list[str]) -> list[str]:
    configured = [repo["name"] for repo in repos]
    unknown = [name for name in names if name not in configured]
    if unknown:
        raise ScopeError(f"unknown repositories {unknown}; configured: {configured}")
    return [name for name in configured if name in names]
