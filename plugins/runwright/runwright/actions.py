"""The built-in actions of a run (architecture §5): all idempotent, replayable after a crash."""

import functools
import os
import re
import subprocess
import time
from collections import Counter
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING

from runwright import backlog, branches, choices, defects, drafts, issue_block, scope, trust as trusting
from runwright.config import field_names, project_name, queue_settings
from runwright.isolation import run_environment
from runwright.ports.code_host import RateLimited
from runwright.ports.worktrees import NOT_OURS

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
CI_GRACE_SECONDS = 60  # without `[ci] grace_seconds` in the config
CI_GRACE_STEP_SECONDS = 10
RATE_LIMIT_WAIT_SECONDS = 900  # without `[github] rate_limit_wait_seconds`: deaf to its mailbox 15 min at most
BASE_MODIFIED = "Base branch was modified"  # GitHub's refusal when the base moves during the merge
VERDICTS = ("pursue", "reshape", "not yet", "drop", "director decides")  # the conclusion of qualify on an Opportunity
VERDICT_PREFIX = "verdict:"
OUTCOMES = ("confirmed", "refuted", "inconclusive")  # the conclusion of spike on a hypothesis
OUTCOME_PREFIX = "outcome:"


def _run(args, cwd, shell=False, timeout=GIT_TIMEOUT_SECONDS, env=None) -> tuple[int, str]:
    """Run a process and return (exit code, merged output); without `env`, it inherits ours.
    Tests replace this function."""
    try:
        done = subprocess.run(args, cwd=cwd, shell=shell, capture_output=True, text=True, timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        return 124, f"timeout after {timeout}s"
    return done.returncode, (done.stdout or "") + (done.stderr or "")


# --- built-in actions --------------------------------------------------------------------------

def worktree(ctx: "ActionContext") -> "ActionResult":
    """Create the repo's branch and worktree, only once."""
    mine = _slot(ctx)
    if mine.get("worktree"):
        return ActionResult("ok", {"worktree": mine["worktree"], "reused": True})
    branch = mine.get("branch") or _run_branch(ctx) or _branch_name(ctx)
    path = ctx.ports.worktrees.create(ctx.repo["path"], branch, _worktree_group(ctx))
    mine.update(branch=branch, worktree=path, project=_host_project(ctx), **_known(ctx.repo, "url"))
    return ActionResult("ok", {"branch": branch, "worktree": path})


def _bring_home_into_play(ctx: "ActionContext") -> None:
    """A home branch that already holds commits (an earlier run of the issue) is published with the rest: the CI of
    the other repos may read it. It joins up to date with its default branch: the current node, its units fixed, will
    not play it. A merge that conflicts is aborted and left to `wait_ci` or `merge`, which name the home."""
    context = ctx.state.context
    for repo in ctx.config.get("repos") or []:
        if repo.get("role") != "home":
            continue
        worktree = (context.get("repos") or {}).get(repo["name"], {}).get("worktree")  # `scope.slot` would create it
        if worktree and _is_ahead(worktree):
            widened = scope.widened_in_play(context, [repo["name"]])
            if widened:
                context["in_play"] = widened
                _merge_base(context["repos"][repo["name"]])  # a `conflict` here would send the wrong repos to `resolve`


def _join_focus(context: dict, names: list[str]) -> None:
    """A focus, when there is one, takes these repos in too: the following nodes play them again."""
    focus = context.get("focus")
    if focus:
        context["focus"] = list(dict.fromkeys([*focus, *names]))


def _is_ahead(worktree: str) -> bool:
    """True only on a count above 0: a git that fails, or cannot even start there, does not tell."""
    try:
        return (_commits_over_default(worktree) or 0) > 0
    except OSError:
        return False


def proof(ctx: "ActionContext") -> "ActionResult":
    """Run the repo's proof command (its `proof` key), else the project's, in its worktree, with the run's variables."""
    command = (ctx.repo.get("proof") or (ctx.config.get("proof") or {}).get("command", "")).strip()
    if not command:
        return ActionResult("red", {"reason": "no proof command configured ([proof] command is empty)"})
    environment = {**os.environ, **run_environment(ctx.state.context)}
    code, output = _run(command, _slot(ctx).get("worktree"), shell=True, timeout=PROOF_TIMEOUT_SECONDS,
                        env=environment)
    return ActionResult("ok" if code == 0 else "red", {"command": command, "exit_code": code,
                                                       "output": output[-OUTPUT_TAIL:]})


def push(ctx: "ActionContext") -> "ActionResult":
    """Publish the worktree's HEAD on the repo's branch (a repeated push has no effect)."""
    mine = _slot(ctx)
    code, output = _push_head(mine)
    return ActionResult("ok" if code == 0 else "red", {"branch": mine["branch"], "output": output[-OUTPUT_TAIL:]})


push.plays_all_in_play = True  # a repo out of the focus may have moved on: a consulted role commits there


def open_pull_request(ctx: "ActionContext") -> "ActionResult":
    """Reuse the branch's PR if there is one, else open it in the repo's GitHub repo. One new to the run on a later
    pass of the node reruns the other repos' red checks: they ran without its branch. Its number is noted after the
    rerun, so that a replay reruns too."""
    mine, host, project = _slot(ctx), ctx.ports.code_host, _host_project(ctx)
    existing = host.find_pull_request(project, mine["branch"])
    mine.pop("no_changes", None)
    if existing is None and _holds_no_commit(mine):
        mine["no_changes"] = True
        return _skipped(mine)
    pr, reused = existing or _open(ctx, project, mine["branch"]), existing is not None
    if mine.get("pr") is None:
        _rerun_red_checks_of_the_other_repos(ctx)
    mine.update(pr=pr.number, pr_url=getattr(pr, "url", "") or "")
    return ActionResult("ok", {"pr": pr.number, **({"reused": True} if reused else {})})


def _rerun_red_checks_of_the_other_repos(ctx: "ActionContext") -> None:
    """Only on a later pass of the node: without it, `wait_ci` would read again a red from before this repo's branch
    was pushed."""
    host, slots = ctx.ports.code_host, ctx.state.context.get("repos") or {}
    others = [other for name, other in slots.items() if name != ctx.repo["name"] and other.get("pr") is not None]
    if not others or ctx.state.passes.get(ctx.state.node, 1) <= 1:
        return
    for other in others:
        project = other.get("project") or ctx.state.project
        if host.ci_status(project, other["pr"]) == "red":
            host.rerun_ci(project, other["pr"])


def wait_ci(ctx: "ActionContext") -> "ActionResult":
    """Translate the PR's state: already merged = ok (nothing to wait for), conflicting = conflict, CI red = red,
    in progress = wait for a `ci.*` fact, green = ok.

    "Absent" and "unknown mergeability" are only believed after the grace delay `[ci] grace_seconds`.
    On `ok`, it notes in `proved` the pull request's commit, whose CI it read: `merge` reads the CI of any other.
    """
    _slot(ctx).pop("proved", None)
    if _slot(ctx).get("no_changes"):
        return _skipped(_slot(ctx))
    merged = _already_merged(ctx)
    if merged:
        return merged
    commit = _pull_request_commit(ctx)  # read first: the CI read next is at least as recent
    status, mergeable = _settled_pull_request(ctx)
    if status == "red":
        _report_red_ci(ctx)
    outcome = _ci_outcome(status, mergeable, _ci_required(ctx))
    if outcome == "ok":
        _note_proved_commit(_slot(ctx), commit)
    return ActionResult(outcome, {"ci": status, "mergeable": mergeable})


def _note_proved_commit(mine: dict, commit: str) -> None:
    """Only with a worktree: `merge` compares its HEAD with the note."""
    if mine.get("worktree"):
        mine["proved"] = commit


def _report_red_ci(ctx: "ActionContext") -> None:
    """Sent back to the code by a red CI, the developer must read it in their prompt: a `wait_ci` report there says
    which
    checks failed (link, end of the log)."""
    number = _pr_number(ctx)
    lines = [f"CI is red on PR #{number} although the local proof passed."]
    for check in ctx.ports.code_host.failed_checks(_host_project(ctx), number):
        lines.append(f"{check['name']} {check['link']}".strip())
        lines.append(check["log"][-OUTPUT_TAIL:])
    reports = ctx.state.context.setdefault("reports", {})
    reports["wait_ci"] = {"result": "red", "summary": "\n".join(lines)}


wait_ci.plays_all_in_play = True  # a PR out of the focus may have stayed red


def merge(ctx: "ActionContext") -> "ActionResult":
    """Update the branch if it is behind, then merge the repo's PR (nothing if it already is).

    Before the first merge of a run with several repos, every PR still to merge is brought up to date and proved: else
    one default branch would move a whole CI ahead of the others.

    A commit other than the one `wait_ci` proved is merged once its own CI is green: `wait` while it runs, `ci_red`
    when it fails, `no_checks` when none shows up in a repo that has a CI.
    A conflict (when merging the branch, or concluded by GitHub) returns `conflict`: the workflow escalates it.
    A mergeability still unknown after the grace delay does not prevent trying the merge, once.
    A base that moves during the merge: the branch is updated again; a run that proves its commits then goes through
    the same checks on the new one, else it returns `base_modified` and the workflow replays it.
    """
    if _slot(ctx).get("no_changes"):
        return _skipped(_slot(ctx))
    host, number, project = ctx.ports.code_host, _pr_number(ctx), _host_project(ctx)
    merged = _already_merged(ctx)
    if merged:
        return merged
    to_merge = _still_to_merge(ctx)
    stopped = _first_refusal(to_merge) or _unproved_ci(to_merge)
    if stopped:
        return stopped
    if _settled_mergeability(ctx) == "conflicting":
        return ActionResult("conflict", {"pr": number, "mergeable": "conflicting"})
    try:
        host.merge(project, number)
    except Exception as error:  # recognised by its message: the actions do not import the adapter
        if BASE_MODIFIED not in str(error):
            raise
        return _after_base_modified(ctx)
    return ActionResult("ok", {"pr": number})


def _after_base_modified(ctx: "ActionContext") -> "ActionResult":
    mine = _slot(ctx)
    proves_its_commits = "proved" in mine
    refused_commit = _head(mine["worktree"]) if proves_its_commits else None
    refused = _bring_up_to_date(mine)
    if refused:
        return refused
    if proves_its_commits and _head(mine["worktree"]) != refused_commit:
        return merge(ctx)  # the new commit goes through the same checks
    return ActionResult("base_modified", {"pr": _pr_number(ctx)})


def publish_issues(ctx: "ActionContext") -> "ActionResult":
    """Create the issues of the drafts, dependencies first (with the link to their spec), as `proposed` (the director
    validates them), or as `ready` if `publish_as` says so: `context["publish_as"]` first (orders of a mission), else
    `[queue] publish_as`.

    A draft's `trust` is written on its issue; only an interactive shaping, with its director, may loosen the
    project's default, and a level refused creates no issue.

    Note key -> number in `published`. A replay does not set `proposed` again on an issue that already has a queue
    value.
    """
    context, host = ctx.state.context, ctx.ports.code_host
    published = context.setdefault("published", {})
    answered = _answered_by(ctx, drafts.in_dependency_order(context.get("drafts") or []))
    levels = _draft_levels(ctx, context.get("drafts") or [])
    spec_base = drafts.spec_base(_host_project(ctx))
    mission = ctx.ports.store.mission(ctx.state.mission) if ctx.state.mission else None
    queue = {**queue_settings(ctx.config), "publish_as": context.get("publish_as") or queue_settings(ctx.config)["publish_as"]}
    _create_capability_labels(ctx)
    for draft in drafts.in_dependency_order(context.get("drafts") or []):
        if draft["key"] not in published:
            published[draft["key"]] = _publish_one(host, ctx.state.project, draft, published, spec_base, queue,
                                                   field_names(ctx.config), levels.get(draft["key"]),
                                                   (mission or {}).get("issue"))
    _close_answered(ctx, answered, published)
    return ActionResult("ok", {"published": dict(published)})


def comment_report(ctx: "ActionContext") -> "ActionResult":
    """Comment the run's last report on the issue."""
    report = _last_report(ctx.state.context.get("reports"))
    if report is None or ctx.state.issue is None:
        return ActionResult("ok", {"skipped": True})
    ctx.ports.code_host.comment(ctx.state.project, ctx.state.issue, _report_text(report))
    return ActionResult("ok", {})


def list_choices(ctx: "ActionContext") -> "ActionResult":
    """Keep the run's choices listed in the one comment of the issue, and tell the merge gate why to read them and
    what losses the roles found."""
    events = ctx.ports.store.events(ctx.state.id)
    listed = choices.listed(events)
    url = _write_choices(ctx, listed) if choices.journaled(events) else None
    reason = choices.gate_reason(listed, choices.dropped(events), url, choices.holds(events),
                                 choices.dropped_holds(events))
    _note_merge_reason(ctx.state.context, reason)
    _note_choices(ctx.state.context, listed, url)
    return ActionResult("ok", {"url": url} if url else {})


def _note_merge_reason(context: dict, reason: str | None) -> None:
    if reason:
        context.setdefault("gate_reasons", {})["merge"] = reason
    else:
        context.get("gate_reasons", {}).pop("merge", None)


def _note_choices(context: dict, listed: list[dict], url: str | None) -> None:
    if listed:
        context["choices"] = {"url": url, "by": dict(Counter(choice["by"] for choice in listed))}
    else:
        context.pop("choices", None)


def mark_verdict(ctx: "ActionContext") -> "ActionResult":
    """Set the label `verdict:<verdict>` of the last report on the issue, in place of any other `verdict:*` label (and
    turn an Opportunity with `not yet` into an Idea); a missing or unknown verdict raises an error: the run escalates without setting anything."""
    verdict = _reported(ctx.state.context.get("reports"), "verdict", VERDICTS)
    label = verdict_label(verdict)
    _remove_other_labels(ctx, VERDICT_PREFIX, label)
    ctx.ports.code_host.add_label(ctx.state.project, ctx.state.issue, label)
    data = {"verdict": verdict, "label": label}
    if verdict == "not yet" and _back_to_idea(ctx):
        data["type"] = "Idea"
    return ActionResult("ok", data)


def _back_to_idea(ctx: "ActionContext") -> bool:
    """`not yet` sends an Opportunity back to the Ideas; any other type stays as it is."""
    code_host, project, number = ctx.ports.code_host, ctx.state.project, ctx.state.issue
    if code_host.get_issue(project, number).type != "Opportunity":
        return False
    code_host.set_issue_type(project, number, "Idea")
    return True


def verdict_label(verdict: str) -> str:
    """The label of a verdict: `not yet` gives `verdict:not-yet`."""
    return VERDICT_PREFIX + verdict.replace(" ", "-")


def mark_outcome(ctx: "ActionContext") -> "ActionResult":
    """Set the label `outcome:<outcome>` of the last report on the issue, in place of any other `outcome:*` label; a
    missing or unknown outcome raises an error: the run escalates without setting anything."""
    outcome = _reported(ctx.state.context.get("reports"), "outcome", OUTCOMES)
    label = OUTCOME_PREFIX + outcome
    _remove_other_labels(ctx, OUTCOME_PREFIX, label)
    ctx.ports.code_host.add_label(ctx.state.project, ctx.state.issue, label)
    return ActionResult("ok", {"outcome": outcome, "label": label})


def comment_source(ctx: "ActionContext") -> "ActionResult":
    """Tell the Spike's source (key `source` of its block) its outcome and its branch, only once; nothing else
    changes there. Without a source, nothing; a source that is not an issue number raises: the run escalates."""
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
    """Close the run's issue (no effect on an issue already closed); without an issue, nothing to close."""
    if ctx.state.issue is None:
        return ActionResult("ok", {"skipped": True})
    ctx.ports.code_host.close_issue(ctx.state.project, ctx.state.issue)
    return ActionResult("ok", {})


def mark_qualified(ctx: "ActionContext") -> "ActionResult":
    """Set the queue's `qualified` value on the issue; never `ready`, never a close (the director decides)."""
    queue = queue_settings(ctx.config)
    try:
        ctx.ports.code_host.set_field(ctx.state.project, ctx.state.issue, queue["field"], queue["qualified"])
    except Exception as error:  # the field lacks an option: the run escalates with the message
        return ActionResult("red", {"reason": str(error)})
    return ActionResult("ok", {queue["field"]: queue["qualified"]})


def cleanup(ctx: "ActionContext") -> "ActionResult":
    """Remove the repo's worktree if there is one; `red`, removing nothing, if it holds commits that would be lost.
    One that is not to be removed is kept, and the result says why. Another run counts when it is live: one that failed
    or is parked on the same branch would else hold the worktree of every issue launched again."""
    mine = _slot(ctx)
    kept = mine.get("worktree") and why_kept(ctx.ports, ctx.state, mine["worktree"], live_only=True)
    if kept:
        return ActionResult("ok", {"removed": None, "kept": mine.pop("worktree"), "reason": kept})
    refused = _would_lose_commits(mine)
    if refused:
        return refused
    path = mine.pop("worktree", None)
    if path:
        ctx.ports.worktrees.remove(path)
    return ActionResult("ok", {"removed": path})


def why_kept(ports, state, worktree: str, live_only: bool = False) -> str | None:
    """Why this run, which is done with the worktree, leaves it in place; None if it is to be removed."""
    if ports.worktrees.keeps(worktree):
        return NOT_OURS
    user = scope.other_user(ports.store.runs(live_only=live_only), state.id, worktree)
    return f"run {user} uses it" if user else None


def sync_base(ctx: "ActionContext") -> "ActionResult":
    """Merge origin's default branch into the branch if it is behind, in the worktree, without pushing.

    A merge that fails is aborted (`git merge --abort`) and returns `conflict`: the workflow sends it to `resolve`.
    First, a home branch already ahead joins the repos in play: after the diagnosis and the code, before the proof.
    """
    _bring_home_into_play(ctx)  # before the merge: after a conflict, `sync_base` is not replayed
    merged, conflict = _merge_base(_slot(ctx))
    if merged:
        _join_focus(ctx.state.context, [ctx.repo["name"]])  # its proof and review no longer cover what it holds
    if conflict:  # the node stops here and is not replayed: `resolve` must bring `main` into every repo
        _join_focus(ctx.state.context, ctx.state.context.get("in_play", []))
    return conflict or ActionResult("ok", {})


sync_base.plays_all_in_play = True  # `main` moves for every repo, and `push` publishes them all


ACTIONS = {"worktree": worktree, "proof": proof, "sync_base": sync_base, "push": push,
           "open_pull_request": open_pull_request, "wait_ci": wait_ci, "merge": merge, "publish_issues": publish_issues,
           "comment_report": comment_report, "list_choices": list_choices, "mark_verdict": mark_verdict,
           "mark_qualified": mark_qualified, "mark_outcome": mark_outcome, "comment_source": comment_source,
           "close_issue": close_issue, "cleanup": cleanup}


# --- project actions ---------------------------------------------------------------------------

def project_actions(config: dict) -> dict:
    """One action per `[actions.<name>] command = "..."`: exit code 0 = ok, else red."""
    return {name: _command_action(spec["command"]) for name, spec in (config.get("actions") or {}).items()
            if isinstance(spec, dict) and spec.get("command")}


def plain_registry(config: dict) -> dict:
    """The built-in actions, then the project's (which may replace them), as they are: a rate limit fails them at once,
    with the time it ends (`runwright publish`, a command an agent waits on)."""
    return {**ACTIONS, **project_actions(config)}


def registry(config: dict) -> dict:
    """The actions of `plain_registry`, each patient under a GitHub rate limit (`_patient`): those of the run, whose
    process may sleep."""
    wait = (config.get("github") or {}).get("rate_limit_wait_seconds", RATE_LIMIT_WAIT_SECONDS)
    return {name: _patient(name, action, wait) for name, action in plain_registry(config).items()}


def _patient(name: str, action, wait_seconds: float):
    """Under a rate limit that falls within `wait_seconds`, the action waits for its end, journals `rate_limited` and
    replays once (GitHub refuses before acting: replaying is safe). Further away, or if the limit comes back, the
    error goes as it is: the run escalates `action.error`."""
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


# --- private details ---------------------------------------------------------------------------

def _slot(ctx: "ActionContext") -> dict:
    return scope.slot(ctx.state.context, ctx.repo["name"])


def _host_project(ctx: "ActionContext") -> str:
    """The GitHub repo (`owner/repo`) of the repo: its `project` key, else the run's project."""
    return ctx.repo.get("project") or ctx.state.project


def _holds_no_commit(mine: dict) -> bool:
    """True when the branch holds no commit over the default branch: GitHub refuses a pull request for it."""
    worktree = mine.get("worktree")
    return bool(worktree) and _commits_over_default(worktree) == 0


def _commits_over_default(worktree: str) -> int | None:
    """How many commits the worktree holds over the default branch; None when git does not say."""
    code, output = _run(["git", "rev-list", "--count", f"{_default_ref(worktree)}..HEAD"], worktree)
    return int(output.strip()) if code == 0 and output.strip().isdigit() else None


def _skipped(mine: dict) -> "ActionResult":
    return ActionResult("ok", {"skipped": f"no commit on {mine['branch']} over its base: nothing to publish"})


def _pr_number(ctx: "ActionContext") -> int:
    """The number of the repo's PR. A repo that came into play after `publish` has none: the error says how to get
    out."""
    number = _slot(ctx).get("pr")
    if number is None:
        raise ValueError(f"{ctx.repo['name']} has no pull request: it joined the run after publish (a consulted role "
                         f"committed in it); send the run back to proof")
    return number


def _already_merged(ctx: "ActionContext") -> "ActionResult | None":
    """`ok` if the repo's PR is already merged (by hand, or before a replay), else `None`. GitHub no longer computes
    its mergeability: waiting for it would lead nowhere."""
    number = _pr_number(ctx)
    if ctx.ports.code_host.pull_request(_host_project(ctx), number).state != "merged":
        return None
    return ActionResult("ok", {"pr": number, "already_merged": True})


def _settled_pull_request(ctx: "ActionContext") -> tuple[str, str]:
    """(CI, mergeability), read again as long as GitHub has not finished: it records the checks and computes the
    mergeability of a new PR with a delay. A conflict is final: GitHub will run no CI on it."""
    host, project, pr = ctx.ports.code_host, _host_project(ctx), _pr_number(ctx)
    left = _grace_seconds(ctx)
    status, mergeable = host.ci_status(project, pr), host.mergeable(project, pr)
    while mergeable != "conflicting" and (status == "none" or mergeable == "unknown") and left > 0:
        pause = min(CI_GRACE_STEP_SECONDS, left)
        time.sleep(pause)
        left -= pause
        status, mergeable = host.ci_status(project, pr), host.mergeable(project, pr)
    return status, mergeable


def _still_to_merge(ctx: "ActionContext") -> list:
    """This repo's context, then one per other repo in play whose PR is not merged yet."""
    context = ctx.state.context
    in_play = context.get("in_play") or []
    if ctx.repo["name"] not in in_play:
        return [ctx]
    repos = scope.repos_for_run(ctx.config.get("repos") or [], context)
    others = [replace(ctx, repo=repo) for repo in repos
              if repo["name"] in in_play and repo["name"] != ctx.repo["name"]]
    return [ctx, *(other for other in others if not _slot(other).get("no_changes") and not _already_merged(other))]


def _first_refusal(to_merge: list) -> "ActionResult | None":
    """Bring every branch up to date; the `conflict` or `red` of the first that refuses, with its repo."""
    for ctx in to_merge:
        refused = _bring_up_to_date(_slot(ctx))
        if refused:
            return _named_after(ctx, refused)
    return None


def _unproved_ci(to_merge: list) -> "ActionResult | None":
    """What stops the merge: the commits `wait_ci` has not proved must all have a green CI. A red one counts first, then
    one that never will, then one still running; `None` when all can be merged."""
    outcomes = [(_outcome_of_new_commit(ctx), ctx) for ctx in to_merge]
    for stop in ("ci_red", "no_checks", "wait"):
        for outcome, ctx in outcomes:
            if outcome == stop:
                return _named_after(ctx, ActionResult(stop, {"pr": _pr_number(ctx)}))
    return None


def _outcome_of_new_commit(ctx: "ActionContext") -> str:
    """`ok` for the proved commit, else what the CI of the new one says. Without a proved commit (a workflow without
    `wait_ci`), nothing to compare with: `ok`."""
    mine = _slot(ctx)
    if "proved" not in mine:
        return "ok"
    commit = _head(mine["worktree"])
    return "ok" if commit == mine["proved"] else _outcome_of_the_ci_on(ctx, commit)


def _named_after(ctx: "ActionContext", outcome: "ActionResult") -> "ActionResult":
    return ActionResult(outcome.result, {**outcome.data, "repo": ctx.repo["name"]})


def _outcome_of_the_ci_on(ctx: "ActionContext", commit: str) -> str:
    status, shows_commit = _settled_ci_on(ctx, commit)
    if status == "none" and not _ci_required(ctx):
        return "ok"
    if not shows_commit:
        return "no_checks"
    return {"green": "ok", "red": "ci_red", "pending": "wait", "none": "no_checks"}[status]


def _settled_ci_on(ctx: "ActionContext", commit: str) -> tuple[str, bool]:
    """(CI of the PR, whether it is that of `commit`), read again while GitHub has not recorded the pushed commit or
    its checks: until then it answers for the previous one."""
    left = _grace_seconds(ctx)
    status, shows_commit = _ci_on(ctx, commit)
    while not _is_conclusive(ctx, status, shows_commit) and left > 0:
        pause = min(CI_GRACE_STEP_SECONDS, left)
        time.sleep(pause)
        left -= pause
        status, shows_commit = _ci_on(ctx, commit)
    return status, shows_commit


def _ci_on(ctx: "ActionContext", commit: str) -> tuple[str, bool]:
    host, project, pr = ctx.ports.code_host, _host_project(ctx), _pr_number(ctx)
    shows_commit = _pull_request_commit(ctx) == commit  # read first: the CI read next is at least as recent
    return host.ci_status(project, pr), shows_commit


def _is_conclusive(ctx: "ActionContext", status: str, shows_commit: bool) -> bool:
    """No check at all is only an answer for a repo without a CI."""
    if status == "none":
        return not _ci_required(ctx)
    return shows_commit


def _pull_request_commit(ctx: "ActionContext") -> str:
    return ctx.ports.code_host.pull_request(_host_project(ctx), _pr_number(ctx)).head


def _settled_mergeability(ctx: "ActionContext") -> str:
    """The mergeability, read again while GitHub computes it: after a push or a green CI, it returns `unknown` for a
    while and refuses to merge a PR that is nevertheless clean."""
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
    """The time given to GitHub to finish its computations: `[ci] grace_seconds`."""
    return (ctx.config.get("ci") or {}).get("grace_seconds", CI_GRACE_SECONDS)


def _ci_required(ctx: "ActionContext") -> bool:
    """Does the repo expect checks? Its `ci_required` key, else `[ci] required`, else yes."""
    return ctx.repo.get("ci_required", (ctx.config.get("ci") or {}).get("required", True))


def _ci_outcome(status: str, mergeable: str, required: bool) -> str:
    """`wait` only for a CI in progress: only a `ci.*` fact ends it."""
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
    """Title and body of the PR: a building closes its issue; a shaping proposes its specs, closing nothing."""
    if _is_shaping(ctx):
        title = _subject(ctx)
        return title, f"Specs proposed by the shaping run {ctx.state.id}.\n\nSource: {title}"
    issue = ctx.ports.code_host.get_issue(ctx.state.project, ctx.state.issue)
    closes = f"#{issue.number}" if project == ctx.state.project else f"{ctx.state.project}#{issue.number}"
    return issue.title, f"{issue.title}\n\nCloses {closes}"


def _run_branch(ctx: "ActionContext") -> str | None:
    """The branch another repo of the run already has: a run has only one, which an upgrade does not rename."""
    others = (ctx.state.context.get("repos") or {}).values()
    return next((other["branch"] for other in others if other.get("branch")), None)


def _branch_name(ctx: "ActionContext") -> str:
    """`<type prefix>/<issue>-<slug>`; a shaping: `shape/<issue or short run id>-<slug>`."""
    if _is_shaping(ctx):
        reference = ctx.state.issue if ctx.state.issue is not None else ctx.state.id.rsplit("-", 1)[-1]
        return f"{branches.SHAPING_PREFIX}/{reference}-{_slug(_subject(ctx))}"
    issue = ctx.ports.code_host.get_issue(ctx.state.project, ctx.state.issue)
    return f"{branches.prefix(ctx.config, issue.type)}/{ctx.state.issue}-{_slug(issue.title)}"


def _worktree_group(ctx: "ActionContext") -> str:
    """The folder of the worktree among Runwright's: the project's, then the repo's when the project has several (they
    share the branch name)."""
    name = project_name(ctx.state.project, ctx.config)
    return f"{name}/{ctx.repo['name']}" if len(ctx.config.get("repos") or []) > 1 else name


def _is_shaping(ctx: "ActionContext") -> bool:
    return getattr(ctx.state, "family", None) == "shaping"


def _subject(ctx: "ActionContext") -> str:
    """What the shaping puts into shape: the title of its issue, else its request."""
    if ctx.state.issue is not None:
        return ctx.ports.code_host.get_issue(ctx.state.project, ctx.state.issue).title
    return " ".join((ctx.state.request or "specs").split())


def _bring_up_to_date(mine: dict) -> "ActionResult | None":
    """Merge the default branch into the branch if it is behind, then publish it, or a HEAD an earlier try left
    unpublished (refused push, crash before it); `None` if nothing stops."""
    merged, conflict = _merge_base(mine)
    if conflict or not (merged or _holds_unpublished_head(mine)):
        return conflict
    code, output = _push_head(mine)
    if code != 0:
        return ActionResult("red", {"branch": mine["branch"], "output": output[-OUTPUT_TAIL:]})
    return None


def _holds_unpublished_head(mine: dict) -> bool:
    """Only for a branch the run has already pushed."""
    return bool(mine.get("worktree")) and "pushed" in mine and _head(mine["worktree"]) != mine["pushed"]


def _merge_base(mine: dict) -> "tuple[bool, ActionResult | None]":
    """Merge the default branch into the worktree's branch if it is behind, without pushing.
    Returns whether a merge was made, and a `conflict` result (the merge aborted) when it failed."""
    worktree = mine.get("worktree")
    if not worktree:
        return False, None
    _run(["git", "fetch", "origin"], worktree)
    base = _default_ref(worktree)
    behind, _ = _run(["git", "merge-base", "--is-ancestor", base, "HEAD"], worktree)
    if behind == 0:
        return False, None
    code, output = _run(["git", "merge", "--no-edit", base], worktree)
    if code != 0:
        _run(["git", "merge", "--abort"], worktree)
        details = {"branch": mine["branch"], "base": base, "output": output[-OUTPUT_TAIL:]}
        return False, ActionResult("conflict", details)
    return True, None


def _push_head(mine: dict) -> tuple[int, str]:
    """Push the worktree's HEAD on the slot's branch: what is published is what was proved, whatever branch it is on.
    Without force: a non fast-forward push stays refused. On success, it notes the pushed commit in `pushed`."""
    code, output = _run(["git", "push", "-u", "origin", f"HEAD:refs/heads/{mine['branch']}"], mine.get("worktree"))
    if code == 0:
        mine["pushed"] = _head(mine.get("worktree"))
    return code, output


def _head(worktree: str) -> str:
    return _run(["git", "rev-parse", "HEAD"], worktree)[1].strip()


def _would_lose_commits(mine: dict) -> "ActionResult | None":
    """`red` if the worktree holds commits that are on no remote and its HEAD is not the last pushed: after a squash
    merge, the remote branch is deleted and the pushed commits are on no remote any more. `None` if removing it loses
    nothing, or if its folder no longer exists."""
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
    """`origin/<default branch>`: read in the repo, else `origin/main`."""
    code, output = _run(["git", "symbolic-ref", "--short", "refs/remotes/origin/HEAD"], worktree)
    return output.strip() if code == 0 and output.strip() else "origin/main"


def _slug(title: str) -> str:
    ascii_title = title.encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", ascii_title).strip("-")[:SLUG_MAX].strip("-") or "work"


# answered issue type -> its comment's words
CLOSING_VERBS = {"Opportunity": "Shaped into", "Idea": "Shaped into", "Need": "Shaped into"}


def _create_capability_labels(ctx: "ActionContext") -> None:
    """Create `capability:<slug>` for each capability spec of the home worktree, if the repo lacks it."""
    worktree = _slot(ctx).get("worktree")
    if not worktree:
        return
    wanted = backlog.capability_labels(ctx.config, Path(worktree))
    if not wanted:
        return
    host = ctx.ports.code_host
    for label in sorted(set(wanted) - set(host.labels(ctx.state.project))):
        host.create_label(ctx.state.project, label)


def _draft_levels(ctx: "ActionContext", listed: list[dict]) -> dict[str, str]:
    """The trust level each draft asks for, by key; refused as a whole, before anything is created."""
    levels = {draft["key"]: _draft_level(ctx, draft) for draft in listed if draft.get("trust")}
    name = field_names(ctx.config)["trust"]
    if levels and defects.missing_custom_fields(ctx.ports, ctx.state.project, [name]):
        raise ValueError(f"no issue field {name!r} in {ctx.state.project}: the drafts' trust would be read by nobody")
    return levels


def _draft_level(ctx: "ActionContext", draft: dict) -> str:
    with_director = ctx.state.trust == trusting.INTERACTIVE
    checked = trusting.known_level if with_director else trusting.not_looser_than_default
    try:
        return checked(ctx.config, draft["trust"])
    except trusting.TrustError as error:
        raise trusting.TrustError(f"draft {draft['key']!r}: {error}") from error


def _publish_one(host, project: str, draft: dict, published: dict, spec_base: str, queue: dict,
                 names: dict, level: str | None, mission_issue: int | None) -> int:
    issue = host.find_issue_by_title(project, draft["title"])
    if issue is None:
        blockers = [published[b] if b in published else b for b in draft.get("blocked_by") or []]
        issue = host.create_issue(project, draft["title"], drafts.body(draft, spec_base), type=draft.get("type"),
                                  milestone=draft.get("milestone"), blocked_by=blockers)
    unqueued = not issue.fields.get(queue["field"])  # new, or crashed before its status; never one further along
    if draft.get("size"):
        host.set_field(project, issue.number, names["size"], draft["size"])
    if level and unqueued:  # the director may have changed the trust of an issue further along
        host.set_field(project, issue.number, names["trust"], level)
    if mission_issue is not None and issue.parent != mission_issue:  # a mission's shaping fills the mission
        host.add_sub_issue(project, mission_issue, issue.number)
    # Last: the monitor may start a `ready` issue at once, it must find everything else written.
    if unqueued:
        host.set_field(project, issue.number, queue["field"], drafts.published_state(queue))
    return issue.number


def _answered_by(ctx: "ActionContext", ordered: list[dict]) -> dict[int, list[str]]:
    """The keys of the drafts that answer each issue, in order of first appearance; refuses a bad `answers`."""
    answered: dict[int, list[str]] = {}
    for draft in ordered:
        for number in drafts.answered(draft, ctx.state.issue):
            answered.setdefault(number, []).append(draft["key"])
    return answered


def _close_answered(ctx: "ActionContext", answered: dict[int, list[str]], published: dict) -> None:
    """An Idea, a Need, an Opportunity put into shape is commented with the issues that take it
    over and closed, only once. Another type stays open."""
    context, host, project = ctx.state.context, ctx.ports.code_host, ctx.state.project
    closed = context.setdefault("closed_sources", [])
    for number, keys in answered.items():
        if number in closed:
            continue
        issue = host.get_issue(project, number)
        verb = CLOSING_VERBS.get(issue.type)
        if issue.state != "open" or verb is None:
            continue
        host.comment(project, number, f"{verb} " + ", ".join(f"#{published[key]}" for key in keys))
        host.close_issue(project, number)
        closed.append(number)


def _write_choices(ctx: "ActionContext", listed: list[dict]) -> str | None:
    """Write the choices comment of the issue, or bring it up to date; return its link. None when the issue has no
    such comment and there is nothing to list."""
    host, project, issue = ctx.ports.code_host, ctx.state.project, ctx.state.issue
    posted = next((each for each in host.issue_comments(project, issue) if choices.is_comment(each.body)), None)
    if posted is None:
        return host.comment(project, issue, choices.comment_body("", ctx.state.id, listed)) if listed else None
    body = choices.comment_body(posted.body, ctx.state.id, listed)
    if body != "\n".join(posted.body.splitlines()):
        host.edit_comment(project, posted.id, body)
    return posted.url


def _source_of(ctx: "ActionContext") -> int | None:
    """The number of the Spike's source, read in its issue's block; None without an issue or a source."""
    if ctx.state.issue is None:
        return None
    issue = ctx.ports.code_host.get_issue(ctx.state.project, ctx.state.issue)
    source = issue_block.read(issue.body).get("source")
    if source is None:
        return None
    if type(source) is not int or source <= 0:
        raise ValueError(f"source must be an issue number of {ctx.state.project}, got {source!r}")
    return source


def _last_report(reports):
    if not reports:
        return None
    return list(reports.values())[-1] if isinstance(reports, dict) else reports[-1]


def _reported(reports, key: str, allowed: tuple) -> str:
    """The value of `key` the last report gives, one of `allowed`; else `ValueError`."""
    value = ((_last_report(reports) or {}).get("data") or {}).get(key)
    expected = ", ".join(allowed)
    if value is None:
        raise ValueError(f"the report gives no {key}: it must be one of {expected}")
    if value not in allowed:
        raise ValueError(f"{key} {value!r} is not one of {expected}")
    return value


def _remove_other_labels(ctx: "ActionContext", prefix: str, kept: str) -> None:
    """Remove from the issue every label starting with `prefix` other than `kept`."""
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
