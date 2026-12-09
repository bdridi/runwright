"""Les actions intégrées d'un run (architecture §5) : toutes idempotentes, rejouables après un crash."""

import functools
import os
import re
import subprocess
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from runwright import branches, issue_block, scope
from runwright.config import field_names, queue_settings
from runwright.isolation import run_environment
from runwright.ports.code_host import RateLimited

if TYPE_CHECKING:
    from runwright.engine import ActionContext, ActionResult
else:
    try:
        from runwright.engine import ActionResult
    except ImportError:
        @dataclass
        class ActionResult:
            result: str
            data: dict = field(default_factory=dict)

PROOF_TIMEOUT_SECONDS = 1800
GIT_TIMEOUT_SECONDS = 300
OUTPUT_TAIL = 4000
SLUG_MAX = 40
CI_GRACE_SECONDS = 60  # sans `[ci] grace_seconds` dans la config
CI_GRACE_STEP_SECONDS = 10
RATE_LIMIT_WAIT_SECONDS = 900  # sans `[github] rate_limit_wait_seconds` : un run reste sourd à sa boîte 15 minutes au plus
BASE_MODIFIED = "Base branch was modified"  # le refus de GitHub quand la base bouge pendant le merge
VERDICTS = ("pursue", "reshape", "not yet", "drop", "director decides")  # la conclusion de qualify sur une Opportunity
VERDICT_PREFIX = "verdict:"
OUTCOMES = ("confirmed", "refuted", "inconclusive")  # la conclusion de spike sur une hypothèse
OUTCOME_PREFIX = "outcome:"


def _run(args, cwd, shell=False, timeout=GIT_TIMEOUT_SECONDS, env=None) -> tuple[int, str]:
    """Lance un processus et rend (code de sortie, sortie fusionnée) ; sans `env`, il hérite du nôtre.
    Les tests remplacent cette fonction."""
    try:
        done = subprocess.run(args, cwd=cwd, shell=shell, capture_output=True, text=True, timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        return 124, f"timeout after {timeout}s"
    return done.returncode, (done.stdout or "") + (done.stderr or "")


# --- actions intégrées -------------------------------------------------------------------------

def worktree(ctx: "ActionContext") -> "ActionResult":
    """Crée la branche et le worktree du repo, une seule fois."""
    mine = _slot(ctx)
    if mine.get("worktree"):
        return ActionResult("ok", {"worktree": mine["worktree"], "reused": True})
    branch = mine.get("branch") or _run_branch(ctx) or _branch_name(ctx)
    path = ctx.ports.orchestrator.create_worktree(ctx.repo["path"], branch)
    mine.update(branch=branch, worktree=path, project=_host_project(ctx), **_known(ctx.repo, "url"))
    return ActionResult("ok", {"branch": branch, "worktree": path})


def proof(ctx: "ActionContext") -> "ActionResult":
    """Lance la commande de preuve du repo (sa clé `proof`), sinon celle du projet, dans son worktree, avec les variables du run."""
    command = (ctx.repo.get("proof") or (ctx.config.get("proof") or {}).get("command", "")).strip()
    if not command:
        return ActionResult("red", {"reason": "no proof command configured ([proof] command is empty)"})
    environment = {**os.environ, **run_environment(ctx.state.context)}
    code, output = _run(command, _slot(ctx).get("worktree"), shell=True, timeout=PROOF_TIMEOUT_SECONDS,
                        env=environment)
    return ActionResult("ok" if code == 0 else "red", {"command": command, "exit_code": code,
                                                       "output": output[-OUTPUT_TAIL:]})


def push(ctx: "ActionContext") -> "ActionResult":
    """Publie le HEAD du worktree sur la branche du repo (un push répété est sans effet)."""
    mine = _slot(ctx)
    code, output = _push_head(mine)
    return ActionResult("ok" if code == 0 else "red", {"branch": mine["branch"], "output": output[-OUTPUT_TAIL:]})


push.plays_all_in_play = True  # un repo hors du focus a pu avancer : un rôle consulté y commite


def open_pull_request(ctx: "ActionContext") -> "ActionResult":
    """Réutilise la PR de la branche si elle existe, sinon l'ouvre dans le repo GitHub du repo."""
    mine, host, project = _slot(ctx), ctx.ports.code_host, _host_project(ctx)
    existing = host.find_pull_request(project, mine["branch"])
    pr, reused = existing or _open(ctx, project, mine["branch"]), existing is not None
    mine.update(pr=pr.number, pr_url=getattr(pr, "url", "") or "")
    return ActionResult("ok", {"pr": pr.number, **({"reused": True} if reused else {})})


def wait_ci(ctx: "ActionContext") -> "ActionResult":
    """Traduit l'état de la PR : déjà mergée = ok (rien à attendre), en conflit = conflict, CI rouge = red, en cours = attendre un fait `ci.*`,
    verte = ok.

    « Absente » et « mergeabilité inconnue » ne sont crues qu'après le délai de grâce `[ci] grace_seconds`.
    """
    merged = _already_merged(ctx)
    if merged:
        return merged
    status, mergeable = _settled_pull_request(ctx)
    if status == "red":
        _report_red_ci(ctx)
    return ActionResult(_ci_outcome(status, mergeable, _ci_required(ctx)), {"ci": status, "mergeable": mergeable})


def _report_red_ci(ctx: "ActionContext") -> None:
    """Renvoyé au code par une CI rouge, le developer doit le lire dans son prompt : un rapport `wait_ci` y dit quels
    checks ont échoué (lien, fin du journal)."""
    number = _pr_number(ctx)
    lines = [f"CI is red on PR #{number} although the local proof passed."]
    for check in ctx.ports.code_host.failed_checks(_host_project(ctx), number):
        lines.append(f"{check['name']} {check['link']}".strip())
        lines.append(check["log"][-OUTPUT_TAIL:])
    reports = ctx.state.context.setdefault("reports", {})
    reports["wait_ci"] = {"result": "red", "summary": "\n".join(lines)}


wait_ci.plays_all_in_play = True  # une PR hors du focus a pu rester rouge


def merge(ctx: "ActionContext") -> "ActionResult":
    """Met la branche à jour si elle est en retard, puis merge la PR du repo (rien si elle l'est déjà).

    Un conflit (au merge de la branche, ou conclu par GitHub) rend `conflict` : le workflow l'escalade.
    Une mergeabilité encore inconnue après le délai de grâce n'empêche pas de tenter le merge, une fois.
    Une base qui bouge pendant le merge rend `base_modified`, la branche remise à jour : le workflow le rejoue.
    """
    host, number, project = ctx.ports.code_host, _pr_number(ctx), _host_project(ctx)
    merged = _already_merged(ctx)
    if merged:
        return merged
    refused = _bring_up_to_date(_slot(ctx))
    if refused:
        return refused
    if _settled_mergeability(ctx) == "conflicting":
        return ActionResult("conflict", {"pr": number, "mergeable": "conflicting"})
    try:
        host.merge(project, number)
    except Exception as error:  # reconnu à son message : les actions n'importent pas l'adapter
        if BASE_MODIFIED not in str(error):
            raise
        return _bring_up_to_date(_slot(ctx)) or ActionResult("base_modified", {"pr": number})
    return ActionResult("ok", {"pr": number})


def publish_issues(ctx: "ActionContext") -> "ActionResult":
    """Crée les issues des drafts, dépendances d'abord (avec le lien vers leur spec), en `proposed` (le director les valide), ou en `ready`
    si `publish_as` le dit : `context["publish_as"]` d'abord (ordres d'une mission), sinon `[queue] publish_as`.

    Note key -> numéro dans `published`. Un rejeu ne repose pas `proposed` sur une issue qui a déjà une valeur de file.
    """
    context, host = ctx.state.context, ctx.ports.code_host
    published = context.setdefault("published", {})
    spec_base = f"https://github.com/{_host_project(ctx)}/blob/main"
    queue = {**queue_settings(ctx.config), "publish_as": context.get("publish_as") or queue_settings(ctx.config)["publish_as"]}
    for draft in _in_dependency_order(context.get("drafts") or []):
        if draft["key"] not in published:
            size_field = field_names(ctx.config)["size"]
            published[draft["key"]] = _publish_one(host, ctx.state.project, draft, published, spec_base, queue,
                                                   size_field)
    _close_shaped_source(ctx, published)
    return ActionResult("ok", {"published": dict(published)})


def comment_report(ctx: "ActionContext") -> "ActionResult":
    """Commente sur l'issue le dernier rapport du run."""
    report = _last_report(ctx.state.context.get("reports"))
    if report is None or ctx.state.issue is None:
        return ActionResult("ok", {"skipped": True})
    ctx.ports.code_host.comment(ctx.state.project, ctx.state.issue, _report_text(report))
    return ActionResult("ok", {})


def mark_verdict(ctx: "ActionContext") -> "ActionResult":
    """Pose le label `verdict:<verdict>` du dernier rapport sur l'issue, à la place de tout autre label `verdict:*` ; un
    verdict absent ou inconnu lève une erreur : le run escalade sans rien poser."""
    verdict = _reported(ctx.state.context.get("reports"), "verdict", VERDICTS)
    label = verdict_label(verdict)
    _remove_other_labels(ctx, VERDICT_PREFIX, label)
    ctx.ports.code_host.add_label(ctx.state.project, ctx.state.issue, label)
    return ActionResult("ok", {"verdict": verdict, "label": label})


def verdict_label(verdict: str) -> str:
    """Le label d'un verdict : `not yet` donne `verdict:not-yet`."""
    return VERDICT_PREFIX + verdict.replace(" ", "-")


def mark_outcome(ctx: "ActionContext") -> "ActionResult":
    """Pose le label `outcome:<outcome>` du dernier rapport sur l'issue, à la place de tout autre label `outcome:*` ; une
    conclusion absente ou inconnue lève une erreur : le run escalade sans rien poser."""
    outcome = _reported(ctx.state.context.get("reports"), "outcome", OUTCOMES)
    label = OUTCOME_PREFIX + outcome
    _remove_other_labels(ctx, OUTCOME_PREFIX, label)
    ctx.ports.code_host.add_label(ctx.state.project, ctx.state.issue, label)
    return ActionResult("ok", {"outcome": outcome, "label": label})


def comment_source(ctx: "ActionContext") -> "ActionResult":
    """Dit à la source du Spike (clé `source` de son bloc) sa conclusion et sa branche, une seule fois ; rien d'autre
    n'y change. Sans source, rien ; une source qui n'est pas un numéro d'issue lève : le run escalade."""
    source, mine = _source_of(ctx), _slot(ctx)
    if source is None or mine.get("source_commented"):
        return ActionResult("ok", {"skipped": True})
    outcome = _reported(ctx.state.context.get("reports"), "outcome", OUTCOMES)
    link = f"https://github.com/{_host_project(ctx)}/tree/{mine['branch']}"
    line = f"Spiked in #{ctx.state.issue}: {outcome} — {link}"
    ctx.ports.code_host.comment(ctx.state.project, source, line)
    mine["source_commented"] = True
    return ActionResult("ok", {"source": source, "comment": line})


def close_issue(ctx: "ActionContext") -> "ActionResult":
    """Ferme l'issue du run (sans effet sur une issue déjà fermée) ; sans issue, rien à fermer."""
    if ctx.state.issue is None:
        return ActionResult("ok", {"skipped": True})
    ctx.ports.code_host.close_issue(ctx.state.project, ctx.state.issue)
    return ActionResult("ok", {})


def mark_qualified(ctx: "ActionContext") -> "ActionResult":
    """Pose la valeur `qualified` de la file sur l'issue ; jamais `ready`, jamais de fermeture (le director décide)."""
    queue = queue_settings(ctx.config)
    try:
        ctx.ports.code_host.set_field(ctx.state.project, ctx.state.issue, queue["field"], queue["qualified"])
    except Exception as error:  # le champ manque d'une option : le run escalade avec le message
        return ActionResult("red", {"reason": str(error)})
    return ActionResult("ok", {queue["field"]: queue["qualified"]})


def cleanup(ctx: "ActionContext") -> "ActionResult":
    """Retire le worktree du repo s'il y en a un ; `red`, sans rien retirer, s'il porte des commits qui se perdraient."""
    mine = _slot(ctx)
    refused = _would_lose_commits(mine)
    if refused:
        return refused
    path = mine.pop("worktree", None)
    if path:
        ctx.ports.orchestrator.remove_worktree(path)
    return ActionResult("ok", {"removed": path})


ACTIONS = {"worktree": worktree, "proof": proof, "push": push, "open_pull_request": open_pull_request,
           "wait_ci": wait_ci, "merge": merge, "publish_issues": publish_issues,
           "comment_report": comment_report, "mark_verdict": mark_verdict, "mark_qualified": mark_qualified,
           "mark_outcome": mark_outcome, "comment_source": comment_source, "close_issue": close_issue,
           "cleanup": cleanup}


# --- actions du projet -------------------------------------------------------------------------

def project_actions(config: dict) -> dict:
    """Une action par `[actions.<nom>] command = "..."` : code de sortie 0 = ok, sinon red."""
    return {name: _command_action(spec["command"]) for name, spec in (config.get("actions") or {}).items()
            if isinstance(spec, dict) and spec.get("command")}


def plain_registry(config: dict) -> dict:
    """Les actions intégrées, puis celles du projet (qui peuvent les remplacer), telles quelles : une limite de débit
    y échoue aussitôt, avec l'heure de sa fin (`runwright publish`, une commande qu'un agent attend)."""
    return {**ACTIONS, **project_actions(config)}


def registry(config: dict) -> dict:
    """Les actions de `plain_registry`, chacune patiente sous une limite de débit de GitHub (`_patient`) : celles
    du run, dont le process peut dormir."""
    wait = (config.get("github") or {}).get("rate_limit_wait_seconds", RATE_LIMIT_WAIT_SECONDS)
    return {name: _patient(name, action, wait) for name, action in plain_registry(config).items()}


def _patient(name: str, action, wait_seconds: float):
    """Sous une limite de débit qui tombe dans les `wait_seconds`, l'action attend sa fin, journalise `rate_limited` et
    se rejoue une fois (GitHub refuse avant d'agir : rejouer est sans danger). Plus loin, ou si la limite revient,
    l'erreur part telle quelle : le run escalade `action.error`."""
    @functools.wraps(action)
    def patient(ctx: "ActionContext") -> "ActionResult":
        try:
            return action(ctx)
        except RateLimited as limited:
            if limited.until - time.time() > wait_seconds:
                raise
            note = {"action": name, "until": limited.until}
            ctx.ports.store.append(ctx.state.id, "rate_limited", ctx.state.node, note)
            time.sleep(max(0.0, limited.until + 1 - time.time()))
            return action(ctx)
    return patient


def _command_action(command: str):
    def action(ctx: "ActionContext") -> "ActionResult":
        code, output = _run(command, scope.working_dir(ctx.state.context, ctx.repo), shell=True)
        return ActionResult("ok" if code == 0 else "red", {"command": command, "exit_code": code,
                                                           "output": output[-OUTPUT_TAIL:]})
    return action


# --- détails privés ----------------------------------------------------------------------------

def _slot(ctx: "ActionContext") -> dict:
    return scope.slot(ctx.state.context, ctx.repo["name"])


def _host_project(ctx: "ActionContext") -> str:
    """Le repo GitHub (`owner/repo`) du repo : sa clé `project`, sinon le projet du run."""
    return ctx.repo.get("project") or ctx.state.project


def _pr_number(ctx: "ActionContext") -> int:
    """Le numéro de la PR du repo. Un repo entré en jeu après `publish` n'en a pas : l'erreur dit comment s'en sortir."""
    number = _slot(ctx).get("pr")
    if number is None:
        raise ValueError(f"{ctx.repo['name']} has no pull request: it joined the run after publish (a consulted role "
                         f"committed in it); send the run back to proof")
    return number


def _already_merged(ctx: "ActionContext") -> "ActionResult | None":
    """`ok` si la PR du repo est déjà mergée (à la main, ou avant un rejeu), sinon `None`. GitHub ne calcule plus
    sa mergeabilité : l'attendre ne mènerait à rien."""
    number = _pr_number(ctx)
    if ctx.ports.code_host.pull_request(_host_project(ctx), number).state != "merged":
        return None
    return ActionResult("ok", {"pr": number, "already_merged": True})


def _settled_pull_request(ctx: "ActionContext") -> tuple[str, str]:
    """(CI, mergeabilité), relus tant que GitHub n'a pas fini : il enregistre les checks et calcule la mergeabilité
    d'une PR neuve avec du retard. Un conflit est définitif : GitHub n'y lancera aucune CI."""
    host, project, pr = ctx.ports.code_host, _host_project(ctx), _pr_number(ctx)
    left = _grace_seconds(ctx)
    status, mergeable = host.ci_status(project, pr), host.mergeable(project, pr)
    while mergeable != "conflicting" and (status == "none" or mergeable == "unknown") and left > 0:
        pause = min(CI_GRACE_STEP_SECONDS, left)
        time.sleep(pause)
        left -= pause
        status, mergeable = host.ci_status(project, pr), host.mergeable(project, pr)
    return status, mergeable


def _settled_mergeability(ctx: "ActionContext") -> str:
    """La mergeabilité, relue tant que GitHub la calcule : après un push ou un feu vert de la CI, il la rend
    `unknown` un moment et refuse le merge d'une PR pourtant propre."""
    host, project, pr = ctx.ports.code_host, _host_project(ctx), _pr_number(ctx)
    left = _grace_seconds(ctx)
    mergeable = host.mergeable(project, pr)
    while mergeable == "unknown" and left > 0:
        pause = min(CI_GRACE_STEP_SECONDS, left)
        time.sleep(pause)
        left -= pause
        mergeable = host.mergeable(project, pr)
    return mergeable


def _grace_seconds(ctx: "ActionContext") -> int:
    """Le temps laissé à GitHub pour finir ses calculs : `[ci] grace_seconds`."""
    return (ctx.config.get("ci") or {}).get("grace_seconds", CI_GRACE_SECONDS)


def _ci_required(ctx: "ActionContext") -> bool:
    """Le repo attend-il des checks ? Sa clé `ci_required`, sinon `[ci] required`, sinon oui."""
    return ctx.repo.get("ci_required", (ctx.config.get("ci") or {}).get("required", True))


def _ci_outcome(status: str, mergeable: str, required: bool) -> str:
    """`wait` seulement pour une CI en cours : seul un fait `ci.*` y met fin."""
    if mergeable == "conflicting":
        return "conflict"
    if status in ("red", "pending"):
        return {"red": "red", "pending": "wait"}[status]
    if mergeable == "unknown":
        return "unknown_mergeable"
    return "no_checks" if status == "none" and required else "ok"


def _known(repo: dict, key: str) -> dict:
    return {key: repo[key]} if repo.get(key) else {}


def _open(ctx: "ActionContext", project: str, branch: str):
    title, body = _pull_request_text(ctx, project)
    return ctx.ports.code_host.open_pull_request(project, branch, title, body)


def _pull_request_text(ctx: "ActionContext", project: str) -> tuple[str, str]:
    """Titre et corps de la PR : un building ferme son issue ; un shaping propose ses specs, sans rien fermer."""
    if _is_shaping(ctx):
        title = _subject(ctx)
        return title, f"Specs proposed by the shaping run {ctx.state.id}.\n\nSource: {title}"
    issue = ctx.ports.code_host.get_issue(ctx.state.project, ctx.state.issue)
    closes = f"#{issue.number}" if project == ctx.state.project else f"{ctx.state.project}#{issue.number}"
    return issue.title, f"{issue.title}\n\nCloses {closes}"


def _run_branch(ctx: "ActionContext") -> str | None:
    """La branche qu'un autre repo du run a déjà : un run n'en a qu'une, qu'un upgrade ne renomme pas."""
    others = (ctx.state.context.get("repos") or {}).values()
    return next((other["branch"] for other in others if other.get("branch")), None)


def _branch_name(ctx: "ActionContext") -> str:
    """`<préfixe du type>/<issue>-<slug>` ; un shaping : `shape/<issue ou id court du run>-<slug>`."""
    if _is_shaping(ctx):
        reference = ctx.state.issue if ctx.state.issue is not None else ctx.state.id.rsplit("-", 1)[-1]
        return f"{branches.SHAPING_PREFIX}/{reference}-{_slug(_subject(ctx))}"
    issue = ctx.ports.code_host.get_issue(ctx.state.project, ctx.state.issue)
    return f"{branches.prefix(ctx.config, issue.type)}/{ctx.state.issue}-{_slug(issue.title)}"


def _is_shaping(ctx: "ActionContext") -> bool:
    return getattr(ctx.state, "family", None) == "shaping"


def _subject(ctx: "ActionContext") -> str:
    """Ce que le shaping met en forme : le titre de son issue, sinon sa demande."""
    if ctx.state.issue is not None:
        return ctx.ports.code_host.get_issue(ctx.state.project, ctx.state.issue).title
    return " ".join((ctx.state.request or "specs").split())


def _bring_up_to_date(mine: dict) -> "ActionResult | None":
    """Merge la branche par défaut dans la branche si elle est en retard, puis la publie ; `None` si elle est à jour."""
    worktree = mine.get("worktree")
    if not worktree:
        return None
    _run(["git", "fetch", "origin"], worktree)
    base = _default_ref(worktree)
    behind, _ = _run(["git", "merge-base", "--is-ancestor", base, "HEAD"], worktree)
    if behind == 0:
        return None
    code, output = _run(["git", "merge", "--no-edit", base], worktree)
    if code != 0:
        _run(["git", "merge", "--abort"], worktree)
        return ActionResult("conflict", {"branch": mine["branch"], "base": base, "output": output[-OUTPUT_TAIL:]})
    code, output = _push_head(mine)
    if code != 0:
        return ActionResult("red", {"branch": mine["branch"], "output": output[-OUTPUT_TAIL:]})
    return None


def _push_head(mine: dict) -> tuple[int, str]:
    """Pousse le HEAD du worktree, pas la branche locale du même nom : Orca a pu suffixer celle du worktree.
    Sans force : un push non fast-forward reste refusé. Réussi, il note le commit poussé dans `pushed`."""
    code, output = _run(["git", "push", "-u", "origin", f"HEAD:refs/heads/{mine['branch']}"], mine.get("worktree"))
    if code == 0:
        mine["pushed"] = _head(mine.get("worktree"))
    return code, output


def _head(worktree: str) -> str:
    return _run(["git", "rev-parse", "HEAD"], worktree)[1].strip()


def _would_lose_commits(mine: dict) -> "ActionResult | None":
    """`red` si le worktree porte des commits sur aucun remote et que son HEAD n'est pas le dernier poussé : après un
    squash merge, la branche distante est supprimée et les commits poussés ne sont plus sur aucun remote. `None` si le
    retirer ne perd rien, ou si son dossier n'existe déjà plus."""
    worktree = mine.get("worktree")
    if not worktree or not os.path.isdir(worktree):
        return None
    code, output = _run(["git", "rev-list", "HEAD", "--not", "--remotes"], worktree)
    if code != 0:
        reason = f"cannot check worktree {worktree} for unpushed commits: {output[-OUTPUT_TAIL:].strip()}"
        return ActionResult("red", {"worktree": worktree, "reason": reason})
    if not output.strip() or _head(worktree) == mine.get("pushed"):
        return None
    unpushed = output[-OUTPUT_TAIL:]
    reason = (f"worktree {worktree} holds commits on no remote ({' '.join(unpushed.split())}): "
              f"push or drop them, then retry")
    return ActionResult("red", {"worktree": worktree, "unpushed": unpushed, "reason": reason})


def _default_ref(worktree: str) -> str:
    """`origin/<branche par défaut>` : lue dans le repo, sinon `origin/main`."""
    code, output = _run(["git", "symbolic-ref", "--short", "refs/remotes/origin/HEAD"], worktree)
    return output.strip() if code == 0 and output.strip() else "origin/main"


def _slug(title: str) -> str:
    ascii_title = title.encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", ascii_title).strip("-")[:SLUG_MAX].strip("-") or "work"


def _in_dependency_order(drafts: list[dict]) -> list[dict]:
    """Tri topologique : un draft passe après les drafts dont il dépend (les numéros n'imposent rien)."""
    keys = {d["key"] for d in drafts}
    ordered, placed = [], set()
    pending = list(drafts)
    while pending:
        ready = [d for d in pending if all(b not in keys or b in placed for b in d.get("blocked_by") or [])]
        if not ready:
            raise ValueError("circular dependency between drafts: " + ", ".join(d["key"] for d in pending))
        for draft in ready:
            ordered.append(draft)
            placed.add(draft["key"])
            pending.remove(draft)
    return ordered


CLOSING_VERBS = {"Opportunity": "Shaped into", "Capability": "Framed into"}  # le type de l'issue source, et ce que dit son commentaire


def _publish_one(host, project: str, draft: dict, published: dict, spec_base: str, queue: dict,
                 size_field: str) -> int:
    issue = host.find_issue_by_title(project, draft["title"])
    if issue is None:
        blockers = [published[b] if b in published else b for b in draft.get("blocked_by") or []]
        issue = host.create_issue(project, draft["title"], _body_with_block(draft, spec_base), type=draft.get("type"),
                                  milestone=draft.get("milestone"), blocked_by=blockers)
    if not issue.fields.get(queue["field"]):  # neuve, ou le crash a eu lieu avant `proposed` ; jamais sur une issue déjà avancée
        host.set_field(project, issue.number, queue["field"], _published_state(queue))
    if draft.get("size"):
        host.set_field(project, issue.number, size_field, draft["size"])
    return issue.number


def _close_shaped_source(ctx: "ActionContext", published: dict) -> None:
    """Une Opportunity mise en forme, une Capability découpée, se ferme en nommant les issues qui la reprennent, une seule fois."""
    number, host = ctx.state.issue, ctx.ports.code_host
    if number is None or not published or ctx.state.context.get("source_closed"):
        return
    verb = CLOSING_VERBS.get(host.get_issue(ctx.state.project, number).type)
    if verb is None:
        return
    shaped = ", ".join(f"#{one}" for one in published.values())
    host.comment(ctx.state.project, number, f"{verb} {shaped}")
    host.close_issue(ctx.state.project, number)
    ctx.state.context["source_closed"] = True


def _source_of(ctx: "ActionContext") -> int | None:
    """Le numéro de la source du Spike, lu dans le bloc de son issue ; None sans issue ni source."""
    if ctx.state.issue is None:
        return None
    issue = ctx.ports.code_host.get_issue(ctx.state.project, ctx.state.issue)
    source = issue_block.read(issue.body).get("source")
    if source is None:
        return None
    if type(source) is not int or source <= 0:
        raise ValueError(f"source must be an issue number of {ctx.state.project}, got {source!r}")
    return source


def _published_state(queue: dict) -> str:
    """La valeur de file des issues publiées : `publish_as` (`proposed` ou `ready`) donne la clé, sinon la valeur telle quelle."""
    return queue.get(queue["publish_as"], queue["publish_as"])


def _body_with_block(draft: dict, spec_base: str) -> str:
    """Le corps du draft, avec le lien vers sa spec et le bloc `toml # runwright` de ses repos s'il en porte."""
    body = draft.get("body", "")
    if draft.get("spec"):
        body = f"{body}\n\nSpec: {spec_base}/{draft['spec']}".strip()
    return issue_block.write(body, {"repos": draft["repos"]}) if draft.get("repos") else body


def _last_report(reports):
    if not reports:
        return None
    return list(reports.values())[-1] if isinstance(reports, dict) else reports[-1]


def _reported(reports, key: str, allowed: tuple) -> str:
    """La valeur de `key` que donne le dernier rapport, l'une de `allowed` ; sinon `ValueError`."""
    value = ((_last_report(reports) or {}).get("data") or {}).get(key)
    expected = ", ".join(allowed)
    if value is None:
        raise ValueError(f"the report gives no {key}: it must be one of {expected}")
    if value not in allowed:
        raise ValueError(f"{key} {value!r} is not one of {expected}")
    return value


def _remove_other_labels(ctx: "ActionContext", prefix: str, kept: str) -> None:
    """Retire de l'issue tout label commençant par `prefix` autre que `kept`."""
    host, project, number = ctx.ports.code_host, ctx.state.project, ctx.state.issue
    for label in list(host.get_issue(project, number).labels):
        if label.startswith(prefix) and label != kept:
            host.remove_label(project, number, label)


def _report_text(report) -> str:
    if isinstance(report, str):
        return report
    summary = report.get("summary") or ""
    result = report.get("result")
    return f"**{result}** — {summary}".strip(" —") if result else summary or str(report)
