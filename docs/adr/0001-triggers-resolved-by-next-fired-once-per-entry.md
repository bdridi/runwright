# ADR 0001: triggers are resolved by `next`, fired once per entry, outside the engine

Status: accepted (shaping `shape-req-0596`, bdridi/runwright#54, 2026-12-06)
Features: `triggers-table`, `director-statuses`, `rework`, `capability-to-frame`.

## Context

What starts a workflow lives today in `[launch.by_type]` / `[launch.by_size]` (`launch.route_for`) and in two
monitor facts with their own rules: `issue.ready` (key: issue + attempts) and `issue.to_qualify` (key: issue + ended
shaping runs, hard-coded Opportunity -> qualify). The monitor polls GitHub fields; it never sees a transition. The run
(`engine.py` + satellites) is at 496 lines of its 500-line ceiling.

## Decisions

1. **Resolution: merge, then most specific.** `[triggers]` merges like every table (plugin < machine < project <
   the mission's `[config]` orders, `launch.config_of_mission`), then the lookup reads `status.Type.size`,
   `status.Type`, `status.*.size`, `status.*` on the merged table. The first key **present** decides, even when its
   value is `""` (starts nothing): unlike `trust.policy`, no `or` chain. A plugin `ready.Bug` therefore beats a
   project `ready.*`. The layer shown by `effective` is the strongest layer holding the deciding key. The table and
   its checks live in a new module `runwright/triggers.py` (mirror of `trust.py`), checked per layer where a
   project's config is resolved (it needs the project's workflows; `config.py` stays free of `workflow.py`). The
   engine never imports it.
2. **Dispatch: the monitor signals, `next` launches.** The monitor never launches. It sends one fact,
   `issue.triggered`, to the issue's owner (`routing.owner_of`) for an open issue in a director status whose cell is
   not `""`, with no live run; it replaces `issue.ready` and `issue.to_qualify` (`issue.unblocked` stays). The owner
   runs `runwright next`, which resolves the cell and launches, within the issue's mission (found by its milestone,
   as `effective` does, not by the caller). The shaping-lane re-signal of today's `issue.to_qualify` is kept for any
   cell whose workflow is of `family: shaping`. Until `director-statuses`, the polled statuses are `proposed` and
   `ready`.
3. **An entry is observable, not a transition.** A trigger fires once per key
   `issue.triggered:<project>#<n>:<status>:<runs on the issue>` (the same idea as today's attempts). An issue
   leaving a director status always gets a run (then `next` marks it `running`) or nothing; a new run makes the
   next entry a new key. A director status written by `publish_issues` or `file-issue` (`publish_as = "ready"`,
   `file_as`) is an entry, as today. Internal statuses are never polled. Accepted limit: a round trip between two
   polls with no run in between fires once.
4. **A request workflow can start from an issue.** A workflow with `input: request` launched with `--issue N` and no
   `--request` takes the issue's title and body as its request; the run's `issue` is N. The grammar does not
   change. `publish_issues` closes that source issue, naming the published issues, when it is an Opportunity (today)
   or a Capability.
5. **`rework` replays without the engine.** `last` is a reserved cell value (no workflow may be named `last`). The
   last workflow is the latest run whose `issue` is the issue. The instruction is the issue's comments created after
   that run ended, written by someone who can write to the repository, read through a new code-host method with its
   `fake`, and seeded in `state.context["instructions"]` at launch, as `resume` does. A live run waiting at a gate
   gets `revise` from the monitor, as `approved` gives `approve`.

   **Amended 2027-01-02 (building of #367):** the comments were selected by time only, never by author, because
   Runwright and the director may share one GitHub account; an outside account's comment then reached a worker as the
   director's words. They are now selected by time, then by the author's permission (`can_write` of the code host),
   never by the author's name: a shared account can write, so it is still heard. A comment whose author cannot write,
   or whose permission cannot be read, is left out and journaled, without its text.

## Consequences

- No line of the run grows; `tests/test_engine_budget.py` is the check.
- The first-mate and captain skills lose the routing rule and the qualify branch: one fact, one command.
- A config that still has `[launch.by_type]` / `[launch.by_size]` is refused, but `doctor`, `effective` and
  `upgrade` report the refusal instead of stopping.
- Out of this ADR: rework of a shaping run that published the issue (its run has no `issue`); it needs a link from
  a published issue to its run, decided with its own feature.
